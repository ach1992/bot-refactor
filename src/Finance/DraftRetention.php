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
        AND ".achbotPayUxDraftWithoutEvidenceSql($locked)."
        AND NOT EXISTS (SELECT 1 FROM discount_redemptions r WHERE r.wallet_pay_id=p.id$lock)
        AND NOT EXISTS (SELECT 1 FROM payment_message_refs m WHERE m.pay_row_id=p.id
            AND (m.chat_id<>p.user_id OR m.kind<>'text' OR m.purpose NOT IN ('selector','replace_wait','cancelled'))$lock)";
}
function achbotDraftRetentionContext(): string {
    return '{"version":1,"retention":"closed_draft"}';
}
function achbotDraftRetentionAlreadyCompact(array $pay): bool {
    return $pay['checkout_draft_context']===achbotDraftRetentionContext() &&
        $pay['description']===null && $pay['provider_snapshot']===null && $pay['addon_scope_snapshot']===null;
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
    return achbotCheckoutHistoricalContext($pay);
}
/** Read only source-owned context and scope payload plus necessary identity
 * dimensions. The same positive evidence classifier owns both paths. */
function achbotDraftRetentionPreviewColumns(): string {
    return "p.id,p.user_id,p.updated_at,p.hash_id,p.type,p.day,p.volume,p.price,p.plan_id,p.server_id,p.order_id,
        p.agent_count,p.request_date,p.draft_expires_at,p.description,p.provider_snapshot,p.addon_scope_snapshot,p.checkout_draft_context,
        (".achbotDraftRetentionPredicate().") AS candidate,
        (SELECT COUNT(*) FROM users u WHERE u.userid=p.user_id) AS owner_count,
        COALESCE(OCTET_LENGTH(p.description),0)+COALESCE(OCTET_LENGTH(p.provider_snapshot),0)+
        COALESCE(OCTET_LENGTH(p.addon_scope_snapshot),0)+COALESCE(OCTET_LENGTH(p.checkout_draft_context),0) AS original_bytes";
}
function achbotDraftRetentionPreviewFact(?array $p): array {
    $skip=['eligible'=>false,'payload_bytes'=>0];
    if (!$p || (int)$p['candidate']!==1 ||
        achbotDraftRetentionAlreadyCompact($p)) return $skip;
    if ((int)$p['owner_count']!==1 || !achbotDraftRetentionEligible($p))
        return $skip+['reason'=>'draft_evidence_unconfirmed'];
    $bytes=(int)$p['original_bytes']-strlen(achbotDraftRetentionContext());
    return ['eligible'=>$bytes>0,'payload_bytes'=>max(0,$bytes)];
}
function achbotDraftRetentionPreview(mysqli $db,int $id,int $cutoff): array {
    if ($id<=0 || $cutoff<=0) throw new InvalidArgumentException('draft_retention_preview_input');
    $p=achbotProviderRow($db,'SELECT '.achbotDraftRetentionPreviewColumns().' FROM pays p WHERE p.id=?',
        'ii',[$cutoff,$id]);
    return achbotDraftRetentionPreviewFact($p);
}

/** Indexed closure-time/ID keyset for both read-only preview and execution.
 * The current schema's secondary index already has the original PK suffix.
 * No extra history index or OFFSET scan; no total cap. */
function achbotDraftRetentionScope(int $cutoff,int $ceiling,?string $afterTime,int $afterId): array {
    $where="p.state='expired' AND p.updated_at<=FROM_UNIXTIME(?) AND p.id<=?
        AND NOT (p.description IS NULL AND p.provider_snapshot IS NULL AND p.addon_scope_snapshot IS NULL AND BINARY p.checkout_draft_context <=> '{\"version\":1,\"retention\":\"closed_draft\"}')";
    $types='ii';$values=[$cutoff,$ceiling];
    if ($afterTime!==null) {
        $where.=' AND (p.updated_at>? OR (p.updated_at=? AND p.id>?))';
        $types.='ssi';array_push($values,$afterTime,$afterTime,$afterId);
    }
    return [$where,$types,$values];
}
function achbotDraftRetentionNextTarget(mysqli $db,int $cutoff,int $ceiling,?string $afterTime,int $afterId): ?array {
    if ($cutoff<=0) return null;
    [$where,$types,$values]=achbotDraftRetentionScope($cutoff,$ceiling,$afterTime,$afterId);
    return achbotProviderRow($db,"SELECT p.id,p.updated_at FROM pays p FORCE INDEX(idx_pays_state_updated_at)
        WHERE $where ORDER BY p.updated_at,p.id LIMIT 1",$types,$values);
}
function achbotDraftRetentionPreviewPage(mysqli $db,int $cutoff,int $ceiling,?string $afterTime,int $afterId,int $batch): array {
    $r=['scanned'=>0,'eligible'=>0,'blocked'=>0,'payload_bytes'=>0,'cursor_id'=>$afterId,'cursor_time'=>$afterTime];
    if ($batch<=0) throw new InvalidArgumentException('draft_retention_page_size');
    if ($cutoff<=0) return $r;
    [$where,$types,$values]=achbotDraftRetentionScope($cutoff,$ceiling,$afterTime,$afterId);
    $q=achbotProviderStatement($db,'SELECT '.achbotDraftRetentionPreviewColumns().
        " FROM pays p FORCE INDEX(idx_pays_state_updated_at) WHERE $where ORDER BY p.updated_at,p.id LIMIT ?",
        'i'.$types.'i',[$cutoff,...$values,$batch]);
    try {
        foreach ($q->get_result() as $p) {
            ++$r['scanned'];$r['cursor_id']=(int)$p['id'];$r['cursor_time']=$p['updated_at'];
            $fact=achbotDraftRetentionPreviewFact($p);
            $r['eligible']+=(int)$fact['eligible'];$r['blocked']+=(int)isset($fact['reason']);$r['payload_bytes']+=$fact['payload_bytes'];
        }
    } finally {$q->close();}
    return $r;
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
    if (!$owner) return $skip;
    if ((int)$owner['user_id']<=0) return $skip+['reason'=>'draft_evidence_unconfirmed'];
    // Missing/ambiguous historical owners are not disposable evidence.
    // Reuse the exact existing checkout owner lock and classification.
    if (!achbotPayUxLockDraftOwner($db,(int)$owner['user_id'],false)) {
        $candidate=achbotProviderRow($db,'SELECT p.id FROM pays p WHERE p.id=? AND '.achbotDraftRetentionPredicate(),'ii',[$id,$cutoff]);
        return $candidate?$skip+['reason'=>'draft_evidence_unconfirmed']:$skip;
    }
    $p=achbotProviderRow($db,'SELECT p.* FROM pays p WHERE p.id=? AND p.user_id=? AND '.
        achbotDraftRetentionPredicate(true).' FOR UPDATE','iii',[$id,(int)$owner['user_id'],$cutoff]);
    if (!$p || achbotDraftRetentionAlreadyCompact($p)) return $skip;
    if (!achbotDraftRetentionEligible($p)) return $skip+['reason'=>'draft_evidence_unconfirmed'];
    $context=achbotDraftRetentionContext();$bytes=achbotDraftRetentionBytes($p)-strlen($context);
    if ($bytes<=0) return $skip;
    $q=achbotProviderStatement($db,"UPDATE pays SET description=NULL,provider_snapshot=NULL,
        addon_scope_snapshot=NULL,checkout_draft_context=?,updated_at=updated_at
        WHERE id=? AND state='expired' AND checkout_operation_id IS NULL",'si',[$context,$id]);
    $changed=$q->affected_rows;$q->close();
    if ($changed!==1 || $db->warning_count!==0) throw new RuntimeException('draft_retention_write_unconfirmed');
    return ['compacted'=>true,'payload_bytes'=>$bytes];
}
