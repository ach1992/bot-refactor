<?php
/** Current broadcast message actions under the canonical Cron lease. */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__ . '/../../messages/loader.php'; // ACHBOT_TEXT_CATALOG
require_once __DIR__ . '/../Telegram/Response.php';
require_once __DIR__ . '/../Presentation/Labels.php';

/** Pin's existing cursor claim and durable uncertainty marker must
 * commit together before any Telegram request. A crash after claim keeps
 * that exact message, not the entire broadcast, ineligible for Deep. */
function achbotMessageActionClaim(mysqli $db,mysqli_stmt $claim,int $broadcastId,array $row,string $action): ?bool {
    if ($action!=='pin') return achbotJobClaim($db,$claim)?false:null;
    if (!$db->begin_transaction()) throw new RuntimeException('message_action_claim_begin',$db->errno);
    try {
        if (!achbotProviderRow($db,'SELECT id FROM send_list WHERE id=? FOR UPDATE','i',[$broadcastId]))
            throw new RuntimeException('message_action_claim_parent');
        if (!achbotJobClaim($db,$claim)) {$db->rollback();return null;}
        $current=achbotProviderRow($db,'SELECT userid,message_id,pin_uncertain,pinned,deleted FROM bc_messages
            WHERE id=CAST(? AS UNSIGNED) AND broadcast_id=? FOR UPDATE','si',[(string)$row['id'],$broadcastId]);
        if (!$current || (int)$current['userid']!==(int)$row['userid'] ||
            (int)$current['message_id']!==(int)$row['message_id'] ||
            (int)$current['pinned']!==0 || (int)$current['deleted']!==0)
            throw new RuntimeException('message_action_claim_identity');
        $prior=(int)$current['pin_uncertain']!==0;
        achbotBroadcastQuery($db,'UPDATE bc_messages SET pin_uncertain=1 WHERE id=CAST(? AS UNSIGNED)',[(string)$row['id']]);
        if ($db->warning_count!==0 || !$db->commit()) throw new RuntimeException('message_action_claim_commit',$db->errno);
        return $prior;
    } catch (Throwable $error) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        throw $error;
    }
}

/** Only confirmed actions update local message flags. Definite failure
 * clears this claim's uncertainty, never older unresolved pin evidence.
 * Serialize changed eligibility with the existing cleanup parent lock.
 * A late result after cancellation cannot silently widen queued Deep. */
function achbotMessageActionRecord(mysqli $db,int $jobId,int $broadcastId,string $rowId,string $action,bool $ok,
    bool $unknownMarkup=false,?string $replacement=null,bool $pinPrior=false,bool $definiteFailure=false): void {
    if (!$db->begin_transaction()) throw new RuntimeException('message_action_record_begin',$db->errno);
    try {
        $set=$ok?match($action) {
            'pin'=>'pinned=1,pinned_at=NOW(),pin_uncertain=0',
            'unpin'=>'pinned=0,pinned_at=NULL,pin_uncertain=0',
            'delete'=>'deleted=1,deleted_at=NOW(),pinned=0,pinned_at=NULL,pin_uncertain=0',
            'edit'=>null,
        }:($action==='pin' && $definiteFailure && !$pinPrior?'pin_uncertain=0':null);
        if ($set!==null) {
            if (!achbotProviderRow($db,'SELECT id FROM send_list WHERE id=? FOR UPDATE','i',[$broadcastId]))
                throw new RuntimeException('message_action_record_parent');
            $before=achbotProviderRow($db,'SELECT pinned,pin_uncertain FROM bc_messages WHERE id=CAST(? AS UNSIGNED)
                AND broadcast_id=? FOR UPDATE','si',[$rowId,$broadcastId]);
            achbotBroadcastQuery($db,"UPDATE bc_messages SET $set WHERE id=CAST(? AS UNSIGNED) AND broadcast_id=?",[$rowId,$broadcastId]);
            if ($db->warning_count!==0) throw new RuntimeException('message_action_record_warning');
            if ($before && ((int)$before['pinned']!==0 || (int)$before['pin_uncertain']!==0) &&
                ($action!=='pin' || (!$ok && $definiteFailure && !$pinPrior))) {
                // Unpin/delete ACK or definite pin rejection can make a
                // retained identity newly eligible. Require a fresh preview
                // rather than substituting it into a previously queued plan.
                achbotBroadcastQuery($db,"UPDATE broadcast_history_cleanup SET state='reconfirm',finished_at=UTC_TIMESTAMP(6)
                    WHERE broadcast_id=? AND mode=2 AND state='queued'",[$broadcastId]);
                if ($db->warning_count!==0) throw new RuntimeException('message_action_cleanup_reconfirm_warning');
            }
        }
        if ($ok && $action==='edit' && $replacement!==null)
            achbotBroadcastQuery($db,'UPDATE bc_messages SET reply_markup=? WHERE id=CAST(? AS UNSIGNED)',[$replacement,$rowId]);
        $counter=$ok?'ok_cnt':'fail_cnt';
        $extra=$unknownMarkup?',unknown_markup_cnt=unknown_markup_cnt+1':'';
        achbotBroadcastQuery($db,"UPDATE bc_jobs SET $counter=$counter+1$extra,updated_at=IF(state=4,NOW(),updated_at) WHERE id=?",[$jobId]);
        if ($db->warning_count!==0 || !$db->commit()) throw new RuntimeException('message_action_record_commit',$db->errno);
    } catch (Throwable $error) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        throw $error;
    }
}

function achbotMessageActions(mysqli $connection): void {
    $limit=200;
    $sleepUs=40000;
    $jobId=0;
    $offset='0';
    $delay=0;
    $claimed=false;
    $claim=null;
    try {
        $job=achbotJobTake($connection,'bc_jobs');
        if (!$job) return;
        $jobId=(int)$job['id'];
        $broadcastId=(int)$job['broadcast_id'];
        $action=(string)$job['action'];
        $offset=(string)$job['offset'];
        $claimed=true;
        if ($offset==='0' && $job['first_state']===1)
            achbotJobNotice('message_action',$jobId,'started',achbotMessage('jobs.message_actions.button.5d55dfe1f8',
                ['bc_jobId'=>$jobId,'action'=>\AchBot\Presentation\Labels\broadcastAction($action),'broadcastId'=>$broadcastId]));

        $sendType='text';
        if ($action==='edit') {
            $source=achbotBroadcastQuery($connection,"SELECT type FROM send_list WHERE id=? AND state=3",[$broadcastId]);
            $row=$source->fetch_assoc();$source->free();
            if (!$row || in_array($row['type'],['forwardall','copyall'],true))
                throw new RuntimeException('message_action_edit_source_unavailable');
            $sendType=$row['type'];
        }
        $filter=match($action) {
            'pin'=>' AND pinned=0',
            'unpin'=>' AND pinned=1',
            default=>'',
        };
        $rows=achbotBroadcastQuery($connection,"SELECT id,userid,message_id,reply_markup FROM bc_messages
            WHERE broadcast_id=? AND deleted=0 AND message_id>0 AND id>CAST(? AS UNSIGNED) $filter
            ORDER BY id LIMIT $limit",[$broadcastId,$offset]);
        if ($rows->num_rows===0) {
            $rows->free();
            $completed=markFinished($connection,'bc_jobs',$jobId);
            $claimed=false;
            if ($completed) {
                $body=achbotMessage('jobs.message_actions.button.8ece62920c',
                    ['bc_jobId'=>$jobId,'action'=>\AchBot\Presentation\Labels\broadcastAction($action),'broadcastId'=>$broadcastId]);
                try {
                    $counts=achbotProviderRow($connection,'SELECT ok_cnt,fail_cnt,unknown_markup_cnt FROM bc_jobs WHERE id=?','i',[$jobId]);
                    if ($counts) {
                        $body.="\n".achbotMessage('broadcast.cta.action_summary',['ok'=>$counts['ok_cnt'],'fail'=>$counts['fail_cnt']]);
                        if ((int)$counts['unknown_markup_cnt']>0) $body.="\n".achbotMessage('broadcast.cta.skipped_unknown',['count'=>$counts['unknown_markup_cnt']]);
                    }
                } catch (Throwable $error) {error_log('achbot_message_action_summary_unavailable job_id='.$jobId.' class='.get_class($error));}
                achbotJobNotice('message_action',$jobId,'completed',$body);
            }
            return;
        }
        $next='0';
        $claim=achbotJobClaimStatement($connection,'bc_jobs',$next,$jobId,$offset);
        $sliceUntil=achbotJobSliceDeadline();
        while ($row=$rows->fetch_assoc()) {
            if (hrtime(true)>=$sliceUntil) break;
            $next=(string)$row['id'];$uid=(int)$row['userid'];$mid=(int)$row['message_id'];
            $pinPrior=achbotMessageActionClaim($connection,$claim,$broadcastId,$row,$action);
            if ($pinPrior===null) {
                if (isCancelled($connection,'bc_jobs',$jobId)) {
                    $claimed=false;
                    achbotJobNotice('message_action',$jobId,'cancelled',
                        achbotMessage('jobs.message_actions.button.76bf7d1a9d',['bc_jobId'=>$jobId]));
                } else error_log('achbot_message_action_claim_not_acquired job_id='.$jobId.' row_id='.$next);
                return;
            }
            $offset=$next;
            $res=null;$replacement=null;
            $markup=$action==='edit'?achbotBroadcastKnownMarkup($row['reply_markup']):null;
            if ($action==='edit' && $markup===null) {
                $replacement=achbotBroadcastKnownMarkup($job['replacement_markup']);
                $markup=$replacement;
                if ($markup===null) {
                    // Historical markup cannot be inferred from a title or
                    // token hash. Do not touch the actual message.
                    try {achbotMessageActionRecord($connection,$jobId,$broadcastId,$next,$action,false,true);}
                    catch (Throwable $error) {error_log('achbot_message_action_record_failed job_id='.$jobId.' row_id='.$next.' class='.get_class($error));}
                    continue;
                }
            }
            $oldContext=$GLOBALS['achbotTelegramDiagnosticContext']??null;
            if ($action==='edit') $GLOBALS['achbotTelegramDiagnosticContext']=['exact_markup'=>true];
            try {
                $res=match($action) {
                    'pin'=>pinOne($uid,$mid),
                    'unpin'=>unpinOne($uid,$mid),
                    // Deleting the exact message does not need a separate
                    // unpin request (or its unsafe omitted-ID fallback).
                    'delete'=>deleteOne($uid,$mid),
                    'edit'=> $sendType==='text'
                        ?bot('editMessageText',['chat_id'=>$uid,'message_id'=>$mid,
                            'text'=>(string)$job['new_html'],'reply_markup'=>$markup,'parse_mode'=>'HTML'])
                        :bot('editMessageCaption',['chat_id'=>$uid,'message_id'=>$mid,
                            'caption'=>(string)$job['new_html'],'reply_markup'=>$markup,'parse_mode'=>'HTML']),
                };
            } catch (Throwable $error) {
                error_log('achbot_message_action_dispatch_exception job_id='.$jobId.' row_id='.$next.
                    ' class='.get_class($error).' code='.(int)$error->getCode());
            } finally {
                if ($oldContext===null) unset($GLOBALS['achbotTelegramDiagnosticContext']);
                else $GLOBALS['achbotTelegramDiagnosticContext']=$oldContext;
            }
            $outcome=\AchBot\Telegram\Response\deliveryOutcome($res);
            $ok=$action==='edit'
                ?\AchBot\Telegram\Response\messageDeliveryOutcome($res,(string)$uid,$mid)['result']==='acknowledged'
                :($outcome['result']==='acknowledged' && ($res->result??null)===true);
            if (!$ok) error_log('achbot_message_action_unconfirmed job_id='.$jobId.' row_id='.$next.
                ' result='.$outcome['result'].' code='.(int)($outcome['code']??0));
            try {
                $saved=$ok && $replacement!==null
                    ?(\AchBot\Telegram\Response\isEditNoop($res)?$replacement:achbotBroadcastAcknowledgedMarkup($res,$replacement))
                    :null;
                achbotMessageActionRecord($connection,$jobId,$broadcastId,$next,$action,$ok,false,$saved,$pinPrior,
                    in_array($outcome['result'],['rejected','local_failed'],true));
            } catch (Throwable $error) {
                // Do not repeat an external action to compensate for a
                // failed local write. The next recipient needs its own claim.
                error_log('achbot_message_action_record_failed job_id='.$jobId.' row_id='.$next.
                    ' acknowledged='.(int)$ok.' class='.get_class($error).' code='.(int)$error->getCode());
            }
            if ($outcome['code']===429) {
                $delay=$outcome['retry_after']??0;
                error_log('achbot_message_action_rate_deferred job_id='.$jobId.' row_id='.$next.' retry_after='.$delay);
                return;
            }
            usleep($sleepUs);
        }
        $rows->free();
    } catch (Throwable $error) {
        error_log('achbot_message_action_worker_deferred job_id='.$jobId.' offset='.$offset.
            ' class='.get_class($error).' code='.(int)$error->getCode());
        throw new RuntimeException('message_action_worker_deferred',(int)$error->getCode());
    } finally {
        safeClose($claim);
        if ($claimed) achbotJobPause($connection,'bc_jobs','message_action',$jobId,$offset,$delay);
    }
}

achbotMessageActions($connection);
