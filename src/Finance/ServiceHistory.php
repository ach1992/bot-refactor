<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ProviderStorage.php';

/** Reporting-only exclusions. Canonical positive BIGINT values are the
 * only values allowed into the generated fixed-column SQL predicate. */
function achbotStatisticsNormalizeIds(array $ids): array {
    $result=[];
    foreach ($ids as $id) {
        if (!is_int($id) && !is_string($id)) throw new InvalidArgumentException('statistics_user_id');
        $id=ltrim((string)$id,'0');
        if (!preg_match('/\A[1-9][0-9]*\z/D',$id) ||
            strlen($id)>strlen((string)PHP_INT_MAX) ||
            (strlen($id)===strlen((string)PHP_INT_MAX) && strcmp($id,(string)PHP_INT_MAX)>0))
            throw new InvalidArgumentException('statistics_user_id');
        $result[$id]=$id;
    }
    return array_values($result);
}
function achbotStatisticsConfiguredIds(array $state): array {
    $ids=array_key_exists('statisticsExcludedUserIds',$state)?$state['statisticsExcludedUserIds']:[];
    if (!is_array($ids) || !array_is_list($ids)) throw new InvalidArgumentException('statistics_user_ids');
    return achbotStatisticsNormalizeIds($ids);
}
function achbotStatisticsExcludedIds(mysqli $db,int $owner,array $state): array {
    $ids=achbotStatisticsConfiguredIds($state);
    if ($owner>0) $ids[]=(string)$owner;
    $s=achbotProviderStatement($db,'SELECT DISTINCT userid FROM users WHERE isAdmin=1 AND userid>0');
    foreach ($s->get_result()->fetch_all(MYSQLI_ASSOC) as $row) $ids[]=(string)$row['userid'];
    $s->close();
    return achbotStatisticsNormalizeIds($ids);
}
/** Column is an internal fixed identifier; all IDs are range-checked digits. */
function achbotStatisticsScope(string $column,array $excluded): string {
    if (!in_array($column,['userid','user_id','u.userid','o.userid','p.user_id','s.user_id','increase_order.userid'],true))
        throw new InvalidArgumentException('statistics_column');
    $ids=achbotStatisticsNormalizeIds($excluded);
    // The historical renewal audit stores the same decimal ID as VARCHAR.
    // Compare it as text, avoiding floating-point coercion of large IDs.
    if ($column==='increase_order.userid') $ids=array_map(static fn($id)=>"'".$id."'",$ids);
    return $ids?$column.' NOT IN ('.implode(',',$ids).')':'1=1';
}

/** Incoming money, not spending a previously credited Wallet balance.
 * Historical terminal receipt states remain reportable without executing
 * any historical settlement workflow. One invoice contributes once. */
function achbotIncomingPaymentPredicate(): string {
    return "state IN ('paid','approved','auto_cart_approved')";
}
function achbotIncomingPaymentSummary(mysqli $db,?int $userId=null,?int $from=null,?int $to=null,array $excluded=[]): array {
    $paid=achbotIncomingPaymentPredicate();
    $sql="SELECT COUNT(CASE WHEN $paid THEN 1 END) AS approved_count,
        COUNT(CASE WHEN state='declined' THEN 1 END) AS declined_count,
        COALESCE(SUM(CASE WHEN $paid THEN price ELSE 0 END),0) AS approved_total
        FROM pays WHERE ($paid OR state='declined') AND ".achbotStatisticsScope('user_id',$excluded);
    $types='';$values=[];
    if ($userId!==null) {$sql.=' AND user_id=?';$types.='i';$values[]=$userId;}
    if ($from!==null) {$sql.=' AND request_date>=?';$types.='i';$values[]=$from;}
    if ($to!==null) {$sql.=' AND request_date<=?';$types.='i';$values[]=$to;}
    return array_map('intval',achbotProviderRow($db,$sql,$types,$values));
}

/** Original successful purchase quantities, including retained historical
 * invoices even after their local order references have been removed.
 * A completed partial refund contributes only its retained ordinals.
 * Trials/imports/admin provisioning are not purchase invoices. */
function achbotServicePurchaseCount(mysqli $db,int $from,int $to,array $excluded=[]): int {
    $row=achbotProviderRow($db,"SELECT COALESCE(SUM(CASE
        WHEN p.checkout_operation_id IS NULL THEN GREATEST(p.agent_count,1)
        ELSE GREATEST(CAST(JSON_VALUE(o.quote_payload,'$.request.quantity') AS SIGNED)-CAST(o.cancelled_count AS SIGNED),0)
        END),0) AS total FROM pays p
        LEFT JOIN service_operations o ON o.id=p.checkout_operation_id
        WHERE ".achbotServiceHistoryCheckoutPredicate('buy')."
        AND p.request_date BETWEEN ? AND ? AND ".achbotStatisticsScope('p.user_id',$excluded),'ii',[$from,$to]);
    return (int)$row['total'];
}

/** Renewal audits record neither add-on dimension, even for renewal
 * campaigns. A cross-dimensional add-on records positive units. */
function achbotServiceRenewalCount(mysqli $db,int $from,int $to,array $excluded=[]): int {
    $row=achbotProviderRow($db,"SELECT COUNT(*) AS total FROM increase_order
        WHERE COALESCE(day,0)=0 AND COALESCE(volume,0)=0
        AND date BETWEEN ? AND ? AND ".achbotStatisticsScope('increase_order.userid',$excluded),'ii',[$from,$to]);
    return (int)$row['total'];
}

/** Original invoice types and shared service history. SQL aliases p/o are
 * fixed internal names; no callback, setting or user value becomes SQL. */
function achbotServiceHistoryTypes(): array {
    return [
        'buy'=>["p.type='BUY_SUB'",'BUY'],
        'renew'=>["p.type='RENEW_ACCOUNT'",'RENEW'],
        'volume'=>["p.type LIKE 'INCREASE!_VOLUME!_%' ESCAPE '!'",'ADD_VOLUME'],
        'time'=>["p.type LIKE 'INCREASE!_DAY!_%' ESCAPE '!'",'ADD_TIME']
    ];
}
function achbotServiceHistoryCheckoutPredicate(string|array|null $metric=null): string {
    $types=achbotServiceHistoryTypes();
    if ($metric!==null) {
        $metrics=is_array($metric)?$metric:[$metric];
        if (!$metrics || array_diff($metrics,array_keys($types)))
            throw new InvalidArgumentException('service_history_metric');
        $types=array_intersect_key($types,array_fill_keys($metrics,true));
    }
    $cases=[];
    foreach ($types as [$type,$kind]) {
        $cases[]="(".$type." AND (p.checkout_operation_id IS NULL OR o.kind='".$kind."'))";
    }
    return "p.state IN ('paid','approved','auto_cart_approved','paid_with_wallet')
        AND (".implode(' OR ',$cases).")
        AND (p.checkout_operation_id IS NULL OR
            (o.userid=p.user_id AND o.command_kind='checkout' AND
             o.command_ref=CAST(p.id AS CHAR) AND o.stage='completed'))";
}
function achbotServiceHistoryAutomaticPredicate(): string {
    return "o.command_kind='automatic_renewal' AND o.kind='RENEW' AND o.stage='completed'";
}

function achbotPaymentHistoryLabels(): array {
    return [
        'buy'=>\achbotMessage('payment_settings.gateway_rules.gateway_rule_metrics.text.7021d6f38e'),'renew'=>\achbotMessage('payment_settings.gateway_rules.gateway_rule_metrics.text.3225fab3cd'),'volume'=>\achbotMessage('payment_settings.gateway_rules.gateway_rule_metrics.text.4bbbd988ad'),
        'time'=>\achbotMessage('payment_settings.gateway_rules.gateway_rule_metrics.text.070602773a'),'topup'=>\achbotMessage('labels.labels.payment_type.label.991ae08d64')
    ];
}
/** Source-owned activity facts. Both single-user locked admission and
 * set-based customer selection use these exact completed-service predicates.
 * SQL aliases and fragments are internal, never supplied by configuration. */
function achbotCustomerHistorySources(string $metric,bool $final=false): array {
    if ($metric!=='topup' && !isset(achbotServiceHistoryTypes()[$metric]))
        throw new InvalidArgumentException('service_history_metric');
    $topup=$metric==='topup';
    $sources=[[
        'from'=>'pays p'.($final?' FORCE INDEX (idx_pays_user_v1)':'').
            ($topup?'':' LEFT JOIN service_operations o ON o.id=p.checkout_operation_id'),
        'owner'=>'p.user_id',
        'predicate'=>$topup
            ?"p.type='INCREASE_WALLET' AND p.state IN ('paid','approved','auto_cart_approved','paid_with_wallet')"
            :achbotServiceHistoryCheckoutPredicate($metric),
        'date'=>'p.request_date'
    ]];
    if ($metric==='renew') $sources[]=[
        'from'=>'service_operations o'.($final?' FORCE INDEX (idx_service_owner)':''),
        'owner'=>'o.userid',
        'predicate'=>achbotServiceHistoryAutomaticPredicate(),
        'date'=>'UNIX_TIMESTAMP(o.created_at)'
    ];
    return $sources;
}

/** Return a precise per-user count, never a guessed success count. Retain
 * installed Gateway window semantics, including inclusive boundaries. */
function achbotCustomerHistoryCount(mysqli $db,int $userId,string $metric,
                                       int $days,string $direction,
                                       bool $final,int $now): ?int {
    if ($userId<=0 || $days<0 || $days>intdiv(PHP_INT_MAX,86400) ||
        ($metric!=='topup' && !isset(achbotServiceHistoryTypes()[$metric]))) return null;
    $total=0;
    foreach (achbotCustomerHistorySources($metric,$final) as $source) {
        $sql='SELECT COUNT(*) AS n FROM '.$source['from'].' WHERE '.$source['owner'].'=? AND '.$source['predicate'];
        $types='i';$values=[$userId];
        if ($days>0) {
            $date=$source['date'];
            $sql.=" AND $date>0 AND $date<=? AND $date".($direction==='recent'?'>=?':'<=?');
            $types.='ii';array_push($values,$now,$now-$days*86400);
        }
        $row=achbotProviderRow($db,$sql.($final?' FOR UPDATE':''),$types,$values);
        $count=achbotCustomerHistoryInteger($row['n']??null);
        if ($count===null || $total>PHP_INT_MAX-$count) return null;
        $total+=$count;
    }
    return $total;
}
function achbotCustomerHistoryInteger($value): ?int {
    if (!is_int($value) && (!is_string($value) || !preg_match('/\A[0-9]+\z/D',$value)))
        return null;
    $parsed=filter_var((string)$value,FILTER_VALIDATE_INT,
        ['options'=>['min_range'=>0]]);
    return $parsed===false?null:$parsed;
}

/** One row per original completed commercial service. The amount is the
 * original debit less its original compensating refund, not receipt value.
 * Zero-priced completed commands have no artificial debit. Unbound
 * terminal historical sales remain evidence, not executable operations.
 * Wallet-origin means selected Wallet checkout or scheduled Wallet renewal,
 * not every receipt whose funds pass through the Wallet ledger. */
function achbotServiceSalesSources(bool $final=false,?array $metrics=null): array {
    $checkout=achbotServiceHistoryCheckoutPredicate($metrics);
    $auto=achbotServiceHistoryAutomaticPredicate();
    $historical="p.checkout_operation_id IS NULL AND p.type<>'INCREASE_WALLET'
        AND p.state IN ('paid','approved','auto_cart_approved','paid_with_wallet')";
    if ($metrics!==null) {
        $types=array_intersect_key(achbotServiceHistoryTypes(),array_fill_keys($metrics,true));
        $historical.=' AND ('.implode(' OR ',array_column($types,0)).')';
    }
    $ledger=" LEFT JOIN wallet_entries d ON d.id=o.debit_entry_id
        AND d.user_row_id=o.user_row_id AND d.userid=o.userid
        AND d.source_kind='service_debit' AND d.source_ref=CAST(o.id AS CHAR) AND d.leg=0
        AND d.delta_toman=-CAST(o.price_toman AS SIGNED)
        LEFT JOIN wallet_entries r ON r.id=o.refund_entry_id
        AND r.user_row_id=o.user_row_id AND r.userid=o.userid
        AND r.source_kind='service_refund' AND r.source_ref=CAST(o.id AS CHAR) AND r.leg=0
        AND r.delta_toman>0 AND r.delta_toman<=o.price_toman ";
    $valid="((o.price_toman=0 AND o.debit_entry_id IS NULL) OR d.id IS NOT NULL)
        AND (o.refund_entry_id IS NULL OR r.id IS NOT NULL)";
    $net="CAST(o.price_toman AS SIGNED)-COALESCE(r.delta_toman,0)";
    $pays='pays p'.($final?' FORCE INDEX (idx_pays_user_v1)':'');
    $checkoutFrom=$pays.' JOIN service_operations o ON o.id=p.checkout_operation_id';
    $automaticFrom='service_operations o'.($final?' FORCE INDEX (idx_service_owner)':'');
    $sources=[
        'historical'=>['from'=>$pays,'completed_from'=>$pays,'owner'=>'p.user_id','server'=>'p.server_id','plan'=>'p.plan_id',
            'date'=>'p.request_date','amount'=>'p.price','wallet'=>"p.state='paid_with_wallet'",
            'completed'=>$historical,'predicate'=>$metrics===null?$historical:$historical.' AND p.price>=0',
            'quantity'=>"CASE WHEN p.type='BUY_SUB' THEN GREATEST(p.agent_count,1) ELSE NULL END"],
        'checkout'=>['from'=>$checkoutFrom.$ledger,'completed_from'=>$checkoutFrom,
            'owner'=>'p.user_id','server'=>'o.target_server_id',
            'plan'=>"CAST(JSON_VALUE(o.quote_payload,'$.request.plan_id') AS UNSIGNED)",
            'date'=>'p.request_date','amount'=>$net,'wallet'=>"p.state='paid_with_wallet'",
            'completed'=>$checkout,'predicate'=>$checkout.' AND '.$valid,'unknown'=>$checkout.' AND NOT ('.$valid.')',
            'quantity'=>"CASE WHEN o.kind='BUY' AND JSON_VALUE(o.quote_payload,'$.request.quantity') REGEXP '^[1-9][0-9]*$'
                AND CAST(JSON_VALUE(o.quote_payload,'$.request.quantity') AS DECIMAL(65,0))>=o.cancelled_count
                THEN CAST(JSON_VALUE(o.quote_payload,'$.request.quantity') AS DECIMAL(65,0))-o.cancelled_count ELSE NULL END"]
    ];
    // Unrestricted reporting preserves its historical inclusion. Customer
    // service selection has a typed scope and records invalid amount proof.
    if ($metrics!==null) $sources['historical']['unknown']=$historical.' AND p.price<0';
    if ($metrics===null||in_array('renew',$metrics,true))
        $sources['automatic']=['from'=>$automaticFrom.$ledger,'completed_from'=>$automaticFrom,
            'owner'=>'o.userid','server'=>'o.target_server_id',
            'plan'=>"CAST(JSON_VALUE(o.quote_payload,'$.request.plan_id') AS UNSIGNED)",
            'date'=>'FLOOR(UNIX_TIMESTAMP(o.created_at))','amount'=>$net,'wallet'=>'1',
            'completed'=>$auto,'predicate'=>$auto.' AND '.$valid,'unknown'=>$auto.' AND NOT ('.$valid.')','quantity'=>'NULL'];
    return $sources;
}

/** These are non-overlapping routes over the ORIGINAL service operation.
 * The old receipt-history metrics remain unchanged for installed rules.
 * A legacy receipt cannot prove an exact full-success event or its time. */
function achbotServiceSuccessMetrics(): array {
    return [
        'success_buy'=>['buy','BUY','checkout'],
        'success_manual_renew'=>['renew','RENEW','checkout'],
        'success_auto_renew'=>['renew','RENEW','automatic_renewal'],
        'success_volume'=>['volume','ADD_VOLUME','checkout'],
        'success_time'=>['time','ADD_TIME','checkout']
    ];
}
function achbotServiceSuccessMetric(string $kind,string $command): ?string {
    foreach (achbotServiceSuccessMetrics() as $metric=>[, $k,$c])
        if ($k===$kind&&$c===$command) return $metric;
    return null;
}
function achbotServiceSuccessActivitySources(array $metrics,bool $locked,bool $paymentProof=false): array {
    $selected=array_intersect_key(achbotServiceSuccessMetrics(),array_fill_keys($metrics,true));
    if (!$selected) return [];
    require_once __DIR__.'/ServiceConversionFacts.php';
    $predicates=[];$legacy=[];
    foreach ($selected as [$metric,$kind,$command]) {
        $predicates[]="(o.kind='$kind' AND o.command_kind='$command')";
        $legacy[$metric]=achbotServiceHistoryTypes()[$metric][0];
    }
    // Project just the source-owned financial and identity fields in one
    // query per page, not a per-operation lookup or a second event journal.
    $columns=achbotServiceOriginalProjection();
    if ($paymentProof) $columns['command_ref']='o.command_ref';
    $from='service_operations o'.($locked?' FORCE INDEX (idx_service_owner)':'').
        achbotServiceConversionJoins().' LEFT JOIN users u ON u.userid=o.userid';
    if ($paymentProof) {
        require_once __DIR__.'/PaymentCredit.php';
        // Original checkout is unique by operation. Other attempts that
        // claim to have funded it are a conflict, never another history row.
        $from.=' LEFT JOIN pays p ON p.checkout_operation_id=o.id'.achbotReceiptActivityJoins();
        $columns['funding']=achbotReceiptActivityProjection(true);
        $columns['funded_receipts']="(SELECT COUNT(*) FROM payment_attempts fa WHERE fa.service_operation_id=o.id AND fa.wallet_funding_result='funded')";
    }
    return [
        ['from'=>$from,'owner'=>'o.userid',
            'predicate'=>"o.stage='completed' AND o.resolution_kind IS NULL AND o.refund_entry_id IS NULL AND o.cancelled_count=0 AND (".implode(' OR ',$predicates).')',
            'date'=>'o.successful_at_us DIV 1000000','event_us'=>'o.successful_at_us','event_id'=>'o.id',
            'amount'=>'NULL','quantity'=>'NULL',
            'server'=>'o.target_server_id','plan'=>"CAST(JSON_VALUE(o.quote_payload,'$.request.plan_id') AS UNSIGNED)",
            'evidence'=>achbotServiceOriginalEvidenceJson($columns),'proof_kind'=>2],
        // Legacy paid-looking receipts could be successes, but do not
        // prove full outcome, route or actual completion time. Include
        // each once as unknown, even if both renewal routes are selected.
        ['from'=>'pays p'.($locked?' FORCE INDEX (idx_pays_user_v1)':''),
            'owner'=>'p.user_id','predicate'=>"p.checkout_operation_id IS NULL
                AND p.state IN ('paid','approved','auto_cart_approved','paid_with_wallet')
                AND (".implode(' OR ',$legacy).')',
            'date'=>'NULL','amount'=>'NULL','quantity'=>'NULL','server'=>'p.server_id','plan'=>'p.plan_id','proof_kind'=>3]
    ];
}

/** The sales owner supplies both completed originals and net-amount proof.
 * Retain a proven operation when its monetary evidence is incomplete;
 * never substitute the invoice amount or gross debit for that evidence. */
function achbotServiceActivitySources(array $metrics,bool $final=false,bool $amountProof=true,bool $paymentProof=false): array {
    $serviceMetrics=array_values(array_intersect($metrics,array_keys(achbotServiceHistoryTypes())));
    $out=[];
    if ($serviceMetrics) {
        foreach (achbotServiceSalesSources($final,$serviceMetrics) as $source) {
            // A count or interval only needs the completed-original
            // predicate. Preserve the definitive locked reader's scope,
            // but don't join the monetary ledger for non-money observation.
            if (!$amountProof&&!$final) $source['from']=$source['completed_from'];
            $source['amount']=$amountProof?
                'CASE WHEN ('.$source['predicate'].') AND ('.$source['amount'].')>=0 THEN ('.$source['amount'].') ELSE NULL END':'NULL';
            $source['predicate']=$source['completed'];
            $out[]=$source;
        }
    }
    if (in_array('topup',$metrics,true))
        foreach (achbotCustomerHistorySources('topup',$final) as $source)
            $out[]=$source+['amount'=>$amountProof?'CASE WHEN p.price>=0 THEN p.price ELSE NULL END':'NULL','quantity'=>'NULL','server'=>'NULL','plan'=>'NULL'];
    if (array_intersect(['credited_topup','credited_payment'],$metrics)) {
        require_once __DIR__.'/PaymentCredit.php';
        $out[]=achbotVerifiedReceiptActivitySource($final,in_array('credited_topup',$metrics,true))+['proof_kind'=>1];
    }
    return array_merge($out,achbotServiceSuccessActivitySources($metrics,$final,$paymentProof));
}

function achbotServiceSalesSql(array $excluded=[]): string {
    $selects=[];
    foreach (achbotServiceSalesSources() as $source)
        $selects[]='SELECT '.$source['owner'].' AS user_id,'.$source['server'].' AS server_id,'.
            $source['plan'].' AS plan_id,'.$source['date'].' AS request_date,'.
            $source['amount'].' AS amount,'.$source['wallet'].' AS wallet_origin FROM '.
            $source['from'].' WHERE ('.$source['predicate'].') AND '.achbotStatisticsScope($source['owner'],$excluded);
    return implode(' UNION ALL ',$selects);
}

/** Existing report date windows use request time. All-time includes retained
 * historical records with no usable timestamp. Incoming payment counts and
 * amounts are separate queries over receipt facts, never this projection. */
function achbotServiceSalesTotal(mysqli $db,?int $from=null,?int $to=null,array $excluded=[]): int {
    $sql='SELECT COALESCE(SUM(s.amount),0) AS total FROM ('.achbotServiceSalesSql($excluded).') s WHERE 1=1';
    $types='';$values=[];
    if ($from!==null) {$sql.=' AND s.request_date>=?';$types.='i';$values[]=$from;}
    if ($to!==null) {$sql.=' AND s.request_date<=?';$types.='i';$values[]=$to;}
    return (int)achbotProviderRow($db,$sql,$types,$values)['total'];
}

/** One aggregate scan per dimension rather than two per configured server.
 * User classification is the same current is_agent setting as before. */
function achbotServiceSalesSummary(mysqli $db,array $windows,int $now,array $excluded=[]): array {
    $sql=achbotServiceSalesSql($excluded);
    $select=['COUNT(*) AS operation_count','COALESCE(SUM(s.amount),0) AS total',
        'COALESCE(SUM(CASE WHEN s.wallet_origin THEN 1 ELSE 0 END),0) AS wallet_count',
        'COALESCE(SUM(CASE WHEN s.wallet_origin THEN s.amount ELSE 0 END),0) AS wallet_total'];
    $types='';$values=[];
    foreach ($windows as $key=>$start) {
        // This set is owned by the calling report, not user input.
        if (!preg_match('/\A[a-z]+\z/D',$key) || !is_int($start))
            throw new InvalidArgumentException('sales_window');
        $select[]="COALESCE(SUM(CASE WHEN s.request_date>=? THEN s.amount ELSE 0 END),0) AS total_".$key;
        $select[]="COALESCE(SUM(CASE WHEN u.is_agent=1 AND s.request_date BETWEEN ? AND ? THEN s.amount ELSE 0 END),0) AS agent_".$key;
        $types.='iii';array_push($values,$start,$start,$now);
    }
    $totals=achbotProviderRow($db,'SELECT '.implode(',',$select).' FROM ('.$sql.') s
        LEFT JOIN users u ON u.userid=s.user_id',$types,$values);
    $stmt=achbotProviderStatement($db,"SELECT s.server_id,SUM(s.amount) AS total,
        SUM(CASE WHEN s.request_date>=? THEN s.amount ELSE 0 END) AS month
        FROM (".$sql.") s GROUP BY s.server_id",'i',[$windows['month']]);
    $servers=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
    $plans=[];
    foreach ([null,$windows['month']] as $from) {
        $stmt=achbotProviderStatement($db,"SELECT s.plan_id,SUM(s.amount) AS total
            FROM (".$sql.") s".($from===null?'':' WHERE s.request_date>=?').
            " GROUP BY s.plan_id ORDER BY total DESC,s.plan_id ASC LIMIT 5",
            $from===null?'':'i',$from===null?[]:[$from]);
        $plans[]=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
    }
    // Preserve the original abandoned-purchase cohort: a distinct user with
    // an expired or cancelled BUY and no completed original purchase.
    // An incoming receipt or top-up alone does not remove this user.
    $unfinished=achbotProviderRow($db,"SELECT COUNT(DISTINCT p.user_id) AS total
        FROM pays p LEFT JOIN service_operations o ON o.id=p.checkout_operation_id
        WHERE ".achbotStatisticsScope('p.user_id',$excluded)." AND p.type='BUY_SUB' AND (p.state IN ('expired_pending','expired','service_superseded','expired_have_sent')
            OR (o.userid=p.user_id AND o.command_kind='checkout' AND o.command_ref=CAST(p.id AS CHAR)
                AND o.kind='BUY' AND o.stage='cancelled'))
        AND p.user_id NOT IN (SELECT p.user_id FROM pays p
            LEFT JOIN service_operations o ON o.id=p.checkout_operation_id
            WHERE ".achbotServiceHistoryCheckoutPredicate('buy').")");
    return ['totals'=>$totals,'servers'=>$servers,'plans'=>$plans,
        'unfinished'=>(int)$unfinished['total']];
}

/** Reminder scope uses the same original operation kinds as verified
 * commercial history, including both manual and automatic renewal. */
function achbotServiceCompletionMetrics(mixed $metrics): array {
    if (!is_array($metrics)||!array_is_list($metrics)||!$metrics ||
        array_diff($metrics,array_keys(achbotServiceHistoryTypes())) ||
        count(array_unique($metrics))!==count($metrics)) throw new InvalidArgumentException('service_history_metric');
    return $metrics;
}
/** Full success and its instant come from the shared original evidence
 * owner. A legacy verified full success may have temporal bounds, but
 * the mutable last-write time is never an exact completion instant. */
function achbotServiceCompletionAfterFact(array $row,int $anchor,int $now): ?bool {
    $original=achbotServiceOriginalFacts($row);
    if ($original===null||!achbotServiceOriginalLifecycleValid($row,$original)) return null;
    if ($row['resolution_kind']!==null || in_array($row['stage'],['cancelled','awaiting_funds'],true)) return false;
    if ($row['stage']!=='completed') return null;
    $fact=achbotServiceFullSuccessFact($row);
    if ($fact===null) return null;
    if ($fact['successful_at_us']!==null) {
        $second=intdiv($fact['successful_at_us'],1000000);
        // ACK precision is a whole second; never guess an ordering within it.
        return $second>$now||$second===$anchor?null:$second>$anchor;
    }
    $created=achbotCustomerHistoryInteger($row['created']);
    $updated=achbotCustomerHistoryInteger($row['updated']);
    if ($created===null||$created<=0||$created>$now) return null;
    // A verified original cannot complete before its admission. A current
    // completed row whose last write precedes the ACK was already final by
    // that bound. A last write AFTER the ACK proves no such ordering.
    if ($updated===null||$updated<$created||$updated>$now) return null;
    if ($created>$anchor) return true;
    if ($updated<$anchor) return false;
    return null;
}
/** One bounded owner page; use original quote/ledger/identity evidence
 * and keep missing proof unknown. Legacy unbound invoices cannot prove a
 * successful operation, independently of receipt or update timestamps. */
function achbotServiceNoCompletionAfter(mysqli $db,array $metrics,array $uids,array $anchors,int $now,bool $locked): array {
    $metrics=achbotServiceCompletionMetrics($metrics);
    $result=array_fill_keys($uids,null);
    if (!$anchors) return $result;
    require_once __DIR__.'/ServiceConversionFacts.php';
    $ids=array_keys($anchors);$predicates=[];$successMetrics=[];
    foreach (achbotServiceSuccessMetrics() as $name=>[$metric,$kind,$command]) {
        if (!in_array($metric,$metrics,true)) continue;
        $successMetrics[]=$name;$predicates[]="(o.kind='$kind' AND o.command_kind='$command')";
    }
    [$owner,$params]=achbotAudienceIn('o.userid',$ids);
    $columns=achbotServiceOriginalLifecycleProjection()+[
        'created'=>'FLOOR(UNIX_TIMESTAMP(o.created_at))','updated'=>'FLOOR(UNIX_TIMESTAMP(o.updated_at))'];
    $counts=achbotAudienceEvidenceCounts($ids);
    $q=achbotProviderStatement($db,'SELECT o.userid,'.achbotServiceOriginalEvidenceJson($columns).
        ' FROM service_operations o'.($locked?' FORCE INDEX (idx_service_owner)':'').achbotServiceConversionJoins().
        ' LEFT JOIN users u ON u.userid=o.userid WHERE '.$owner.' AND ('.implode(' OR ',$predicates).')'.
        ($locked?' FOR UPDATE':''),str_repeat('i',count($params)),$params);
    try {
        if (!$q->bind_result($uid,$raw)) throw new RuntimeException('campaign_service_history_read');
        while (($ok=$q->fetch())===true) {
            try {$row=json_decode((string)$raw,true,64,JSON_THROW_ON_ERROR);}
            catch (JsonException $e) {$row=null;}
            $uid=(int)$uid;
            achbotAudienceEvidenceObserve($counts,$uid,is_array($row)?achbotServiceCompletionAfterFact($row,$anchors[$uid],$now):null);
        }
        if ($ok===false||$q->errno) throw new RuntimeException('campaign_service_history_read');
    } finally {$q->close();}
    // Reuse the verified-history owner's unbound legacy receipt predicate,
    // not the old sales-report interpretation of paid-looking records.
    [, $historical]=achbotServiceSuccessActivitySources($successMetrics,$locked);
    [$owner,$params]=achbotAudienceIn($historical['owner'],$ids);
    $q=achbotProviderStatement($db,'SELECT '.$historical['owner'].' FROM '.$historical['from'].
        ' WHERE '.$owner.' AND ('.$historical['predicate'].')'.($locked?' FOR UPDATE':''),
        str_repeat('i',count($params)),$params);
    try {
        if (!$q->bind_result($uid)) throw new RuntimeException('campaign_service_history_read');
        while (($ok=$q->fetch())===true) achbotAudienceEvidenceObserve($counts,(int)$uid,null);
        if ($ok===false||$q->errno) throw new RuntimeException('campaign_service_history_read');
    } finally {$q->close();}
    foreach ($counts as $uid=>$c) $result[$uid]=achbotAudienceLowerBoundFact($c['count'],$c['unknown'],['operator'=>'exactly','value'=>0]);
    return $result;
}
