<?php
/** Current discount redemption and shared catalogue policy. */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__ . '/../../messages/loader.php'; // ACHBOT_TEXT_CATALOG
require_once __DIR__.'/PromotionRules.php';


/** One current non-consuming application transaction. Consumption by another eligible
 * buyer is not itself a conflict. When a conversational editor is supplied,
 * its exact ownership and terminal state share this commit. */
function achbotDiscountApplyCode(mysqli $db,int $id,string $code,int $actor,array $states,?array $editor=null,?string $expectedHash=null,$update=null): array {
    require_once __DIR__.'/CheckoutAdmission.php';
    require_once __DIR__.'/../Telegram/Conversation.php';
    $begun=false;$subject=null;$result=['success'=>false,'reason'=>'invalid_draft','view'=>null];
    try {
        achbotCheckoutRequireSchema($db);
        achbotDiscountRequireStorage($db);
        achbotPaymentEvidenceRequireAutocommit($db);
        $pre=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? AND user_id=?','ii',[$id,$actor]);
        if ($pre && ($expectedHash===null || hash_equals($pre['hash_id'],$expectedHash)) &&
            $pre['checkout_operation_id']===null && achbotPayUxCurrentDraft($pre) &&
            achbotPayUxUnclaimedDraftUsable($db,$pre) && (int)$pre['order_id']>0) {
            $rule=achbotDiscountResolveCode($db,$code,false);
            $terms=$rule===null?null:achbotPromotionTerms($rule,time());
            if (($terms!==null && achbotPromotionNeedsSubjectObservation($terms,achbotCheckoutMode($pre)??'')) ||
                achbotPromotionQuoteNeedsSubjectContext($db,achbotCheckoutMode($pre)??'',time(),true))
                $subject=achbotServiceSubjectObserve($db,$actor,(int)$pre['order_id']);
        }
        if (!$db->begin_transaction()) throw new RuntimeException('discount_begin_failed');
        $begun=true;
        $ownedEditor=null;
        if ($editor!==null) {
            if (($editor['step']??null)!=='discountCheckout_'.$id)
                throw new DomainException('discount_editor_changed');
            $ownedEditor=\AchBot\Telegram\Conversation\lockEditor($db,$actor,$editor);
            if ($update!==null && !\AchBot\Telegram\Conversation\editorAcceptsUpdate($ownedEditor,$actor,$update))
                throw new DomainException('discount_editor_changed');
        } else achbotPayUxLockDraftOwner($db,$actor);
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? AND user_id=? FOR UPDATE','ii',[$id,$actor]);
        if ($pay && ($expectedHash===null || hash_equals($pay['hash_id'],$expectedHash))) {
            try {$view=achbotCheckoutDraftViewLocked($db,$pay,$actor,$states,$subject,true);}
            catch (DomainException $e) {$view=null;}
            if ($view!==null && empty($view['context']['discount_applied'])) {
                // Resolve all non-archived matches before checking eligibility.
                // Ambiguous historical names never pick a rule based on status.
                // Do not lock every row through an unindexed code scan.
                $discount=achbotDiscountResolveCode($db,$code,true);
                $price=(int)$pay['price'];
                $result=['success'=>false,'reason'=>'discount_not_found','price'=>$price,'view'=>$view];
                if (achbotDiscountCodeAvailable($discount,time()))
                    $result=achbotDiscountApplyLocked($db,$pay,$view,$discount,$actor);
                if (!$result['success'])
                    $result['view']=array_replace($result['view'],achbotCheckoutDraftPaymentProjectionLocked($db,$pay,$actor));
            }
        }
        if ($ownedEditor!==null)
            \AchBot\Telegram\Conversation\writeEditorLocked($db,$ownedEditor,'none',null,$update);
        if (!$db->commit()) throw new RuntimeException('discount_commit_unknown');
        $begun=false;
        return $result;
    } catch (Throwable $e) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        if ($e instanceof DomainException && in_array($e->getMessage(),
            ['discount_editor_changed','conversation_editor_changed','conversation_actor_unverified'],true))
            return ['success'=>false,'reason'=>'stale_editor','view'=>null];
        if (!($e instanceof DomainException))
            achbotDiagnosticEvent('achbot.finance.discount_deferred',
                ['pay_id'=>$id,'actor_id'=>$actor]+achbotDiagnosticLocalFailure($e),'warning');
        return ['success'=>false,'reason'=>'unconfirmed','view'=>null];
    } finally {achbotServiceSubjectRelease($db,$subject);}
}

/** Coupon code resolution shares actual Checkout's ambiguity policy. */
function achbotDiscountResolveCode(mysqli $db,string $code,bool $locked): ?array {
    $q=achbotProviderStatement($db,"SELECT id FROM discounts WHERE hash_id=? AND rule_mode='coupon'
        AND archived_at IS NULL LIMIT 2",'s',[$code]);
    $locators=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    return count($locators)===1?achbotProviderRow($db,
        "SELECT * FROM discounts WHERE id=? AND hash_id=? AND rule_mode='coupon'".($locked?' FOR UPDATE':''),'is',
        [(int)$locators[0]['id'],$code]):null;
}

/** The original explicit-code admission gate, shared by observation. */
function achbotDiscountCodeAvailable(?array $rule,int $now): bool {
    return $rule!==null && $rule['archived_at']===null && (int)$rule['is_active']===1 &&
        ((int)$rule['expire_date']===0 || (int)$rule['expire_date']>$now) &&
        ((int)$rule['expire_count']===-1 || (int)$rule['expire_count']>0);
}

/** Coupon selection is explicit and stacking requires both policies. */
function achbotDiscountCouponTerms(array $rule,?array $campaign,int $now,?string &$reason): ?array {
    $terms=achbotPromotionTerms($rule,$now);
    if ($terms===null) {$reason='discount_not_found';return null;}
    if ($campaign!==null && !achbotPromotionCanStack($campaign,$terms)) {
        $reason='discount_campaign_incompatible';return null;
    }
    return $terms;
}

/** Original owner, quote and discount are already locked. No messaging or
 * independent transaction; evaluate current policy, counters and quote. */
function achbotDiscountApplyLocked(mysqli $db,array $pay,array $view,array $discount,int $actor): array {
    $terms=achbotPromotionTerms($discount,time());
    if (achbotServicePaymentDraftOffers($pay)!==null || isset($view['context']['service_reward']) ||
        achbotPromotionActiveCandidates($db,time(),'reward') || achbotPromotionConfigNeedsPayment($terms['config']??[]))
        return achbotDiscountApplyPaymentChoicesLocked($db,$pay,$view,$discount,$actor);
    $price=achbotPromotionCouponBase($view['context'],(int)$pay['price']);
    $result=['success'=>false,'price'=>(int)$pay['price'],'view'=>$view];
    $now=time();$campaign=$view['context']['campaign']??null;$reason=null;
    $terms=achbotDiscountCouponTerms($discount,$campaign,$now,$reason);
    if ($terms===null) return $result+['reason'=>$reason];
    $q=array_replace($view['quote'],achbotPromotionOriginalQuoteUnits($view['quote']));
    $q['price']=$price;
    $reason=null;
    $fact=achbotPromotionEvaluateLocked($db,$discount,$actor,$q,$view['plan'],$now,false,$reason);
    if ($fact===null) return $result+['reason'=>$reason,'minimum'=>$terms['min']];
    $value=$fact['saving'];$newPrice=$price-$value;
    $q['policy']['discounts']=[$fact];
    try {achbotServiceQuoteRequest(achbotPromotionApplyQuoteUnits($q));}
    catch (DomainException|InvalidArgumentException $e) {return $result+['reason'=>'discount_not_for_service'];}
    $projection=achbotCheckoutPaymentProjectionLocked($db,$actor,$pay['type'],$newPrice);
    if ($newPrice>0 && !$projection['payment_methods']) return $result+['reason'=>'discount_no_monetary_method'];
    $facts=[$fact];
    if (($view['context']['discounts']??null)!==$facts) {
        $view['context']['discounts']=$facts;
        $view=achbotDiscountWriteDraftLocked($db,$pay,$view,$newPrice,$projection['payment_methods']);
    }
    $view=array_replace($view,$projection);
    return ['success'=>true,'reason'=>'applied','price'=>$newPrice,'view'=>$view,'discount_value'=>$value,
        'bonus_days'=>achbotUnitWholeDelta($fact['days']??0,$fact['base_days']??0,'days'),
        'bonus_volume'=>achbotUnitWholeDelta($fact['volume']??0,$fact['base_volume']??0,'volume')];
}

/** Apply one explicitly entered code to the already shown campaign
 * alternatives. A choice not qualifying for this code retains its original
 * campaign and ordinary method. Every payable amount is shown before issue. */
function achbotDiscountApplyPaymentChoicesLocked(mysqli $db,array $pay,array $view,array $discount,int $actor): array {
    $old=achbotServicePaymentDraftOffers($pay);
    $base=achbotPromotionBasePrice($view['context'],(int)$pay['price']);
    $choices=achbotPromotionPaymentChoices(false);
    $old??=array_fill_keys(array_keys($choices),achbotServicePaymentOfferFields($view['context']['campaign']??null,$view['context']['discounts'][0]??null));
    $choices=array_intersect_key($choices,$old);
    $q=array_replace($view['quote'],achbotPromotionOriginalQuoteUnits($view['quote']));
    $result=['success'=>false,'price'=>(int)$pay['price'],'view'=>$view];
    $now=time();$offers=[];$memo=[];$reason='discount_not_for_service';
    foreach ($choices as $key=>$payment) {
        $campaign=$old[$key]['campaign'];$offers[$key]=achbotServicePaymentOfferFields($campaign);
        $why=null;$terms=achbotDiscountCouponTerms($discount,$campaign,$now,$why);
        if ($terms===null) {$reason=$why;continue;}
        $price=$base-($campaign['saving']??0);
        $candidate=array_replace($q,['price'=>$price,'_payment'=>$payment]);
        $dependent=achbotPromotionConfigNeedsPayment($terms['config']??[]);
        $memoKey=(string)$price.($dependent?':'.$key:'');
        if (!array_key_exists($memoKey,$memo)) {
            $fact=achbotPromotionEvaluateLocked($db,$discount,$actor,$candidate,$view['plan'],$now,false,$why);
            $memo[$memoKey]=[$fact,$why];
        }
        [$fact,$why]=$memo[$memoKey];
        if ($fact===null) {$reason=$why;continue;}
        if (!achbotServicePaymentOfferUsable(achbotServicePaymentOfferFields($campaign,$fact),$base,$payment)) continue;
        try {achbotPromotionProjectUnits($q,array_values(array_filter([$campaign,$fact])),$now);}
        catch (DomainException|InvalidArgumentException $e) {continue;}
        $offers[$key]['coupon']=$fact;
    }
    $offers=achbotServicePaymentRewardOffersLocked($db,$actor,array_replace($q,['price'=>$base]),$view['plan'],$now,$offers);
    [$context,$price]=achbotServicePaymentOfferContext($view['context'],$base,$offers);
    $projected=$pay;$projected['price']=$price;$projected['checkout_draft_context']=achbotServiceJson($context);
    $projection=achbotCheckoutDraftPaymentProjectionLocked($db,$projected,$actor);
    $applicable=[];
    foreach ($choices as $key=>$payment) {
        $fact=$offers[$key]['coupon'];if ($fact===null) continue;
        $available=$projection['payment_networks'];
        $isAvailable=($price===0&&!isset($context['service_offers'])&&$payment['method']==='wallet')||
            (isset($available[$payment['method']])&&($payment['network']===null||in_array($payment['network'],$available[$payment['method']],true)));
        if ($isAvailable) $applicable[]=$fact;
    }
    if (!$applicable) {
        foreach ($offers as $offer) if ($offer['coupon']!==null) {$reason='discount_no_monetary_method';break;}
        return $result+['reason'=>$reason,'minimum'=>achbotPromotionTerms($discount,$now)['min']??0];
    }
    if ($view['context']!==$context) {
        $view['context']=$context;
        $view=achbotDiscountWriteDraftLocked($db,$pay,$view,$price,$projection['payment_methods']);
    }
    $fact=$applicable[0];
    return ['success'=>true,'reason'=>'applied','price'=>$price,'view'=>array_replace($view,$projection),
        'conditional'=>isset($context['service_offers']),'discount_value'=>$fact['saving'],
        'bonus_days'=>achbotUnitWholeDelta($fact['days']??0,$fact['base_days']??0,'days'),
        'bonus_volume'=>achbotUnitWholeDelta($fact['volume']??0,$fact['base_volume']??0,'volume')];
}

/** Unadmitted quote replacement rotates its payment reference: old payment
 * callbacks/hosted links cannot silently authorize the changed amount. */
function achbotDiscountWriteDraftLocked(mysqli $db,array $pay,array $view,int $price,array $methods): array {
    // Restore the original purchased units before applying the current
    // rules. Replacing/removing a coupon must not retain its old gift.
    $quote=array_replace($view['quote'],achbotPromotionOriginalQuoteUnits($view['quote']));
    $quote['price']=$price;
    if (isset($view['context']['campaign'])) $quote['policy']['campaign']=$view['context']['campaign'];
    else unset($quote['policy']['campaign']);
    if (isset($view['context']['discounts'])) $quote['policy']['discounts']=$view['context']['discounts'];
    else unset($quote['policy']['discounts']);
    if (isset($view['context']['service_reward'])) $quote['policy']['service_reward']=$view['context']['service_reward'];
    else unset($quote['policy']['service_reward']);
    $quote=achbotServiceQuoteRequest(achbotPromotionApplyQuoteUnits($quote));
    $context=achbotServiceJson($view['context']);
    $hash=bin2hex(random_bytes(16));
    $q=achbotProviderStatement($db,'UPDATE pays SET price=?,checkout_draft_context=?,hash_id=?
        WHERE id=? AND checkout_operation_id IS NULL','issi',[$price,$context,$hash,(int)$pay['id']]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1) throw new RuntimeException('discount_draft_write');
    $pay['price']=$price;$pay['checkout_draft_context']=$context;$pay['hash_id']=$hash;
    $view['pay']=$pay;$view['quote']=$quote;$view['payment_methods']=$methods;
    $view['quote']['policy']['checkout']['hash']=$hash;
    $view['quote']['policy']['checkout']['fingerprint']=achbotCheckoutDraftFingerprint($pay);
    return $view;
}

function achbotDiscountRemove(mysqli $db,int $id,int $uid,array $states,string $hash): ?array {
    $begun=false;$subject=null;
    try {
        $pre=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? AND user_id=?','ii',[$id,$uid]);
        if ($pre && $pre['hash_id']===$hash && $pre['checkout_operation_id']===null &&
            (int)$pre['order_id']>0 && achbotPromotionQuoteNeedsSubjectContext($db,achbotCheckoutMode($pre)??'',time(),true))
            $subject=achbotServiceSubjectObserve($db,$uid,(int)$pre['order_id']);
        if (!$db->begin_transaction()) throw new RuntimeException('discount_remove_begin');
        $begun=true;achbotPayUxLockDraftOwner($db,$uid);
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? AND user_id=? FOR UPDATE','ii',[$id,$uid]);
        if (!$pay || $pay['hash_id']!==$hash) throw new DomainException('discount_draft_changed');
        $view=achbotCheckoutDraftViewLocked($db,$pay,$uid,$states,$subject,true);
        $offers=achbotServicePaymentDraftOffers($pay);
        if (!achbotServicePaymentDraftHasCoupon($pay)) throw new DomainException('discount_draft_changed');
        if ($offers!==null || isset($view['context']['service_reward']) || achbotPromotionActiveCandidates($db,time(),'reward')) {
            $base=achbotPromotionBasePrice($view['context'],(int)$pay['price']);
            $offers??=array_fill_keys(array_keys(achbotPromotionPaymentChoices(false)),
                achbotServicePaymentOfferFields($view['context']['campaign']??null,$view['context']['discounts'][0]??null));
            foreach ($offers as &$offer) $offer['coupon']=null;
            unset($offer);
            $q=array_replace($view['quote'],achbotPromotionOriginalQuoteUnits($view['quote']),['price'=>$base]);
            $offers=achbotServicePaymentRewardOffersLocked($db,$uid,$q,$view['plan'],time(),$offers);
            [$view['context'],$price]=achbotServicePaymentOfferContext($view['context'],$base,$offers);
        } else {
            $f=$view['context']['discounts'][0];
            unset($view['context']['discounts']);$price=$f['base'];
        }
        $projected=$pay;$projected['price']=$price;$projected['checkout_draft_context']=achbotServiceJson($view['context']);
        $projection=achbotCheckoutDraftPaymentProjectionLocked($db,$projected,$uid);
        $view=array_replace(achbotDiscountWriteDraftLocked($db,$pay,$view,$price,$projection['payment_methods']),$projection);
        if (!$db->commit()) throw new RuntimeException('discount_remove_commit');
        return $view;
    } catch (Throwable $e) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        if (!($e instanceof DomainException)) achbotDiagnosticEvent('achbot.finance.discount_remove_deferred',
            ['pay_id'=>$id,'actor_id'=>$uid]+achbotDiagnosticLocalFailure($e),'warning');
        return null;
    } finally {achbotServiceSubjectRelease($db,$subject);}
}

/** Definitive check after current subject/plan locks, before a new command
 * can issue. A previously issued original never re-enters this path. */
function achbotDiscountRevalidateLocked(mysqli $db,array $pay,array &$q): array {
    if (!achbotDiscountQuoteFacts(['request'=>$q])) return [];
    $plan=achbotProviderRow($db,'SELECT * FROM server_plans WHERE id=? FOR UPDATE','i',[$q['plan_id']]);
    if (!$plan) throw new DomainException('discount_quote_changed');
    achbotCheckoutPromotionBaseLocked($db,$pay,$q,$plan);
    return achbotPromotionRevalidateLocked($db,(int)$pay['user_id'],$q,$plan);
}

// END Apply Discount
/** Shared ordered rule browser for management and historical reporting. */
function achbotPromotionRulePage(mysqli $db,string $mode,int $page,?string $search,?bool $archived): array {
    $where="rule_mode=?";$types='s';$params=[$mode];
    if ($archived!==null) $where.=" AND ".($archived?'archived_at IS NOT NULL':'archived_at IS NULL');
    if ($search!==null) {
        $pattern='%'.strtr($search,['!'=>'!!','%'=>'!%','_'=>'!_']).'%';
        $where.=" AND (COALESCE(title,'') LIKE ? ESCAPE '!' OR CAST(id AS CHAR)=?";
        $types.='ss';array_push($params,$pattern,\AchBot\Presentation\Text\decimalDigits(trim($search)));
        if (in_array($mode,['coupon','gift'],true)) {$where.=" OR hash_id LIKE ? ESCAPE '!'";$types.='s';$params[]=$pattern;}
        $where.=')';
    }
    $total=(int)achbotProviderRow($db,"SELECT COUNT(*) AS c FROM discounts WHERE $where",$types,$params)['c'];
    $pages=max(1,(int)ceil($total/20));$page=max(1,min($page,$pages));
    $order=in_array($mode,['topup','reward'],true)?'priority DESC,id ASC':'id DESC';
    $q=achbotProviderStatement($db,"SELECT * FROM discounts WHERE $where ORDER BY $order LIMIT ?,20",
        $types.'i',[...$params,($page-1)*20]);
    $list=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    return [$list,$page,$pages];
}
function achbotCouponListView(mysqli $db,int $page,?string $search=null,?string $token=null,bool $archived=false): array {
    require_once __DIR__.'/PromotionEditor.php';
    [$list,$page,$pages]=achbotPromotionRulePage($db,'coupon',$page,$search,$archived);
    $keys=[];$now=time();$marker=$token??($archived?'a':'n');
    foreach ($list as $r) {
        $id=(int)$r['id'];$active=(int)$r['is_active'];
        $label=achbotPromotionListLabel('✏️ '.$r['hash_id'],achbotPromotionAdminHealth($db,$r,$now));
        $detail=achbotPromotionButton($label,'promoO_coupon_'.$id.'_'.$page.'_'.$marker);
        if ($archived) {$keys[]=[$detail];continue;}
        $toggle=$token===null?'toggleDiscount'.$id.'_'.$active.'_'.$r['admin_state_token'].'_'.$page:
            'promoCT_'.$id.'_'.$active.'_'.$r['admin_state_token'].'_'.$page.'_'.$token;
        $keys[]=[achbotPromotionButton(achbotMessage('payment.coupons.copy_short'),'copyHashId'.$id),$detail,
            achbotPromotionButton(achbotMessage($active?'payment.coupons.pause_short':'payment.coupons.resume_short'),$toggle)];
    }
    $prefix=$token!==null?'promoSearchPage_'.$token.'_':($archived?'discount_codes_archived_':'discount_codes_');
    $paging=[];
    if ($page>1) $paging[]=achbotPromotionButton(achbotMessage('payment.promotions.previous_page'),$prefix.($page-1));
    if ($page<$pages) $paging[]=achbotPromotionButton(achbotMessage('payment.promotions.next'),$prefix.($page+1));
    if ($paging) $keys[]=$paging;
    if (!$archived) $keys[]=[achbotPromotionButton(achbotMessage('payment.coupons.create'),'promoEdit_coupon_0_'.$page.'_'.$marker)];
    $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.search'),'promoSearch_'.($archived?'archived_':'').'coupon')];
    if ($search!==null) $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.search_reset'),$archived?'discount_codes_archived':'discount_codes')];
    if (!$archived) {
        $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.drafts'),'promoCouponDrafts')];
        $keys[]=[achbotPromotionButton(achbotMessage('payment.discounts.admin_archived'),'discount_codes_archived')];
    }
    $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.back'),$archived?'discount_codes':'promoHome')];
    $title=achbotMessage($archived?'payment.discounts.admin_archived':'payment.promotions.coupons');
    if (!$archived) $title.="\n\n".achbotMessage('payment.coupons.list_help');
    if (!$list) $title.="\n".achbotMessage($search!==null?'payment.coupons.list_no_match':'payment.coupons.list_empty');
    if ($pages>1) $title.="\n".achbotMessage('payment.discounts.get_discount_code_keys.button.b5534c44c8',['page'=>$page,'totalPages'=>$pages]);
    if ($search!==null) {
        $fixed=$title."\n".achbotMessageHtml('payment.promotions.search_results',['query'=>'']);
        $title.="\n".achbotMessageHtml('payment.promotions.search_results',['query'=>achbotPromotionLiteralExcerpt($search,achbotPromotionMessageRoom($fixed))]);
    }
    return [$title,achbotPromotionKeyboard($keys)];
}

