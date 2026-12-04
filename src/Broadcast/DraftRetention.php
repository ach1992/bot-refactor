<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Storage.php';

/** Only explicitly discarded, never-admitted drafts. Historical state=4
 * with an observed legacy discard bound can age safely; the bound is
 * not a fabricated historical closure timestamp. */
function achbotBroadcastDraftRetentionPayloadColumns(): array {
    return ['text','text_html','chat_id','message_id','file_id','audience_snapshot',
        'automation_draft_config','tracking_seconds','attribution_seconds','button_definition','copy_origin'];
}
function achbotBroadcastDraftRetentionPayloadSql(): string {
    return '('.implode(' OR ',array_map(static fn($key)=>$key.' IS NOT NULL',
        achbotBroadcastDraftRetentionPayloadColumns())).')';
}
function achbotBroadcastDraftRetentionNext(mysqli $db,int $cutoff,int $ceiling,int $after): ?array {
    if ($cutoff<=0) return null;
    return achbotProviderRow($db,'SELECT id FROM send_list WHERE id>? AND id<=? AND '.
        achbotBroadcastDiscardedDraftSql().' AND discarded_not_after<=? AND '.
        achbotBroadcastDraftRetentionPayloadSql().' ORDER BY id LIMIT 1','iis',[$after,$ceiling,gmdate('Y-m-d H:i:s',$cutoff)]);
}
function achbotBroadcastDraftRetentionFactLocked(mysqli $db,int $id,int $cutoff,bool $preview): array {
    if ($id<=0 || $cutoff<=0 || (int)achbotProviderRow($db,'SELECT @@in_transaction AS n')['n']!==1)
        throw new LogicException('broadcast_draft_retention_transaction');
    $skip=['eligible'=>false,'payload_bytes'=>0,'reason'=>null];
    $blocked=$skip;$blocked['reason']='broadcast_draft_evidence_unconfirmed';
    // The original parent lock serializes approval, discard, edit, action
    // admission and template claim. No valid writer admits a state=4 draft.
    $job=achbotProviderRow($db,'SELECT *,UNIX_TIMESTAMP(created_at) AS created_epoch FROM send_list WHERE id=? AND '.
        achbotBroadcastDiscardedDraftSql().' AND discarded_not_after<=? AND '.
        achbotBroadcastDraftRetentionPayloadSql().' FOR UPDATE','is',[$id,gmdate('Y-m-d H:i:s',$cutoff)]);
    if (!$job) return $skip;
    if ((int)$job['created_epoch']<=0 || $job['discarded_not_after']<gmdate('Y-m-d H:i:s',(int)$job['created_epoch']) || (int)$job['offset']!==0 ||
        $job['confirmed_by']!==null || $job['updated_at']!==null ||
        $job['sample_userid']!==null || $job['sample_message_id']!==null ||
        $job['history_summary']!==null || $job['automation_id']!==null ||
        $job['occurrence_at']!==null || $job['automation_actor_row_id']!==null ||
        $job['edit_automation_id']!==null || (int)$job['ad_compacted_ack']!==0 ||
        (int)$job['ad_compacted_touched']!==0 ||
        !preg_match('/^[a-f0-9]{32}$/D',$job['draft_revision']) ||
        ($job['draft_create_key']!==null && !preg_match('/^[a-f0-9]{64}$/D',$job['draft_create_key'])))
        return $blocked;
    // Include logical references without foreign keys, not just schema FKs.
    foreach (['broadcast_automations'=>'template_job_id','broadcast_recipients'=>'broadcast_id',
        'bc_messages'=>'broadcast_id','bc_jobs'=>'broadcast_id','broadcast_history_cleanup'=>'broadcast_id',
        'broadcast_ad_entries'=>'broadcast_id','broadcast_ad_attributions'=>'broadcast_id'] as $table=>$column)
        if (achbotProviderRow($db,"SELECT $column FROM $table WHERE $column=? LIMIT 1 FOR UPDATE",'i',[$id]))
            return $blocked;
    // The creation hash, revision, state, original ID, timestamps and small
    // identity/title/type dimensions remain. No old callback can revive it.
    // Count actual variable-length payload bytes, not estimated fixed fields
    // or physical allocation. Even an empty non-NULL payload can be cleared.
    $bytes=0;
    foreach (['text','text_html','file_id','audience_snapshot','automation_draft_config','button_definition','copy_origin'] as $key)
        if ($job[$key]!==null) $bytes+=strlen($job[$key]);
    if (!$preview) {
        $set=implode(',',array_map(static fn($key)=>$key.'=NULL',achbotBroadcastDraftRetentionPayloadColumns()));
        $q=achbotProviderStatement($db,"UPDATE send_list SET $set WHERE id=? AND state=4",'i',[$id]);
        $n=$q->affected_rows;$q->close();
        if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_draft_retention_write');
    }
    return ['eligible'=>true,'payload_bytes'=>$bytes,'reason'=>null];
}
