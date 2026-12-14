<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/FundingCheckout.php';
require_once __DIR__.'/PaymentLifecycle.php';
require_once __DIR__.'/ReceiptHelpers.php';
require_once __DIR__.'/../Plans/Addons.php';
require_once __DIR__.'/../Services/Ownership.php';
require_once __DIR__.'/../Services/SubjectFacts.php';
require_once __DIR__.'/../Purchase/AgentPricing.php';
require_once __DIR__.'/PromotionRules.php';
require_once __DIR__.'/ServicePaymentOffers.php';
require_once __DIR__.'/CheckoutPolicy.php';

/** The final schema owns newly selected payment methods. An error is never
 * interpreted as permission to fall back to a legacy balance writer. */
function achbotCheckoutRequireSchema(mysqli $db): void {
    $r=achbotProviderRow($db,"SELECT DATA_TYPE,COLUMN_TYPE,IS_NULLABLE
        FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE()
        AND TABLE_NAME='pays' AND COLUMN_NAME='checkout_operation_id'");
    if ($r===null) throw new RuntimeException('checkout_command_schema_missing');
    if ($r['DATA_TYPE']!=='bigint' || !str_contains($r['COLUMN_TYPE'],'unsigned') ||
        $r['IS_NULLABLE']!=='YES' || !achbotWalletLedgerReady($db) ||
        !achbotServiceOperationsPresent($db))
        throw new RuntimeException('checkout_command_schema_invalid');
    $context=achbotProviderRow($db,"SELECT DATA_TYPE,IS_NULLABLE FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='pays' AND COLUMN_NAME='checkout_draft_context'");
    if (!$context || !in_array($context['DATA_TYPE'],['json','longtext'],true) || $context['IS_NULLABLE']!=='YES')
        throw new RuntimeException('checkout_draft_context_schema_missing');
    // 033 has multiple auto-committing DDL statements. The first ALTER
    // alone is not permission to activate the new receipt coordinator.
    $s=achbotProviderStatement($db,"SELECT COLUMN_NAME,DATA_TYPE,IS_NULLABLE,DATETIME_PRECISION
        FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE()
          AND TABLE_NAME='payment_transactions'
          AND COLUMN_NAME IN ('merchant_checked_at','merchant_verified_at')");
    $cols=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
    if (count($cols)!==2) throw new RuntimeException('checkout_command_schema_partial');
    foreach ($cols as $c)
        if ($c['DATA_TYPE']!=='datetime' || $c['IS_NULLABLE']!=='YES' || (int)$c['DATETIME_PRECISION']!==6)
            throw new RuntimeException('checkout_command_schema_invalid');
    $s=achbotProviderStatement($db,"SELECT COUNT(*) AS n FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND DATA_TYPE='bigint' AND COLUMN_TYPE LIKE '%unsigned%' AND IS_NULLABLE='YES'
          AND ((TABLE_NAME='pays' AND COLUMN_NAME='draft_expires_at') OR
               (TABLE_NAME='payment_attempts' AND COLUMN_NAME IN ('invoice_expires_at','receipt_grace_seconds','receipt_started_at')))");
    $n=(int)$s->get_result()->fetch_assoc()['n'];$s->close();
    if ($n!==4) throw new RuntimeException('checkout_deadline_schema_missing');
    $s=achbotProviderStatement($db,"SELECT COLUMN_NAME,NON_UNIQUE,SUB_PART
        FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE()
          AND TABLE_NAME='pays' AND INDEX_NAME='uq_checkout_operation'");
    $idx=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
    if (count($idx)!==1 || $idx[0]['COLUMN_NAME']!=='checkout_operation_id' ||
        (int)$idx[0]['NON_UNIQUE']!==0 || $idx[0]['SUB_PART']!==null)
        throw new RuntimeException('checkout_command_schema_invalid');
}

/** Bind all persisted UI service coordinates, not a callback's price/order
 * or a newly observed account. The hash excludes mutable receipt/status
 * fields and is recorded inside the original service quote. */
function achbotCheckoutDraftFingerprint(array $p): string {
    return hash('sha256',achbotServiceJson([
        (int)$p['id'],(int)$p['user_id'],(string)$p['hash_id'],(string)$p['type'],
        (int)$p['price'],(int)$p['server_id'],(int)$p['plan_id'],(int)$p['order_id'],
        (string)$p['day'],(string)$p['volume'],(string)$p['description'],
        (int)$p['agent_bought'],(int)$p['agent_count'],
        (string)($p['provider_snapshot']??''),(string)($p['addon_scope_snapshot']??''),
        (string)($p['checkout_draft_context']??''),
    ]));
}

function achbotCheckoutOriginalBinding(array $op,array $quote,array $pay): bool {
    $original=$quote['request']['policy']['checkout']??null;
    return (int)($pay['id']??0)>0 && (int)($pay['checkout_operation_id']??0)===(int)$op['id'] &&
        (int)($pay['user_id']??0)===(int)$op['userid'] &&
        $op['command_kind']==='checkout' && $op['command_ref']===(string)$pay['id'] &&
        is_array($original) && ($original['hash']??null)===$pay['hash_id'] &&
        ($original['type']??null)===$pay['type'] &&
        hash_equals((string)($original['fingerprint']??''),achbotCheckoutDraftFingerprint($pay));
}
function achbotCheckoutOriginalCommandLocked(mysqli $db,array $pay): array {
    $id=(int)($pay['checkout_operation_id']??0);
    if ($id<=0) throw new RuntimeException('checkout_original_command_missing');
    [$op,$quote,$owner]=achbotServiceReadLocked($db,(int)$pay['user_id'],$id);
    if (!achbotCheckoutOriginalBinding($op,$quote,$pay))
        throw new RuntimeException('checkout_original_command_changed');
    return [$op,$quote,$owner];
}

/** No monetary method is needed for an explicitly authorized original
 * zero-price standard commercial purchase. Unlike a discount-code outcome,
 * this authorization comes from the current primary-admin or agency policy.
 * The owner and target remain locked through actual reservation. */
function achbotCheckoutZeroCommercialLocked(mysqli $db,array $pay): ?string {
    if ($pay['type']!=='BUY_SUB' || (int)$pay['price']!==0 ||
        (float)$pay['day']!==0.0 || (float)$pay['volume']!==0.0) return null;
    $actor=(int)$pay['user_id'];$primary=(int)($GLOBALS['admin']??0);
    $owner=achbotProviderRow($db,'SELECT is_agent,discount_percent,step FROM users FORCE INDEX (idx_users_userid_v1) WHERE userid=? FOR UPDATE','i',[$actor]);
    $plan=achbotProviderRow($db,'SELECT p.*,cat.active AS category_active,cat.parent AS category_parent FROM server_plans p JOIN server_categories cat ON cat.id=p.catid WHERE p.id=? FOR UPDATE','i',[(int)$pay['plan_id']]);
    if (!$owner || $owner['step']==='banned' || !$plan ||
        (int)$plan['price']<=0 || (int)$plan['active']!==1 ||
        (int)$plan['category_active']!==1 || (int)$plan['category_parent']!==0 ||
        (int)$plan['server_id']!==(int)$pay['server_id']) return null;
    if ($primary>0 && $actor===$primary) return 'primary_admin';
    $state=achbotPayUxCurrentStatesLocked($db);
    if (!$state || ($state['sellState']??'off')!=='on' ||
        !achbotAgencyActive($owner,$state)) return null;
    [,,$percent]=achbotAgencyPrice($owner,$state,(int)$plan['id'],(int)$plan['server_id'],(int)$plan['price']);
    return $percent===100?'agency':null;
}

/** Raw zero-price custom quotes must be authorized by the current
 * configured rates and, for an agency quote, the current agency entitlement.
 * Discount-code zero is distinct: the original positive quote was sealed
 * before authorized discount consumption. */
function achbotCheckoutZeroCustomLocked(mysqli $db,array $pay): ?string {
    if ($pay['type']!=='BUY_SUB' || (int)$pay['price']!==0 ||
        (float)$pay['day']<=0 || (float)$pay['volume']<=0 ||
        (int)$pay['agent_count']>1) return null;
    $actor=(int)$pay['user_id'];$primary=(int)($GLOBALS['admin']??0);
    $owner=achbotProviderRow($db,'SELECT is_agent,discount_percent,step FROM users FORCE INDEX (idx_users_userid_v1) WHERE userid=? FOR UPDATE','i',[$actor]);
    $plan=achbotProviderRow($db,'SELECT p.*,cat.active AS category_active,cat.parent AS category_parent FROM server_plans p JOIN server_categories cat ON cat.id=p.catid WHERE p.id=? FOR UPDATE','i',[(int)$pay['plan_id']]);
    $state=achbotPayUxCurrentStatesLocked($db);
    $agent=(int)$pay['agent_bought']===1;$mode=$agent?'one':'none';
    if (!$owner || $owner['step']==='banned' || !$plan || !$state ||
        (int)$plan['price']<=0 || (int)$plan['active']!==1 ||
        (int)$plan['category_active']!==1 || (int)$plan['category_parent']!==0 ||
        (int)$plan['server_id']!==(int)$pay['server_id'] ||
        !achbotCustomerSaleAllowed($state,$actor,$primary) ||
        !achbotCustomPurchaseEnabled($state,$mode) ||
        ($agent && !achbotAgencyActive($owner,$state))) return null;
    if (!achbotCustomRatesAreZero($owner,$state,(int)$plan['id'],(int)$plan['server_id'])) return null;
    return (int)$state['gbPrice']===0 && (int)$state['dayPrice']===0?'configured_rates':'agency';
}

/** Current BUY admission applies to positive and free unissued drafts.
 * Already issued receipt attempts and funded replay never use this gate. */
function achbotCheckoutBuyPolicyLocked(mysqli $db,array $pay): void {
    $uid=(int)$pay['user_id'];$pid=(int)$pay['plan_id'];$sid=(int)$pay['server_id'];
    $owner=achbotProviderRow($db,'SELECT step,is_agent FROM users FORCE INDEX (idx_users_userid_v1) WHERE userid=? FOR UPDATE','i',[$uid]);
    $states=achbotPayUxCurrentStatesLocked($db);
    if (!$owner || $owner['step']==='banned' || $states===null ||
        !achbotCustomerSaleAllowed($states,$uid,(int)($GLOBALS['admin']??0)))
        throw new DomainException('checkout_sales_disabled');
    if ((int)$pay['agent_bought']===1 && !achbotAgencyActive($owner,$states))
        throw new DomainException('checkout_agency_unavailable');
    if (((float)$pay['day']!==0.0 || (float)$pay['volume']!==0.0) &&
        !achbotCustomPurchaseEnabled($states,(int)$pay['agent_bought']===1?'one':'none'))
        throw new DomainException('checkout_custom_unavailable');
    $plan=achbotProviderRow($db,'SELECT p.price,p.active,p.server_id,cat.active AS category_active,cat.parent AS category_parent FROM server_plans p JOIN server_categories cat ON cat.id=p.catid WHERE p.id=? FOR UPDATE','i',[$pid]);
    if (!$plan || (int)$plan['price']<=0 || (int)$plan['active']!==1 ||
        (int)$plan['server_id']!==$sid || (int)$plan['category_active']!==1 || (int)$plan['category_parent']!==0)
        throw new DomainException('service_plan_unavailable');
}

/** A raw zero renewal/add-on is only free when the current eligible base
 * offer and current agency policy actually resolve to zero. The add-on
 * price/scope is re-read under the existing quantity-range lock. */
function achbotCheckoutZeroManagedLocked(mysqli $db,array $pay): ?string {
    if ((int)$pay['price']!==0) return null;
    $type=(string)$pay['type'];
    $kind=match(true) {
        $type==='RENEW_ACCOUNT'=>'RENEW',
        str_starts_with($type,'INCREASE_DAY_')=>'ADD_TIME',
        str_starts_with($type,'INCREASE_VOLUME_')=>'ADD_VOLUME',
        default=>null
    };
    if ($kind===null) return null;
    $uid=(int)$pay['user_id'];
    $owner=achbotProviderRow($db,'SELECT step,is_agent,discount_percent FROM users FORCE INDEX (idx_users_userid_v1) WHERE userid=? FOR UPDATE','i',[$uid]);
    $states=achbotPayUxCurrentStatesLocked($db);
    $order=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=? FOR UPDATE','i',[(int)$pay['order_id']]);
    if (!$owner || $owner['step']==='banned' || $states===null || !$order ||
        (int)$order['userid']!==$uid || (int)$order['fileid']!==(int)$pay['plan_id'] ||
        (int)$order['server_id']!==(int)$pay['server_id']) return null;
    $plan=achbotManagedServicePlan($db,$order,$kind,$states,true);
    if ($plan===null) return null;
    if ($kind==='RENEW') $base=(int)$plan['price'];
    else {
        if (!achbotAddonDraftCurrent($db,(int)$pay['id'])) return null;
        $snapshot=json_decode((string)$pay['addon_scope_snapshot'],true,32,JSON_THROW_ON_ERROR);
        $base=$snapshot['base_price']??null;
        if (!is_int($base) || $base<0) return null;
    }
    if ($base===0) return 'configured_offer';
    [$effective,$active,$percent]=achbotAgencyPrice($owner,$states,(int)$pay['plan_id'],(int)$pay['server_id'],$base);
    return $effective===0 && $active && $percent===100?'agency':null;
}

/** A zero-value confirmation is not a payment-method permission. Only
 * server-sealed raw zero offers or an atomically consumed discount code
 * may use it; never a zero wallet recharge or an unsealed arbitrary price. */
function achbotCheckoutZeroAuthorizedLocked(mysqli $db,array $pay,array $context): bool {
    if ((int)$pay['price']!==0 || $pay['type']==='INCREASE_WALLET') return false;
    if (($context['discount_applied']??false)===true) throw new DomainException('discount_legacy_draft_requires_requote');
    if (isset($context['zero_commercial'])) {
        if (achbotCheckoutZeroCommercialLocked($db,$pay)!==$context['zero_commercial'])
            throw new DomainException('checkout_zero_commercial_changed');
        return true;
    }
    if (isset($context['zero_custom'])) {
        if (achbotCheckoutZeroCustomLocked($db,$pay)!==$context['zero_custom'])
            throw new DomainException('checkout_zero_custom_changed');
        return true;
    }
    if (isset($context['zero_managed'])) {
        if (achbotCheckoutZeroManagedLocked($db,$pay)!==$context['zero_managed'])
            throw new DomainException('checkout_zero_managed_changed');
        return true;
    }
    $facts=achbotDiscountQuoteFacts(['request'=>['policy'=>$context]]);
    if ($facts) {
        $base=achbotPromotionBasePrice($context,0);
        if ($base>0 && $base===array_sum(array_column($facts,'saving'))) return true;
    }
    throw new DomainException('checkout_zero_unverified');
}

/** Re-read the original commercial amount for a discounted first
 * admission. The actual route owns arithmetic; the immutable displayed
 * quote remains unchanged. Call only with current subject/plan locks. */
function achbotCheckoutPromotionBaseLocked(mysqli $db,array $pay,array $q,array $plan): void {
    $uid=(int)$pay['user_id'];$pid=$q['plan_id'];$sid=$q['server_id'];
    $owner=achbotProviderRow($db,'SELECT is_agent,discount_percent FROM users FORCE INDEX (idx_users_userid_v1) WHERE userid=? FOR UPDATE','i',[$uid]);
    $states=achbotPayUxCurrentStatesLocked($db);
    if (!$owner || !$states) throw new DomainException('discount_quote_changed');
    $context=json_decode((string)$pay['checkout_draft_context'],true,32,JSON_THROW_ON_ERROR);
    if ($q['kind']==='BUY') {
        $current=$q['variant']==='standard'?
            achbotStandardPurchasePrice($owner,$states,$pid,$sid,(int)$plan['price'],$q['quantity'],$uid,(int)($GLOBALS['admin']??0)):
            achbotCustomPurchasePrice($owner,$states,$pid,$sid,(int)$pay['volume'],(int)$pay['day']);
    } else {
        $order=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=? FOR UPDATE','i',[$q['order_id']]);
        if (!$order || (int)$order['userid']!==$uid) throw new DomainException('discount_quote_changed');
        if ($q['kind']==='RENEW') $base=(int)$plan['price'];
        else {
            $base=null;
            if (!achbotAddonCurrentLocked($db,$pay,$order,false,$base) || $base===null)
                throw new DomainException('discount_quote_changed');
        }
        $current=achbotExistingServicePrice($owner,$states,$order,$base);
    }
    if ($current===null || $current!==achbotPromotionBasePrice($context,(int)$pay['price']))
        throw new DomainException('discount_quote_changed');
}

/** Seal the entitlement and naming policy before the customer sees a standard
 * purchase/renewal quote. NULL is never permission to rebuild a stale quote. */
function achbotCheckoutSealDraftLocked(mysqli $db,int $id,array $pay,array $display,array $states,?array $subject=null): void {
    $standard=$pay['type']==='BUY_SUB' && (float)$pay['day']===0.0 && (float)$pay['volume']===0.0;
    // NULL is an inactive historical draft, never a current command.
    $context=['version'=>1];
    if ($pay['type']==='BUY_SUB') {
        achbotCheckoutBuyPolicyLocked($db,$pay);
        $plan=achbotProviderRow($db,'SELECT catid,price,title FROM server_plans WHERE id=? FOR UPDATE','i',[(int)$pay['plan_id']]);
        if (!$plan) throw new DomainException('checkout_plan_changed');
        $context['category_id']=(int)$plan['catid'];
        $owner=achbotProviderRow($db,'SELECT is_agent FROM users FORCE INDEX (idx_users_userid_v1) WHERE userid=? FOR UPDATE','i',[(int)$pay['user_id']]);
        if (!$owner) throw new DomainException('checkout_owner_unavailable');
        $context['buyer_was_agent']=(int)$owner['is_agent']===1;
        if ((int)$pay['agent_bought']===1) {
            $current=achbotPayUxCurrentStatesLocked($db);
            if (!$current || !achbotAgencyActive($owner,$current))
                throw new DomainException('checkout_agency_unavailable');
        }
        if ((int)$plan['price']<=0) throw new DomainException('checkout_purchase_offering_invalid');
        $category=achbotProviderRow($db,'SELECT title FROM server_categories WHERE id=? AND parent=0 AND active=1 FOR UPDATE','i',[(int)$plan['catid']]);
        if (!$category) throw new DomainException('checkout_view_category_unavailable');
        $serverLabel=achbotProviderRow($db,'SELECT title FROM server_info WHERE id=? FOR UPDATE','i',[(int)$pay['server_id']]);
        if (!$serverLabel) throw new DomainException('checkout_plan_changed');
        $context['labels']=['category'=>(string)$category['title'],'plan'=>(string)$plan['title'],'server'=>(string)$serverLabel['title']];
        if ($standard && (int)$pay['price']===0) {
            $authorization=achbotCheckoutZeroCommercialLocked($db,$pay);
            if ($authorization===null) throw new DomainException('checkout_zero_commercial_denied');
            $context['zero_commercial']=$authorization;
        } elseif (!$standard && (int)$pay['price']===0) {
            $authorization=achbotCheckoutZeroCustomLocked($db,$pay);
            if ($authorization===null) throw new DomainException('checkout_zero_custom_denied');
            $context['zero_custom']=$authorization;
        }
    } elseif ((int)$pay['price']===0 && $pay['type']!=='INCREASE_WALLET') {
        $authorization=achbotCheckoutZeroManagedLocked($db,$pay);
        if ($authorization===null) throw new DomainException('checkout_zero_managed_denied');
        $context['zero_managed']=$authorization;
    }

    if ($standard || $pay['type']==='RENEW_ACCOUNT') {
        $plan=achbotProviderRow($db,'SELECT duration_seconds,volume_bytes FROM server_plans WHERE id=? FOR UPDATE','i',[(int)$pay['plan_id']]);
        $server=achbotProviderRow($db,'SELECT remark FROM server_info WHERE id=? FOR UPDATE','i',[(int)$pay['server_id']]);
        $days=achbotPlanUnit($display,'days');
        $volume=achbotPlanUnit($display,'volume',!$standard);
        if (!$plan || !$server || $days===null || $volume===null ||
            !achbotPlanUnitsMatch($plan,['days'=>$days,'volume'=>$volume]))
            throw new DomainException('checkout_displayed_plan_changed');
        $context+=['days'=>$days,'volume'=>$volume,
            'naming_mode'=>(string)($states['remark']??''),'prefix'=>(string)$server['remark']];
    }
    $price=(int)$pay['price'];
    if ($pay['type']!=='INCREASE_WALLET') {
        $base=achbotPromotionDraftBase($pay,$context);
        $plan=achbotProviderRow($db,'SELECT * FROM server_plans WHERE id=? FOR UPDATE','i',[$base['plan_id']]);
        if ($plan!==null) {
            if ($base['order_id']>0 && ($subject!==null ||
                achbotPromotionQuoteNeedsSubjectContext($db,achbotCheckoutMode($pay),time())))
                achbotCheckoutDraftSubjectContextLocked($db,$pay,$base,$subject);
            [$context,$price]=achbotServicePaymentCampaignFieldsLocked($db,(int)$pay['user_id'],$base,$plan,time(),$context);
        }
    }
    $context=achbotServiceJson($context);
    $deadline=(int)$pay['request_date']+achbotPayUxDraftDeadlineSeconds(achbotPayUxCurrentStatesLocked($db)??[]);
    $s=achbotProviderStatement($db,'UPDATE pays SET checkout_draft_context=?,draft_expires_at=?,price=? WHERE id=? AND checkout_draft_context IS NULL AND draft_expires_at IS NULL','siii',[$context,$deadline,$price,$id]);
    $n=$s->affected_rows;$s->close();
    if ($n!==1) throw new RuntimeException('checkout_draft_context_bind_failed');
}
function achbotCheckoutDraftSubjectContextLocked(mysqli $db,array $pay,array &$q,?array $subject): void {
    if (($q['order_id']??0)<=0) return;
    $uid=(int)$pay['user_id'];
    $o=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=? AND userid=? FOR UPDATE','ii',[$q['order_id'],$uid]);
    if (!$o || (int)$o['status']!==1) return;
    $q['remark']=$o['remark'];$q['uuid']=(string)$o['uuid'];
    try {$local=achbotServiceLocalTargetLocked($db,$uid,$q,true);}
    catch (DomainException $e) {return;}
    $target=$local['identity'];$adapter=achbotProviderDefinition($target['provider']);
    if (isset($adapter['service_checkout_pin']) && ($adapter['service_checkout_pin'])($pay,$target,$q))
        achbotServiceSubjectContextLocked($db,$uid,$q,$target,$subject);
}
function achbotCheckoutReadDraftContext(array $pay): array {
    $context=json_decode((string)($pay['checkout_draft_context']??''),true);
    if (!is_array($context) || ($context['version']??null)!==1 || !achbotUnitValid($context['days']??null,'days',false,0) || !achbotUnitValid($context['volume']??null,'volume',true,0) ||
        !is_string($context['naming_mode']??null) || !is_string($context['prefix']??null))
        throw new DomainException('checkout_draft_context_missing');
    return $context;
}

/**
 * Classify only original persisted checkout evidence. Unlike a live quote
 * reader this must never consult the current mutable offer, owner role,
 * price, provider config or Native account. Unknown source formats are
 * not eligible for destructive retention. No admission behavior changes.
 */
function achbotCheckoutHistoricalContext(array $pay): bool {
    try {
        $c=json_decode((string)$pay['checkout_draft_context'],true,32,JSON_THROW_ON_ERROR);
        $mode=achbotCheckoutMode($pay);$price=(int)$pay['price'];
        if (!is_array($c) || ($c['version']??null)!==1 || $mode===null || $price<0) return false;
        $keys=['version'];
        if ($mode==='topup') {
            if ($price<=0 || (int)$pay['plan_id']!==0 || (int)$pay['server_id']!==0 ||
                (int)$pay['order_id']!==0 || (int)$pay['day']!==0 || (int)$pay['volume']!==0 ||
                $pay['provider_snapshot']!==null || $pay['addon_scope_snapshot']!==null ||
                !is_int($c['topup_prompt']??null) || $c['topup_prompt']<=0) return false;
            $keys[]='topup_prompt';
            if (array_key_exists('wallet_bonus',$c)) {
                require_once __DIR__.'/WalletPromotions.php';
                $f=achbotWalletTopupDraftFact($pay);
                if ($f===null || !is_int($f['rule_id']??null) || $f['rule_id']<=0 ||
                    achbotWalletPromotionFact(['wallet_facts'=>json_encode($f,JSON_THROW_ON_ERROR),
                        'discount_id'=>$f['rule_id'],'wallet_pay_id'=>$pay['id'],'userid'=>$pay['user_id']])!==$f) return false;
                $keys[]='wallet_bonus';
            }
            if (array_key_exists('wallet_bonus_choices',$c)) {
                require_once __DIR__.'/WalletPromotions.php';
                if (achbotWalletTopupDraftOffers($pay)===null) return false;
                $keys[]='wallet_bonus_choices';
            }
            return !array_diff(array_keys($c),$keys);
        }
        if (($offers=achbotServicePaymentDraftOffers($pay))!==null) {
            foreach (array_intersect_key(achbotPromotionPaymentChoices(false),$offers) as $payment)
                if (!achbotCheckoutHistoricalContext(achbotServicePaymentSelect($pay,$payment))) return false;
            return true;
        }
        $payment=achbotServicePaymentOriginalChoice($pay);
        if ($payment!==null) $keys[]='service_payment';
        if ((int)$pay['plan_id']<=0 || (int)$pay['server_id']<=0) return false;
        $buy=in_array($mode,['standard','custom'],true);
        if ($buy ? (int)$pay['order_id']!==0 : (int)$pay['order_id']<=0) return false;
        require_once __DIR__.'/../Panel/ProviderRuntime.php';
        $pin=json_decode((string)$pay['provider_snapshot'],true,64,JSON_THROW_ON_ERROR);
        if (!is_array($pin)) return false;
        $adapter=achbotProviderDefinition($pin['provider']??null);
        if (!isset($adapter['service_checkout_history']) || !($adapter['service_checkout_history'])($pin,$buy)) return false;
        if ($buy) {
            if (!is_int($c['category_id']??null) || $c['category_id']<=0 ||
                !is_bool($c['buyer_was_agent']??null) || !is_array($c['labels']??null) ||
                count($c['labels'])!==3) return false;
            foreach (['category','plan','server'] as $label)
                if (!is_string($c['labels'][$label]??null)) return false;
            $keys=array_merge($keys,['category_id','buyer_was_agent','labels']);
        }
        if (in_array($mode,['standard','renew'],true)) {
            $d=achbotCheckoutReadDraftContext($pay);
            if (!achbotUnitValid($d['days'],'days',false,0) ||
                !achbotUnitValid($d['volume'],'volume',$mode==='renew',0) ||
                (int)$pay['day']!==0 || (int)$pay['volume']!==0) return false;
            $keys=array_merge($keys,['days','volume','naming_mode','prefix']);
        } elseif ($mode==='custom') {
            if (achbotWholeServiceUnits($pay['day'],achbotServiceDaysMax(0))===null ||
                achbotWholeServiceUnits($pay['volume'],achbotServiceVolumeMax())===null ||
                (int)$pay['agent_count']>1 || !is_string($pay['description']) || $pay['description']==='') return false;
        }
        if (in_array($mode,['day','volume'],true)) {
            if (!achbotAddonHistoricalQuote($pay,$c,$pin)) return false;
        } elseif ($pay['addon_scope_snapshot']!==null) return false;
        $base=achbotPromotionDraftBase($pay,$c);
        $facts=achbotDiscountQuoteFacts(['request'=>['policy'=>$c]]);
        $units=achbotPromotionComposeUnits($facts,$base);
        if (isset($c['campaign'],$c['discounts'][0]) &&
            !achbotPromotionCanStack($c['campaign'],$c['discounts'][0]['terms'])) return false;
        if ($units!==null) {
            if (!achbotQuoteUnitValid($base,$units['days'],'days',0) ||
                !achbotQuoteUnitValid($base,$units['volume'],'volume',0)) return false;
            // The original observation is the historical boundary. Today's
            // clock/catalogue cannot disqualify an original valid quote.
            $observed=$base['policy']['addon_scope']['native_entitlement']['observed_at']??null;
            if (is_int($observed) && $observed>(int)$pay['draft_expires_at']) return false;
            achbotPromotionRequireCrossAddon($base,$units,max((int)$pay['request_date'],(int)$observed));
        }
        $amount=achbotPromotionBasePrice($c,$price);
        if (!is_int($amount) || $amount<0) return false;
        foreach (['campaign','discounts'] as $key) if (array_key_exists($key,$c)) {
            if (!is_array($c[$key]) || ($key==='discounts' && !array_is_list($c[$key]))) return false;
            $list=$key==='campaign'?[$c[$key]]:$c[$key];
            foreach ($list as $f) {
                if (!is_array($f) || !isset($f['base'],$f['saving'])) return false;
                if ($f['base']!==$amount ||
                    (isset($f['route']) && $f['route']!==$mode)) return false;
                $terms=$f['terms']??null;
                if (!is_array($terms) || !is_int($terms['min']??null) || !is_int($terms['max']??null) ||
                    !is_int($terms['amount']??null) || !in_array($terms['type']??null,['percent','amount'],true) ||
                    $amount<$terms['min']) return false;
                $condition=$terms['config']['transaction_conditions']??null;
                if ($condition!==null&&achbotCommercialConditionNeedsPayment($condition)&&
                    ($payment===null||achbotCommercialConditionFact($condition,array_replace($base,['price'=>$amount,'_payment'=>$payment]))!==true))
                    return false;
                $stage=array_replace($base,['price'=>$amount]);
                $selected=achbotBenefitPatternOriginalSelection($terms,$stage,$f['pattern']??null);
                achbotBenefitAwardKey($f,(int)$pay['user_id']);
                if (achbotBenefitCandidatePaymentFact($terms['config']??[],['price'=>$price,'_payment'=>$payment],$terms['mode']??'coupon')!==true) return false;
                $benefit=achbotPromotionBenefits($stage,
                    achbotPromotionEffects($terms,$terms['config']??[],$selected),achbotUnitDurationLimit(0),achbotQuoteVolumeLimit($base));
                if ($benefit['saving']!==$f['saving'] ||
                    (isset($f['days']) && ($benefit['days']!==$f['days'] || $benefit['volume']!==$f['volume']))) return false;
                $amount-=$f['saving'];
            }
            $keys[]=$key;
        }
        if (isset($c['service_reward'])) {
            $rewardRequest=$base;$rewardRequest['policy']??=[];
            if (isset($c['campaign'])) $rewardRequest['policy']['campaign']=$c['campaign'];
            if (isset($c['discounts'])) $rewardRequest['policy']['discounts']=$c['discounts'];
            $rewardRequest['policy']['service_reward']=$c['service_reward'];
            $rewardRequest['price']=$price;$rewardRequest['_payment']=$payment;
            if ($units!==null) {$rewardRequest['days']=$units['days'];$rewardRequest['volume']=$units['volume'];}
            achbotServiceRewardQuoteFact($rewardRequest,(int)$pay['user_id']);
            $keys[]='service_reward';
        }
        if ($amount!==$price || ($payment!==null && $payment['method']!=='wallet' && $price===0 &&
            (achbotServicePaymentDependent($c['campaign']??null)||achbotServicePaymentDependent($c['discounts'][0]??null)||
             achbotServicePaymentDependent($c['service_reward']??null)))) return false;
        $zeroKey=match($mode) {'standard'=>'zero_commercial','custom'=>'zero_custom',default=>'zero_managed'};
        $zeroValues=match($mode) {
            'standard'=>['primary_admin','agency'],'custom'=>['configured_rates','agency'],
            default=>['configured_offer','agency']
        };
        if (array_key_exists($zeroKey,$c)) {
            if (!in_array($c[$zeroKey],$zeroValues,true) || achbotPromotionBasePrice($c,$price)!==0) return false;
            $keys[]=$zeroKey;
        } elseif (achbotPromotionBasePrice($c,$price)===0) return false;
        return !array_diff(array_keys($c),$keys);
    } catch (JsonException|RuntimeException|DomainException|InvalidArgumentException|TypeError $e) {return false;}
}

/** Original UI draft -> immutable provider-neutral service request.
 * Only the authenticated route supplies this already persisted draft. */
function achbotCheckoutDraftRequestLocked(mysqli $db,array $pay,array $states): array {
    $uid=(int)$pay['user_id'];$sid=(int)$pay['server_id'];$pid=(int)$pay['plan_id'];
    $type=$pay['type'];$price=(int)$pay['price'];
    $q=['price'=>$price,'server_id'=>$sid,'plan_id'=>$pid,'order_id'=>0,
        'quantity'=>1,'days'=>0,'volume'=>0,'remark'=>'','uuid'=>'',
        'naming_mode'=>'','explicit_name'=>false,
        'policy'=>['checkout'=>['hash'=>$pay['hash_id'],'type'=>$type,
            'fingerprint'=>achbotCheckoutDraftFingerprint($pay)]]];
    if ($type==='BUY_SUB') {
        achbotCheckoutBuyPolicyLocked($db,$pay);
        $p=achbotProviderRow($db,'SELECT * FROM server_plans WHERE id=? FOR UPDATE','i',[$pid]);
        $s=achbotProviderRow($db,'SELECT remark FROM server_info WHERE id=? FOR UPDATE','i',[$sid]);
        if (!$p || !$s || (int)$p['server_id']!==$sid || (int)$pay['order_id']!==0)
            throw new DomainException('checkout_plan_changed');
        $custom=(float)$pay['day']!==0.0 || (float)$pay['volume']!==0.0;
        $q['kind']='BUY';$q['variant']=$custom?'custom':'standard';
        $q['quantity']=max(1,(int)$pay['agent_count']);
        $context=$custom?null:achbotCheckoutReadDraftContext($pay);
        $q['days']=$custom?achbotWholeServiceUnits($pay['day'],achbotServiceDaysMax()):$context['days'];
        $q['volume']=$custom?achbotWholeServiceUnits($pay['volume'],achbotServiceVolumeMax()):$context['volume'];
        $mode=$custom?'manual':$context['naming_mode'];
        if ($custom) {$q['remark']=(string)$pay['description'];$q['explicit_name']=true;}
        else {
            // The existing empty manual bulk description falls back to
            // generated names; preserve an explicit single name exactly.
            if ($mode==='manual' && $q['quantity']>1 && trim((string)$pay['description'])==='') $mode='';
            $q['remark']=buildRemark(['remark'=>$mode],$context['prefix'],$pay['description'],$uid);
            $q['explicit_name']=$mode==='manual';
        }
        $q['naming_mode']=$mode;
        $q['policy']['agent_bought']=(int)$pay['agent_bought']===1;
        $originalContext=json_decode((string)$pay['checkout_draft_context'],true,32,JSON_THROW_ON_ERROR);
        if (!is_bool($originalContext['buyer_was_agent']??null))
            throw new DomainException('checkout_buyer_context_missing');
        $q['policy']['buyer_was_agent']=$originalContext['buyer_was_agent'];
    } else {
        $add=preg_match('/\AINCREASE_(DAY|VOLUME)_([1-9][0-9]*)_([1-9][0-9]*)\z/D',$type,$parts)===1;
        if ($type!=='RENEW_ACCOUNT' && !$add)
            throw new DomainException('checkout_service_unsupported');
        $oid=(int)$pay['order_id'];
        if ($oid<=0 || ($add && (int)$parts[2]!==$oid))
            throw new DomainException('checkout_order_changed');
        $o=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=? FOR UPDATE','i',[$oid]);
        if (!$o || (int)$o['userid']!==$uid || (int)$o['status']!==1 ||
            (int)$o['server_id']!==$sid || (int)$o['fileid']!==$pid)
            throw new DomainException('checkout_order_changed');
        $kind=$add?($parts[1]==='DAY'?'ADD_TIME':'ADD_VOLUME'):'RENEW';
        $current=achbotPayUxCurrentStatesLocked($db);
        if ($current===null || achbotManagedServicePlan($db,$o,$kind,$current,true)===null)
            throw new DomainException('checkout_managed_service_unavailable');
        $q['order_id']=$oid;$q['variant']='managed';$q['remark']=$o['remark'];$q['uuid']=(string)$o['uuid'];
        if ($add) {
            if (!achbotAddonCurrentLocked($db,$pay,$o)) throw new DomainException('checkout_addon_changed');
            $units=achbotPinnedAddonUnits($pay);
            if ($units===null) throw new DomainException('checkout_addon_changed');
            $q['kind']=$parts[1]==='DAY'?'ADD_TIME':'ADD_VOLUME';
            $q[$parts[1]==='DAY'?'days':'volume']=$units;
            if (($pay['addon_scope_snapshot']??null)!==null)
                $q['policy']['addon_scope']=json_decode($pay['addon_scope_snapshot'],true,32,JSON_THROW_ON_ERROR);
        } else {
            $p=achbotProviderRow($db,'SELECT duration_seconds,volume_bytes FROM server_plans WHERE id=? FOR UPDATE','i',[$pid]);
            if (!$p) throw new DomainException('checkout_plan_changed');
            $q['kind']='RENEW';
            $context=achbotCheckoutReadDraftContext($pay);
            $q['days']=$context['days'];$q['volume']=$context['volume'];
        }
    }
    if (!achbotUnitValid($q['days'],'days',true) || !achbotUnitValid($q['volume'],'volume',true)) throw new DomainException('checkout_units_invalid');
    $context=json_decode((string)$pay['checkout_draft_context'],true,32,JSON_THROW_ON_ERROR);
    if (($context['discount_applied']??false)===true) throw new DomainException('discount_legacy_draft_requires_requote');
    if (isset($context['discounts'])) $q['policy']['discounts']=$context['discounts'];
    if (isset($context['campaign'])) $q['policy']['campaign']=$context['campaign'];
    if (isset($context['service_reward'])) $q['policy']['service_reward']=$context['service_reward'];
    if (($payment=achbotServicePaymentOriginalChoice($pay))!==null) $q['policy']['service_payment']=$payment;
    return achbotServiceQuoteRequest(achbotPromotionApplyQuoteUnits($q));
}

/** Configured audience-eligible methods for a positive quote; safe
 * network names only. The same pure configuration/quote builders are used
 * when issuing the original invoice, with no provider HTTP under locks. */
function achbotCheckoutPaymentOptionsLocked(mysqli $db,int $actor,string $type,int $price,?array &$phoneNeeded=null): array {
    return achbotCheckoutPaymentOptions($db,$actor,$type,$price,time(),true,$phoneNeeded);
}
function achbotCheckoutPaymentOptions(mysqli $db,int $actor,string $type,int $price,int $now,bool $locked,?array &$phoneNeeded=null,?array $states=null,?array $configuration=null,?array &$evidence=null,
    ?array $observedUser=null,?array &$readMemo=null): array {
    if ($locked&&($observedUser!==null||$readMemo!==null)) throw new LogicException('payment_policy_observation_context');
    $collect=$evidence!==null;if ($collect) $evidence=[];
    $projectPhone=$phoneNeeded!==null;
    if ($projectPhone) $phoneNeeded=[];
    if ($price<=0) return [];
    $states??=achbotPayUxCurrentDocument($db,'BOT_STATES',$locked)??[];
    $snapshot=achbotCheckoutPolicySnapshot($db,$actor,$type,$price,$states,$now,$locked,$observedUser,$readMemo);
    $keys=$readMemo['keys']??null;$methods=[];
    foreach (achbotCheckoutMethodRegistry() as $method=>$definition) {
        $decision=achbotCheckoutPolicyDecision($snapshot,$method);
        if ($collect) $evidence[$method]=['status'=>$decision['status'],'reason'=>$decision['reason'],
            'policy_fingerprint'=>$decision['fingerprint']??null];
        if (!in_array($decision['status'],['ALLOW','NEEDS_ACTION'],true)) continue;
        if ($decision['status']==='NEEDS_ACTION' && achbotCheckoutPolicyPhoneAction($decision)===null) continue;
        $networks=[];
        if ($definition['kind']!=='wallet') {
            if ($keys===null) {
                $keys=achbotPayUxCurrentDocument($db,'PAYMENT_KEYS',$locked)??[];
                if ($readMemo!==null) $readMemo['keys']=$keys;
            }
            $def=$definition['receipt'];
            if (isset($def['manual_quote'])) {
                $configured=achbotManualConfigurations($method,$keys);
                if (!$configured) {if ($collect) $evidence[$method]=array_replace($evidence[$method],['status'=>'DENY','reason'=>'payment_method_unconfigured']);continue;}
                $networks=array_values(array_filter(array_keys($configured),static fn($network)=>$network!==''));
            } elseif (isset($def['hosted'])) {
                try {
                    $inputs=achbotHostedCheckoutInputs($def['hosted'],$price,$keys,$configuration??($locked?$GLOBALS:[]));
                    ($def['hosted']['quote'])(['price'=>$price],$inputs['quote']);
                } catch (DomainException $e) {
                    if ($collect) $evidence[$method]=array_replace($evidence[$method],['status'=>(!$locked && $configuration===null &&
                        $e->getMessage()==='checkout_ipn_secret_unavailable')?'DEFERRED':'DENY','reason'=>$e->getMessage()]);
                    continue;
                }
            } else continue;
        }
        $methods[$method]=$networks;
        if ($projectPhone && $decision['status']==='NEEDS_ACTION') $phoneNeeded[$method]=true;
    }
    return $methods;
}

/** Retain the existing method/network contract for consumers that only
 * need eligibility; selectors additionally receive current phone needs. */
function achbotCheckoutPaymentProjectionLocked(mysqli $db,int $actor,string $type,int $price): array {
    $needed=[];
    $options=achbotCheckoutPaymentOptionsLocked($db,$actor,$type,$price,$needed);
    return ['payment_methods'=>array_keys($options),'payment_networks'=>$options,'phone_needed'=>$needed];
}

/** Resolve gateway eligibility at the actually advertised price per
 * registry choice. Cache only identical amount projections within the
 * current locked owner snapshot. Free confirmation remains internal. */
function achbotCheckoutDraftPaymentProjectionLocked(mysqli $db,array $pay,int $actor): array {
    $offers=achbotServicePaymentDraftOffers($pay);
    if ($offers===null) return achbotCheckoutPaymentProjectionLocked($db,$actor,$pay['type'],(int)$pay['price']);
    $memo=[];$methods=[];$needed=[];$choices=[];
    foreach (achbotCheckoutMethodRegistry() as $method=>$def) {
        $allNeed=true;
        foreach ($def['choices'] as $tag=>$meta) {
            $choice=achbotSelectedPaymentMethodFacts($method,$meta['network']);
            $offer=$offers[achbotPaymentChoiceKey($choice)]??null;
            if ($offer===null) continue;
            $price=achbotServicePaymentOfferPrice($offer,(int)$pay['price']);
            if ($price===0) {
                if ($method!=='wallet') continue;
                $eligible=true;$need=false;
            } else {
                if (!isset($memo[$price])) $memo[$price]=achbotCheckoutPaymentProjectionLocked($db,$actor,$pay['type'],$price);
                $p=$memo[$price];$eligible=isset($p['payment_networks'][$method])&&
                    ($meta['network']===null||in_array($meta['network'],$p['payment_networks'][$method],true));
                $need=isset($p['phone_needed'][$method]);
            }
            if (!$eligible) continue;
            $methods[$method]??=[];
            if ($meta['network']!==null) $methods[$method][]=$meta['network'];
            $choices[$tag]=['price'=>$price,'phone_needed'=>$need];
            if ($need) $needed['tag:'.$tag]=true;else $allNeed=false;
        }
        if (isset($methods[$method])&&$allNeed) $needed[$method]=true;
    }
    return ['payment_methods'=>array_keys($methods),'payment_networks'=>$methods,'phone_needed'=>$needed,'service_payment_choices'=>$choices];
}

/** Common eligibility for an unclaimed current draft. The caller owns
 * the owner/draft locks; existing issued/funded recovery never uses this. */
function achbotCheckoutUnclaimedViewLocked(mysqli $db,array $pay,int $actor): void {
    $id=(int)$pay['id'];
    if ((int)$pay['user_id']!==$actor || $pay['checkout_operation_id']!==null ||
        !achbotPayUxCurrentDraft($pay) || !achbotPayUxUnclaimedDraftUsable($db,$pay,true) ||
        !achbotPayUxDraftWithoutEvidence($db,$id,$actor))
        throw new DomainException('checkout_view_closed');
}

/** Shared read-only snapshot for add-ons, top-ups and method submenus.
 * Keys are method names; only crypto entries contain safe network names. */
function achbotCheckoutDraftPaymentOptions(mysqli $db,int $id,int $actor,?array &$phoneNeeded=null): array {
    $begun=false;
    try {
        if (!$db->begin_transaction()) throw new RuntimeException('checkout_view_begin');
        $begun=true;
        achbotPayUxLockDraftOwner($db,$actor);
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? AND user_id=? FOR UPDATE','ii',[$id,$actor]);
        if (!$pay) throw new DomainException('checkout_view_missing');
        achbotCheckoutUnclaimedViewLocked($db,$pay,$actor);
        $projection=achbotCheckoutDraftPaymentProjectionLocked($db,$pay,$actor);
        if ($phoneNeeded!==null) $phoneNeeded=$projection['phone_needed'];
        $db->rollback();
        return $projection['payment_networks'];
    } catch (Throwable $e) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        if (!($e instanceof DomainException))
            achbotDiagnosticEvent('achbot.finance.checkout_view_deferred',[
                'pay_id'=>$id,'actor_id'=>$actor]+achbotDiagnosticLocalFailure($e),'warning');
        return [];
    }
}

/** Read original unclaimed checkout, validate its actual local admission,
 * and capture the exact display context. Caller holds owner and pay locks.
 * No external I/O, no new operation, no Wallet write. */
function achbotCheckoutDraftViewLocked(mysqli $db,array $pay,int $actor,array $states,?array $subject=null,bool $withSubject=false): array {
    achbotCheckoutUnclaimedViewLocked($db,$pay,$actor);
    $mode=achbotCheckoutMode($pay);
    if (!in_array($mode,['standard','custom','renew','day','volume'],true))
        throw new DomainException('checkout_view_subject_invalid');
    $q=achbotCheckoutDraftRequestLocked($db,$pay,$states);
    $local=achbotServiceLocalTargetLocked($db,$actor,$q,true);
    $target=$local['identity'];$adapter=achbotProviderDefinition($target['provider']);
    if (!$adapter || !isset($adapter['service_checkout_pin']) ||
        !($adapter['service_checkout_pin'])($pay,$target,$q) ||
        ($q['kind']==='BUY' && (int)$local['capacity']<$q['quantity']))
        throw new DomainException('checkout_view_target_unavailable');
    $plan=achbotProviderRow($db,'SELECT * FROM server_plans WHERE id=? FOR UPDATE','i',[$q['plan_id']]);
    if (!$plan) throw new DomainException('checkout_view_plan_missing');
    $context=json_decode((string)$pay['checkout_draft_context'],true,32,JSON_THROW_ON_ERROR);
    achbotCheckoutZeroAuthorizedLocked($db,$pay,$context);
    $category=null;
    if (in_array($mode,['standard','custom'],true)) {
        if (($context['category_id']??null)!==(int)$plan['catid'])
            throw new DomainException('checkout_view_category_changed');
        $category=achbotProviderRow($db,'SELECT title FROM server_categories WHERE id=? AND active=1 FOR UPDATE','i',[(int)$plan['catid']]);
        if (!$category) throw new DomainException('checkout_view_category_unavailable');
    }
    if ($withSubject && $q['order_id']>0)
        achbotServiceSubjectContextLocked($db,$actor,$q,$target,$subject);
    return ['pay'=>$pay,'mode'=>$mode,'quote'=>$q,'plan'=>$plan,'category'=>$category,
        'context'=>$context];
}

/** Safe snapshot for a prompt or an initial/invalid-code card. The definitive
 * redemption repeats the same checks under its own transaction. */
function achbotCheckoutDraftView(mysqli $db,int $id,int $actor,array $states): ?array {
    $begun=false;
    try {
        if (!$db->begin_transaction()) throw new RuntimeException('checkout_view_begin');
        $begun=true;
        achbotPayUxLockDraftOwner($db,$actor);
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? AND user_id=? FOR UPDATE','ii',[$id,$actor]);
        if (!$pay) throw new DomainException('checkout_view_missing');
        $view=achbotCheckoutDraftViewLocked($db,$pay,$actor,$states);
        $view+=achbotCheckoutDraftPaymentProjectionLocked($db,$pay,$actor);
        $db->rollback();return $view;
    } catch (Throwable $e) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        if (!($e instanceof DomainException))
            achbotDiagnosticEvent('achbot.finance.checkout_view_deferred',[
                'pay_id'=>$id,'actor_id'=>$actor]+achbotDiagnosticLocalFailure($e),'warning');
        return null;
    }
}

 /** The issued attempt is its own durable admission; current policy is
 * deliberately not consulted during continuation. */
function achbotCheckoutContinueAttemptLocked(mysqli $db,array $pay,array $attempt,string $method): ?int {
    if (!achbotPayUxCurrentDraft($pay) || $method==='wallet' ||
        ($attempt['provider']??null)!==$method ||
        !is_string($attempt['wallet_invoice_sha256']??null) ||
        (int)($attempt['service_operation_id']??0)!==(int)($pay['checkout_operation_id']??0))
        throw new DomainException('checkout_original_attempt_conflict');
    if ($pay['checkout_operation_id']!==null) {
        [$original,$quote]=achbotCheckoutOriginalCommandLocked($db,$pay);
        if ($original['stage']==='awaiting_funds') achbotDiscountVerifyStateLocked($db,$original,$quote,'held');
    }
    elseif ($pay['type']!=='INCREASE_WALLET') throw new DomainException('checkout_original_command_missing');
    return $pay['checkout_operation_id']===null?null:(int)$pay['checkout_operation_id'];
}
/** Shared SQL-only first-admission validation. This does not reserve
 * a quote, debit, hold a promotion or call a Native provider. An optional
 * observation may run only after this same current local validation. */
function achbotCheckoutAdmissionPlanLocked(mysqli $db,array $pay,string $method): array {
    $uid=(int)$pay['user_id'];$id=(int)$pay['id'];
    if (!achbotPayUxCurrentDraft($pay))
        throw new DomainException('checkout_draft_unavailable');
    $states=achbotPayUxCurrentStatesLocked($db)??[];
    if (achbotProviderRow($db,'SELECT id FROM payment_attempts WHERE pay_row_id=? FOR UPDATE','i',[$id]))
        throw new DomainException('checkout_original_attempt_conflict');
    $context=json_decode((string)$pay['checkout_draft_context'],true,32,JSON_THROW_ON_ERROR);
    $freeCommercial=achbotCheckoutZeroAuthorizedLocked($db,$pay,$context);
    if (!achbotPayUxUnclaimedDraftUsable($db,$pay,true) ||
        ((int)$pay['price']<0 || ($method!=='wallet' && (int)$pay['price']===0)) || !preg_match('/\A[A-Za-z0-9_-]{1,50}\z/D',$pay['hash_id']))
        throw new DomainException('checkout_draft_unavailable');
    if (!$freeCommercial) {
        achbotCheckoutPolicyRequireAllowed(achbotCheckoutPolicyDecisionLocked(
            $db,$uid,$pay['type'],(int)$pay['price'],$states,$method,time()));
    }
    if (achbotProviderRow($db,'SELECT id FROM service_effects WHERE pay_row_id=? LIMIT 1 FOR UPDATE','i',[$id]))
        throw new DomainException('checkout_historical_effect_pending');
    // The owner and original pay row are already locked. A missing attempt
    // alone cannot authorize new funding when an orphaned credit/receipt/
    // service/report journal still identifies this payment.
    if ($pay['checkout_operation_id']===null && !achbotPayUxDraftWithoutEvidence($db,$id,$uid))
        throw new DomainException('checkout_draft_unavailable');
    if ($pay['type']==='INCREASE_WALLET') {
        if ($method==='wallet' || $pay['checkout_operation_id']!==null)
            throw new DomainException('checkout_topup_method_invalid');
        return ['topup'=>true];
    }
    // New service admission must be able to journal and protect its original
    // result before taking money. Existing issued receipts remain creditable
    // independently of service readiness.
    require_once __DIR__.'/ServiceDelivery.php';
    require_once __DIR__.'/FollowupOutbox.php';
    require_once __DIR__.'/../Services/EditFinalization.php';
    if (!achbotServiceDeliverySchemaReady($db) || !achbotFollowupSchemaReady($db) ||
        !achbotServiceMutationSchemaReady($db) || !achbotAddonSchema($db))
        throw new RuntimeException('checkout_service_schema_unavailable');
    if ($pay['type']==='BUY_SUB') {
        require_once __DIR__.'/../Subscription/ServerDisplaySettings.php';
        achbotRequireServerDisplay($db,(int)$pay['server_id'],achbotProviderType($db,(int)$pay['server_id']));
    }
    $q=achbotCheckoutDraftRequestLocked($db,$pay,$states);
    if ($pay['checkout_operation_id']!==null) {
        [$op]=achbotCheckoutOriginalCommandLocked($db,$pay);
        if ($op['stage']!=='awaiting_funds') throw new DomainException('checkout_original_command_closed');
        return ['existing'=>(int)$op['id']];
    }
    $local=achbotServiceLocalTargetLocked($db,$uid,$q,true);
    if ($method!=='wallet' && $q['kind']==='BUY' && (int)$local['capacity']<$q['quantity'])
        throw new DomainException('checkout_capacity_unavailable');
    $target=$local['identity'];
    $adapter=achbotProviderDefinition($target['provider']);
    if (!isset($adapter['service_checkout_pin']) ||
        !($adapter['service_checkout_pin'])($pay,$target,$q))
        throw new DomainException('checkout_original_target_changed');
    return ['request'=>$q,'target'=>$target];
}

/** First admission repeats all local checks under the actual money lock.
 * A preliminary observation never confers permission to issue. */
function achbotCheckoutAdmitDraftLocked(mysqli $db,array $pay,string $method,?array $subject=null,?string $network=null): ?int {
    $uid=(int)$pay['user_id'];$id=(int)$pay['id'];
    $original=$pay;
    $pay=achbotServicePaymentSelectLocked($db,$pay,$method,$network);
    $plan=achbotCheckoutAdmissionPlanLocked($db,$pay,$method);
    if (!empty($plan['topup'])) {
        require_once __DIR__.'/WalletPromotions.php';
        achbotWalletTopupAdmitLocked($db,$pay,time(),$method,$network);
        return null;
    }
    if (isset($plan['existing'])) return $plan['existing'];
    $q=$plan['request'];$target=$plan['target'];
    require_once __DIR__.'/Discounts.php';
    if (($subject['pay_id']??null)!==$id || ($subject['hash']??null)!==$pay['hash_id']) $subject=null;
    if ($q['kind']==='RENEW' || achbotPromotionHasSubjectConditions($q))
        achbotServiceSubjectContextLocked($db,$uid,$q,$target,$subject,true,achbotPromotionHasSubjectConditions($q));
    $facts=achbotDiscountRevalidateLocked($db,$pay,$q);
    if (isset($q['policy']['service_reward'])) {
        $rewardPlan=achbotProviderRow($db,'SELECT * FROM server_plans WHERE id=? FOR UPDATE','i',[$q['plan_id']]);
        if (!$rewardPlan) throw new DomainException('discount_quote_changed');
        if (!$facts) achbotCheckoutPromotionBaseLocked($db,$pay,$q,$rewardPlan);
        $facts[]=achbotServiceRewardRevalidateLocked($db,$uid,$q,$rewardPlan);
    }
    achbotServicePaymentCommitLocked($db,$original,$pay);
    $operation=achbotServiceIssueLocked($db,$uid,'checkout',(string)$id,$q);
    require_once __DIR__.'/../Broadcast/Attribution.php';
    achbotAdAttributeLocked($db,$operation,$uid,time());
    achbotDiscountHoldLocked($db,$operation,$uid,$facts);
    $s=achbotProviderStatement($db,'UPDATE pays SET checkout_operation_id=? WHERE id=? AND checkout_operation_id IS NULL','ii',[$operation,$id]);
    $n=$s->affected_rows;$s->close();
    if ($n!==1) throw new RuntimeException('checkout_command_bind_failed');
    return $operation;
}

function achbotCheckoutMode(array $pay): ?string {
    foreach (['standard','custom','renew','day','volume','topup'] as $mode)
        if (achbotCheckoutModeMatchesRequest($pay,$mode)) return $mode;
    return null;
}

function achbotCheckoutModeMatchesRequest(array $pay,string $mode): bool {
    $type=(string)($pay['type']??'');
    return match($mode) {
        'topup'=>$type==='INCREASE_WALLET',
        'renew'=>$type==='RENEW_ACCOUNT',
        'day'=>preg_match('/\AINCREASE_DAY_[1-9][0-9]*_[1-9][0-9]*\z/D',$type)===1,
        'volume'=>preg_match('/\AINCREASE_VOLUME_[1-9][0-9]*_[1-9][0-9]*\z/D',$type)===1,
        'standard'=>$type==='BUY_SUB' && (int)$pay['day']===0 && (int)$pay['volume']===0,
        'custom'=>$type==='BUY_SUB' && (int)$pay['day']>0 && (int)$pay['volume']>0,
        default=>false
    };
}

/** Staff actions address the same persisted invoice, never a subject encoded
 * in a button. Invalid or retired invoice types cannot generate approvals. */
function achbotManualApprovalCallbackData(array $pay): string {
    $hash=(string)($pay['hash_id']??'');
    if (achbotCheckoutMode($pay)===null || !preg_match('/\A[A-Za-z0-9_-]{1,50}\z/D',$hash))
        throw new DomainException('manual_review_subject_invalid');
    return 'pa_'.$hash;
}

/** Resolve only a first, exact owner-bound renewal draft. A missing or
 * ambiguous row and any existing original skip optional observation. */
function achbotCheckoutSubjectObservation(mysqli $db,int $uid,string $hash,string $method,?int $payId=null,?string $network=null): ?array {
    $sql='SELECT * FROM pays WHERE hash_id=? AND user_id=?';
    $types='si';$values=[$hash,$uid];
    if ($payId!==null) {$sql.=' AND id=?';$types.='i';$values[]=$payId;}
    $s=achbotProviderStatement($db,$sql.' LIMIT 2',$types,$values);
    $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
    if (count($rows)!==1) return null;
    $p=$rows[0];$id=(int)$p['id'];
    if ($p['checkout_operation_id']!==null || !achbotPayUxCurrentDraft($p) ||
        !achbotPayUxUnclaimedDraftUsable($db,$p)) return null;
    $route=achbotCheckoutMode($p);
    if (!in_array($route,['renew','day','volume'],true)) return null;
    if ($route!=='renew') {
        $context=json_decode((string)$p['checkout_draft_context'],true);
        if (!is_array($context)) return null;
        if (!isset($context['service_offers'])&&!achbotPromotionQuoteHasSubjectObservation(['policy'=>$context],$route)) return null;
    }
    if (achbotProviderRow($db,'SELECT id FROM payment_attempts WHERE pay_row_id=? LIMIT 1','i',[$id])) return null;
    // A missing required evidence key already denies the actual command.
    // Do not start even an optional provider read for that rejected path.
    try {achbotPaymentEvidenceKey();} catch (RuntimeException $e) {return null;}
    // Validate the same owner-bound draft, monetary method, zero-price
    // authorization, current local offer and physical pin as actual
    // admission. Release the brief SQL locks before any optional I/O.
    // A normal refusal is handled by the actual admission path, with
    // its existing error contract. No effects are reserved in preflight.
    if (!achbotAddonBeginRangeTransaction($db)) throw new RuntimeException('checkout_subject_preflight_begin');
    try {
        $current=achbotCheckoutPayLocked($db,$id,$uid);
        if (!hash_equals($hash,(string)$current['hash_id']) ||
            $current['checkout_operation_id']!==null) return null;
        $selected=achbotServicePaymentSelectLocked($db,$current,$method,$network);
        $context=json_decode((string)$selected['checkout_draft_context'],true,32,JSON_THROW_ON_ERROR);
        if ($route!=='renew'&&!achbotPromotionQuoteHasSubjectObservation(['policy'=>$context],$route)) return null;
        $plan=achbotCheckoutAdmissionPlanLocked($db,$selected,$method);
        if (!isset($plan['target'],$plan['request']['order_id'])) return null;
        $orderId=$plan['request']['order_id'];
    } catch (DomainException $e) {return null;}
    finally {$db->rollback();}
    $handle=achbotServiceSubjectObserve($db,$uid,$orderId);
    return $handle===null?null:$handle+['pay_id'=>$id,'hash'=>$hash];
}

/** The actual customer wallet callback: exact owner and original invoice,
 * optional read-only observation before money locks, one debit and capacity
 * reservation. Replay reads the original funded command. */
function achbotCheckoutWallet(mysqli $db,string $hash,int $actor,array $states): array {
    achbotPaymentEvidenceRequireAutocommit($db);
    achbotCheckoutRequireSchema($db);
    // The preliminary observation is not admission authority. All first
    // admissions revalidate under owner/pay locks and RR.
    $subject=achbotCheckoutSubjectObservation($db,$actor,$hash,'wallet');
    try {
        if (!achbotAddonBeginRangeTransaction($db)) throw new RuntimeException('checkout_wallet_begin');
        $owner=achbotWalletLockOwnerLocked($db,$actor);
        $s=achbotProviderStatement($db,'SELECT * FROM pays WHERE hash_id=? AND user_id=? LIMIT 2 FOR UPDATE','si',[$hash,$actor]);
        $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
        $pay=count($rows)===1?$rows[0]:null;
        $mode=$pay?achbotCheckoutMode($pay):null;
        if ($mode===null || $mode==='topup')
            throw new DomainException('checkout_draft_unavailable');
        $id=(int)$pay['id'];
        $attempt=achbotProviderRow($db,'SELECT * FROM payment_attempts WHERE pay_row_id=? FOR UPDATE','i',[$id]);
        if ($attempt) throw new DomainException('checkout_original_attempt_conflict');
        if ($pay['checkout_operation_id']!==null && $pay['state']==='paid_with_wallet') {
            [$op]=achbotCheckoutOriginalCommandLocked($db,$pay);
            if (($op['resolution_kind']??null)!==null) {
                $db->rollback();
                return ['status'=>'request_invalidated','wallet'=>$owner['wallet'],'price'=>(int)$pay['price']];
            }
            if (achbotServiceFundLocked($db,$actor,(int)$op['id'])!=='already_funded')
                throw new RuntimeException('checkout_wallet_projection_invalid');
            $db->rollback();
            return ['status'=>'already_funded','operation'=>(int)$op['id'],'stage'=>$op['stage']];
        }
        $operation=achbotCheckoutAdmitDraftLocked($db,$pay,'wallet',$subject);
        if ($operation===null) throw new DomainException('checkout_topup_method_invalid');
        $fund=achbotServiceFundLocked($db,$actor,$operation);
        if ($fund!=='funded') {
            $selected=achbotCheckoutPayLocked($db,$id,$actor);
            $db->rollback(); // decline is not a claim on another method
            return ['status'=>$fund,'wallet'=>$owner['wallet'],'price'=>(int)$selected['price'],'mode'=>$mode];
        }
        $s=achbotProviderStatement($db,"UPDATE pays SET state='paid_with_wallet' WHERE id=? AND checkout_operation_id=?",'ii',[$id,$operation]);
        $n=$s->affected_rows;$s->close();
        if ($n!==1) throw new RuntimeException('checkout_wallet_projection_write');
        require_once __DIR__.'/ServiceReports.php';
        [$op,$quote]=achbotServiceReadLocked($db,$actor,$operation);
        achbotServiceStageFundingReportLocked($db,$op,$quote,null);
        if (!$db->commit()) throw new RuntimeException('checkout_wallet_commit');
        return ['status'=>'funded','operation'=>$operation,'stage'=>'funded'];
    } catch (Throwable $e) {$db->rollback();throw $e;}
    finally {achbotServiceSubjectRelease($db,$subject);}
}
