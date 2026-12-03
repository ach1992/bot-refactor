<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Telegram/Conversation.php';
require_once __DIR__.'/GatewayClient.php';

/**
 * The payment message registry holds per-target projection state. Staff
 * identities and immutable payment facts remain in their original ledgers.
 * Every reference has an explicit purpose; retired identities are tombstones,
 * not successful edits, and may never become projection targets again.
 */
function achbotPayUxRegister(mysqli $db,int $payId,int $actor,int $message,string $purpose,string $kind='text'): bool {
    if ($payId<=0 || $actor<=0 || $message<=0 ||
        !in_array($purpose,['selector','invoice','status','receipt','receipt_view','recovery','recover_edit'],true) ||
        !in_array($kind,['text','media'],true)) return false;
    if (!achbotPayUxTable($db,'payment_message_refs')) return false;
    try {
        $s=$db->prepare("INSERT INTO payment_message_refs (pay_row_id,chat_id,message_id,kind,purpose)
            SELECT id,?,?,?,? FROM pays WHERE id=? AND user_id=?
            ON DUPLICATE KEY UPDATE id=payment_message_refs.id");
        $s->bind_param('iissii',$actor,$message,$kind,$purpose,$payId,$actor);
        $ok=$s->execute() && $s->affected_rows===1;$s->close();
        if ($ok) return true;
        $row=achbotPayUxRef($db,$payId,$actor,$message);
        return $row!==null && $row['retired_reason']===null &&
            $row['purpose']===$purpose && $row['kind']===$kind;
    } catch (Throwable $error) {
        error_log('achbot_payment_message_registration_deferred pay_id='.$payId.
            ' code='.(int)$error->getCode().' class='.get_class($error));
        return false;
    }
}

/** Called only for the exact journaled receipt acknowledgement in its
 * finish transaction. A verified callback may have registered the same
 * bot message before the Telegram send response arrived. */
function achbotPayUxRecordReceiptAck(mysqli $db,int $payId,int $actor,int $message,array $packet): bool {
    if (!achbotPayUxRegister($db,$payId,$actor,$message,'receipt_view')) {
        $ref=achbotPayUxRef($db,$payId,$actor,$message);
        if (!$ref || $ref['purpose']!=='receipt' || $ref['kind']!=='text') return false;
        $s=achbotProviderStatement($db,"UPDATE payment_message_refs SET purpose='receipt_view'
            WHERE id=? AND purpose='receipt'",'i',[(int)$ref['id']]);$s->close();
    }
    $ref=achbotPayUxRef($db,$payId,$actor,$message);
    if (!$ref) return false;
    // Do not resurrect a definite target loss if a callback raced the ACK.
    if ($ref['retired_reason']!==null) return true;
    $digest=achbotPayUxProjectionDigest('text',(string)$packet['text'],(string)$packet['keys']);
    $s=achbotProviderStatement($db,'UPDATE payment_message_refs SET synced_digest=COALESCE(synced_digest,?),updated_at=updated_at
        WHERE id=? AND retired_reason IS NULL','si',[$digest,(int)$ref['id']]);$s->close();
    return true;
}

function achbotPayUxSelectorPurpose(string $purpose): bool {
    return in_array($purpose,['selector','replace_wait'],true);
}

function achbotPayUxProjectionDigest(string $kind,string $body,string $keys): string {
    return hash('sha256',$kind."\n".$body."\n".$keys);
}

/** Project an already recorded staff receipt, not a new send. */
function achbotPayUxStaffRef(mysqli $db,array $pay,int $chat,int $message): ?array {
    $payId=(int)$pay['id'];
    if ($payId<=0 || $chat<=0 || $message<=0) return null;
    $owned=false;
    foreach (achbotReceiptMessageTargets($db,$pay) as $target)
        if ($target['chat_id']===$chat && $target['message_id']===$message) {$owned=true;break;}
    if (!$owned) return null;
    $q=achbotProviderStatement($db,"INSERT INTO payment_message_refs(pay_row_id,chat_id,message_id,kind,purpose)
        VALUES (?,?,?,'text','staff') ON DUPLICATE KEY UPDATE id=payment_message_refs.id",
        'iii',[$payId,$chat,$message]);
    $q->close();
    return achbotProviderRow($db,"SELECT *,updated_at<=NOW(6) AS due FROM payment_message_refs
        WHERE pay_row_id=? AND chat_id=? AND message_id=? AND purpose='staff'",'iii',[$payId,$chat,$message]);
}

function achbotPayUxTrackMessage(mysqli $db,int $payId,int $actor,$response,string $purpose,string $kind='text'): bool {
    $id=\AchBot\Telegram\Conversation\acknowledgedMessage($response,$actor);
    return $id!==null && achbotPayUxRegister($db,$payId,$actor,$id,$purpose,$kind);
}

function achbotPayUxRef(mysqli $db,int $payId,int $actor,int $message): ?array {
    if ($payId<=0 || $actor<=0 || $message<=0) return null;
    $s=$db->prepare('SELECT r.*,r.updated_at<=NOW(6) AS due FROM payment_message_refs r JOIN pays p ON p.id=r.pay_row_id
        WHERE r.pay_row_id=? AND r.chat_id=? AND r.message_id=? AND p.user_id=? AND r.purpose NOT IN (\'staff\',\'attention\')');
    $s->bind_param('iiii',$payId,$actor,$message,$actor);
    $s->execute();$row=$s->get_result()->fetch_assoc();$s->close();
    return $row?:null;
}

/** Cancellation is presentation ownership, not a financial state. Keep
 * the original message tombstone even after successful Telegram cleanup. */
function achbotPayUxReceiptCancellation(mysqli $db,int $payId): ?int {
    $row=achbotProviderRow($db,"SELECT id FROM payment_message_refs
        WHERE pay_row_id=? AND purpose IN ('cancelled','cancel_keys') ORDER BY id DESC LIMIT 1",'i',[$payId]);
    return $row?(int)$row['id']:null;
}
function achbotPayUxReceiptCancelled(mysqli $db,int $payId): bool {
    return achbotPayUxReceiptCancellation($db,$payId)!==null;
}

/** Called with owner/invoice locks and the original payment lease held.
 * Known disposable instructions are retired by the common projector;
 * unproven historical receipt references can lose controls but not text. */
function achbotPayUxCancelInstructionsLocked(mysqli $db,int $payId,int $actor): bool {
    $s=achbotProviderStatement($db,"UPDATE payment_message_refs SET
        purpose=CASE WHEN purpose='receipt' THEN 'cancel_keys' ELSE 'cancelled' END,
        synced_digest=NULL,updated_at=GREATEST(updated_at,NOW(6))
        WHERE pay_row_id=? AND chat_id=? AND purpose IN ('selector','replace_wait','invoice','status','receipt','recovery','recover_edit')",
        'ii',[$payId,$actor]);$s->close();
    return achbotPayUxReceiptCancelled($db,$payId);
}

function achbotPayUxClaimRecoveryRequest(mysqli $db,int $marker,int $updateId,bool $respectWait=false): bool {
    if ($marker<=0 || $updateId<=0) return false;
    $wait=$respectWait?' AND (last_status_requested_at IS NULL OR last_status_requested_at<=NOW(6))':'';
    $s=achbotProviderStatement($db,"UPDATE payment_message_refs
        SET last_status_update_id=?,last_status_requested_at=NOW(6),updated_at=updated_at
        WHERE id=? AND purpose IN ('cancelled','cancel_keys')
        AND (last_status_update_id IS NULL OR last_status_update_id<?
            OR last_status_requested_at<DATE_SUB(NOW(6),INTERVAL 7 DAY))".$wait,
        'iii',[$updateId,$marker,$updateId]);
    $ok=$s->affected_rows===1;$s->close();return $ok;
}

function achbotPayUxRecoveryNotice(array $pay,int $marker): array {
    return [achbotMessage('legacy_messages.operation_canceled')."\n\n".
        achbotPayUxReference($pay).achbotMessage('payment.payment_lifecycle.cancelled_recovery'),
        inlineKeyboard([[['text'=>achbotMessage('payment.payment_lifecycle.previous_payment_review'),
            'callback_data'=>'rv_'.$marker]]])];
}

/** Known exact edit targets can safely retry after either lost ACK or
 * rejection. Never turn a failed text edit into a successful markup ACK. */
function achbotPayUxRecoveryEdit(mysqli $db,array $pay,array $ref,int $marker): string {
    [$body,$keys]=achbotPayUxRecoveryNotice($pay,$marker);
    $actor=(int)$ref['chat_id'];$message=(int)$ref['message_id'];
    try {$reply=bot('editMessageText',['chat_id'=>$actor,'message_id'=>$message,
        'text'=>$body,'reply_markup'=>$keys,'parse_mode'=>'HTML','disable_web_page_preview'=>true]);}
    catch (Throwable $ignored) {$reply=null;}
    $outcome=\AchBot\Telegram\Response\messageDeliveryOutcome($reply,(string)$actor,$message);
    if ($outcome['result']==='acknowledged') {
        $s=achbotProviderStatement($db,"UPDATE payment_message_refs SET purpose='recovery',synced_digest=NULL
            WHERE id=? AND purpose='recover_edit' AND retired_reason IS NULL",'i',[(int)$ref['id']]);$s->close();
        return 'acknowledged';
    }
    if ($outcome['result']==='rejected' && \AchBot\Telegram\Response\editTargetFailure($reply)!==null) {
        return achbotPayUxRetire($db,$ref,'message_not_editable')?'retired':'deferred';
    }
    $delay=$outcome['retry_after']??180;
    $s=achbotProviderStatement($db,'UPDATE payment_message_refs SET updated_at=DATE_ADD(NOW(6),INTERVAL ? SECOND)
        WHERE id=? AND retired_reason IS NULL','ii',[$delay,(int)$ref['id']]);$s->close();
    error_log('achbot_receipt_recovery_edit_deferred pay_id='.(int)$pay['id'].' ref_id='.(int)$ref['id'].' result='.$outcome['result']);
    return 'deferred';
}

/** A send is attempted once after cancellation or on a new authenticated
 * Home action. Unknown sends are never blindly repeated by Cron. */
function achbotPayUxSendRecoveryNotice(mysqli $db,array $pay,int $marker): void {
    [$body,$keys]=achbotPayUxRecoveryNotice($pay,$marker);
    $actor=(int)$pay['user_id'];
    try {$reply=sendMessage($body,$keys,'HTML',$actor);} catch (Throwable $ignored) {$reply=null;}
    $outcome=\AchBot\Telegram\Response\messageDeliveryOutcome($reply,(string)$actor);
    $message=$outcome['ack']['message_id']??null;
    if ($message!==null && achbotPayUxRegister($db,(int)$pay['id'],$actor,$message,'recovery')) return;
    if ($outcome['retry_after']!==null) {
        $s=achbotProviderStatement($db,'UPDATE payment_message_refs
            SET last_status_requested_at=DATE_ADD(NOW(6),INTERVAL ? SECOND),updated_at=updated_at WHERE id=?',
            'ii',[$outcome['retry_after'],$marker]);$s->close();
    }
    error_log('achbot_receipt_recovery_send_deferred pay_id='.(int)$pay['id'].' result='.$outcome['result']);
}

/** Restart-safe rediscovery via existing deliberate Home navigation.
 * Only payments missing an acknowledged notice are eligible. An exact
 * pending edit remains owned by the projector; never send beside it. */
function achbotPayUxRecoverMissingNotices(mysqli $db,int $actor,$update): void {
    $updateId=$update->update_id??null;
    if (!is_int($updateId) || $updateId<=0 ||
        !\AchBot\Telegram\Conversation\source($update,$actor,isset($update->callback_query))) return;
    try {
        $s=achbotProviderStatement($db,"SELECT p.id FROM pays p
            JOIN payment_attempts a ON a.pay_row_id=p.id
            JOIN payment_message_refs m ON m.pay_row_id=p.id AND m.chat_id=p.user_id
            WHERE p.user_id=? AND p.state IN ('pending','expired','service_superseded')
            AND a.stage='pending' AND m.purpose IN ('cancelled','cancel_keys')
            AND m.id=(SELECT MAX(r.id) FROM payment_message_refs r WHERE r.pay_row_id=p.id
                AND r.purpose IN ('cancelled','cancel_keys'))
            AND (m.last_status_requested_at IS NULL OR m.last_status_requested_at<=NOW(6))
            AND NOT EXISTS (SELECT 1 FROM payment_message_refs r WHERE r.pay_row_id=p.id
                AND r.chat_id=p.user_id AND r.purpose IN ('recovery','recover_edit') AND r.retired_reason IS NULL)
            ORDER BY COALESCE(m.last_status_requested_at,m.created_at),m.id",'i',[$actor]);
        $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
        // Bound actual network sends, not eligibility scans: an unreadable
        // old invoice cannot starve later valid recovery candidates.
        $budget=8;
        foreach ($rows as $row) {
            if ($budget<=0) break;
            $id=(int)$row['id'];
            $sent=achbotPayUxWithLease($db,$id,static function() use($db,$id,$actor,$updateId): bool {
                $facts=achbotPayUxProjectionSource($db,$id);
                if (!$facts || !$facts[1] || !empty($facts[0]['projection_unknown']) ||
                    (int)$facts[0]['user_id']!==$actor ||
                    !achbotManualReceiptEligible($facts[0],$facts[1],(string)$facts[1]['provider'])) return false;
                $marker=achbotPayUxReceiptCancellation($db,$id);
                if (!$marker || achbotProviderRow($db,"SELECT id FROM payment_message_refs WHERE pay_row_id=?
                    AND chat_id=? AND purpose IN ('recovery','recover_edit') AND retired_reason IS NULL",'ii',[$id,$actor]) ||
                    !achbotPayUxClaimRecoveryRequest($db,$marker,$updateId,true)) return false;
                achbotPayUxSendRecoveryNotice($db,$facts[0],$marker);
                return true;
            },false);
            if ($sent) --$budget;
        }
    } catch (Throwable $error) {
        error_log('achbot_receipt_recovery_home_deferred actor='.$actor.' class='.get_class($error));
    }
}

/** Recover a failed registration only from an actual, current bot-authored
 * private callback carrying this exact action. Never infer ownership of an
 * arbitrary clicked message or revive an already retired identity. */
function achbotPayUxSelectorRef(mysqli $db,int $payId,int $actor,int $message,$update): ?array {
    if (achbotPayUxReceiptCancelled($db,$payId)) return null;
    $row=achbotPayUxRef($db,$payId,$actor,$message);
    if ($row!==null && ($row['retired_reason']!==null || !achbotPayUxSelectorPurpose($row['purpose']))) return null;
    $verified=\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$message);
    if ($row===null && (!$verified || !achbotPayUxRegister($db,$payId,$actor,$message,'selector'))) return null;
    $row??=achbotPayUxRef($db,$payId,$actor,$message);
    // An old selector remains usable during an uncertain replacement.
    // Even a same-hash no-op coupon must NOT resolve the send claim from
    // that old message. Only a proven newer delivered selector can do so.
    $marker=achbotPayUxSelectorReplacement($db,$payId,$actor);
    if ($verified && $row && $marker && (int)$row['id']>(int)$marker['id'] &&
        $message>(int)$marker['message_id']) {
        $pay=achbotProviderRow($db,'SELECT hash_id FROM pays WHERE id=? AND user_id=?','ii',[$payId,$actor]);
        $action=(string)($update->callback_query->data??'');
        if ($pay && str_ends_with($action,'_'.$pay['hash_id'])) {
            achbotPayUxClearSelectorReplacement($db,$payId,$actor);
            achbotPayUxCleanupSelectors($db,$payId,$actor,$message);
        }
    }
    return $row;
}

/** Pin a replacement dispatch to the newest existing exact selector,
 * active or definitively retired. Its identity, retirement and digest
 * are independent of the send claim. No new row, fake message or schema. */
function achbotPayUxSelectorReplacement(mysqli $db,int $payId,int $actor): ?array {
    return achbotProviderRow($db,"SELECT id,message_id FROM payment_message_refs WHERE pay_row_id=? AND chat_id=?
        AND purpose='replace_wait' ORDER BY id DESC LIMIT 1",'ii',[$payId,$actor]);
}
function achbotPayUxSelectorReplacementPending(mysqli $db,int $payId,int $actor): bool {
    return achbotPayUxSelectorReplacement($db,$payId,$actor)!==null;
}
function achbotPayUxClaimSelectorReplacement(mysqli $db,int $payId,int $actor): bool {
    if (achbotPayUxSelectorReplacementPending($db,$payId,$actor)) return false;
    // Initial draft creation still owns its first publication. Replacements
    // always have a real reference on which to persist the dispatch fence.
    $ref=achbotProviderRow($db,"SELECT id FROM payment_message_refs WHERE pay_row_id=? AND chat_id=?
        AND purpose='selector' AND (retired_reason IS NULL OR retired_reason IN ('quote_replaced','message_missing'))
        ORDER BY id DESC LIMIT 1",'ii',[$payId,$actor]);
    if (!$ref) return true;
    $s=achbotProviderStatement($db,"UPDATE payment_message_refs SET purpose='replace_wait'
        WHERE id=? AND purpose='selector'",'i',[(int)$ref['id']]);
    $ok=$s->affected_rows===1;$s->close();return $ok;
}
function achbotPayUxClearSelectorReplacement(mysqli $db,int $payId,int $actor): void {
    $s=achbotProviderStatement($db,"UPDATE payment_message_refs SET purpose='selector'
        WHERE pay_row_id=? AND chat_id=? AND purpose='replace_wait'",
        'ii',[$payId,$actor]);$s->close();
}

/** Record the exact current acknowledged selector. A safe edit of an old
 * card does not establish delivery of a different, uncertain send. */
function achbotPayUxSelectorPublished(mysqli $db,int $payId,int $actor,int $message,string $body,string $keys): bool {
    $ref=achbotPayUxRef($db,$payId,$actor,$message);
    if (!$ref || !achbotPayUxSelectorPurpose($ref['purpose']) || $ref['retired_reason']!==null) return false;
    $digest=achbotPayUxProjectionDigest('text',$body,$keys);
    $s=achbotProviderStatement($db,"UPDATE payment_message_refs SET synced_digest=?,updated_at=NOW(6)
        WHERE id=? AND purpose IN ('selector','replace_wait') AND retired_reason IS NULL",'si',[$digest,(int)$ref['id']]);$s->close();
    $marker=achbotPayUxSelectorReplacement($db,$payId,$actor);
    if ($marker && (int)$ref['id']>(int)$marker['id']) achbotPayUxClearSelectorReplacement($db,$payId,$actor);
    return true;
}

/** Delete only an exact registered, unadmitted bot-owned selector.
 * Retirement requires a definite deletion or missing response. */
function achbotCheckoutDeleteSelector(mysqli $db,array $ref): bool {
    $id=(int)$ref['pay_row_id'];$actor=(int)$ref['chat_id'];$message=(int)$ref['message_id'];
    $fresh=achbotPayUxRef($db,$id,$actor,$message);
    if (!$fresh || (int)$fresh['id']!==(int)$ref['id'] ||
        !achbotPayUxSelectorPurpose($fresh['purpose']) || $fresh['retired_reason']!==null ||
        !achbotPayUxDraftWithoutEvidence($db,$id,$actor)) return false;
    try {$reply=delMessage($message,$actor);} catch (Throwable $ignored) {$reply=null;}
    $outcome=\AchBot\Telegram\Response\deliveryOutcome($reply);
    $deleted=$outcome['result']==='acknowledged' && !array_key_exists('error_code',(array)$reply) && ($reply->result??null)===true;
    $missing=$outcome['result']==='rejected' && $outcome['code']===400 &&
        str_contains(strtolower((string)($reply->description??'')),'message to delete not found');
    return ($deleted || $missing) && achbotPayUxRetire($db,$ref,'quote_replaced');
}

/** The surviving exact selector has been acknowledged or verified by its
 * real current callback. Never clean up on an unresolved send or after
 * an admission. A refused cleanup cannot initiate another send. */
function achbotPayUxCleanupSelectors(mysqli $db,int $id,int $actor,int $message): void {
    if (achbotPayUxSelectorReplacementPending($db,$id,$actor) ||
        !achbotPayUxDraftWithoutEvidence($db,$id,$actor)) return;
    $keep=achbotPayUxRef($db,$id,$actor,$message);
    if (!$keep || !achbotPayUxSelectorPurpose($keep['purpose']) || $keep['retired_reason']!==null) return;
    $q=achbotProviderStatement($db,"SELECT * FROM payment_message_refs
        WHERE pay_row_id=? AND chat_id=? AND purpose='selector' AND retired_reason IS NULL AND message_id<>?
        ORDER BY id",'iii',[$id,$actor,$message]);
    $refs=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    foreach ($refs as $ref)
        if (!achbotCheckoutDeleteSelector($db,$ref))
            achbotDiagnosticEvent('achbot.finance.checkout_selector_cleanup_deferred',
                ['pay_id'=>$id,'actor_id'=>$actor,'operational_ref'=>'selector:'.(int)$ref['id'],'reason'=>'checkout_selector_cleanup_unconfirmed'],'warning');
}

/** The source of a recovery click is retained rather than overwritten
 * when its original presentation is not known. */
function achbotPayUxRecoveryRef(mysqli $db,int $payId,int $actor,int $message,$update): ?array {
    $row=achbotPayUxRef($db,$payId,$actor,$message);
    if (achbotPayUxReceiptCancelled($db,$payId)) {
        if ($row && in_array($row['purpose'],['cancelled','cancel_keys','recover_edit'],true)) return null;
        require_once __DIR__.'/ReceiptHelpers.php';
        $facts=achbotPayUxProjectionSource($db,$payId);
        if (!$facts || !empty($facts[0]['projection_unknown']) || !$facts[1] ||
            achbotManualReceiptEligible($facts[0],$facts[1],(string)$facts[1]['provider'])) return null;
        // Once the original proof is admitted, a verified retained status
        // callback may recover its delivery ACK just as before cancellation.
    }
    if ($row) return $row['retired_reason']===null?$row:null;
    if (!\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$message) ||
        !achbotPayUxRegister($db,$payId,$actor,$message,'receipt')) return null;
    return achbotPayUxRef($db,$payId,$actor,$message);
}

/** An exact acknowledged receipt is a mutable status view, unlike a
 * retained history message recovered solely from its callback. Older
 * receipt refs can be recognized by their original delivery journal. */
function achbotPayUxReceiptView(mysqli $db,int $payId,int $actor,bool $includeRetired=false): ?array {
    return achbotProviderRow($db,"SELECT r.*,r.updated_at<=NOW(6) AS due FROM payment_message_refs r
        WHERE r.pay_row_id=? AND r.chat_id=? AND r.kind='text' AND (?=1 OR r.retired_reason IS NULL)
        AND (r.purpose='receipt_view' OR (r.purpose='receipt' AND EXISTS (
            SELECT 1 FROM payment_followup_intents f JOIN payment_followup_attempts a ON a.intent_id=f.id
            WHERE f.pay_row_id=r.pay_row_id AND f.stage='receipt_admitted' AND f.role='customer'
            AND f.recipient=CAST(r.chat_id AS CHAR) AND a.result='acknowledged'
            AND a.ack_chat_id=r.chat_id AND a.ack_message_id=r.message_id)))
        ORDER BY r.retired_reason IS NULL DESC,r.id LIMIT 1",'iii',[$payId,$actor,(int)$includeRetired]);
}

/** An explicit status recovery send has one durable claim per update.
 * A replay of the same delivery cannot blindly resend on an unknown ACK.
 * A newer user click remains a recovery action, not an automatic retry.
 * Telegram may restart update numbering after a week without updates;
 * a long-idle reference can accept the next authenticated update epoch. */
function achbotPayUxClaimStatusRequest(mysqli $db,array $ref,int $updateId): bool {
    if ($updateId<=0) return false;
    $id=(int)$ref['id'];
    $s=$db->prepare('UPDATE payment_message_refs SET last_status_update_id=?,last_status_requested_at=NOW(6),updated_at=updated_at
        WHERE id=? AND (retired_reason IS NULL OR retired_reason IN (\'message_missing\',\'message_not_editable\',\'receipt_replaced\')) AND (last_status_update_id IS NULL OR last_status_update_id<?
            OR last_status_requested_at<DATE_SUB(NOW(6),INTERVAL 7 DAY))');
    $s->bind_param('iii',$updateId,$id,$updateId);$ok=$s->execute() && $s->affected_rows===1;$s->close();
    return $ok;
}

/** All changes of semantic ownership and transport effects for a payment
 * share its existing database-scoped session lease. No SQL transaction
 * is held across a Telegram request. */
function achbotPayUxWithLease(mysqli $db,int $payId,callable $action,$busy=null) {
    $lease=achbotOriginalDispatchLeaseBegin($db,$payId);
    if (!in_array($lease,['owned','borrowed'],true)) return $busy;
    try {return $action();}
    finally {achbotOriginalDispatchLeaseEnd($db,$payId,$lease);}
}

/** Under the original payment lease, a selector is disposable only
 * until an actual admission exists. Recover the committed invoice/status
 * rather than losing its last projection on a stale Back/Cancel. */
function achbotPayUxRetireNavigation(mysqli $db,array $ref): bool {
    $pay=(int)$ref['pay_row_id'];$actor=(int)$ref['chat_id'];
    if (!achbotPayUxSelectorPurpose($ref['purpose']) || $ref['retired_reason']!==null) return false;
    // Browser admission uses the original pay row lock, even without a
    // Telegram session lease. Classify and retire atomically against it.
    if (!$db->begin_transaction()) return false;
    try {
        $locked=achbotProviderRow($db,'SELECT id FROM pays WHERE id=? AND user_id=? FOR UPDATE','ii',[$pay,$actor]);
        if (!$locked || !achbotPayUxDraftWithoutEvidence($db,$pay,$actor)) {
            $db->rollback();
            achbotPayUxSyncMessages($db,$pay);
            return false;
        }
        if (!achbotPayUxRetire($db,$ref,'navigation')) {
            $db->rollback();return false;
        }
        if (!$db->commit()) throw new RuntimeException('payment_navigation_commit_unknown');
        return true;
    } catch (Throwable $error) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        throw $error;
    }
}

/** Explicit Cancel closes the unissued draft, not just one presentation.
 * The original pay row serializes every admission (including browser/wallet).
 * Ordinary catalogue navigation deliberately retains its old narrower rule. */
function achbotPayUxCancelDraft(mysqli $db,array $ref,?string $expectedHash=null): bool {
    $pay=(int)$ref['pay_row_id'];$actor=(int)$ref['chat_id'];
    if (!achbotPayUxSelectorPurpose($ref['purpose']) || $ref['retired_reason']!==null) return false;
    if (!$db->begin_transaction()) return false;
    try {
        $locked=achbotProviderRow($db,'SELECT id FROM pays WHERE id=? AND user_id=? FOR UPDATE','ii',[$pay,$actor]);
        if (!$locked || !achbotPayUxDraftWithoutEvidence($db,$pay,$actor)) {
            $db->rollback();achbotPayUxSyncMessages($db,$pay);return false;
        }
        $current=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$pay]);
        if (!$current || ($expectedHash!==null && !hash_equals($expectedHash,(string)$current['hash_id'])) ||
            !achbotPayUxCurrentDraft($current) || !in_array($current['state'],['pending','send'],true)) {
            $db->rollback();return false;
        }
        $s=achbotProviderStatement($db,"UPDATE pays SET state='expired',updated_at=NOW() WHERE id=? AND state IN ('pending','send')",'i',[$pay]);
        $changed=$s->affected_rows;$s->close();
        if ($changed!==1) throw new RuntimeException('draft_cancel_write_unconfirmed');
        // Other issued presentations remain exact cleanup targets. The
        // clicked selector becomes ordinary Home only after this commit.
        $s=achbotProviderStatement($db,"UPDATE payment_message_refs SET purpose='cancelled',synced_digest=NULL,
            retired_reason=CASE WHEN id=? THEN 'cancelled' ELSE NULL END,
            updated_at=GREATEST(updated_at,NOW(6))
            WHERE pay_row_id=? AND chat_id=? AND purpose IN ('selector','replace_wait') AND retired_reason IS NULL",
            'iii',[(int)$ref['id'],$pay,$actor]);
        $changed=$s->affected_rows;$s->close();
        if ($changed<1 || !achbotPayUxReceiptCancelled($db,$pay))
            throw new RuntimeException('draft_cancel_reference_unconfirmed');
        if (!$db->commit()) throw new RuntimeException('draft_cancel_commit_unknown');
        return true;
    } catch (Throwable $error) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        throw $error;
    }
}

/** A cancelled draft is a durable domain outcome; an old callback is not
 * authority to edit a message which may already be ordinary Home. */
function achbotPayUxCancelledDraftCallback(mysqli $db,int $payId,int $actor,int $message,string $hash,$update): bool {
    if (!\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$message)) return false;
    $ref=achbotPayUxRef($db,$payId,$actor,$message);
    if (!$ref || $ref['purpose']!=='cancelled') return false;
    $pay=achbotProviderRow($db,"SELECT id FROM pays WHERE id=? AND user_id=? AND hash_id=? AND state='expired'",
        'iis',[$payId,$actor,$hash]);
    return $pay!==null && achbotPayUxDraftWithoutEvidence($db,$payId,$actor);
}

function achbotPayUxRetire(mysqli $db,array $ref,string $reason): bool {
    $id=(int)$ref['id'];$pay=(int)$ref['pay_row_id'];
    $s=$db->prepare('UPDATE payment_message_refs SET retired_reason=? WHERE id=? AND pay_row_id=? AND retired_reason IS NULL');
    $s->bind_param('sii',$reason,$id,$pay);$ok=$s->execute() && $s->affected_rows===1;$s->close();
    return $ok;
}

function achbotPayUxChangePurpose(mysqli $db,array $ref,string $purpose): bool {
    if (!in_array($purpose,['invoice','status'],true) || !achbotPayUxSelectorPurpose($ref['purpose'])) return false;
    $id=(int)$ref['id'];$pay=(int)$ref['pay_row_id'];
    $s=$db->prepare("UPDATE payment_message_refs SET purpose=?,synced_digest=NULL,updated_at=GREATEST(updated_at,NOW(6))
        WHERE id=? AND pay_row_id=? AND purpose IN ('selector','replace_wait') AND retired_reason IS NULL");
    $s->bind_param('sii',$purpose,$id,$pay);$ok=$s->execute() && $s->affected_rows===1;$s->close();
    return $ok;
}

function achbotPayUxEditAccepted($reply,int $chat,int $message): bool {
    return \AchBot\Telegram\Response\messageDeliveryOutcome($reply,(string)$chat,$message)['result']==='acknowledged';
}

function achbotPayUxEditFailureCategory($reply): string {
    if (!is_object($reply)) return 'transport_unavailable';
    $code=(int)($reply->error_code??0);
    $target=\AchBot\Telegram\Response\editTargetFailure($reply);
    if ($target==='followup_edit_target_missing') return 'message_missing';
    if ($target==='followup_edit_target_uneditable') return 'message_not_editable';
    if ($code===403) return 'access_denied';
    if ($code===429) return 'rate_limited';
    if ($code>=500) return 'telegram_server_error';
    return 'telegram_rejected';
}

/** Retain an exact acknowledged digest, or record a truthful failure.
 * A missing/non-editable target is retired only on complete definite rejection.
 * A rate limit is honored; transport ambiguity never triggers a second call.
 * Markup fallback is only for a definite 400 content/shape rejection, not
 * missing/deleted/forbidden messages or a rate limit. */
function achbotPayUxApplyProjection(mysqli $db,array $ref,string $body,string $keys,bool $markupOnly=false): string {
    $id=(int)$ref['id'];$pay=(int)$ref['pay_row_id'];
    $chat=(int)$ref['chat_id'];$message=(int)$ref['message_id'];
    if ($ref['retired_reason']!==null) return 'retired';
    $digest=achbotPayUxProjectionDigest($markupOnly?'markup':$ref['kind'],$body,$keys);
    if (($ref['synced_digest']??null)===$digest) return 'unchanged';
    if (isset($ref['due']) && (int)$ref['due']!==1) return 'deferred';
    $method=$markupOnly?'editMessageReplyMarkup':($ref['kind']==='media'?'editMessageCaption':'editMessageText');
    $payload=['chat_id'=>$chat,'message_id'=>$message,'reply_markup'=>$keys];
    if (!$markupOnly) {
        $payload[$ref['kind']==='media'?'caption':'text']=$body;
        $payload['parse_mode']='HTML';
        if ($ref['kind']!=='media') $payload['disable_web_page_preview']=true;
    }
    try {$response=bot($method,$payload);} catch (Throwable $e) {$response=null;}
    if (achbotPayUxEditAccepted($response,$chat,$message)) {
        $s=$db->prepare('UPDATE payment_message_refs SET synced_digest=?,updated_at=NOW(6) WHERE id=? AND pay_row_id=? AND retired_reason IS NULL');
        $s->bind_param('sii',$digest,$id,$pay);$s->execute();$s->close();
        return 'acknowledged';
    }
    $outcome=\AchBot\Telegram\Response\deliveryOutcome($response);
    $category=achbotPayUxEditFailureCategory($response);
    $definite=$outcome['result']==='rejected';
    $fallback=false;$retired=false;
    if ($definite && in_array($category,['message_missing','message_not_editable'],true)) {
        $retired=achbotPayUxRetire($db,$ref,$category);
    } else {
        if (!$markupOnly && $definite && $outcome['code']===400) {
            try {
                $r=bot('editMessageReplyMarkup',['chat_id'=>$chat,'message_id'=>$message,'reply_markup'=>$keys]);
                $fallback=achbotPayUxEditAccepted($r,$chat,$message);
                $fallbackOutcome=\AchBot\Telegram\Response\deliveryOutcome($r);
                if ($fallbackOutcome['result']==='rejected' && in_array(achbotPayUxEditFailureCategory($r),['message_missing','message_not_editable'],true))
                    $retired=achbotPayUxRetire($db,$ref,achbotPayUxEditFailureCategory($r));
                if (($fallbackOutcome['retry_after']??0)>($outcome['retry_after']??0))
                    $outcome['retry_after']=$fallbackOutcome['retry_after'];
            } catch (Throwable $ignored) {}
        }
        $retry=$outcome['retry_after']??($category==='access_denied'?21600:180);
        $s=$db->prepare('UPDATE payment_message_refs SET updated_at=DATE_ADD(NOW(6),INTERVAL ? SECOND)
            WHERE id=? AND pay_row_id=? AND retired_reason IS NULL');
        $s->bind_param('iii',$retry,$id,$pay);$s->execute();$s->close();
    }
    $code=is_object($response)?max(0,min(599,(int)($response->error_code??0))):0;
    error_log('achbot_payment_telegram_edit_deferred pay_id='.$pay.' ref_id='.$id.
        ' kind='.$ref['kind'].' category='.$category.' tg_code='.$code.' markup_only='.($fallback?'1':'0'));
    return $retired?'retired':'deferred';
}

/** Read original facts, never interpret a failed lookup as nonadmission. */
function achbotPayUxProjectionSource(mysqli $db,int $payId): ?array {
    $s=$db->prepare('SELECT * FROM pays WHERE id=?');$s->bind_param('i',$payId);
    $s->execute();$pay=$s->get_result()->fetch_assoc();$s->close();
    if (!$pay) return null;
    $attempt=null;
    try {
        $s=$db->prepare('SELECT * FROM payment_attempts WHERE pay_row_id=?');
        $s->bind_param('i',$payId);$s->execute();$attempt=$s->get_result()->fetch_assoc()?:null;$s->close();
        $pay['superseded']=achbotPayUxHasNewer($db,$pay);
        $pay['receipt_cancelled']=achbotPayUxReceiptCancelled($db,$payId);
        if ($attempt && achbotPayUxHostedProvider((string)$attempt['provider']) &&
            !empty($attempt['payment_id'])) {
            $q=achbotProviderStatement($db,'SELECT payment_id,observed_status FROM payment_transactions
                WHERE attempt_id=? AND provider=? ORDER BY id LIMIT 2','is',[(int)$attempt['id'],$attempt['provider']]);
            $children=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
            $pay['projection_hosted_observation']=count($children)===1 &&
                (string)$children[0]['payment_id']===(string)$attempt['payment_id']
                ?(string)$children[0]['observed_status']:'unknown';
        }
    } catch (Throwable $error) {
        $pay['projection_unknown']=true;
        error_log('achbot_payment_projection_source_unavailable pay_id='.$payId.' class='.get_class($error));
    }
    $pay['unadmitted_closed']=false;
    if (empty($pay['projection_unknown']) && $attempt===null &&
        ($pay['state']==='expired' || ($pay['state']==='pending' &&
            ((!empty($pay['draft_expires_at']) && (int)$pay['draft_expires_at']<=time()) ||
             !empty($pay['superseded']))))) {
        try {
            $pay['unadmitted_closed']=achbotPayUxUnadmittedClosed($db,$pay,$attempt);
            $pay['closure_unverified']=!$pay['unadmitted_closed'];
        } catch (Throwable $error) {
            $pay['projection_unknown']=true;
            error_log('achbot_checkout_closed_evidence_unavailable pay_id='.$payId.' class='.get_class($error));
        }
    } elseif (empty($pay['projection_unknown']) && $attempt===null &&
        $pay['state']==='pending' && achbotPayUxCurrentDraft($pay)) {
        try {
            // A still-visible selector must not invite another payment
            // when the original journal contradicts an unissued draft.
            $pay['projection_unknown']=!achbotPayUxDraftWithoutEvidence($db,$payId,(int)$pay['user_id']);
        } catch (Throwable $error) {
            $pay['projection_unknown']=true;
            error_log('achbot_checkout_draft_evidence_unavailable pay_id='.$payId.' class='.get_class($error));
        }
    }
    if (empty($pay['projection_unknown']) && in_array($pay['state'],['paid','paid_with_wallet','approved','auto_cart_approved'],true)) {
        require_once __DIR__.'/CheckoutRoutes.php';
        $pay['projection_outcome']='unknown';
        if ($pay['state']==='paid_with_wallet' && $attempt===null && (int)($pay['checkout_operation_id']??0)>0)
            $pay['projection_outcome']=achbotCheckoutWalletOutcome($db,$pay);
        elseif (($attempt['wallet_credit_entry_id']??null)!==null)
            $pay['projection_outcome']=achbotCheckoutReceiptOutcome($db,$payId,$pay['projection_wallet_promotion']);
    }
    return [$pay,$attempt];
}

/** One immutable-source presentation policy for API and all other invoices. */
function achbotPayUxProjection(mysqli $db,array $pay,?array $attempt,string $purpose): ?array {
    $state=achbotPayUxState($pay,$attempt);
    $keys=achbotPayUxStatusKeyboard((string)$pay['hash_id'],$pay,$attempt);
    $body=achbotPayUxStatusText($pay,$attempt);
    if ($purpose==='recovery') {
        // The separately issued recovery entry is a payment-owned notice;
        // leave it alone while original proof can still be supplied.
        require_once __DIR__.'/ReceiptHelpers.php';
        if (!empty($pay['projection_unknown']) ||
            ($attempt && achbotManualReceiptEligible($pay,$attempt,(string)$attempt['provider']))) return null;
        return [$body,$keys,false];
    }
    if ($purpose==='receipt') return ['', $keys, true];
    if ($purpose==='receipt_view') return [$body,$keys,false];
    if ($purpose==='invoice') {
        // If original evidence is unreadable, do not overwrite retained
        // instructions with a fabricated invoice/status. Retry read later.
        if (!empty($pay['projection_unknown']) || !$attempt ||
            !achbotCurrentReceiptPin($attempt) ||
            !achbotPayUxManualProvider((string)$attempt['provider'])) return null;
        require_once __DIR__.'/ReceiptHelpers.php';
        $open=$pay['state']==='pending' && !($pay['superseded']??false) &&
            achbotPayUxInvoiceOpen($attempt) && $attempt['stage']==='pending';
        if (!$open || !empty($pay['receipt_cancelled'])) return [$body,$keys,false];
        $invoice=achbotManualInvoiceText($pay,$attempt);
        if ($invoice==='') return null;
        return [$invoice,achbotManualReceiptKeyboard($pay,$attempt),false];
    }
    if ($purpose==='selector' && $state==='awaiting_payment' && $attempt===null) return null;
    return [$body,$keys,false];
}

/** Once the customer has an acknowledged receipt status, old bot-owned
 * payment instructions are disposable. Keep all SQL evidence. An
 * unacknowledged deletion may be sanitized on the same exact target,
 * respecting rate limits; no new message is sent. */
function achbotPayUxRetireObsoleteInstruction(mysqli $db,array $ref): string {
    $cancel=in_array($ref['purpose'],['cancelled','cancel_keys'],true);
    $reason=$cancel?'cancelled':'receipt_replaced';
    if ($ref['purpose']==='cancel_keys') {
        $result=achbotPayUxApplyProjection($db,$ref,'',inlineKeyboard([]),true);
        if (in_array($result,['acknowledged','unchanged'],true))
            return achbotPayUxRetire($db,$ref,$reason)?'retired':'deferred';
        return $result;
    }
    try {$reply=delMessage((int)$ref['message_id'],(int)$ref['chat_id']);}
    catch (Throwable $ignored) {$reply=null;}
    if (is_object($reply) && ($reply->ok??null)===true && ($reply->result??null)===true)
        return achbotPayUxRetire($db,$ref,$reason)?'retired':'deferred';
    $outcome=\AchBot\Telegram\Response\deliveryOutcome($reply);
    if ($outcome['code']===400 && str_contains(strtolower((string)$reply->description),'message to delete not found'))
        return achbotPayUxRetire($db,$ref,$reason)?'retired':'deferred';
    if ($outcome['code']===429) {
        $s=achbotProviderStatement($db,'UPDATE payment_message_refs SET updated_at=DATE_ADD(NOW(6),INTERVAL ? SECOND) WHERE id=? AND retired_reason IS NULL',
            'ii',[$outcome['retry_after']??180,(int)$ref['id']]);$s->close();
        return 'deferred';
    }
    // When Telegram refuses deletion, clearing the inline controls is
    // sufficient and can succeed even when its body cannot be edited.
    $result=$cancel?achbotPayUxApplyProjection($db,$ref,'',inlineKeyboard([]),true):
        achbotPayUxApplyProjection($db,$ref,achbotMessage('payment.payment_lifecycle.receipt_instruction_retired'),inlineKeyboard([]));
    if (in_array($result,['acknowledged','unchanged'],true))
        return achbotPayUxRetire($db,$ref,$reason)?'retired':'deferred';
    return $result;
}

function achbotPayUxSyncMessages(mysqli $db,int $payId): int {
    if ($payId<=0 || !function_exists('bot') || !achbotPayUxTable($db,'payment_message_refs')) return 0;
    try {
        return achbotPayUxWithLease($db,$payId,static function() use ($db,$payId): int {
            $source=achbotPayUxProjectionSource($db,$payId);
            if (!$source) return 0;
            [$pay,$attempt]=$source;
            // One bounded edit batch per payment. Digest filtering is per
            // purpose, so acknowledged rows cannot consume all batch slots.
            $changed=0;$budget=10;
            $receiptView=achbotPayUxReceiptView($db,$payId,(int)$pay['user_id']);
            $receiptId=(int)($receiptView['id']??0);
            $s=$db->prepare('SELECT * FROM payment_message_refs WHERE pay_row_id=? AND purpose<>\'staff\' AND retired_reason IS NULL
                AND updated_at<=NOW(6) ORDER BY (id=?) DESC,updated_at,id');
            $s->bind_param('ii',$payId,$receiptId);$s->execute();$rows=$s->get_result();$s->close();
            $projections=[];
            $hasInvoice=(bool)achbotProviderRow($db,"SELECT id FROM payment_message_refs
                WHERE pay_row_id=? AND purpose='invoice' AND retired_reason IS NULL LIMIT 1",'i',[$payId]);
            while ($ref=$rows->fetch_assoc()) {
                if ($budget<=0) break;
                if ($ref['purpose']==='attention') {
                    try {
                        require_once __DIR__.'/AttentionMessages.php';
                        $projections['attention']??=achbotAttentionCaseView($db,$payId,true);
                        $result=achbotAttentionSyncRef($db,$ref,$projections['attention']);
                        if ($result==='acknowledged') ++$changed;
                        if ($result!=='unchanged') --$budget;
                    } catch (Throwable $error) {
                        error_log('achbot_attention_projection_deferred pay_id='.$payId.' ref_id='.(int)$ref['id'].' class='.get_class($error));
                    }
                    continue;
                }
                if ((int)$ref['chat_id']!==(int)$pay['user_id'] || (int)$ref['message_id']<=0) {
                    achbotPayUxRetire($db,$ref,'invalid_owner');continue;
                }
                $purpose=achbotPayUxSelectorPurpose($ref['purpose'])?'selector':$ref['purpose'];
                if (in_array($purpose,['cancelled','cancel_keys'],true)) {
                    if (achbotPayUxRetireObsoleteInstruction($db,$ref)==='retired') ++$changed;
                    --$budget;continue;
                }
                if ($purpose==='recover_edit') {
                    require_once __DIR__.'/ReceiptHelpers.php';
                    if (!empty($pay['projection_unknown'])) continue;
                    if ($attempt && achbotManualReceiptEligible($pay,$attempt,(string)$attempt['provider'])) {
                        $marker=achbotPayUxReceiptCancellation($db,$payId);
                        if ($marker && achbotPayUxRecoveryEdit($db,$pay,$ref,$marker)==='acknowledged') ++$changed;
                    } else {
                        // The original payment already progressed; the
                        // unsubmitted prompt is now obsolete.
                        if (achbotPayUxRetireObsoleteInstruction($db,$ref)==='retired') ++$changed;
                    }
                    --$budget;continue;
                }
                if ((int)$ref['id']===$receiptId) $purpose='receipt_view';
                elseif ($receiptView && in_array($purpose,['selector','invoice','status','receipt_view','recovery'],true)) {
                    $result=achbotPayUxRetireObsoleteInstruction($db,$ref);
                    if ($result==='retired') ++$changed;
                    --$budget;
                    continue;
                }
                // Recover an admission committed before the UI promotion.
                // The first available selector owns the original manual invoice;
                // additional selectors can only become status views.
                $promote=$purpose==='selector' && ($attempt!==null || (int)($pay['checkout_operation_id']??0)>0);
                if ($promote) {
                    $purpose=!$hasInvoice && $attempt!==null &&
                        achbotPayUxManualProvider((string)$attempt['provider'])?'invoice':'status';
                }
                if (!array_key_exists($purpose,$projections)) $projections[$purpose]=achbotPayUxProjection($db,$pay,$attempt,$purpose);
                $projection=$projections[$purpose];
                if ($projection===null) continue;
                if ($promote) {
                    if (!achbotPayUxChangePurpose($db,$ref,$purpose)) continue;
                    $ref['purpose']=$purpose;$ref['synced_digest']=null;
                    if ($purpose==='invoice') $hasInvoice=true;
                }
                [$body,$keys,$markup]=$projection;
                $result=achbotPayUxApplyProjection($db,$ref,$body,$keys,$markup);
                if ($result==='acknowledged') ++$changed;
                if ((int)$ref['id']===$receiptId && $result==='retired') $receiptView=null;
                if (!in_array($result,['unchanged'],true)) --$budget;
            }
            $rows->free();
            return $changed;
        },0);
    } catch (Throwable $error) {
        error_log('achbot_payment_message_sync_deferred pay_id='.$payId.' class='.get_class($error));
        return 0;
    }
}

/** A standard purchase selector may navigate back to its plan list.
 * A known payment message is handled here, including a refused stale
 * action, so Catalogue cannot overwrite an issued/retired record. */
function achbotPayUxNavigateBack(mysqli $db,int $actor,int $message,string $body,string $keys): bool {
    try {
        $locator=achbotProviderRow($db,"SELECT pay_row_id FROM payment_message_refs WHERE chat_id=? AND message_id=? AND purpose NOT IN ('staff','attention')",'ii',[$actor,$message]);
        if (!$locator) return false; // an ordinary non-payment catalogue
        $id=(int)$locator['pay_row_id'];
        achbotPayUxWithLease($db,$id,static function() use ($db,$id,$actor,$message,$body,$keys): void {
            $ref=achbotPayUxRef($db,$id,$actor,$message);
            if (!$ref) return;
            $cancelledHome=$ref['retired_reason']==='cancelled' && $ref['purpose']==='cancelled' &&
                achbotProviderRow($db,"SELECT id FROM pays WHERE id=? AND user_id=? AND state='expired'",'ii',[$id,$actor])!==null &&
                achbotPayUxDraftWithoutEvidence($db,$id,$actor);
            if ($ref['retired_reason']==='navigation' || $cancelledHome) {
                // A retired projection may continue normal catalogue navigation
                // only from the bot's actual keyboard, never a payment action.
                if (\AchBot\Telegram\Conversation\verifiedCallback($GLOBALS['update']??null,$actor,$message))
                    editText($message,$body,$keys,'HTML',$actor);
                return;
            }
            if ($ref['retired_reason']!==null || !achbotPayUxSelectorPurpose($ref['purpose'])) return;
            // The same message can be reused for ordinary category navigation.
            // It is permanently removed from payment projection ownership.
            if (achbotPayUxRetireNavigation($db,$ref))
                \AchBot\Telegram\Conversation\replaceTransient($actor,$message,$body,$keys);
        });
        return true;
    } catch (Throwable $error) {
        error_log('achbot_payment_back_deferred actor='.$actor.' class='.get_class($error));
        return true;
    }
}
