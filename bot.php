<?php
require_once __DIR__ . '/messages/loader.php'; // ACHBOT_TEXT_CATALOG


// ACHBOT_WEBHOOK_INGRESS_BEGIN
// All webhook-driven mutations must be authenticated BEFORE loading config.php:
// config.php initializes routes and may read request-derived state.
// Load only this installation's trusted private variables in global scope.
// config.php later uses require_once, so these bindings must not be function-local.
if (is_file(__DIR__ . '/baseInfo.php')) {
    require_once __DIR__ . '/baseInfo.php';
}
function achbotWebhookIngressAuthenticated(): bool {
    $secret=$GLOBALS['telegramWebhookSecret']??null;
    $received=$_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN']??null;
    return ($_SERVER['REQUEST_METHOD']??null)==='POST' &&
        is_string($secret) && strlen($secret)>=16 && strlen($secret)<=256 &&
        preg_match('/\A[A-Za-z0-9_-]+\z/D',$secret)===1 &&
        is_string($received) && hash_equals($secret,$received);
}
if (!achbotWebhookIngressAuthenticated()) {
    http_response_code(403);
    error_log('achbot_webhook_ingress_unverified');
    return;
}
// ACHBOT_WEBHOOK_INGRESS_END
// Included configuration can run old request routes during initialization;
// it must enforce the existing Telegram IP allowlist before those routes.
define('ACHBOT_VERIFIED_WEBHOOK_ENTRYPOINT', true);

require_once 'config.php';
require_once __DIR__.'/src/Purchase/Core.php';
require_once __DIR__.'/src/Telegram/Conversation.php';
require_once __DIR__.'/src/Customers/MarketingRoutes.php';
if (achbotMarketingHandlePreference($connection,(int)$from_id,$update)) return;
$robotState = $botState['botState']??"on";
$inviteReward = achbotInviteReward($connection);
if (!achbotAdminRequestAllowed(is_string($data??null)?$data:null,is_string($text??null)?$text:null,(string)($userInfo['step']??''))) {achbotAdminDeny();return;}

require_once __DIR__.'/src/Panel/ProviderAdmin.php';
require_once __DIR__.'/src/Admin/ManagementFlow.php';
require_once __DIR__.'/src/Subscription/ServerDisplaySettings.php';
$ordinaryAdminHome=\AchBot\Telegram\Conversation\homeRequested($update,(int)$from_id);
if (!$ordinaryAdminHome) {
    require_once __DIR__.'/src/Storage/Routes.php';
    if (achbotStorageHandle($connection,(int)$from_id,(int)$admin,$userInfo,$update)) return;
    if (achbotHandleManagement()) return;
    if (achbotHandleManagementFields()) return;
    if (achbotHandleServerDisplayAdmin()) return;
    if (achbotHandleProviderAdmin()) return;
}
// Source-authenticated and IP-checked before any administrative moderation.
if (handleToggleCallbacks($data??null,$chat_id??null,$message_id??null)) return;
// Channel-exemption settings are admin-only and cannot execute before check().
if (is_string($data??null) && ($data==='userAccess' || preg_match('/\AchannelExemptList_([0-9]+)\z/D',$data,$exemptPage))) {
    $actor=(int)$from_id;
    if (!achbotAdminCanFor($connection,$actor,(int)$admin,'gateway_rules') ||
        !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,(int)$message_id)) return;
    if ($data==='userAccess') {
        $keys=[[['text'=>achbotMessage('admin_settings.config.get_gate_ways_keys.button.2110b39744'),'callback_data'=>'gr|l']],
            [['text'=>achbotMessage('admin_settings.user_access.channel'),'callback_data'=>'channelExemptList_0']],
            [['text'=>achbotMessage('legacy_buttons.back_button'),'callback_data'=>'managePanel']]];
        $body=achbotMessage('admin_settings.user_access.menu');
    } else {
        try {
            $q=achbotProviderStatement($connection,"SELECT value FROM setting WHERE type='EXEMPTED_USERS' LIMIT 2",'',[]);
            $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
            if (count($rows)>1) throw new RuntimeException('exemption_ambiguous');
            $members=$rows?json_decode($rows[0]['value'],true,512,JSON_THROW_ON_ERROR):[];
            if (!is_array($members) || !array_is_list($members)) throw new RuntimeException('exemption_invalid');
            $ids=[];
            foreach ($members as $member) {
                if ((!is_int($member) && !is_string($member)) ||
                    ($id=filter_var($member,FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]))===false)
                    throw new RuntimeException('exemption_member_invalid');
                $ids[$id]=$id;
            }
            $ids=array_values($ids);sort($ids,SORT_NUMERIC);
            $page=min((int)$exemptPage[1],max(0,intdiv(count($ids)-1,20)));
            $slice=array_slice($ids,$page*20,20);
            $body=achbotMessage('admin_settings.user_access.list',['count'=>count($ids)]);
            foreach ($slice as $id) $body.="\n<code>".$id."</code>";
            if (!$slice) $body.="\n".achbotMessage('admin_settings.user_access.empty');
            $keys=[[['text'=>achbotMessage('admin_settings.user_access.add'),'callback_data'=>'addExemptUser'],
                ['text'=>achbotMessage('admin_settings.user_access.remove'),'callback_data'=>'removeExemptUser']]];
            $nav=[];
            if ($page>0) $nav[]=['text'=>achbotMessage('purchase.catalogue.previous_page'),'callback_data'=>'channelExemptList_'.($page-1)];
            if (($page+1)*20<count($ids)) $nav[]=['text'=>achbotMessage('purchase.catalogue.next_page'),'callback_data'=>'channelExemptList_'.($page+1)];
            if ($nav) $keys[]=$nav;
        } catch (Throwable $error) {
            error_log('achbot_exemption_list_unavailable class='.get_class($error));
            $body=achbotMessage('admin_settings.user_access.unavailable');$keys=[];
        }
        $keys[]=[['text'=>achbotMessage('legacy_buttons.back_button'),'callback_data'=>'userAccess']];
    }
    \AchBot\Telegram\Conversation\replaceTransient($actor,(int)$message_id,$body,json_encode(['inline_keyboard'=>$keys],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE));
    return;
}
if (achbotHandleChannelExemption($data??null,$text??null,$userInfo??null)) return;

/*
$log_data = "📩 New Update at " . date("Y-m-d H:i:s") . "\n";
$log_data .= "🔢 From ID: " . ($from_id ?? 'N/A') . "\n";
$log_data .= "👤 Username: @" . ($username ?? 'N/A') . "\n";
$log_data .= "💬 Text: " . ($text ?? 'N/A') . "\n";
$log_data .= "📦 Callback Data: " . ($data ?? 'N/A') . "\n";
$log_data .= "🧾 Step: " . ($userInfo['step'] ?? 'N/A') . "\n";
$log_data .= "📄 Full Update: " . print_r(json_decode(file_get_contents("php://input"), true), true);
$log_data .= "--------------------------\n";

// ذخیره در فایل لاگ
file_put_contents(__DIR__ . "/full_log.txt", $log_data, FILE_APPEND);
*/

GOTOSTART:
if (($userInfo['step'] ?? null) === "banned" &&
    $from_id != $admin && empty($userInfo['isAdmin'])) {
    sendMessage(\achbotCurrentMessage('banned'),null,'HTML');
    exit();
}

$checkSpam = checkSpam();
if(is_numeric($checkSpam)){
    $time = jdate("Y-m-d H:i:s", $checkSpam);
    sendMessage(\achbotMessage('bot.bot.webhook_ingress_authenticated.message.5e45680470', ['time' => $time]), null, 'HTML');
    exit();
}

// Interpret genuine private shortcuts as Home navigation before payment-step dispatch.
require_once __DIR__.'/src/Telegram/UserProfile.php';
require_once __DIR__.'/src/Broadcast/Attribution.php';
achbotAdTouchUpdate($connection,(int)$from_id,$update,time());
if (is_object($update->message??null) && achbotCustomerShortcut($update,(int)$from_id)!==null) $text='/start';

if ((require __DIR__ . '/src/Finance/Routes/PrePayment.php') === null) return;
// END Pre Pay Check By ACh

// "عضو شدم" is a navigation continuation, not proof of membership. Only
// the current authenticated getChatMember response can clear the join gate.
require_once __DIR__.'/src/Telegram/UserProfile.php';
$customerShortcut=achbotCustomerShortcut($update??null,(int)$from_id);
$isJoinCallback = is_string($data) &&
    (preg_match('/\AhaveJoined(?:\/start(?: [1-9][0-9]{0,18})?)?\z/D', $data) === 1 || ($customerShortcut!==null && is_object($update->callback_query??null) && str_starts_with($data,'haveJoined/start ')));
if ($isJoinCallback) {
    // The join button is usable only in the same actor's private bot chat.
    // Validate before potentially deleting its message or writing identity.
    $joinFrame = $update->callback_query ?? null;
    $joinSender = $joinFrame->from ?? null;
    $joinChat = $joinFrame->message->chat ?? null;
    if (!is_object($joinSender) || !is_object($joinChat) ||
        !is_int($joinSender->id ?? null) || $joinSender->id !== (int)$from_id ||
        ($joinSender->is_bot ?? false) === true ||
        ($joinChat->type ?? null) !== 'private' ||
        ($joinChat->id ?? null) !== (int)$from_id) return;
    $continuation = substr($data, strlen('haveJoined'));
    $text = $continuation !== '' ? $continuation : '/start';
}
$joinRequired = $from_id != $admin &&
    $channelLock !== null && $channelLock !== '' && !$joinMembershipVerified;
if ($joinRequired) {
    $stmt = $connection->prepare("SELECT `value` FROM `setting` WHERE `type` = 'EXEMPTED_USERS'");
    $stmt->execute();
    $row = $stmt->get_result()->fetch_assoc();
    $stmt->close();

    $exemptedUsers = json_decode((string)($row['value'] ?? '[]'), true);
    if (!is_array($exemptedUsers)) $exemptedUsers = [];
    if (!in_array((string)$from_id, array_map('strval', $exemptedUsers), true)) {
        if ($isJoinCallback) {
            alert(\achbotMessage('legacy_messages.not_joine_yet'));
            exit;
        }
        $joinUrl = \AchBot\Presentation\Text\lockChannelJoinUrl(
            $botState, (string)($joinLink ?? '')
        );
        // Send only a bounded, reconstructible /start continuation. A Telegram
        // callback cannot safely embed arbitrary message text.
        $startContinuation = is_string($text) &&
            preg_match('/\A\/[Ss]tart(?: [1-9][0-9]{0,18})?\z/D', $text) === 1
                ? '/start' . substr($text, strlen('/start')) : '/start';
        if ($customerShortcut!==null) $startContinuation='/start '.$customerShortcut;
        $joinKeyboard = [];
        if ($joinUrl !== '') {
            $joinKeyboard[] = [
                ['text' => \achbotMessage('legacy_buttons.join_channel'), 'url' => $joinUrl]
            ];
        }
        $joinKeyboard[] = [
            ['text' => \achbotMessage('legacy_buttons.have_joined'),
             'callback_data' => 'haveJoined' . $startContinuation]
        ];
        sendMessage(\achbotCurrentMessage('join_channel_message'),
            json_encode(['inline_keyboard' => $joinKeyboard]), 'HTML');
        exit;
    }
}
if ($robotState === "off" && $from_id != $admin) {
    sendMessage(\achbotMessage('legacy_messages.bot_is_updating'), null, 'HTML');
    exit();
}

// Registration belongs after verified forced membership, but before the
// existing phone gate and first-start menu. The helper owns all concurrent
// first-start/referral writes; prior users retain their existing state.
$isStart = $customerShortcut!==null || (is_string($text) &&
    preg_match('/\A\/[Ss]tart(?:@[A-Za-z0-9_]{1,32})?(?:\s|$)/D', $text) === 1);
if ($isStart) {
    $inviteFromStart = 0;
    if (preg_match('/\A\/[Ss]tart ([1-9][0-9]{0,18})\z/D', trim($text), $startMatch) === 1) {
        $parsed = filter_var($startMatch[1], FILTER_VALIDATE_INT,
                             ['options'=>['min_range'=>1]]);
        if ($parsed !== false) $inviteFromStart = $parsed;
    }
    require_once __DIR__ . '/src/Telegram/UserProfile.php';
    $registration = achbotRegisterStartUser($connection, $update ?? null,
        (int)$from_id, $inviteFromStart, $inviteReward);
    if ($registration === null) {
        sendMessage(\achbotMessage('bot.bootstrap.unavailable'), null, 'HTML');
        return;
    }
    // Registration has returned and released its own lock. A newer
    // authoritative snapshot can now contain an editor that was absent
    // at bootstrap; admit it before any actor navigation/projection.
    $userInfo = \AchBot\Telegram\Conversation\adoptWebhookActorSnapshot(
        $connection,(int)$from_id,$registration['user'],$update);
    // Do not remove a channel-join prompt unless verified registration
    // and projection admission both succeeded.
    if ($userInfo!==null && $isJoinCallback) delMessage();
    $awarded = $registration['reward'];
    if ($registration['created'] && is_array($awarded)) {
        $inviter = $awarded['inviter'];
        $oldWallet = $awarded['old_wallet'];
        $newWallet = $awarded['new_wallet'];
        $actualReward = $awarded['amount'];
        $inviterMsg = \achbotMessage('bot.bot.webhook_ingress_authenticated.inviter_msg.0a64da8ef5')
            . \achbotMessage('bot.bot.webhook_ingress_authenticated.text.750b1aaad1') . number_format($actualReward) . \achbotMessage('bot.bot.webhook_ingress_authenticated.text.81a62ff6c6')
            . \achbotMessage('bot.bot.webhook_ingress_authenticated.text.87d0794e8e') . number_format($oldWallet) . \achbotMessage('bot.bot.webhook_ingress_authenticated.text.81a62ff6c6')
            . \achbotMessage('bot.bot.webhook_ingress_authenticated.text.447278518a') . number_format($newWallet) . \achbotMessage('labels.currency_toman_suffix');
        // This notice belongs to the already committed registration,
        // even if the subsequent actor projection could not be admitted.
        sendMessage($inviterMsg, null, 'html', $inviter);
    }
    if ($userInfo===null) return;
    $text = '/start';
}

if($userInfo['phone'] == null && $from_id != $admin && $userInfo['isAdmin'] != true && ($botState['requirePhone']??'off') == "on"){
    if(isset($update->message->contact)){
        $contact = $update->message->contact;
        $phone_number = $contact->phone_number;
        $phone_id = $contact->user_id;
        if($phone_id != $from_id){
            sendMessage(\achbotMessage('legacy_messages.please_select_from_below_buttons'), null, 'HTML');
            exit();
        }else{
            if(!preg_match('/^\+98(\d+)/',$phone_number) && !preg_match('/^98(\d+)/',$phone_number) && !preg_match('/^0098(\d+)/',$phone_number) && ($botState['requireIranPhone']??'off') == 'on'){
                sendMessage(\achbotMessage('legacy_messages.use_iranian_number_only'), null, 'HTML');
                exit();
            }
            setUser($phone_number, 'phone');

            $stmt = $connection->prepare("SELECT * FROM `users` WHERE `userid`=?");
            $stmt->bind_param("i", $from_id);
            $stmt->execute();
            $uinfo = $stmt->get_result();
            $phoneRow = $uinfo->fetch_assoc() ?: [];
            $stmt->close();
            $userInfo = \AchBot\Telegram\Conversation\adoptWebhookActorSnapshot(
                $connection,(int)$from_id,$phoneRow,$update);
            if ($userInfo===null) return;

            sendMessage(\achbotMessage('legacy_messages.phone_confirmed'),$removeKeyboard, 'HTML');
            $text = "/start";
        }
    }else{
        sendMessage(\achbotMessage('legacy_messages.send_your_phone_number'), json_encode([
			'keyboard' => [[[
					'text' => \achbotMessage('legacy_buttons.send_phone_number'),
					'request_contact' => true,
				]]],
			'resize_keyboard' => true
		]), 'HTML');
		exit();
    }
}

$paymentHomeMatch=[];
$paymentHome=is_string($data) && preg_match('/^ph_([A-Za-z0-9_-]{1,50})$/D',$data,$paymentHomeMatch)===1;
$typedHome=!isset($update->callback_query) && $text===\achbotMessage('legacy_buttons.back_to_main');
if (($isStart??false) || (!isset($update->callback_query) && $text==='/start') || $typedHome ||
    $data==='mainMenu' || $data==='navHome' || $data==='evidenceHome' || $paymentHome) {

    $menuActor=(int)$from_id;
    require_once __DIR__.'/src/Telegram/Conversation.php';
    if (!\AchBot\Telegram\Conversation\source($update,$menuActor,isset($update->callback_query))) return;
    require_once __DIR__.'/src/Finance/ManualCheckoutPresentation.php';
    $receiptCancelled=achbotReceiptCancelNavigation($connection,$menuActor,$userInfo,$update,$paymentHomeMatch[1]??null);
    if ($receiptCancelled!==null) {
        if (!$receiptCancelled || $customerShortcut===null) return;
        // A deliberate shortcut still opens its requested destination.
        $userInfo['step']='none';$userInfo['temp']=null;
    }

    if (!isset($update->callback_query) && str_starts_with((string)($userInfo['step']??''),'achbotDirectGift')) {
        // Only a fresh authenticated typed navigation may abandon an unsubmitted gift.
        // A claimed/committed gift no longer has this wizard step.
        require_once __DIR__.'/src/Subscription/DirectGift.php';
        try {
            $source=achbotDirectGiftWebhook($update,$menuActor,(int)$chat_id,(int)$message_id,$update->message->text??null,'message');
            achbotDirectGiftCancel($connection,$source,(int)$admin,$userInfo['step']);
            $menuRow=$userInfo;
            $userInfo['step']='none';
        } catch (Throwable $error) {
            error_log('direct_gift_home_cancel_unconfirmed');
            return;
        }
    } else $menuRow=\AchBot\Telegram\Conversation\transitionEditor($connection,$menuActor,$userInfo,update:$update);
    if ($menuRow===null) return;

    require_once __DIR__.'/src/Telegram/UserProfile.php';
    achbotRefreshUserProfile($connection, $update ?? null, $menuActor);
    $abandoned=\AchBot\Telegram\Conversation\abandonedEditorPresentation($menuRow,$menuActor);
    $home=achbotCurrentMessage('start_message');
    if ($customerShortcut===null && ($typedHome || (isset($data) &&
        (in_array($data,['navHome','mainMenu','evidenceHome'],true) || $paymentHome))))
        $home=achbotCurrentMessage('reached_main_menu');
    if ($abandoned==='reply')
        \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.operation_canceled'));
    elseif ($abandoned==='inline') $home=achbotMessage('legacy_messages.operation_canceled')."\n\n".$home;

    if ($customerShortcut===null && $data==='navHome') {
        // This button is produced only for disposable catalogue/list screens.
        if ($abandoned!=='inline' && \AchBot\Telegram\Conversation\verifiedCallback($update,$menuActor,(int)$message_id))
            \AchBot\Telegram\Conversation\replaceTransient($menuActor,(int)$message_id,$home,getMainKeys());
        else sendMessage($home,getMainKeys(),'HTML');
    } elseif ($customerShortcut===null && ($typedHome || (isset($data) &&
        ($data == "mainMenu" || $data == "evidenceHome" || $paymentHome)))) {
        // Legacy Home buttons can be on untracked financial/support evidence.
        // Always send the actor's own menu; never edit/delete the source or
        // read another customer's invoice merely to navigate Home.
        sendMessage($home, getMainKeys(), 'HTML');

    } else {

        $isFirstStart=false;
        if ($from_id != $admin && empty($menuRow['first_start'])) {
            require_once __DIR__.'/src/Telegram/UserEvents.php';
            $reportKeys=json_encode(['inline_keyboard'=>[[[
                'text'=>\achbotMessage('legacy_buttons.send_message_to_user'),
                'callback_data'=>'sendMessageToUser'.$from_id]]]],JSON_THROW_ON_ERROR);
            $report=strtr(\achbotCurrentMessage('new_member_joined'),[
                'FULLNAME'=>"<a href='tg://user?id=$from_id'>$first_name</a>",
                'USERNAME'=>$username,'USERID'=>(string)$from_id]);
            $welcome=\achbotCurrentMessage('user_welcome_message');
            $isFirstStart=achbotUserWelcomeClaim($connection,$menuActor,(int)$menuRow['id'],
                $welcome,getMainKeys(),$report,$reportKeys)==='claimed';
            if ($isFirstStart)
                achbotOperationalReportDispatch($connection,'welcome:'.(int)$menuRow['id'],8.0);
        }
        // A failed or concurrent claim does not prevent ordinary navigation.
        // The winning claim owns the single welcome packet with the ordinary menu keyboard.
        if (!$isFirstStart && $customerShortcut===null)
            sendMessage($home,getMainKeys(),'HTML');
    }

    if ($customerShortcut===null && !$paymentHome)
        achbotPayUxRecoverMissingNotices($connection,$menuActor,$update);
    if ($customerShortcut!==null) {
        $userInfo['step']='none';$text='';
        $data=$customerShortcut==='buy'?'buySubscription':(!empty($userInfo['is_agent'])?'agentConfigsList':'mySubscriptions');
        if ($customerShortcut==='buy') require __DIR__.'/src/Purchase/EntryAndBulk.php';
        else require __DIR__.'/src/Subscription/CustomerRoutes.php';
    }
    exit;
}

if ((require __DIR__.'/src/Finance/Routes/ManualCheckout.php') === null) return;
if ((require __DIR__.'/src/Finance/Routes/PaymentActions.php') === null) return;
require_once __DIR__.'/src/Support/Routes.php';
if (achbotSupportRoute($connection,(int)$from_id,$update,$userInfo,$cancelKey,$removeKeyboard)) return;

if(preg_match('/^sendMessageToUser(\d+)/',$data,$match) && ($from_id == $admin || $userInfo['isAdmin'] == true) && $text != \achbotMessage('legacy_buttons.cancel')){
    if (!setUser($data)) return;
    sendMessage(\achbotMessage('bot.bot.webhook_ingress_authenticated.message.305cb98154'),$cancelKey,'HTML');
    return;
}
if(isset($update->message) && !isset($update->callback_query) && preg_match('/^sendMessageToUser(\d+)$/D',$userInfo['step'],$match) && ($from_id == $admin || $userInfo['isAdmin'] == true) && $text != \achbotMessage('legacy_buttons.cancel')){
    if (!setUser()) return;
    try {$response=sendMessage($text,null,null,$match[1]);}
    catch (Throwable $ignored) {$response=null;}
    $result=\AchBot\Telegram\Response\messageDeliveryOutcome($response,(string)(int)$match[1])['result'];
    $feedback=match($result) {
        'acknowledged'=>achbotMessageHtml('bot.bot.webhook_ingress_authenticated.message.21095e090c',['match_1'=>$match[1]]),
        'rejected'=>achbotMessageHtml('bot.bot.direct_message_rejected',['user'=>$match[1]]),
        default=>achbotMessageHtml('bot.bot.direct_message_unknown',['user'=>$match[1]])
    };
    sendMessage($feedback,$removeKeyboard,'HTML');
    sendMessage(\achbotCurrentMessage('reached_main_menu'), getAdminKeys(), 'HTML');
    return;
}


// هندلر فروش در بازه دلخواه
// این بخش باید در bot.php باشد تا بعد از require_once config.php و در مسیر اصلی ربات اجرا شود.
if (isset($data) && $data == "custom_sales_date" && ($from_id == $admin || $userInfo['isAdmin'] == true)) {
    if (!setUser("awaitingDateRange", "step")) return;
    sendMessage(
        \achbotMessage('bot.bot.webhook_ingress_authenticated.message.4e0fd88f4b') .
        \achbotMessage('bot.bot.webhook_ingress_authenticated.message.9c3afd43bd') .
        \achbotMessage('bot.bot.webhook_ingress_authenticated.message.312da09ba8'),
        $cancelKey,
        "HTML"
    );
    exit;
}

if (
    isset($userInfo['step']) &&
    $userInfo['step'] == "awaitingDateRange" &&
    isset($update->message->text) && !isset($update->callback_query) &&
    $text!==achbotMessage('legacy_buttons.cancel') &&
    ($from_id == $admin || $userInfo['isAdmin'] == true)
) {
    $dateRange = trim($text ?? '');
    $dates = parseStatsDateRange($dateRange);

    if (!$dates) {
        sendMessage(
            \achbotMessage('bot.bot.webhook_ingress_authenticated.message.f438b1a27b'),
            $cancelKey,
            "HTML"
        );
        exit;
    }

    $startDate = $dates[0];
    $endDate = $dates[1];

    if (strtotime($startDate . ' 00:00:00') > strtotime($endDate . ' 23:59:59')) {
        sendMessage(\achbotMessage('bot.bot.webhook_ingress_authenticated.message.4684e19e66'), $cancelKey, "HTML");
        exit;
    }

    calculateSalesBetweenDates($startDate, $endDate,$userInfo);
    exit;
}


// تعریف آرایه‌ای برای تمام گزینه‌های آماری
$statOptions = [
    'botReports',
    'show_stats_menu',
    'stats_users',
    'stats_orders',
    'stats_sales',
    'top_50_wallet',
    'top_50_orders',
    'top_50_users_pays',
    'agent_users_list',
    'plan_sales',
    'top_50_pays',
    'top_50_pays_month',
    'top_50_pays_week',
    'top_50_pays_24h'
];

// بررسی اگر داده در آرایه است و کاربر ادمین است
$statsPage=0;
$statsData=$data;
if (is_string($data) && preg_match('/\A(stats_users|stats_orders|stats_sales)_p([0-9]+)\z/D',$data,$pageMatch)) {
    $statsData=$pageMatch[1];$statsPage=(int)$pageMatch[2];
}
if (in_array($statsData, $statOptions) && ($from_id == $admin || $userInfo['isAdmin'] == true)) {
    if (!achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'stats') ||
        !\AchBot\Telegram\Conversation\verifiedCallback($update,(int)$from_id,(int)$message_id)) return;
    // تعیین کلید آمار
    $statsKey = ($statsData == 'botReports') ? 'show_stats_menu' : $statsData;

    // آرایه برای عنوان‌ها
    $titles = [
        'stats_users' => \achbotMessage('bot.bot.webhook_ingress_authenticated.text.d4b423ba4f'),
        'stats_orders' => \achbotMessage('labels.admin_subscription_stats'),
        'stats_sales' => \achbotMessage('labels.admin_sales_stats'),
    ];

    // انتخاب عنوان بر اساس کلید
    $title = $titles[$statsKey] ?? \achbotMessage('bot.bot.webhook_ingress_authenticated.text.cab0824f0a');

    $replyMarkup = getBotReportKeys($statsKey,$title,$statsPage);

    if ($replyMarkup !== false && $replyMarkup !== null) {
        \AchBot\Telegram\Conversation\replaceTransient((int)$from_id,(int)$message_id,$title,$replyMarkup);
    }

    exit;
}

require __DIR__ . '/src/Admin/Roles.php';
if (achbotHandleInstanceContent($update ?? null,$data ?? null,$text ?? null,$userInfo ?? [])) return;
if(($data=="botSettings" or preg_match('/^changeBot([A-Za-z0-9_]+)$/D',$data,$match)) && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    if (!achbotAdminCanFor($connection,(int)$from_id,(int)$admin,$data==="botSettings"?'operations':'bot_settings')) return;
    if ($data==="botSettings" && !achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'bot_settings') &&
        !\AchBot\Telegram\Conversation\verifiedCallback($update,(int)$from_id,(int)$message_id)) return;

    if($data!="botSettings"){
        // Never persist callback-provided arbitrary BOT_STATES keys.
        $currentValue=achbotBotToggleValue($botState,$match[1]);
        if ($currentValue===null) {
            answerCallbackQuery($callbackId,\achbotMessage('bot.bot.webhook_ingress_authenticated.alert.c0889a8ad7'),true);
            return;
        }
        $newValue = $currentValue==="on"?"off":"on";
        setSettings($match[1], $newValue);
    }
    editText($message_id,\achbotMessage('legacy_messages.change_bot_settings_message'),getBotSettingKeys());
}
if(($data=="gateWays_Channels" or preg_match('/^changeGateWays([A-Za-z0-9_]+)$/D',$data,$match)) && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    // Merchant/public-destination menu also requires CURRENT authorization,
    // not merely a stale cached admin bit.
    if ($data==="gateWays_Channels" && !achbotGatewayAdminCanView(
            $update,(int)$from_id,(int)$chat_id,(int)$message_id,
            (int)$admin,$data)) {
        answerCallbackQuery($callbackId,\achbotMessage('bot.bot.webhook_ingress_authenticated.alert.18796a4549'),true);
        return;
    }
    if($data!="gateWays_Channels"){
        // Only currently displayed, supported gateway flags are editable.
        // Unknown or cross-surface callback identifiers cannot mutate BOT_STATES.
        if (!in_array($match[1],achbotGatewayToggleFields(),true)) {
            answerCallbackQuery($callbackId,\achbotMessage('bot.bot.webhook_ingress_authenticated.alert.9eac3467d5'),true);
            return;
        }
        if (!achbotAdminGatewayChange($update,(int)$from_id,
                (int)$chat_id,(int)$message_id,(int)$admin,
                'toggle',$match[1])) {
            answerCallbackQuery($callbackId,
                in_array($match[1],['smsApiVerifyState','giftApiVerifyState'],true)
                    ? \achbotMessage('payment_settings.api.change_unconfirmed')
                    : \achbotMessage('bot.bot.webhook_ingress_authenticated.alert.31513d032b'),true);
            return;
        }
    }
    editText($message_id,\achbotMessage('legacy_messages.change_bot_settings_message'),getGateWaysKeys());
}
// Strict, source-authenticated private operator rules. The older audience
// keyboard remains an alias, but new methods have independent category rules.
if (is_string($data??null) &&
    (str_starts_with($data,'gr|') || $data==='gatewayAudienceSettings')) {
    if (!achbotGatewayAdminCanView($update,(int)$from_id,
            (int)$chat_id,(int)$message_id,(int)$admin,$data)) {
        answerCallbackQuery($callbackId,\achbotMessage('bot.bot.webhook_ingress_authenticated.alert.18796a4549'),true);
        return;
    }
    $parts=explode('|',$data);
    $action=$parts[1]??'l';
    if ($data==='gatewayAudienceSettings') $data='gr|l';
    if (in_array($action,['l','m','r','f'],true)) {
        $page=achbotGatewayAdminPage($data);
        editText($message_id,$page['text'],$page['keyboard']);
        return;
    }
    $operation=achbotGatewayRuleCallback($data);
    if ($operation===null ||
        !achbotAdminGatewayChange($update,(int)$from_id,
           (int)$chat_id,(int)$message_id,(int)$admin,'rule',$data)) {
        answerCallbackQuery($callbackId,
            \achbotMessage('bot.bot.gateway_audience_settings.alert.ce46e4b2e2'),true);
        // A rejection must never leave a stale editor that invites more
        // unsafe clicks. Re-validate authorization before showing fresh data.
        if ($operation!==null &&
            in_array($operation['action'],['t','v','c','n','p','h','k','u','b'],true) &&
            achbotGatewayAdminCanView($update,(int)$from_id,
                (int)$chat_id,(int)$message_id,(int)$admin,$data)) {
            $refresh=match($operation['action']) {
                'k','u','b'=>'gr|m|'.$operation['method'],
                'v','c','p'=>'gr|f|'.$operation['method'].'|'.$operation['category'].'|'.$operation['metric'],
                default=>'gr|r|'.$operation['method'].'|'.$operation['category']
            };
            $page=achbotGatewayAdminPage($refresh);
            editText($message_id,
                \achbotMessage('bot.bot.gateway_audience_settings.message.553d718ccf').
                $page['text'],$page['keyboard']);
        }
        return;
    }
    if (in_array($operation['action'],['e','k'],true)) {
        sendMessage($operation['action']==='k'
            ? achbotGatewayAdminAmountPrompt($operation['method'])
            : achbotGatewayAdminExemptPrompt($operation['method']),$cancelKey,'HTML');
        return;
    }
    if ($operation['action']==='n') {
        sendMessage(\achbotMessage('bot.bot.gateway_audience_settings.message.56c51082c2').
            \achbotMessage('bot.bot.gateway_audience_settings.message.dff975b57d').
            \achbotMessage('bot.bot.gateway_audience_settings.message.8f166cf7c0'),$cancelKey, 'HTML');
        return;
    }
    if (in_array($operation['action'],['s','x'],true)) {
        // The currently confirmed editor still carries its original context.
        // Stay at the edited metric after Save/Cancel, rather than resetting
        // to the first payment-method screen after every numeric change.
        $prior=achbotGatewayRuleStep((string)($userInfo['step']??''));
        $target=$prior && $prior['phase']==='confirm'
            ? 'gr|f|'.$prior['method'].'|'.$prior['category'].'|'.$prior['metric']
            : ($prior && in_array($prior['phase'],['delete','capconfirm'],true)
                ? 'gr|m|'.$prior['method'] : 'gr|l');
        $page=achbotGatewayAdminPage($target);
        editText($message_id,
            ($operation['action']==='s'
                ? ($prior && $prior['phase']==='capconfirm'
                    ? achbotGatewayAdminAmountSaved($prior['method'])
                    : \achbotMessage('bot.bot.gateway_audience_settings.message.fdfbaf2a40'))
                : \achbotMessage('bot.bot.gateway_audience_settings.message.74d707fe02')).
            "\n".$page['text'],$page['keyboard']);
        return;
    }
    $target=in_array($operation['action'],['d','u','b'],true)
        ? 'gr|m|'.$operation['method']
        : ($operation['action']==='q' ? 'gr|q|'.$operation['method'].'|'.$operation['category']
        : (in_array($operation['action'],['v','c','p'],true)
           ? 'gr|f|'.$operation['method'].'|'.$operation['category'].'|'.$operation['metric']
           : 'gr|r|'.$operation['method'].'|'.$operation['category']));
    $page=achbotGatewayAdminPage($target,
        $operation['action']==='q'?(int)$update->update_id:null);
    editText($message_id,\achbotMessage('bot.bot.gateway_audience_settings.message.4ce38d7e7f')."\n".$page['text'],$page['keyboard']);
    return;
}
if (is_string($userInfo['step']??null) &&
    (str_starts_with($userInfo['step'],'gr|edit|') ||
     str_starts_with($userInfo['step'],'gr|exempt|') ||
     str_starts_with($userInfo['step'],'gr|cap|') ||
     (str_starts_with($userInfo['step'],'gr|capconfirm|') && $text===achbotMessage('legacy_buttons.cancel')))) {
    if (!achbotAdminGatewayChange($update,(int)$from_id,
            (int)$chat_id,(int)$message_id,(int)$admin,'number',
            $userInfo['step'],(string)$text)) {
        sendMessage(\achbotMessage('bot.bot.gateway_audience_settings.message.f621efb0b3'),
                    $cancelKey, 'HTML');
        return;
    }
    if (str_starts_with($userInfo['step'],'gr|exempt|') ||
        ((str_starts_with($userInfo['step'],'gr|cap|') || str_starts_with($userInfo['step'],'gr|capconfirm|')) &&
            $text===achbotMessage('legacy_buttons.cancel'))) {
        $editor=achbotGatewayRuleStep($userInfo['step']);
        $method=$editor['method'];
        $page=achbotGatewayAdminPage('gr|m|'.$method);
        // An inline keyboard cannot also remove the temporary ReplyKeyboard.
        // Finish the wizard first, then show the same method's current menu.
        sendMessage($text===(\achbotMessage('legacy_buttons.cancel')??null)
            ? \achbotMessage('bot.bot.gateway_audience_settings.message.74d707fe02')
            : \achbotMessage('payment_settings.gateway_rule_admin.exempt_saved'),
            $removeKeyboard, 'HTML');
        sendMessage($page['text'],$page['keyboard'],'HTML');
        return;
    }
    if ($text===\achbotMessage('legacy_buttons.cancel')) {
        // Other numeric editors retain their established cancellation UX.
        sendMessage(\achbotMessage('bot.bot.gateway_audience_settings.message.74d707fe02'), null, 'HTML');
        return;
    }
    $sourceId=(int)($update->update_id??0);
    $proposed=str_starts_with($userInfo['step'],'gr|cap|')
        ? number_format(achbotGatewayAmountInput($text)) : $text;
    sendMessage(\achbotMessage('bot.bot.gateway_audience_settings.message.397d3e91b6').$proposed.\achbotMessage('bot.bot.gateway_audience_settings.message.c5bdeadc6b'),
        json_encode(['inline_keyboard'=>[
            [['text'=>\achbotMessage('bot.bot.gateway_audience_settings.button.9b026e4934'),'callback_data'=>'gr|s|'.$sourceId]],
            [['text'=>\achbotMessage('labels.dismiss'),'callback_data'=>'gr|x|'.$sourceId]]
        ]],JSON_UNESCAPED_UNICODE), 'HTML');
    return;
}
// Per-gateway audience restrictions. Re-check the current setting on every
// callback; a forwarded stale administrator button cannot pick arbitrary keys.
if (($from_id == $admin || (int)($userInfo['isAdmin']??0)===1) &&
    $data==='gatewayAudienceSettings') {
    editText($message_id,\achbotMessage('bot.bot.gateway_audience_settings.message.e2238b091f'),
             achbotGatewayAudienceKeyboard());
    return;
}
if (($from_id == $admin || (int)($userInfo['isAdmin']??0)===1) &&
    preg_match('/^cycleGatewayAudience_([a-z_]+)$/D',(string)$data,$policyMatch)) {
    $method=$policyMatch[1];
    if (!isset(achbotPayUxAudienceMethods()[$method])) {
        answerCallbackQuery($callbackId,\achbotMessage('bot.bot.gateway_audience_settings.alert.a677e95601'),true);
        return;
    }
    if (!achbotAdminGatewayChange($update,(int)$from_id,
            (int)$chat_id,(int)$message_id,(int)$admin,
            'audience',$method)) {
        answerCallbackQuery($callbackId,
            \achbotMessage('bot.bot.gateway_audience_settings.alert.0b06afc291'),true);
        return;
    }
    editText($message_id,\achbotMessage('bot.bot.gateway_audience_settings.message.e2238b091f'),
             achbotGatewayAudienceKeyboard());
    return;
}
// Only actual administrators may change invoice and anti-duplicate windows.
if (($from_id == $admin || (int)($userInfo['isAdmin']??0)===1) &&
    $data==='paymentPolicySettings') {
    editText($message_id,\achbotMessage('bot.bot.payment_policy_settings.message.e0a3b58e1e'),
        achbotPaymentPolicyKeyboard(),'HTML',$from_id);
    return;
}
if (($from_id == $admin || (int)($userInfo['isAdmin']??0)===1) &&
    preg_match('/^editPaymentPolicy_([A-Za-z]+)$/D',(string)$data,$policyMatch)) {
    $fields=achbotPaymentPolicyFields();$key=$policyMatch[1];
    if (!isset($fields[$key])) {
        answerCallbackQuery($callbackId,\achbotMessage('bot.bot.payment_policy_settings.alert.ddd4bda562'),true);return;
    }
    $field=$fields[$key];
    if (!setUser('paymentPolicyValue_'.$key)) return;
    sendMessage($field['label'].\achbotMessage('bot.bot.payment_policy_settings.message.0aef5ea61e').$field['min'].\achbotMessage('bot.bot.payment_policy_settings.message.1a51e219ec').$field['max'].\achbotMessage('bot.bot.payment_policy_settings.message.121434bafe'),$cancelKey, 'HTML');
    return;
}
if (($from_id == $admin || (int)($userInfo['isAdmin']??0)===1) &&
    isset($update->message->text) && !isset($update->callback_query) &&
    preg_match('/^paymentPolicyValue_([A-Za-z]+)$/D',(string)($userInfo['step']??''),$policyMatch) &&
    $text!==\achbotMessage('legacy_buttons.cancel')) {
    $key=$policyMatch[1];
    $value=achbotPaymentPolicyValue($key,$text);
    if ($value===null) {
        sendMessage(\achbotMessage('bot.bot.payment_policy_settings.message.bd6943ee9d'), $cancelKey, 'HTML');
        return;
    }
    if (!setSettings($key,$value,$userInfo)) {
        sendMessage(\achbotMessage('bot.bot.payment_policy_settings.message.ed51b4cad2'), $cancelKey, 'HTML');
        return;
    }
    \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('bot.bot.payment_policy_settings.message.8525c6215f'));
    sendMessage(\achbotMessage('legacy_messages.change_bot_settings_message'),achbotPaymentPolicyKeyboard(), 'HTML');
    return;
}
if($data=="changeConfigRemarkType"){
    switch($botState['remark']??''){
        case "digits":
            $newValue = "manual";
            break;
        case "manual":
            $newValue = "idanddigits";
            break;
        default:
            $newValue = "digits";
            break;
    }
    setSettings('remark', $newValue);
    editText($message_id,\achbotMessage('legacy_messages.change_bot_settings_message'),getBotSettingKeys());
}
// Existing API settings use the same current private gateway authority.
if (is_string($data??null) &&
    preg_match('/\AchangePaymentKeysApi(Sms|Gift)(Advanced)?\z/D',$data,$apiPage)) {
    if (!achbotGatewayAdminCanView($update,(int)$from_id,(int)$chat_id,
            (int)$message_id,(int)$admin,$data)) {
        answerCallbackQuery($callbackId,\achbotMessage('payment_settings.api.denied'),true);
        return;
    }
    $page=achbotPaymentApiAdminPage($apiPage[1]==='Sms'?'bank_transfer':'gift_card',
        isset($apiPage[2]));
    answerCallbackQuery($callbackId);
    editText($message_id,$page['text'],$page['keyboard'],'HTML',(int)$from_id);
    return;
}
// Privileged PAYMENT_KEYS editor: signed private source + current actor
// role, current owned step, field-level CAS, and a serialized atomic write.
// Cached $userInfo / $paymentKeys are NEVER authorization/write authority.
if (is_string($data??null) && str_starts_with($data,'changePaymentKeys')) {
    if (!preg_match('/\AchangePaymentKeys([A-Za-z0-9]+)\z/D',$data,$match) ||
        !in_array($match[1],achbotPaymentKeyAdminFields(),true)) {
        answerCallbackQuery($callbackId, \achbotMessage('bot.bot.change_config_remark_type.alert.b1f29d520c'), true);
        return;
    }
    if (!achbotAdminPaymentKeyChange($update,(int)$from_id,(int)$chat_id,
            (int)$message_id,(int)$admin,'start',$match[1])) {
        answerCallbackQuery($callbackId,
            \achbotMessage('bot.bot.change_config_remark_type.alert.f73d7912f7'),true);
        return;
    }
    try {delMessage();} catch(Throwable $ignored){}
    if (achbotPaymentApiAdminIsField($match[1])) {
        sendMessage(achbotPaymentApiAdminPrompt($match[1]),$cancelKey,'HTML');
        return;
    }
    switch($match[1]){
        case "nextpay":
            $gate = \achbotMessage('bot.bot.change_config_remark_type.gate.44b818af28');
            break;
        case "nowpayment":
            $gate = \achbotMessage('bot.bot.change_config_remark_type.gate.55d4692d90');
            break;
        case "zarinpal":
            $gate = \achbotMessage('bot.bot.change_config_remark_type.gate.6dc3d1ffc2');
            break;
        case "bankAccount":
            $gate = \achbotMessage('bot.bot.change_config_remark_type.gate.4267cb9eda');
            break;
        case "holderName":
            $gate = \achbotMessage('bot.bot.change_config_remark_type.gate.a77ae56406');
            break;
        case "giftCardUrl":
            $gate = \achbotMessage('bot.bot.change_config_remark_type.gate.9d8c0fcdf4');
            break;
        case "manualUsdtWalletBEP20":
        case "manualUsdtWalletTRC20":
        case "manualUsdtWalletERC20":
            $network = substr($match[1], strlen('manualUsdtWallet'));
            $gate = \achbotMessage('bot.bot.change_config_remark_type.gate.7602e74547', ['network' => $network]);
            break;
        case "manualTrxWallet":
            $gate = \achbotMessage('bot.bot.change_config_remark_type.gate.7e0248ed23');
            break;
        case "manualUsdtRateToman":
            $gate = \achbotMessage('bot.bot.change_config_remark_type.gate.e152f81bc6');
            break;
        case "inviteReward":
            $gate = \achbotMessage('payment_settings.invite_reward_prompt');
            break;
        case "manualTrxRateToman":
            $gate = \achbotMessage('bot.bot.change_config_remark_type.gate.4f73f2daea');
            break;
        default:
            answerCallbackQuery($callbackId, \achbotMessage('bot.bot.change_config_remark_type.alert.b1f29d520c'), true);
            return;
    }
    sendMessage(\achbotMessage('bot.bot.change_config_remark_type.message.8f40ac53e7', ['gate' => $gate]), $cancelKey, 'HTML');
    return;
}
$paymentKeyStep=(string)($userInfo['step']??'');
if (str_starts_with($paymentKeyStep,'achbotPaymentKey|') ||
    str_starts_with($paymentKeyStep,'changePaymentKeys')) {
    // A message must own the NEW baseline-bound wizard. Old pre-fix
    // changePaymentKeys* steps never authorize a write or reset the step.
    if (!is_object($update->message??null) || !is_string($text??null)) return;
    $ownedStep=achbotPaymentKeyAdminStep($paymentKeyStep);
    if ($ownedStep===null) {
        sendMessage(\achbotMessage('bot.bot.change_config_remark_type.message.1bc265a941'), null, 'HTML');
        return;
    }
    $kind=$text===\achbotMessage('legacy_buttons.cancel')?'cancel':'save';
    if (!achbotAdminPaymentKeyChange($update,(int)$from_id,(int)$chat_id,
            (int)$message_id,(int)$admin,$kind,$ownedStep['field'],
            (string)$text)) {
        $hint=$kind==='save'
            ? achbotPaymentKeyAdminInputHint($ownedStep['field'],(string)$text)
            : null;
        sendMessage($hint ??
            \achbotMessage('bot.bot.change_config_remark_type.message.28b20d4ea7'),
            $cancelKey,'HTML');
        return;
    }
    if ($kind==='cancel') {
        sendMessage(\achbotMessage('bot.bot.gateway_audience_settings.message.74d707fe02'), $removeKeyboard, 'HTML');
    } else {
        sendMessage(\achbotMessage('legacy_messages.saved_successfuly'),$removeKeyboard, 'HTML');
    }
    if (achbotPaymentApiAdminIsField($ownedStep['field'])) {
        achbotPaymentApiAdminReturn($ownedStep['field']);
    } else {
        sendMessage(\achbotMessage('legacy_messages.change_bot_settings_message'),getGateWaysKeys(), 'HTML');
    }
    return;
}
require __DIR__ . '/src/Agent/Discounts.php';
if(preg_match('/^edit(RewaredTime)$/D', $data, $match) && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    if (!setUser($data)) return;
    try {delMessage();} catch(Throwable $ignored){}
    sendMessage(\achbotMessage('bot.bot.change_config_remark_type.txt.d867040876'),$cancelKey, 'HTML');
    return;
}
if ($data == "userReports" && ($from_id == $admin || $userInfo['isAdmin'] == true)) {
    if (!setUser($data)) return;
    try {delMessage();} catch(Throwable $ignored){}
    sendMessage(\achbotMessage('bot.bot.user_reports.message.b1c793c917'), $cancelKey, 'HTML');
    return;
}

if (isset($update->message->text) && !isset($update->callback_query) && $userInfo['step'] == "userReports" && $text != \achbotMessage('legacy_buttons.cancel') && ($from_id == $admin || $userInfo['isAdmin'] == true)) {
    if (is_numeric($text)) {
        $keysData = getUserInfoKeys($text);

		if ($keysData != null) {
            if (!setUser()) return;
			sendMessage(\achbotMessage('legacy_messages.please_wait_message'), $removeKeyboard, 'HTML');

			$keys = json_encode([
				'inline_keyboard' => $keysData['inline_keyboard']
			]);
			sendMessage(\achbotMessage('bot.bot.user_reports.message.e55e5591d2', ['text' => $text]), $keys, "html");
		} else {
            sendMessage(\achbotMessage('bot.bot.user_reports.message.c1d7ab477b'), null, 'HTML');
        }
    } else {
        sendMessage(\achbotMessage('bot.bot.user_reports.message.a5e5f6a89b'), null, 'HTML');
    }
}

require_once __DIR__.'/src/Admin/ReferralSettings.php';
if (achbotReferralSettingsRoute($connection,(int)$from_id,$update,$userInfo,$cancelKey)) return;
if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^edit(RewaredTime)$/D', $userInfo['step'], $match) && ($from_id == $admin || $userInfo['isAdmin'] == true) && $text != \achbotMessage('legacy_buttons.cancel')){
    $text=\AchBot\Presentation\Text\decimalDigits((string)$text);
    if(!is_numeric($text)){
        sendMessage(\achbotMessage('bot.bot.edit_invite_amount.message.d86a0557a7'), null, 'HTML');
        exit();
    }
    elseif($text <0 ){
        sendMessage(\achbotMessage('bot.bot.edit_invite_amount.message.736a04e908'), null, 'HTML');
        exit();
    }

    if (!setSettings(lcfirst($match[1]), $text,$userInfo)) return;
    \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.saved_successfuly'));
    sendMessage(\achbotMessage('legacy_messages.change_bot_settings_message'),getBotSettingKeys(), 'HTML');
    exit();
}

if($data=="inviteFriends" || $data==="inviteFriendsEvidence"){
    $actor=(int)$from_id;
    $source=\AchBot\Telegram\Conversation\source($update,$actor,true);
    if (!$source || ($source->from->is_bot??false)!==true) return;
    try {
        $stmt = $connection->prepare("SELECT * FROM `setting` WHERE `type` = 'INVITE_BANNER_TEXT'");
        $stmt->execute();
        $inviteText = $stmt->get_result()->fetch_assoc()['value']??null;
        $stmt->close();

        if($inviteText != null){
            require_once __DIR__.'/src/Presentation/Text.php';
            $link=\AchBot\Presentation\Text\inviteStartLink($botUsername??null,$from_id);
            if ($link==='') {
                error_log('achbot_invite_username_unavailable');
                alert(\achbotMessage('bot.bot.invite_friends.alert.56fd80c6d5'));
                return;
            }
            $inviteText = json_decode($inviteText, true);
            if (!is_array($inviteText) ||
                !(($inviteText['type']??null)==='text' && is_string($inviteText['text']??null)) &&
                !(($inviteText['type']??null)==='photo' && is_string($inviteText['caption']??null) &&
                    is_string($inviteText['file_id']??null) && $inviteText['file_id']!=='')) {
                alert(\achbotMessage('bot.bot.invite_friends.alert.56fd80c6d5'));
                return;
            }

            $inviteAmount=achbotReferralAmountLabel(achbotPurchaseReferralPolicyAmount($connection));

            if($inviteText['type'] == "text"){
                $txt = str_replace('LINK', $link, $inviteText['text']);
                $res = sendMessage($txt, null, "HTML");
            } else {
                $txt = str_replace('LINK', $link, $inviteText['caption']);
                $res = sendPhoto($inviteText['file_id'], $txt, null, "HTML");
            }

            // A missing or foreign delivery acknowledgement is not a reply target.
            // Keep the entry menu until both parts are confirmed at the actor.
            $msgId = \AchBot\Telegram\Conversation\acknowledgedMessage($res,$actor);
            if ($msgId===null || $msgId===$source->message_id) return;

            $secondText = str_replace(
                ['{INVITE_REWARD}', '{INVITE_AMOUNT}'],
                [$inviteReward, $inviteAmount],
                \achbotMessage('legacy_messages.invite_second_text')
            );

            $keyboard = json_encode([
                'inline_keyboard' => [
                    [
                        ['text' => \achbotMessage('legacy_buttons.back_to_main'), 'callback_data' => "mainMenu"]
                    ]
                ]
            ]);

            $photoPath = __DIR__ . "/affiliate.jpg";

            if(file_exists($photoPath) && is_readable($photoPath)){
                $caption =
                    \achbotMessage('bot.bot.invite_friends.caption.16ca7a4696', ['inviteReward' => $inviteReward]) .
                    \achbotMessage('bot.bot.invite_friends.text.c14f10907e', ['inviteAmount' => $inviteAmount]);

                $photoFile = function_exists('curl_file_create')
                    ? curl_file_create($photoPath)
                    : new CURLFile($photoPath);

                $details=sendPhoto(
                    $photoFile,
                    $caption,
                    $keyboard,
                    "HTML",
                    $from_id,
                    $msgId
                );
            } else {
                $details=sendMessage(
                    $secondText,
                    $keyboard,
                    "HTML",
                    null,
                    $msgId
                );
            }
            $detailsId=\AchBot\Telegram\Conversation\acknowledgedMessage($details,$actor);
            if ($data!=='inviteFriendsEvidence' && $detailsId!==null && $detailsId!==$msgId && $detailsId!==$source->message_id &&
                \AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$source->message_id)) {
                try {delMessage($source->message_id,$actor);} catch(Throwable $ignored){}
            }

        } else {
            alert(\achbotMessage('bot.bot.invite_friends.alert.56fd80c6d5'));
        }
    } catch(Throwable $e) {
        error_log('achbot_invite_navigation_deferred actor='.$actor.' class='.get_class($e));
    }
}

if ((require __DIR__ . '/src/Finance/Routes/WalletGift.php') === null) return;
if($data=="myInfo"){
    $stmt = $connection->prepare("SELECT * FROM `orders_list` WHERE `userid` = ?");
    $stmt->bind_param("i", $from_id);
    $stmt->execute();
    $totalBuys = $stmt->get_result()->num_rows;
    $stmt->close();

    $myWallet = number_format($userInfo['wallet']) . \achbotMessage('labels.currency_toman_suffix');

    $keys = json_encode(['inline_keyboard'=>[
        [
            ['text'=>\achbotMessage('bot.bot.my_info.button.3d0ddff816'),'callback_data'=>"increaseMyWallet"],
            ['text'=>\achbotMessage('bot.bot.my_info.button.2aa445c2af'),'callback_data'=>"transferMyWallet"]
        ],
        [['text'=>achbotMessage('wallet_promotion.gift_menu'),'callback_data'=>'walletGift']],
        [['text'=>achbotMessage('customer_marketing.menu'),'callback_data'=>'mksettings']],
        [
            ['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"mainMenu"]
            ]
        ]]);
    editText($message_id, \achbotMessage('bot.bot.my_info.message.4fb6af58ae', ['from_id' => $from_id, 'username' => $username, 'first_name' => $first_name, 'myWallet' => $myWallet, 'totalBuys' => $totalBuys]),
            $keys,"html");
}
if (($achbotV8Result = require __DIR__ . '/src/Finance/Routes/WalletTransfer.php') === null) return;
if ((require __DIR__ . '/src/Finance/Routes/WalletRecharge.php') === null) return;
if (($achbotV8Result = require __DIR__ . '/src/Finance/Routes/ManualReceipts.php') === null) return;
if (($achbotV8Result = require __DIR__ . '/src/Finance/Routes/AdminWallet.php') === null) return;
// Edited by ACh
// Both channel editors require the same Telegram administrator validation.
if (($data == "editRewardChannel" || $data == "editLockChannel") &&
    ($from_id == $admin || $userInfo['isAdmin'] == true)) {
    if (!setUser($data)) return;
    try {delMessage();} catch(Throwable $ignored){}
    sendMessage($data == "editRewardChannel"
        ? \achbotMessage('bot.bot.edit_reward_channel.message.1f35a73f71')
        : \achbotMessage('bot.bot.edit_lock_channel.message.b324b87609'), $cancelKey, 'HTML');
    return;
}

if (
    isset($update->message->text) && !isset($update->callback_query) &&
    ($userInfo['step'] == "editRewardChannel" || $userInfo['step'] == "editLockChannel") &&
    ($from_id == $admin || $userInfo['isAdmin'] == true) &&
    $text != \achbotMessage('legacy_buttons.cancel')
) {
    $achbotRewardChannelEditor = $userInfo['step'] == "editRewardChannel";
    $text = trim($text);

    $me = bot('getMe');
    if (!$me || empty($me->ok)) {
        sendMessage(\achbotMessage('bot.bot.edit_reward_channel.message.eef6d10f94'),null,'HTML');
        exit;
    }
    $botId = $me->result->id;

    $chat = bot('getChat', ['chat_id' => $text]);
    if (!$chat || empty($chat->ok) || empty($chat->result->id)) {
        sendMessage(\achbotMessage('bot.bot.edit_reward_channel.message.2f497eef41'),null,'HTML');
        exit;
    }
    $chatId = $chat->result->id;

    $result = bot('getChatMember', ['chat_id' => $chatId, 'user_id' => $botId]);
    if ($result && !empty($result->ok) && isset($result->result->status) && $result->result->status === "administrator") {
        // Rewards need the resolved numeric identity; the lock keeps the
        // operator's trimmed destination (including an entered username).
        if (!setSettings($achbotRewardChannelEditor ? 'rewardChannel' : 'lockChannel',
            $achbotRewardChannelEditor ? (string)$chatId : $text,$userInfo)) return;
        \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.saved_successfuly'));
        sendMessage(\achbotMessage('legacy_messages.change_bot_settings_message'), getGateWaysKeys(), 'HTML');
        exit;
    }

    sendMessage($achbotRewardChannelEditor
        ? \achbotMessage('bot.bot.edit_reward_channel.message.f400fa3a23')
        : \achbotMessage('legacy_messages.the_bot_in_not_admin'), null, 'HTML');
}

// End Edited by ACh

if($data=="editSupportID" && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    if (!setUser($data)) return;
    try {delMessage();} catch(Throwable $ignored){}
    sendMessage(\achbotMessage('bot.bot.edit_support_i_d.message.2e136a38a2'),$cancelKey,'HTML');
    return;
}

if(isset($update->message->text) && !isset($update->callback_query) && $userInfo['step'] == "editSupportID" && ($from_id == $admin || $userInfo['isAdmin'] == true) && $text != \achbotMessage('legacy_buttons.cancel')){
    $supportText=is_string($text)?trim($text):'';
    $supportUrl=\AchBot\Presentation\Text\destinationUrl($supportText);
    if ($supportText!=='/clear' && $supportUrl==='') {
        sendMessage(achbotMessage('instance_content.invalid_destination'),$cancelKey,'HTML');
        return;
    }
    if (!setSettings('supportID',$supportText==='/clear'?'':$supportText,$userInfo)) {
        sendMessage(achbotMessage('instance_content.save_unavailable'),$cancelKey,'HTML');
        return;
    }
    \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('bot.bot.edit_support_i_d.message.6279ae207e'));
    sendMessage(\achbotMessage('legacy_messages.change_bot_settings_message'), getGateWaysKeys(), 'HTML');
    exit();
}

if ((require __DIR__ . '/src/Purchase/EntryAndBulk.php') === null) return;
if($data=="messageToSpeceficUser" && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    if (!setUser($data)) return;
    try {delMessage();} catch(Throwable $ignored){}
    sendMessage(\achbotMessage('legacy_messages.send_user_id'), $cancelKey, 'HTML');
    return;
}
if(isset($update->message->text) && !isset($update->callback_query) && $userInfo['step'] == "messageToSpeceficUser" && $text != \achbotMessage('legacy_buttons.cancel') && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    if(!is_numeric($text)){
        sendMessage(\achbotMessage('legacy_messages.send_only_number'), null, 'HTML');
        exit();
    }
    $stmt = $connection->prepare("SELECT * FROM `users` WHERE `userid` = ?");
    $stmt->bind_param("i", $text);
    $stmt->execute();
    $usersCount = $stmt->get_result()->num_rows;
    $stmt->close();

    if($usersCount > 0 ){
        if (!setUser("sendMessageToUser" . $text)) return;
        sendMessage(\achbotMessage('bot.bot.process_callback_query.message.d57aef02e2'), null, 'HTML');
        return;
    }else{
        sendMessage(\achbotMessage('legacy_messages.user_not_found'), null, 'HTML');
    }
}

if ((require __DIR__ . '/src/Broadcast/Routes.php') === null) return;

if ((require __DIR__ . '/src/Purchase/Catalogue.php') === null) return;
if (($achbotV8Result = require __DIR__ . '/src/Finance/Routes/DiscountEntry.php') === null) return;
if ((require __DIR__ . '/src/Purchase/TrialCatalogue.php') === null) return;
if ((require __DIR__ . '/src/Purchase/SelectPlan.php') === null) return;
if ((require __DIR__ . '/src/Finance/Routes/Checkout.php') === null) return;
if($data=="availableServers2" && ($botState['individualExistence']??'off')==='on'){
    $keys = [[
        ['text'=>\achbotMessage('bot.bot.process_callback_query.button.423ff3a159'),'callback_data'=>"wizwizch"],
        ['text'=>\achbotMessage('bot.bot.process_callback_query.button.d9772fd001'),'callback_data'=>"wizwizch"],
        ['text'=>\achbotMessage('bot.bot.process_callback_query.button.0b29754285'),'callback_data'=>"wizwizch"]
    ]];
    foreach (achbotSaleablePlans($connection) as $plan) {
        $keys[] = [
            ['text'=>$plan['capacity'].\achbotMessage('bot.bot.process_callback_query.text.d789169bd3'),'callback_data'=>"wizwizch"],
            ['text'=>$plan['title'],'callback_data'=>"wizwizch"],
            ['text'=>$plan['server_title'],'callback_data'=>"wizwizch"]
        ];
    }
    $keys[] = [['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>"mainMenu"]];
    editText($message_id, \achbotMessage('bot.bot.process_callback_query.message.e8f25aae49'), json_encode(['inline_keyboard'=>$keys]));
    return;
}
if ((require __DIR__ . '/src/Agent/Applications.php') === null) return;
if ((require __DIR__ . '/src/Plans/Intervals.php') === null) return;
require __DIR__ . '/src/Admin/Bans.php';
if($data=="mainMenuButtons" && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    editText($message_id,\achbotMessage('bot.bot.process_callback_query.message.70afb19fd8'),getMainMenuButtonsKeys());
}
if(preg_match('/\AdelMainButton([1-9][0-9]*)\z/D',$data,$match) && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    if (!achbotDeleteContentSetting($connection,(int)$from_id,(int)$admin,(int)$match[1],'main')) return;

    alert(\achbotMessage('labels.deleted_successfully'));
    editText($message_id,\achbotMessage('bot.bot.process_callback_query.message.70afb19fd8'),getMainMenuButtonsKeys());
}
if($data == "addNewMainButton" && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    if (!setUser($data)) return;
    try {delMessage();} catch(Throwable $ignored){}
    sendMessage(\achbotMessage('bot.bot.process_callback_query.message.ed098f7f93'),$cancelKey, 'HTML');
    return;
}
if(isset($update->message->text) && !isset($update->callback_query) && $userInfo['step'] == "addNewMainButton" && $text != \achbotMessage('legacy_buttons.cancel') && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    if(!isset($update->message->text)){
        sendMessage(\achbotMessage('bot.bot.process_callback_query.message.0caee5986d'), null, 'HTML');
        exit();
    }
    if (!setUser("setMainButtonAnswer" . $text)) return;
    sendMessage(\achbotMessage('bot.bot.process_callback_query.message.ea8c224138'), null, 'HTML');
    return;
}

if (isset($update->message->text) && !isset($update->callback_query) && $text!==achbotMessage('legacy_buttons.cancel') && preg_match('/^setMainButtonAnswer(.*)/', $userInfo['step'], $match) && ($from_id == $admin || $userInfo['isAdmin'] == true)) {
    if (!isset($update->message->text)) {
        sendMessage(\achbotMessage('bot.bot.process_callback_query.message.0caee5986d'), null, 'HTML');
        exit();
    }
    $btn = "MAIN_BUTTONS" . trim($match[1]);
    $encoded = substr(json_encode($text,JSON_THROW_ON_ERROR),1,-1);
    $closed=\AchBot\Telegram\Conversation\transitionEditor($connection,(int)$from_id,$userInfo,'none',null,
        static function(mysqli $db) use($btn,$encoded,$from_id,$admin): void {
            if (!achbotAdminCanLocked($db,(int)$from_id,(int)$admin,'operations')) throw new DomainException('main_button_role_revoked');
            $q=achbotProviderStatement($db,'INSERT INTO setting(type,value) VALUES (?,?)','ss',[$btn,$encoded]);$q->close();
        });
    if (!$closed) return;
    \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.saved_successfuly'));
    sendMessage(\achbotMessage('bot.bot.process_callback_query.message.70afb19fd8'), getMainMenuButtonsKeys(), 'HTML');
}

require __DIR__ . '/src/Admin/Unban.php';
if ((require __DIR__ . '/src/Purchase/TrialProvision.php') === null) return;
if (preg_match('/\AshowMainButtonAns([1-9][0-9]*)\z/D', $data, $match)) {
    $stmt = $connection->prepare("SELECT value FROM setting WHERE id=? AND ".achbotMainButtonNamespace());
    $stmt->bind_param("i", $match[1]);
    $stmt->execute();
    $info = $stmt->get_result()->fetch_assoc();
    $stmt->close();
    if (!$info) return;

    $keys = json_encode([
        'inline_keyboard' => [
            [
                ['text' => \achbotMessage('legacy_buttons.back_to_main'), 'callback_data' => "mainMenu"],
                ['text' => \achbotMessage('legacy_buttons.invite_friends'), 'callback_data' => "inviteFriends"]
            ]
        ]
    ], JSON_UNESCAPED_UNICODE);

    $raw = $info['value'] ?? '';
    $decoded = json_decode('"' . $raw . '"');
    if ($decoded === null && json_last_error() !== JSON_ERROR_NONE) {
        $decoded = $raw;
    }
    $decoded = str_replace(["<br />", "<br/>", "<br>"], "\n", $decoded);

    $res = editText($message_id, $decoded, $keys, 'HTML');
    if (!$res || (isset($res->ok) && !$res->ok)) {
        delMessage();
        sendMessage($decoded, $keys, 'HTML');
    }
}

require __DIR__ . '/src/Agent/Rejected.php';
if ((require __DIR__ . '/src/Subscription/ExternalAccounts.php') === null) return;

// END Edit by ACh

if ((require __DIR__ . '/src/Subscription/ManualAccounts.php') === null) return;

if ((require __DIR__ . '/src/Subscription/OrderManagement.php') === null) return;

if ((require __DIR__ . '/src/Subscription/ConfigRefresh.php') === null) return;

if ((require __DIR__ . '/src/Plans/Administration.php') === null) return;
if ((require __DIR__ . '/src/Subscription/CustomerRoutes.php') === null) return;

if ((require __DIR__ . '/src/Finance/Routes/RenewalCheckout.php') === null) return;
if ((require __DIR__ . '/src/Subscription/AccountTransfers.php') === null) return;

if($data=="giftVolumeAndDay" && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    $stmt = $connection->prepare("SELECT * FROM `server_info` WHERE `active` = 1 and `state` = 1");
    $stmt->execute();
    $respd = $stmt->get_result();
    $stmt->close();
    if($respd->num_rows == 0){
        alert(\achbotMessage('bot.bot.process_callback_query.alert.c0aaf0af38'),true);
        exit;
    }
    $keyboard = [];
    while($cat = $respd->fetch_assoc()){
        $sid = $cat['id'];
        $name = $cat['title'];
        $keyboard[] = ['text' => "$name", 'callback_data' => "giftToServer{$sid}"];
    }
    $keyboard = array_chunk($keyboard,2);
    $keyboard[] = [['text' => \achbotMessage('legacy_buttons.back_button'), 'callback_data' => "managePanel"]];
    editText($message_id, \achbotMessage('bot.bot.process_callback_query.message.997b4e1b83'),json_encode([
            'inline_keyboard' => $keyboard
        ]));
}
if(preg_match('/^giftToServer(\d+)/',$data,$match) && ($from_id == $admin || $userInfo['isAdmin'] == true)){
    delMessage();
    $sid = $match[1];
    $keyboard = [
        [['text' => \achbotMessage('bot.bot.process_callback_query.button.e2a9773071'), 'callback_data' => "giftToAll{$sid}"]],
        [['text' => \achbotMessage('bot.bot.process_callback_query.button.b80add87e4'), 'callback_data' => "giftToUser{$sid}"]],
        [['text' => \achbotMessage('legacy_buttons.back_button'), 'callback_data' => "giftVolumeAndDay"]]
    ];
    sendMessage(\achbotMessage('bot.bot.process_callback_query.message.41aa3dcaf2'), json_encode(['inline_keyboard' => $keyboard]), 'HTML');
}
if(preg_match('/^giftToAll(\d+)/', $data, $match) && ($from_id == $admin || $userInfo['isAdmin'] == true)) {
    if (!setUser('giftServerDay' . $match[1])) return;
    sendMessage(\achbotMessage('bot.bot.process_callback_query.message.dc1943b7b1'), $cancelKey, 'HTML');
    return;
}
// ACHBOT_DIRECT_GIFT_ROUTE_BEGIN
// Source-authenticated private Telegram input only. The direct-gift module
// owns the entire privilege/step/claim lifecycle; do not call setUser() here.
require_once __DIR__ . '/src/Subscription/DirectGift.php';
if (is_string($data) &&
    preg_match('/\AgiftToUser([1-9][0-9]*)\z/D',$data,$directGiftMatch)) {
    try {
        $directSource=achbotDirectGiftWebhook(
            $update,(int)$from_id,(int)$chat_id,(int)$message_id,$data,'callback');
    } catch (Throwable $e) {
        error_log('direct_gift_callback_untrusted');
        return;
    }
    try {
        $created=achbotDirectGiftStart($connection,$directSource,
            (int)$directGiftMatch[1],(int)$admin);
        if ($created) {
            sendMessage(\achbotMessage('bot.bot.process_callback_query.message.8386c28679'),$cancelKey, 'HTML');
        } else {
            sendMessage(\achbotMessage('bot.bot.process_callback_query.message.a4712f82bb'), null, 'HTML');
        }
    } catch (Throwable $e) {
        error_log('direct_gift_start_unconfirmed');
        try {sendMessage(\achbotMessage('bot.bot.process_callback_query.message.97447b213e'), null, 'HTML');}
        catch (Throwable $ignored) {}
    }
    return;
}
if (is_string($userInfo['step']??null) &&
    str_starts_with($userInfo['step'],'achbotDirectGift')) {
    $directStep=$userInfo['step'];
    try {
        $directSource=achbotDirectGiftWebhook(
            $update,(int)$from_id,(int)$chat_id,(int)$message_id,$text,'message');
    } catch (Throwable $e) {
        error_log('direct_gift_message_untrusted');
        return;
    }
    if ($text===\achbotMessage('legacy_buttons.cancel')) {
        try {
            achbotDirectGiftCancel($connection,$directSource,(int)$admin,$directStep);
            sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.ac0da574b4'),$removeKeyboard, 'HTML');
        } catch (Throwable $e) {
            error_log('direct_gift_cancel_unconfirmed');
            try {sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.e0e7fe8fcb'), null, 'HTML');}
            catch (Throwable $ignored) {}
        }
        return;
    }
    try {
        if (str_starts_with($directStep,'achbotDirectGiftRemark:')) {
            achbotDirectGiftAdvance($connection,$directSource,(int)$admin,
                $directStep,$text);
            sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.ceaba67bc5'), null, 'HTML');
            return;
        }
        if (str_starts_with($directStep,'achbotDirectGiftDay:')) {
            achbotDirectGiftAdvance($connection,$directSource,(int)$admin,
                $directStep,$text);
            sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.2ff3f6e643'), null, 'HTML');
            return;
        }
        if (!str_starts_with($directStep,'achbotDirectGiftVolume:'))
            throw new RuntimeException('direct_gift_step_unknown');
        $directClaim=achbotDirectGiftClaim($connection,$directSource,(int)$admin,
                                          $directStep,$text);
    } catch (InvalidArgumentException $e) {
        try {sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.430119925b'), null, 'HTML');}
        catch (Throwable $ignored) {}
        return;
    } catch (Throwable $e) {
        if (str_starts_with($directStep,'achbotDirectGiftRemark:') && $e->getMessage()==='direct_gift_order_missing') {
            sendMessage(achbotMessage('admin_settings.direct_gift_order_missing'),null,'HTML');
            return;
        }
        if ($e->getMessage()==='direct_gift_duplicate_source_conflict')
            error_log('direct_gift_source_provenance_conflict update_id='.(int)$directSource['update_id']);
        else error_log('direct_gift_claim_or_step_unconfirmed');
        try {sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.e411fd7a97'), null, 'HTML');}
        catch (Throwable $ignored) {}
        return;
    }
    if (!$directClaim['claimed']) {
        try {
            if ($directClaim['reason']==='hold') {
                sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.71a178ae08').
                    $directClaim['id'].\achbotMessage('bot.bot.gift_volume_and_day.message.f988eb99dc'), null, 'HTML');
            } else {
                sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.8c36c4327a'), null, 'HTML');
            }
        } catch (Throwable $ignored) {}
        return;
    }
    $directChange=['remark'=>$directClaim['order']['remark']];
    $directChange['order_id']=$directClaim['order']['id'];
    $directChange['operation_key']='telegram:'.(int)$directSource['update_id'].':edit';
    if ($directClaim['days']>0) $directChange['plus_day']=$directClaim['days'];
    if ($directClaim['volume_mb']>0)
        $directChange['plus_volume']=intdiv($directClaim['volume_mb'],1024);
    $directFailure='direct_gift_provider_unverified';
    try {
        // A claim was committed before this potentially non-idempotent edit.
        // Neither a failed result nor a lost response authorizes a retry.
        achbotDirectGiftPreEffect($connection,$directClaim,
            (int)$directSource['actor_id'],(int)$admin);
        $directResult=achbotApplyServiceEdit($connection,
            $directClaim['order']['server_id'],$directChange,$directClaim['target']);
        if (!is_object($directResult))
            throw new RuntimeException('direct_gift_result_invalid');
        // Preserve safe machine-readable provider codes for operator review
        // without emitting raw HTTP, database or credential details.
        $directProviderCode=$directResult->msg??null;
        if (is_string($directProviderCode) &&
            preg_match('/\A[a-z0-9_]{1,70}\z/D',$directProviderCode)===1)
            $directFailure='provider_'.$directProviderCode;
        achbotDirectGiftComplete($connection,$directClaim,$directResult);
    } catch (Throwable $e) {
        if ($e->getMessage()==='direct_gift_result_unverified' &&
            $directFailure!=='direct_gift_provider_unverified') {
            // Retain the validated provider result code for reconciliation.
        } elseif (in_array($e->getMessage(),[
            'direct_gift_preflight_order_changed',
            'direct_gift_preflight_target_changed',
            'direct_gift_admin_revoked','direct_gift_order_changed',
            'direct_gift_result_invalid','direct_gift_result_unverified',
            'direct_gift_expiry_did_not_increase',
            'direct_gift_local_identity_changed'
        ],true)) $directFailure=$e->getMessage();
        else $directFailure='direct_gift_effect_or_sql_unconfirmed';
        error_log('direct_gift_review source_id='.
            (int)$directClaim['id'].' reason='.$directFailure);
        achbotDirectGiftReview($connection,$directClaim,$directFailure);
        try {
            sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.5999ce86f9').
                $directClaim['id'].\achbotMessage('bot.bot.gift_volume_and_day.message.e36a2dd90a'), null, 'HTML');
        } catch (Throwable $ignored) {
            error_log('direct_gift_review_notice_unconfirmed');
        }
        return;
    }
    achbotOperationalReportDispatch($connection,'direct:'.$directClaim['id']);
    try {
        sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.df8d2180ae').
            $directClaim['id'].').',$removeKeyboard, 'HTML');
        sendMessage(\achbotCurrentMessage('reached_main_menu'), getMainKeys(), 'HTML');
    } catch (Throwable $noticeFailure) {
        error_log('direct_gift_success_notice_unconfirmed');
    }
    return;
}
// ACHBOT_DIRECT_GIFT_ROUTE_END

if(preg_match('/^giftServerDay([1-9][0-9]*)$/D',$userInfo['step'], $match) && ($from_id == $admin || $userInfo['isAdmin'] == true) && $text != \achbotMessage('legacy_buttons.cancel')){
    $giftInput=\AchBot\Presentation\Text\decimalDigits((string)$text);
    if(is_numeric($giftInput)){
        $giftDays=achbotWholeServiceUnits($giftInput,achbotServiceDaysMax(),true);
        if($giftDays!==null){
            if (!setUser('giftServerVolume' . $match[1] . "_" . $giftDays)) return;
            sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.9ab673c836'), null, 'HTML');
            return;
        }else sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.40747d2ee6'), null, 'HTML');
    }else sendMessage(\achbotMessage('legacy_messages.numeric_service_units'), null, 'HTML');
}
if(preg_match('/^giftServerVolume([1-9][0-9]*)_(0|[1-9][0-9]*)$/D',$userInfo['step'],$match) && ($from_id == $admin || $userInfo['isAdmin'] == true) && $text != \achbotMessage('legacy_buttons.cancel')){
    $giftInput=\AchBot\Presentation\Text\decimalDigits((string)$text);
    if(is_numeric($giftInput)){
        if($giftInput >= 0){
            // Bind the new-format job provenance atomically with its queue
            // row. Old zero-offset jobs may already have remote effects.
            $volume=filter_var($giftInput,FILTER_VALIDATE_INT,
                ['options'=>['min_range'=>0,'max_range'=>2147483647]]);
            $days=filter_var($match[2],FILTER_VALIDATE_INT,
                ['options'=>['min_range'=>0,'max_range'=>achbotServiceDaysMax()]]);
            $sid=filter_var($match[1],FILTER_VALIDATE_INT,
                ['options'=>['min_range'=>1,'max_range'=>2147483647]]);
            if (!preg_match('/^(0|[1-9][0-9]*)$/D',$giftInput) ||
                $volume===false || $days===false || $sid===false ||
                ($volume===0 && $days===0) ||
                ($volume>0 && $volume%1024!==0)) {
                sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.dda8b45a3f'), null, 'HTML');
            } else {
                // Source authority comes from THIS received Telegram text
                // update, not cached step text or a callback's old bot text.
                // One source can own only one permanent batch identity.
                $giftStep='giftServerVolume'.$sid.'_'.$days;
                try {
                    require_once __DIR__ . '/src/Subscription/GiftBatch.php';
                    $giftSource=achbotGiftTelegramSource(
                        $update,$from_id,$chat_id,$message_id,$text);
                    $giftEnqueue=achbotGiftNewBatch(
                        $connection,$sid,$volume,$days,
                        $giftSource,(int)$admin,$giftStep);
                } catch (Throwable $giftEnqueueError) {
                    // An unknown COMMIT acknowledgement can mean the batch
                    // exists. Never submit a replacement job with a new
                    // source identity or claim failed SQL is absent.
                    sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.6463835f72'), null, 'HTML');
                    return;
                }
                // The one-time wizard step was consumed atomically with
                // a NEW job; replay of an existing source never modifies
                // administrator state. Only notifications follow COMMIT.
                try {
                    if ($giftEnqueue['created']) {
                        sendMessage(\achbotMessage('legacy_messages.saved_successfuly'),$removeKeyboard, 'HTML');
                    } else {
                        sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.b155540ffb'),
                                    $removeKeyboard, 'HTML');
                    }
                    sendMessage(\achbotCurrentMessage('reached_main_menu'), getMainKeys(), 'HTML');
                } catch (Throwable $giftNoticeError) {
                    error_log('gift_enqueue_telegram_notice_unconfirmed');
                }
            }
        }else sendMessage(\achbotMessage('bot.bot.gift_volume_and_day.message.40747d2ee6'), null, 'HTML');
    }else sendMessage(\achbotMessage('legacy_messages.numeric_service_units'), null, 'HTML');
}
else {
    require __DIR__ . '/src/Subscription/AccountDeletion.php';
}
if ((require __DIR__ . '/src/Finance/Routes/Extensions.php') === null) return;
if ((require __DIR__ . '/src/Plans/Categories.php') === null) return;
if(($data=='serversSetting' || preg_match('/^nextServerPage(\d+)/',$data,$match)) and ($from_id == $admin || $userInfo['isAdmin'] == true)){
    if(isset($match[1])) $keys = getServerListKeys($match[1]);
    else $keys = getServerListKeys();

    editText($message_id,\achbotMessage('bot.bot.servers_setting.message.4c0e6ed6fc'),$keys);
}
if(preg_match('/^toggleServerState([1-9][0-9]*)_([0-9]+)$/D',(string)$data,$match) &&
    achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'servers')){
    $serverId=(int)$match[1];$offset=(int)$match[2];
    $stmt=$connection->prepare('SELECT id FROM server_info WHERE id=? AND active=1');
    $stmt->bind_param('i',$serverId);$stmt->execute();$exists=$stmt->get_result()->fetch_assoc();$stmt->close();
    if (!$exists) {alert(\achbotMessage('admin_settings.management.management_stale'),true);return;}
    $choices=[
        [1,'admin_settings.management.server_state_full'],
        [2,'admin_settings.management.server_state_renew_only'],
        [0,'admin_settings.management.server_state_off'],
    ];
    $keys=[];
    foreach ($choices as [$mode,$label]) $keys[]=[[
        'text'=>\achbotMessage($label),'callback_data'=>"setServerState{$serverId}_{$mode}_{$offset}"
    ]];
    $keys[]=[['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>'nextServerPage'.$offset]];
    editText($message_id,\achbotMessage('admin_settings.management.server_state_prompt'),
        json_encode(['inline_keyboard'=>$keys],JSON_UNESCAPED_UNICODE),'HTML');
}
if(preg_match('/^setServerState([1-9][0-9]*)_([012])_([0-9]+)$/D',(string)$data,$match) &&
    achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'servers')){
    $serverId=(int)$match[1];$mode=(int)$match[2];$offset=(int)$match[3];
    $stmt=$connection->prepare('UPDATE server_info SET state=? WHERE id=? AND active=1');
    $stmt->bind_param('ii',$mode,$serverId);$stmt->execute();
    $stmt->close();
    $stmt=$connection->prepare('SELECT state FROM server_info WHERE id=? AND active=1');
    $stmt->bind_param('i',$serverId);$stmt->execute();$saved=$stmt->get_result()->fetch_assoc();$stmt->close();
    if (!$saved || (int)$saved['state']!==$mode) {
        alert(\achbotMessage('admin_settings.management.management_stale'),true);return;
    }
    if ($mode===2) alert(\achbotMessage('admin_settings.management.server_retired'));
    elseif ($mode===1) alert(\achbotMessage('admin_settings.management.server_state_full'));
    else alert(\achbotMessage('admin_settings.management.server_state_off'));
    editText($message_id,\achbotMessage('bot.bot.servers_setting.message.4c0e6ed6fc'),
        getServerListKeys($offset));
}
if(preg_match('/^showServerSettings(\d+)_(\d+)/',$data,$match) and ($from_id == $admin || $userInfo['isAdmin'] == true)){
    $keys = getServerConfigKeys($match[1], $match[2]);
    $serverPage=achbotManagementRow($connection,'SELECT title FROM server_info WHERE id=?','i',[(int)$match[1]]);
    $cname=(string)($serverPage['title']??'');
    editText($message_id,\achbotMessageHtml('bot.bot.servers_setting.message.ac9cd6d52a', ['cname' => $cname]),$keys,'HTML');
}
// Define real-panel identity groups centrally, before assigning them to
// logical server entries. A group is trusted admin configuration, never
// inferred from endpoint aliases or credential equality.
if ($data === 'managePanelGroups' &&
    ($from_id == $admin || ($userInfo['isAdmin'] ?? false))) {
    editText($message_id, \achbotMessage('bot.bot.manage_panel_groups.message.59d5170317'),
        getPanelGroupsManagementKeys());
    return;
}
if ($data === 'addPanelGroup' &&
    ($from_id == $admin || ($userInfo['isAdmin'] ?? false))) {
    if (!setUser('newPanelGroup')) return;
    sendMessage(\achbotMessage('bot.bot.add_panel_group.message.01f02c2ac6')
        . \achbotMessage('bot.bot.add_panel_group.message.31116063c0'), $cancelKey, 'HTML');
    return;
}
if (isset($update->message->text) && !isset($update->callback_query) && ($userInfo['step'] ?? '') === 'newPanelGroup' &&
    $text != \achbotMessage('legacy_buttons.cancel') &&
    ($from_id == $admin || ($userInfo['isAdmin'] ?? false))) {
    if (!achbotGroupNameValid((string)$text)) {
        sendMessage(\achbotMessage('bot.bot.add_panel_group.message.c697bdb683'), null, 'HTML');
        return;
    }
    try {
        // Creation owns the transaction and cross-connection catalog lock.
        $groupId = achbotCreatePanelGroupRecord($connection, $text);
        if ($groupId === null) {
            sendMessage(\achbotMessage('bot.bot.add_panel_group.message.cfb10ede6f'), null, 'HTML');
            return;
        }
    } catch (\Throwable $e) {
        sendMessage(\achbotMessage('bot.bot.add_panel_group.message.7c6b361e59'), null, 'HTML');
        return;
    }
    if (!setUser()) return;
    \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('bot.bot.add_panel_group.message.1de4f68601'));
    sendMessage(\achbotMessage('bot.bot.manage_panel_groups.message.59d5170317'), getPanelGroupsManagementKeys(), 'HTML');
    return;
}
if (preg_match('/^deletePanelGroup_(\d+)$/D', (string)($data ?? ''), $groupMatch) &&
    ($from_id == $admin || ($userInfo['isAdmin'] ?? false))) {
    $connection->begin_transaction();
    try {
        $stmt = $connection->prepare(
            "SELECT id FROM setting WHERE id = ? AND type = 'ACHBOT_PANEL_GROUP' FOR UPDATE"
        );
        $gid = (int)$groupMatch[1];
        $stmt->bind_param('i', $gid);
        $stmt->execute();
        $exists = $stmt->get_result()->num_rows === 1;
        $stmt->close();
        $removed = $exists && achbotDeletePanelGroupRecord($connection, $gid);
        $connection->commit();
    } catch (\Throwable $e) {
        $connection->rollback();
        alert(\achbotMessage('bot.bot.add_panel_group.alert.a77f2c705d'), true);
        return;
    }
    alert($removed ? \achbotMessage('bot.bot.add_panel_group.alert.2b2b180a96') :
        \achbotMessage('bot.bot.add_panel_group.alert.cc8538eba9'), true);
    editText($message_id, \achbotMessage('bot.bot.add_panel_group.message.def9f141f2'), getPanelGroupsManagementKeys());
    return;
}
// Server creation uses the actor-owned management wizard above.
// Admin server settings: select an EXISTING panel group, never a
// free-text value or automatic URL/username-based identity.
if (preg_match('/^editPanelGroup(\d+)$/D', (string)($data ?? ''), $groupMatch) &&
    ($from_id == $admin || ($userInfo['isAdmin'] ?? false))) {
    $id = (int)$groupMatch[1];
    $stmt = $connection->prepare("SELECT type FROM server_config WHERE id = ?");
    $stmt->bind_param('i', $id);
    $stmt->execute();
    $panel = $stmt->get_result()->fetch_assoc();
    $stmt->close();
    if (!achbotSupportsPanel($panel['type'] ?? null)) {
        alert(\achbotMessage('bot.bot.addserver_name.alert.27e6f9c466'), true);
        return;
    }
    sendMessage(\achbotMessage('bot.bot.addserver_name.message.c31e264971'),
        getPanelGroupKeys($id), 'HTML');
    return;
}
if (preg_match('/^setServerPanelGroup_(\d+)_(\d+)$/D', (string)($data ?? ''), $groupMatch) &&
    ($from_id == $admin || ($userInfo['isAdmin'] ?? false))) {
    $id = (int)$groupMatch[1];
    $groupId = (int)$groupMatch[2];
    if ($id <= 0) {
        alert(\achbotMessage('bot.bot.addserver_name.alert.48259ae799'), true);
        return;
    }
    $connection->begin_transaction();
    try {
        $stmt = $connection->prepare("SELECT type FROM server_config WHERE id = ? FOR UPDATE");
        $stmt->bind_param('i', $id);
        $stmt->execute();
        $panel = $stmt->get_result()->fetch_assoc();
        $stmt->close();
        if (!achbotSupportsPanel($panel['type'] ?? null)) {
            $connection->rollback();
            alert(\achbotMessage('bot.bot.addserver_name.alert.9ee9f25355'), true);
            return;
        }
        achbotSetPanelGroup($connection, $id, $groupId);
        $connection->commit();
    } catch (\Throwable $e) {
        $connection->rollback();
        alert(\achbotMessage('bot.bot.addserver_name.alert.a5625b915f'), true);
        return;
    }
    sendMessage(\achbotMessage('bot.bot.addserver_name.message.9495c6622a'), getServerConfigKeys($id), 'HTML');
    return;
}
if ((require __DIR__ . '/src/Subscription/SubLinkSettings.php') === null) return;

if(preg_match('/^wizwizdeleteserver([1-9][0-9]*)$/D',(string)$data,$match)){
    try {
        $confirmation=achbotAdminIntentIssue($connection,(int)$from_id,(int)$admin,
            'server',(int)$match[1],$update,(string)$data);
        editText($message_id,\achbotMessage('admin_settings.management.server_delete_confirm'),json_encode(['inline_keyboard'=>[
            [['text'=>\achbotMessage('labels.confirm_yes'),'callback_data'=>$confirmation],
             ['text'=>\achbotMessage('bot.bot.addserver_name.button.f47dddc181'),'callback_data'=>str_replace('yesDeleteServer','cancelDeleteServer',$confirmation)]]
        ]],JSON_UNESCAPED_UNICODE));
    } catch (Throwable $error) {
        error_log('achbot_server_delete_warning_deferred');
        alert(achbotManagementText('management_stale'),true);
    }
    return;
}
// Confirmed server deletion is handled exclusively by achbotHandleManagementFields()
// at ingress. Never retain a broader legacy fallback that can bypass the
// physical-account, payment and journal recovery admission checks.
if ((require __DIR__ . '/src/Finance/Routes/PromotionAdministration.php') === null) return;
if (($achbotV8Result = require __DIR__ . '/src/Finance/Routes/DiscountAdministration.php') === null) return;
if($data == "managePanel" and (($from_id == $admin || $userInfo['isAdmin'] == true))){

    // Cached $userInfo may predate a concurrent financial commit. For any
    // pending adjustment, cancellation must acquire the SAME operator lock
    // and claim the exact step before saying funds were not moved.
    $walletStepBeforePanel = (string)($userInfo['step'] ?? '');
    $walletPanelCancellation = achbotAdminWalletIsPendingStep($walletStepBeforePanel);
    $walletPanelOutcome = null;
    $panelEditorClosed = false;
    if ($walletPanelCancellation) {
        $walletPanelOutcome = achbotCancelAdminWalletPendingStep(
            $connection, (int)$from_id, $walletStepBeforePanel, (int)$admin
        );
        $panelEditorClosed = $walletPanelOutcome === 'canceled';
    } else {
        if (!\AchBot\Telegram\Conversation\source($update,(int)$from_id,true)) return;
        $closed=\AchBot\Telegram\Conversation\transitionEditor($connection,(int)$from_id,$userInfo,update:$update);
        if ($closed===null) return;
        $panelEditorClosed = !in_array($closed['step'],['','none'],true);
    }
    if ($panelEditorClosed)
        \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.operation_canceled'),(int)$from_id);
    $msg = \achbotMessage('bot.bot.manage_panel.msg.5db5d59c90', ['first_name' => $first_name]);
    if ($walletPanelOutcome === 'canceled') {
        $msg .= \achbotMessage('bot.bot.manage_panel.msg.7d8f330c92');
    } elseif ($walletPanelCancellation) {
        // Stale/ambiguous database state is NOT proof of cancellation.
        $msg .= \achbotMessage('bot.bot.manage_panel.msg.19a94a73a2');
    }
    editText($message_id, $msg, getAdminKeys());
}
if($data == 'reciveApplications') {
    $stmt = $connection->prepare("SELECT * FROM `needed_sofwares` WHERE `status`=1");
    $stmt->execute();
    $respd= $stmt->get_result();
    $stmt->close();

    $keyboard = [];
    while($file =  $respd->fetch_assoc()){
        $link = $file['link'];
        $title = $file['title'];
        $keyboard[] = ['text' => "$title", 'url' => $link];
    }
    $helpChannelUrl=\AchBot\Presentation\Text\configuredDestination($botState,'helpChannel');
    if ($helpChannelUrl!=='') $keyboard[]=['text'=>achbotMessage('instance_content.help_button'),'url'=>$helpChannelUrl];
    $keyboard[] = ['text'=>\achbotMessage('legacy_buttons.back_to_main'),'callback_data'=>"mainMenu"];
    $keyboard = array_chunk($keyboard,1);
    editText($message_id, \achbotMessageHtml('bot.bot.recive_applications.message.ec86dead1a', ['supportID' => $supportID]), json_encode(['inline_keyboard'=>$keyboard]), "html");
}
// Final ordinary-editor cancellation (specialized workflows own theirs).
if ($text===\achbotMessage('legacy_buttons.cancel') &&
    \AchBot\Telegram\Conversation\source($update,(int)$from_id,false)) {
    require_once __DIR__.'/src/Finance/ManualCheckoutPresentation.php';
    if (achbotReceiptCancelNavigation($connection,(int)$from_id,$userInfo,$update)!==null) return;
    $closed=\AchBot\Telegram\Conversation\transitionEditor($connection,(int)$from_id,$userInfo,update:$update);
    if ($closed===null) return;
    $abandoned=\AchBot\Telegram\Conversation\abandonedEditorPresentation($closed,(int)$from_id);
    $home=achbotCurrentMessage('start_message');
    if ($abandoned==='inline') $home=achbotMessage('legacy_messages.operation_canceled')."\n\n".$home;
    else \AchBot\Telegram\Conversation\removeReplyKeyboard($abandoned==='idle'
        ?achbotCurrentMessage('reached_main_menu'):achbotMessage('legacy_messages.operation_canceled'));
    sendMessage($home, getMainKeys(), 'HTML');
    return;
}

?>
