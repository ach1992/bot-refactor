<?php
declare(strict_types=1);

if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** The pinned upstream PHP-lite distribution uses the application's existing
 * native mbstring. No Composer/install/network action occurs at runtime. */
function achbotPhoneNumberUtil(): \libphonenumber\PhoneNumberUtil {
    static $registered=false;
    if (!$registered) {
        spl_autoload_register(static function(string $name): void {
            $prefix='libphonenumber\\';
            if (!str_starts_with($name,$prefix)) return;
            $relative=substr($name,strlen($prefix));
            if (!preg_match('/\A[A-Za-z_][A-Za-z0-9_]*(?:\\\\[A-Za-z_][A-Za-z0-9_]*)*\z/D',$relative)) return;
            $file=__DIR__.'/../../third_party/libphonenumber-lite/src/'.str_replace('\\','/',$relative).'.php';
            if (is_file($file)) require $file;
        });
        $registered=true;
    }
    return \libphonenumber\PhoneNumberUtil::getInstance();
}

/** Contact numbers contain an international country code, sometimes without
 * a plus. Do not guess a domestic region, accept extensions, or let the
 * upstream parser extract a number from arbitrary surrounding text. */
function achbotPhoneInternational(string $raw): ?string {
    $raw=preg_replace('/[\s().-]+/u','',trim($raw));
    if ($raw===null || $raw==='') return null;
    if (str_starts_with($raw,'00')) $raw='+'.substr($raw,2);
    elseif ($raw[0]!=='+') $raw='+'.$raw;
    return preg_match('/\A\+[1-9][0-9]{1,14}\z/D',$raw)===1?$raw:null;
}

/** Classification describes a numbering plan, not SIM ownership or
 * reachability. Fixed-or-mobile is explicitly ambiguous, not fixed-only. */
function achbotPhoneClassify(string $raw): ?array {
    $canonical=achbotPhoneInternational($raw);
    if ($canonical===null) return null;
    $util=achbotPhoneNumberUtil();
    try {
        $number=$util->parse($canonical,null);
    } catch (\libphonenumber\NumberParseException $e) {return null;}
    if (!$util->isValidNumber($number) ||
        $util->format($number,\libphonenumber\PhoneNumberFormat::E164)!==$canonical)
        return null;
    $kind=match($util->getNumberType($number)) {
        \libphonenumber\PhoneNumberType::MOBILE=>'mobile',
        \libphonenumber\PhoneNumberType::FIXED_LINE_OR_MOBILE=>'fixed_or_mobile',
        default=>'other'
    };
    return ['canonical'=>$canonical,'region'=>$util->getRegionCodeForNumber($number),'kind'=>$kind];
}

function achbotPhoneSatisfiesMode(array $number,string $mode): bool {
    return match($mode) {
        'mobile'=>in_array($number['kind'],['mobile','fixed_or_mobile'],true),
        'iran_mobile'=>$number['region']==='IR' && $number['kind']==='mobile',
        'off'=>true,
        default=>throw new InvalidArgumentException('phone_mode_invalid')
    };
}

/** A historic value without provenance remains unknown even if the number
 * currently matches a mobile range. Never infer a confirmation timestamp. */
function achbotPhoneIdentitySatisfies(array $user,string $mode): bool {
    if ($mode==='off') return true;
    if (($user['phone_verification_source']??null)!=='telegram_contact' ||
        !is_string($user['phone_verified_at']??null) ||
        !preg_match('/\A[1-9][0-9]{3}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?\z/D',$user['phone_verified_at']) ||
        !is_string($user['phone']??null)) return false;
    $number=achbotPhoneClassify($user['phone']);
    return $number!==null && $number['canonical']===$user['phone'] && achbotPhoneSatisfiesMode($number,$mode);
}

/** Do not disclose or log raw phone values in account/operator summaries. */
function achbotPhoneMasked(?string $raw): ?string {
    if ($raw===null || $raw==='') return null;
    $phone=achbotPhoneInternational($raw);
    if ($phone===null) return '••••';
    return '••••'.substr($phone,-min(4,strlen($phone)-1));
}

/** The webhook ingress authenticates the update. This validates the actor,
 * private source, own-contact ID and typed contact before classification.
 * A Contact from an arbitrary forward/other user is not self-contact. */
function achbotPhoneOwnContact($update,int $actor): ?string {
    require_once __DIR__.'/../Telegram/Conversation.php';
    $message=\AchBot\Telegram\Conversation\source($update,$actor,false);
    $contact=$message->contact??null;
    if (!is_object($contact) || ($contact->user_id??null)!==$actor ||
        !is_string($contact->phone_number??null) ||
        isset($message->forward_origin) || isset($message->forward_from) ||
        isset($message->forward_date)) return null;
    return $contact->phone_number;
}
