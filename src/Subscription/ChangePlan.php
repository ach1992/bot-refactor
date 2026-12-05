<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/AccountDetails.php';
require_once __DIR__.'/../Purchase/Core.php';
require_once __DIR__.'/../Admin/Access.php';
require_once __DIR__.'/../Telegram/Conversation.php';

/** Both existing detail menus have the same Change Plan button. Their actual
 * authenticated bot keyboard proves the originating context. A legacy
 * confirmation menu did not record that context; preserve its prior current
 * actor/role semantics only for that actual keyboard. */
function achbotChangePlanSourceContext(object $source,int $orderId,string $phase): ?string {
    $callbacks=[];
    foreach ($source->reply_markup->inline_keyboard??[] as $row)
        foreach ($row as $button) if (is_string($button->callback_data??null))
            $callbacks[]=$button->callback_data;
    if ($phase==='open') {
        $admin=in_array('managePanel',$callbacks,true);
        $customer=in_array('changeAgentOrder1',$callbacks,true) || in_array('changeOrdersPage1',$callbacks,true);
    } else {
        $admin=in_array('changePlanBack_'.$orderId.'_a',$callbacks,true);
        $customer=in_array('changePlanBack_'.$orderId.'_c',$callbacks,true);
        if (!$admin && !$customer && $phase==='confirm' && in_array('mainMenu',$callbacks,true)) return 'legacy';
    }
    return $admin===$customer?null:($admin?'a':'c');
}

/** Existing-service catalogue eligibility, not the BUY-only catalogue.
 * Keep inactive/missing purchase-category records from becoming a new
 * exclusion for a valid renewal plan. Group by the actual category ID. */
function achbotChangePlanKeyboard(mysqli $db,array $order,array $states,string $context): array {
    $ownerRows=achbotProviderStatement($db,'SELECT is_agent,discount_percent FROM users WHERE userid=? LIMIT 2',
        'i',[(int)$order['userid']]);
    $owners=$ownerRows->get_result()->fetch_all(MYSQLI_ASSOC);$ownerRows->close();
    if (count($owners)!==1) throw new DomainException('plan_owner_unavailable');
    $q=achbotProviderStatement($db,'SELECT id FROM server_plans WHERE server_id=? AND active=1 AND price>0 ORDER BY id',
        'i',[(int)$order['server_id']]);
    $ids=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    $groups=[];$orderId=(int)$order['id'];
    foreach ($ids as $row) {
        $planId=(int)$row['id'];
        $plan=achbotPaidPlanForOrder($db,$order,$planId,allowUnlimitedVolume:true);
        if ($plan===null) continue;
        $cat=(int)$plan['catid'];
        if (!isset($groups[$cat])) {
            $category=achbotProviderRow($db,'SELECT title FROM server_categories WHERE id=?','i',[$cat]);
            $name=trim((string)($category['title']??''));
            $groups[$cat]=['heading'=>$name!==''?$category['title']:
                achbotMessage('purchase.catalogue.context_unknown').' (#'.$cat.')','rows'=>[]];
        }
        [$price]=achbotAgencyPrice($owners[0],$states,$planId,(int)$order['server_id'],(int)$plan['price']);
        $groups[$cat]['rows'][]=[['text'=>$plan['title'].' - '.achbotPurchaseCardMoney($price),
            'callback_data'=>'confirmChangePlan_'.$orderId.'_'.$planId]];
    }
    ksort($groups,SORT_NUMERIC);
    $rows=[];
    foreach ($groups as $group) {
        $rows[]=[['text'=>$group['heading'],'callback_data'=>'wizwizch']];
        array_push($rows,...$group['rows']);
    }
    $hasPlans=$rows!==[];
    $rows[]=[['text'=>achbotMessage('legacy_buttons.back_button'),'callback_data'=>'changePlanBack_'.$orderId.'_'.$context]];
    return ['has_plans'=>$hasPlans,'keys'=>json_encode(['inline_keyboard'=>$rows],JSON_THROW_ON_ERROR)];
}

function achbotChangePlanRoute(mysqli $db,$update,string $data,array $states,int $actorId,int $primary): void {
    if (!preg_match('/\A(?:changePlan_([1-9][0-9]{0,9})|confirmChangePlan_([1-9][0-9]{0,9})_([1-9][0-9]{0,9})|changePlanBack_([1-9][0-9]{0,9})_([ac]))\z/D',
            $data,$m,PREG_UNMATCHED_AS_NULL)) return;
    $orderId=(int)($m[1]??$m[2]??$m[4]);$newPlanId=(int)($m[3]??0);
    $phase=$m[1]!==null?'open':($m[2]!==null?'confirm':'back');
    $source=\AchBot\Telegram\Conversation\source($update,$actorId,true);
    $context=$source && \AchBot\Telegram\Conversation\verifiedCallback($update,$actorId,$source->message_id)?
        achbotChangePlanSourceContext($source,$orderId,$phase):null;
    try {
        $actor=\AchBot\Subscription\AccountDetails\currentOrderDetailActor();
        if ($actor===null || (int)$actor['userid']!==$actorId || $orderId>2147483647 ||
            $newPlanId>2147483647 || $context===null || ($phase==='back' && $context!==$m[5]))
            throw new DomainException('plan_actor_or_source_unavailable');
        $isAdmin=achbotAdminCanFor($db,$actorId,$primary,'orders');
        if ($context==='legacy') $context=$isAdmin?'a':'c';
        $order=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=? AND status=1','i',[$orderId]);
        if (!$order || ($context==='a'?!$isAdmin:(int)$order['userid']!==$actorId))
            throw new DomainException('plan_order_unavailable');
        if ($phase==='back') {
            // Navigation never consumes the commercial switch or plan
            // admission. Render the same order from its original role view.
            $detail=$context==='a'?
                \AchBot\Subscription\AccountDetails\getUserOrderDetailKeys($orderId):
                \AchBot\Subscription\AccountDetails\getOrderDetailKeys($actorId,$orderId);
            if (!is_array($detail)) throw new DomainException('plan_order_unavailable');
            \AchBot\Subscription\AccountDetails\showMessage($detail,$source->message_id,true);
            return;
        }
        if (!$isAdmin && ($states['changePlanState']??'on')!=='on')
            throw new DomainException('customer_plan_disabled');
        if ($phase==='open' && !achbotSupportsOrder($db,$orderId,null,(int)$order['userid']))
            throw new DomainException('plan_order_unavailable');
        if (!achbotOrderMayUsePaidPlan($db,$order)) {
            if ($phase==='open') {alert(achbotMessage('renewal.extensions.alert.65fc393064'),true);return;}
            throw new DomainException('plan_order_unavailable');
        }
        if ($phase==='open') {
            $catalogue=achbotChangePlanKeyboard($db,$order,$states,$context);
            $title=$catalogue['has_plans']?achbotMessage('renewal.extensions.message.143c7f81f1'):
                achbotMessage('renewal.extensions.message.655234a584');
            \AchBot\Telegram\Conversation\replaceTransient($actorId,$source->message_id,$title,$catalogue['keys']);
            return;
        }
        if (achbotPaidPlanForOrder($db,$order,$newPlanId,allowUnlimitedVolume:true)===null)
            throw new DomainException('plan_target_unavailable');
        require_once __DIR__.'/PhysicalService.php';
        $result=achbotPhysicalSelectPlan($db,$orderId,$newPlanId,$actorId,$isAdmin,paidSelection:true);
        if (!$result['success']) throw new RuntimeException($result['reason']);
    } catch (Throwable $error) {
        if (!($error instanceof DomainException)) {
            achbotDiagnosticEvent('achbot.plan.selection_deferred',['order_id'=>$orderId,
                'actor_id'=>$actorId,'action'=>$phase]+achbotDiagnosticLocalFailure($error),'warning');
        }
        alert($phase==='confirm'?achbotMessage('renewal.extensions.plan_selection_review'):
            achbotMessage('renewal.extensions.plan_selection_unavailable'),true);
        return;
    }
    achbotOperationalReportDispatch($db,$result['report_ref']);
    editText($source->message_id,achbotMessage('renewal.extensions.message.3067ddba76'));
}
