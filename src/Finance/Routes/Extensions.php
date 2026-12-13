<?php
/** AChBot current payment route and shared receipt presentation. */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__ . '/../../../messages/loader.php'; // ACHBOT_TEXT_CATALOG

require_once __DIR__ . '/../../Admin/Access.php';
if (!achbotAdminRequestAllowed(is_string($data??null)?$data:null,is_string($text??null)?$text:null,(string)($userInfo['step']??''))) {achbotAdminDeny();return;}


require_once __DIR__ . '/../PaymentLifecycle.php';
require_once __DIR__ . '/../../Purchase/AgentPricing.php';
require_once __DIR__ . '/../../Plans/Addons.php';

if(preg_match('/\AincreaseADay([1-9][0-9]{0,9})\z/D', $data, $match)){
    require_once __DIR__.'/../../Subscription/AccountDetails.php';
    $orderInfo = \AchBot\Subscription\AccountDetails\readOrderRow($connection,$match[1]);
    if (!$orderInfo || (int)$orderInfo['userid']!==(int)$from_id || !achbotSupportsOrder($connection, (int)$orderInfo['id'])) {
        alert(\achbotMessage('renewal.extensions.alert.d0779ad27d'), true);
        return;
    }

    try {
        if (achbotManagedServicePlan($connection,$orderInfo,'ADD_TIME',$botState)===null)
            throw new DomainException('managed_service_unavailable');
        achbotAddonSchema($connection);
        $addonContext=achbotAddonContext($connection,$orderInfo);
        if (!achbotOrderAddonEligibility($connection,$orderInfo,'day',$addonContext)['eligible']) {
            alert(\achbotMessage('payment.pre_payment.alert.fa55f5201f'),true);
            return;
        }
        $catalog=achbotAddonCatalog($connection,'day',$addonContext);
    } catch (Throwable $error) {
        achbotDiagnosticEvent('achbot.addon.route_deferred',[
            'order_id'=>(int)$orderInfo['id'],'server_id'=>(int)$orderInfo['server_id'],
            'action'=>'day_list']+achbotDiagnosticLocalFailure($error),'warning');
        alert(\achbotMessage('payment.pre_payment.alert.fa55f5201f'),true);
        return;
    }
    if(!$catalog){
        alert(\achbotMessage('renewal.extensions.alert.6732b29e55'));
        exit;
    }
    $keyboard = [];
    foreach ($catalog as $cat){
        if (achbotWholeServiceUnits($cat['volume'],achbotServiceDaysMax())===null) continue;
        $id = $cat['id'];
        $title = $cat['volume'];
        $price = $cat['price'];
        $price=achbotExistingServicePrice($userInfo,$botState,$orderInfo,(int)$price);
        if($price == 0) $price = \achbotMessage('labels.free_price');
        else $price = (string)$price . \achbotMessage('labels.currency_toman_suffix');
        $keyboard[] = [['text' => \achbotMessage('renewal.extensions.button.fbb9f61105', ['title' => $title, 'price' => $price]), 'callback_data' => "selectPlanDayIncrease{$match[1]}_$id"]];
    }
    $keyboard[] = [['text' => \achbotMessage('legacy_buttons.back_button'), 'callback_data' => "orderDetails{$match[1]}"]];
    editText($message_id, \achbotMessage('renewal.extensions.message.c2bde2a3e0'), json_encode([
            'inline_keyboard' => $keyboard
        ]));
}
if(preg_match('/\AselectPlanDayIncrease(?<orderId>[1-9][0-9]{0,9})_(?<dayId>[1-9][0-9]{0,9})\z/D',$data,$match)){
    $data = str_replace('selectPlanDayIncrease','',$data);
    $pid = $match['dayId'];
    $stmt = $connection->prepare("SELECT * FROM `increase_day` WHERE `id` = ?");
    $stmt->bind_param("i", $pid);
    $stmt->execute();
    $res = $stmt->get_result()->fetch_assoc();
    $stmt->close();
    $quotedUnits=$res?achbotWholeServiceUnits($res['volume'],achbotServiceDaysMax()):null;
    if ($quotedUnits===null) {alert(\achbotMessage('renewal.extensions.alert.584426a8a8'),true);return;}
    $planprice = $res['price'];

    require_once __DIR__.'/../../Subscription/AccountDetails.php';
    $orderInfo = \AchBot\Subscription\AccountDetails\readOrderRow($connection,$match['orderId']);
    if (!$orderInfo || (int)$orderInfo['userid']!==(int)$from_id || !achbotSupportsOrder($connection, (int)$orderInfo['id'])) {
        alert(\achbotMessage('renewal.extensions.alert.d0779ad27d'), true);
        return;
    }

    try {
        if (achbotManagedServicePlan($connection,$orderInfo,'ADD_TIME',$botState)===null)
            throw new DomainException('managed_service_unavailable');
        achbotAddonSchema($connection);
        $addonContext=achbotAddonContext($connection,$orderInfo);
        if (!achbotOrderAddonEligibility($connection,$orderInfo,'day',$addonContext)['eligible']) {
            alert(\achbotMessage('payment.pre_payment.alert.fa55f5201f'),true);
            return;
        }
        $res=achbotAddonOfferById($connection,'day',$addonContext,(int)$pid);
        if (!$res) throw new RuntimeException('addon_offer_not_applicable');
        $quotedUnits=$res['volume'];$planprice=$res['price'];
    } catch (Throwable $error) {
        achbotDiagnosticEvent('achbot.addon.route_deferred',[
            'order_id'=>(int)$orderInfo['id'],'server_id'=>(int)$orderInfo['server_id'],
            'action'=>'day_quote']+achbotDiagnosticLocalFailure($error),'warning');
        alert(\achbotMessage('payment.pre_payment.alert.fa55f5201f'),true);
        return;
    }

    $planprice=achbotExistingServicePrice($userInfo,$botState,$orderInfo,(int)$planprice);

    
    $hash_id = RandomString();

	
    $time = time();
    $plan_id = $orderInfo['fileid'];
	$server_id = $orderInfo['server_id'];
	$order_id = $match['orderId'];

    $type = "INCREASE_DAY_$data";
    $addonQuote=achbotAddonQuote($orderInfo,$addonContext,'day',$res,(int)$planprice);
    $stmt=$connection->prepare("INSERT INTO pays (hash_id,user_id,type,plan_id,server_id,order_id,volume,day,price,request_date,state,addon_scope_snapshot)
        VALUES (?,?,?,?,?,?,'0',?,?,?,'pending',?)");
    $stmt->bind_param("sisiiiiiis",$hash_id,$from_id,$type,$plan_id,$server_id,$order_id,$quotedUnits,$planprice,$time,$addonQuote);
    $newDraftId=achbotPayUxInsertDraft($connection,(int)$from_id,$stmt,achbotAgencyQuotePolicy($userInfo,$botState,(int)$plan_id,(int)$server_id),true,[],[],null,['route'=>'day','order_id'=>(int)$order_id]);
    $stmt->close();
    if ($newDraftId<=0) {
        alert(\achbotMessage('renewal.extensions.alert.ae271a2d1d'),true);
        return;
    }


    require_once __DIR__.'/../../Purchase/CheckoutPresentation.php';
    if (!achbotRenderNewCheckoutDraft($connection,$newDraftId,(int)$from_id,$botState,$botUrl))
        alert(achbotMessage('purchase.catalogue.alert.201380d8bf'),true);
}

if (is_string($data) && preg_match('/\A(?:changePlan_|confirmChangePlan_|changePlanBack_)/D',$data)) {
    require_once __DIR__.'/../../Subscription/ChangePlan.php';
    achbotChangePlanRoute($connection,$update,$data,$botState,(int)$from_id,(int)$admin);
    return;
}
if (preg_match('/^increaseAVolume([1-9][0-9]{0,9})$/D', $data, $match)) {
    // بررسی تاریخ انقضا
    require_once __DIR__.'/../../Subscription/AccountDetails.php';
    $orderInfo = \AchBot\Subscription\AccountDetails\readOrderRow($connection,$match[1]);
    if (!$orderInfo || (int)$orderInfo['userid']!==(int)$from_id ||
        !achbotSupportsOrder($connection, (int)$orderInfo['id'])) {
        alert(\achbotMessage('renewal.extensions.alert.d0779ad27d'), true);
        return;
    }


    try {
        if (achbotManagedServicePlan($connection,$orderInfo,'ADD_VOLUME',$botState)===null)
            throw new DomainException('managed_service_unavailable');
        achbotAddonSchema($connection);
        $addonContext=achbotAddonContext($connection,$orderInfo);
        $eligibility=achbotOrderAddonEligibility($connection,$orderInfo,'volume',$addonContext);
        if (!$eligibility['eligible']) {
            alert(\achbotMessage($eligibility['reason']==='expired'
                ? 'renewal.extensions.alert.96762b5a42' : 'payment.pre_payment.alert.fa55f5201f'),true);
            return;
        }
        $catalog=achbotAddonCatalog($connection,'volume',$addonContext);
    } catch(Throwable $error) {
        achbotDiagnosticEvent('achbot.addon.route_deferred',[
            'order_id'=>(int)$orderInfo['id'],'server_id'=>(int)$orderInfo['server_id'],
            'action'=>'volume_list']+achbotDiagnosticLocalFailure($error),'warning');
        alert(\achbotMessage('payment.pre_payment.alert.fa55f5201f'),true);
        return;
    }
    if (!$catalog) {
        alert(\achbotMessage('renewal.extensions.alert.e6c27b8039'));
        exit;
    }
    $keyboard = [];
    foreach ($catalog as $cat) {
        if ((int)$cat['price']<0 || achbotWholeServiceUnits($cat['volume'],achbotServiceVolumeMax())===null) continue;
        $id = $cat['id'];
        $title = $cat['volume'];
        $price = $cat['price'];
        $price=achbotExistingServicePrice($userInfo,$botState,$orderInfo,(int)$price);
        if ($price == 0)
            $price = \achbotMessage('labels.free_price');
        else
            $price = (string)$price . \achbotMessage('labels.currency_toman_suffix');

        $keyboard[] = [['text' => \achbotMessage('renewal.extensions.button.249377f2b7', ['title' => $title, 'price' => $price]), 'callback_data' => "increaseVolumePlan{$match[1]}_{$id}"]];
    }
    $keyboard[] = [['text' => \achbotMessage('legacy_buttons.back_button'), 'callback_data' => "orderDetails{$match[1]}"]];
    $res = editText($message_id, \achbotMessage('renewal.extensions.message.ab954c63e6'), json_encode([
        'inline_keyboard' => $keyboard
    ]));
}

if(preg_match('/^increaseVolumePlan(?<orderId>[1-9][0-9]{0,9})_(?<volumeId>[1-9][0-9]{0,9})$/D',$data,$match)){
    $data = str_replace('increaseVolumePlan','',$data);
    $stmt = $connection->prepare("SELECT * FROM `increase_plan` WHERE `id` = ?");
    $stmt->bind_param("i", $match['volumeId']);
    $stmt->execute();
    $res = $stmt->get_result()->fetch_assoc();
    $stmt->close();
    if (!$res || (int)$res['price']<0 || achbotWholeServiceUnits($res['volume'],achbotServiceVolumeMax())===null) {
        alert(\achbotMessage('renewal.extensions.alert.6173c35986'),true);
        return;
    }
    $planprice = $res['price'];
    $plangb = achbotWholeServiceUnits($res['volume'],achbotServiceVolumeMax());

    require_once __DIR__.'/../../Subscription/AccountDetails.php';
    $orderInfo = \AchBot\Subscription\AccountDetails\readOrderRow($connection,$match['orderId']);
    if (!$orderInfo || (int)$orderInfo['userid']!==(int)$from_id ||
        !achbotSupportsOrder($connection, (int)$orderInfo['id'])) {
        alert(\achbotMessage('renewal.extensions.alert.d0779ad27d'), true);
        return;
    }

    try {
        if (achbotManagedServicePlan($connection,$orderInfo,'ADD_VOLUME',$botState)===null)
            throw new DomainException('managed_service_unavailable');
        achbotAddonSchema($connection);
        $addonContext=achbotAddonContext($connection,$orderInfo);
        $eligibility=achbotOrderAddonEligibility($connection,$orderInfo,'volume',$addonContext);
        if (!$eligibility['eligible']) {
            alert(\achbotMessage($eligibility['reason']==='expired'
                ? 'renewal.extensions.alert.f5aab191db' : 'payment.pre_payment.alert.fa55f5201f'),true);
            return;
        }
        $res=achbotAddonOfferById($connection,'volume',$addonContext,(int)$match['volumeId']);
        if (!$res) throw new RuntimeException('addon_offer_not_applicable');
        $planprice=$res['price'];$plangb=$res['volume'];
    } catch(Throwable $error) {
        achbotDiagnosticEvent('achbot.addon.route_deferred',[
            'order_id'=>(int)$orderInfo['id'],'server_id'=>(int)$orderInfo['server_id'],
            'action'=>'volume_quote']+achbotDiagnosticLocalFailure($error),'warning');
        alert(\achbotMessage('payment.pre_payment.alert.fa55f5201f'),true);
        return;
    }
 
    $planprice=achbotExistingServicePrice($userInfo,$botState,$orderInfo,(int)$planprice);

    $hash_id = RandomString();


    $time = time();
    $plan_id = $orderInfo['fileid'];
	$server_id = $orderInfo['server_id'];
	$order_id = $match['orderId'];
	
    $type = "INCREASE_VOLUME_$data";
    $addonQuote=achbotAddonQuote($orderInfo,$addonContext,'volume',$res,(int)$planprice);
    $stmt=$connection->prepare("INSERT INTO pays (hash_id,user_id,type,plan_id,server_id,order_id,volume,day,price,request_date,state,addon_scope_snapshot)
        VALUES (?,?,?,?,?,?,?,'0',?,?,'pending',?)");
    $stmt->bind_param("sisiiiiiis",$hash_id,$from_id,$type,$plan_id,$server_id,$order_id,$plangb,$planprice,$time,$addonQuote);
    $newDraftId=achbotPayUxInsertDraft($connection,(int)$from_id,$stmt,achbotAgencyQuotePolicy($userInfo,$botState,(int)$plan_id,(int)$server_id),true,[],[],null,['route'=>'volume','order_id'=>(int)$order_id]);
	$stmt->close();
	if ($newDraftId<=0) {
	    alert(\achbotMessage('renewal.extensions.alert.ae271a2d1d'),true);
	    return;
	}

    require_once __DIR__.'/../../Purchase/CheckoutPresentation.php';
    if (!achbotRenderNewCheckoutDraft($connection,$newDraftId,(int)$from_id,$botState,$botUrl))
        alert(achbotMessage('purchase.catalogue.alert.201380d8bf'),true);
}
