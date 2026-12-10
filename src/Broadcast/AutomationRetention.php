<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Storage.php';

/** Episode checkpoints have no consumer after the original rule permanently
 * ends. Occurrence identity, frozen recipients, ACK and attribution survive. */
function achbotAutomationRetentionTerminalSql(bool $schedule): string {
    // Mode may change while resumable; the original checkpoints survive.
    return $schedule?"mode='schedule' AND (state IN ('ended','archived') OR (state='finished' AND period_seconds=0))":
        "mode='condition' AND state IN ('ended','archived')";
}
function achbotAutomationRetentionNext(mysqli $db,int $cutoff,int $ceiling,int $after,bool $schedule=false): ?array {
    if ($cutoff<=0) return null;
    return achbotProviderRow($db,"SELECT a.id FROM broadcast_automations a
        WHERE a.id>? AND a.id<=? AND (".achbotAutomationRetentionTerminalSql($schedule).")
        AND a.next_due IS NULL AND a.updated_at<=?
        AND EXISTS (SELECT 1 FROM broadcast_automation_members m WHERE m.automation_id=a.id)
        ORDER BY a.id LIMIT 1",'iis',[$after,$ceiling,gmdate('Y-m-d H:i:s',$cutoff)]);
}
function achbotAutomationRetentionPageLocked(mysqli $db,int $id,int $cutoff,int $after,int $batch,bool $preview,bool $schedule=false): array {
    if ($id<=0 || $cutoff<=0 || $after<0 || $batch<=0 ||
        (int)achbotProviderRow($db,'SELECT @@in_transaction AS n')['n']!==1)
        throw new LogicException('automation_retention_transaction');
    $r=['reason'=>null,'cursor'=>$after,'scanned'=>0,'blocked'=>0,'eligible'=>0,'removed'=>0,'done'=>true];
    // Same rule-first lock as admission and lifecycle control. No terminal
    // rule can admit another occurrence or update its membership.
    $rule=achbotProviderRow($db,"SELECT template_job_id,TIMESTAMPDIFF(SECOND,'1970-01-01 00:00:00',updated_at) AS terminal_time
        FROM broadcast_automations WHERE id=? AND (".achbotAutomationRetentionTerminalSql($schedule).")
        AND next_due IS NULL AND updated_at<=? FOR UPDATE",'is',[$id,gmdate('Y-m-d H:i:s',$cutoff)]);
    if (!$rule || (int)$rule['terminal_time']<=0 || !achbotProviderRow($db,"SELECT id FROM send_list WHERE id=? AND state=5
        AND delivery_purpose IN ('marketing','service') FOR UPDATE",'i',[(int)$rule['template_job_id']]) ||
        achbotProviderRow($db,"SELECT id FROM send_list WHERE automation_id=?
        AND (audience_frozen_at IS NULL OR confirmed_by IS NULL) LIMIT 1",'i',[$id])) {
        $r['reason']='automation_terminal_unconfirmed';
        $r['scanned']=$r['blocked']=(int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM broadcast_automation_members
            WHERE automation_id=? AND user_row_id>?','ii',[$id,$after])['n'];
        return $r;
    }
    $q=achbotProviderStatement($db,'SELECT user_row_id,last_admitted_at FROM broadcast_automation_members
        WHERE automation_id=? AND user_row_id>? ORDER BY user_row_id LIMIT ? FOR UPDATE','iii',[$id,$after,$batch]);
    $ids=[];
    try {
        foreach ($q->get_result() as $row) {
            $r['scanned']++;$r['cursor']=(int)$row['user_row_id'];
            $time=$row['last_admitted_at'];
            if ($time!==null && ((int)$time<=0 || (int)$time>(int)$rule['terminal_time'])) {
                $r['reason']='automation_member_time_unconfirmed';$r['blocked']++;continue;
            }
            $ids[]=(int)$row['user_row_id'];
        }
    } finally {$q->close();}
    $r['done']=$r['scanned']<$batch;$r['eligible']=count($ids);
    if (!$preview && $ids) {
        $q=achbotProviderStatement($db,'DELETE FROM broadcast_automation_members WHERE automation_id=?
            AND user_row_id IN ('.implode(',',array_fill(0,count($ids),'?')).')',str_repeat('i',count($ids)+1),[$id,...$ids]);
        $n=$q->affected_rows;$q->close();
        if ($n!==count($ids) || $db->warning_count!==0) throw new RuntimeException('automation_retention_write');
        $r['removed']=$n;
    }
    return $r;
}
