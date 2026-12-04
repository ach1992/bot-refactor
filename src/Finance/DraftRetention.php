<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/CheckoutAdmission.php';
require_once __DIR__.'/GatewayClient.php';

/** A compact tombstone is not a sealed original quote. It preserves the
 * current-draft version required by closure/audience readers, the same
 * pays ID/hash/scope and all original statistical dimensions. Only a
 * positively expired never-issued draft can take this representation.
 *
 * Do NOT use this for an issued invoice, including a locally expired one.
 * Receipt pin, provider references and original command fingerprints may
 * still be needed for authentic late settlement.
 */
function achbotDraftRetentionPredicate(bool $locked=false): string {
    $lock=$locked?' LIMIT 1 FOR UPDATE':'';
    return "p.state='expired' AND p.updated_at IS NOT NULL AND p.request_date>0
        AND p.draft_expires_at>0 AND UNIX_TIMESTAMP(p.updated_at)<=?
        AND UNIX_TIMESTAMP(p.updated_at)>=p.request_date
        AND JSON_VALUE(p.checkout_draft_context,'$.version')='1'
        AND ".achbotPayUxDraftWithoutEvidenceSql($locked)."
        AND NOT EXISTS (SELECT 1 FROM discount_redemptions r WHERE r.wallet_pay_id=p.id$lock)";
}
function achbotDraftRetentionContext(): string {
    return '{"version":1,"retention":"closed_draft"}';
}
function achbotDraftRetentionBytes(array $pay): int {
    return strlen((string)($pay['description']??''))+strlen((string)($pay['provider_snapshot']??''))+
        strlen((string)($pay['addon_scope_snapshot']??''))+strlen((string)($pay['checkout_draft_context']??''));
}
/** A positive source-domain classification. Keep unknown/legacy/malformed
 * contexts; never infer the meaning of unsupported draft families. */
function achbotDraftRetentionEligible(array $pay): bool {
    if (!achbotPayUxCurrentDraft($pay) || achbotCheckoutMode($pay)===null ||
        !preg_match('/^[A-Za-z0-9_-]{1,50}$/D',(string)$pay['hash_id']))
        return false;
    try {$context=json_decode((string)$pay['checkout_draft_context'],true,32,JSON_THROW_ON_ERROR);}
    catch (JsonException $e) {return false;}
    return is_array($context) && !array_key_exists('retention',$context);
}
function achbotDraftRetentionPreview(mysqli $db,int $id,int $cutoff): array {
    if ($id<=0 || $cutoff<=0) throw new InvalidArgumentException('draft_retention_preview_input');
    $p=achbotProviderRow($db,'SELECT p.* FROM pays p WHERE p.id=? AND '.
        achbotDraftRetentionPredicate(),'ii',[$id,$cutoff]);
    $bytes=$p && achbotDraftRetentionEligible($p)?achbotDraftRetentionBytes($p)-strlen(achbotDraftRetentionContext()):0;
    return ['eligible'=>$bytes>0,'payload_bytes'=>max(0,$bytes)];
}
/** Called by the maintenance coordinator within the SAME transaction as
 * its progress checkpoint, while it owns the original payment session
 * lease. Nonblocking lease acquisition belongs before the transaction.
 * Serialize owner->pay->dependent journals with ordinary checkout. Do
 * not remove presentation references: a cancelled message can already
 * be Home and its exact old callback identity must survive.
 */
function achbotDraftRetentionCompactLocked(mysqli $db,int $id,int $cutoff): array {
    if ($id<=0 || $cutoff<=0 ||
        (int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        (int)achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS owned','s',
            [achbotHostedWorkerLockName($db,$id)])['owned']!==1)
        throw new LogicException('draft_retention_lease_transaction');
    $skip=['compacted'=>false,'payload_bytes'=>0];
    // Initial nonlocking owner read does not establish eligibility.
    $owner=achbotProviderRow($db,'SELECT user_id FROM pays WHERE id=?','i',[$id]);
    if (!$owner || (int)$owner['user_id']<=0) return $skip;
    achbotPayUxLockDraftOwner($db,(int)$owner['user_id']);
    $p=achbotProviderRow($db,'SELECT p.* FROM pays p WHERE p.id=? AND p.user_id=? AND '.
        achbotDraftRetentionPredicate(true).' FOR UPDATE','iii',[$id,(int)$owner['user_id'],$cutoff]);
    if (!$p || !achbotDraftRetentionEligible($p)) return $skip;
    $context=achbotDraftRetentionContext();$bytes=achbotDraftRetentionBytes($p)-strlen($context);
    if ($bytes<=0) return $skip;
    $q=achbotProviderStatement($db,"UPDATE pays SET description=NULL,provider_snapshot=NULL,
        addon_scope_snapshot=NULL,checkout_draft_context=?,updated_at=updated_at
        WHERE id=? AND state='expired' AND checkout_operation_id IS NULL",'si',[$context,$id]);
    $changed=$q->affected_rows;$q->close();
    if ($changed!==1 || $db->warning_count!==0) throw new RuntimeException('draft_retention_write_unconfirmed');
    return ['compacted'=>true,'payload_bytes'=>$bytes];
}
