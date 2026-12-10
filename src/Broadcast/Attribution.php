<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ProviderStorage.php';
require_once __DIR__.'/../Admin/Access.php';
require_once __DIR__.'/Buttons.php';

/** Tracking is optional and only the original acknowledged CTA may enter
 * attribution. Forwarded messages cannot receive our own link. */
function achbotAdWindowEnd(int $now,int $seconds): int {
    if ($now<=0 || $seconds<=0 || $seconds>PHP_INT_MAX-$now) throw new InvalidArgumentException('ad_window');
    return $now+$seconds;
}
function achbotAdWindows(array $job): ?array {
    if ($job['tracking_seconds']===null && $job['attribution_seconds']===null) return null;
    if ($job['delivery_purpose']!=='marketing' || in_array($job['type'],['draft','forwardall'],true) ||
        ($track=filter_var($job['tracking_seconds'],FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]))===false ||
        ($attribute=filter_var($job['attribution_seconds'],FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]))===false)
        throw new DomainException('ad_windows_invalid');
    return ['track'=>$track,'attribute'=>$attribute];
}
/** Tracking configuration remains editable even without a purchase CTA.
 * Only a dispatch that actually contains a purchase action is measurable. */
function achbotAdDispatchWindows(array $job): ?array {
    $windows=achbotAdWindows($job);
    return $windows!==null && achbotBroadcastHasPurchaseButton($job)?$windows:null;
}
/** Only a reviewed mutable draft may receive or remove the optional CTA.
 * The next regular preview binds both windows and the new content facts. */
function achbotAdConfigureLocked(mysqli $db,int $actor,int $primary,int $job,?int $tracking,?int $attribution,int $now): void {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        !achbotAdminCanLocked($db,$actor,$primary,'operations')) throw new DomainException('ad_config_denied');
    $j=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=? AND state=0 FOR UPDATE','i',[$job]);
    if (!$j || $j['type']==='draft') throw new DomainException('ad_config_stale');
    $j['tracking_seconds']=$tracking;$j['attribution_seconds']=$attribution;
    $windows=achbotAdWindows($j);
    if ($windows!==null) {
        achbotAdWindowEnd($now,$windows['track']);achbotAdWindowEnd($now,$windows['attribute']);
    }
    $s=achbotProviderStatement($db,'UPDATE send_list SET tracking_seconds=?,attribution_seconds=?,draft_revision=? WHERE id=? AND state=0',
        'iisi',[$tracking,$attribution,bin2hex(random_bytes(16)),$job]);$s->close();
    if ($db->warning_count!==0) throw new RuntimeException('ad_config_warning');
}
/** A unique random link is prepared before send. No link or raw token is
 * stored for a rejected/unknown delivery; a hash is committed only with ACK. */
function achbotAdRecordAckLocked(mysqli $db,array $job,int $row,int $uid,?string $token,int $now): void {
    $w=achbotAdDispatchWindows($job);
    if ($w===null) {
        if ($token!==null) throw new DomainException('ad_untracked_ack');
        return;
    }
    if ($job['audience_frozen_at']===null || !is_string($token) || !preg_match('/^[a-f0-9]{32}$/D',$token))
        throw new DomainException('ad_ack_token_required');
    $s=achbotProviderStatement($db,'INSERT INTO broadcast_ad_entries(broadcast_id,user_row_id,userid,token_sha256,ack_at,track_until)
        VALUES (?,?,?,?,?,?)','iiisii',[(int)$job['id'],$row,$uid,hash('sha256',$token),$now,achbotAdWindowEnd($now,$w['track'])]);
    $n=$s->affected_rows;$s->close();
    if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('ad_ack_write');
}
/** A private authenticated actor touches their own positively acknowledged
 * CTA. Telegram's original message ID/date prevent webhook replay from
 * refreshing a window. Time comes from the authenticated event, not its URL. */
function achbotAdTouch(mysqli $db,int $actor,string $token,int $message,int $eventAt,int $now,?array $destination=null): bool {
    if ($actor<=0 || $message<=0 || $eventAt<=0 || $eventAt>$now ||
        !preg_match('/^[a-f0-9]{32}$/D',$token)) return false;
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->begin_transaction()) throw new RuntimeException('ad_touch_begin');
    try {
        $s=achbotProviderStatement($db,"SELECT id FROM users WHERE userid=? AND (step IS NULL OR step NOT IN ('banned','Bot_Blocked')) LIMIT 2 FOR UPDATE",'i',[$actor]);
        $owners=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
        if (count($owners)!==1) {$db->rollback();return false;}
        $owner=(int)$owners[0]['id'];
        $entry=achbotProviderRow($db,'SELECT * FROM broadcast_ad_entries WHERE token_sha256=? AND user_row_id=? AND userid=? FOR UPDATE',
            'sii',[hash('sha256',$token),$owner,$actor]);
        if (!$entry || $eventAt<(int)$entry['ack_at'] || $eventAt>=(int)$entry['track_until'] ||
            $now>=(int)$entry['track_until']) {$db->rollback();return false;}
        $id=(int)$entry['broadcast_id'];
        if ($entry['last_message_id']!==null && ($message<=(int)$entry['last_message_id'] || $eventAt<(int)$entry['last_touch_at'])) {
            $db->rollback();return false;
        }
        // Confirmed occurrence/manual job policy never changes. Cleanup
        // preserves both the job and this independent acknowledged fact.
        $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=?','i',[$id]);
        $w=$job?achbotAdWindows($job):null;
        if ($w===null) throw new RuntimeException('ad_original_policy_missing');
        // A shared recipient token identifies the acknowledged dispatch, not
        // an arbitrary destination. Only an original purchase action can
        // establish attribution; ordinary catalogue entry is independent.
        $matched=false;
        foreach (achbotBroadcastButtonRows($job) as $row) foreach ($row as $button) {
            if ($destination===null && $button['kind']==='buy') $matched=true;
            if ($destination!==null && $button['kind']==='plan' &&
                $button['plan']===($destination['plan']??null) &&
                $button['category']===($destination['category']??null)) $matched=true;
        }
        if (!$matched) {$db->rollback();return false;}
        $s=achbotProviderStatement($db,'UPDATE broadcast_ad_entries SET last_touch_at=?,last_message_id=?,touch_until=?
            WHERE broadcast_id=? AND user_row_id=?','iiiii',[$eventAt,$message,achbotAdWindowEnd($eventAt,$w['attribute']),$id,$owner]);
        $n=$s->affected_rows;$s->close();
        if ($n!==1 || $db->warning_count!==0 || !$db->commit()) throw new RuntimeException('ad_touch_commit');
        return true;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}
/** Telegram only: preserve the ordinary buy shortcut for invalid, expired
 * or foreign tokens. Recording a touch is never purchase authorization. */
function achbotAdTouchUpdate(mysqli $db,int $actor,$update,int $now): void {
    if (!function_exists('achbotWebhookIngressAuthenticated') || !achbotWebhookIngressAuthenticated()) return;
    require_once __DIR__.'/../Telegram/Conversation.php';
    $m=\AchBot\Telegram\Conversation\source($update,$actor,false);
    if (!$m || !is_string($m->text??null) || !str_starts_with($m->text,'/start ') ||
        !is_int($m->date??null)) return;
    $payload=substr($m->text,7);
    $destination=achbotPlanDestinationParse($payload);
    $token=preg_match('/^buy_ad_([a-f0-9]{32})$/D',$payload,$parts)?$parts[1]:
        ($destination['tracking']??null);
    if ($token===null) return;
    try {achbotAdTouch($db,$actor,$token,$m->message_id,$m->date,$now,$destination);}
    catch (Throwable $e) {error_log('achbot_ad_touch_deferred actor='.$actor.' class='.get_class($e));}
}
/** Exact per-dispatch ACK and distinct-touch counts. Each removed entry
 * contributes once to its original job counters; attributed and active
 * rows remain canonical. One statement observes both representations. */
function achbotAdEntryCounts(mysqli $db,int $id): array {
    $r=achbotProviderRow($db,'SELECT COUNT(e.broadcast_id) AS live,s.ad_compacted_ack+COUNT(e.broadcast_id) AS n,
        s.ad_compacted_touched+COALESCE(SUM(e.last_touch_at IS NOT NULL),0) AS touched
        FROM send_list s LEFT JOIN broadcast_ad_entries e ON e.broadcast_id=s.id
        WHERE s.id=? GROUP BY s.id,s.ad_compacted_ack,s.ad_compacted_touched','i',[$id]);
    if (!$r || (int)$r['touched']>(int)$r['n']) throw new RuntimeException('ad_entry_counts_invalid');
    return ['n'=>(int)$r['n'],'touched'=>(int)$r['touched'],'live'=>(int)$r['live']];
}

/** First commercial service admission only. The existing locked owner and
 * service command transaction serialize touches and new admissions; later
 * settlement, refunds and cleanup never update this original relation. */
function achbotAdAttributeLocked(mysqli $db,int $operation,int $actor,int $now): ?int {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1)
        throw new LogicException('ad_attribution_transaction_required');
    $op=achbotProviderRow($db,'SELECT * FROM service_operations WHERE id=? AND userid=? FOR UPDATE','ii',[$operation,$actor]);
    if (!$op || $op['command_kind']!=='checkout' || $op['stage']!=='awaiting_funds')
        throw new DomainException('ad_attribution_original');
    $owner=(int)$op['user_row_id'];
    $prior=achbotProviderRow($db,'SELECT broadcast_id FROM broadcast_ad_attributions WHERE service_operation_id=? FOR UPDATE','i',[$operation]);
    if ($prior) return (int)$prior['broadcast_id'];
    $entry=achbotProviderRow($db,'SELECT broadcast_id,last_touch_at,last_message_id FROM broadcast_ad_entries
        WHERE user_row_id=? AND userid=? AND last_touch_at<=? AND touch_until>?
        ORDER BY last_touch_at DESC,last_message_id DESC,broadcast_id DESC LIMIT 1 FOR UPDATE','iiii',[$owner,$actor,$now,$now]);
    if (!$entry) return null;
    $id=(int)$entry['broadcast_id'];
    $s=achbotProviderStatement($db,'INSERT INTO broadcast_ad_attributions
        (service_operation_id,broadcast_id,user_row_id,touch_at,touch_message_id,admitted_at)
        VALUES (?,?,?,?,?,?)','iiiiii',[$operation,$id,$owner,(int)$entry['last_touch_at'],(int)$entry['last_message_id'],$now]);
    $n=$s->affected_rows;$s->close();
    if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('ad_attribution_write');
    return $id;
}
