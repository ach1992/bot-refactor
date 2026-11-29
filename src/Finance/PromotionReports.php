<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionAdministration.php';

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
    $query="SELECT r.state AS usage_state,r.userid AS redemption_uid,o.*,
        d.id AS debit_id,d.source_kind AS debit_kind,d.source_ref AS debit_ref,d.leg AS debit_leg,
        d.user_row_id AS debit_owner,d.userid AS debit_uid,d.delta_toman AS debit_delta,
        f.id AS refund_id,f.source_kind AS refund_kind,f.source_ref AS refund_ref,f.leg AS refund_leg,
        f.user_row_id AS refund_owner,f.userid AS refund_uid,f.delta_toman AS refund_delta,
        (SELECT COUNT(*) FROM payment_delivery_intents i WHERE i.service_operation_id=o.id
            AND i.user_id=o.userid AND i.server_id=o.target_server_id AND SHA2(i.sealed_payload,256)=i.payload_sha256) AS recorded,
        (SELECT COUNT(*) FROM payment_delivery_intents i WHERE i.service_operation_id=o.id
            AND i.user_id=o.userid AND i.server_id=o.target_server_id AND SHA2(i.sealed_payload,256)=i.payload_sha256
            AND i.state='acknowledged' AND i.acknowledged_at IS NOT NULL) AS acknowledged
        FROM discount_redemptions r JOIN service_operations o ON o.id=r.service_operation_id
        LEFT JOIN wallet_entries d ON d.id=o.debit_entry_id LEFT JOIN wallet_entries f ON f.id=o.refund_entry_id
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
                if ((int)$row['redemption_uid']!==(int)$row['userid'] || !hash_equals($row['quote_sha256'],hash('sha256',$row['quote_payload'])))
                    throw new DomainException('promotion_report_quote');
                $quote=json_decode($row['quote_payload'],true,512,JSON_THROW_ON_ERROR);
                $facts=achbotDiscountQuoteFacts($quote);$fact=null;
                foreach ($facts as $candidate) if ($candidate['id']===$id) $fact=$candidate;
                if ($fact===null) throw new DomainException('promotion_report_fact');
                $attribution=achbotPromotionReportAudience($quote,$fact);
                if (!achbotPromotionReportAudienceMatches($attribution,$audience)) continue;
                $included=true;
                ++$result[$row['usage_state']];
                if ($attribution===null) ++$result['audience_unknown'];
                if (!in_array($row['usage_state'],['consumed','restored'],true)) continue;
                $req=$quote['request'];$price=(int)$row['price_toman'];
                if (($req['price']??null)!==$price || !in_array($row['command_kind'],['checkout','automatic_renewal'],true) ||
                    $req['kind']!==$row['kind'] || !is_int($req['quantity']??null) || $req['quantity']<=0)
                    throw new DomainException('promotion_report_binding');
                foreach (['debit','refund'] as $leg) {
                    $ref=$row[$leg.'_entry_id'];
                    if ($ref===null) {
                        if ($leg==='debit' && $price!==0) throw new DomainException('promotion_report_debit');
                        continue;
                    }
                    if ($row[$leg.'_id']===null || $row[$leg.'_kind']!=='service_'.$leg ||
                        $row[$leg.'_ref']!==(string)$row['id'] || (int)$row[$leg.'_leg']!==0 ||
                        (int)$row[$leg.'_owner']!==(int)$row['user_row_id'] ||
                        (int)$row[$leg.'_uid']!==(int)$row['userid'])
                        throw new DomainException('promotion_report_ledger');
                }
                $refund=(int)($row['refund_delta']??0);
                if ((int)($row['debit_delta']??0)!==-$price || $refund<0 || $refund>$price)
                    throw new DomainException('promotion_report_amount');
                $count=$req['quantity'];$recorded=(int)$row['recorded'];$ack=(int)$row['acknowledged'];
                if ($recorded>$count || $ack>$recorded) throw new DomainException('promotion_report_delivery');
                $volume=(int)($fact['volume']??0)-(int)($fact['base_volume']??0);
                $days=(int)($fact['days']??0)-(int)($fact['base_days']??0);
                // Checked integer accumulation: no wrap or float approximation.
                $add=['funded'=>1,'completed'=>$row['stage']==='completed'?1:0,'recorded'=>$recorded,'acknowledged'=>$ack,
                    'base'=>$fact['base'],'saving'=>$fact['saving'],'paid'=>$price,'refunded'=>$refund,'net'=>$price-$refund,
                    'volume'=>achbotPromotionRatio($count,$volume,1,PHP_INT_MAX),
                    'days'=>achbotPromotionRatio($count,$days,1,PHP_INT_MAX),
                    'recorded_volume'=>achbotPromotionRatio($recorded,$volume,1,PHP_INT_MAX),
                    'recorded_days'=>achbotPromotionRatio($recorded,$days,1,PHP_INT_MAX)];
                foreach ($add as $k=>$v) if (!is_int($v) || $v<0 || $result[$k]>PHP_INT_MAX-$v)
                    throw new OverflowException('promotion_report_overflow');
                foreach ($add as $k=>$v) $result[$k]+=$v;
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
