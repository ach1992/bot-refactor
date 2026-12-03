<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Storage.php';
require_once __DIR__.'/../Finance/ServiceConversionFacts.php';

/** Cohort = the acknowledged recipients of this exact dispatch, not
 * today's audience. Admission is frozen; paid/completed/refund facts
 * continue to evolve with the original service journal. */
function achbotAdReport(mysqli $db,int $id): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
        throw new RuntimeException('ad_report_snapshot');
    try {
        $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=?','i',[$id]);
        if (!$job || !in_array((int)$job['state'],[1,2,3,4],true)) throw new DomainException('ad_report_missing');
        $outcome=achbotBroadcastOutcomeCounts($db,$id);
        $windows=achbotAdDispatchWindows($job);
        if ($windows===null) $result=['measurable'=>false,'outcome'=>$outcome,'windows'=>null,'conversion'=>null];
        else {
            $entry=achbotProviderRow($db,'SELECT COUNT(*) AS n,COALESCE(SUM(last_touch_at IS NOT NULL),0) AS touched
                FROM broadcast_ad_entries WHERE broadcast_id=?','i',[$id]);
            $tracked=(int)$entry['n'];$touched=(int)$entry['touched'];
            $complete=$tracked===$outcome['counts']['acknowledged'];
            $stats=['admitted'=>0,'unknown'=>0,'funded'=>0,'completed'=>0,'paid_operations'=>0,'zero_operations'=>0,
                'recorded'=>0,'acknowledged'=>0,'paid'=>0,'refunded'=>0,'net'=>0];
            $query="SELECT a.user_row_id AS attributed_owner,e.userid AS entry_uid,e.ack_at,e.track_until,
                a.touch_at,a.admitted_at,".achbotServiceConversionColumns()."
                FROM broadcast_ad_attributions a JOIN service_operations o ON o.id=a.service_operation_id
                JOIN broadcast_ad_entries e ON e.broadcast_id=a.broadcast_id AND e.user_row_id=a.user_row_id".
                achbotServiceConversionJoins()."
                WHERE a.broadcast_id=? AND a.service_operation_id>? ORDER BY a.service_operation_id LIMIT 500";
            $cursor=0;$fundedUsers=[];$completedUsers=[];
            do {
                $s=achbotProviderStatement($db,$query,'ii',[$id,$cursor]);$seen=0;
                try {
                    foreach ($s->get_result() as $row) {
                        $cursor=(int)$row['id'];++$seen;++$stats['admitted'];
                        try {
                            if ($row['command_kind']!=='checkout' || (int)$row['attributed_owner']!==(int)$row['user_row_id'] ||
                                (int)$row['entry_uid']!==(int)$row['userid'] || (int)$row['touch_at']<(int)$row['ack_at'] ||
                                (int)$row['touch_at']>=(int)$row['track_until'] || (int)$row['admitted_at']<(int)$row['touch_at'] ||
                                (int)$row['admitted_at']>=achbotAdWindowEnd((int)$row['touch_at'],$windows['attribute']))
                                throw new DomainException('ad_report_binding');
                            $facts=achbotServiceConversionFacts($row,achbotServiceConversionQuote($row));
                            achbotServiceConversionAdd($stats,$facts);
                            if ($facts['funded']) $fundedUsers[(int)$row['user_row_id']]=true;
                            if ($facts['completed']) $completedUsers[(int)$row['user_row_id']]=true;
                        } catch (DomainException|JsonException|InvalidArgumentException $e) {++$stats['unknown'];}
                    }
                } finally {$s->close();}
            } while ($seen===500);
            $stats['unique_funded']=count($fundedUsers);$stats['unique_completed']=count($completedUsers);
            $result=['measurable'=>true,'evidence_complete'=>$complete,'outcome'=>$outcome,'windows'=>$windows,
                'tracked_ack'=>$tracked,'unique_entry'=>$touched,'conversion'=>$stats,
                'entry_rate'=>$complete && $tracked>0?['numerator'=>$touched,'denominator'=>$tracked]:null,
                'funded_rate'=>$complete && $stats['unknown']===0 && $touched>0?['numerator'=>$stats['unique_funded'],'denominator'=>$touched]:null];
        }
        if (!$db->commit()) throw new RuntimeException('ad_report_commit');
        return $result;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}
