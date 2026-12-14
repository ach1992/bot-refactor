<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Both benefit-rule and advertising attribution reports read the same
 * original service, ledger and durable delivery facts. No receipt amounts
 * or marketing metadata are a second financial authority. SQL aliases
 * o,d,f belong to these source-owned reporting queries. */
function achbotServiceConversionLedgerProjection(): array {
    $fields=[];
    foreach (['debit'=>'d','refund'=>'f'] as $leg=>$alias)
        foreach (['id'=>'id','kind'=>'source_kind','ref'=>'source_ref','leg'=>'leg',
            'owner'=>'user_row_id','uid'=>'userid','delta'=>'delta_toman'] as $name=>$column)
            $fields[$leg.'_'.$name]=$alias.'.'.$column;
    return $fields;
}
/** Shared original-operation evidence projection for batched history.
 * Optional expressions are defined only by the owning readers. */
function achbotServiceOriginalProjection(): array {
    $columns=[];
    foreach (['id','user_row_id','userid','kind','command_kind','quote_payload','quote_sha256',
        'subject_order_id','target_server_id','price_toman','stage','reserved_count',
        'resolution_kind','refund_entry_id','debit_entry_id','cancelled_count','successful_at_us'] as $field)
        $columns[$field]='o.'.$field;
    return $columns+achbotServiceConversionLedgerProjection()+['owner_row'=>'u.id'];
}
/** Shared lifecycle fields for readers which must distinguish a proved
 * terminal resolution from unresolved or corrupt original evidence. */
function achbotServiceOriginalLifecycleProjection(): array {
    return achbotServiceOriginalProjection()+['resolved_by'=>'o.resolved_by','resolved_at'=>'o.resolved_at','refund_actor'=>'f.actor_userid'];
}
function achbotServiceOriginalEvidenceJson(array $columns): string {
    $json=[];
    foreach ($columns as $name=>$expression) {
        $json[]="'".$name."'";
        // MariaDB binary journal identity and original quote bytes remain
        // the same under all supported connection collations.
        $json[]=in_array($name,['command_kind','command_ref','quote_payload','debit_kind','debit_ref','refund_kind','refund_ref'],true)?
            'CAST('.$expression.' AS CHAR CHARACTER SET utf8mb4)':$expression;
    }
    return 'JSON_OBJECT('.implode(',',$json).')';
}
function achbotServiceConversionColumns(): string {
    $columns=[];
    foreach (achbotServiceConversionLedgerProjection() as $name=>$expression) $columns[]=$expression.' AS '.$name;
    return "o.*,".implode(',',$columns).",
        (SELECT COUNT(*) FROM payment_delivery_intents i WHERE i.service_operation_id=o.id
            AND i.user_id=o.userid AND i.server_id=o.target_server_id AND i.sealed_payload NOT LIKE 'achdr1:%' AND i.sealed_payload NOT LIKE 'achpm1:%' AND SHA2(i.sealed_payload,256)=i.payload_sha256) AS recorded,
        (SELECT COUNT(*) FROM payment_delivery_intents i WHERE i.service_operation_id=o.id
            AND i.user_id=o.userid AND i.server_id=o.target_server_id AND i.sealed_payload NOT LIKE 'achdr1:%' AND i.sealed_payload NOT LIKE 'achpm1:%' AND SHA2(i.sealed_payload,256)=i.payload_sha256
            AND i.state='acknowledged' AND i.acknowledged_at IS NOT NULL) AS acknowledged";
}
/** SQL retains the original checksum fast path. Migrated and compact
 * packets carry an authenticated original digest instead of the original bytes. Read those
 * in one additional indexed query per report page, in the same snapshot,
 * not one query per operation, and never count a marker by prefix alone.
 * Historical statistics use the same parent-level integrity semantics;
 * detailed completion/receipt evidence additionally checks the ACK journal. */
function achbotServiceConversionRetainedPage(mysqli $db,array $rows): array {
    if (!$rows) return $rows;
    $byId=[];$quotes=[];
    foreach ($rows as $i=>$row) $byId[(int)$row['id']]=$i;
    $ids=array_keys($byId);
    $slots=implode(',',array_fill(0,count($ids),'?'));
    $q=achbotProviderStatement($db,"SELECT * FROM payment_delivery_intents WHERE service_operation_id IN ($slots)
        AND (sealed_payload LIKE 'achdr1:%' OR sealed_payload LIKE 'achpm1:%')",str_repeat('i',count($ids)),$ids);
    try {
        foreach ($q->get_result() as $d) {
            require_once __DIR__.'/DeliveryRetention.php';
            // Missing installation key is not evidence of zero conversions.
            achbotPaymentEvidenceKey();
            $i=$byId[(int)$d['service_operation_id']];
            $row=$rows[$i];
            if ((int)$d['user_id']!==(int)$row['userid'] || (int)$d['server_id']!==(int)$row['target_server_id']) continue;
            $compact=achbotDeliveryRetainedMarker($d);
            $proof=$compact?achbotDeliveryRetainedDecode($d):achbotServiceDeliveryOpenOriginal($d,$row['kind']==='BUY');
            if (!$proof) continue;
            try {
                $quote=$quotes[$i]??=achbotServiceConversionQuote($row);
                if (!is_array($quote['target']??null) || !isset($quote['request']['quantity'],$quote['request']['server_id'],
                    $quote['request']['order_id']) || ($row['kind']==='BUY' && !isset($quote['target']['physical']))) continue;
                achbotServiceDeliveryOriginalBinding($row,$quote,$d,(int)$d['ordinal'],$proof['binding']);
            } catch (DomainException|JsonException|RuntimeException $e) {continue;}
            $rows[$i]['recorded']=(int)$row['recorded']+1;
            if ($compact || ($d['state']==='acknowledged' && $d['acknowledged_at']!==null))
                $rows[$i]['acknowledged']=(int)$row['acknowledged']+1;
        }
    } finally {$q->close();}
    return $rows;
}
function achbotServiceConversionJoins(): string {
    return " LEFT JOIN wallet_entries d ON d.id=o.debit_entry_id LEFT JOIN wallet_entries f ON f.id=o.refund_entry_id ";
}
function achbotServiceConversionQuote(array $row): array {
    if (!is_string($row['quote_payload']??null) || !is_string($row['quote_sha256']??null) ||
        !hash_equals($row['quote_sha256'],hash('sha256',$row['quote_payload'])))
        throw new DomainException('service_conversion_quote');
    $quote=json_decode($row['quote_payload'],true,512,JSON_THROW_ON_ERROR);
    if (!is_array($quote['request']??null)) throw new DomainException('service_conversion_quote');
    return $quote;
}
/** Funding can happen after admission, expiry of a marketing window or
 * history compaction. A zero original has no artificial money entry. */
function achbotServiceConversionMoneyFacts(array $row,array $quote): array {
    $req=$quote['request'];$price=(int)$row['price_toman'];
    if (($req['price']??null)!==$price || !in_array($row['command_kind'],['checkout','automatic_renewal'],true) ||
        ($req['kind']??null)!==$row['kind'] || !is_int($req['quantity']??null) || $req['quantity']<=0 || $price<0)
        throw new DomainException('service_conversion_binding');
    $funded=in_array($row['stage'],['funded','prepared','dispatching','applied','completed'],true) ||
        $row['resolution_kind']!==null;
    foreach (['debit','refund'] as $leg) {
        $ref=$row[$leg.'_entry_id'];
        if ($ref===null) continue;
        if (!$funded || $row[$leg.'_id']===null || (string)$row[$leg.'_id']!==(string)$ref ||
            $row[$leg.'_kind']!=='service_'.$leg || $row[$leg.'_ref']!==(string)$row['id'] ||
            (int)$row[$leg.'_leg']!==0 || (int)$row[$leg.'_owner']!==(int)$row['user_row_id'] ||
            (int)$row[$leg.'_uid']!==(int)$row['userid'])
            throw new DomainException('service_conversion_ledger');
    }
    $paid=$funded?$price:0;
    $refund=(int)($row['refund_delta']??0);
    if (($funded && $price>0)!==($row['debit_entry_id']!==null) ||
        (int)($row['debit_delta']??0)!==-$paid || $refund<0 || $refund>$paid ||
        ($row['refund_entry_id']!==null && ($refund===0 || $row['resolution_kind']!=='refunded')))
        throw new DomainException('service_conversion_amount');
    return ['funded'=>(int)$funded,'paid'=>$paid,'refunded'=>$refund,'net'=>$paid-$refund];
}
function achbotServiceConversionFacts(array $row,array $quote): array {
    $money=achbotServiceConversionMoneyFacts($row,$quote);
    $funded=$money['funded']===1;$price=(int)$row['price_toman'];
    $count=$quote['request']['quantity'];$recorded=(int)$row['recorded'];$ack=(int)$row['acknowledged'];
    if ($recorded<0 || $ack<0 || $recorded>$count || $ack>$recorded || (!$funded && $recorded>0))
        throw new DomainException('service_conversion_delivery');
    return ['funded'=>(int)$funded,'completed'=>$row['stage']==='completed'?1:0,
        'paid_operations'=>$funded && $price>0?1:0,'zero_operations'=>$funded && $price===0?1:0,
        'recorded'=>$recorded,'acknowledged'=>$ack,'paid'=>$money['paid'],'refunded'=>$money['refunded'],'net'=>$money['net']];
}
/** Shared original operation identity and journal proof. State observation
 * never manufactures a receipt or upgrades a partial resolution to success. */
function achbotServiceOriginalFacts(array $row): ?array {
    try {
        if ((int)$row['id']<=0 || (int)$row['user_row_id']<=0 ||
            (int)$row['owner_row']!==(int)$row['user_row_id'] || (int)$row['userid']<=0 ||
            ($row['command_kind']==='automatic_renewal' && $row['kind']!=='RENEW')) return null;
        $quote=achbotServiceConversionQuote($row);
        $money=achbotServiceConversionMoneyFacts($row,$quote);
        $q=$quote['request'];$target=$quote['target']??null;
        if (($q['server_id']??null)!==(int)$row['target_server_id'] ||
            ($q['order_id']??null)!==(int)$row['subject_order_id'] ||
            !is_int($q['plan_id']??null) || $q['plan_id']<0 ||
            !is_array($target) || !is_string($target['provider']??null) ||
            !is_string($target['physical']??null) || $target['physical']==='' ||
            ($row['kind']==='BUY'
                ?($q['order_id']!==0 || (int)$row['reserved_count']!==($money['funded']?$q['quantity']:0))
                :($q['order_id']<=0 || $q['quantity']!==1 || (int)$row['reserved_count']!==0))) return null;
        return ['quote'=>$quote,'money'=>$money];
    } catch (DomainException|JsonException|RuntimeException $e) {return null;}
}

/** Validate the terminal shape against the original funding/refund
 * proof. A partial retained BUY is a resolution, never full success.
 * Shared by lifecycle conditions and ACK-relative campaign history. */
function achbotServiceOriginalLifecycleValid(array $row,array $original): bool {
    $stage=$row['stage'];$resolution=$row['resolution_kind'];$money=$original['money'];
    if (!in_array($stage,['awaiting_funds','funded','prepared','dispatching','applied','completed','cancelled'],true)) return false;
    if ($resolution!==null) {
        require_once __DIR__.'/../Services/ResolutionFacts.php';
        try {$shape=achbotServiceResolutionShape($row,$original['quote']['request']);}
        catch (RuntimeException|InvalidArgumentException $e) {return false;}
        return $money['refunded']===$shape['amount'] &&
            ($shape['amount']===0||(int)$row['refund_actor']===(int)$row['resolved_by']);
    }
    return (int)$row['cancelled_count']===0 && $row['resolved_at']===null &&
        $row['resolved_by']===null && $money['refunded']===0;
}

/** NULL instant is a retained legacy full success without a known clock;
 * NULL result means the recorded clock itself is inconsistent. */
function achbotServiceSuccessfulInstant(array $row): ?array {
    $raw=$row['successful_at_us'];
    $instant=$raw===null?null:filter_var($raw,FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]);
    return $instant===false?null:['instant'=>$instant];
}

/** A full original success is local finality, not delivery ACK, an invoice,
 * or a partially retained resolution. Older complete originals may prove
 * the operation/amount without proving the instant of completion. */
function achbotServiceFullSuccessFact(array $row): ?array {
    try {
        if ($row['stage']!=='completed' || $row['resolution_kind']!==null ||
            $row['refund_entry_id']!==null || (int)$row['cancelled_count']!==0) return null;
        $original=achbotServiceOriginalFacts($row);
        if ($original===null) return null;
        ['quote'=>$quote,'money'=>$money]=$original;
        $q=$quote['request'];$target=$quote['target'];
        if ($money['funded']!==1 || $money['refunded']!==0) return null;
        $clock=achbotServiceSuccessfulInstant($row);
        if ($clock===null) return null;
        $instant=$clock['instant'];
        require_once __DIR__.'/../Services/SubjectFacts.php';
        $subject=$row['kind']!=='BUY'?achbotServiceSubjectFacts($quote,(int)$row['userid']):null;
        if ($subject!==null && ($instant===null || $subject['admitted_at_us']>$instant)) $subject=null;
        return ['operation_id'=>(int)$row['id'],'owner_row'=>(int)$row['user_row_id'],
            'userid'=>(int)$row['userid'],'kind'=>$row['kind'],'command_kind'=>$row['command_kind'],
            'order_id'=>$q['order_id'],'server_id'=>$q['server_id'],'plan_id'=>$q['plan_id'],
            'quantity'=>$q['quantity'],'net'=>$money['net'],'successful_at_us'=>$instant,
            'target'=>$target,'subject'=>$subject];
    } catch (DomainException|JsonException|RuntimeException $e) {return null;}
}

/** Optional method projection over a proven full-success operation. The
 * activity SQL attaches the original checkout/credit journal only when a
 * consumer actually requests payment attribution. An arbitrary debit or
 * later receipt does not identify the original funding route. */
function achbotServiceSuccessPaymentFact(array $row,array $fact): ?array {
    try {
        $funding=$row['funding']??null;
        if (!is_array($funding)||!is_array($funding['pay']??null)||
            !is_array($funding['attempt']??null)||!isset($row['funded_receipts'])) return null;
        $pay=$funding['pay'];$attempt=$funding['attempt'];$n=(int)$row['funded_receipts'];
        $wallet=['method'=>$fact['net']>0?'wallet':null,'network'=>null,'network_known'=>true];
        if ($fact['command_kind']==='automatic_renewal')
            return $n===0 && $pay['id']===null?$wallet+['origin'=>'automatic']:null;
        require_once __DIR__.'/CheckoutAdmission.php';
        if (!achbotCheckoutOriginalBinding($row,achbotServiceConversionQuote($row),$pay)) return null;
        if ($n===0 && $attempt['id']===null && $pay['state']==='paid_with_wallet')
            return $wallet+['origin'=>$fact['net']>0?'wallet':'free'];
        if ($n!==1 || (int)$funding['owner']!==$fact['owner_row']) return null;
        require_once __DIR__.'/PaymentCredit.php';
        $e=achbotReceiptActivityEvidence($funding);
        if ($e===null || !achbotServiceFundingReceiptMatches($row,$e)) return null;
        require_once __DIR__.'/PaymentMethodFacts.php';
        return achbotOriginalReceiptMethodFacts($e['attempt'])+['origin'=>'direct'];
    } catch (DomainException|InvalidArgumentException|JsonException|RuntimeException $e) {return null;}
}

function achbotServiceConversionAdd(array &$result,array $add): void {
    foreach ($add as $k=>$v)
        if (!isset($result[$k]) || !is_int($v) || $v<0 || $result[$k]>PHP_INT_MAX-$v)
            throw new OverflowException('service_conversion_overflow');
    foreach ($add as $k=>$v) $result[$k]+=$v;
}
