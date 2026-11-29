<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionAdministration.php';
require_once __DIR__.'/ServiceConversionFacts.php';

/** Historic facts without actual admission attribution stay unknown.
 * A configured OR-group snapshot is not evidence that every group matched. */
function achbotPromotionReportAudience(array $quote,array $fact): ?array {
    $all=$quote['request']['policy']['promotion_audience']??null;
    if ($all===null) return null;
    if (!is_array($all) || !array_is_list($all)) throw new DomainException('promotion_report_audience');
    $matches=array_values(array_filter($all,static fn($a)=>is_array($a) && ($a['rule_id']??null)===$fact['id']));
    if (count($matches)!==1) throw new DomainException('promotion_report_audience');
    $a=$matches[0];$configured=[];
    foreach ($fact['segments']??[] as $s) $configured[$s['id']]=$s['revision'];
    if (($a['classification']??null)!==($fact['terms']['audience']?:'all') ||
        ($a['inline']??null)!==isset($fact['terms']['config']['audience']) ||
        !is_array($a['segments']??null) || !array_is_list($a['segments']) ||
        (bool)$a['segments']!==(bool)$configured)
        throw new DomainException('promotion_report_audience');
    $seen=[];
    foreach ($a['segments'] as $s) {
        if (!is_array($s) || !is_int($s['id']??null) ||
            !isset($configured[$s['id']]) || ($s['revision']??null)!==$configured[$s['id']] ||
            isset($seen[$s['id']])) throw new DomainException('promotion_report_audience');
        $seen[$s['id']]=true;
    }
    return $a;
}
function achbotPromotionReportAudienceMatches(?array $a,int|string|null $filter): bool {
    if ($filter===null) return true;
    if ($filter==='unknown') return $a===null;
    if ($a===null) return false;
    if (is_int($filter)) return in_array($filter,array_column($a['segments'],'id'),true);
    if ($filter==='unsegmented') return !$a['segments'];
    if ($filter==='inline') return $a['inline'];
    return $a['classification']===$filter;
}
function achbotPromotionReportAudienceFilters(): array {
    return ['unknown','unsegmented','inline','all','user','agents','non_agents','buyers','non_buyers','has_active_order','no_active_order'];
}
/** Reporting is read-only. Project each journal row onto its original
 * sealed quote, debit and refund, and durable service/delivery evidence.
 * A held or inconsistent row is never counted as earned revenue. */
function achbotPromotionReport(mysqli $db,int $id,?int $since=null,?int $until=null,?string $route=null,?int $server=null,?int $plan=null,int|string|null $audience=null): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0)
        throw new LogicException('promotion_report_requires_read_snapshot');
    if (!$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
        throw new RuntimeException('promotion_report_snapshot');
    try {
        $result=achbotPromotionReportSnapshot($db,$id,$since,$until,$route,$server,$plan,$audience);
        if (!$db->commit()) throw new RuntimeException('promotion_report_snapshot');
        return $result;
    } catch (Throwable $e) {
        $db->rollback();throw $e;
    }
}
function achbotPromotionReportSnapshot(mysqli $db,int $id,?int $since,?int $until,?string $route,?int $server,?int $plan,int|string|null $audience=null): array {
    if ($audience!==null && (is_int($audience)?$audience<=0:!in_array($audience,achbotPromotionReportAudienceFilters(),true)))
        throw new InvalidArgumentException('promotion_report_audience');
    $rule=achbotProviderRow($db,'SELECT * FROM discounts WHERE id=?','i',[$id]);
    if (!$rule) throw new DomainException('promotion_missing');
    if (in_array($rule['rule_mode'],['gift','topup'],true))
        return achbotWalletPromotionReportSnapshot($db,$rule,$since,$until,$route,$server,$plan,$audience);
    $where=['r.discount_id=?'];$types='i';$params=[$id];
    if ($since!==null) {$where[]='r.held_at>=FROM_UNIXTIME(?)';$types.='i';$params[]=$since;}
    if ($until!==null) {$where[]='r.held_at<FROM_UNIXTIME(?)';$types.='i';$params[]=$until;}
    if ($server!==null) {$where[]='o.target_server_id=?';$types.='i';$params[]=$server;}
    if ($plan!==null) {$where[]="CAST(JSON_VALUE(o.quote_payload,'$.request.plan_id') AS UNSIGNED)=?";$types.='i';$params[]=$plan;}
    if ($route!==null) {
        if (!in_array($route,achbotPromotionRoutes(),true)) throw new InvalidArgumentException('promotion_route');
        $where[]="(CASE o.kind WHEN 'BUY' THEN JSON_VALUE(o.quote_payload,'$.request.variant') WHEN 'RENEW' THEN IF(o.command_kind='automatic_renewal','auto_renew','renew') WHEN 'ADD_VOLUME' THEN 'volume' WHEN 'ADD_TIME' THEN 'day' END)=?";
        $types.='s';$params[]=$route;
    }
    $query="SELECT r.state AS usage_state,r.userid AS redemption_uid,".achbotServiceConversionColumns()."
        FROM discount_redemptions r JOIN service_operations o ON o.id=r.service_operation_id".
        achbotServiceConversionJoins()."
        WHERE ".implode(' AND ',$where).' AND r.service_operation_id>? ORDER BY r.service_operation_id LIMIT 500';
    $result=['held'=>0,'consumed'=>0,'released'=>0,'restored'=>0,'unknown'=>0,'funded'=>0,'completed'=>0,
        'recorded'=>0,'acknowledged'=>0,'base'=>0,'saving'=>0,'paid'=>0,'refunded'=>0,'net'=>0,
        'volume'=>0,'days'=>0,'recorded_volume'=>0,'recorded_days'=>0,'unique'=>0,'audience_unknown'=>0];
    $customers=[];
    $cursor=0;
    do {
        $q=achbotProviderStatement($db,$query,$types.'i',[...$params,$cursor]);
        $seen=0;
        try {
        foreach ($q->get_result() as $row) {
            $cursor=(int)$row['id'];++$seen;
            $included=false;
            try {
                if ((int)$row['redemption_uid']!==(int)$row['userid']) throw new DomainException('promotion_report_quote');
                $quote=achbotServiceConversionQuote($row);
                $facts=achbotDiscountQuoteFacts($quote);$fact=null;
                foreach ($facts as $candidate) if ($candidate['id']===$id) $fact=$candidate;
                if ($fact===null) throw new DomainException('promotion_report_fact');
                $attribution=achbotPromotionReportAudience($quote,$fact);
                if (!achbotPromotionReportAudienceMatches($attribution,$audience)) continue;
                $included=true;
                ++$result[$row['usage_state']];
                if ($attribution===null) ++$result['audience_unknown'];
                if (!in_array($row['usage_state'],['consumed','restored'],true)) continue;
                $original=achbotServiceConversionFacts($row,$quote);
                if ($original['funded']!==1) throw new DomainException('promotion_report_debit');
                $count=$quote['request']['quantity'];$recorded=$original['recorded'];
                unset($original['paid_operations'],$original['zero_operations']);
                $volume=(int)($fact['volume']??0)-(int)($fact['base_volume']??0);
                $days=(int)($fact['days']??0)-(int)($fact['base_days']??0);
                $add=$original+['base'=>$fact['base'],'saving'=>$fact['saving'],
                    'volume'=>achbotPromotionRatio($count,$volume,1,PHP_INT_MAX),
                    'days'=>achbotPromotionRatio($count,$days,1,PHP_INT_MAX),
                    'recorded_volume'=>achbotPromotionRatio($recorded,$volume,1,PHP_INT_MAX),
                    'recorded_days'=>achbotPromotionRatio($recorded,$days,1,PHP_INT_MAX)];
                achbotServiceConversionAdd($result,$add);
                $customers[(string)$row['userid']]=true;
            } catch (DomainException|JsonException|InvalidArgumentException|RuntimeException $error) {
                // Preserve corrupt evidence separately, never attribute it to
                // a known group. Unfiltered totals retain the journal state.
                if ($included) ++$result['unknown'];
                elseif ($audience===null || $audience==='unknown') {
                    ++$result[$row['usage_state']];++$result['unknown'];++$result['audience_unknown'];
                }
            }
        }
        } finally {$q->close();}
    } while ($seen===500);
    $result['unique']=count($customers);
    $result['remaining']=(int)$rule['expire_count'];
    $result['user_limit']=(int)$rule['can_use'];
    $result['available']=$result['remaining']===-1?-1:max(0,$result['remaining']-(int)achbotProviderRow($db,
        "SELECT COUNT(*) AS n FROM discount_redemptions WHERE discount_id=? AND state='held'",'i',[$id])['n']);
    return $result;
}

/** Distinguish admitted, verified paid, and actually credited facts.
 * Never count promotional money as external recharge or service revenue. */
function achbotWalletPromotionReportSnapshot(mysqli $db,array $rule,?int $since,?int $until,?string $route,?int $server,?int $plan,int|string|null $audience): array {
    require_once __DIR__.'/WalletPromotions.php';
    require_once __DIR__.'/WalletReversal.php';
    if ($route!==null || $server!==null || $plan!==null) throw new InvalidArgumentException('promotion_wallet_filter');
    $id=(int)$rule['id'];$where=['r.discount_id=?'];$types='i';$args=[$id];
    if ($since!==null) {$where[]='r.held_at>=FROM_UNIXTIME(?)';$types.='i';$args[]=$since;}
    if ($until!==null) {$where[]='r.held_at<FROM_UNIXTIME(?)';$types.='i';$args[]=$until;}
    $base="SELECT r.*,p.type AS pay_type,p.user_id AS pay_user,p.price AS pay_price,p.state AS pay_state,
            a.wallet_funding_result AS funding,a.service_operation_id AS service_id,a.stage AS attempt_stage,
            a.wallet_credit_entry_id AS principal_id,c.source_kind AS principal_kind,c.source_ref AS principal_ref,
            c.userid AS principal_user,c.user_row_id AS principal_owner,c.delta_toman AS principal_delta,c.leg AS principal_leg,
            w.source_kind AS bonus_kind,w.source_ref AS bonus_ref,w.userid AS bonus_user,w.user_row_id AS bonus_owner,
            w.delta_toman AS bonus_delta,w.leg AS bonus_leg,
            COALESCE((SELECT SUM(v.principal_toman) FROM wallet_payment_reversals v WHERE v.pay_row_id=r.wallet_pay_id),0) AS reversed_principal,
            COALESCE((SELECT SUM(v.bonus_debit_toman) FROM wallet_payment_reversals v WHERE v.pay_row_id=r.wallet_pay_id),0) AS reversed_bonus,
            COALESCE((SELECT SUM(v.bonus_withheld_toman) FROM wallet_payment_reversals v WHERE v.pay_row_id=r.wallet_pay_id),0) AS withheld_bonus,
            EXISTS(SELECT 1".achbotWalletReversalJoinSql()." WHERE v.pay_row_id=r.wallet_pay_id AND NOT ".achbotWalletReversalValidSql().") AS invalid_reversal
        FROM discount_redemptions r LEFT JOIN pays p ON p.id=r.wallet_pay_id
        LEFT JOIN payment_attempts a ON a.pay_row_id=p.id
        LEFT JOIN wallet_entries c ON c.id=a.wallet_credit_entry_id
        LEFT JOIN wallet_entries w ON w.id=r.wallet_entry_id
        WHERE ".implode(' AND ',$where).' AND r.id>? ORDER BY r.id LIMIT 500';
    $result=['held'=>0,'consumed'=>0,'released'=>0,'unknown'=>0,'paid_count'=>0,'principal'=>0,'bonus'=>0,'pending'=>0,'unique'=>0,'reversed_principal'=>0,'reversed_bonus'=>0,'withheld_bonus'=>0];
    $cursor=0;$customers=[];
    do {
        $q=achbotProviderStatement($db,$base,$types.'i',[...$args,$cursor]);$n=0;
        try {
            foreach ($q->get_result() as $row) {
                ++$n;$cursor=(int)$row['id'];
                try {
                    $f=achbotWalletPromotionFact($row);
                    $fact=['id'=>$f['rule_id'],'terms'=>$f['terms'],'segments'=>$f['segments']];
                    $a=achbotPromotionReportAudience(['request'=>['policy'=>['promotion_audience'=>[$f['audience']]]]],$fact);
                    if (!achbotPromotionReportAudienceMatches($a,$audience)) continue;
                    $uid=(int)$row['userid'];$owner=(int)$row['wallet_owner_row_id'];
                    if ($f['mode']!==$rule['rule_mode'] || !in_array($row['state'],['held','released','consumed'],true)) throw new DomainException('wallet_report_state');
                    $paid=false;
                    if ($f['mode']==='topup') {
                        if ($row['pay_type']!=='INCREASE_WALLET' || (int)$row['pay_user']!==$uid ||
                            (int)$row['pay_price']!==$f['principal']) throw new DomainException('wallet_report_pay');
                        if ($row['principal_id']!==null) {
                            if ($row['pay_state']!=='paid' || $row['attempt_stage']!=='done' || $row['funding']!=='wallet_only' ||
                                $row['service_id']!==null || $row['principal_kind']!=='payment_credit' ||
                                $row['principal_ref']!==(string)$row['wallet_pay_id'] || (int)$row['principal_user']!==$uid ||
                                (int)$row['principal_owner']!==$owner || (int)$row['principal_leg']!==0 ||
                                (int)$row['principal_delta']!==$f['principal']) throw new DomainException('wallet_report_principal');
                            $paid=true;
                        }
                    }
                    $reversed=(int)$row['reversed_principal'];$debit=(int)$row['reversed_bonus'];$withheld=(int)$row['withheld_bonus'];
                    if ((int)$row['invalid_reversal']!==0 || $reversed<0 || $reversed>$f['principal'] || $debit<0 || $withheld<0 ||
                        $debit+$withheld>$f['bonus'] || (!$paid && ($reversed || $debit || $withheld)) ||
                        ($row['state']!=='consumed' && $debit!==0))
                        throw new DomainException('wallet_report_reversal');
                    $awarded=$f['bonus']-$withheld;
                    if ($row['state']==='consumed') {
                        if (($f['mode']==='topup' && !$paid) || $row['bonus_kind']!==($f['mode']==='gift'?'wallet_gift':'wallet_topup_bonus') ||
                            $row['bonus_ref']!==(string)$row['id'] || (int)$row['bonus_leg']!==0 ||
                            (int)$row['bonus_user']!==$uid || (int)$row['bonus_owner']!==$owner || (int)$row['bonus_delta']!==$awarded)
                            throw new DomainException('wallet_report_credit');
                    }
                    ++$result[$row['state']];
                    if ($paid) {++$result['paid_count'];$result['principal']+=$f['principal'];}
                    $result['reversed_principal']+=$reversed;$result['reversed_bonus']+=$debit;$result['withheld_bonus']+=$withheld;
                    if ($row['state']==='consumed') {$result['bonus']+=$awarded;$customers[$uid]=true;}
                    elseif ($row['state']==='held' && $paid) $result['pending']+=$awarded;
                } catch (DomainException|JsonException|InvalidArgumentException|RuntimeException $e) {
                    if ($audience===null || $audience==='unknown') ++$result['unknown'];
                }
            }
        } finally {$q->close();}
    } while ($n===500);
    $result['unique']=count($customers);
    $result['remaining']=(int)$rule['expire_count'];$result['user_limit']=(int)$rule['can_use'];
    $result['available']=$result['remaining']===-1?-1:max(0,$result['remaining']-(int)achbotProviderRow($db,
        "SELECT COUNT(*) AS n FROM discount_redemptions WHERE discount_id=? AND state='held'",'i',[$id])['n']);
    return $result;
}
