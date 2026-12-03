<?php
/**
 * AChBot Telegram transport. Retain public return/transport contracts, but
 * send structured diagnostics to PHP's configured error sink (not a public,
 * root-owned, unwritable webroot error_log.txt). No raw bot URL, payload,
 * Telegram description, customer text or credentials are logged.
 */
namespace AchBot\Telegram\Transport;

use CURLFile;

require_once __DIR__ . '/Response.php';

/** Installation-local routing. No request, DB setting or environment
 * variable may select the trusted Telegram endpoint or ingress source.
 * Validate at bootstrap as well as at direct transport entry points. */
function endpointSettings(): array {
    $defaults=[
        'api_base_url'=>'https://api.telegram.org',
        'test_network'=>false,
        'webhook_source_cidrs'=>[
            '149.154.160.0/20','91.108.4.0/22','91.108.8.0/22',
            '91.108.12.0/22','91.108.16.0/22','91.108.20.0/22',
            '91.108.56.0/22','91.105.192.0/23','185.76.151.0/24',
        ],
    ];
    $local=array_key_exists('achbotTelegramTransport',$GLOBALS)
        ?$GLOBALS['achbotTelegramTransport']:[];
    if (!is_array($local) || array_diff_key($local,$defaults))
        throw new \InvalidArgumentException('telegram_endpoint_settings_invalid');
    $settings=array_replace($defaults,$local);
    $base=$settings['api_base_url'];
    $parts=is_string($base)?parse_url($base):false;
    if (!is_string($base) || preg_match('/[\x00-\x20\x7f\\\\]/',$base) ||
        filter_var($base,FILTER_VALIDATE_URL)===false || !is_array($parts) ||
        !in_array(strtolower($parts['scheme']??''),['http','https'],true) ||
        empty($parts['host']) ||
        array_intersect_key($parts,array_flip(['user','pass','query','fragment'])))
        throw new \InvalidArgumentException('telegram_api_base_url_invalid');
    if (!is_bool($settings['test_network']))
        throw new \InvalidArgumentException('telegram_test_network_invalid');
    $cidrs=$settings['webhook_source_cidrs'];
    if (!is_array($cidrs) || !array_is_list($cidrs))
        throw new \InvalidArgumentException('telegram_webhook_sources_invalid');
    foreach ($cidrs as $cidr) parseSourceCidr($cidr);
    $settings['api_base_url']=rtrim($base,'/');
    return $settings;
}

/** Exact addresses and IPv4/IPv6 CIDRs, without coercing invalid inputs. */
function parseSourceCidr(mixed $cidr): array {
    if (!is_string($cidr))
        throw new \InvalidArgumentException('telegram_webhook_source_invalid');
    $parts=explode('/',$cidr);
    $address=@inet_pton($parts[0]);
    if ($address===false || count($parts)>2)
        throw new \InvalidArgumentException('telegram_webhook_source_invalid');
    $bits=strlen($address)*8;
    if (isset($parts[1])) {
        if (!preg_match('/\A[0-9]+\z/D',$parts[1]) || (int)$parts[1]>$bits)
            throw new \InvalidArgumentException('telegram_webhook_source_invalid');
        $bits=(int)$parts[1];
    }
    return [$address,$bits];
}

function webhookSourceAllowed(mixed $source): bool {
    $settings=endpointSettings();
    $address=is_string($source)?@inet_pton($source):false;
    if ($address===false) return false;
    foreach ($settings['webhook_source_cidrs'] as $cidr) {
        [$network,$bits]=parseSourceCidr($cidr);
        if (strlen($address)!==strlen($network)) continue;
        $whole=intdiv($bits,8);
        $remaining=$bits%8;
        if (substr($address,0,$whole)!==substr($network,0,$whole)) continue;
        if ($remaining===0 ||
            ((ord($address[$whole])^ord($network[$whole])) & (0xff << (8-$remaining)))===0)
            return true;
    }
    return false;
}

function endpointUrl($botToken,string $path,bool $file=false): string {
    $settings=endpointSettings();
    return $settings['api_base_url'].($file?'/file/bot':'/bot').$botToken.
        ($settings['test_network']?'/test':'').'/'.$path;
}


/** Safe correlation is set by the ORIGINAL financial delivery worker only. */
function diagnosticContext(): array {
    $source=$GLOBALS['achbotTelegramDiagnosticContext']??null;
    if (!is_array($source)) return [];
    $out=[];
    foreach (['pay_id','service_operation_id','delivery_ordinal','delivery_attempt','delivery_actor','delivery_part','delivery_id','followup_id','broadcast_id','broadcast_recipient'] as $k) {
        if (isset($source[$k]) && is_int($source[$k]) && $source[$k]>=0)
            $out[$k]=$source[$k];
    }
    return $out;
}

/** A finite taxonomy for Telegram rejections; no raw rejection text in logs. */
function diagnosticReason(?string $description,int $telegramCode): string {
    $s=strtolower((string)$description);
    if (str_contains($s,"can't parse entities")) return 'entities_invalid';
    if (str_contains($s,'message is not modified')) return 'message_not_modified';
    if (str_contains($s,'bot was blocked by the user')) return 'bot_blocked';
    if (str_contains($s,'chat not found')) return 'chat_not_found';
    if (str_contains($s,'user is deactivated')) return 'user_deactivated';
    if (str_contains($s,'message to edit not found')) return 'message_not_found';
    return match($telegramCode) {
        400=>'telegram_bad_request', 401=>'telegram_unauthorized',
        403=>'telegram_forbidden',404=>'telegram_not_found',
        409=>'telegram_conflict',429=>'telegram_rate_limited',
        default=>'telegram_unclassified',
    };
}

function logResult(string $runtimeDir,string $method,?array $diagnostics,
                   int $http,int $errno,float $durationMs,
                   $decoded,bool $file=false): void {
    $telegram=is_array($decoded)?$decoded:(is_object($decoded)?(array)$decoded:[]);
    $ok=($telegram['ok']??null)===true;
    $tcode=filter_var($telegram['error_code']??null,FILTER_VALIDATE_INT);
    $tcode=$tcode===false?null:$tcode;
    $retry=is_array($decoded)
        ?(int)($decoded['parameters']['retry_after']??0)
        :\AchBot\Telegram\Response\retryAfter($decoded);
    $failed=$errno!==0 || $http<200 || $http>=300 || !$ok;
    $context=diagnosticContext();
    // Do not fill a webserver log with every successful keyboard edit.
    // Always record payment-bound customer sends and ALL transport failures.
    if (!$failed && !$context && getenv('ACHBOT_TELEGRAM_LOG_SUCCESS')!=='1')
        return;
    $reason=$errno!==0 ? match($errno) {
        6=>'dns_resolution',7=>'connection_failed',
        28=>'timeout',35=>'tls_handshake',
        default=>'curl_error',
    } : ($http<200||$http>=300?'http_unexpected':
        (!$ok?($decoded===null?'response_unparseable':'telegram_rejected')
           :'acknowledged'));
    $event=[
        'event'=>'achbot.telegram.transport',
        'timestamp_utc'=>(new \DateTimeImmutable('now',new \DateTimeZone('UTC')))
            ->format('Y-m-d\TH:i:s.u\Z'),
        'level'=>$failed?'error':'info',
        'request_id'=>bin2hex(random_bytes(8)),
        'instance'=>preg_replace('/[^a-zA-Z0-9_-]/','_',basename(rtrim($runtimeDir,'/'))),
        'method'=>preg_match('/^[A-Za-z][A-Za-z0-9_]{0,63}$/D',$method)?$method:'invalid',
        'format'=>$file?'multipart':'form',
        'duration_ms'=>round($durationMs,2),
        'http_status'=>$http,
        'curl_errno'=>$errno,
        'reason'=>$reason,
        'telegram_ok'=>$telegram['ok']??null,
        'telegram_error_code'=>$tcode,
    ];
    if ($tcode!==null && !$ok)
        $event['telegram_reason']=diagnosticReason(
            is_string($telegram['description']??null)?$telegram['description']:null,$tcode);
    if (is_int($retry) && $retry>0) $event['retry_after']=$retry;
    $msg=is_object($telegram['result']??null)
        ?(array)$telegram['result'] :($telegram['result']??null);
    if ($ok && is_array($msg) && is_int($msg['message_id']??null))
        $event['telegram_message_id']=$msg['message_id'];
    // DNS/connect/TLS timing fields are safe and very useful for cURL 35/28.
    if (is_array($diagnostics))
        foreach (['dns_ms','connect_ms','tls_ms','total_ms'] as $key)
            if (isset($diagnostics[$key]) && is_numeric($diagnostics[$key]))
                $event[$key]=round((float)$diagnostics[$key],2);
    foreach ($context as $k=>$v) $event[$k]=$v;
    error_log('[AChBot] '.json_encode($event,
        JSON_UNESCAPED_UNICODE|JSON_INVALID_UTF8_SUBSTITUTE|JSON_PARTIAL_OUTPUT_ON_ERROR));
}

/** Timing is read from curl after its last operation; never log IP/URL. */
function timings($ch): array {
    $out=[];
    foreach ([
        'dns_ms'=>'CURLINFO_NAMELOOKUP_TIME',
        'connect_ms'=>'CURLINFO_CONNECT_TIME',
        'tls_ms'=>'CURLINFO_APPCONNECT_TIME',
        'total_ms'=>'CURLINFO_TOTAL_TIME',
    ] as $key=>$constant) {
        if (!defined($constant)) continue;
        $value=curl_getinfo($ch,constant($constant));
        if (is_int($value)||is_float($value)) $out[$key]=$value*1000;
    }
    return $out;
}

/** Nonapplication is proven only with a known pre-request failure and
 * actual zero wire-byte counters. False/missing counters are not zero. */
function knownPreSendFailure(int $errno,int $http,mixed $requestBytes,mixed $uploadBytes): ?\AchBot\Telegram\Response\PreSendFailure {
    if ($http!==0 || !in_array($errno,[5,6,7,35,60,77],true) ||
        !(is_int($requestBytes)||is_float($requestBytes)) || $requestBytes!=0 ||
        !(is_int($uploadBytes)||is_float($uploadBytes)) || $uploadBytes!=0) return null;
    return new \AchBot\Telegram\Response\PreSendFailure($errno);
}

/** The form and multipart contracts share only their common cURL policy. */
function configurePostTransport($ch): void {
    curl_setopt($ch,CURLOPT_HTTPHEADER,['Expect:']);
    curl_setopt($ch,CURLOPT_HTTP_VERSION,CURL_HTTP_VERSION_1_1);
    curl_setopt($ch,CURLOPT_NOSIGNAL,true);
    curl_setopt($ch,CURLOPT_DNS_CACHE_TIMEOUT,300);
    if (defined('CURLOPT_DNS_SERVERS'))
        curl_setopt($ch,CURLOPT_DNS_SERVERS,'1.1.1.1,9.9.9.9,8.8.8.8');
    if (defined('CURLOPT_TCP_KEEPALIVE'))
        curl_setopt($ch,CURLOPT_TCP_KEEPALIVE,1);
    if (defined('CURLOPT_TCP_KEEPIDLE'))
        curl_setopt($ch,CURLOPT_TCP_KEEPIDLE,30);
    if (defined('CURLOPT_TCP_KEEPINTVL'))
        curl_setopt($ch,CURLOPT_TCP_KEEPINTVL,15);
}

/** Capture the same last-operation counters before releasing the handle. */
function executePostTransport($ch): array {
    $begin=hrtime(true);
    $res=curl_exec($ch);
    $elapsed=(hrtime(true)-$begin)/1_000_000;
    $errno=curl_errno($ch);
    $http=(int)curl_getinfo($ch,CURLINFO_RESPONSE_CODE);
    $timing=timings($ch);
    $ctx=diagnosticContext();
    $notSent=isset($ctx['followup_id']) || isset($ctx['delivery_part']) || isset($ctx['broadcast_id'],$ctx['broadcast_recipient'])
        ?knownPreSendFailure($errno,$http,curl_getinfo($ch,CURLINFO_REQUEST_SIZE),curl_getinfo($ch,CURLINFO_SIZE_UPLOAD)):null;
    return [$res,$elapsed,$errno,$http,$timing,$notSent];
}

/** Both PHP native upload carriers retain their multipart semantics. */
function isUpload(mixed $value): bool {
    return $value instanceof CURLFile || $value instanceof \CURLStringFile;
}

function requestOnce($botToken,$runtimeDir,$method,$datas=[]) {
    if (is_array($datas)) $datas=richWirePayload($datas);
    $url=endpointUrl($botToken,$method);
    $ch=curl_init();
    curl_setopt($ch,CURLOPT_URL,$url);
    curl_setopt($ch,CURLOPT_POST,true);
    $hasFile=false;
    if (is_array($datas))
        foreach ($datas as $v) if (isUpload($v)) {$hasFile=true;break;}
    curl_setopt($ch,CURLOPT_POSTFIELDS,$hasFile?$datas:http_build_query($datas,'','&'));
    curl_setopt($ch,CURLOPT_RETURNTRANSFER,true);
    curl_setopt($ch,CURLOPT_TIMEOUT,10);
    curl_setopt($ch,CURLOPT_CONNECTTIMEOUT,5);
    configurePostTransport($ch);

    [$res,$elapsed,$errno,$http,$timing,$notSent]=executePostTransport($ch);
    unset($ch); // PHP 8.5: curl_close() is deprecated and has no effect.
    $decoded=is_string($res)&&$res!==''?json_decode($res):null;
    logResult($runtimeDir,$method,$timing,$http,$errno,$elapsed,$decoded,$hasFile);
    // A proven pre-request failure can retry without a duplicate send.
    if ($notSent!==null) return $notSent;
    if ($errno!==0) return null;
    $context=diagnosticContext();
    if (isset($context['delivery_part']) || isset($context['followup_id']) || isset($context['broadcast_id'],$context['broadcast_recipient']) ||
        \AchBot\Telegram\Response\deliveryOutcome($decoded)['result'] !== 'unknown')
        return \AchBot\Telegram\Response\deliveryTransportResponse($decoded,$http,$errno);
    return $decoded;
}

function sendFileOnce($botToken,$runtimeDir,$method,$datas=[],int $timeout=20) {
    if (is_array($datas)) $datas=richWirePayload($datas);
    $url=endpointUrl($botToken,$method);
    if (isset($datas['reply_markup'])&&is_array($datas['reply_markup']))
        $datas['reply_markup']=json_encode($datas['reply_markup'],JSON_UNESCAPED_UNICODE);
    $ch=curl_init();
    curl_setopt($ch,CURLOPT_URL,$url);
    curl_setopt($ch,CURLOPT_POST,true);
    curl_setopt($ch,CURLOPT_RETURNTRANSFER,true);
    curl_setopt($ch,CURLOPT_POSTFIELDS,$datas);
    curl_setopt($ch,CURLOPT_TIMEOUT,$timeout);
    curl_setopt($ch,CURLOPT_CONNECTTIMEOUT,8);
    configurePostTransport($ch);
    [$res,$elapsed,$errno,$http,$timing,$notSent]=executePostTransport($ch);
    unset($ch); // PHP 8.5: curl_close() is deprecated and has no effect.
    $decoded=is_string($res)&&$res!==''?json_decode($res,true):null;
    logResult($runtimeDir,$method,$timing,$http,$errno,$elapsed,$decoded,true);
    if ($notSent!==null) return $notSent;
    if ($errno!==0) return false;
    if (\AchBot\Telegram\Response\deliveryOutcome($decoded)['result'] !== 'unknown')
        return \AchBot\Telegram\Response\deliveryTransportResponse($decoded,$http,$errno) ?? false;
    // Legacy sendFile callers receive json_decode(..., true) as-is when
    // truthy, including unusual scalar JSON. Do not narrow its contract.
    return $decoded ?: false;
}

/** Bot API structured rich parameters are JSON objects, not form subkeys.
 * Accept native arrays/objects or already-serialized JSON. Do not apply
 * regular-text conversion, a version gate, or a second transport.
 */
function richWirePayload(array $payload): array {
    if (!array_key_exists('rich_message',$payload)) return $payload;
    $rich=$payload['rich_message']??null;
    if (is_array($rich) || $rich instanceof \stdClass) {
        $content=(array)$rich;
        $formats=array_intersect(['html','markdown','blocks'],array_keys($content));
        if (count($formats)!==1) throw new \InvalidArgumentException('telegram_rich_content_requires_one_format');
    }
    // Includes native media/block entities, reply parameters, markup and
    // future structured options. Preserve actual multipart attachments.
    foreach ($payload as $name=>$value) {
        // Match form encoding for optional fields and explicit false in
        // multipart too: cURL otherwise sends null/false as empty strings.
        if ($value===null) unset($payload[$name]);
        elseif (is_bool($value)) $payload[$name]=(int)$value;
        elseif (is_array($value) || (is_object($value) && !isUpload($value)))
            $payload[$name]=json_encode($value,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR);
    }
    return $payload;
}

/** A single presentation boundary also covers direct bot() and Cron sends. */
function request($botToken,$runtimeDir,$method,$datas=[]) {
    if (!is_array($datas)) return requestOnce($botToken,$runtimeDir,$method,$datas);
    require_once __DIR__ . '/Presentation.php';
    return \AchBot\Telegram\Presentation\dispatch(
        $method, $datas,
        static fn(array $payload) => requestOnce($botToken,$runtimeDir,$method,$payload)
    );
}

/** Multipart requests use the same opt-in presentation and fallback rules. */
function sendFile($botToken,$runtimeDir,$method,$datas=[],int $timeout=20) {
    if (!is_array($datas)) return sendFileOnce($botToken,$runtimeDir,$method,$datas,$timeout);
    require_once __DIR__ . '/Presentation.php';
    return \AchBot\Telegram\Presentation\dispatch(
        $method, $datas,
        static fn(array $payload) => sendFileOnce($botToken,$runtimeDir,$method,$payload,$timeout)
    );
}
