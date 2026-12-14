<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/CheckoutAdmission.php';
require_once __DIR__.'/Discounts.php';
require_once __DIR__.'/PromotionAdministration.php';
require_once __DIR__.'/ServiceRewards.php';
require_once __DIR__.'/../Panel/ProviderRuntime.php';
require_once __DIR__.'/../Panel/ServiceLifecycle.php';
require_once __DIR__.'/../Services/AutomaticRenewal.php';

/** Application read contract, not a public endpoint or an admission token.
 * Caller authorizes the instance and supplies its trusted primary identity.
 * No Telegram conversation, payment draft, provider call or hold is needed. */
function achbotCommercialQuoteRequest(array $r): array {
    $route=$r['route']??null;
    if (!is_string($route)||!in_array($route,achbotPromotionRoutes(),true))
        throw new InvalidArgumentException('commercial_quote_route');
    $buy=in_array($route,['standard','custom'],true);
    $addon=in_array($route,['day','volume'],true);
    $optional=['coupon_code','payment'];
    if ($buy) array_push($optional,'plan_id','server_id','category_id','purchase_mode','quantity');
    if ($route==='custom') array_push($optional,'days','volume');
    if (!$buy) $optional[]='order_id';
    if ($addon) $optional[]='offer_id';
    achbotAudienceFields($r,['customer_id','route'],$optional);
    achbotAudienceInt($r['customer_id'],1);
    foreach (['plan_id','server_id','category_id','order_id','offer_id'] as $key)
        if (array_key_exists($key,$r)) achbotAudienceInt($r[$key],1,2147483647);
    if ($buy) {
        achbotAudienceInt($r['plan_id']??null,1,2147483647);
        $r['quantity']=achbotAudienceInt($r['quantity']??1,1,2147483647);
        $r['purchase_mode']=$r['purchase_mode']??($r['quantity']>1?'much':'none');
        if (!in_array($r['purchase_mode'],['none','one','much'],true) ||
            ($r['quantity']>1 && $r['purchase_mode']!=='much') ||
            ($route==='custom' && ($r['quantity']!==1||$r['purchase_mode']==='much')))
            throw new InvalidArgumentException('commercial_quote_purchase_mode');
        if ($route==='custom') {
            achbotAudienceInt($r['days']??null,1);
            achbotAudienceInt($r['volume']??null,1,achbotServiceVolumeMax());
        }
    } else {
        achbotAudienceInt($r['order_id']??null,1,2147483647);
        if ($addon) achbotAudienceInt($r['offer_id']??null,1,2147483647);
    }
    if (array_key_exists('coupon_code',$r) &&
        (!is_string($r['coupon_code'])||$r['coupon_code']===''||!mb_check_encoding($r['coupon_code'],'UTF-8')))
        throw new InvalidArgumentException('commercial_quote_coupon');
    if (array_key_exists('payment',$r)) {
        $p=$r['payment'];
        if (!is_array($p)||!is_string($p['method']??null)||!array_key_exists('network',$p)||
            ($p['network']!==null&&!is_string($p['network'])))
            throw new InvalidArgumentException('commercial_quote_payment');
        achbotAudienceFields($p,['method','network'],[]);
        $choice=achbotSelectedPaymentMethodFacts($p['method'],$p['network']);
        if ($choice===null||($route==='auto_renew'&&$choice['method']!=='wallet'))
            throw new InvalidArgumentException('commercial_quote_payment');
        $r['payment']=$choice;
    }
    return $r;
}
function achbotCommercialQuoteResult(string $status,string $reason,array $fields=[]): array {
    return ['status'=>$status,'reason'=>$reason]+$fields;
}
/** Internal work pages bound observation memory, not supported request
 * count. Keep input order and duplicate requests; only source reads dedupe. */
function achbotCommercialRequestPages(iterable $requests): iterable {
    $page=[];
    try {
        foreach ($requests as $request) {
            $page[]=$request;
            if (count($page)===256) {yield $page;$page=[];}
        }
    } catch (Throwable $error) {
        // Retain the already-produced prefix of a failing source iterator;
        // the caller still receives the failure, not a complete summary.
        if ($page) yield $page;
        throw $error;
    }
    if ($page) yield $page;
}
function achbotCommercialQuoteUsers(mysqli $db,array $requests): array {
    $ids=[];
    foreach ($requests as $r)
        if (is_array($r)&&is_int($r['customer_id']??null)&&$r['customer_id']>0)
            $ids[$r['customer_id']]=$r['customer_id'];
    if (!$ids) return [];
    [$where,$values]=achbotAudienceIn('userid',array_values($ids));
    // Exactly one physical owner per requested identity, including
    // imported duplicate rows. Never buffer every duplicate in PHP.
    $s=achbotProviderStatement($db,'SELECT u.id,u.userid,u.step,u.is_agent,u.discount_percent,u.wallet,
        u.phone,u.phone_verification_source,u.phone_verified_at FROM users u
        JOIN (SELECT MIN(id) AS id FROM users WHERE '.$where.' GROUP BY userid HAVING COUNT(*)=1) owner ON owner.id=u.id',
        str_repeat('i',count($values)),$values);
    $users=[];
    try {foreach ($s->get_result() as $row) $users[(int)$row['userid']]=$row;}
    finally {$s->close();}
    return $users;
}

/** Resolve the actual current local offering, not caller-supplied prices.
 * Provider-dependent add-on conditions deliberately stay conditional.
 * Native local selection proves the price when scope precedence is
 * decisive; otherwise the selected offer is a conditional candidate. */
function achbotCommercialQuoteBase(mysqli $db,array $r,array $u,array $states,int $primary,int $now,array &$planMemo,int $subjectClock): array {
    $uid=$r['customer_id'];$route=$r['route'];
    $buy=in_array($route,['standard','custom'],true);$automatic=$route==='auto_renew';
    $kind=match($route){'standard','custom'=>'BUY','renew','auto_renew'=>'RENEW','day'=>'ADD_TIME','volume'=>'ADD_VOLUME'};
    if ($u['step']==='banned') throw new DomainException('checkout_owner_unavailable');
    $conditional=[];$quantity=$r['quantity']??1;$order=null;$offer=null;$catalogue=null;$scopeSelection=null;
    if ($buy) {
        $mode=$r['purchase_mode'];
        if (!achbotCustomerSaleAllowed($states,$uid,$primary)||!achbotPurchaseModeAllowed($u,$states,$mode))
            throw new DomainException('checkout_sales_disabled');
        if ($route==='custom'&&!achbotCustomPurchaseEnabled($states,$mode))
            throw new DomainException('checkout_custom_unavailable');
        $selector=[$r['plan_id'],$r['server_id']??null,$r['category_id']??null];
        $key=achbotServiceJson($selector);
        if (!array_key_exists($key,$planMemo)) {
            try {
                $planMemo[$key]=achbotAvailablePlans($db,$selector[1],$selector[2],'standard',$selector[0],true)[0]??null;
            } catch (RuntimeException $error) {
                // Unresolved identity is stable inside this read-only page,
                // just like an observed plan or a known negative selector.
                // Never cache a source storage failure as a quote outcome.
                if ($error instanceof AchbotProviderStorageException) throw $error;
                $planMemo[$key]=$error;
            }
        }
        $plan=$planMemo[$key];
        if ($plan instanceof RuntimeException) throw $plan;
        if ($plan===null) throw new DomainException('service_plan_unavailable');
        if ((int)$plan['capacity']<$quantity) throw new DomainException('checkout_view_target_unavailable');
        $pid=(int)$plan['id'];$sid=(int)$plan['server_id'];
        $catalogue=(int)$plan['price'];
        if ($route==='standard') {
            $price=achbotStandardPurchasePrice($u,$states,$pid,$sid,$catalogue,$quantity,$uid,$primary);
            $days=achbotPlanUnit($plan,'days',false,$now);$volume=achbotPlanUnit($plan,'volume',false,$now);
        } else {
            $days=$r['days'];$volume=$r['volume'];
            $price=achbotCustomPurchasePrice($u,$states,$pid,$sid,$volume,$days);
        }
    } else {
        $order=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=?','i',[$r['order_id']]);
        if ($order===null||(int)$order['userid']!==$uid||(int)$order['status']!==1)
            throw new DomainException('checkout_order_changed');
        if ($automatic&&!achbotServiceAutoRenewOrderEligible($order,$uid))
            throw new DomainException('service_auto_ineligible');
        $plan=achbotManagedServicePlan($db,$order,$kind,$states,false,$automatic,true);
        if ($plan===null) throw new DomainException('checkout_managed_service_unavailable');
        $pid=(int)$order['fileid'];$sid=(int)$order['server_id'];
        if (!achbotSupportsOrder($db,(int)$order['id'],$pid,$uid,false,true))
            throw new RuntimeException('checkout_order_identity_unavailable');
        if ($kind==='RENEW') {
            $catalogue=(int)$plan['price'];$days=achbotPlanUnit($plan,'days',false,$now);
            $volume=achbotPlanUnit($plan,'volume',true,$now);
        } else {
            $scopeSelection=achbotAddonLocalSelection($db,$route,$sid,$r['offer_id'],$now);
            if ($scopeSelection===null) throw new DomainException('checkout_addon_changed');
            $offer=$scopeSelection['row'];$selected=$scopeSelection['offer'];
            $units=$selected['volume'];$catalogue=$selected['price'];
            $days=$route==='day'?$units:0;$volume=$route==='volume'?$units:0;
            $conditional[]='addon_current_native_entitlement_unobserved';
            if ($scopeSelection['scope_conditional']) $conditional[]='addon_current_native_scope_unobserved';
        }
        $price=achbotExistingServicePrice($u,$states,$order,$catalogue);
        if ($automatic) {
            if (achbotAutoRenewThresholds($states)===null)
                throw new DomainException('service_auto_threshold_invalid');
            $conditional[]='automatic_renewal_cycle_and_threshold_unobserved';
        }
    }
    $agency=achbotAgencyQuotePolicy($u,$states,$pid,$sid);
    if ($agency['active']&&$agency['percent']===null)
        throw new RuntimeException('commercial_agency_policy_unavailable');
    if ($price===null||$price<0||$price>2147483647||$days===null||$volume===null)
        throw new DomainException('commercial_quote_amount_or_units_invalid');
    $q=['kind'=>$kind,'variant'=>$buy?$route:'managed','price'=>$price,'server_id'=>$sid,'plan_id'=>$pid,
        'order_id'=>$order===null?0:(int)$order['id'],'quantity'=>$quantity,'days'=>$days,'volume'=>$volume];
    if ($order!==null) $q['_subject']=achbotServiceSubjectLocalContext($order,$subjectClock);
    if (!achbotQuoteUnitValid($q,$days,'days',$now)||!achbotQuoteUnitValid($q,$volume,'volume',$now)||
        ($buy&&($days===0||$volume===0))||($kind==='RENEW'&&$days===0))
        throw new DomainException('checkout_units_invalid');
    $type=match($kind){'BUY'=>'BUY_SUB','RENEW'=>'RENEW_ACCOUNT','ADD_TIME'=>'INCREASE_DAY_'.$q['order_id'].'_'.$r['offer_id'],
        'ADD_VOLUME'=>'INCREASE_VOLUME_'.$q['order_id'].'_'.$r['offer_id']};
    return ['quote'=>$q,'plan'=>$plan,'type'=>$type,'agency'=>$agency,'catalogue_unit_price_toman'=>$catalogue,
        'conditional'=>$conditional,'offer'=>$offer===null?null:['id'=>(int)$offer['id'],'revision'=>achbotAddonOfferRevision($route,$offer),
            'scope_revision'=>$scopeSelection['scope_revision'],
            'scope_qualification'=>$scopeSelection['scope_conditional']?'conditional':'known_under_stated_terms']];
}

/** Only public commercial terms and opaque revision locators leave the
 * trusted source adapter; never a payment hash, code, panel or account pin. */
function achbotCommercialRuleProjection(mysqli $db,array $rule,array $fact,bool $prospective,array $q,int $now): array {
    $terms=$fact['terms'];
    // Legacy coupons use their private code as a fallback title. That
    // derived label must not escape through the otherwise safe projection.
    if ($terms['mode']==='coupon'&&(($rule['title']??null)===null||
        strcasecmp($terms['title'],$terms['code'])===0)) $terms['title']='';
    unset($terms['code']);
    $capped=[];
    $effects=achbotPromotionEffects($terms,$terms['config'],$fact['pattern']??null);
    $money=$effects['price']??null;
    if ($terms['mode']==='reward') {
        $perItem=($terms['config']['reward_delivery']??null)==='per_item';
        if (($money['cap']??0)>0) {
            try {
                if (achbotServiceRewardAmount($q,array_replace($money,['cap'=>0]),$perItem,$q['quantity'])>$fact['reward'])
                    $capped[]='reward';
            } catch (DomainException $e) {
                if ($e->getMessage()!=='wallet_promotion_amount_out_of_range') throw $e;
                $capped[]='reward';
            }
        }
    } elseif (($money['cap']??0)>0&&achbotPromotionPriceSaving($fact['base'],$money['type'],$money['amount'],$terms['min'],0)>$fact['saving'])
        $capped[]='price';
    foreach (['days','volume'] as $field) {
        $effect=$effects[$field]??null;
        if (($effect['cap']??0)<=0) continue;
        $base=achbotUnitNative($fact['base_'.$field],$field);
        $max=$field==='days'?achbotUnitDurationLimit($now):achbotQuoteVolumeLimit($q);
        $scale=achbotUnitScale($field);
        $effect['cap']=0;
        try {
            $grant=achbotPromotionUnitBonus($base,$effect,$max,$scale,
                ($field==='days'&&$q['kind']==='ADD_VOLUME')||($field==='volume'&&$q['kind']==='ADD_TIME'));
            if ($grant>intdiv(achbotUnitNative($fact[$field],$field)-$base,$scale)) $capped[]=$field;
        } catch (DomainException $e) {
            // With identical inputs the accepted capped grant is representable.
            if ($e->getMessage()!=='promotion_unit_overflow') throw $e;
            $capped[]=$field;
        }
    }
    $remaining=(int)$rule['expire_count'];
    $held=$fact['observed_held']??(isset($rule['id'])?achbotDiscountHeldLocked($db,(int)$rule['id'],false):0);
    return ['rule_id'=>isset($rule['id'])?(int)$rule['id']:null,'prospective'=>$prospective,
        'revision'=>$prospective?null:achbotPromotionRuleRevision($rule),
        'terms'=>$terms,'saving_toman'=>$fact['saving'],'capped_fields'=>$capped,
        'group_revisions'=>array_map(static fn($s)=>['id'=>$s['id'],'revision'=>$s['revision']],$fact['segments']),
        'capacity'=>['remaining'=>$remaining,'held'=>$held,'available'=>$remaining===-1?-1:max(0,$remaining-$held),
            'per_user_limit'=>(int)$rule['can_use']]]+
        (isset($fact['pattern'])?['pattern'=>$fact['pattern']]:[])+
        ($terms['mode']==='reward'?['maximum_reward_toman'=>$fact['reward'],
            'net_debit_basis_toman'=>$fact['base'],'delivery'=>$perItem?'per_item':'full_operation',
            'credit_status'=>'not_earned']:[]);
}

/** Native authoring's validation row is the hypothetical policy model.
 * A new rule never obtains a fake persistent ID or fabricated usage. */
function achbotCommercialScenario(mysqli $db,array $scenario,int $now): array {
    achbotAudienceFields($scenario,['mode','terms'],['rule_id','expected_revision','prospective_group','evaluation_at']);
    $mode=$scenario['mode'];$terms=$scenario['terms'];$id=$scenario['rule_id']??null;$current=null;
    if (!in_array($mode,['campaign','coupon','reward'],true)||!is_array($terms))
        throw new InvalidArgumentException('commercial_scenario_mode');
    $at=achbotAudienceInt($scenario['evaluation_at']??$now,$now);
    if ($id!==null) {
        achbotAudienceInt($id,1,2147483647);
        $current=achbotPromotionAdminRule($db,$id,$mode);
        if (!$current||$current['archived_at']!==null||$current['ended_at']!==null)
            throw new DomainException('promotion_editor_stale');
        if (isset($scenario['expected_revision'])&&(!is_string($scenario['expected_revision'])||
            !hash_equals(achbotPromotionRuleRevision($current),$scenario['expected_revision'])))
            throw new DomainException('promotion_editor_stale');
    } elseif (array_key_exists('expected_revision',$scenario)) throw new InvalidArgumentException('commercial_scenario_revision');
    $fields=['title','config','type','amount','min','cap','start','end','priority','remaining','limit'];
    if ($id===null&&$mode==='coupon') $fields[]='code';
    if ($id===null) $fields[]='relative_duration';
    achbotAudienceFields($terms,[],$fields);
    if (isset($terms['relative_duration'],$terms['end'])) throw new InvalidArgumentException('promotion_schedule');
    $draft=array_replace(achbotPromotionAdminDraft($current,$mode,$now),$terms);
    $draft['remaining_changed']=array_key_exists('remaining',$terms);
    $draft['schedule_changed']=array_key_exists('start',$terms)||array_key_exists('end',$terms)||array_key_exists('relative_duration',$terms);
    if (array_key_exists('prospective_group',$scenario)&&!is_array($scenario['prospective_group']))
        throw new InvalidArgumentException('commercial_scenario_group');
    return achbotCommercialScenarioDraft($db,$draft,$current,$at,$scenario['prospective_group']??null,array_key_exists('prospective_group',$scenario));
}

/** Same validation and quota owner for the native working draft and trusted
 * scenario contract. Preserve original_remaining and schedule_changed,
 * rather than reconstructing those from displayed field values. */
function achbotCommercialScenarioDraft(mysqli $db,array $draft,?array $current,int $at,?array $group=null,bool $hasGroup=false): array {
    $mode=$draft['mode'];$id=$draft['id'];
    // Use activation-relative schedule at the hypothetical instant, not
    // editor creation time. Other current facts remain observed today.
    $row=achbotPromotionAdminValidationRow($draft,$current,$at);
    if ($current!==null) {
        $row['id']=$id;$row['expire_count']=achbotPromotionAdminRemainingValue($db,$current,$draft,false);
        if ($mode!=='coupon') $row['expire_date']=$current['expire_date'];
        $row['used_by']=$current['used_by'];
    }
    $row['is_active']=1;
    $terms=achbotPromotionTerms($row,$at);
    if ($terms===null) throw new DomainException('promotion_policy_invalid');
    achbotPromotionAdminTargets($db,$terms['config'],false);
    $policy=achbotPromotionAudienceDefinition($db,$row,$terms['config'],$at);
    if ($policy===null) throw new DomainException('promotion_group_unavailable');
    $groupRevisions=[];
    if ($hasGroup) {
        if (!is_array($group)) throw new InvalidArgumentException('commercial_scenario_group');
        achbotAudienceValidate($group,$at);
        $graph=achbotAudienceResolveReferences($db,$group,$at);
        $group=$graph['definition'];$groupRevisions=$graph['dependencies'];
    }
    $namedRevisions=array_map(static fn($s)=>['id'=>$s['id'],'revision'=>$s['revision']],$policy['segments']);
    // Creation needs an unused code. Editing keeps the original code
    // exactly as Native authoring does; Checkout's ambiguity decision
    // still applies when that code is entered.
    if ($mode==='coupon'&&$id===null&&achbotDiscountCodeConflict($db,$row['hash_id']))
        throw new DomainException('discount_code_exists');
    return ['rule'=>$row,'group'=>$group,'at'=>$at,'mode'=>$mode,'id'=>$id,'group_revisions'=>$groupRevisions,
        'revision'=>hash('sha256',achbotServiceJson([$draft,$group,$at,$namedRevisions,$groupRevisions]))];
}
function achbotCommercialPaymentProjection(mysqli $db,array $u,string $type,int $price,array $states,int $now,?array $configuration,array &$paymentMemo): array {
    $needed=[];$evidence=[];
    $options=achbotCheckoutPaymentOptions($db,(int)$u['userid'],$type,$price,$now,false,$needed,$states,$configuration,$evidence,$u,$paymentMemo);
    return ['methods'=>array_keys($options),'networks'=>$options,'phone_needed'=>$needed,'evidence'=>$evidence,
        'availability'=>$price===0?'not_required':($options?'available':
            (in_array('DEFERRED',array_column($evidence,'status'),true)?'unknown':'unavailable'))];
}

/** Method-specific read-only projection. A zero-price service uses the
 * native non-monetary confirmation, not a fabricated external receipt. */
function achbotCommercialSelectedPaymentAvailability(array $projection,array $selected,int $price): string {
    $method=$selected['method'];$network=$selected['network'];
    if ($price===0) return $method==='wallet'?'not_required':'unavailable';
    if (isset($projection['networks'][$method])&&($network===null||in_array($network,$projection['networks'][$method],true))) return 'available';
    return ($projection['evidence'][$method]['status']??null)==='DEFERRED'?'unknown':'unavailable';
}

/** Totals can exceed PHP's native integer although each checkout unit is
 * valid. Decimal output remains exact without new runtime dependencies. */
function achbotCommercialUnitTotal(int $value,int $quantity): string {
    $digits=(string)$value;$out='';$carry=0;
    for ($i=strlen($digits)-1;$i>=0;--$i) {
        $n=(int)$digits[$i]*$quantity+$carry;
        $out=($n%10).$out;$carry=intdiv($n,10);
    }
    return ($carry?(string)$carry:'').$out;
}

/** Group only explicitly requested code/owner pairs in this work page.
 * Do not enumerate the coupon catalogue or memoize arbitrary client input
 * for the lifetime of the stream. Exact strings retain SQL collation as
 * the sole authority for code identity. */
function achbotCommercialCouponCohorts(array $page,array $users): array {
    $cohorts=[];
    foreach ($page as $raw) {
        if (!is_array($raw)||!is_string($raw['coupon_code']??null)||
            !is_int($uid=$raw['customer_id']??null)||!isset($users[$uid])) continue;
        $key='code:'.$raw['coupon_code'];
        $row=(int)$users[$uid]['id'];
        $cohorts[$key]['uids'][$uid]=$uid;$cohorts[$key]['rows'][$row]=$row;
    }
    foreach ($cohorts as &$cohort) {
        $cohort['uids']=array_values($cohort['uids']);$cohort['rows']=array_values($cohort['rows']);
        $cohort['matches']=[];$cohort['capacities']=[];
    }
    unset($cohort);
    return $cohorts;
}
function achbotCommercialCouponObservation(mysqli $db,string $code,?array $scenario,array &$memo): array {
    $key='code:'.$code;
    if (!array_key_exists($key,$memo)) $memo[$key]=['rule'=>achbotDiscountResolveCode($db,$code,false)];
    $rule=$memo[$key]['rule'];$requested=false;
    // Let SQL collation resolve actual and hypothetical code equivalence.
    // An ambiguous existing code must not acquire a virtual winner.
    if ($scenario!==null&&$scenario['mode']==='coupon') {
        if (!array_key_exists('scenario_match',$memo[$key])) {
            $match=achbotProviderRow($db,'SELECT CAST(? AS CHAR CHARACTER SET utf8mb4) COLLATE utf8mb4_unicode_ci =
                CAST(? AS CHAR CHARACTER SET utf8mb4) COLLATE utf8mb4_unicode_ci AS matched','ss',[$code,$scenario['rule']['hash_id']]);
            $memo[$key]['scenario_match']=(int)$match['matched']===1;
        }
        $requested=$memo[$key]['scenario_match'];
        if ($requested&&($scenario['id']===null||($rule!==null&&(int)$rule['id']===$scenario['id']))) $rule=$scenario['rule'];
    }
    return ['rule'=>$rule,'requested'=>$requested,'key'=>$key];
}

/** Compare existing and virtual candidates using the same Native policy.
 * A newly allocated ID is not guessed; equal-priority placement after
 * existing IDs is explicitly a scenario assumption, never a current fact. */
/** Cashback is a second, independent stage on the final candidate debit
 * and original purchased units. Transient price facts are never converted
 * into admission tokens. Unknown reward eligibility cannot change price. */
function achbotCommercialRewardSelection(mysqli $db,array $r,array $u,array $base,array $original,array $q,
    ?array $campaign,?array $coupon,array $rules,int $now,array &$ruleMemo,?array $scenario,bool $uncertainPrice): array {
    $uid=$r['customer_id'];$automatic=$r['route']==='auto_renew';
    $payment=$automatic?achbotSelectedPaymentMethodFacts('wallet',null):($r['payment']??null);
    $rewardBase=array_replace($original,['price'=>$q['price']]);
    if ($payment!==null) $rewardBase['_payment']=$payment;
    $facts=array_values(array_filter([$campaign,$coupon]));
    $isScenario=static fn(array $rule):bool=>$scenario!==null&&$scenario['mode']==='reward'&&
        ($scenario['id']===null?!isset($rule['id']):isset($rule['id'])&&(int)$rule['id']===$scenario['id']);
    $evaluate=static function(array $rule,?string &$reason,bool &$unknown,?array &$progress=null)use($db,$uid,$u,$rewardBase,$base,$now,$automatic,
        &$ruleMemo,$scenario,$isScenario,$facts,$campaign,$coupon,$original,$payment):?array {
        $terms=achbotPromotionTerms($rule,$now);
        if ($terms!==null&&!achbotServiceRewardStackAllowed($rewardBase,$terms,$facts)) {
            $reason='reward_stacking_not_allowed';return null;
        }
        $attribution=null;
        $fact=achbotPromotionEvaluate($db,$rule,$uid,$rewardBase,$base['plan'],$now,$automatic,false,(int)$u['id'],
            $reason,$unknown,$attribution,false,$isScenario($rule)?$scenario['group']:null,$ruleMemo,$progress);
        if ($fact!==null&&!$automatic&&$payment!==null&&!achbotServicePaymentOfferUsable(
            achbotServicePaymentOfferFields($campaign,$coupon)+['reward'=>$fact],$original['price'],$payment)) {
            $progress=[];$reason='discount_not_for_service';return null;
        }
        return $fact;
    };
    $reward=null;$progress=null;$considered=[];$reasons=[];$outcome=null;$scenarioSeen=false;$relevant=false;
    foreach ($rules as $rule) {
        $terms=achbotPromotionTerms($rule,$now);
        if ($terms!==null&&in_array($r['route'],$terms['config']['routes'],true)&&
            achbotPromotionTargetAllowed($rule,$rewardBase,$base['plan'],$terms['config'])) $relevant=true;
        $virtual=$isScenario($rule);$reason=null;$unknown=false;
        $candidateProgress=[];$fact=$evaluate($rule,$reason,$unknown,$candidateProgress);
        if (!$reasons&&$candidateProgress&&$progress===null) $progress=$candidateProgress;

        $status=$fact!==null?($reasons?'conditional_candidate':'applied'):($unknown?'unknown':'not_applied');
        $considered[]=['rule_id'=>isset($rule['id'])?(int)$rule['id']:null,'prospective'=>$virtual,
            'status'=>$status,'reason'=>$fact!==null?'eligible':$reason];
        if ($virtual) {
            $scenarioSeen=true;
            $outcome=['status'=>$fact!==null?($reasons?'unknown':'applied'):($unknown?'unknown':'ineligible'),
                'eligible'=>$fact!==null?true:($unknown?null:false),'reason'=>$fact!==null?'eligible':$reason,'capped_fields'=>[]];
        }
        if ($unknown) $reasons[]=$reason;
        if ($fact!==null) {
            $reward=achbotCommercialRuleProjection($db,$rule,$fact,$virtual,$rewardBase,$now);
            $progress=$candidateProgress?:null;
            if ($virtual) $outcome['capped_fields']=$reward['capped_fields'];
            break;
        }
    }
    if ($scenario!==null&&$scenario['mode']==='reward'&&!$scenarioSeen) {
        $reason=null;$unknown=false;$rule=$scenario['rule'];$fact=$evaluate($rule,$reason,$unknown);
        $outcome=['status'=>$fact!==null?'displaced':($unknown?'unknown':'ineligible'),
            'eligible'=>$fact!==null?true:($unknown?null:false),'reason'=>$fact!==null?'higher_priority_reward':$reason,'capped_fields'=>[]];
        if ($fact!==null) $outcome['capped_fields']=achbotCommercialRuleProjection($db,$rule,$fact,true,$rewardBase,$now)['capped_fields'];
    }
    if ($uncertainPrice&&$relevant) $reasons[]='reward_net_debit_conditional';
    if ($reasons&&$reward!==null) $reward['application_status']='conditional_candidate';
    if ($uncertainPrice&&$outcome!==null&&$outcome['status']!=='unknown') {
        $outcome['status']='unknown';$outcome['eligible']=null;$outcome['reason']='reward_net_debit_conditional';
    }
    return ['reward'=>$reward,'progress'=>$reasons?null:$progress,'qualification'=>$reasons?'conditional':($reward===null?'none':'known_under_stated_terms'),
        'considered'=>$considered,'reasons'=>array_values(array_unique($reasons)),'outcome'=>$outcome];
}
function achbotCommercialQuoteTerms(mysqli $db,array $r,array $u,array $base,array $rules,array $rewards,
    int $now,callable $payment,array &$ruleMemo,array &$codeMemo,?array $scenario=null): array {
    $q=$base['quote'];$uid=$r['customer_id'];$automatic=$r['route']==='auto_renew';
    $selected=$r['payment']??null;
    if ($selected!==null) $q['_payment']=$selected;
    $conditional=$base['conditional'];$campaign=null;$coupon=null;$campaignProjection=null;$couponProjection=null;$considered=[];
    $outcome=$scenario===null?null:['status'=>'not_requested','eligible'=>null,'reason'=>'coupon_not_explicitly_entered','capped_fields'=>[]];
    $scenarioSeen=false;$higherUnknown=false;
    $isScenario=static fn(array $rule):bool=>$scenario!==null&&
        ($scenario['id']===null?!isset($rule['id']):isset($rule['id'])&&(int)$rule['id']===$scenario['id']);
    foreach ($rules as $rule) {
        $virtual=$isScenario($rule);$reason=null;$unknown=false;$attribution=null;
        $fact=achbotPromotionEvaluate($db,$rule,$uid,$q,$base['plan'],$now,$automatic,false,(int)$u['id'],
            $reason,$unknown,$attribution,false,$virtual?$scenario['group']:null,$ruleMemo);
        if ($fact!==null&&!$automatic&&$selected!==null&&!achbotServicePaymentOfferUsable(achbotServicePaymentOfferFields($fact),$q['price'],$selected)) {
            $fact=null;$reason='discount_not_for_service';
        }
        $status=$fact!==null?($higherUnknown?'conditional_candidate':'applied'):($unknown?'unknown':'not_applied');
        $considered[]=['rule_id'=>isset($rule['id'])?(int)$rule['id']:null,'prospective'=>$virtual,
            'status'=>$status,'reason'=>$fact!==null?'eligible':$reason];
        if ($virtual) {
            $scenarioSeen=true;
            $outcome=['status'=>$fact!==null?($higherUnknown?'unknown':'applied'):($unknown?'unknown':'ineligible'),
                'eligible'=>$fact!==null?true:($unknown?null:false),'reason'=>$fact!==null?'eligible':$reason,'capped_fields'=>[]];
        }
        if ($unknown) {$conditional[]=$reason;$higherUnknown=true;}
        if ($fact!==null) {
            $campaign=$fact;$campaignProjection=achbotCommercialRuleProjection($db,$rule,$fact,$virtual,$q,$now);
            if ($higherUnknown) $campaignProjection['application_status']='conditional_candidate';
            if ($virtual) $outcome['capped_fields']=$campaignProjection['capped_fields'];
            break;
        }
    }
    if ($scenario!==null&&$scenario['mode']==='campaign'&&!$scenarioSeen) {
        // The winner stops Checkout's selection. Explain the proposal without
        // changing the winner or making its lower-priority evidence price-critical.
        $reason=null;$unknown=false;$attribution=null;$rule=$scenario['rule'];
        $fact=achbotPromotionEvaluate($db,$rule,$uid,$q,$base['plan'],$now,$automatic,false,(int)$u['id'],
            $reason,$unknown,$attribution,false,$scenario['group'],$ruleMemo);
        if ($fact!==null&&!$automatic&&$selected!==null&&!achbotServicePaymentOfferUsable(achbotServicePaymentOfferFields($fact),$q['price'],$selected)) {
            $fact=null;$reason='discount_not_for_service';
        }
        $outcome=['status'=>$fact!==null?'displaced':($unknown?'unknown':'ineligible'),
            'eligible'=>$fact!==null?true:($unknown?null:false),'reason'=>$fact!==null?'higher_priority_campaign':$reason,'capped_fields'=>[]];
        if ($fact!==null) $outcome['capped_fields']=achbotCommercialRuleProjection($db,$rule,$fact,true,$q,$now)['capped_fields'];
    }
    $original=$q;
    if ($campaign!==null) $q['price']-=$campaign['saving'];
    $couponReason=null;$couponUnknown=false;
    if (isset($r['coupon_code'])) {
        $observation=achbotCommercialCouponObservation($db,$r['coupon_code'],$scenario,$codeMemo);
        $rule=$observation['rule'];$requestedScenario=$observation['requested'];
        $virtual=$rule!==null&&$isScenario($rule);
        if ($automatic) $couponReason='coupon_not_supported_for_auto_renew';
        elseif (!achbotDiscountCodeAvailable($rule,$now)) $couponReason='discount_not_found';
        elseif (achbotDiscountCouponTerms($rule,$campaign,$now,$couponReason)!==null) {
            $virtual=$isScenario($rule);$attribution=null;
            $cohort=&$ruleMemo['coupons'][$observation['key']];
            // Use the already-owned batch path for a shared coupon; do
            // not scan unrelated owners for a unique code.
            $couponMemo=null;
            if (count($cohort['uids'])>1) $couponMemo=&$cohort;
            $fact=achbotPromotionEvaluate($db,$rule,$uid,$q,$base['plan'],$now,false,false,(int)$u['id'],
                $couponReason,$couponUnknown,$attribution,false,$virtual?$scenario['group']:null,$couponMemo);
            if ($fact!==null&&$selected!==null&&!achbotServicePaymentOfferUsable(achbotServicePaymentOfferFields($campaign,$fact),$original['price'],$selected)) {
                $fact=null;$couponReason='discount_not_for_service';
            }
            if ($fact!==null) {
                try {
                    achbotPromotionProjectUnits($original,array_values(array_filter([$campaign,$fact])),$now);
                    $projected=$payment($q['price']-$fact['saving']);
                    $availability=$selected===null?$projected['availability']:
                        achbotCommercialSelectedPaymentAvailability($projected,$selected,$q['price']-$fact['saving']);
                    if ($availability==='unavailable') $couponReason='discount_no_monetary_method';
                    elseif ($availability==='unknown') {$couponUnknown=true;$couponReason='discount_payment_method_unknown';}
                    else {$coupon=$fact;$couponProjection=achbotCommercialRuleProjection($db,$rule,$fact,$virtual,$q,$now);$couponReason='applied';}
                } catch (DomainException|InvalidArgumentException $e) {$couponReason='discount_not_for_service';}
            }
        }
        if ($couponUnknown) $conditional[]=$couponReason;
        if ($higherUnknown&&$couponProjection!==null) $couponProjection['application_status']='conditional_candidate';
        if ($requestedScenario) {
            $outcome=['status'=>$higherUnknown||$couponUnknown?'unknown':($virtual&&$coupon!==null?'applied':'ineligible'),
                'eligible'=>$higherUnknown||$couponUnknown?null:($virtual&&$coupon!==null),'reason'=>$couponReason,
                'capped_fields'=>$couponProjection['capped_fields']??[]];
        }
    }
    if ($coupon!==null) $q['price']-=$coupon['saving'];
    $q=achbotPromotionProjectUnits($q,array_values(array_filter([$campaign,$coupon])),$now);
    $projection=$automatic?['availability'=>'wallet_only','methods'=>['wallet'],'wallet_sufficient'=>achbotServiceWalletSufficient((int)$u['wallet'],$q['price'])]:$payment($q['price']);
    if ($scenario!==null) {
        $conditional[]='prospective_policy_not_activated';
        if ($scenario['id']===null&&in_array($scenario['mode'],['campaign','reward'],true))
            $conditional[]='new_rule_after_existing_equal_priority_assumption';
    }
    // Unknown candidate eligibility and add-on scope can change price or
    // units. Auto-renew trigger alone does not change the local price.
    $uncertainPrice=(bool)array_filter($conditional,static fn($reason)=>!in_array($reason,[
        'automatic_renewal_cycle_and_threshold_unobserved','addon_current_native_entitlement_unobserved','prospective_policy_not_activated',
        'new_rule_after_existing_equal_priority_assumption','future_current_facts_assumption'],true));
    if ($uncertainPrice) {
        if ($campaignProjection!==null) $campaignProjection['application_status']='conditional_candidate';
        if ($couponProjection!==null) $couponProjection['application_status']='conditional_candidate';
        if ($outcome!==null&&$outcome['status']==='applied') {
            $outcome['status']='unknown';$outcome['reason']='commercial_quote_conditional';
        }
    }
    $reward=achbotCommercialRewardSelection($db,$r,$u,$base,$original,$q,$campaign,$coupon,$rewards,$now,$ruleMemo,$scenario,$uncertainPrice);
    if (($scenario['mode']??null)==='reward') $outcome=$reward['outcome'];
    if ($selected!==null) {
        $projection['selected']=$selected;
        $projection['selected_availability']=$automatic?'wallet_only':
            achbotCommercialSelectedPaymentAvailability($projection,$selected,$q['price']);
    }
    $projection['price_qualification']=$uncertainPrice?'conditional':'known_under_stated_terms';
    $units=[];
    foreach (['days'=>'duration_seconds','volume'=>'volume_bytes'] as $field=>$key) {
        $b=achbotUnitNative($original[$field],$field);$v=achbotUnitNative($q[$field],$field);
        $units[$key]=['purchased_per_item'=>$b,'effective_per_item'=>$v,'bonus_per_item'=>$v-$b,
            'purchased_total'=>achbotCommercialUnitTotal($b,$q['quantity']),
            'effective_total'=>achbotCommercialUnitTotal($v,$q['quantity']),
            'bonus_total'=>achbotCommercialUnitTotal($v-$b,$q['quantity'])];
    }
    $conditional=array_values(array_unique([...$conditional,...$reward['reasons']]));
    return ['status'=>$conditional?'conditional':'qualified','reason'=>$conditional[0]??'current_local_quote',
        'price_qualification'=>$uncertainPrice?'conditional':'known_under_stated_terms',
        'base_toman'=>$original['price'],'final_price_toman'=>$uncertainPrice?null:$q['price'],
        'conditional_price_toman'=>$uncertainPrice?$q['price']:null,'quantity'=>$q['quantity'],
        'catalogue_reference_price_toman'=>$base['catalogue_unit_price_toman'],'agency'=>$base['agency'],
        'plan_id'=>$q['plan_id'],'server_id'=>$q['server_id'],'category_id'=>(int)$base['plan']['catid'],
        'order_id'=>$q['order_id']?:null,'offer'=>$base['offer'],
        'plan_revision'=>hash('sha256',achbotServiceJson(array_intersect_key($base['plan'],
            array_flip(['id','catid','server_id','price','duration_seconds','volume_bytes','active','provider_group_ids'])))),
        'units'=>$units,'units_qualification'=>$uncertainPrice?'conditional':'known_under_stated_terms',
        'unlimited_volume'=>$original['kind']==='RENEW'&&$original['volume']===0,'campaign'=>$campaignProjection,'coupon'=>$couponProjection,'coupon_reason'=>$couponReason,
        'campaigns_considered'=>$considered,'reward'=>$reward['reward'],'reward_qualification'=>$reward['qualification'],
        'reward_progress'=>$reward['progress'],
        'rewards_considered'=>$reward['considered'],'reward_conditional_reasons'=>$reward['reasons'],
        'offer_outcome'=>$outcome,'payment'=>$projection,'conditional_reasons'=>$conditional,
        'admission_authorized'=>false];
}

/** Stream caller-selected requests in one consistent source snapshot.
 * Reuse settings and candidate discovery; no membership or result mirror.
 * If the caller owns a transaction, it must already be a read-only
 * consistent snapshot. The callback receives only safe result data. */
function achbotCommercialQuoteVisit(mysqli $db,int $primary,iterable $requests,callable $visit,
    ?array $scenario=null,?array $configuration=null): array {
    return achbotCommercialQuoteObserve($db,$primary,$requests,$visit,
        $scenario===null?null:static fn(int $now)=>achbotCommercialScenario($db,$scenario,$now),$configuration);
}
function achbotCommercialQuoteObserve(mysqli $db,int $primary,iterable $requests,callable $visit,
    ?callable $scenarioFactory=null,?array $configuration=null): array {
    return achbotAudienceConsistent($db,false,static function()use($db,$primary,$requests,$visit,$scenarioFactory,$configuration):array {
        $observed=time();$subjectClock=achbotServiceSubjectClock($db);$states=achbotPayUxCurrentDocument($db,'BOT_STATES',false);
        if ($states===null) throw new RuntimeException('commercial_settings_unavailable');
        achbotDiscountRequireStorage($db);
        $hypothetical=$scenarioFactory===null?null:$scenarioFactory($observed);
        $at=$hypothetical['at']??$observed;
        $rules=achbotPromotionActiveCandidates($db,$at);usort($rules,'achbotPromotionPriorityCompare');
        $rewards=achbotPromotionActiveCandidates($db,$at,'reward');usort($rewards,'achbotPromotionPriorityCompare');
        $scenarioRules=$rules;$scenarioRewards=$rewards;
        if ($hypothetical!==null&&in_array($hypothetical['mode'],['campaign','reward'],true)) {
            $id=$hypothetical['id'];
            $candidates=$hypothetical['mode']==='campaign'?$rules:$rewards;
            $candidates=array_values(array_filter($candidates,static fn($row)=>$id===null||(int)$row['id']!==$id));
            $candidates[]=$hypothetical['rule'];
            usort($candidates,static function(array $a,array $b):int {
                if (isset($a['id'],$b['id'])) return achbotPromotionPriorityCompare($a,$b);
                return ((int)$b['priority']<=>(int)$a['priority'])?: (isset($a['id'])?-1:1);
            });
            if ($hypothetical['mode']==='campaign') $scenarioRules=$candidates;
            else $scenarioRewards=$candidates;
        }
        $n=0;$counts=[];$ordinaryAudiences=[];$scenarioAudiences=[];$paymentMemo=[];$offerCounts=[];$capped=0;$unchanged=0;
        // All observations share the existing read-only snapshot. Page
        // data is discarded after use; immutable policy/hold facts survive
        // only until the visitor returns. Never reserve any allowance.
        foreach (achbotCommercialRequestPages($requests) as $page) {
            $users=achbotCommercialQuoteUsers($db,$page);$planMemo=[];
            $rows=array_map('intval',array_column($users,'id'));
            $uids=array_keys($users);
            $codeMemo=[];
            foreach (['rows'=>$rows,'uids'=>$uids,'matches'=>[],'capacities'=>[],
                'coupons'=>achbotCommercialCouponCohorts($page,$users)] as $key=>$value)
                $ordinaryAudiences[$key]=$scenarioAudiences[$key]=$value;
            foreach ($page as $raw) {
                $r=achbotCommercialQuoteRequest($raw);$uid=$r['customer_id'];
                $result=['customer_id'=>$uid,'route'=>$r['route'],'observed_at'=>$observed,'evaluated_at'=>$at];
                // Shared base availability is independent of either policy result.
                $base=null;
                try {
                    $u=$users[$uid]??null;
                    if ($u===null) throw new RuntimeException('commercial_customer_identity_unavailable');
                    $base=achbotCommercialQuoteBase($db,$r,$u,$states,$primary,$at,$planMemo,$subjectClock);
                    if ($at!==$observed) $base['conditional'][]='future_current_facts_assumption';
                    // Reuse equal price/payment projections only for this
                    // actual source owner/route/request and observation.
                    $payments=[];
                    $payment=static function(int $price) use($db,$u,$base,$states,$at,$configuration,&$paymentMemo,&$payments):array {
                        return $payments[$price]??=achbotCommercialPaymentProjection($db,$u,$base['type'],$price,$states,$at,$configuration,$paymentMemo);
                    };
                    $ordinary=achbotCommercialQuoteTerms($db,$r,$u,$base,$rules,$rewards,$at,$payment,$ordinaryAudiences,$codeMemo);
                    $result['ordinary']=$ordinary;
                } catch (DomainException $e) {
                    $result['ordinary']=achbotCommercialQuoteResult('ineligible',$e->getMessage());
                } catch (RuntimeException $e) {
                    // Do not return SQL/provider diagnostics or sensitive raw data.
                    if ($e instanceof AchbotProviderStorageException) throw $e;
                    $reason=$e->getMessage();
                    $result['ordinary']=achbotCommercialQuoteResult('unavailable',
                        preg_match('/^[a-z][a-z0-9_]+$/D',$reason)?$reason:'commercial_evidence_unavailable');
                }
                if ($hypothetical!==null) {
                    $result['scenario_revision']=$hypothetical['revision'];
                    $result['prospective_group_revisions']=$hypothetical['group_revisions'];
                    if ($base===null) $result['prospective']=$result['ordinary'];
                    else {
                        try {$result['prospective']=achbotCommercialQuoteTerms($db,$r,$u,$base,$scenarioRules,$scenarioRewards,$at,$payment,$scenarioAudiences,$codeMemo,$hypothetical);}
                        catch (DomainException $e) {$result['prospective']=achbotCommercialQuoteResult('ineligible',$e->getMessage());}
                        catch (RuntimeException $e) {
                            if ($e instanceof AchbotProviderStorageException) throw $e;
                            $result['prospective']=achbotCommercialQuoteResult('unavailable','commercial_evidence_unavailable');
                        }
                    }
                    $a=$result['ordinary']['final_price_toman']??null;$b=$result['prospective']['final_price_toman']??null;
                    $result['incremental_saving_toman']=$a===null||$b===null?null:$a-$b;
                    $maximum=static fn(array $v):?int=>match($v['reward_qualification']??null) {
                        'none'=>0,'known_under_stated_terms'=>$v['reward']['maximum_reward_toman'],default=>null
                    };
                    $aReward=$maximum($result['ordinary']);$bReward=$maximum($result['prospective']);
                    $result['incremental_maximum_reward_toman']=$aReward===null||$bReward===null?null:$bReward-$aReward;
                    $outcome=$result['prospective']['offer_outcome']??null;
                    $outcomeStatus=$outcome['status']??($result['prospective']['status']==='ineligible'?'ineligible':'unknown');
                    $offerCounts[$outcomeStatus]=($offerCounts[$outcomeStatus]??0)+1;
                    if (!empty($outcome['capped_fields'])&&$outcomeStatus==='applied') ++$capped;
                    if ($a!==null&&$b!==null&&$a===$b&&
                        $result['ordinary']['units']===$result['prospective']['units']) ++$unchanged;
                }
                $status=$result['ordinary']['status'];$counts[$status]=($counts[$status]??0)+1;
                ++$n;$visit($result);
            }
        }
        return ['observed_at'=>$observed,'evaluated_at'=>$at,'count'=>$n,'status_counts'=>$counts,
            'scenario_revision'=>$hypothetical['revision']??null,
            'prospective_group_revisions'=>$hypothetical['group_revisions']??null,'capacity_reserved'=>false,
            'scenario_counts'=>$hypothetical===null?null:['outcomes'=>$offerCounts,'applied_capped'=>$capped,
                'unchanged_price_and_units'=>$unchanged,'count_basis'=>'requests_independent_no_capacity_allocation']];
    });
}
function achbotCommercialQuoteRead(mysqli $db,int $primary,array $request,?array $scenario=null,?array $configuration=null): array {
    $result=null;
    achbotCommercialQuoteVisit($db,$primary,[$request],static function(array $row)use(&$result):void {$result=$row;},$scenario,$configuration);
    return $result;
}


/** Internal admin-only observation of the exact working draft. The
 * session and saved draft must still be valid; no new pricing model. */
function achbotCommercialWorkingQuoteRead(mysqli $db,int $actor,int $primary,array $e,array $request,?array $configuration=null): array {
    $result=null;
    achbotCommercialQuoteObserve($db,$primary,[$request],static function(array $row)use(&$result):void {$result=$row;},
        static function(int $now)use($db,$actor,$primary,$e):array {
            $d=$e['draft'];
            if (!in_array($d['mode'],['campaign','coupon','reward'],true)||!empty($d['stage_only']))
                throw new DomainException('promotion_editor_stale');
            $p=achbotCommercialPreviewFacts($db,$actor,$primary,$e,$now,false);
            if ($p['token']===null||!hash_equals($e['preview']['token']??'',$p['token'])||
                !hash_equals($e['preview']['projection']??'',$p['projection']))
                throw new DomainException('promotion_preview_stale');
            $current=$d['id']===null?null:achbotPromotionAdminRule($db,$d['id'],$d['mode']);
            return achbotCommercialScenarioDraft($db,$d,$current,$now);
        },$configuration);
    return $result;
}
