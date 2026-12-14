<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ProviderStorage.php';

/** New runtime requires transactional service ownership storage. */
function achbotServiceOperationsPresent(mysqli $db): bool {
    $r=achbotProviderRow($db,"SELECT TABLE_TYPE,ENGINE FROM information_schema.TABLES
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='service_operations'");
    if ($r===null) throw new RuntimeException('service_ownership_schema_missing');
    if ($r['TABLE_TYPE']!=='BASE TABLE' || strcasecmp((string)$r['ENGINE'],'InnoDB')!==0)
        throw new RuntimeException('service_ownership_schema_invalid');
    $s=achbotProviderStatement($db,'SELECT resolution_kind,resolved_by,resolved_at,refund_entry_id,cancelled_count,successful_at_us FROM service_operations LIMIT 0');
    $s->close();
    return true;
}

/** Original purchased account provenance; locked callers hold the relevant
 * order and physical account locks. No balance or Native I/O. */
function achbotServiceOriginalBuy(mysqli $db,array $effect,bool $lock): array {
    $ref=$effect['source_ref']??null;
    if (($effect['source_kind']??null)!=='service_operation' ||
        !is_string($ref) || !preg_match('/^[1-9][0-9]*$/D',$ref) ||
        filter_var($ref,FILTER_VALIDATE_INT)===false ||
        ($effect['effect_kind']??null)!=='create' || $effect['pay_row_id']!==null ||
        (int)$effect['reserved_count']!==0)
        throw new RuntimeException('service_original_buy_source_invalid');
    $op=achbotProviderRow($db,'SELECT * FROM service_operations WHERE id=?'.($lock?' FOR UPDATE':''),'i',[(int)$ref]);
    if (!$op || $op['kind']!=='BUY' || !hash_equals($op['quote_sha256'],hash('sha256',$op['quote_payload'])))
        throw new RuntimeException('service_original_buy_missing');
    $quote=json_decode($op['quote_payload'],true,64,JSON_THROW_ON_ERROR);
    $q=$quote['request']??[];
    if (($q['kind']??null)!=='BUY' || !is_int($q['quantity']??null) || $q['quantity']<=0 ||
        ($q['price']??null)!==(int)$op['price_toman'] ||
        (int)$op['subject_order_id']!==0 ||
        (int)$op['target_server_id']!==(int)$effect['target_server_id'] ||
        (int)$op['reserved_count']!==$q['quantity'] ||
        (int)$effect['ordinal']<1 || (int)$effect['ordinal']>$q['quantity']-(int)$op['cancelled_count'] ||
        (int)$op['userid']!==(int)$effect['actor_userid'] ||
        ($q['server_id']??null)!==(int)$effect['target_server_id'] ||
        ($q['plan_id']??null)!==(int)$effect['plan_id'] ||
        ($quote['target']['physical']??null)!==$effect['target_key'])
        throw new RuntimeException('service_original_buy_reservation_conflict');
    return $op;
}

/**
 * Retained pre-Wallet-first commercial CREATE evidence is an original
 * subscription, not an old command to execute. The former writer attached
 * a paid BUY_SUB row to each Native CREATE ordinal and atomically recorded
 * its exact local order and account identity. The source_kind/ref/actor
 * columns are NULL for that writer. Confirm the original relationship,
 * never infer a purchase from NULL alone or today's plan, price or role.
 *
 * Caller has already verified the exact local physical account link and
 * active order. A locking caller owns the current order/effect transaction.
 */
function achbotServiceRecordedPaidCreate(mysqli $db,array $order,array $effect,bool $lock=false): bool {
    if ($effect['source_kind']!==null || $effect['source_ref']!==null ||
        $effect['actor_userid']!==null || $effect['effect_kind']!=='create' ||
        $effect['state']!=='local_recorded' ||
        (int)$effect['id']!==(int)$order['provider_effect_id'] ||
        (int)$effect['order_id']!==(int)$order['id'] ||
        (int)$effect['pay_row_id']<=0 ||
        !preg_match('/^[a-f0-9]{32}$/D',(string)$effect['operation_id']) ||
        $effect['provider_operation_marker']!=='achbot:v1:'.$effect['operation_id'])
        return false;
    // Read only the original payment. Current subscriptions may have
    // changed plan/server, been repriced or received a zero allocation.
    $pay=achbotProviderRow($db,'SELECT id,user_id,type,state,plan_id,server_id,agent_count,checkout_operation_id
        FROM pays WHERE id=?'.($lock?' FOR UPDATE':''),'i',[(int)$effect['pay_row_id']]);
    if (!$pay || $pay['type']!=='BUY_SUB' ||
        !in_array($pay['state'],['approved','paid','auto_cart_approved','paid_with_wallet'],true) ||
        $pay['checkout_operation_id']!==null ||
        (int)$pay['user_id']!==(int)$order['userid'] ||
        (int)$pay['plan_id']<=0 || (int)$pay['plan_id']!==(int)$effect['plan_id'] ||
        (int)$pay['server_id']<=0 || (int)$pay['server_id']!==(int)$effect['target_server_id'])
        return false;
    $count=(int)($pay['agent_count']??0);$ordinal=(int)$effect['ordinal'];
    return $count>=0 && $ordinal>=1 && $ordinal<=max(1,$count);
}

/** Current draft references are invalidated by a verified subject change.
 * Historical rows with no sealed draft are accounting evidence only.
 * The canonical order index scopes locking to this subject and its gap. */
function achbotServiceDraftRowsLocked(mysqli $db,array $orderIds): array {
    $ids=[];
    foreach ($orderIds as $id) {
        if (!is_int($id) || $id<=0) throw new RuntimeException('service_draft_order_invalid');
        $ids[$id]=$id;
    }
    if (!$ids) return [];
    ksort($ids,SORT_NUMERIC);
    $list=implode(',',$ids);
    $s=achbotProviderStatement($db,"SELECT id,state,type,user_id,order_id,checkout_draft_context
        FROM pays FORCE INDEX (idx_pays_order_ref_v1)
        WHERE order_id IN ($list) AND checkout_draft_context IS NOT NULL
            AND state IN ('pending','send','have_sent','low_wallet')
        ORDER BY order_id,id FOR UPDATE");
    $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
    return $rows;
}

/** Call while holding ALL current order references. Funding also locks its
 * original order before changing awaiting_funds -> funded. The indexed
 * current read and those row locks serialize the two decisions without a
 * database-wide scan or a new session lock. Only genuinely funded work
 * holds the subject; unpaid quotes are retired in the real change commit. */
function achbotServiceSubjectWorkSettledLocked(mysqli $db,array $peers,bool $retire=false): bool {
    achbotServiceOperationsPresent($db);
    $ids=[];$anchors=[];$owners=[];
    foreach ($peers as $o) {
        $id=(int)($o['id']??0);
        if ($id<=0) throw new RuntimeException('service_ownership_order_invalid');
        $ids[$id]=$id;$owners[$id]=(int)($o['userid']??0);
        $anchor=(int)($o['provider_effect_id']??0);
        if ($anchor>0) $anchors[$anchor]=$anchor;
    }
    if (!$ids) throw new RuntimeException('service_ownership_order_invalid');
    ksort($ids,SORT_NUMERIC);
    $list=implode(',',$ids);
    $pending=achbotProviderRow($db,"SELECT id FROM service_operations FORCE INDEX(idx_service_subject_stage)
        WHERE subject_order_id IN ($list) AND stage IN ('funded','prepared','dispatching','applied')
        LIMIT 1 FOR UPDATE");
    if ($pending) return false;
    // A locally linked first ordinal of a bulk purchase is still owned by
    // that unfinished BUY, even before its final sibling is recorded.
    foreach ($anchors as $id) {
        $e=achbotProviderRow($db,'SELECT * FROM service_effects WHERE id=? FOR UPDATE','i',[$id]);
        if (!$e) throw new RuntimeException('service_ownership_anchor_missing');
        if ($e['source_kind']==='service_operation' &&
            achbotServiceOriginalBuy($db,$e,true)['stage']!=='completed') return false;
    }
    if ($retire) {
        require_once __DIR__.'/../Finance/DiscountUsage.php';
        $s=achbotProviderStatement($db,"SELECT * FROM service_operations FORCE INDEX(idx_service_subject_stage)
            WHERE subject_order_id IN ($list) AND stage='awaiting_funds'
                AND debit_entry_id IS NULL AND reserved_count=0 ORDER BY id FOR UPDATE");
        $retired=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
        foreach ($retired as $op) {
            $payload=(string)$op['quote_payload'];
            if (!hash_equals($op['quote_sha256'],hash('sha256',$payload)))
                throw new RuntimeException('service_quote_integrity');
            $quote=json_decode($payload,true,512,JSON_THROW_ON_ERROR);
            $s=achbotProviderStatement($db,"UPDATE service_operations SET stage='cancelled',
                failure_code='service_subject_superseded',updated_at=NOW(6)
                WHERE id=? AND stage='awaiting_funds' AND debit_entry_id IS NULL AND reserved_count=0",
                'i',[(int)$op['id']]);
            $n=$s->affected_rows;$s->close();
            if ($n!==1) throw new RuntimeException('service_subject_retirement_unconfirmed');
            achbotDiscountTransitionLocked($db,$op,$quote,'released','subject_superseded');
        }
        // The financial receipt and its proof remain intact. Invalidating an
        // unpaid service quote never rejects money or prevents late credit.
        require_once __DIR__.'/../Finance/PaymentLifecycle.php';
        foreach (achbotServiceDraftRowsLocked($db,array_values($ids)) as $draft) {
            if (!achbotPayUxCurrentDraft($draft)) continue;
            $order=(int)$draft['order_id'];$type=(string)$draft['type'];
            if ($type!=='RENEW_ACCOUNT' &&
                !preg_match('/^INCREASE_(?:DAY|VOLUME)_([1-9][0-9]*)_[1-9][0-9]*$/D',$type,$m)) continue;
            if (($type!=='RENEW_ACCOUNT' && (int)$m[1]!==$order) ||
                ($owners[$order]??0)<=0 || $owners[$order]!==(int)$draft['user_id'])
                throw new RuntimeException('service_draft_subject_invalid');
            $s=achbotProviderStatement($db,"UPDATE pays SET state='service_superseded',updated_at=NOW()
                WHERE id=? AND state=?",'is',[(int)$draft['id'],$draft['state']]);
            $changed=$s->affected_rows;$s->close();
            if ($changed!==1) throw new RuntimeException('service_draft_retirement_unconfirmed');
        }
    }
    return true;
}

/** A prepared current journal proves no possible outbound write. Only
 * the holder of the exact physical lease can retire an abandoned intent. */
function achbotServiceRetirePreparedPlansLocked(mysqli $db,string $lock): void {
    $owner=achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS owned','s',[achbotPhysicalSessionLockName($db,$lock)]);
    if ((int)($owner['owned']??0)!==1)
        throw new RuntimeException('service_plan_lease_required');
    $s=achbotProviderStatement($db,"UPDATE service_plan_changes FORCE INDEX(idx_shared_plan_lock_state)
        SET state='cancelled' WHERE lock_key=? AND state='prepared'",'s',[$lock]);
    $s->close();
}

/** A live preparation or an actually dispatched Native mutation fences only
 * its physical account. A dead preflight cannot hold it indefinitely.
 * Do not wait on a session lease while owning SQL locks. */
function achbotServicePlanChangePendingLocked(mysqli $db,string $lock): bool {
    $r=achbotProviderRow($db,"SELECT TABLE_TYPE,ENGINE FROM information_schema.TABLES
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='service_plan_changes'");
    if (!$r) throw new RuntimeException('service_plan_journal_missing');
    if ($r['TABLE_TYPE']!=='BASE TABLE' || strcasecmp((string)$r['ENGINE'],'InnoDB')!==0)
        throw new RuntimeException('service_plan_journal_invalid');
    $pending=static fn()=>achbotProviderRow($db,"SELECT id,state FROM service_plan_changes FORCE INDEX(idx_shared_plan_lock_state)
        WHERE lock_key=? AND state NOT IN ('committed','cancelled')
        ORDER BY state='prepared',id LIMIT 1 FOR UPDATE",'s',[$lock]);
    $row=$pending();
    if (!$row) return false;
    if ($row['state']!=='prepared') return true;
    // A lease owned by this connection can be the live original plan
    // preflight; only a genuinely free lease permits automatic retirement.
    $sessionLock=achbotPhysicalSessionLockName($db,$lock);
    $free=achbotProviderRow($db,'SELECT IS_FREE_LOCK(?) AS free','s',[$sessionLock]);
    if ((int)($free['free']??0)!==1) return true;
    $lease=achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$sessionLock]);
    if ((int)($lease['acquired']??0)!==1) return true;
    try {
        achbotServiceRetirePreparedPlansLocked($db,$lock);
        return $pending()!==null;
    } finally {
        $s=achbotProviderStatement($db,'SELECT RELEASE_LOCK(?)','s',[$sessionLock]);$s->close();
    }
}

/** One newly purchased original ordinal consumed one slot of its parent
 * reservation. Current logical plan/price/routing is not that evidence.
 * Explicit UI deletion can restore that slot; Cron/local-only policy does
 * not. No capacity is transferred or invented on a later alias. */
function achbotServiceBuyCapacityServerLocked(mysqli $db,array $order,array $effect,bool $finalizing): ?int {
    $op=achbotServiceOriginalBuy($db,$effect,true);
    if ($op['stage']!=='completed' || $effect['state']!=='local_recorded' ||
        (int)$effect['order_id']!==(int)$order['id'] ||
        (int)$order['provider_effect_id']!==(int)$effect['id'] ||
        (int)$order['provider_remote_user_id']<=0 ||
        (int)$order['provider_remote_user_id']!==(int)$effect['provider_remote_user_id'] ||
        $order['provider_remote_created_at']!==$effect['provider_remote_created_at'] ||
        $order['remark']!==$effect['remote_username'] ||
        ($finalizing && $effect['provider_state']!=='deleted'))
        throw new RuntimeException('deletion_capacity_original_buy_unverified');
    return achbotServiceCapacityServerLocked($db,(int)$op['target_server_id']);
}

/** Original capacity only; a deliberately removed logical server has no inventory. */
function achbotServiceCapacityServerLocked(mysqli $db,int $sid): ?int {
    $r=achbotProviderRow($db,'SELECT id FROM server_info WHERE id=? FOR UPDATE','i',[$sid]);
    if ($r!==null) return $sid;
    // A deliberately hard-deleted original logical server has no inventory
    // to restore. Do not credit the relocated account's different server.
    if (achbotProviderRow($db,'SELECT id FROM server_config WHERE id=? FOR UPDATE','i',[$sid])!==null)
        throw new RuntimeException('deletion_capacity_original_server_incomplete');
    return null;
}
