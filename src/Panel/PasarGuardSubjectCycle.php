<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Finance/ServiceConversionFacts.php';
require_once __DIR__.'/../Services/Ownership.php';

/** Reconstruct the current finite time cycle from the authenticated account's
 * own verified mutations, not a mutable plan, invoice, or local order age.
 * The caller owns the physical session lease. No HTTP or writes here.
 * A replacement renews the cycle; a live extension lengthens that cycle;
 * extending an expired account starts a new cycle. Stop on a discontinuity,
 * non-paid mutation epoch, changed reference, or unverified original. */
function achbotPgServiceSubjectCycle(mysqli $db,array $ctx,array $observation,int $now): ?array {
    $expiry=$observation['expire']??null;
    if (($observation['verified']??false)!==true || !is_int($expiry) || $expiry<=0) return null;
    $a=$ctx['account'];$order=$ctx['order'];$target=achbotPgServiceOrderTarget($ctx);
    if ($a['state']!=='linked') return null;
    $expected=$expiry;$last=null;$cursor=null;
    $fields=[];
    foreach (achbotServiceConversionLedgerProjection() as $name=>$expression) $fields[]=$expression.' AS '.$name;
    $projection=implode(',',$fields);
    try {
        // Account index scopes the read to one physical incarnation. Page
        // backwards only as far as the current cycle requires.
        do {
            $where='m.account_effect_id=? AND m.dispatch_started_at IS NOT NULL';
            $types='i';$args=[(int)$a['effect_id']];
            if ($cursor!==null) {
                $where.=' AND (m.dispatch_started_at<? OR (m.dispatch_started_at=? AND m.service_operation_id<?))';
                $types.='ssi';array_push($args,$cursor[0],$cursor[0],$cursor[1]);
            }
            $stmt=achbotProviderStatement($db,"SELECT m.*,o.*,u.id AS owner_row,$projection
                FROM service_mutations m JOIN service_operations o ON o.id=m.service_operation_id
                LEFT JOIN users u ON u.id=o.user_row_id".achbotServiceConversionJoins()."
                WHERE $where ORDER BY m.dispatch_started_at DESC,m.service_operation_id DESC LIMIT 64",$types,$args);
            try {$rows=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);} finally {$stmt->close();}
            foreach ($rows as $m) {
                $id=(int)$m['service_operation_id'];$cursor=[$m['dispatch_started_at'],$id];
                // The current mutation key is the non-paid/management epoch.
                // Do not cross a gift, transfer or plan-change boundary.
                if ($m['previous_mutation_key']!==$a['mutation_key']) return null;
                $fact=achbotServiceFullSuccessFact($m);
                if ($fact===null || $fact['order_id']!==(int)$order['id'] ||
                    $fact['userid']!==(int)$order['userid'] || $fact['target']!==$target ||
                    $m['phase']!=='completed' || $m['audit_id']===null ||
                    ($m['kind']==='RENEW')!==($m['reset_ack_at']!==null)) return null;
                $quote=achbotServiceConversionQuote($m);$q=$quote['request'];
                $intent=achbotPgServiceEditDecode($m,$m,'intent');
                $result=achbotPgServiceEditDecode($m,$m,'result');
                if (($result['intent_sha256']??null)!==$m['intent_sha256'] ||
                    ($result['entitlement']??null)!==($intent['target']??null)) return null;
                $days=achbotUnitDecode($q['days']??null,'days');
                if ($days===null) return null;
                if ($days===0) {
                    if ($m['kind']!=='ADD_VOLUME' || array_key_exists('expire',$intent['changes']??[])) return null;
                    continue;
                }
                $end=$intent['target']['expire']??null;$anchor=$intent['anchor']??null;
                if ($end!==$expected || !is_int($anchor) || $anchor<=0 || $anchor>$now ||
                    ($intent['changes']['expire']??null)!==$end || $days>PHP_INT_MAX-$anchor) return null;
                $last??=$id;
                if ($m['kind']==='RENEW') {
                    if ($anchor+$days!==$end) return null;
                    return ['start'=>$anchor,'end'=>$expiry,'source'=>'renewal','root_operation_id'=>$id,'last_operation_id'=>$last];
                }
                $before=$intent['before']['expire']??null;
                if (!is_int($before) || $before<=0 || $days>PHP_INT_MAX-max($before,$anchor) ||
                    max($before,$anchor)+$days!==$end) return null;
                if ($before<=$anchor)
                    return ['start'=>$anchor,'end'=>$expiry,'source'=>'extension_restart','root_operation_id'=>$id,'last_operation_id'=>$last];
                $expected=$before;
            }
        } while (count($rows)===64);
        // A new purchase has an original sealed expiry and exact purchased
        // duration. Their difference is its actual creation anchor.
        if ($a['mutation_key']!==null || (int)$a['order_id']!==(int)$order['id'] ||
            $a['source_kind']!=='service_operation') return null;
        $e=achbotProviderRow($db,'SELECT * FROM service_effects WHERE id=?','i',[(int)$a['effect_id']]);
        if (!$e || $e['state']!=='local_recorded' || (int)$e['requested_expire']!==$expected) return null;
        $original=achbotServiceOriginalBuy($db,$e,false);
        $op=achbotProviderRow($db,"SELECT o.*,u.id AS owner_row,$projection FROM service_operations o
            LEFT JOIN users u ON u.id=o.user_row_id".achbotServiceConversionJoins()." WHERE o.id=?",'i',[(int)$original['id']]);
        if (!$op || achbotServiceFullSuccessFact($op)===null ||
            (int)$op['userid']!==(int)$order['userid']) return null;
        $quote=achbotServiceConversionQuote($op);
        [$snapshot]=achbotPasarGuardBuySnapshot($db,$quote);
        if (achbotPasarGuardBuyEffectAccount($op,$quote,$snapshot,$e,(int)$e['ordinal'])!==$a) return null;
        $duration=achbotUnitDecode($quote['request']['days']??null,'days');
        if ($duration===null || $duration<=0 || $duration>=$expected) return null;
        $start=$expected-$duration;
        if ($start>$now) return null;
        return ['start'=>$start,'end'=>$expiry,'source'=>'purchase','root_operation_id'=>(int)$op['id'],
            'last_operation_id'=>$last??(int)$op['id']];
    } catch (RuntimeException|DomainException|JsonException|InvalidArgumentException $e) {
        // Optional proof failure is not a false condition or a new service
        // restriction. Other authenticated entitlement facts stay usable.
        return null;
    }
}
