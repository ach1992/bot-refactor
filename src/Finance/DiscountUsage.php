<?php
declare(strict_types=1);

if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Purchase/AgentPricing.php';
require_once __DIR__.'/../Panel/ProviderStorage.php';

/** Strict integer domains; the operator's explicit unlimited sentinel is
 * handled by the caller, never by coercing invalid values. */
function achbotDiscountInteger(mixed $value,int $min,int $max): ?int {
    if (!is_int($value) && (!is_string($value) || !preg_match('/\\A(?:0|[1-9][0-9]*|-1)\\z/D',$value))) return null;
    $n=filter_var($value,FILTER_VALIDATE_INT);
    return $n!==false && $n>=$min && $n<=$max?$n:null;
}

function achbotDiscountTerms(array $rule): ?array {
    $type=$rule['type']??null;
    if (!in_array($type,['percent','amount'],true)) return null;
    $amount=achbotDiscountInteger($rule['amount']??null,1,$type==='percent'?100:2147483647);
    $min=achbotDiscountInteger($rule['min_price']??0,0,2147483647);
    $max=achbotDiscountInteger($rule['max_discount']??0,0,2147483647);
    $expires=achbotDiscountInteger($rule['expire_date']??null,0,2147483647);
    $remaining=achbotDiscountInteger($rule['expire_count']??null,-1,2147483647);
    $limit=achbotDiscountInteger($rule['can_use']??null,-1,2147483647);
    if (in_array(null,[$amount,$min,$max,$expires,$remaining,$limit],true) || $limit===0) return null;
    return ['type'=>$type,'amount'=>$amount,'min'=>$min,'max'=>$max,'expires'=>$expires,
        'audience'=>(string)($rule['audience_type']??'all'),'audience_user'=>(int)($rule['audience_user_id']??0),
        'target'=>(string)($rule['target_type']??'all'),'target_id'=>(int)($rule['target_id']??0),
        'code'=>(string)$rule['hash_id']];
}

function achbotDiscountSaving(array $terms,int $price): int {
    if ($price<=0 || $price<$terms['min']) return 0;
    $saving=$terms['type']==='percent'?achbotPercentageAmount($price,$terms['amount']):$terms['amount'];
    if ($terms['max']>0) $saving=min($saving,$terms['max']);
    return min($price,$saving);
}

/** Legacy entries are accounting allowance evidence only, never attributed
 * to operations. New entries use the indexed operation-bound journal. */
function achbotDiscountLegacyCount(array $rule,int $userid): int {
    $uses=$rule['used_by']===null?[]:json_decode($rule['used_by'],true,64,JSON_THROW_ON_ERROR);
    if (!is_array($uses) || !array_is_list($uses)) throw new RuntimeException('discount_history_invalid');
    $count=0;
    foreach ($uses as $uid) {
        if ((!is_int($uid) && !is_string($uid)) || !preg_match('/\\A[1-9][0-9]*\\z/D',(string)$uid))
            throw new RuntimeException('discount_history_invalid');
        if ((string)$uid===(string)$userid) ++$count;
    }
    return $count;
}

/** Caller holds the rule row. Locking reads avoid stale repeatable-read
 * snapshots; all quota changes serialize on that same rule identity. */
function achbotDiscountHeldLocked(mysqli $db,int $rule): int {
    return (int)achbotProviderRow($db,"SELECT COUNT(*) AS n FROM discount_redemptions
        WHERE discount_id=? AND state='held' FOR UPDATE",'i',[$rule])['n'];
}
function achbotDiscountUserGrantLocked(mysqli $db,int $rule,int $uid): int {
    return (int)achbotProviderRow($db,"SELECT COALESCE(SUM(amount),0) AS n FROM discount_allowance_adjustments
        WHERE discount_id=? AND userid=? AND kind='user_grant' FOR UPDATE",'ii',[$rule,$uid])['n'];
}
function achbotDiscountCapacityLocked(mysqli $db,array $rule,int $uid): ?string {
    $id=(int)$rule['id'];$remaining=(int)$rule['expire_count'];$limit=(int)$rule['can_use'];
    if ($remaining!==-1 && $remaining<=achbotDiscountHeldLocked($db,$id)) return 'discount_not_found';
    if ($limit===-1) return null;
    $used=(int)achbotProviderRow($db,"SELECT COUNT(*) AS n FROM discount_redemptions
        WHERE discount_id=? AND userid=? AND state IN ('held','consumed') FOR UPDATE",'ii',[$id,$uid])['n'];
    $used+=achbotDiscountLegacyCount($rule,$uid);
    $grant=achbotDiscountUserGrantLocked($db,$id,$uid);
    return max(0,$used-$grant)>=$limit?'discount_user_limit':null;
}

/** The quote policy is immutable and operation-bound, including for later
 * scheduled commerce without a pay row. No hold state lives in the quote. */
function achbotDiscountQuoteFacts(array $quote): array {
    $facts=$quote['request']['policy']['discounts']??[];
    if (!is_array($facts) || !array_is_list($facts)) throw new RuntimeException('discount_quote_invalid');
    $last=0;
    foreach ($facts as $f) {
        if (!is_array($f) || !is_int($f['id']??null) || $f['id']<=$last ||
            !is_int($f['base']??null) || !is_int($f['saving']??null) ||
            $f['saving']<=0 || $f['base']<$f['saving'] || !is_array($f['terms']??null))
            throw new RuntimeException('discount_quote_invalid');
        $last=$f['id'];
    }
    return $facts;
}

/** Admission owns the service command and prevalidated locked terms. */
function achbotDiscountHoldLocked(mysqli $db,int $operation,int $uid,array $facts): void {
    foreach ($facts as $f) {
        $q=achbotProviderStatement($db,"INSERT INTO discount_redemptions
            (discount_id,service_operation_id,userid,state,held_at) VALUES (?,?,?,'held',NOW(6))",
            'iii',[$f['id'],$operation,$uid]);
        $n=$q->affected_rows;$q->close();
        if ($n!==1) throw new RuntimeException('discount_hold_write');
    }
}

/** Replays verify the same durable accounting evidence, never reconsume. */
function achbotDiscountVerifyStateLocked(mysqli $db,array $op,array $quote,string $state): void {
    foreach (achbotDiscountQuoteFacts($quote) as $f) {
        $row=achbotProviderRow($db,'SELECT userid,state FROM discount_redemptions
            WHERE discount_id=? AND service_operation_id=? FOR UPDATE','ii',[$f['id'],(int)$op['id']]);
        if (!$row || (int)$row['userid']!==(int)$op['userid'] || $row['state']!==$state)
            throw new RuntimeException('discount_original_state_conflict');
    }
}

/** Lifecycle changes execute only inside the original service transaction.
 * The caller proves the financial transition, not an arbitrary callback. */
function achbotDiscountTransitionLocked(mysqli $db,array $op,array $quote,string $to,string $reason=''): void {
    foreach (achbotDiscountQuoteFacts($quote) as $f) {
        $id=$f['id'];$operation=(int)$op['id'];$uid=(int)$op['userid'];
        try {
            $rule=achbotProviderRow($db,'SELECT * FROM discounts WHERE id=? FOR UPDATE','i',[$id]);
            $row=achbotProviderRow($db,'SELECT * FROM discount_redemptions WHERE discount_id=? AND service_operation_id=? FOR UPDATE',
                'ii',[$id,$operation]);
            if (!$rule || !$row || (int)$row['userid']!==$uid) throw new RuntimeException('discount_original_hold_missing');
            if ($row['state']===$to) continue;
            $from=$to==='restored'?'consumed':'held';
            if ($row['state']!==$from) throw new RuntimeException('discount_transition_conflict');
            $remaining=(int)$rule['expire_count'];
            if ($to==='consumed' && $remaining!==-1) {
                if ($remaining<=0) throw new RuntimeException('discount_held_capacity_conflict');
                $q=achbotProviderStatement($db,'UPDATE discounts SET expire_count=expire_count-1 WHERE id=?','i',[$id]);$q->close();
            } elseif ($to==='restored' && $remaining!==-1) {
                if ($remaining<0 || $remaining>=2147483647) throw new RuntimeException('discount_restore_capacity_overflow');
                $q=achbotProviderStatement($db,'UPDATE discounts SET expire_count=expire_count+1 WHERE id=?','i',[$id]);$q->close();
            }
            $sql=match($to) {
                'consumed'=>"state='consumed',consumed_at=NOW(6)",
                'released'=>"state='released',released_at=NOW(6),terminal_reason=?",
                'restored'=>"state='restored',restored_at=NOW(6),terminal_reason=?",
                default=>throw new LogicException('discount_transition_invalid')
            };
            $params=$to==='consumed'?[$id,$operation,$from]:[$reason,$id,$operation,$from];
            $q=achbotProviderStatement($db,"UPDATE discount_redemptions SET $sql WHERE discount_id=? AND service_operation_id=? AND state=?",
                $to==='consumed'?'iis':'siis',$params);
            $n=$q->affected_rows;$q->close();
            if ($n!==1) throw new RuntimeException('discount_transition_write');
        } catch (Throwable $error) {
            achbotDiagnosticEvent('achbot.finance.discount_transition_deferred',[
                'discount_id'=>$id,'service_operation_id'=>$operation,'actor_id'=>$uid,'stage'=>$to
            ]+achbotDiagnosticLocalFailure($error),'error');
            throw $error;
        }
    }
}
