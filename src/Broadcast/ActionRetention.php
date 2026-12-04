<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Storage.php';

/** Only duplicate edit bodies in positively completed jobs. Retain
 * message/action identity, cursor, counts, markup and original audit. */
function achbotActionRetentionNext(mysqli $db,int $cutoff,int $ceiling,int $after): ?array {
    if ($cutoff<=0) return null;
    return achbotProviderRow($db,"SELECT id,broadcast_id FROM bc_jobs WHERE id>? AND id<=?
        AND state=3 AND action='edit' AND updated_at<=FROM_UNIXTIME(?)
        AND ok_cnt>0 AND fail_cnt=0 AND unknown_markup_cnt=0
        AND body_source_action_id IS NULL
        AND new_text IS NOT NULL AND new_html IS NOT NULL ORDER BY id LIMIT 1",
        'iii',[$after,$ceiling,$cutoff]);
}
function achbotActionRetentionFactLocked(mysqli $db,array $target,int $cutoff,bool $preview): array {
    $skip=['eligible'=>false,'payload_bytes'=>0,'reason'=>null];
    $blocked=$skip;$blocked['reason']='action_history_evidence_unconfirmed';
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS n')['n']!==1)
        throw new LogicException('action_retention_transaction');
    // Same parent admission lock as action creation and scoped history
    // maintenance. A terminal state=3 cannot be reclaimed by the worker.
    $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? FOR UPDATE','i',[(int)$target['broadcast_id']]);
    if (!$job || (int)$job['state']!==3 || in_array($job['type'],['forwardall','copyall'],true)) return $blocked;
    $a=achbotProviderRow($db,"SELECT * FROM bc_jobs WHERE id=? AND state=3 AND action='edit'
        AND updated_at<=FROM_UNIXTIME(?) FOR UPDATE",'ii',[(int)$target['id'],$cutoff]);
    if (!$a || $a['body_source_action_id']!==null || $a['new_text']===null || $a['new_html']===null) return $skip;
    if ($a['broadcast_id']!==$target['broadcast_id'] || (int)$a['ok_cnt']<=0 ||
        (int)$a['fail_cnt']!==0 || (int)$a['unknown_markup_cnt']!==0 ||
        $a['created_at']>$a['updated_at']) return $blocked;
    // Do not erase unique prior edit content or inferred success. The
    // whole known original ACK cohort and the exact terminal cursor/count
    // must still agree. Active actions and compacted/missing evidence
    // cannot prove that a killed claim had a positive recorded outcome.
    if (achbotProviderRow($db,"SELECT id FROM bc_jobs WHERE broadcast_id=? AND state IN (1,2) LIMIT 1 FOR UPDATE",
        'i',[(int)$target['broadcast_id']])) return $skip;
    try {$facts=achbotBroadcastOutcomeCounts($db,(int)$target['broadcast_id']);}
    catch (JsonException|DomainException $e) {return $blocked;}
    catch (RuntimeException $e) {
        if (in_array($e->getMessage(),['broadcast_outcome_invalid','broadcast_history_summary_invalid',
            'broadcast_history_fidelity_invalid','broadcast_history_total_invalid'],true)) return $blocked;
        throw $e;
    }
    $m=achbotProviderRow($db,'SELECT COUNT(*) AS n,COALESCE(MAX(id),0) AS last,
        COALESCE(SUM(deleted<>0 OR message_id<=0),0) AS bad
        FROM bc_messages WHERE broadcast_id=?','i',[(int)$target['broadcast_id']]);
    if ($facts['total']===null || $facts['counts']['acknowledged']!==(int)$m['n'] ||
        $facts['counts']['unknown'] || $facts['counts']['sending'] ||
        $facts['counts']['pending'] || $facts['counts']['deferred'] ||
        (int)$m['bad']!==0 || (int)$m['n']!==(int)$a['ok_cnt'] ||
        (string)$m['last']!==(string)$a['offset']) return $blocked;
    // The current parent body is mutable on subsequent edit admission.
    // Only an earlier, immutable, exact original action body can own
    // the bytes of a duplicate. Never compact a referenced source or
    // create a chain. The FK prevents deletion of the surviving original.
    if (achbotProviderRow($db,'SELECT id FROM bc_jobs WHERE body_source_action_id=? LIMIT 1 FOR UPDATE',
        'i',[(int)$a['id']])) return $skip;
    $source=achbotProviderRow($db,"SELECT id FROM bc_jobs WHERE broadcast_id=? AND action='edit'
        AND id<? AND state=3 AND body_source_action_id IS NULL
        AND created_at<=updated_at AND ok_cnt=? AND fail_cnt=0 AND unknown_markup_cnt=0
        AND `offset`=CAST(? AS UNSIGNED)
        AND BINARY new_text=BINARY ? AND BINARY new_html=BINARY ?
        ORDER BY id LIMIT 1 FOR UPDATE",'iiisss',[(int)$a['broadcast_id'],(int)$a['id'],
            (int)$a['ok_cnt'],(string)$a['offset'],$a['new_text'],$a['new_html']]);
    if (!$source) return $skip;
    $bytes=strlen($a['new_text'])+strlen($a['new_html']);
    if ($bytes<=0) return $skip;
    if (!$preview) {
        $q=achbotProviderStatement($db,"UPDATE bc_jobs SET new_text=NULL,new_html=NULL,body_source_action_id=?
            WHERE id=? AND state=3 AND action='edit' AND body_source_action_id IS NULL",'ii',[(int)$source['id'],(int)$a['id']]);
        $n=$q->affected_rows;$q->close();
        if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('action_retention_write');
    }
    return ['eligible'=>true,'payload_bytes'=>$bytes,'reason'=>null];
}
