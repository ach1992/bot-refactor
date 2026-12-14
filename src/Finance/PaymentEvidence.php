<?php
/** AChBot existing authenticated payment APIs and durable evidence boundary.
 * No settlement, UI, provider fulfilment, or production bootstrap belongs here.
 */
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {
    http_response_code(404); exit;
}
require_once __DIR__.'/../Diagnostics/EventLog.php';

function achbotPaymentEvidenceSettingFields(): array {
    return ['smsApiUrl','smsApiToken','smsApiProvider',
        'smsApiSender','smsApiMobileSource','smsApiRuleId','smsApiBankKey',
        'smsApiTimezone','smsApiCalendar','giftApiUrl','giftApiKeyId',
        'giftApiSecret','giftApiAmountUnit',
        'giftApiGameKey','giftApiValueId'];
}
function achbotPaymentEvidenceInteger($value,bool $zero=false): ?int {
    if (!is_int($value) && !is_string($value)) return null;
    $text=(string)$value;
    if (!preg_match($zero?'/\A(?:0|[1-9][0-9]*)\z/D':'/\A[1-9][0-9]*\z/D',$text))
        return null;
    $n=filter_var($text,FILTER_VALIDATE_INT);
    return $n===false?null:$n;
}
function achbotPaymentEvidenceBaseUrl(string $value,string $method): ?string {
    $u=parse_url($value);
    if (!is_array($u) || isset($u['user']) || isset($u['pass']) ||
        isset($u['query']) || isset($u['fragment']) ||
        !isset($u['scheme'],$u['host']) || preg_match('/[\x00-\x20\x7f]/',$value))
        return null;
    $test=defined('ACHBOT_PAYMENT_EVIDENCE_TEST_TRANSPORT') &&
        ACHBOT_PAYMENT_EVIDENCE_TEST_TRANSPORT===true &&
        strtolower($u['host'])==='127.0.0.1' && $u['scheme']==='http';
    if (!$test && (strtolower($u['scheme'])!=='https' ||
        filter_var($value,FILTER_VALIDATE_URL)===false)) return null;
    if (!$test && isset($u['port']) && (int)$u['port']!==443) return null;
    $path=rtrim((string)($u['path']??''),'/');
    $suffix=$method==='bank_transfer'?'/wp-json/ach-pay-manager/v1':'/wp-json/ach-gcw/v2';
    if (!str_ends_with($path,$suffix) || str_contains($path,'..') ||
        str_contains($path,'\\') || str_contains($path,'%')) return null;
    return strtolower($u['scheme']).'://'.strtolower($u['host']).
        (isset($u['port'])?':'.(int)$u['port']:'').$path;
}
function achbotPaymentEvidenceNormalizeSetting(string $field,string $input): ?string {
    if (!in_array($field,achbotPaymentEvidenceSettingFields(),true)) return null;
    $value=trim($input);
    if ($value==='/clear' || $value==='') return '';
    if (strlen($value)>2048 || preg_match('/[\x00-\x1f\x7f]/',$value)) return null;
    if ($field==='smsApiUrl' || $field==='giftApiUrl')
        return achbotPaymentEvidenceBaseUrl($value,$field==='smsApiUrl'?'bank_transfer':'gift_card');
    if (in_array($field,['smsApiRuleId','giftApiValueId'],true)) {
        $n=achbotPaymentEvidenceInteger($value);
        if ($n===null)
            return null;
        return (string)$n;
    }
    if ($field==='smsApiTimezone') {
        return in_array($value,DateTimeZone::listIdentifiers(),true) || $value==='UTC'
            ? $value:null;
    }
    $enums=['smsApiCalendar'=>['gregorian','jalali'],
        'giftApiAmountUnit'=>['toman','rial']];
    if (isset($enums[$field])) return in_array($value,$enums[$field],true)?$value:null;
    if (in_array($field,['smsApiBankKey','giftApiGameKey','giftApiKeyId'],true) &&
        !preg_match('/\A[A-Za-z0-9_.:-]{1,120}\z/D',$value)) return null;
    return strlen($value)<=512?$value:null;
}
function achbotPaymentEvidenceKey(): string {
    $secret=$GLOBALS['telegramWebhookSecret']??null;
    if (!is_string($secret) || strlen($secret)<16 || strlen($secret)>256 ||
        !preg_match('/\A[A-Za-z0-9_-]+\z/D',$secret))
        throw new RuntimeException('payment_evidence_key_unavailable');
    return hash_hmac('sha256','AChBot/payment-evidence/aead/v1',$secret,true);
}
function achbotPaymentEvidenceProtect(string $purpose,array $payload): string {
    $json=json_encode($payload,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
    if (strlen($json)>262144 || !function_exists('openssl_encrypt'))
        throw new RuntimeException('payment_evidence_protection_unavailable');
    $iv=random_bytes(12); $tag='';
    $cipher=openssl_encrypt($json,'aes-256-gcm',achbotPaymentEvidenceKey(),
        OPENSSL_RAW_DATA,$iv,$tag,'AChBot/payment-evidence/v1/'.$purpose,16);
    if (!is_string($cipher) || strlen($tag)!==16)
        throw new RuntimeException('payment_evidence_protection_failed');
    return 'achpe1:'.base64_encode($iv.$tag.$cipher);
}
function achbotPaymentEvidenceUnprotect(string $purpose,string $saved): ?array {
    try {
        if (!str_starts_with($saved,'achpe1:') || strlen($saved)>400000) return null;
        $raw=base64_decode(substr($saved,7),true);
        if (!is_string($raw) || strlen($raw)<29 || !function_exists('openssl_decrypt')) return null;
        $plain=openssl_decrypt(substr($raw,28),'aes-256-gcm',achbotPaymentEvidenceKey(),
            OPENSSL_RAW_DATA,substr($raw,0,12),substr($raw,12,16),
            'AChBot/payment-evidence/v1/'.$purpose);
        if (!is_string($plain)) return null;
        $decoded=json_decode($plain,true,32,JSON_THROW_ON_ERROR|JSON_BIGINT_AS_STRING);
        return is_array($decoded)?$decoded:null;
    } catch (Throwable $error) { return null; }
}
/** Ordinary durable content needs authenticity, not confidentiality.
 * Separate the MAC purpose from legacy AEAD; never accept this format in
 * credential/proof readers that require encrypted data. */
function achbotPaymentEvidenceAuthenticate(string $purpose,array $payload): string {
    $json=json_encode($payload,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
    $mac=hash_hmac('sha256',"AChBot/authenticated-packet/v1\0".$purpose."\0".$json,hash_hmac('sha256','AChBot/authenticated-packet/key/v1',achbotPaymentEvidenceKey(),true));
    return 'achpa1:'.$mac.':'.$json;
}
function achbotPaymentEvidenceOpenAuthenticated(string $purpose,string $saved): ?array {
    if (!str_starts_with($saved,'achpa1:') || strlen($saved)<74 || $saved[71]!==':') return null;
    $mac=substr($saved,7,64);$json=substr($saved,72);
    try {
        $expected=hash_hmac('sha256',"AChBot/authenticated-packet/v1\0".$purpose."\0".$json,hash_hmac('sha256','AChBot/authenticated-packet/key/v1',achbotPaymentEvidenceKey(),true));
        if (!hash_equals($expected,$mac)) return null;
        $body=json_decode($json,true,512,JSON_THROW_ON_ERROR|JSON_BIGINT_AS_STRING);
        return is_array($body)?$body:null;
    } catch (Throwable $e) {return null;}
}
/** Preserve the original digest used by reports, retries and historical
 * attestations. Authenticate that stable identity with the migrated bytes. */
function achbotPaymentEvidencePlainMarker(string $saved): bool {
    return str_starts_with($saved,'achpa1:') || str_starts_with($saved,'achpm1:');
}
function achbotPaymentEvidenceMigratePlain(string $purpose,string $originalDigest,array $body): string {
    if (!preg_match('/^[a-f0-9]{64}$/D',$originalDigest))
        throw new RuntimeException('original_payload_digest_invalid');
    return 'achpm1:'.achbotPaymentEvidenceAuthenticate('migration:v1:'.$originalDigest.':'.$purpose,$body);
}
function achbotPaymentEvidenceOpenPlainOriginal(string $purpose,string $saved,string $originalDigest): ?array {
    if (!preg_match('/^[a-f0-9]{64}$/D',$originalDigest)) return null;
    if (str_starts_with($saved,'achpm1:'))
        return achbotPaymentEvidenceOpenAuthenticated('migration:v1:'.$originalDigest.':'.$purpose,substr($saved,7));
    return hash_equals($originalDigest,hash('sha256',$saved))?
        achbotPaymentEvidenceOpenAuthenticated($purpose,$saved):null;
}
function achbotPaymentEvidenceSecret(array $keys,string $field): ?string {
    $saved=$keys[$field]??null;
    if (!is_string($saved)) return null;
    $data=achbotPaymentEvidenceUnprotect('setting:'.$field,$saved);
    $value=$data['value']??null;
    return is_string($value) && $value!=='' &&
        achbotPaymentEvidenceNormalizeSetting($field,$value)===$value?$value:null;
}
function achbotPaymentEvidenceSettingsValid(string $method,array $keys): bool {
    return achbotPaymentEvidenceProfile($method,$keys,
        ['smsApiVerifyState'=>'on','giftApiVerifyState'=>'on'])!==null;
}
function achbotPaymentEvidenceProfile(string $method,?array $keys=null,?array $states=null): ?array {
    $keys=$keys??($GLOBALS['paymentKeys']??[]);
    $states=$states??($GLOBALS['botState']??[]);
    if (!in_array($method,['bank_transfer','gift_card'],true)) return null;
    $prefix=$method==='bank_transfer'?'smsApi':'giftApi';
    if (($states[$prefix.'VerifyState']??'off')!=='on') return null;
    $url=$keys[$prefix.'Url']??'';
    if (!is_string($url) || ($url=achbotPaymentEvidenceBaseUrl($url,$method))===null) return null;
    $profile=['v'=>1,'review_first'=>true,'method'=>$method,'base_url'=>$url,
        'source_key'=>hash('sha256','AChBot/payment-evidence/source-slot/v1/'.$method),
        'endpoint_sha256'=>hash('sha256',$url),'filters'=>[]];
    if ($method==='bank_transfer') {
        $token=achbotPaymentEvidenceSecret($keys,'smsApiToken');
        if ($token===null) return null;
        $profile+=['token'=>$token,'timezone'=>null,'calendar'=>null];
        foreach (['Provider'=>'provider','Sender'=>'sender','MobileSource'=>'mobile_source',
                  'RuleId'=>'rule_id','BankKey'=>'bank_key'] as $setting=>$field) {
            $raw=$keys['smsApi'.$setting]??'';
            if (!is_string($raw) && !is_int($raw)) return null;
            if ((string)$raw==='') continue;
            $normal=achbotPaymentEvidenceNormalizeSetting('smsApi'.$setting,(string)$raw);
            if ($normal===null || $normal!==((string)$raw)) return null;
            $profile['filters'][$field]=$normal;
        }
        foreach (['Timezone'=>'timezone','Calendar'=>'calendar'] as $setting=>$field) {
            $raw=$keys['smsApi'.$setting]??'';
            if (!is_string($raw)) return null;
            if ($raw==='') continue;
            if (achbotPaymentEvidenceNormalizeSetting('smsApi'.$setting,$raw)!==$raw) return null;
            $profile[$field]=$raw;
        }
    } else {
        $secret=achbotPaymentEvidenceSecret($keys,'giftApiSecret');
        $keyId=$keys['giftApiKeyId']??'';
        $field='redeem_amount';
        if (isset($keys['giftApiAmountField']) && !in_array($keys['giftApiAmountField'],['','redeem_amount'],true)) return null;
        $unit=$keys['giftApiAmountUnit']??'';
        if ($secret===null || !is_string($keyId) || $keyId==='' ||
            achbotPaymentEvidenceNormalizeSetting('giftApiKeyId',$keyId)!==$keyId ||
            $field!=='redeem_amount' ||
            !in_array($unit,['rial','toman'],true)) return null;
        $profile+=['key_id'=>$keyId,'secret'=>$secret,'amount_field'=>$field,'amount_unit'=>$unit];
        foreach (['GameKey'=>'game_key','ValueId'=>'redeem_value_id'] as $setting=>$field) {
            $raw=$keys['giftApi'.$setting]??'';
            if (!is_string($raw) && !is_int($raw)) return null;
            if ((string)$raw==='') continue;
            if (achbotPaymentEvidenceNormalizeSetting('giftApi'.$setting,(string)$raw)!==(string)$raw)
                return null;
            $profile['filters'][$field]=(string)$raw;
        }
    }
    return $profile;
}
function achbotPaymentEvidencePayFingerprint(array $pay): string {
    $out=[];
    foreach (['id','hash_id','user_id','type','plan_id','server_id','order_id',
        'price','day','volume','agent_count','description','agent_bought'] as $field)
        $out[$field]=(string)($pay[$field]??'');
    // Old issued financial evidence keeps its exact historical fingerprint.
    // A new scoped quote binds its immutable metadata to every API receipt.
    if (isset($pay['addon_scope_snapshot']))
        $out['addon_scope_snapshot']=(string)$pay['addon_scope_snapshot'];
    return hash('sha256',json_encode($out,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE));
}
function achbotPaymentEvidenceQuoteFingerprint(array $pay,array $attempt): string {
    // Keep the original digest layout; the repeated values come from their
    // sole persisted invoice owner, never from a second mutable SQL copy.
    if ((int)($attempt['pay_row_id']??0)!==(int)($pay['id']??0))
        throw new RuntimeException('payment_evidence_quote_owner_mismatch');
    $out=[];
    foreach (['id','pay_row_id','provider','order_hash','quote_amount','quote_currency',
        'local_amount_toman','provider_reference','payment_id','settlement_currency'] as $field)
        $out[$field]=(string)(match($field) {
            'order_hash'=>$pay['hash_id']??'',
            'local_amount_toman'=>$pay['price']??'',
            default=>$attempt[$field]??'',
        });
    // receipt_file_id is the one existing permitted mutation of manual intent.
    $intent=json_decode((string)($attempt['checkout_url']??''),true);
    if (is_array($intent)) { unset($intent['receipt_file_id']); ksort($intent); }
    $out['intent']=is_array($intent)?$intent:(string)($attempt['checkout_url']??'');
    if (isset($attempt['invoice_expires_at'])) {
        $out['invoice_expires_at']=(string)$attempt['invoice_expires_at'];
        $out['receipt_grace_seconds']=(string)$attempt['receipt_grace_seconds'];
    }
    return hash('sha256',json_encode($out,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE));
}
function achbotPaymentEvidenceSchemaReady(mysqli $db): bool {
    try {
        $required=[
            'payment_attempts'=>['evidence_profile','evidence_state','evidence_cursor_id','evidence_claim_token',
                'evidence_claimed_at','evidence_next_check_at','evidence_code',
                'evidence_code_sha256','evidence_review_sent_at','evidence_projection_checked_at'],
            'payment_transactions'=>['evidence_state','evidence_operation','evidence_payload',
                'evidence_dispatched_at','evidence_proven_at']];
        foreach ($required as $table=>$columns) {
            $probe=$db->query('SELECT '.implode(',',$columns).' FROM '.$table.' LIMIT 0');
            if (!$probe) return false;
            $probe->free();
            $engine=$db->query("SHOW TABLE STATUS WHERE Name='".$table."'");
            $row=$engine?$engine->fetch_assoc():null;
            if (!$row || strtolower((string)$row['Engine'])!=='innodb') return false;
        }
        $indexes=['pays'=>['hash_id'=>['hash_id']], 'payment_attempts'=>[
            'uq_payment_attempt_pay_row'=>['pay_row_id'],
            'uq_payment_attempt_ref'=>['provider','provider_reference'],
            'uq_payment_attempt_payment'=>['provider','payment_id'],
            'uq_payment_attempt_provider'=>['id','provider']],
            'payment_transactions'=>[
                'uq_payment_transaction_reference'=>['provider','payment_id'],
                'uq_payment_evidence_operation'=>['evidence_operation']]];
        foreach ($indexes as $table=>$requiredIndexes) foreach ($requiredIndexes as $key=>$fields) {
            $rows=$db->query("SHOW INDEX FROM ".$table." WHERE Key_name='".$key."'");
            $actual=[];
            while ($rows && ($r=$rows->fetch_assoc())) {
                if ((int)$r['Non_unique']!==0) return false;
                $actual[(int)$r['Seq_in_index']]=$r['Column_name'];
            }
            ksort($actual);
            if (array_values($actual)!==$fields) return false;
        }
        return true;
    } catch (Throwable $error) { return false; }
}
function achbotPaymentEvidenceRequireAutocommit(mysqli $db): void {
    $r=$db->query('SELECT @@in_transaction AS active');
    if (!$r || (int)($r->fetch_assoc()['active']??1)!==0)
        throw new RuntimeException('payment_evidence_transaction_boundary');
}
function achbotPaymentEvidencePinLocked(mysqli $db,array $pay,array $attempt,?array $profile=null): bool {
    if (!achbotPaymentEvidenceSchemaReady($db)) return false;
    $profile=$profile??achbotPaymentEvidenceProfile((string)($attempt['provider']??''));
    if ($profile===null || (($profile['method']??'')==='gift_card' &&
        ($profile['amount_field']??'')!=='redeem_amount')) return false;
    $active=$db->query('SELECT @@in_transaction AS active');
    if (!$active || (int)($active->fetch_assoc()['active']??0)!==1) return false;
    $id=(int)($attempt['id']??0); $payId=(int)($pay['id']??0);
    if ($id<=0 || $payId<=0 || (int)($attempt['pay_row_id']??0)!==$payId ||
        ($attempt['provider']??'')!==($profile['method']??'') ||
        (string)($pay['hash_id']??'')==='' || (int)($pay['price']??0)<=0) return false;
    $stmt=$db->prepare('SELECT *,UNIX_TIMESTAMP(created_at) AS evidence_issued_unix
        FROM payment_attempts WHERE id=? AND pay_row_id=? FOR UPDATE');
    $stmt->bind_param('ii',$id,$payId); $stmt->execute();
    $current=$stmt->get_result()->fetch_assoc(); $stmt->close();
    if (!$current || $current['evidence_profile']!==null) return false;
    require_once __DIR__.'/PaymentLifecycle.php';
    $states=achbotPayUxCurrentStatesLocked($db)??[];
    $current=achbotPayUxSealInvoiceLocked($db,$current,$states);
    $issued=(int)$current['evidence_issued_unix'];
    if ($issued<=0 || achbotPayUxInvoiceDeadline($current)<=$issued) return false;
    $profile['issued_at']=$issued;
    if ($profile['method']==='bank_transfer') {
        $profile['horizon_seconds']=achbotPayUxInvoiceDeadline($current)-$issued;
        $profile['search_expires_at']=achbotPayUxInvoiceDeadline($current)+3600*achbotPayUxPolicyNumber('paymentSmsReviewHours',$states);
    }
    $profile['pay_sha256']=achbotPaymentEvidencePayFingerprint($pay);
    $profile['quote_sha256']=achbotPaymentEvidenceQuoteFingerprint($pay,$current);
    $sealed=achbotPaymentEvidenceProtect('profile:'.$id.':'.$payId,$profile);
    $stmt=$db->prepare("UPDATE payment_attempts SET evidence_profile=?,
        evidence_state='monitoring',evidence_next_check_at=NOW()
        WHERE id=? AND pay_row_id=? AND evidence_profile IS NULL");
    $stmt->bind_param('sii',$sealed,$id,$payId); $stmt->execute();
    $ok=$stmt->affected_rows===1; $stmt->close(); return $ok;
}
function achbotPaymentEvidenceSnapshot(array $pay,array $attempt): ?array {
    $id=(int)($attempt['id']??0); $payId=(int)($attempt['pay_row_id']??0);
    $saved=$attempt['evidence_profile']??null;
    if ($id<=0 || $payId<=0 || (int)($pay['id']??0)!==$payId || !is_string($saved)) return null;
    $p=achbotPaymentEvidenceUnprotect('profile:'.$id.':'.$payId,$saved);
    if (!$p || (($p['method']??'')==='gift_card' && ($p['amount_field']??'')!=='redeem_amount') ||
        ($p['method']??'')!==($attempt['provider']??'') ||
        !hash_equals((string)($p['quote_sha256']??''),achbotPaymentEvidenceQuoteFingerprint($pay,$attempt)))
        return null;
    $p['profile_sha256']=hash('sha256',$saved);
    return $p;
}

/**
 * Response fields are untrusted even on authenticated HTTPS. Preserve only
 * protocol-defined machine statuses and canonical producer IDs. Hash any
 * other upstream ID for correlation without copying response content.
 * This is logging only; callers still receive the original JSON unchanged.
 */
function achbotPaymentEvidenceHttpDiagnostic(array $json,string $kind,int $http): array {
    $code=is_string($json['code']??null)?$json['code']:null;
    $recognized=$code!==null && achbotDiagnosticUpstreamCodeKnown($kind,$code);
    $httpSuccess=$http>=200 && $http<300;
    $giftSuccessCode=in_array($code,[
        'card_verified','card_redeemed','card_redeem_idempotent',
        'card_revoked','card_restored','card_unredeemed'],true);
    $envelope=$kind==='gift_card'
        ? (($json['api_version']??null)==='2' && is_bool($json['ok']??null) &&
            $recognized && $httpSuccess===$json['ok'] &&
            $giftSuccessCode===$json['ok'])
        : ($httpSuccess
            ? is_array($json['data']??null) && $code===null
            : ($http>=400 && $http<600 && $recognized));
    $safeCode=$code===null?'none':($recognized && $envelope
        ? $code:'unrecognized_upstream_code');
    $id=$json['request_id']??null;
    if (!is_string($id) || $id==='') return [
        'http_reason'=>$safeCode,'upstream_request_id'=>'none'];
    $idShape=$kind==='gift_card'
        ? preg_match('/\Areq_[a-f0-9]{24}(?:[a-f0-9]{8})?\z/D',$id)===1
        : preg_match('/\A[a-f0-9]{24}\z/D',$id)===1;
    return ['http_reason'=>$safeCode,
        'upstream_request_id'=>$envelope && $idShape
            ? $id : 'sha256:'.hash('sha256',$id)];
}

/** Bounded transport. Only owned loopback fixtures may opt into HTTP. */
function achbotPaymentEvidenceHttp(array $profile,string $method,string $path,?array $body=null,array $extra=[]): array {
    $bad=['ok'=>false,'http'=>0,'status'=>'unavailable','json'=>null];
    try {
        if (!function_exists('curl_init') || !in_array($method,['GET','POST'],true)) return $bad;
        $kind=(string)($profile['method']??'');
        $base=achbotPaymentEvidenceBaseUrl((string)($profile['base_url']??''),$kind);
        if ($base===null || !preg_match('~\A/(?:messages(?:/[1-9][0-9]*(?:/actions)?)?(?:\?status=ready&after_id=[0-9]+&per_page=100|\?status=ready&amount=[1-9][0-9]*&display_unit=(?:toman|rial)(?:&received_from=[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}%3A[0-9]{2}%3A[0-9]{2}Z)?&after_id=[0-9]+&per_page=100)?|actions\?after_id=[0-9]+&per_page=100|verify|redeem)\z~D',$path))
            return $bad;
        $raw=$body===null?'':json_encode($body,JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES|JSON_UNESCAPED_UNICODE);
        if (strlen($raw)>8192) return $bad;
        $headers=['Accept: application/json','Content-Type: application/json'];
        if ($kind==='bank_transfer') {
            $token=$profile['token']??null;
            if (!is_string($token) || $token==='' || preg_match('/[\r\n]/',$token)) return $bad;
            $headers[]='Authorization: Bearer '.$token;
        } elseif ($kind==='gift_card') {
            $key=$profile['key_id']??''; $secret=$profile['secret']??'';
            if (!is_string($key) || !is_string($secret) || $key==='' || $secret==='' ||
                preg_match('/[\r\n]/',$key.$secret)) return $bad;
        } else return $bad;
        foreach ($extra as $name=>$value) {
            if ($name!=='Idempotency-Key' || !is_string($value) ||
                !preg_match('/\A[a-f0-9]{64}\z/D',$value)) return $bad;
            $headers[]=$name.': '.$value;
        }

        // These operations inspect external evidence; redeem/actions mutate it.
        // Only reads may be retried in this request. The durable operation journal
        // owns all later attempts to consume SMS or gift cards.
        $readOnly=$method==='GET' || ($kind==='gift_card' && $method==='POST' && $path==='/verify');
        $maxAttempts=$readOnly?3:1;
        $deadline=hrtime(true)/1000000000+12.0;
        $coordinator=$GLOBALS['achbotPaymentEvidenceDeadline']??null;
        if ((is_float($coordinator)||is_int($coordinator)) && is_finite((float)$coordinator))
            $deadline=min($deadline,(float)$coordinator);
        $result=$bad;
        for ($attempt=1;$attempt<=$maxAttempts;$attempt++) {
            $remainingMs=(int)floor(($deadline-hrtime(true)/1000000000)*1000);
            if ($remainingMs<=0)return $result;
            $timeoutMs=min(12000,$remainingMs);
            if ($readOnly && $attempt<$maxAttempts) {
                $reserveMs=($maxAttempts-$attempt)*1200+400;
                if ($remainingMs>=$reserveMs+1000)
                    $timeoutMs=min($timeoutMs,$remainingMs-$reserveMs);
            }
            $requestHeaders=$headers;
            if ($kind==='gift_card') {
                // /verify is retried with a fresh authenticated nonce, never a
                // replayed signed request. /redeem remains a single HTTP call.
                $ts=(string)time();$nonce=bin2hex(random_bytes(20));
                $route='/ach-gcw/v2'.$path;
                $sig=rtrim(strtr(base64_encode(hash_hmac('sha256',
                    implode("\n",[$ts,$nonce,$method,$route,$raw]),$secret,true)),'+/','-_'),'=');
                $requestHeaders[]='X-ACH-Key-Id: '.$key;
                $requestHeaders[]='X-ACH-Timestamp: '.$ts;
                $requestHeaders[]='X-ACH-Nonce: '.$nonce;
                $requestHeaders[]='X-ACH-Signature: '.$sig;
            }
            $buffer='';$overflow=false;$retryAfter=0;
            $ch=curl_init($base.$path);
            if ($ch===false)return $result;
            $loopback=str_starts_with($base,'http://127.0.0.1:');
            curl_setopt_array($ch,[
                CURLOPT_CUSTOMREQUEST=>$method,CURLOPT_HTTPHEADER=>$requestHeaders,
                CURLOPT_FOLLOWLOCATION=>false,CURLOPT_MAXREDIRS=>0,
                CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2,
                CURLOPT_CONNECTTIMEOUT_MS=>min(4000,$timeoutMs),CURLOPT_TIMEOUT_MS=>$timeoutMs,
                CURLOPT_PROTOCOLS=>$loopback?CURLPROTO_HTTP:CURLPROTO_HTTPS,
                CURLOPT_REDIR_PROTOCOLS=>CURLPROTO_HTTPS,
                CURLOPT_PROXY=>'',CURLOPT_HEADER=>false,
                CURLOPT_HEADERFUNCTION=>static function($handle,string $line) use (&$retryAfter): int {
                    if (preg_match('/^Retry-After:\s*([0-9]{1,5})\s*\r?\n$/iD',$line,$m))
                        $retryAfter=min(3600,(int)$m[1]);
                    return strlen($line);
                },
                CURLOPT_WRITEFUNCTION=>static function($handle,string $chunk) use (&$buffer,&$overflow): int {
                    if (strlen($buffer)+strlen($chunk)>131072) {$overflow=true;return 0;}
                    $buffer.=$chunk;return strlen($chunk);
                }]);
            if ($method==='POST')curl_setopt($ch,CURLOPT_POSTFIELDS,$raw);
            $done=curl_exec($ch);$http=(int)curl_getinfo($ch,CURLINFO_RESPONSE_CODE);
            $errno=(int)curl_errno($ch);
            $json=null;
            if ($done!==false && !$overflow && $http>=200 && $http<600) {
                try {
                    $parsed=json_decode($buffer,true,32,JSON_THROW_ON_ERROR|JSON_BIGINT_AS_STRING);
                    if (is_array($parsed))$json=$parsed;
                } catch (Throwable $ignored) {}
            }
            $result=['ok'=>$done!==false && !$overflow && $http>=200 && $http<300 && $json!==null,
                'http'=>$http>=200 && $http<600?$http:0,
                'status'=>'unavailable','json'=>$json];
            $operation=$kind==='bank_transfer'?'sms':
                ($path==='/verify'?'gift_verify':($path==='/redeem'?'gift_redeem':'gift'));
            $diagnosticPayId=$GLOBALS['achbotPaymentDiagnosticPayId']??0;
            $diagnosticResponse=is_array($json)
                ? achbotPaymentEvidenceHttpDiagnostic($json,$kind,$http)
                : ['http_reason'=>'none','upstream_request_id'=>'none'];
            achbotDiagnosticEvent('achbot.finance.evidence_http',[
                'pay_id'=>is_int($diagnosticPayId)?$diagnosticPayId:0,
                'provider'=>$kind,'operation'=>$operation,'method'=>$method,
                'request_attempt'=>$attempt,'http_status'=>$result['http'],
                'curl_errno'=>$errno,'retry_after'=>$retryAfter,
                'reason'=>$overflow?'response_overflow':($result['ok']?'response_received':
                    ($json===null?'response_unavailable':'http_unexpected')),
            ]+$diagnosticResponse,$result['ok']?'info':'warning');
            if ($result['ok']){$result['status']='ok';return $result;}

            // A 404, rejected scope/credential, bad identity or incompatible
            // response cannot be repaired by repeatedly hitting the provider.
            $temporary= !$overflow && (
                in_array($http,[408,429],true) ||
                ($http>=500 && $http<600) ||
                ($http>=200 && $http<300 && $json===null) ||
                ($http===0 && in_array($errno,[
                    CURLE_COULDNT_RESOLVE_HOST,CURLE_COULDNT_CONNECT,
                    CURLE_OPERATION_TIMEDOUT,CURLE_SSL_CONNECT_ERROR,
                    CURLE_GOT_NOTHING,CURLE_RECV_ERROR],true)));
            if ($http===429 && $retryAfter>0)
                $GLOBALS['achbotPaymentEvidenceRetryAfterSeconds']=max(
                    (int)($GLOBALS['achbotPaymentEvidenceRetryAfterSeconds']??0),$retryAfter);
            if (!$readOnly || !$temporary || $attempt===$maxAttempts)return $result;
            $pauseMs=max($retryAfter*1000,(200*(1<<($attempt-1)))+random_int(0,150));
            if (($deadline-hrtime(true)/1000000000)*1000<=$pauseMs+1000)
                return $result;
            usleep($pauseMs*1000);
        }
        return $result;
    } catch (Throwable $error) {
        achbotDiagnosticEvent('achbot.finance.evidence_http_exception',[
            'class'=>get_class($error),'reason'=>(string)$error->getMessage()],
            'error');
        return $bad;
    }
}
/** Exact, bounded WP v1.0.16 lookup; no new evidence or settlement authority. */
function achbotPaymentEvidenceSmsList(array $profile,int $after=0,?array $filter=null): array {
    $bad=['ok'=>false,'status'=>'unavailable','data'=>[],'next_after_id'=>$after,'has_more'=>false];
    if (($profile['method']??'')!=='bank_transfer' || $after<0) return $bad;
    $path='/messages?status=ready';
    if ($filter!==null) {
        $amount=achbotPaymentEvidenceInteger($filter['amount']??null);
        $unit=$filter['display_unit']??null;
        $from=$filter['received_from']??null;
        if ($amount===null || !in_array($unit,['toman','rial'],true) ||
            ($from!==null && (!is_int($from) || $from<0 || $from>253402300799)))
            return $bad;
        $path.='&amount='.$amount.'&display_unit='.$unit;
        if ($from!==null)
            $path.='&received_from='.rawurlencode(gmdate('Y-m-d\TH:i:s\Z',$from));
    }
    $path.='&after_id='.$after.'&per_page=100';
    $r=achbotPaymentEvidenceHttp($profile,'GET',$path);
    $j=$r['json'];
    if (!$r['ok']) {
        $code=is_array($j)?($j['code']??null):null;
        if ($filter!==null && ($r['http']??0)===400 &&
            $code==='ach_pay_ambiguous_ingestion_time')
            $bad['status']='ambiguous_time';
        elseif ($filter!==null && ($r['http']??0)===400 &&
            $code==='ach_pay_invalid_filter')
            $bad['status']='unsupported';
        return $bad;
    }
    if (!is_array($j['data']??null) || !array_is_list($j['data']) ||
        count($j['data'])>100 || !is_bool($j['pagination']['has_more']??null)) return $bad;
    $next=achbotPaymentEvidenceInteger($j['pagination']['next_after_id']??null,true);
    if ($next===null || ($j['pagination']['has_more'] && $next<=$after)) return $bad;
    if ($filter!==null) foreach ($j['data'] as $row) {
        if (!is_array($row) ||
            achbotPaymentEvidenceInteger($row['amount']??null)!==$amount ||
            ($row['display_unit']??null)!==$unit) {
            // Older Pay Manager releases may silently ignore unknown filters.
            // Do not treat that response as an exhaustive filtered lookup.
            $bad['status']='unsupported';
            return $bad;
        }
    }
    return ['ok'=>true,'status'=>'ok','data'=>$j['data'],
        'next_after_id'=>$next,'has_more'=>$j['pagination']['has_more']];
}
function achbotPaymentEvidenceAmountToman($amount,string $unit): ?string {
    $n=achbotPaymentEvidenceInteger($amount);
    if ($n===null || !in_array($unit,['toman','rial'],true) ||
        ($unit==='rial' && $n%10!==0)) return null;
    return (string)($unit==='rial'?intdiv($n,10):$n);
}
function achbotPaymentEvidenceIntegralQuote($value): ?string {
    if (!is_string($value) && !is_int($value)) return null;
    if (!preg_match('/\A([0-9]+)(?:\.0{1,8})?\z/D',(string)$value,$m)) return null;
    $n=achbotPaymentEvidenceInteger(ltrim($m[1],'0'));
    return $n===null?null:(string)$n;
}
function achbotPaymentEvidenceJalaliGregorian(int $y,int $m,int $d): ?array {
    if ($y<1200 || $y>1600 || $m<1 || $m>12 || $d<1 ||
        $d>($m<7?31:30)) return null;
    $convert=static function(int $jy,int $jm,int $jd): array {
        $jy+=1595;
        $days=-355668+365*$jy+intdiv($jy,33)*8+intdiv($jy%33+3,4)+$jd+
            ($jm<7?($jm-1)*31:($jm-7)*30+186);
        $gy=400*intdiv($days,146097); $days%=146097;
        if ($days>36524) {
            $gy+=100*intdiv(--$days,36524); $days%=36524;
            if ($days>=365) $days++;
        }
        $gy+=4*intdiv($days,1461); $days%=1461;
        if ($days>365) { $gy+=intdiv($days-1,365); $days=($days-1)%365; }
        $gd=$days+1;
        $months=[0,31,($gy%4===0 && $gy%100!==0)||$gy%400===0?29:28,31,30,31,30,31,31,30,31,30,31];
        for ($gm=1;$gm<=12 && $gd>$months[$gm];$gm++) $gd-=$months[$gm];
        return [$gy,$gm,$gd];
    };
    $date=$convert($y,$m,$d);
    $next=$m===12?$convert($y+1,1,1):$convert($y,$m+1,1);
    $a=sprintf('%04d-%02d-%02d',...$date);
    $b=sprintf('%04d-%02d-%02d',...$next);
    return $a<$b && checkdate($date[1],$date[2],$date[0])?$date:null;
}
function achbotPaymentEvidenceSmsTime(array $row,array $profile): ?int {
    $date=$row['sms_date']??null; $time=$row['sms_time']??null;
    if (!is_string($date) || !is_string($time)) return null;
    // An explicit offset is independently parseable without a configured zone.
    if (preg_match('/\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-][0-9]{2}:[0-9]{2})\z/D',$date)) {
        $v=DateTimeImmutable::createFromFormat('!Y-m-d\TH:i:sP',str_replace('Z','+00:00',$date));
        $err=DateTimeImmutable::getLastErrors();
        return $v && ($err===false || !$err['warning_count'] && !$err['error_count'])?$v->getTimestamp():null;
    }
    if (!is_string($profile['timezone']??null) ||
        !preg_match('/\A([0-9]{4})[\/-]([0-9]{1,2})[\/-]([0-9]{1,2})\z/D',$date,$m) ||
        !preg_match('/\A([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?\z/D',$time,$t)) return null;
    $y=(int)$m[1]; $month=(int)$m[2]; $day=(int)$m[3];
    $calendar=$profile['calendar']??($y<1700?'jalali':'gregorian');
    if ($calendar==='jalali') {
        $converted=achbotPaymentEvidenceJalaliGregorian($y,$month,$day);
        if ($converted===null) return null;
        [$y,$month,$day]=$converted;
    }
    if ($y<1900 || $y>2200 || !checkdate($month,$day,$y) ||
        (int)$t[1]>23 || (int)$t[2]>59 || (int)($t[3]??0)>59) return null;
    $text=sprintf('%04d-%02d-%02d %02d:%02d:%02d',$y,$month,$day,$t[1],$t[2],$t[3]??0);
    try {
        $v=DateTimeImmutable::createFromFormat('!Y-m-d H:i:s',$text,new DateTimeZone($profile['timezone']));
        return $v && $v->format('Y-m-d H:i:s')===$text?$v->getTimestamp():null;
    } catch (Throwable $e) { return null; }
}
function achbotPaymentEvidenceSmsNormalize(array $row,array $profile,bool $allowUsed=false): ?array {
    if (($profile['method']??'')!=='bank_transfer' ||
        !in_array($row['status']??null,$allowUsed?['ready','used']:['ready'],true)) return null;
    $id=achbotPaymentEvidenceInteger($row['id']??null);
    $uid=$row['public_uid']??null;
    if ($id===null || !is_string($uid) || !preg_match('/\A[A-Za-z0-9_-]{1,128}\z/D',$uid)) return null;
    foreach ($profile['filters']??[] as $key=>$expected) {
        if ((!is_string($row[$key]??null) && !is_int($row[$key]??null)) ||
            (string)$row[$key]!==$expected) return null;
    }
    $unit=$row['display_unit']??null;
    if (!is_string($unit) || ($amount=achbotPaymentEvidenceAmountToman($row['amount']??null,$unit))===null ||
        (int)$amount>intdiv(PHP_INT_MAX,10)) return null;
    $when=achbotPaymentEvidenceSmsTime($row,$profile);
    if ($when===null) return null;
    // A source reporting only HH:MM identifies a 60-second interval,
    // not an exact event at second :00. Offset timestamps are exact.
    $minutePrecision=!preg_match('/\A[0-9]{4}-[0-9]{2}-[0-9]{2}T/',(string)($row['sms_date']??'')) &&
        preg_match('/\A[0-9]{1,2}:[0-9]{2}\z/D',(string)($row['sms_time']??''))===1;
    $precision=$minutePrecision?59:0;
    if ($when>PHP_INT_MAX-$precision) return null;
    $snapshot=[];
    foreach (['provider','provider_sms_id','sender','mobile_source','bank_key','rule_id',
        'sms_date','sms_time'] as $field) {
        $v=$row[$field]??'';
        if (!is_string($v) && !is_int($v)) return null;
        if (strlen((string)$v)>512) return null;
        $snapshot[$field]=(string)$v;
    }
    // Explicit deposit field is validated when present; scoped parser identity
    // remains the current API's authority when its presentation omits direction.
    if (isset($row['direction']) && $row['direction']!=='deposit') return null;
    $source=(string)($profile['source_key']??'');
    $semantic=[$source,(string)$id,$uid,$amount,$when,$snapshot];
    return ['kind'=>'sms','identity'=>hash('sha256',$source."\0sms\0".$uid),
        'remote_id'=>(string)$id,'public_uid'=>$uid,'status'=>$row['status'],
        'amount_toman'=>$amount,'amount_rial'=>(string)((int)$amount*10),
        'transfer_at'=>$when,'time_precision_seconds'=>$precision,
        'source_key'=>$source,
        'fingerprint'=>hash('sha256',json_encode($semantic,JSON_THROW_ON_ERROR))];
}
function achbotPaymentEvidenceSmsMatches(array $evidence,array $attempt,array $profile,?int $issuedUnix=null): bool {
    $issued=$issuedUnix??($profile['issued_at']??null);
    $horizon=$profile['horizon_seconds']??null;
    $quote=achbotPaymentEvidenceIntegralQuote($attempt['quote_amount']??null);
    return ($evidence['kind']??'')==='sms' && ($evidence['status']??'')==='ready' &&
        ($attempt['provider']??'')==='bank_transfer' && ($attempt['quote_currency']??'')==='toman' &&
        $quote!==null && ($evidence['amount_toman']??null)===$quote &&
        ($evidence['source_key']??null)===($profile['source_key']??'') &&
        is_int($issued) && is_int($horizon) && $horizon>0 && $issued>0 &&
        $horizon<=PHP_INT_MAX-$issued && $issued>180 &&
        is_int($evidence['transfer_at']??null) &&
        in_array($evidence['time_precision_seconds']??0,[0,59],true) &&
        $evidence['transfer_at']<=PHP_INT_MAX-($evidence['time_precision_seconds']??0) &&
        // Three minutes before ORIGINAL issuance, never before receipt upload;
        // no extension to the original post-issuance quote horizon.
        $evidence['transfer_at']+($evidence['time_precision_seconds']??0)>=$issued-180 &&
        $evidence['transfer_at']<=$issued+$horizon;
}
function achbotPaymentEvidenceGiftVerify(array $profile,string $code): array {
    $bad=['ok'=>false,'status'=>'unavailable','data'=>null];
    if (($profile['method']??'')!=='gift_card' || trim($code)==='' ||
        strlen($code)>4096 || preg_match('/[\x00-\x1f\x7f]/',$code)) return $bad;
    // Final admission boundary also covers encrypted codes saved before the
    // input/save structural gate existed. Never send those to the issuer.
    if (!achbotPaymentEvidenceGiftCodeFormatValid($code))
        return ['ok'=>false,'status'=>'invalid','data'=>null];
    $r=achbotPaymentEvidenceHttp($profile,'POST','/verify',['code'=>$code]);
    $j=$r['json'];
    if (($j['api_version']??null)!=='2' || !is_bool($j['ok']??null)) return $bad;
    if (!$r['ok'] || $j['ok']!==true || ($j['code']??'')!=='card_verified') {
        // Only a consistent negative v2 envelope can establish a definite
        // invalid code. Contradictory/missing fields require human review.
        $negative=!$r['ok'] && $j['ok']===false &&
            array_key_exists('data',$j) && $j['data']===null;
        $error=$j['code']??null;
        $status=$negative && $r['http']===404 && $error==='card_not_found' ? 'not_found'
            : ($negative && in_array($r['http'],[400,409,422],true) &&
                in_array($error,['invalid_code','invalid_card_code','payload_mismatch'],true)
                    ? 'invalid' : 'unavailable');
        return ['ok'=>false,'status'=>$status,'data'=>null];
    }
    $data=$j['data']??null;
    if (!is_array($data)) return $bad;
    // A definitive non-active status needs the same minimum card identity
    // shape as an active verification. Never reject on partial observations.
    $uuid=$data['card_uuid']??null;
    $game=$data['game_key']??null;
    if (!is_string($uuid) || !preg_match('/\A[A-Za-z0-9_-]{1,128}\z/D',$uuid) ||
        !is_string($game) || $game==='' || strlen($game)>120 ||
        achbotPaymentEvidenceInteger($data['redeem_value_id']??null)===null ||
        achbotPaymentEvidenceAmountToman($data['redeem_amount']??null,
            (string)($profile['amount_unit']??''))===null) return $bad;
    $status=match($data['status']??'') {
        'active'=>'active','redeemed','redeemed_offline'=>'used',
        'revoked'=>'revoked','expired'=>'expired',default=>'unavailable'};
    return ['ok'=>$status!=='unavailable','status'=>$status,'data'=>$data];
}
function achbotPaymentEvidenceGiftNormalize(array $data,array $profile,array $attempt,bool $allowUsed=false): ?array {
    if (($profile['method']??'')!=='gift_card' || ($attempt['provider']??'')!=='gift_card' ||
        ($attempt['quote_currency']??'')!=='toman' ||
        !in_array($data['status']??'',$allowUsed?['active','redeemed','redeemed_offline']:['active'],true)) return null;
    $uuid=$data['card_uuid']??null;
    if (!is_string($uuid) || !preg_match('/\A[A-Za-z0-9_-]{1,128}\z/D',$uuid)) return null;
    $field=$profile['amount_field']??''; $unit=$profile['amount_unit']??'';
    if ($field!=='redeem_amount' ||
        !in_array($unit,['toman','rial'],true)) return null;
    $amount=achbotPaymentEvidenceAmountToman($data[$field]??null,$unit);
    $quote=achbotPaymentEvidenceIntegralQuote($attempt['quote_amount']??null);
    if ($amount===null || $quote===null || $amount!==$quote) return null;
    foreach ($profile['filters']??[] as $key=>$value)
        if ((string)($data[$key]??'')!==$value) return null;
    $game=$data['game_key']??null;
    $valueId=achbotPaymentEvidenceInteger($data['redeem_value_id']??null);
    if (!is_string($game) || strlen($game)>120 || $valueId===null) return null;
    $source=(string)$profile['source_key'];
    $semantic=[$source,$uuid,$game,(string)$valueId,$amount,$field,$unit];
    return ['kind'=>'gift','identity'=>hash('sha256',$source."\0gift\0".$uuid),
        'card_uuid'=>$uuid,'status'=>$data['status'],'amount_toman'=>$amount,
        'source_key'=>$source,'game_key'=>$game,'redeem_value_id'=>(string)$valueId,
        'amount_field'=>$field,'amount_unit'=>$unit,
        'fingerprint'=>hash('sha256',json_encode($semantic,JSON_THROW_ON_ERROR))];
}

/** Review-first means an admitted original receipt, not a sent message. */
function achbotPaymentEvidenceReviewReady(array $pay,array $attempt): bool {
    require_once __DIR__.'/ReceiptMethods.php';
    return ($pay['state']??null)!=='declined' && achbotManualAdmittedEvidence($pay,$attempt)!==null;
}
/** The caller owns the transaction; preserve pay-before-attempt lock order. */
function achbotPaymentEvidenceReadLocked(mysqli $db,int $payId): array {
    $q=$db->prepare('SELECT * FROM pays WHERE id=? FOR UPDATE');
    $q->bind_param('i',$payId);$q->execute();$pay=$q->get_result()->fetch_assoc();$q->close();
    $q=$db->prepare('SELECT * FROM payment_attempts WHERE pay_row_id=? FOR UPDATE');
    $q->bind_param('i',$payId);$q->execute();$a=$q->get_result()->fetch_assoc();$q->close();
    return [$pay,$a];
}

function achbotPaymentEvidenceClaim(mysqli $db,int $payId): ?array {
    // Scope a transient provider backoff hint to this one admitted attempt.
    $GLOBALS['achbotPaymentEvidenceRetryAfterSeconds']=0;
    if ($payId<=0 || !achbotPaymentEvidenceSchemaReady($db)) return null;
    try {
        achbotPaymentEvidenceRequireAutocommit($db); $db->begin_transaction();
        [$pay,$a]=achbotPaymentEvidenceReadLocked($db,$payId);
        $p=$a && $pay?achbotPaymentEvidenceSnapshot($pay,$a):null;
        if (!$pay || !$p || $pay['state']==='declined' ||
            !hash_equals($p['pay_sha256'],achbotPaymentEvidencePayFingerprint($pay))) {
            $db->rollback(); return null;
        }
        if(!empty($p['review_first']) && !achbotPaymentEvidenceReviewReady($pay,$a) &&
            !achbotPaymentEvidencePending($db,$payId) && !achbotPaymentEvidenceGetProof($db,$payId)){$db->rollback();return null;}
        $token=bin2hex(random_bytes(16)); $id=(int)$a['id'];
        $q=$db->prepare("UPDATE payment_attempts SET evidence_claim_token=?,evidence_claimed_at=NOW()
            WHERE id=? AND evidence_profile IS NOT NULL
            AND (evidence_next_check_at IS NULL OR evidence_next_check_at<=NOW())
            AND (evidence_claim_token IS NULL OR evidence_claimed_at IS NULL
                 OR evidence_claimed_at<NOW()-INTERVAL 2 MINUTE)");
        $q->bind_param('si',$token,$id); $q->execute(); $ok=$q->affected_rows===1; $q->close();
        if (!$ok || !$db->commit()) { $db->rollback(); return null; }
        $a['evidence_claim_token']=$token;
        return ['token'=>$token,'pay'=>$pay,'attempt'=>$a,'profile'=>$p];
    } catch (Throwable $e) { try{$db->rollback();}catch(Throwable $x){} return null; }
}
/** Record the latest usable checker observation and release the claim.
 * An unavailable read cannot downgrade an already journaled external
 * operation; no observation (null) retains the last durable state. */
function achbotPaymentEvidenceDefer(mysqli $db,int $payId,string $token,?string $status='monitoring',int $seconds=60): bool {
    if (!preg_match('/\A[a-f0-9]{32}\z/D',$token) ||
        ($status!==null && !in_array($status,['monitoring','unavailable','manual','review','invalid_code','proven','reserved','dispatched','uncertain'],true)))
        return false;
    $seconds=max(1,min(3600,max($seconds,
        (int)($GLOBALS['achbotPaymentEvidenceRetryAfterSeconds']??0))));
    unset($GLOBALS['achbotPaymentEvidenceRetryAfterSeconds']);
    try {
        $q=$db->prepare("UPDATE payment_attempts SET
            evidence_state=CASE
                WHEN evidence_state IN ('proven','invalid_code') THEN evidence_state
                WHEN ?='unavailable' AND (evidence_state IN ('reserved','dispatched','uncertain')
                    OR EXISTS (SELECT 1 FROM payment_transactions t WHERE t.attempt_id=payment_attempts.id
                        AND t.evidence_operation IS NOT NULL)) THEN evidence_state
                ELSE COALESCE(?,evidence_state) END,
            evidence_next_check_at=DATE_ADD(NOW(),INTERVAL ? SECOND),
            evidence_claim_token=NULL,evidence_claimed_at=NULL
            WHERE pay_row_id=? AND evidence_claim_token=?");
        $q->bind_param('ssiis',$status,$status,$seconds,$payId,$token); $q->execute();
        $ok=$q->affected_rows===1; $q->close(); return $ok;
    } catch (Throwable $e) { return false; }
}
/** Syntax-only ACh Gift Cards for Woo v2 code check.
 * The issuer encodes 52 bytes (16-byte IV, 20-byte ciphertext, 16-byte
 * MAC) as 84 RFC4648 Base32 characters grouped in fives. A match does
 * not establish issuance, integrity, amount or redemption status: the
 * authenticated upstream /verify endpoint remains the sole authority.
 */
function achbotPaymentEvidenceGiftCodeFormatValid(string $code): bool {
    $code=trim($code);
    if (!preg_match('/\AAG2-[A-Z0-9_]{1,40}-((?:[A-Z2-7]{5}-){16}[A-Z2-7]{4}|[A-Z2-7]{84})\z/i',
            $code,$parts)) return false;
    // 52*8 = 416 bits: four zero pad bits in the final Base32 character.
    return in_array(strtoupper(substr($parts[1],-1)),['A','Q'],true);
}
function achbotPaymentEvidenceCodeDigest(string $code): string {
    return hash_hmac('sha256',"AChBot/payment-evidence/code/v1\0".$code,achbotPaymentEvidenceKey());
}
/** Store typed evidence under the same locked original receipt transaction
 * that reserves its delivery claim. No independent commit or replay owner. */
function achbotPaymentEvidenceSaveGiftCodeLocked(mysqli $db,array $pay,array $a,int $actor,string $code): array {
    $bad=['status'=>'invalid'];
    $payId=(int)$pay['id'];$code=trim($code);
    $profile=achbotPaymentEvidenceSnapshot($pay,$a);
    if ($payId<=0 || $actor<=0 || !achbotPaymentEvidenceGiftCodeFormatValid($code) ||
        !$profile || $profile['method']!=='gift_card' ||
        (int)$pay['user_id']!==$actor || (int)$a['pay_row_id']!==$payId ||
        $a['stage']!=='pending' ||
        !in_array($pay['state'],['pending','service_superseded'],true) ||
        ($pay['state']==='service_superseded' && (string)($a['provider_status']??'')!=='receipt_started') ||
        !hash_equals($profile['pay_sha256'],achbotPaymentEvidencePayFingerprint($pay)))
        return $bad;
    $digest=achbotPaymentEvidenceCodeDigest($code);
    if (is_string($a['evidence_code_sha256']) && hash_equals($a['evidence_code_sha256'],$digest)) {
        $read=achbotPaymentEvidenceUnprotect('code:'.$a['id'].':'.$payId,(string)$a['evidence_code']);
        return ['status'=>($read['code']??null)===$code?'same':'locked'];
    }
    // Once a code is saved, only an explicitly invalid pre-admission code may change.
    if ($a['evidence_code']!==null && ($a['evidence_state']!=='invalid_code' || $a['evidence_review_sent_at']!==null))
        return ['status'=>'locked'];
    $aid=(int)$a['id'];
    $q=$db->prepare('SELECT id FROM payment_transactions WHERE attempt_id=? AND evidence_operation IS NOT NULL FOR UPDATE');
    if (!$q || !$q->bind_param('i',$aid) || !$q->execute()) throw new RuntimeException('payment_evidence_code_lookup');
    $existing=$q->get_result()->num_rows;$q->close();
    if ($existing) return ['status'=>'locked'];
    $sealed=achbotPaymentEvidenceProtect('code:'.$aid.':'.$payId,['code'=>$code,'actor'=>$actor]);
    $q=$db->prepare("UPDATE payment_attempts SET evidence_code=?,evidence_code_sha256=?,
        evidence_state='monitoring',evidence_review_sent_at=NULL
        WHERE id=? AND evidence_profile IS NOT NULL");
    if (!$q || !$q->bind_param('ssi',$sealed,$digest,$aid) || !$q->execute())
        throw new RuntimeException('payment_evidence_code_write');
    $ok=$q->affected_rows===1;$q->close();
    if (!$ok) throw new RuntimeException('payment_evidence_code_write');
    return ['status'=>'saved'];
}
function achbotPaymentEvidenceReadGiftCode(mysqli $db,int $payId): ?string {
    // This is authenticated historical evidence retrieval, not permission to
    // verify or newly deliver the code. Retain previously sealed malformed
    // values for authorized reconciliation; consumers enforce current format.
    try {
        if (!achbotPaymentEvidenceSchemaReady($db)) return null;
        $q=$db->prepare('SELECT a.*,p.hash_id AS pay_hash,p.price AS pay_price FROM payment_attempts a JOIN pays p ON p.id=a.pay_row_id WHERE a.pay_row_id=?');
        $q->bind_param('i',$payId);$q->execute();$a=$q->get_result()->fetch_assoc();$q->close();
        if (!$a || !achbotPaymentEvidenceSnapshot(['id'=>$payId,'hash_id'=>$a['pay_hash'],'price'=>$a['pay_price']],$a)) return null;
        $d=achbotPaymentEvidenceUnprotect('code:'.$a['id'].':'.$payId,(string)($a['evidence_code']??''));
        return is_string($d['code']??null) &&
            hash_equals((string)$a['evidence_code_sha256'],achbotPaymentEvidenceCodeDigest($d['code']))
            ?$d['code']:null;
    } catch (Throwable $e) {return null;}
}
function achbotPaymentEvidenceRejectGiftCode(mysqli $db,int $payId,string $code,string $status): bool {
    if (!in_array($status,['used','revoked','expired','mismatch'],true)) return false;
    try {
        achbotPaymentEvidenceRequireAutocommit($db);$db->begin_transaction();
        $q=$db->prepare('SELECT id FROM pays WHERE id=? FOR UPDATE');
        $q->bind_param('i',$payId);$q->execute();$q->get_result();$q->close();
        $q=$db->prepare('SELECT id,evidence_code_sha256 FROM payment_attempts WHERE pay_row_id=? FOR UPDATE');
        $q->bind_param('i',$payId);$q->execute();$a=$q->get_result()->fetch_assoc();$q->close();
        if (!$a || !hash_equals((string)$a['evidence_code_sha256'],achbotPaymentEvidenceCodeDigest(trim($code)))) {
            $db->rollback();return false;
        }
        $aid=(int)$a['id'];
        $q=$db->prepare('SELECT id FROM payment_transactions WHERE attempt_id=? AND evidence_operation IS NOT NULL FOR UPDATE');
        $q->bind_param('i',$aid);$q->execute();$seen=$q->get_result()->num_rows;$q->close();
        if ($seen) {$db->rollback();return false;}
        $q=$db->prepare("UPDATE payment_attempts SET evidence_state='invalid_code' WHERE id=?");
        $q->bind_param('i',$aid);$q->execute();$q->close();
        if (!$db->commit()) throw new RuntimeException('payment_evidence_code_reject_unknown');
        return true;
    } catch (Throwable $e) {try{$db->rollback();}catch(Throwable $x){}return false;}
}
/** Authenticate the typed original code and its owner from the sealed attempt. */
function achbotPaymentEvidenceTypedCode(array $pay,array $a): ?string {
    $profile=achbotPaymentEvidenceSnapshot($pay,$a);$payId=(int)$pay['id'];
    if (!$profile || $profile['method']!=='gift_card' || (int)$a['pay_row_id']!==$payId ||
        !hash_equals($profile['pay_sha256'],achbotPaymentEvidencePayFingerprint($pay))) return null;
    $d=achbotPaymentEvidenceUnprotect('code:'.$a['id'].':'.$payId,(string)($a['evidence_code']??''));
    $code=$d['code']??null;
    return is_string($code) && achbotPaymentEvidenceGiftCodeFormatValid($code) &&
        (int)($d['actor']??0)===(int)$pay['user_id'] &&
        hash_equals((string)$a['evidence_code_sha256'],achbotPaymentEvidenceCodeDigest($code))?$code:null;
}
/**
 * A transaction owns original external evidence, not another copy of the
 * invoice owner, operation ID or redeemable code. The receipt already
 * pins the code and forbids replacement after a reservation. Bind the
 * reference to that exact authenticated code digest, never live settings.
 */
function achbotPaymentEvidenceOperationContext(array $pay,array $a,array $t): ?string {
    $id=(int)($pay['id']??0);$aid=(int)($a['id']??0);$actor=(int)($pay['user_id']??0);
    $op=$t['evidence_operation']??null;
    if ($id<=0 || $aid<=0 || $actor<=0 || (int)($a['pay_row_id']??0)!==$id ||
        (int)($t['attempt_id']??0)!==$aid || ($t['provider']??null)!==($a['provider']??null) ||
        !is_string($op) || !preg_match('/\A[a-f0-9]{64}\z/D',$op)) return null;
    return 'payment-operation:v2:'.$id.':'.$aid.':'.$actor.':'.$a['provider'].':'.$op;
}
/** Only the existing normalizers' ordinary scalar evidence is eligible
 * for authenticated plaintext. Unknown historical fields are not assumed
 * to be nonsecret, and may never be silently discarded. */
function achbotPaymentEvidenceOperationOrdinary(array $value,string $method): bool {
    $fields=$method==='bank_transfer'?
        ['kind','identity','remote_id','public_uid','status','amount_toman','amount_rial','transfer_at',
         'time_precision_seconds','source_key','fingerprint']:
        ($method==='gift_card'?['kind','identity','card_uuid','status','amount_toman','source_key',
         'game_key','redeem_value_id','amount_field','amount_unit','fingerprint']:[]);
    if (!$fields || array_diff(array_keys($value),$fields)) return false;
    // Older normalized SMS evidence predates the precision field.
    foreach ($fields as $field) {
        if ($field==='time_precision_seconds' && !array_key_exists($field,$value)) continue;
        if (!array_key_exists($field,$value)) return false;
        if (in_array($field,['transfer_at','time_precision_seconds'],true)) {
            if (!is_int($value[$field])) return false;
        } elseif (!is_string($value[$field])) return false;
    }
    return $value['kind']===($method==='bank_transfer'?'sms':'gift');
}
function achbotPaymentEvidenceOperationCode(array $pay,array $a,string $digest): ?string {
    if (!hash_equals((string)($a['evidence_code_sha256']??''),$digest)) return null;
    $d=achbotPaymentEvidenceUnprotect('code:'.$a['id'].':'.$pay['id'],(string)($a['evidence_code']??''));
    $code=$d['code']??null;
    return is_string($code) && (int)($d['actor']??0)===(int)$pay['user_id'] &&
        hash_equals($digest,achbotPaymentEvidenceCodeDigest($code))?$code:null;
}
function achbotPaymentEvidenceOperationExpand(array $pay,array $a,array $t,array $body): ?array {
    if (($body['v']??null)!==2 || !is_array($body['expected']??null) ||
        !achbotPaymentEvidenceOperationOrdinary($body['expected'],(string)$a['provider']) ||
        !in_array($body['mode']??null,['settle','evidence_only','consume_only'],true) ||
        array_diff(array_keys($body),['v','expected','mode','pay_sha256','quote_sha256','profile_sha256',
            'code_sha256','proof','reason','last_http'])) return null;
    foreach (['pay_sha256','quote_sha256','profile_sha256'] as $key)
        if (!is_string($body[$key]??null) || !preg_match('/\A[a-f0-9]{64}\z/D',$body[$key])) return null;
    $code=null;
    if (array_key_exists('code_sha256',$body)) {
        if ($a['provider']!=='gift_card' || !is_string($body['code_sha256']) ||
            ($code=achbotPaymentEvidenceOperationCode($pay,$a,$body['code_sha256']))===null) return null;
    } elseif ($a['provider']==='gift_card') return null;
    $op=$t['evidence_operation'];
    $out=['v'=>1,'expected'=>$body['expected'],'mode'=>$body['mode'],'operation'=>$op,
        'code'=>$code,'pay_sha256'=>$body['pay_sha256'],'quote_sha256'=>$body['quote_sha256'],
        'profile_sha256'=>$body['profile_sha256'],'actor'=>(int)$pay['user_id']];
    // Preserve the insertion order of optional historical facts and all
    // different remote values. A delta is used only when exact reconstruction
    // was possible; neither equal fingerprints nor status alone prove it.
    foreach ($body as $key=>$value) {
        if ($key==='proof') {
            if (!is_array($value) || !is_string($value['request_id']??null)) return null;
            if (array_keys($value)===['request_id','delta'] && is_array($value['delta']) &&
                !array_diff_key($value['delta'],$body['expected']))
                $remote=array_replace($body['expected'],$value['delta']);
            elseif (array_keys($value)===['request_id','remote'] && is_array($value['remote']))
                $remote=$value['remote'];
            else return null;
            if (!achbotPaymentEvidenceOperationOrdinary($remote,(string)$a['provider'])) return null;
            $out['proof']=['request_id'=>$value['request_id'],'remote'=>$remote,'operation'=>$op,
                'reference'=>$a['provider']==='gift_card'?'achbot-'.$op:null];
        } elseif ($key==='reason') {
            // The current writer's classified nonsecret reason codes.
            if ($value!==null && !in_array($value,['sms_replay_window_unproven','sms_readback_http_404',
                'sms_readback_access_denied','sms_readback_unproven','sms_already_used',
                'gift_readback_unproven','consumption_unproven'],true)) return null;
            $out[$key]=$value;
        } elseif ($key==='last_http') {
            if (!is_int($value)) return null;
            $out[$key]=$value;
        }
    }
    return $out;
}
/** Return null for an unclassified original. Current unusual extensions
 * can retain the original confidential format; an offline conversion
 * must report such a row rather than silently deleting unknown evidence. */
function achbotPaymentEvidenceOperationCompact(array $pay,array $a,array $t,array $payload): ?array {
    if (achbotPaymentEvidenceOperationContext($pay,$a,$t)===null) return null;
    $body=$payload;$body['v']=2;
    unset($body['operation'],$body['actor'],$body['code']);
    if (($payload['code']??null)!==null) {
        if (!is_string($payload['code'])) return null;
        $body['code_sha256']=achbotPaymentEvidenceCodeDigest($payload['code']);
    }
    if (isset($body['proof'])) {
        $p=$body['proof'];$expected=$body['expected']??null;
        if (!is_array($p) || !is_array($p['remote']??null) || !is_array($expected)) return null;
        $remote=$p['remote'];
        $delta=[];
        if (array_keys($expected)===array_keys($remote)) {
            foreach ($remote as $key=>$value) if ($value!==$expected[$key]) $delta[$key]=$value;
            $body['proof']=['request_id'=>$p['request_id']??null,'delta'=>$delta];
        } else $body['proof']=['request_id'=>$p['request_id']??null,'remote'=>$remote];
    }
    return achbotPaymentEvidenceOperationExpand($pay,$a,$t,$body)===$payload?$body:null;
}
function achbotPaymentEvidenceEncodeOperation(array $pay,array $a,array $t,array $payload,?string $original=null): ?string {
    $purpose=achbotPaymentEvidenceOperationContext($pay,$a,$t);
    $body=$purpose===null?null:achbotPaymentEvidenceOperationCompact($pay,$a,$t,$payload);
    if ($body===null) return $original===null?
        achbotPaymentEvidenceProtect('operation:'.$t['evidence_operation'],$payload):null;
    $envelope=['body'=>$body];
    if ($original!==null) {
        if (!preg_match('/\A[a-f0-9]{64}\z/D',$original)) return null;
        $envelope['original_sha256']=$original;
    }
    return achbotPaymentEvidenceAuthenticate($purpose,$envelope);
}
/** Original proof identity survives offline representation conversion.
 * An ordinary new outcome uses its own stored bytes as before. */
function achbotPaymentEvidenceDecodeOperation(array $pay,array $a,array $t): ?array {
    $saved=$t['evidence_payload']??null;
    if (!is_string($saved)) return null;
    if (str_starts_with($saved,'achpe1:')) {
        $payload=achbotPaymentEvidenceUnprotect('operation:'.$t['evidence_operation'],$saved);
        return $payload===null?null:['payload'=>$payload,'sha256'=>hash('sha256',$saved)];
    }
    $purpose=achbotPaymentEvidenceOperationContext($pay,$a,$t);
    $envelope=$purpose===null?null:achbotPaymentEvidenceOpenAuthenticated($purpose,$saved);
    if (!$envelope || !is_array($envelope['body']??null) ||
        array_diff(array_keys($envelope),['body','original_sha256'])) return null;
    $digest=$envelope['original_sha256']??hash('sha256',$saved);
    if (!is_string($digest) || !preg_match('/\A[a-f0-9]{64}\z/D',$digest)) return null;
    $payload=achbotPaymentEvidenceOperationExpand($pay,$a,$t,$envelope['body']);
    return $payload===null?null:['payload'=>$payload,'sha256'=>$digest];
}

/** Reserve identity and original intent BEFORE any outbound mutation.
 * Optional guard is a SQL-only, current collision recheck owned by coordinator.
 */
function achbotPaymentEvidenceReserve(mysqli $db,int $payId,array $evidence,string $mode='settle',?string $code=null,?callable $guard=null): ?array {
    if (!achbotPaymentEvidenceSchemaReady($db) || $payId<=0 ||
        !in_array($mode,['settle','consume_only','evidence_only'],true) ||
        !preg_match('/\A[a-f0-9]{64}\z/D',(string)($evidence['identity']??''))) return null;
    try {
        achbotPaymentEvidenceRequireAutocommit($db);$db->begin_transaction();
        [$pay,$a]=achbotPaymentEvidenceReadLocked($db,$payId);
        $p=$a && $pay?achbotPaymentEvidenceSnapshot($pay,$a):null;
        if (!$pay || !$p || $pay['state']==='declined' ||
            !hash_equals($p['pay_sha256'],achbotPaymentEvidencePayFingerprint($pay)) ||
            !in_array($pay['state'],['pending','have_sent','service_superseded','approved','auto_cart_approved','paid','paid_with_wallet'],true) ||
            ($pay['state']==='service_superseded' && !achbotPaymentEvidenceReviewReady($pay,$a))) {
            $db->rollback();return null;
        }
        $settled=in_array($pay['state'],['approved','auto_cart_approved','paid','paid_with_wallet'],true);
        if ($settled && $mode==='settle') {$db->rollback();return null;}
        $mode=$mode==='consume_only'?'evidence_only':$mode;
        if (($p['method']==='bank_transfer' && !achbotPaymentEvidenceSmsMatches($evidence,$a,$p)) ||
            ($p['method']==='gift_card' && (($evidence['kind']??'')!=='gift' ||
             ($evidence['status']??'')!=='active' ||
             ($evidence['amount_toman']??null)!==achbotPaymentEvidenceIntegralQuote($a['quote_amount']) ||
             ($evidence['source_key']??null)!==$p['source_key']))) {
            $db->rollback();return null;
        }
        if ($p['method']==='gift_card') {
            $d=achbotPaymentEvidenceUnprotect('code:'.$a['id'].':'.$payId,(string)($a['evidence_code']??''));
            if (!is_string($code) || ($d['code']??null)!==$code ||
                !hash_equals((string)$a['evidence_code_sha256'],achbotPaymentEvidenceCodeDigest($code))) {
                $db->rollback();return null;
            }
        }
        if ($guard!==null && $guard($db)!==true) {$db->rollback();return null;}
        $aid=(int)$a['id'];$provider=(string)$a['provider'];$identity='api1:'.$evidence['identity'];
        $q=$db->prepare('SELECT * FROM payment_transactions WHERE provider=? AND payment_id=? FOR UPDATE');
        $q->bind_param('ss',$provider,$identity);$q->execute();$old=$q->get_result()->fetch_assoc();$q->close();
        if ($old && ((int)$old['attempt_id']!==$aid || $old['evidence_operation']===null)) {
            $db->rollback();return null;
        }
        if (!$old) {
            if(!empty($p['review_first']) && !achbotPaymentEvidenceReviewReady($pay,$a)){$db->rollback();return null;}
            $q=$db->prepare('SELECT id FROM payment_transactions WHERE attempt_id=? AND evidence_operation IS NOT NULL FOR UPDATE');
            $q->bind_param('i',$aid);$q->execute();$seen=$q->get_result()->num_rows;$q->close();
            if ($seen) {$db->rollback();return null;}
            $op=bin2hex(random_bytes(32));
            $payload=['v'=>1,'expected'=>$evidence,'mode'=>$mode,'operation'=>$op,
                'code'=>$code,'pay_sha256'=>$p['pay_sha256'],'quote_sha256'=>$p['quote_sha256'],
                'profile_sha256'=>$p['profile_sha256'],'actor'=>(int)$pay['user_id']];
            $sealed=achbotPaymentEvidenceEncodeOperation($pay,$a,
                ['attempt_id'=>$aid,'provider'=>$provider,'evidence_operation'=>$op],$payload);
            $q=$db->prepare("INSERT INTO payment_transactions
                (attempt_id,provider,payment_id,observed_status,evidence_state,evidence_operation,evidence_payload)
                VALUES (?,?,?,'reserved','reserved',?,?)");
            $q->bind_param('issss',$aid,$provider,$identity,$op,$sealed);
            if (!$q->execute() || $q->affected_rows!==1) throw new RuntimeException('payment_evidence_reserve_failed');
            $tid=(int)$db->insert_id;$q->close();
        } else { $op=(string)$old['evidence_operation'];$tid=(int)$old['id']; }
        $token=is_string($a['evidence_claim_token'])?$a['evidence_claim_token']:bin2hex(random_bytes(16));
        $q=$db->prepare("UPDATE payment_attempts SET evidence_state=CASE WHEN evidence_state='proven' THEN 'proven' ELSE 'reserved' END,
            evidence_claim_token=?,evidence_claimed_at=NOW() WHERE id=?");
        $q->bind_param('si',$token,$aid);$q->execute();$q->close();
        if (!$db->commit()) throw new RuntimeException('payment_evidence_reserve_commit_unknown');
        return ['transaction_id'=>$tid,'pay_id'=>$payId,'operation'=>$op,'token'=>$token];
    } catch (Throwable $e) {try{$db->rollback();}catch(Throwable $x){}return null;}
}
function achbotPaymentEvidencePending(mysqli $db,int $payId): ?array {
    if (!achbotPaymentEvidenceSchemaReady($db)) return null;
    try {
        $q=$db->prepare('SELECT t.id,t.evidence_operation,a.evidence_claim_token
            FROM payment_transactions t JOIN payment_attempts a ON a.id=t.attempt_id
            WHERE a.pay_row_id=? AND t.evidence_operation IS NOT NULL ORDER BY t.id LIMIT 2');
        $q->bind_param('i',$payId);$q->execute();$rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
        if (count($rows)!==1) return null;
        return ['transaction_id'=>(int)$rows[0]['id'],'pay_id'=>$payId,
            'operation'=>$rows[0]['evidence_operation'],'token'=>$rows[0]['evidence_claim_token']];
    } catch (Throwable $e) {return null;}
}

function achbotPaymentEvidenceGiftNormalizationStatus(array $data,array $profile,array $attempt): string {
    if (achbotPaymentEvidenceGiftNormalize($data,$profile,$attempt)!==null) return 'exact';
    $field=$profile['amount_field']??'';$unit=$profile['amount_unit']??'';
    if (($data['status']??'')!=='active' || !is_string($data['card_uuid']??null) ||
        !preg_match('/\A[A-Za-z0-9_-]{1,128}\z/D',$data['card_uuid']) ||
        $field!=='redeem_amount' ||
        !in_array($unit,['toman','rial'],true)) return 'review';
    $amount=achbotPaymentEvidenceAmountToman($data[$field]??null,$unit);
    $quote=achbotPaymentEvidenceIntegralQuote($attempt['quote_amount']??null);
    if ($amount===null || $quote===null) return 'review';
    if ($amount!==$quote) return 'mismatch';
    // Only a well-formed, explicitly returned configured product identity
    // can prove a mismatch; missing fields are ambiguous/manual-review.
    foreach ($profile['filters']??[] as $key=>$value) {
        // Invalid shape is NOT a confident mismatched product.
        if ($key==='game_key') {
            $actual=$data[$key]??null;
            $actual=is_string($actual) && $actual!=='' && strlen($actual)<=120
                ? $actual:null;
        } elseif ($key==='redeem_value_id') {
            $actual=achbotPaymentEvidenceInteger($data[$key]??null);
            $actual=$actual===null?null:(string)$actual;
        } else return 'review';
        if ($actual===null)return 'review';
        if ($actual!==$value)return 'mismatch';
    }
    return 'review';
}
function achbotPaymentEvidenceStoreOutcome(mysqli $db,array $handle,string $state,array $changes=[]): bool {
    if (!in_array($state,['reserved','uncertain','proven','review'],true)) return false;
    try {
        achbotPaymentEvidenceRequireAutocommit($db);$db->begin_transaction();
        $payId=(int)$handle['pay_id'];$tid=(int)$handle['transaction_id'];$op=(string)$handle['operation'];
        $q=$db->prepare('SELECT * FROM pays WHERE id=? FOR UPDATE');
        $q->bind_param('i',$payId);$q->execute();$pay=$q->get_result()->fetch_assoc();$q->close();
        $q=$db->prepare('SELECT * FROM payment_attempts WHERE pay_row_id=? FOR UPDATE');
        $q->bind_param('i',$payId);$q->execute();$a=$q->get_result()->fetch_assoc();$q->close();
        // Persist the actual outcome of the original evidence operation.
        if (!$a || !$pay) {
            $db->rollback();return false;
        }
        $q=$db->prepare('SELECT * FROM payment_transactions WHERE id=? AND attempt_id=? AND evidence_operation=? FOR UPDATE');
        $q->bind_param('iis',$tid,$a['id'],$op);$q->execute();$t=$q->get_result()->fetch_assoc();$q->close();
        if (!$t) {$db->rollback();return false;}
        if ($t['evidence_state']==='proven') {$db->rollback();return $state==='proven';}
        $decoded=achbotPaymentEvidenceDecodeOperation($pay,$a,$t);
        $payload=$decoded['payload']??null;
        if (!$payload) {$db->rollback();return false;}
        foreach ($changes as $k=>$v) {
            if (!in_array($k,['proof','reason','last_http'],true)) continue;
            $payload[$k]=$v;
        }
        $saved=achbotPaymentEvidenceEncodeOperation($pay,$a,$t,$payload);
        if ($saved!==$t['evidence_payload'] || $state!==$t['evidence_state'] ||
            $state!==$t['observed_status'] || $t['evidence_proven_at']!==null) {
            $q=$db->prepare("UPDATE payment_transactions SET evidence_state=?,observed_status=?,
                evidence_payload=?,evidence_proven_at=CASE WHEN ?='proven' THEN NOW() ELSE NULL END
                WHERE id=? AND evidence_operation=? AND evidence_state<>'proven'");
            $q->bind_param('ssssis',$state,$state,$saved,$state,$tid,$op);
            if (!$q->execute() || $q->affected_rows!==1) throw new RuntimeException('payment_evidence_outcome_unconfirmed');
            $q->close();
        }
        $aid=(int)$a['id'];
        $q=$db->prepare("UPDATE payment_attempts SET evidence_state=? WHERE id=? AND evidence_state<>'proven'");
        $q->bind_param('si',$state,$aid);$q->execute();$q->close();
        if (!$db->commit()) throw new RuntimeException('payment_evidence_outcome_commit_unknown');
        return true;
    } catch (Throwable $e) {try{$db->rollback();}catch(Throwable $x){}return false;}
}
function achbotPaymentEvidenceConsume(mysqli $db,array $handle): array {
    $bad=['status'=>'review','proof'=>null];
    if (!achbotPaymentEvidenceSchemaReady($db)) return ['status'=>'unavailable','proof'=>null];
    try {
        achbotPaymentEvidenceRequireAutocommit($db);$db->begin_transaction();
        $payId=(int)($handle['pay_id']??0);$tid=(int)($handle['transaction_id']??0);
        $op=(string)($handle['operation']??'');
        if ($payId<=0 || $tid<=0 || !preg_match('/\A[a-f0-9]{64}\z/D',$op)) {$db->rollback();return $bad;}
        [$pay,$a]=achbotPaymentEvidenceReadLocked($db,$payId);
        if (!$a || !$pay || $pay['state']==='declined') {$db->rollback();return $bad;}
        $q=$db->prepare('SELECT *,TIMESTAMPDIFF(SECOND,evidence_dispatched_at,NOW()) AS dispatch_age
            FROM payment_transactions WHERE id=? AND attempt_id=? AND evidence_operation=? FOR UPDATE');
        $q->bind_param('iis',$tid,$a['id'],$op);$q->execute();$t=$q->get_result()->fetch_assoc();$q->close();
        $p=$a && $pay?achbotPaymentEvidenceSnapshot($pay,$a):null;
        $decoded=$t?achbotPaymentEvidenceDecodeOperation($pay,$a,$t):null;
        $payload=$decoded['payload']??null;
        if (!$pay || !$p || !$payload || $payload['profile_sha256']!==$p['profile_sha256'] ||
            $payload['pay_sha256']!==achbotPaymentEvidencePayFingerprint($pay) ||
            $payload['quote_sha256']!==$p['quote_sha256']) {$db->rollback();return $bad;}
        if ($t['evidence_state']==='proven') {
            $db->rollback();return ['status'=>'proven','proof'=>achbotPaymentEvidenceGetProof($db,$payId)];
        }
        if ($t['evidence_state']==='review') {$db->rollback();return $bad;}
        if (!in_array($t['evidence_state'],['reserved','dispatched','uncertain'],true)) {$db->rollback();return $bad;}
        $retry=$t['evidence_state']!=='reserved';
        if ($retry && $p['method']==='bank_transfer' &&
            ($t['dispatch_age']===null || (int)$t['dispatch_age']<0 || (int)$t['dispatch_age']>=23*3600)) {
            $db->rollback();achbotPaymentEvidenceStoreOutcome($db,$handle,'review',['reason'=>'sms_replay_window_unproven']);
            return $bad;
        }
        if (!$retry) {
            $q=$db->prepare("UPDATE payment_transactions SET evidence_state='dispatched',
                observed_status='dispatched',evidence_dispatched_at=NOW()
                WHERE id=? AND evidence_state='reserved' AND evidence_operation=?");
            $q->bind_param('is',$tid,$op);$q->execute();
            if ($q->affected_rows!==1) throw new RuntimeException('payment_evidence_dispatch_unconfirmed');
            $q->close();
            $aid=(int)$a['id'];
            $q=$db->prepare("UPDATE payment_attempts SET evidence_state='dispatched' WHERE id=?");
            $q->bind_param('i',$aid);$q->execute();$q->close();
        }
        if (!$db->commit()) throw new RuntimeException('payment_evidence_dispatch_commit_unknown');
        // Every request below occurs after durable dispatch intent commits.
        $expected=$payload['expected'];
        if ($p['method']==='bank_transfer') {
            $before=achbotPaymentEvidenceHttp($p,'GET','/messages/'.$expected['remote_id']);
            $current=$before['ok'] && is_array($before['json']['data']??null)
                ?achbotPaymentEvidenceSmsNormalize($before['json']['data'],$p,true):null;
            if ($current===null || $current['fingerprint']!==$expected['fingerprint']) {
                $http=(int)($before['http']??0);
                $state=$before['ok']?'review':'uncertain';
                $reason=match($http) {
                    404=>'sms_readback_http_404',
                    401,403=>'sms_readback_access_denied',
                    default=>'sms_readback_unproven'
                };
                // Persistent authorization/not-found responses are not
                // network retries. Back off the existing due time instead of
                // hammering an unchanged provider contract every minute.
                if (in_array($http,[401,403,404],true)) {
                    $age=max(0,(int)($t['dispatch_age']??0));
                    $backoff=$http===404?($age<300?120:($age<3600?300:900)):900;
                    $GLOBALS['achbotPaymentEvidenceRetryAfterSeconds']=max(
                        (int)($GLOBALS['achbotPaymentEvidenceRetryAfterSeconds']??0),$backoff);
                }
                achbotPaymentEvidenceStoreOutcome($db,$handle,$state,
                    ['reason'=>$reason,'last_http'=>$http]);
                return ['status'=>$state==='uncertain'?'pending':'review','proof'=>null];
            }
            if (!$retry && $current['status']!=='ready') {
                achbotPaymentEvidenceStoreOutcome($db,$handle,'review',['reason'=>'sms_already_used']);
                return $bad;
            }
            $response=achbotPaymentEvidenceHttp($p,'POST','/messages/'.$expected['remote_id'].'/actions',
                ['action'=>'redeem'],['Idempotency-Key'=>$op]);
            $j=$response['json'];
            $normalized=$response['ok'] && is_array($j['data']??null)
                ?achbotPaymentEvidenceSmsNormalize($j['data'],$p,true):null;
            $valid=$normalized!==null && $normalized['status']==='used' &&
                $normalized['fingerprint']===$expected['fingerprint'];
            $request=$j['request_id']??null;
        } else {
            $verified=achbotPaymentEvidenceGiftVerify($p,(string)$payload['code']);
            $current=is_array($verified['data'])?
                achbotPaymentEvidenceGiftNormalize($verified['data'],$p,$a,true):null;
            if ($current===null || $current['fingerprint']!==$expected['fingerprint'] ||
                (!$retry && $current['status']!=='active') ||
                ($retry && !in_array($current['status'],['redeemed','redeemed_offline'],true))) {
                $state=$verified['status']==='unavailable'?'uncertain':'review';
                achbotPaymentEvidenceStoreOutcome($db,$handle,$state,['reason'=>'gift_readback_unproven']);
                return ['status'=>$state==='uncertain'?'pending':'review','proof'=>null];
            }
            $reference='achbot-'.$op;
            $response=achbotPaymentEvidenceHttp($p,'POST','/redeem',[
                'code'=>$payload['code'],'external_user_ref'=>'achbot-user-'.$payload['actor'],
                'reference'=>$reference,'telegram_user_id'=>(string)$payload['actor']]);
            $j=$response['json'];
            $normalized=$response['ok'] && is_array($j['data']??null)
                ?achbotPaymentEvidenceGiftNormalize($j['data'],$p,$a,true):null;
            $valid=($j['api_version']??null)==='2' && ($j['ok']??null)===true &&
                ($j['reference']??null)===$reference &&
                in_array($j['code']??'',['card_redeemed','card_redeem_idempotent'],true) &&
                $normalized!==null && $normalized['status']==='redeemed' &&
                $normalized['fingerprint']===$expected['fingerprint'] &&
                is_bool($j['data']['idempotent']??null) &&
                (($j['code']==='card_redeem_idempotent')===$j['data']['idempotent']);
            $request=$j['request_id']??null;
        }
        if (!$valid || !is_string($request) || !preg_match('/\A[A-Za-z0-9_.:-]{1,128}\z/D',$request)) {
            $uncertain=$response['http']===0 || $response['http']>=500 || $response['http']===429;
            // Auth/state errors after an earlier uncertain dispatch cannot disprove a commit.
            $state=$uncertain?'uncertain':'review';
            achbotPaymentEvidenceStoreOutcome($db,$handle,$state,
                ['reason'=>'consumption_unproven','last_http'=>$response['http']]);
            return ['status'=>$state==='uncertain'?'pending':'review','proof'=>null];
        }
        $proof=['request_id'=>$request,'remote'=>$normalized,'operation'=>$op,
            'reference'=>$p['method']==='gift_card'?'achbot-'.$op:null];
        if (!achbotPaymentEvidenceStoreOutcome($db,$handle,'proven',['proof'=>$proof,'reason'=>null]))
            return ['status'=>'pending','proof'=>null];
        return ['status'=>'proven','proof'=>achbotPaymentEvidenceGetProof($db,$payId)];
    } catch (Throwable $e) {
        try{$db->rollback();}catch(Throwable $x){}
        return ['status'=>'pending','proof'=>null];
    }
}
function achbotPaymentEvidenceGetProof(mysqli $db,int $payId): ?array {
    if ($payId<=0 || !achbotPaymentEvidenceSchemaReady($db)) return null;
    try {
        $q=$db->prepare("SELECT t.*,a.pay_row_id,a.evidence_profile,a.evidence_code,a.evidence_code_sha256,p.user_id
            FROM payment_transactions t JOIN payment_attempts a ON a.id=t.attempt_id JOIN pays p ON p.id=a.pay_row_id
            WHERE a.pay_row_id=? AND t.evidence_state='proven' ORDER BY t.id LIMIT 2");
        $q->bind_param('i',$payId);$q->execute();$rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
        if (count($rows)!==1) return null;
        $t=$rows[0];$op=(string)$t['evidence_operation'];
        $a=['id'=>$t['attempt_id'],'pay_row_id'=>$t['pay_row_id'],'provider'=>$t['provider'],
            'evidence_code'=>$t['evidence_code'],'evidence_code_sha256'=>$t['evidence_code_sha256']];
        $decoded=achbotPaymentEvidenceDecodeOperation(['id'=>$payId,'user_id'=>$t['user_id']],$a,$t);
        $payload=$decoded['payload']??null;
        if (!$payload || !is_array($payload['proof']??null) ||
            $payload['profile_sha256']!==hash('sha256',(string)$t['evidence_profile'])) return null;
        return ['transaction_id'=>(int)$t['id'],'pay_id'=>$payId,'attempt_id'=>(int)$t['attempt_id'],
            'operation'=>$op,'mode'=>$payload['mode'],'pay_sha256'=>$payload['pay_sha256'],
            'quote_sha256'=>$payload['quote_sha256'],'profile_sha256'=>$payload['profile_sha256'],
            'proof_sha256'=>$decoded['sha256'],
            'evidence'=>$payload['expected'],'consumption'=>$payload['proof']];
    } catch (Throwable $e) {return null;}
}
/** Pure original settle-proof reader shared by settlement and historical
 * conditions. A consumed-only or unauthenticated observation proves no
 * monetary confirmation. The caller owns the row selection and locking. */
function achbotPaymentEvidenceVerifiedSettlement(array $pay,array $a,array $t): ?array {
    $p=achbotPaymentEvidenceSnapshot($pay,$a);
    if (!$p || $p['pay_sha256']!==achbotPaymentEvidencePayFingerprint($pay) ||
        (int)$t['attempt_id']!==(int)$a['id'] || $t['provider']!==$a['provider'] ||
        $t['evidence_state']!=='proven' || $t['evidence_proven_at']===null) return null;
    $decoded=achbotPaymentEvidenceDecodeOperation($pay,$a,$t);
    $payload=$decoded['payload']??null;
    if (!$payload || !is_array($payload['proof']??null) ||
        $payload['profile_sha256']!==$p['profile_sha256'] ||
        $payload['pay_sha256']!==$p['pay_sha256'] ||
        $payload['quote_sha256']!==$p['quote_sha256'] ||
        $payload['mode']!=='settle') return null;
    return $decoded;
}
function achbotPaymentEvidenceValidateProofLocked(mysqli $db,array $pay,array $proof): bool {
    if (!achbotPaymentEvidenceSchemaReady($db) || (int)($pay['id']??0)!==(int)($proof['pay_id']??0))
        return false;
    try {
        $active=$db->query('SELECT @@in_transaction AS active');
        if (!$active || (int)($active->fetch_assoc()['active']??0)!==1) return false;
        $payId=(int)$pay['id'];$tid=(int)($proof['transaction_id']??0);
        $q=$db->prepare('SELECT * FROM payment_attempts WHERE pay_row_id=? FOR UPDATE');
        $q->bind_param('i',$payId);$q->execute();$a=$q->get_result()->fetch_assoc();$q->close();
        if (!$a) return false;
        // Previously proven money stays valid even after service invalidation.
        $q=$db->prepare('SELECT * FROM payment_transactions WHERE id=? AND attempt_id=? FOR UPDATE');
        $q->bind_param('ii',$tid,$a['id']);$q->execute();$t=$q->get_result()->fetch_assoc();$q->close();
        if (!$t || ($proof['operation']??null)!==$t['evidence_operation']) return false;
        $decoded=achbotPaymentEvidenceVerifiedSettlement($pay,$a,$t);
        return $decoded!==null && ($proof['proof_sha256']??null)===$decoded['sha256'];
    } catch (Throwable $e) {return false;}
}
