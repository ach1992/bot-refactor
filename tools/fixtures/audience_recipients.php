<?php
declare(strict_types=1);

namespace AchBotFixture;

require_once dirname(__DIR__,2).'/src/Broadcast/Storage.php';

/** Test-only synthetic job, rolled back after exercising the actual
 * service-recipient materializer and frozen recipient cursor. Service
 * purpose intentionally excludes marketing consent from membership. */
function frozenServiceRecipients(\mysqli $db,array $definition,int $now,int $pageSize): array {
    if ((int)\achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 || $pageSize<=0)
        throw new \RuntimeException('fixture_audience_transaction');
    if (!$db->begin_transaction()) throw new \RuntimeException('fixture_audience_begin');
    try {
        $segment=\achbotSegmentWriteLocked($db,9001,9001,null,null,'Fixture audience',$definition,$now);
        $snapshot=['kind'=>'segment']+$segment;
        $stmt=\achbotProviderStatement($db,"INSERT INTO send_list(type,text,text_html,state,target_group,
            audience_snapshot,audience_frozen_at,confirmed_by,delivery_purpose)
            VALUES ('text','fixture','fixture',1,?,?,UTC_TIMESTAMP(6),9001,'service')",
            'ss',[\achbotBroadcastSnapshotGroup($snapshot),\achbotBroadcastSnapshotJson($snapshot)]);
        $id=(int)$db->insert_id;
        $inserted=$stmt->affected_rows;
        $stmt->close();
        if ($id<=0 || $inserted!==1 || $db->warning_count!==0)
            throw new \RuntimeException('fixture_audience_job_insert');
        $count=\achbotBroadcastFreezeRecipientsLocked($db,$id,$snapshot,'service',$now);
        $job=\achbotProviderRow($db,'SELECT * FROM send_list WHERE id=?','i',[$id]);
        if ($job===null) throw new \RuntimeException('fixture_audience_job_missing');
        $ids=[];$after=0;
        do {
            $result=\achbotBroadcastJobRecipients($db,$job,$after,$pageSize);
            $rows=$result->fetch_all(MYSQLI_ASSOC);$result->free();
            if (count($rows)>$pageSize) throw new \RuntimeException('fixture_audience_page_size');
            foreach ($rows as $row) {
                if ((int)$row['id']<=$after) throw new \RuntimeException('fixture_audience_cursor');
                $after=(int)$row['id'];
                $ids[]=(int)$row['userid'];
            }
        } while ($rows);
        if (count($ids)!==$count || count(array_unique($ids))!==$count)
            throw new \RuntimeException('fixture_audience_materialization');
        return $ids;
    } finally {
        if (!$db->rollback()) throw new \RuntimeException('fixture_audience_rollback');
    }
}
