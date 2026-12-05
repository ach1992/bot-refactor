<?php
declare(strict_types=1);

if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Contact numbers contain an international country code, sometimes without
 * a plus. Do not guess a domestic region, accept extensions, or let the
 * normalizer extract a number from arbitrary surrounding text. */
function achbotPhoneInternational(string $raw): ?string {
    $raw=preg_replace('/[\s().-]+/u','',trim($raw));
    if ($raw===null || $raw==='') return null;
    if (str_starts_with($raw,'00')) $raw='+'.substr($raw,2);
    elseif ($raw[0]!=='+') $raw='+'.$raw;
    return preg_match('/\A\+[1-9][0-9]{1,14}\z/D',$raw)===1?$raw:null;
}

/** A syntactic country check, not a numbering-plan or line-type lookup.
 * The Owner accepts exceptional cases being handled by explicit exemptions.
 * Mode keys describe the approved UI, not proof of mobile/SIM ownership. */
function achbotPhoneSatisfiesMode(string $canonical,string $mode): bool {
    return match($mode) {
        'mobile'=>achbotPhoneInternational($canonical)===$canonical,
        'iran_mobile'=>preg_match('/\A\+98[1-9][0-9]{9}\z/D',$canonical)===1,
        'off'=>true,
        default=>throw new InvalidArgumentException('phone_mode_invalid')
    };
}

/** A historic value without provenance remains unknown even if the number
 * currently matches the country format. Never infer a confirmation timestamp. */
function achbotPhoneIdentitySatisfies(array $user,string $mode): bool {
    if ($mode==='off') return true;
    if (($user['phone_verification_source']??null)!=='telegram_contact' ||
        !is_string($user['phone_verified_at']??null) ||
        !preg_match('/\A[1-9][0-9]{3}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?\z/D',$user['phone_verified_at']) ||
        !is_string($user['phone']??null)) return false;
    return achbotPhoneSatisfiesMode($user['phone'],$mode);
}

/** Do not disclose or log raw phone values in account/operator summaries. */
function achbotPhoneMasked(?string $raw): ?string {
    if ($raw===null || $raw==='') return null;
    $phone=achbotPhoneInternational($raw);
    if ($phone===null) return '••••';
    return '••••'.substr($phone,-min(4,strlen($phone)-1));
}

/** The webhook ingress authenticates the update. This validates the actor,
 * private source, own-contact ID and typed contact before normalization.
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

/** The caller already owns the unique actor row and the current purpose.
 * Store only the canonical contact and real confirmation time. Repeating
 * the same contact updates provenance, never a financial authorization. */
function achbotPhoneStoreLocked(mysqli $db,array $row,string $phone): void {
    if (!achbotPhoneSatisfiesMode($phone,'mobile') || (int)($row['id']??0)<=0 || (int)($row['userid']??0)<=0)
        throw new DomainException('phone_identity_invalid');
    $q=achbotProviderStatement($db,"UPDATE users SET phone=?,phone_verification_source='telegram_contact',phone_verified_at=UTC_TIMESTAMP(6)
        WHERE id=? AND userid=?",'sii',[$phone,(int)$row['id'],(int)$row['userid']]);
    $q->close();
}
