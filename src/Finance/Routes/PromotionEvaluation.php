<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../CommercialQuote.php';
require_once __DIR__.'/../../Purchase/CheckoutPresentation.php';
use AchBot\Presentation\AdminRich as Rich;

/** The evaluation form is an optional inspection of the current
 * revision-bound preview. Only conversation state is written. */
function achbotPromotionEvaluationSupported(array $e): bool {
    return empty($e['draft']['stage_only'])&&in_array($e['draft']['mode'],['campaign','coupon','reward'],true);
}
function achbotPromotionEvaluationPayments(string $route): array {
    $out=[];
    foreach (achbotCheckoutMenuMethods() as $method=>$def) {
        if ($route==='auto_renew'&&$method!=='wallet') continue;
        foreach ($def['choices'] as $choice)
            $out[]=['payment'=>['method'=>$method,'network'=>$choice['network']],'label'=>($choice['label'])()];
    }
    return $out;
}
function achbotPromotionEvaluationFields(array $r): array {
    $fields=['customer_id'=>achbotMessage('payment.promotions.evaluation_customer')];
    $route=$r['route']??null;
    if ($route===null) return $fields;
    if (in_array($route,['standard','custom'],true)) {
        $fields['plan_id']=achbotMessage('payment.promotions.evaluation_plan');
        if ($route==='standard') $fields['quantity']=achbotMessage('payment.promotions.evaluation_quantity');
        else {
            $fields['days']=achbotMessage('payment.promotions.evaluation_days');
            $fields['volume']=achbotMessage('payment.promotions.evaluation_volume');
        }
    } else {
        $fields['order_id']=achbotMessage('payment.promotions.evaluation_order');
        if (in_array($route,['day','volume'],true)) $fields['offer_id']=achbotMessage('payment.promotions.evaluation_offer');
    }
    return $fields;
}
function achbotPromotionEvaluationReady(array $r): bool {
    if (!isset($r['route'])) return false;
    foreach (achbotPromotionEvaluationFields($r) as $f=>$_) if (!isset($r[$f])) return false;
    return true;
}
function achbotPromotionEvaluationValue(array $r,string $f): string {
    return isset($r[$f])?number_format($r[$f]):achbotMessage('payment.promotions.guide_unset');
}
function achbotPromotionEvaluationStatus(string $status): string {
    return achbotMessage(match($status) {
        'qualified','applied'=>'payment.promotions.evaluation_applied',
        'conditional'=>'payment.promotions.evaluation_conditional',
        'ineligible'=>'payment.promotions.evaluation_ineligible',
        'displaced'=>'payment.promotions.evaluation_displaced',
        'not_requested'=>'payment.promotions.evaluation_not_requested',
        default=>'payment.promotions.evaluation_unknown'
    });
}
function achbotPromotionEvaluationReason(?string $reason): string {
    return achbotMessage(match($reason) {
        'discount_not_for_service'=>'payment.promotions.evaluation_service_reason',
        'discount_not_for_user'=>'payment.promotions.evaluation_customer_reason',
        'discount_min_price'=>'payment.promotions.evaluation_min_reason',
        'discount_user_limit'=>'payment.promotions.evaluation_limit_reason',
        'reward_stacking_not_allowed','discount_campaign_incompatible'=>'payment.promotions.evaluation_stack_reason',
        'coupon_not_supported_for_auto_renew'=>'payment.promotions.evaluation_auto_coupon',
        'higher_priority_reward','higher_priority_campaign'=>'payment.promotions.evaluation_displaced',
        'coupon_not_explicitly_entered'=>'payment.promotions.evaluation_not_requested',
        'eligible'=>'payment.promotions.evaluation_applied',
        'discount_not_found','service_plan_unavailable','checkout_view_target_unavailable','checkout_managed_service_unavailable',
        'checkout_order_changed','checkout_addon_changed','service_auto_ineligible','service_auto_threshold_invalid'=>'payment.promotions.evaluation_availability_reason',
        'checkout_owner_unavailable','checkout_sales_disabled','checkout_custom_unavailable','checkout_units_invalid'=>'payment.promotions.evaluation_service_reason',
        'prospective_policy_not_activated'=>'payment.promotions.evaluation_prospective_reason',
        'new_rule_after_existing_equal_priority_assumption'=>'payment.promotions.evaluation_priority_reason',
        'automatic_renewal_cycle_and_threshold_unobserved','addon_current_native_entitlement_unobserved','addon_current_native_scope_unobserved',
        'promotion_cross_addon_native_unavailable','checkout_order_identity_unavailable'=>'payment.promotions.evaluation_native_reason',
        'discount_no_monetary_method'=>'payment.promotions.evaluation_payment_unavailable',
        'discount_payment_method_unknown'=>'payment.promotions.evaluation_payment_unknown',
        'reward_net_debit_conditional'=>'payment.promotions.evaluation_net_reason',
        'promotion_commercial_condition_unknown','commercial_quote_conditional'=>'payment.promotions.evaluation_condition_unknown',
        'promotion_audience_unknown'=>'payment.promotions.evaluation_audience_unknown',
        'promotion_subject_quota_unknown','promotion_benefit_history_unknown'=>'payment.promotions.evaluation_history_unknown',
        'current_local_quote','applied'=>'payment.promotions.evaluation_applied',
        default=>'payment.promotions.evaluation_unknown'
    });
}
function achbotPromotionEvaluationMoney(?int $amount): string {
    return $amount===null?achbotMessage('payment.promotions.evaluation_unknown'):number_format($amount).achbotMessage('labels.currency_toman_suffix');
}
function achbotPromotionEvaluationFacts(array $q,string $route): array {
    $f=[[achbotMessage('admin_rich.status'),achbotPromotionEvaluationStatus($q['status'])]];
    if (isset($q['base_toman'])) {
        $f[]=[achbotMessage('payment.promotions.evaluation_base'),achbotPromotionEvaluationMoney($q['base_toman'])];
        $f[]=[achbotMessage('payment.promotions.evaluation_price'),achbotPromotionEvaluationMoney($q['final_price_toman'])];
        if ($q['conditional_price_toman']!==null)
            $f[]=[achbotMessage('payment.promotions.evaluation_conditional_price'),achbotPromotionEvaluationMoney($q['conditional_price_toman'])];
        if ($q['quantity']>1) $f[]=[achbotMessage('payment.promotions.evaluation_quantity'),number_format($q['quantity'])];
        $addon=in_array($route,['day','volume'],true);
        foreach (['days'=>'duration_seconds','volume'=>'volume_bytes'] as $field=>$key) {
            $u=$q['units'][$key]['effective_per_item'];
            $label=achbotMessage($field==='days'?
                ($addon?'payment.promotions.evaluation_added_days':'payment.promotions.evaluation_result_days'):
                ($addon?'payment.promotions.evaluation_added_volume':'payment.promotions.evaluation_result_volume'));
            $value=$field==='days'?achbotPromotionDurationLabel($u):
                (!empty($q['unlimited_volume'])?achbotMessage('operational_reports.unlimited_volume'):
                    achbotUnitLabel(achbotUnitEncode($u,$field),$field,true,true));
            if (($q['units_qualification']??null)==='conditional') $value=achbotMessage('payment.promotions.evaluation_conditional').' — '.$value;
            $f[]=[$label,$value];
        }
        if (($q['coupon_reason']??null)!==null) {
            $couponLabel=achbotPromotionEvaluationReason($q['coupon_reason']);
            if (($q['coupon']['application_status']??null)==='conditional_candidate')
                $couponLabel=achbotMessage('payment.promotions.evaluation_conditional').' — '.$couponLabel;
            $f[]=[achbotMessage('payment.promotions.evaluation_coupon_result'),$couponLabel];
        }
        $reward=$q['reward_qualification']??null;
        $f[]=[achbotMessage('payment.promotions.evaluation_reward'),achbotPromotionEvaluationMoney(match($reward){
            'none'=>0,'known_under_stated_terms'=>$q['reward']['maximum_reward_toman'],default=>null})];
        if (isset($q['reward_progress']))
            $f[]=[achbotMessage('payment.promotions.evaluation_progress'),achbotCheckoutRewardProgressText($q['reward_progress'],false)];
        $payment=$q['payment'];
        $availability=$payment['selected_availability']??$payment['availability']??null;
        if ($availability==='wallet_only')
            $availability=($q['final_price_toman']??$q['conditional_price_toman'])===0?'not_required':
                (($payment['wallet_sufficient']??false)?'available':'unavailable');
        $paymentLabel=achbotMessage(match($availability){
            'available'=>'payment.promotions.evaluation_payment_available',
            'not_required'=>'payment.promotions.evaluation_payment_free',
            'unavailable'=>'payment.promotions.evaluation_payment_unavailable',
            default=>'payment.promotions.evaluation_unknown'});
        // Availability at a hypothetical price is not guaranteed availability.
        if (($payment['price_qualification']??null)==='conditional')
            $paymentLabel=achbotMessage('payment.promotions.evaluation_conditional').' — '.$paymentLabel;
        $f[]=[achbotMessage('payment.promotions.evaluation_payment'),$paymentLabel];
        $methods=[];
        foreach (achbotCheckoutMenuMethods() as $method=>$def) {
            if (isset($payment['selected'])&&$payment['selected']['method']!==$method) continue;
            if (!isset($payment['selected'])&&!in_array($method,$payment['methods']??[],true)) continue;
            foreach ($def['choices'] as $choice) {
                $network=$choice['network'];
                if (isset($payment['selected'])&&$payment['selected']['network']!==$network) continue;
                if (!isset($payment['selected'])&&$network!==null&&!in_array($network,$payment['networks'][$method]??[],true)) continue;
                $methods[]=($choice['label'])().(!empty($payment['phone_needed'][$method])?' — '.achbotMessage('payment.promotions.evaluation_phone_needed'):'');
            }
        }
        if ($methods&&$availability!=='not_required')
            $f[]=[achbotMessage('payment.promotions.evaluation_payment_methods'),implode(achbotMessage('payment.promotions.guide_separator'),$methods)];
        if (!empty($q['conditional_reasons']))
            $f[]=[achbotMessage('payment.promotions.evaluation_reason'),implode("\n",array_unique(array_map('achbotPromotionEvaluationReason',$q['conditional_reasons'])))];
    } else $f[]=[achbotMessage('payment.promotions.evaluation_reason'),achbotPromotionEvaluationReason($q['reason']??null)];
    return $f;
}
function achbotPromotionEvaluationView(array $e,?array $result=null): array {
    $n=$e['guide'];$r=$n['request'];$screen=$n['screen'];$rows=[];
    $add=static function(string $label,string $action)use(&$rows,$e):void{$rows[]=achbotPromoGuideRow($e,$label,$action);};
    $blocks=[Rich\heading(achbotMessage('payment.promotions.evaluation_title'),1),
        Rich\paragraph(achbotMessage('payment.promotions.evaluation_help'))];
    $routes=achbotPromoGuideRoutes();$route=$r['route']??null;
    if ($screen==='eval_route') {
        foreach ($routes as $key=>$label) $add($label,'eval_route_'.$key);
        $add(achbotMessage('payment.customer_groups.back'),'eval_form');
    } elseif ($screen==='eval_payment') {
        $add(achbotMessage('payment.promotions.evaluation_payment_any'),'eval_pay_any');
        foreach (achbotPromotionEvaluationPayments($route) as $i=>$p) $add($p['label'],'eval_pay_'.$i);
        $add(achbotMessage('payment.customer_groups.back'),'eval_form');
    } elseif ($screen==='eval_purchase') {
        foreach (['none'=>'evaluation_purchase_none','one'=>'evaluation_purchase_one','much'=>'evaluation_purchase_much'] as $key=>$label)
            if ($route!=='custom'||$key!=='much') $add(achbotMessage(match($key){'none'=>'payment.promotions.evaluation_purchase_none','one'=>'payment.promotions.evaluation_purchase_one','much'=>'payment.promotions.evaluation_purchase_much'}),'eval_purchase_'.$key);
        $add(achbotMessage('payment.customer_groups.back'),'eval_form');
    } elseif ($screen==='eval_input') {
        $fields=achbotPromotionEvaluationFields($r);$f=$n['input'];
        $blocks[]=Rich\paragraph($f==='coupon_code'?achbotMessage('payment.promotions.evaluation_coupon_prompt'):
            achbotMessage('payment.promotions.evaluation_input',['field'=>$fields[$f]]));
        $add(achbotMessage('payment.customer_groups.back'),'eval_form');
    } elseif ($screen==='eval_result'&&$result!==null) {
        $blocks[]=Rich\paragraph(achbotMessage('payment.promotions.evaluation_at',['at'=>(new DateTimeImmutable('@'.$result['observed_at']))->setTimezone(new DateTimeZone('Asia/Tehran'))->format('Y-m-d H:i:s')]));
        // Keep the request identity visible next to the comparison.
        // Do not expose the private coupon code or provider identifiers.
        $context=[achbotMessage('payment.promotions.routes').': '.$routes[$route]];
        foreach (achbotPromotionEvaluationFields($r) as $field=>$label)
            $context[]=$label.': '.achbotPromotionEvaluationValue($r,$field);
        $blocks[]=Rich\paragraph(implode("\n",$context));
        foreach (['ordinary','prospective'] as $k) {
            $blocks[]=Rich\heading(achbotMessage($k==='ordinary'?'payment.promotions.evaluation_current':'payment.promotions.evaluation_proposed'));
            $blocks[]=Rich\facts(achbotPromotionEvaluationFacts($result[$k],$route),'right');
        }
        $outcome=$result['prospective']['offer_outcome']??null;
        if ($outcome!==null) {
            $blocks[]=Rich\heading(achbotMessage('payment.promotions.evaluation_outcome'));
            $blocks[]=Rich\paragraph(achbotPromotionEvaluationStatus($outcome['status']).' — '.achbotPromotionEvaluationReason($outcome['reason']));
            if (!empty($outcome['capped_fields'])) {
                $labels=array_map(static fn(string $field):string=>achbotMessage(match($field){
                    'price'=>'payment.promotions.money','days'=>'payment.promotions.days','volume'=>'payment.promotions.volume',
                    'reward'=>'payment.promotions.reward_amount'}),$outcome['capped_fields']);
                $blocks[]=Rich\paragraph(achbotMessage('payment.promotions.evaluation_capped',['fields'=>implode(achbotMessage('payment.promotions.guide_separator'),$labels)]));
            }
        }
        $add(achbotMessage('payment.promotions.evaluation_again'),'eval_form');
        $add(achbotMessage('payment.customer_groups.back'),'eval_back');
    } elseif ($screen==='eval_form') {
        $fields=achbotPromotionEvaluationFields($r);$facts=[];
        foreach ($fields as $f=>$label) {
            $facts[]=[$label,achbotPromotionEvaluationValue($r,$f)];
            $add($label,'eval_input_'.$f);
        }
        $facts[]=[achbotMessage('payment.promotions.routes'),$route===null?achbotMessage('payment.promotions.guide_unset'):$routes[$route]];
        $add(achbotMessage('payment.promotions.routes'),'eval_routes');
        if (in_array($route,['standard','custom'],true)) {
            $purchase=($r['purchase_mode']??'none');
            $facts[]=[achbotMessage('payment.promotions.evaluation_purchase'),achbotMessage(match($purchase){
                'one'=>'payment.promotions.evaluation_purchase_one','much'=>'payment.promotions.evaluation_purchase_much',default=>'payment.promotions.evaluation_purchase_none'})];
            $add(achbotMessage('payment.promotions.evaluation_purchase'),'eval_purchase');
        }
        if ($route!==null) {
            $payment=achbotMessage('payment.promotions.evaluation_payment_any');
            foreach (achbotPromotionEvaluationPayments($route) as $choice)
                if (($r['payment']??null)===$choice['payment']) $payment=$choice['label'];
            $facts[]=[achbotMessage('payment.promotions.evaluation_payment'),$payment];
            $add(achbotMessage('payment.promotions.evaluation_payment'),'eval_payment');
        }
        if ($e['draft']['mode']!=='coupon') {
            $facts[]=[achbotMessage('payment.promotions.evaluation_coupon'),achbotMessage(isset($r['coupon_code'])?'payment.promotions.guide_on':'payment.promotions.guide_unset')];
            $add(achbotMessage('payment.promotions.evaluation_coupon'),'eval_input_coupon_code');
        }
        $blocks[]=Rich\facts($facts,'right');
        if (achbotPromotionEvaluationReady($r)) $add(achbotMessage('payment.promotions.evaluation_run'),'eval_run');
        $add(achbotMessage('payment.customer_groups.back'),'eval_back');
    } else throw new DomainException('promotion_editor_stale');
    return [Rich\document($blocks),achbotPromotionKeyboard($rows)];
}
function achbotPromotionEvaluationRoute(array $cached,array $e,bool $callback,string $action,string $input,int $now): bool {
    global $connection,$from_id,$admin;
    $screen=$e['guide']['screen'];$result=null;
    if ($screen==='preview'&&$callback&&$action==='eval_open') {
        if (!achbotPromotionEvaluationSupported($e)||!isset($e['preview']['token'])) throw new DomainException('promotion_editor_stale');
        $e['guide']=['screen'=>'eval_form','request'=>[]];
    } elseif (!str_starts_with($screen,'eval_')) return false;
    else {
        $n=$e['guide'];$r=$n['request'];
        if ($callback&&$action==='eval_back') {
            $e['guide']=['screen'=>'preview'];$e['field']=null;$e['token']=bin2hex(random_bytes(8));
            // Returning is navigation, not approval. A changed target or
            // validation failure must not trap the actor inside evaluation.
            // Storage/authorization failures still propagate.
            try {$p=achbotCommercialPreviewSnapshot($connection,(int)$from_id,(int)$admin,$e,$now,false);}
            catch (DomainException|InvalidArgumentException $error) {
                if (in_array($error->getMessage(),['promotion_admin_unauthorized','promotion_draft_actor'],true)) throw $error;
                $p=null;
            }
            if ($p===null||!hash_equals($e['preview']['projection'],$p['projection'])||!hash_equals($e['preview']['token'],$p['token']??'')) {
                unset($e['preview']);
                if (!empty($e['resume'])) {
                    // Resume is a saved-rule approval, not an edit session.
                    achbotCommercialExit($cached,$e,false,$now);
                } else {
                    $e['guide']=['screen'=>'home'];
                    achbotCommercialShow($cached,$e,true,$now);
                }
                alert(achbotMessage('payment.promotions.error_stale'),true);return true;
            }
            achbotGroupRouteTransition($cached,$e);achbotPromotionEmit(achbotCommercialPreviewView($e,$p),true);return true;
        }
        if (!$callback&&$screen==='eval_input') {
            $f=$n['input'];$v=trim($input);
            if ($f==='coupon_code') {
                if ($v==='-') unset($r[$f]);
                elseif (mb_check_encoding($v,'UTF-8')&&$v!=='') $r[$f]=$v;
                else throw new InvalidArgumentException('commercial_quote_coupon');
            } else $r[$f]=achbotPromotionInputInt(achbotPromoGuideDigits($v),1);
            if ($f==='quantity'&&$r[$f]>1) $r['purchase_mode']='much';
            $n['screen']='eval_form';
        } elseif ($callback) {
            if ($action==='eval_form') $n['screen']='eval_form';
            elseif ($screen==='eval_form'&&$action==='eval_routes') $n['screen']='eval_route';
            elseif ($screen==='eval_form'&&$action==='eval_purchase'&&in_array($r['route']??null,['standard','custom'],true)) $n['screen']='eval_purchase';
            elseif ($screen==='eval_form'&&$action==='eval_payment'&&isset($r['route'])) $n['screen']='eval_payment';
            elseif ($screen==='eval_route'&&str_starts_with($action,'eval_route_')&&isset(achbotPromoGuideRoutes()[$route=substr($action,11)])) {
                $r=array_intersect_key($r,array_flip(['customer_id','coupon_code']))+['route'=>$route];
                if ($route==='standard') $r['quantity']=1;
                if ($route==='custom') $r['quantity']=1;
                $n['screen']='eval_form';
            } elseif ($screen==='eval_purchase'&&preg_match('/^eval_purchase_(none|one|much)$/D',$action,$m)) {
                if ($r['route']==='custom'&&$m[1]==='much') throw new DomainException('promotion_editor_stale');
                $r['purchase_mode']=$m[1];if ($m[1]!=='much') $r['quantity']=1;$n['screen']='eval_form';
            } elseif ($screen==='eval_payment'&&$action==='eval_pay_any') {unset($r['payment']);$n['screen']='eval_form';}
            elseif ($screen==='eval_payment'&&preg_match('/^eval_pay_([0-9]+)$/D',$action,$m)) {
                $r['payment']=achbotPromotionEvaluationPayments($r['route'])[(int)$m[1]]['payment']??throw new DomainException('promotion_editor_stale');
                $n['screen']='eval_form';
            } elseif ($screen==='eval_form'&&str_starts_with($action,'eval_input_')) {
                $f=substr($action,11);
                if (!isset(achbotPromotionEvaluationFields($r)[$f])&&($f!=='coupon_code'||$e['draft']['mode']==='coupon'))
                    throw new DomainException('promotion_editor_stale');
                $n['screen']='eval_input';$n['input']=$f;
            } elseif ($screen==='eval_form'&&$action==='eval_run'&&achbotPromotionEvaluationReady($r)) {
                $request=$r;
                if ($e['draft']['mode']==='coupon') $request['coupon_code']=$e['draft']['code'];
                $result=achbotCommercialWorkingQuoteRead($connection,(int)$from_id,(int)$admin,$e,$request,$GLOBALS);
                $n['screen']='eval_result';
            } else throw new DomainException('promotion_editor_stale');
        } else throw new DomainException('promotion_editor_stale');
        $n['request']=$r;$e['guide']=$n;
    }
    $e['field']=$e['guide']['screen']==='eval_input'?'guide':null;$e['token']=bin2hex(random_bytes(8));
    $view=achbotPromotionEvaluationView($e,$result);
    achbotGroupRouteTransition($cached,$e);achbotPromotionEmit($view,$callback);return true;
}
