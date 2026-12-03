<?php
/** Isolated current-runtime Telegram transport privacy regression.
 * Run with php -n: all curl calls are synthetic and cannot contact Telegram.
 */
if (PHP_SAPI !== 'cli' || extension_loaded('curl')) {
    fwrite(STDERR, "Run only with PHP CLI -n, without cURL.\n");
    exit(3);
}

$curlConstants = [
    'CURLOPT_URL', 'CURLOPT_POST', 'CURLOPT_POSTFIELDS', 'CURLOPT_RETURNTRANSFER',
    'CURLOPT_TIMEOUT', 'CURLOPT_CONNECTTIMEOUT', 'CURLOPT_IPRESOLVE',
    'CURL_IPRESOLVE_V4', 'CURLOPT_HTTPHEADER', 'CURLOPT_HTTP_VERSION',
    'CURL_HTTP_VERSION_1_1', 'CURLOPT_NOSIGNAL', 'CURLOPT_DNS_CACHE_TIMEOUT',
    'CURLINFO_RESPONSE_CODE', 'CURLINFO_REQUEST_SIZE', 'CURLINFO_SIZE_UPLOAD',
];
$optionalCurl=['CURLOPT_DNS_SERVERS','CURLOPT_TCP_KEEPALIVE','CURLOPT_TCP_KEEPIDLE',
    'CURLOPT_TCP_KEEPINTVL','CURLINFO_NAMELOOKUP_TIME','CURLINFO_CONNECT_TIME',
    'CURLINFO_APPCONNECT_TIME','CURLINFO_TOTAL_TIME'];
if (!in_array('--without-optional-curl',$argv,true)) $curlConstants=array_merge($curlConstants,$optionalCurl);
foreach ($curlConstants as $i => $name) {
    if (!defined($name)) {
        define($name, 1000 + $i);
    }
}
$GLOBALS['owned_curl_mode'] = 'success';

class CURLFile {
    public function __construct(public string $name) {}
}
function curl_init() {
    $GLOBALS['owned_curl_options'] = [];
    $GLOBALS['owned_curl_trace']=[['init']];
    return (object)['mock'=>true];
}
function curl_setopt($handle, $option, $value) {
    $GLOBALS['owned_curl_options'][$option] = $value;
    $GLOBALS['owned_curl_trace'][]=['setopt',$option,$value];
    return true;
}
function curl_close($handle) {}
function curl_errno($handle) {
    $GLOBALS['owned_curl_trace'][]=['errno'];
    $mode=$GLOBALS['owned_curl_mode'];
    if (str_starts_with($mode,'journal_presend_'))
        return $mode==='journal_presend_timeout'?28:6;
    return str_contains($mode, 'curl_error') ? 28 : 0;
}
function curl_error($handle) { return 'PRIVATE-TRANSPORT-ERROR-SENTINEL'; }
function curl_getinfo($handle, $opt) {
    $GLOBALS['owned_curl_trace'][]=['getinfo',$opt];
    foreach (['CURLINFO_NAMELOOKUP_TIME'=>0.012,'CURLINFO_CONNECT_TIME'=>0.023,
        'CURLINFO_APPCONNECT_TIME'=>0.034,'CURLINFO_TOTAL_TIME'=>0.045] as $name=>$seconds)
        if (defined($name) && $opt===constant($name)) return $seconds;
    $mode=$GLOBALS['owned_curl_mode'];
    if ($opt===CURLINFO_REQUEST_SIZE || $opt===CURLINFO_SIZE_UPLOAD) {
        $request=$opt===CURLINFO_REQUEST_SIZE;
        return match($mode) {
            'journal_presend_request_bytes'=>$request?12:0.0,
            'journal_presend_upload_bytes'=>$request?0:1.0,
            'journal_presend_missing_request'=>$request?false:0.0,
            'journal_presend_missing_upload'=>$request?0:false,
            'journal_presend_malformed_request'=>$request?'0':0.0,
            'journal_presend_malformed_upload'=>$request?0:null,
            default=>$request?0:0.0,
        };
    }
    if ($opt!==CURLINFO_RESPONSE_CODE) throw new RuntimeException('Unexpected cURL info option');
    if (str_starts_with($mode,'journal_presend_'))
        return $mode==='journal_presend_http_response'?200:0;
    return match($mode) {
        'request_http_500','file_http_500','journal_conflict_429','journal_conflict_ack'=>500,
        'entities_400'=>400,'blocked_403'=>403,
        'rate_429','journal_rate_429'=>429,'journal_conflict_entities','plain_conflict_entities','file_conflict_entities'=>503,default=>200,
    };
}
function curl_exec($handle) {
    $GLOBALS['owned_curl_trace'][]=['exec'];
    $mode=$GLOBALS['owned_curl_mode'];
    if (curl_errno($handle)!==0) { return false; }
    if (str_contains($mode, 'http_500')) {
        return '{"ok":false,"description":"PRIVATE-TELEGRAM-RESPONSE-SENTINEL"}';
    }
    if (in_array($mode,['journal_rate_429','journal_conflict_429'],true)) {
        return '{"ok":false,"error_code":429,"description":"Too Many Requests","parameters":{"retry_after":7}}';
    }
    if (str_ends_with($mode,'conflict_entities')) return '{"ok":false,"error_code":400,"description":"can\'t parse entities"}';
    if ($mode==='rate_429') {
        return '{"ok":false,"error_code":429,"parameters":{"retry_after":7}}';
    }
    if ($mode==='entities_400') {
        return '{"ok":false,"error_code":400,"description":"Bad Request: can\'t parse entities in PRIVATE-CUSTOMER-ERROR-AND-SQLSTATE-SENTINEL"}';
    }
    if ($mode==='blocked_403') {
        return '{"ok":false,"error_code":403,"description":"Forbidden: bot was blocked by the user"}';
    }
    if ($mode==='empty') return '';
    if ($mode==='invalid_json') return '{';
    if ($mode==='false_json') return 'false';
    if ($mode==='zero_json') return '0';
    if ($mode==='scalar_file' || $mode==='scalar_request')
        return '"synthetic-unusual-telegram-scalar"';
    return '{"ok":true,"result":{"message_id":10}}';
}

require dirname(__DIR__) . '/src/Telegram/Transport.php';

$runtime=sys_get_temp_dir().'/achbot-telegram-log-'.bin2hex(random_bytes(8));
if (!mkdir($runtime,0700)) {
    throw new RuntimeException('Could not create owned test directory');
}
$webLog=$runtime.'/private-webhook.log';
$cronLog=$runtime.'/private-cron.log';
$oldErrorLog=ini_get('error_log');
$payload=[
    'chat_id'=>'PRIVATE-USER-ID-SENTINEL',
    'text'=>'PRIVATE-CUSTOMER-ERROR-AND-SQLSTATE-SENTINEL',
    'api_key'=>'PRIVATE-MERCHANT-KEY-SENTINEL',
    'document'=>'PRIVATE-FILE-PATH-SENTINEL',
];
$cases=[
    ['request_curl_error','request',true],
    ['request_http_500','request',true],
    ['rate_429','request',true],
    ['entities_400','request',true],
    ['blocked_403','file',true],
    ['financial_success','request',true],
    ['cron_sink_429','request',true],
    ['scalar_request','request',true],
    ['scalar_file','file',true],
    ['file_curl_error','file',true],
    ['file_http_500','file',true],
    ['success','request',false],
    ['success','file',false],
    ['journal_success','request',true],
    ['journal_rate_429','request',true],
    ['journal_conflict_429','request',true],
    ['journal_conflict_ack','request',true],
    ['journal_conflict_entities','request',true],
    ['plain_conflict_entities','request',true],
    ['file_conflict_entities','file',true],
];
// Both form and multipart must consult the real wire counters. An unknown
// transport outcome must not become a retryable local failure.
foreach (['zero','request_bytes','upload_bytes','missing_request','missing_upload',
          'malformed_request','malformed_upload','http_response','timeout'] as $variant)
    foreach (['request','file'] as $kind)
        $cases[]=['journal_presend_'.$variant,$kind,true];
$passed=0;$paired=[];
try {
    foreach ($cases as [$mode,$kind,$mustLog]) {
        $log=$mode==='cron_sink_429'?$cronLog:$webLog;
        ini_set('error_log',$log);
        $GLOBALS['owned_curl_mode']=match($mode) {
            'financial_success'=>'success', 'cron_sink_429'=>'rate_429',default=>$mode,
        };
        foreach ([$webLog,$cronLog] as $path) if (is_file($path)) unlink($path);
        $GLOBALS['achbotTelegramDiagnosticContext']=$mode==='financial_success'
            ? ['pay_id'=>1234,'delivery_ordinal'=>1,'delivery_attempt'=>2,'delivery_actor'=>9014]
            : (str_starts_with($mode,'journal_')?['service_operation_id'=>456,'delivery_id'=>789,'delivery_part'=>2,'delivery_attempt'=>3]:null);
        $result=$kind==='request'
            ? \AchBot\Telegram\Transport\request('PRIVATE-BOT-TOKEN-SENTINEL',
                $runtime,'sendMessage',$payload)
            : \AchBot\Telegram\Transport\sendFile('PRIVATE-BOT-TOKEN-SENTINEL',
                $runtime,'sendDocument',$payload);
        if ($kind==='file' && ($GLOBALS['owned_curl_options'][CURLOPT_TIMEOUT]??null)!==20)
            throw new RuntimeException('Ordinary file timeout changed');
        // Let libcurl select a working address family on IPv4-only and dual-stack hosts.
        if (array_key_exists(CURLOPT_IPRESOLVE, $GLOBALS['owned_curl_options'])) {
            throw new RuntimeException('Telegram transport forced an IP family: '.$mode);
        }
        if (str_starts_with($mode,'journal_presend_')) {
            if ($mode==='journal_presend_zero') {
                if (!($result instanceof \AchBot\Telegram\Response\PreSendFailure) ||
                    $result->errno!==6 ||
                    \AchBot\Telegram\Response\deliveryOutcome($result)['result']!=='local_failed')
                    throw new RuntimeException('Proven nonapplication lost: '.$kind);
            } elseif ($result!==($kind==='request'?null:false)) {
                throw new RuntimeException('Uncertain transport classified as retryable: '.$mode.' '.$kind);
            }
        } elseif (str_contains($mode,'curl_error')) {
            if ($result!==($kind==='request' ? null : false)) {
                throw new RuntimeException('cURL error contract drift: '.$mode);
            }
        } elseif (str_starts_with($mode,'journal_conflict_') || str_ends_with($mode,'conflict_entities')) {
            if ($result!==($kind==='request'?null:false)) throw new RuntimeException('Contradictory HTTP response certified: '.$mode);
        } elseif ($mode==='journal_rate_429') {
            if (\AchBot\Telegram\Response\deliveryOutcome($result)!==['result'=>'rejected','code'=>429,'retry_after'=>7])
                throw new RuntimeException('Confirmed rate limit lost');
        } elseif (in_array($mode,['scalar_request','scalar_file'],true)) {
            if ($result!=='synthetic-unusual-telegram-scalar')
                throw new RuntimeException('Legacy scalar response contract drift: '.$mode);
        } elseif ($kind==='request') {
            if (!is_object($result) || ($result->ok ?? null)!==in_array($mode,['success','financial_success','journal_success'],true)) {
                throw new RuntimeException('Telegram response object contract drift: '.$mode);
            }
        } elseif (!is_array($result) ||
            ($result['ok']??null)!==in_array($mode,['success','financial_success','journal_success'],true)) {
            throw new RuntimeException('Telegram file response contract drift: '.$mode);
        }

        if ($mustLog) {
            if (!is_file($log)) {
                throw new RuntimeException('Missing diagnostic log for '.$mode);
            }
            $content=file_get_contents($log);
            if (!str_contains($content,'"event":"achbot.telegram.transport"') ||
                !str_contains($content,'"method":"send') ||
                !str_contains($content,'"duration_ms":') ||
                !str_contains($content,'"request_id":') ||
                !str_contains($content,'"curl_errno":') ||
                !str_contains($content,'"http_status":') ||
                !str_contains($content,'"reason":')) {
                throw new RuntimeException('Missing structured transport identity and diagnostics: '.$mode);
            }
            $json=substr($content,strpos($content,'{'));
            $item=json_decode($json,true,512,JSON_THROW_ON_ERROR);
            if (in_array($mode,['rate_429','cron_sink_429'],true) &&
                ($item['retry_after']??null)!==7)
                throw new RuntimeException('Missing Telegram retry_after');
            if ($mode==='request_curl_error' && ($item['curl_errno']??null)!==28)
                throw new RuntimeException('Missing numeric cURL reason');
            if ($mode==='entities_400' && ($item['telegram_error_code']??null)!==400 ||
                $mode==='entities_400' && ($item['telegram_reason']??null)!=='entities_invalid')
                throw new RuntimeException('Missing precise Telegram entity rejection');
            if ($mode==='blocked_403' && ($item['telegram_error_code']??null)!==403 ||
                $mode==='blocked_403' && ($item['telegram_reason']??null)!=='bot_blocked')
                throw new RuntimeException('Missing Telegram blocked-user classification');
            if ($mode==='financial_success') {
                foreach (['pay_id'=>1234,'delivery_ordinal'=>1,'delivery_attempt'=>2,
                          'delivery_actor'=>9014,'telegram_message_id'=>10] as $key=>$value)
                    if (($item[$key]??null)!==$value)
                        throw new RuntimeException('Payment correlation missing '.$key);
                if (($item['telegram_ok']??null)!==true)
                    throw new RuntimeException('ACK not recorded for financial customer send');
            } elseif (str_starts_with($mode,'journal_')) {
                foreach (['service_operation_id'=>456,'delivery_id'=>789,'delivery_part'=>2,'delivery_attempt'=>3] as $key=>$value)
                    if (($item[$key]??null)!==$value) throw new RuntimeException('Part correlation missing '.$key);
            } elseif (isset($item['pay_id']) || isset($item['delivery_actor']) || isset($item['delivery_part'])) {
                throw new RuntimeException('Unrelated Telegram call inherited delivery context');
            }
            if ($mode==='cron_sink_429' && is_file($webLog))
                throw new RuntimeException('Cron fixture wrote into webhook sink');
            foreach ([
                'PRIVATE-BOT-TOKEN-SENTINEL',
                'PRIVATE-USER-ID-SENTINEL',
                'PRIVATE-CUSTOMER-ERROR-AND-SQLSTATE-SENTINEL',
                'PRIVATE-MERCHANT-KEY-SENTINEL',
                'PRIVATE-FILE-PATH-SENTINEL',
                'PRIVATE-TELEGRAM-RESPONSE-SENTINEL',
                'PRIVATE-TRANSPORT-ERROR-SENTINEL'
            ] as $sensitive) {
                if (str_contains($content, $sensitive)) {
                    throw new RuntimeException('Sensitive transport data leaked: '.$mode);
                }
            }
        } elseif (is_file($log)) {
            throw new RuntimeException('Successful synthetic Telegram call produced error log');
        }
        $passed++;
    }
    $GLOBALS['owned_curl_mode']='success';
    $GLOBALS['achbotTelegramDiagnosticContext']=null;
    \AchBot\Telegram\Transport\sendFile('PRIVATE-BOT-TOKEN-SENTINEL',$runtime,'sendDocument',$payload,150);
    if (($GLOBALS['owned_curl_options'][CURLOPT_TIMEOUT]??null)!==150)
        throw new RuntimeException('Backup-specific timeout not applied to multipart');
    \AchBot\Telegram\Transport\sendFile('PRIVATE-BOT-TOKEN-SENTINEL',$runtime,'sendDocument',$payload);
    if (($GLOBALS['owned_curl_options'][CURLOPT_TIMEOUT]??null)!==20)
        throw new RuntimeException('Backup timeout leaked into ordinary uploads');
    $passed+=2;
    // Use the actual single-attempt methods to prove exact curl call order,
    // encoded payload, response type, and diagnostic envelope separately
    // from the existing presentation/transport acceptance above.
    $specs=[
        ['form','request','success',['chat_id'=>123,'text'=>'a b&+','reply_markup'=>['inline_keyboard'=>[]]],10,5,null,'object'],
        ['form_with_file','request','success',['chat_id'=>123,'document'=>new CURLFile('/synthetic/file')],10,5,null,'object'],
        ['multipart','file','success',['chat_id'=>123,'document'=>new CURLFile('/synthetic/file'),'reply_markup'=>['inline_keyboard'=>[]]],20,8,null,'array'],
        ['multipart_custom','file','success',['chat_id'=>123,'document'=>'file-id'],150,8,null,'array'],
        ['form_empty','request','empty',[],10,5,null,'NULL'],
        ['file_invalid','file','invalid_json',[],20,8,null,'boolean'],
        ['form_false','request','false_json',[],10,5,null,'boolean'],
        ['form_zero','request','zero_json',[],10,5,null,'integer'],
        ['file_zero','file','zero_json',[],20,8,null,'boolean'],
        ['form_scalar','request','scalar_request',[],10,5,null,'string'],
        ['file_scalar','file','scalar_file',[],20,8,null,'string'],
        ['journal_form','request','journal_presend_zero',[],10,5,['delivery_part'=>1],'object'],
        ['journal_file','file','journal_presend_zero',[],20,8,['followup_id'=>7],'object'],
        ['journal_uncertain','request','journal_presend_missing_request',[],10,5,['delivery_part'=>1],'NULL'],
        ['journal_file_uncertain','file','journal_presend_upload_bytes',[],20,8,['followup_id'=>7],'boolean'],
        ['journal_reject','request','journal_rate_429',[],10,5,['delivery_part'=>1],'object'],
        ['journal_conflict','file','file_conflict_entities',[],20,8,['followup_id'=>7],'boolean'],
    ];
    foreach ($specs as [$label,$kind,$mode,$input,$timeout,$connect,$context,$expectedType]) {
        ini_set('error_log',$webLog);
        if (is_file($webLog)) unlink($webLog);
        $GLOBALS['owned_curl_mode']=$mode;
        $GLOBALS['achbotTelegramDiagnosticContext']=$context;
        $method=$kind==='file'?'sendDocument':'sendMessage';
        $result=$kind==='file'
            ?\AchBot\Telegram\Transport\sendFileOnce('SYNTHETIC-TOKEN',$runtime,$method,$input,$timeout)
            :\AchBot\Telegram\Transport\requestOnce('SYNTHETIC-TOKEN',$runtime,$method,$input);
        if (gettype($result)!==$expectedType) throw new RuntimeException('focused_result_type_'.$label);
        $payloadExpected=$input;
        $file=$kind==='file'||$label==='form_with_file';
        if ($kind==='file' && isset($payloadExpected['reply_markup']))
            $payloadExpected['reply_markup']='{"inline_keyboard":[]}';
        if (!$file) $payloadExpected=http_build_query($input,'','&');
        $head=[['init'],['setopt',CURLOPT_URL,'https://api.telegram.org/botSYNTHETIC-TOKEN/'.$method],
            ['setopt',CURLOPT_POST,true]];
        $fields=['setopt',CURLOPT_POSTFIELDS,$payloadExpected];
        $return=['setopt',CURLOPT_RETURNTRANSFER,true];
        $trace=array_merge($head,$kind==='file'?[$return,$fields]:[$fields,$return],[
            ['setopt',CURLOPT_TIMEOUT,$timeout],['setopt',CURLOPT_CONNECTTIMEOUT,$connect],
            ['setopt',CURLOPT_HTTPHEADER,['Expect:']],['setopt',CURLOPT_HTTP_VERSION,CURL_HTTP_VERSION_1_1],
            ['setopt',CURLOPT_NOSIGNAL,true],['setopt',CURLOPT_DNS_CACHE_TIMEOUT,300]]);
        foreach (['CURLOPT_DNS_SERVERS'=>'1.1.1.1,9.9.9.9,8.8.8.8','CURLOPT_TCP_KEEPALIVE'=>1,
            'CURLOPT_TCP_KEEPIDLE'=>30,'CURLOPT_TCP_KEEPINTVL'=>15] as $name=>$v)
            if (defined($name)) $trace[]=['setopt',constant($name),$v];
        array_push($trace,['exec'],['errno'],['errno'],['getinfo',CURLINFO_RESPONSE_CODE]);
        foreach (['CURLINFO_NAMELOOKUP_TIME','CURLINFO_CONNECT_TIME','CURLINFO_APPCONNECT_TIME','CURLINFO_TOTAL_TIME'] as $name)
            if (defined($name)) $trace[]=['getinfo',constant($name)];
        if ($context!==null) array_push($trace,['getinfo',CURLINFO_REQUEST_SIZE],['getinfo',CURLINFO_SIZE_UPLOAD]);
        if ($GLOBALS['owned_curl_trace']!==$trace) throw new RuntimeException('focused_curl_trace_'.$label);
        $log=null;
        if (is_file($webLog)) {
            $content=file_get_contents($webLog);
            $log=json_decode(substr($content,strpos($content,'{')),true,512,JSON_THROW_ON_ERROR);
            if (!preg_match('/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$/D',$log['timestamp_utc']) ||
                !preg_match('/^[0-9a-f]{16}$/D',$log['request_id']) ||
                !is_numeric($log['duration_ms']) || $log['duration_ms']<0 ||
                $log['instance']!==basename($runtime))
                throw new RuntimeException('focused_diagnostic_identity_'.$label);
            unset($log['timestamp_utc'],$log['request_id'],$log['duration_ms'],$log['instance']);
            if ($log['format']!==($file?'multipart':'form')) throw new RuntimeException('focused_format_'.$label);
            foreach (['dns_ms'=>12,'connect_ms'=>23,'tls_ms'=>34,'total_ms'=>45] as $k=>$v)
                if (defined('CURLINFO_TOTAL_TIME') ? ($log[$k]??null)!=$v : isset($log[$k]))
                    throw new RuntimeException('focused_timing_'.$label);
        } elseif ($context!==null || $mode!=='success') throw new RuntimeException('focused_missing_log_'.$label);
        $paired[$label]=['trace'=>$GLOBALS['owned_curl_trace'],'type'=>gettype($result),
            'class'=>is_object($result)?get_class($result):null,'result'=>$result,'log'=>$log];
        $passed++;
    }

    // Exercise the real request entrypoints down to their cURL wire fields.
    // The synthetic transport never contacts Telegram.
    $rich=['html'=>'<h2>PRIVATE-RICH-CONTENT-SENTINEL</h2><table><tr><td>fixture</td></tr></table>','is_rtl'=>true];
    $richInput=['chat_id'=>123,'rich_message'=>$rich,'reply_markup'=>['inline_keyboard'=>[]],
        'reply_parameters'=>['message_id'=>44]];
    foreach (['request','requestOnce','sendFile','sendFileOnce'] as $entry) {
        $file=str_starts_with($entry,'sendFile');
        $input=$richInput;
        if ($file) {
            $input['rich_message']['media']=[['id'=>'qa','media'=>['type'=>'document','media'=>'attach://qa']]];
            $input['qa']=new CURLFile('/synthetic/rich-document');
        }
        $GLOBALS['owned_curl_mode']='success';
        $GLOBALS['achbotTelegramDiagnosticContext']=null;
        $fn='\\AchBot\\Telegram\\Transport\\'.$entry;
        $res=$fn('PRIVATE-BOT-TOKEN-SENTINEL',$runtime,'sendRichMessage',$input);
        $wire=$GLOBALS['owned_curl_options'][CURLOPT_POSTFIELDS];
        if (!$file) parse_str($wire,$wire);
        if (json_decode($wire['rich_message'],true)!==$input['rich_message'] ||
            json_decode($wire['reply_markup'],true)!==$input['reply_markup'] ||
            json_decode($wire['reply_parameters'],true)!==$input['reply_parameters'] ||
            ($file && $wire['qa']!==$input['qa']))
            throw new RuntimeException('rich_actual_wire_serialization_'.$entry);
        if (($GLOBALS['owned_curl_options'][CURLOPT_URL]??null)!=='https://api.telegram.org/botPRIVATE-BOT-TOKEN-SENTINEL/sendRichMessage')
            throw new RuntimeException('rich_actual_wire_method_'.$entry);
        if (($file && !is_array($res))||(!$file && !is_object($res)))
            throw new RuntimeException('rich_actual_wire_return_'.$entry);
        $passed++;
    }
    // Unspecified optionals and false must not become empty multipart
    // fields. Keep the same semantics through both transport styles.
    require_once dirname(__DIR__).'/src/Telegram/Messages.php';
    foreach ([false,true] as $file) {
        $request=static fn($method,$data)=>\AchBot\Telegram\Transport\request(
            'PRIVATE-BOT-TOKEN-SENTINEL',$runtime,$method,$data);
        $options=['disable_notification'=>false,'protect_content'=>true];
        if ($file) $options['qa']=new CURLFile('/synthetic/rich-document');
        $res=\AchBot\Telegram\Messages\sendRichMessage($request,123,$rich,null,null,$options);
        $wire=$GLOBALS['owned_curl_options'][CURLOPT_POSTFIELDS];
        if (!$file) parse_str($wire,$wire);
        if (array_key_exists('reply_markup',$wire) ||
            (string)($wire['disable_notification']??'')!=='0' ||
            (string)($wire['protect_content']??'')!=='1' ||
            ($file && $wire['qa']!==$options['qa']) ||
            ($res->ok??null)!==true)
            throw new RuntimeException('rich_optional_fields_and_multipart_boolean');
        $passed++;
    }
    ini_set('error_log',$webLog);
    if (is_file($webLog)) unlink($webLog);
    $GLOBALS['owned_curl_mode']='request_curl_error';
    $res=\AchBot\Telegram\Transport\request('PRIVATE-BOT-TOKEN-SENTINEL',$runtime,'sendRichMessage',$richInput);
    if ($res!==null||!is_file($webLog)||str_contains(file_get_contents($webLog),'PRIVATE-RICH-CONTENT-SENTINEL'))
        throw new RuntimeException('rich_uncertain_result_or_private_content_leak');
    $passed++;
} finally {
    unset($GLOBALS['achbotTelegramDiagnosticContext']);
    ini_set('error_log',(string)$oldErrorLog);
    foreach ([$webLog,$cronLog] as $path) if (is_file($path)) unlink($path);
    rmdir($runtime);
}
echo json_encode(['complete'=>true,'cases'=>$passed,'network_requests'=>0,
                  'raw_payload_log_records'=>0,'php'=>PHP_VERSION_ID]+(in_array('--focused-report',$argv,true)
    ?['optional_curl'=>defined('CURLOPT_DNS_SERVERS'),'focused'=>$paired]:[]), JSON_THROW_ON_ERROR);
