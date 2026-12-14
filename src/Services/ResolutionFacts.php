<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Same original integer allocation as per-order persistence. Retained
 * ordinals are the initial prefix; never recompute an original's price. */
function achbotServiceUnretainedAmount(int $price,int $quantity,int $retained): int {
    if ($price<0||$quantity<1||$retained<0||$retained>$quantity)
        throw new InvalidArgumentException('service_resolution_allocation');
    return $price-intdiv($price,$quantity)*$retained-min($retained,$price%$quantity);
}

/** Canonical terminal decision shape for reporting and historical facts.
 * Each caller independently proves the original funding/refund journal. */
function achbotServiceResolutionShape(array $op,array $q): array {
    $kind=$op['resolution_kind'];$count=(int)$op['cancelled_count'];
    $retained=$op['kind']==='BUY'?$q['quantity']-$count:0;
    if (!in_array($kind,['closed','refunded'],true)||(int)$op['resolved_by']<=0||
        !$op['resolved_at']||!in_array($op['stage'],['completed','cancelled'],true)||
        ($kind==='closed'&&($count!==0||$op['kind']==='BUY'))||
        ($kind==='refunded'&&($count<1||$count>$q['quantity']))||
        ($op['stage']==='completed')!==($op['kind']==='BUY'&&$retained>0))
        throw new RuntimeException('service_resolution_evidence_invalid');
    $amount=$kind==='closed'?0:($op['kind']==='BUY'?
        achbotServiceUnretainedAmount($q['price'],$q['quantity'],$retained):$q['price']);
    return ['amount'=>$amount,'retained'=>$retained,'cancelled'=>$count];
}

/** Verify the original terminal refund without entering report/award
 * projection (which itself depends on this financial evidence). */
function achbotServiceResolutionMoneyLocked(mysqli $db,array $op,array $quote): array {
    $id=(int)$op['id'];$uid=(int)$op['userid'];
    $shape=achbotServiceResolutionShape($op,$quote['request']);
    $amount=$shape['amount'];
    $owner=achbotWalletLockOwnerLocked($db,$uid);
    achbotServiceVerifyFundingLocked($db,$op,$owner);
    if ($amount>0) {
        $entry=achbotWalletFindEntryLocked($db,$owner['id'],$uid,'service_refund',(string)$id,0,$amount);
        if (!$entry || $entry['id']!==(int)$op['refund_entry_id'] || $entry['actor']!==(int)$op['resolved_by'])
            throw new RuntimeException('service_resolution_refund_evidence');
    } elseif ($op['refund_entry_id']!==null) throw new RuntimeException('service_resolution_unexpected_credit');
    return $shape;
}
