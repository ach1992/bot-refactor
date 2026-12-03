<?php
/** Broadcast dispatch under the canonical per-installation Cron lease. */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__ . '/../../messages/loader.php'; // ACHBOT_TEXT_CATALOG
require_once __DIR__ . '/../Telegram/Response.php';

require_once __DIR__.'/../Broadcast/Storage.php';
require_once __DIR__.'/../Broadcast/Automation.php';
require_once __DIR__.'/../Broadcast/Content.php';

function achbotBroadcastSend(mysqli $connection,string $botUsername,int $primary): void {
    $batchLimit=400;
    $sleepUs=80000;
    // The existing minute-based, sequential Cron has other business jobs.
    // Bound one slice of work, not the total audience or number of slices.
    // An in-flight request can finish; never kill it to satisfy this budget.
    $sendId=0;
    $offset=0;
    $delay=0;
    $claimed=false;$automationFailed=false;
    try {
        // Admission only; the ordinary queue below remains the sole sender.
        // A bounded slice yields to existing manual and other Cron work.
        $until=hrtime(true)+3_000_000_000;
        while (hrtime(true)<$until && achbotAutomationSlice($connection,$primary,time())) {}
    } catch (Throwable $e) {
        $automationFailed=true;
        error_log('achbot_automation_worker_deferred class='.get_class($e).' code='.(int)$e->getCode());
    }
    try {
        achbotBroadcastRecoverInterrupted($connection);
        $info=achbotJobTake($connection,'send_list');
        if (!$info) return;
        $sendId=(int)$info['id'];
        $offset=(int)$info['offset'];
        $claimed=true;

        $type=$info['type'];
        if ($offset===0 && $info['first_updated_at']===null) {
            $msg=$type==='forwardall'?achbotMessage('jobs.broadcast_send.text.5168e99d1c'):
                achbotMessage('jobs.broadcast_send.text.afcd1bb579');
            achbotJobNotice('broadcast',$sendId,'started',$msg);
        }

        $buttons=[[['text'=>achbotMessage('legacy_buttons.start_bot'),
            'url'=>"https://t.me/$botUsername?start=buy"]]];
        $tracking=achbotAdWindows($info);
        $keys=json_encode(['inline_keyboard'=>$buttons],JSON_THROW_ON_ERROR);
        $usersList=achbotBroadcastJobRecipients($connection,$info,$offset,$batchLimit);

        if ($usersList->num_rows===0) {
            $usersList->free();
            // bc_messages has a unique (broadcast_id,userid) key. Count only
            // durable positive message IDs, independent of live audience or
            // dispatch cursor. An empty/failed query cannot invent success.
            $ackCount=achbotBroadcastAckCount($connection,$sendId);
            $msg=$type==='forwardall'?achbotMessage('jobs.broadcast_send.text.2c23963c7c'):
                achbotMessage('jobs.broadcast_send.text.684e7d6efc');
            $msg.=achbotMessage('jobs.broadcast_send.text.f9f933d21b',['count'=>$ackCount]).
                achbotMessage('jobs.broadcast_send.text.2e434e30b2')."\n\n".achbotBroadcastOutcomeText(achbotBroadcastOutcomeCounts($connection,$sendId));
            // Commit the state before the optional notification. Cancellation
            // wins if already recorded, and a report failure cannot reopen it.
            $completed=markFinished($connection,'send_list',$sendId);
            $claimed=false;
            if ($completed) achbotJobNotice('broadcast',$sendId,'completed',$msg);
            return;
        }

        // Claim each recipient durably BEFORE any possible external send.
        // The cursor is not proof of ACK. Never replay an uncertain dispatch.
        $next=0;
        $needsSample=(int)($info['sample_message_id']??0)<=0;
        $sliceUntil=achbotJobSliceDeadline();
        while ($user=$usersList->fetch_assoc()) {
            if (hrtime(true)>=$sliceUntil) break;
            $next=(int)$user['id'];
            $uid=(int)$user['userid'];
            $authorized=achbotBroadcastDispatchAuthorized($connection,$info,$primary);
            if ($authorized===null) throw new RuntimeException('broadcast_permission_unconfirmed');
            if (!$authorized) {
                achbotBroadcastQuery($connection,"UPDATE send_list SET state=4 WHERE id=? AND state=2",[$sendId]);
                $claimed=false;
                achbotJobNotice('broadcast',$sendId,'cancelled',achbotMessage('broadcast.routes.authorization_revoked'));
                return;
            }
            if (!achbotBroadcastClaimRecipient($connection,$info,$offset,$next,$uid)) {
                if (isCancelled($connection,'send_list',$sendId)) {
                    $claimed=false;
                    achbotJobNotice('broadcast',$sendId,'cancelled',
                        achbotMessage('jobs.broadcast_send.button.488a04a1e0',['offset'=>$offset]));
                } else error_log('achbot_broadcast_claim_not_acquired broadcast_id='.$sendId.' user_id='.$uid);
                return;
            }
            $offset=max($offset,$next);
            // Moderation/identity is checked again just before the external
            // send. A newly blocked or replaced user is not replayed.
            if (!achbotBroadcastRecipientCurrent($connection,$next,$uid,$info['delivery_purpose']??null)) {
                achbotBroadcastResolveRecipient($connection,$sendId,$next,$uid,'skipped');
                continue;
            }

            // Exceptions, rejections and missing ACKs are per-recipient
            // outcomes, not reasons to discard or restart the whole batch.
            $sendRes=null;$adToken=null;$recipientKeys=$keys;
            if ($tracking!==null) {
                $adToken=bin2hex(random_bytes(16));
                $adButtons=[[['text'=>achbotMessage('customer_marketing.ad_cta'),
                    'url'=>"https://t.me/$botUsername?start=buy_ad_$adToken"]]];
                $recipientKeys=json_encode(['inline_keyboard'=>$adButtons],JSON_THROW_ON_ERROR);
            }
            $oldContext=$GLOBALS['achbotTelegramDiagnosticContext']??null;
            $GLOBALS['achbotTelegramDiagnosticContext']=['broadcast_id'=>$sendId,'broadcast_recipient'=>$next];
            $fidelity=null;
            try {
                $sendRes=achbotBroadcastSendContent($info,$uid,$recipientKeys,$fidelity);
            } catch (Throwable $error) {
                error_log('achbot_broadcast_dispatch_exception broadcast_id='.$sendId.
                    ' user_id='.$uid.' class='.get_class($error).' code='.(int)$error->getCode());
            } finally {
                if ($oldContext===null) unset($GLOBALS['achbotTelegramDiagnosticContext']);
                else $GLOBALS['achbotTelegramDiagnosticContext']=$oldContext;
            }
            $outcome=\AchBot\Telegram\Response\messageDeliveryOutcome($sendRes,(string)$uid);
            if ($sendRes instanceof \AchBot\Telegram\Response\PreSendFailure) {
                $delay=\AchBot\Telegram\Response\deliveryOutcome($sendRes)['retry_after'];
                achbotBroadcastResolveRecipient($connection,$sendId,$next,$uid,'deferred',null,null,$delay,notSent:$sendRes);
                $claimed=false;
                error_log('achbot_broadcast_pre_send_deferred broadcast_id='.$sendId.' user_id='.$uid.' curl_errno='.$sendRes->errno);
                return;
            } elseif ($outcome['result']==='rejected' && $outcome['code']!==null) {
                $code=$outcome['code'];
                error_log('achbot_broadcast_delivery_rejected code='.$code.
                    ' user_id='.$uid.' broadcast_id='.$sendId);
                if ($code===403 && (str_contains(strtolower($sendRes->description),'bot was blocked by the user') ||
                    str_contains(strtolower($sendRes->description),'user is deactivated'))) {
                    try {
                        achbotBroadcastMarkBlocked($connection,$uid);
                    } catch (Throwable $error) {
                        error_log('achbot_broadcast_block_marker_failed broadcast_id='.$sendId.
                            ' user_id='.$uid.' code='.(int)$error->getCode());
                    }
                }
                if ($code===429) {
                    // Telegram definitely did not accept this request.
                    // Commit retryable state AND the queue's due time before
                    // returning; unknown transport results are never retried.
                    $delay=$outcome['retry_after']??0;
                    achbotBroadcastResolveRecipient($connection,$sendId,$next,$uid,'deferred',429,null,$delay);
                    $claimed=false;
                    error_log('achbot_broadcast_rate_deferred broadcast_id='.$sendId.
                        ' user_id='.$uid.' retry_after='.$delay);
                    return;
                }
                achbotBroadcastResolveRecipient($connection,$sendId,$next,$uid,'rejected',$code);
            } elseif ($outcome['result']==='acknowledged' && isset($outcome['ack']['message_id'])) {
                $sentMsgId=$outcome['ack']['message_id'];
                $recorded=false;
                try {
                    $ackAt=$sendRes->result->date??null;$now=time();
                    if (!is_int($ackAt) || $ackAt<=0 || $ackAt>$now) $ackAt=$now;
                    achbotBroadcastResolveRecipient($connection,$sendId,$next,$uid,'acknowledged',null,$sentMsgId,adToken:$adToken,ackAt:$ackAt,fidelity:$fidelity);
                    $recorded=true;
                } catch (Throwable $error) {
                    // Keep the actual accepted message ID in private
                    // diagnostics. Never resend to compensate for a local
                    // record failure. The next claim still requires SQL.
                    error_log('achbot_broadcast_ack_record_failed broadcast_id='.$sendId.
                        ' user_id='.$uid.' message_id='.$sentMsgId.
                        ' class='.get_class($error).' code='.(int)$error->getCode());
                    // The local commit may be uncertain. Never overwrite a
                    // confirmed ACK; a still-sending claim becomes unknown
                    // on the next exclusive Cron tick.
                }
                if ($recorded && $needsSample) {
                    try {
                        achbotBroadcastQuery($connection,"UPDATE send_list
                            SET sample_userid=?,sample_message_id=?
                            WHERE id=? AND (sample_message_id IS NULL OR sample_message_id=0)",
                            [$uid,$sentMsgId,$sendId]);
                        $needsSample=false;
                    } catch (Throwable $error) {
                        // The recipient ACK is already durable; preview
                        // persistence is a different, optional effect.
                        error_log('achbot_broadcast_sample_record_failed broadcast_id='.$sendId.
                            ' user_id='.$uid.' message_id='.$sentMsgId.' code='.(int)$error->getCode());
                    }
                }
            } else {
                achbotBroadcastResolveRecipient($connection,$sendId,$next,$uid,'unknown');
                error_log('achbot_broadcast_delivery_unknown broadcast_id='.$sendId.' user_id='.$uid);
            }
            usleep($sleepUs);
        }
        $usersList->free();
    } catch (Throwable $error) {
        error_log('achbot_broadcast_worker_deferred broadcast_id='.$sendId.' offset='.$offset.
            ' class='.get_class($error).' code='.(int)$error->getCode());
        // Signal a worker error to the coordinator without serializing SQL
        // or customer content; the other ordered jobs still run.
        throw new RuntimeException('broadcast_worker_deferred',(int)$error->getCode());
    } finally {
        if ($claimed) achbotJobPause($connection,'send_list','broadcast',$sendId,$offset,$delay);
        if ($automationFailed) throw new RuntimeException('automation_worker_deferred');
    }
}

achbotBroadcastSend($connection,$botUsername,(int)($admin??$GLOBALS['admin']??0));
