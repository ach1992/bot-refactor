<?php
/** Current administrator discount configuration and presentation. */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__ . '/../../../messages/loader.php'; // ACHBOT_TEXT_CATALOG

require_once __DIR__ . '/../../Admin/Access.php';
require_once __DIR__.'/../../Telegram/Conversation.php';
require_once __DIR__.'/../../Panel/ProviderStorage.php';
require_once __DIR__.'/../DiscountUsage.php';
require_once __DIR__.'/../../Services/Funding.php';
if (!achbotAdminRequestAllowed(is_string($data??null)?$data:null,is_string($text??null)?$text:null,(string)($userInfo['step']??''))) {achbotAdminDeny();return;}


// All discount administration is private; other route includes remain independent.
if (!\AchBot\Telegram\Conversation\source($update,(int)$from_id,isset($update->callback_query))) return true;
if ((preg_match('/\A(?:discount_codes|addDiscount|editDiscount|delDiscount|editD|setDiscount|toggleDiscount|copyHash)/',(string)$data) ||
    preg_match('/\A(?:addDiscount|editDiscount|discountAudience|discountTarget|discountArchive|grantDiscountUser)/',(string)$userInfo['step'])) &&
    !achbotDiscountStorageReady($connection)) {
    achbotDiagnosticEvent('achbot.finance.discount_storage_unavailable',['actor_id'=>(int)$from_id,'reason'=>'discount_schema_invalid'],'error');
    if (isset($update->callback_query)) alert(achbotMessage('bot.bootstrap.unavailable'),true);
    else sendMessage(achbotMessage('bot.bootstrap.unavailable'),null,'HTML');
    return;
}


// BEGIN Manage discount
if(preg_match('/^discount_codes(_(\d+))?$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $page = isset($m[2]) ? (int)$m[2] : 1;
    if($page < 1) $page = 1;
    if (str_starts_with((string)$userInfo['step'],'discountArchive') &&
        !\AchBot\Telegram\Conversation\transitionEditor($connection,(int)$from_id,$userInfo,'none',null,null,$update)) return;

    editText($message_id, \achbotMessage('payment.discount_administration.message.bfaa0cb7fb'), getDiscountCodeKeys($page));
}

if (preg_match('/^discount_codes_archived(?:_(\d+))?$/D',$data,$m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')) {
    editText($message_id,achbotMessage('payment.discounts.admin_archived'),getDiscountCodeKeys((int)($m[1]??1),true));
    return;
}
function achbotDiscountCreationStep(string $next): bool {
    global $connection,$from_id,$admin,$userInfo,$update;
    $actor=(int)$from_id;$event=$update->update_id??null;
    if (!is_int($event) || $event<=0) return false;
    if (str_starts_with((string)$userInfo['step'],'addDiscount') &&
        \AchBot\Telegram\Conversation\editorOpeningGeneration($userInfo)===null) return false;
    return \AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$userInfo,$next,
        achbotServiceJson(['update'=>$event,'opened_at'=>time()]),
        static function(mysqli $db) use ($actor,$admin): void {
            if (!achbotAdminCanLocked($db,$actor,(int)$admin,'operations'))
                throw new DomainException('discount_editor_role_changed');
            achbotDiscountRequireFreshInputLocked($db,$actor,$GLOBALS['update']??null);
        },$update)!==null;
}
// شروع ساخت کد تخفیف جدید
if($data=="addDiscountCode" && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    if (!achbotDiscountCreationStep("addDiscountCode")) return;
    sendMessage(
        \achbotMessage('payment.discount_administration.add_discount_code.message.4c228aa43c').
        \achbotMessage('payment.discount_administration.add_discount_code.message.6d4dae8c41'),
        $cancelKey, 'HTML'
    ); 
    return;
} 

// دریافت متن کد تخفیف از ادمین
if(isset($update->message->text) && !isset($update->callback_query) && $userInfo['step'] == "addDiscountCode" && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    
    $code = trim($text);

    // فقط حروف انگلیسی، عدد و زیرخط
    if(!preg_match('/\A[A-Za-z0-9_]{1,100}\z/D', $code)){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.3a4d5b3bcb'), null, 'HTML');
        return;
    }

    // چک یکتا بودن کد تخفیف
    $stmt = $connection->prepare("SELECT `id` FROM `discounts` WHERE `hash_id` = ? AND archived_at IS NULL LIMIT 1");
    $stmt->bind_param("s", $code);
    $stmt->execute();
    $res = $stmt->get_result();
    $stmt->close();

    if($res->num_rows > 0){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.d4e0464259'), null, 'HTML');
        return;
    }

    // ذخیره موقت اطلاعات کد
    $dInfo = array();
    $dInfo['hash_id'] = $code;

    // رفتن به مرحله بعد: مقدار تخفیف
    if (!achbotDiscountCreationStep("addDiscountAmount" . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;
    sendMessage(
        \achbotMessage('payment.discount_administration.add_discount_code.message.75190ca5af').
        \achbotMessage('payment.discount_administration.add_discount_code.message.78fa15f8f0').
        \achbotMessage('payment.discount_administration.add_discount_code.message.90e96f0615'),
        $cancelKey, 'HTML'
    ); 
} 

// مقدار تخفیف (درصدی یا مبلغ ثابت)
if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^addDiscountAmount(.*)/',$userInfo['step'],$match) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    
    $dInfo = json_decode($match[1], true);
    if(!is_array($dInfo)) $dInfo = array();

    $parsed=achbotDiscountAdminAmount($text);
    if ($parsed!==null) {
        [$dInfo['type'],$dInfo['amount']]=$parsed;

        if (!achbotDiscountCreationStep("addDiscountDate" . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.1658fb52d4'), $cancelKey, 'HTML');
    }else{
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.84d623bbac'), null, 'HTML');
    }
} 

// مدت زمان (تاریخ انقضا بر حسب روز)
if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^addDiscountDate(.*)/',$userInfo['step'],$match) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    if(($days=achbotDiscountInteger(trim($text),0,max(0,intdiv(2147483647-time(),86400))))!==null){
        $dInfo = json_decode($match[1],true); 
        if(!is_array($dInfo)) $dInfo = array();

        $dInfo['date'] = $days != 0 ? time() + ($days * 24 * 60 * 60) : 0; 
         
        if (!achbotDiscountCreationStep("addDiscountCount" . json_encode($dInfo,JSON_UNESCAPED_UNICODE))) return;
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.1415403ff4'), $cancelKey, 'HTML');
    }else{
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.50cd9cde9a'), null, 'HTML');
    }
} 

// تعداد کل استفاده از کد
if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^addDiscountCount(.*)/',$userInfo['step'],$match) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    if(achbotDiscountInteger(trim($text),-1,2147483647)!==null){
        $dInfo = json_decode($match[1],true); 
        if(!is_array($dInfo)) $dInfo = array();

        $count = (int)$text;
        $dInfo['count'] = $count;
         
        if (!achbotDiscountCreationStep('addDiscountCanUse' . json_encode($dInfo,JSON_UNESCAPED_UNICODE))) return;
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.4359ee21ce'), $cancelKey, 'HTML');
    }else{
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.50cd9cde9a'), null, 'HTML');
    }
} 

// تعداد استفاده برای هر کاربر → بعدش انتخاب نوع کاربر (audience_type)
if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^addDiscountCanUse(.*)/',$userInfo['step'],$match) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    if(achbotDiscountInteger(trim($text),-1,2147483647)!==null){
        $dInfo = json_decode($match[1],true); 
        if(!is_array($dInfo)) $dInfo = array();

        $perUser = (int)$text;
        $dInfo['can_use'] = $perUser;

        // رفتن به مرحله انتخاب نوع کاربران هدف
        if (!achbotDiscountCreationStep('addDiscountAudience' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;

        $keys = [
            'inline_keyboard' => [
                [
                    ['text' => \achbotMessage('labels.all_users_button'),              'callback_data' => 'setDiscountAudience_all'],
                ],
                [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.8d713207b6'),             'callback_data' => 'setDiscountAudience_user'],
                ],
                [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.921ac284c7'),         'callback_data' => 'setDiscountAudience_agents'],
                ],
				[
					['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.04640cdbe9'),        'callback_data' => 'setDiscountAudience_non_agents'],
				],
                [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.3f8deb4819'),       'callback_data' => 'setDiscountAudience_buyers'],
                ],
                [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.2e948917ed'),        'callback_data' => 'setDiscountAudience_non_buyers'],
                ],
                [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.69b656b3b1'),      'callback_data' => 'setDiscountAudience_has_active_order'],
                ],
                [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.3decf2dd44'),       'callback_data' => 'setDiscountAudience_no_active_order'],
                ],
            ]
        ];

        \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.receving_information'));
        sendMessage(
            \achbotMessage('payment.discount_administration.add_discount_code.message.2262c64bde'),
            json_encode($keys), 'HTML'
        );
    }else{
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.50cd9cde9a'), null, 'HTML');
    }
} 

// هندل کردن انتخاب audience با دکمه اینلاین
if(preg_match('/^addDiscountAudience(\{.*\})$/D',$userInfo['step'],$match) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){

    if(preg_match('/^setDiscountAudience_(all|user|agents|non_agents|buyers|non_buyers|has_active_order|no_active_order)$/D', $data, $m)){
        $choice = $m[1];

        $dInfo = json_decode($match[1], true);
        if(!is_array($dInfo)) $dInfo = array();

        // user → باید userid بپرسیم
        if($choice == 'user'){
            $dInfo['audience_type']    = 'user';
            $dInfo['audience_user_id'] = 0;

            if (!achbotDiscountCreationStep('addDiscountAudienceUser' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;
            sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.9480571c47'), $cancelKey, 'HTML');
            return;
        }

        switch($choice){
            case 'all':
                $dInfo['audience_type'] = 'all';
                break;
            case 'agents':
                $dInfo['audience_type'] = 'agents';
                break;
			case 'non_agents':
				$dInfo['audience_type'] = 'non_agents';
				break;
            case 'buyers':
                $dInfo['audience_type'] = 'buyers';
                break;
            case 'non_buyers':
                $dInfo['audience_type'] = 'non_buyers';
                break;
            case 'has_active_order':
                $dInfo['audience_type'] = 'has_active_order';
                break;
            case 'no_active_order':
                $dInfo['audience_type'] = 'no_active_order';
                break;
            default:
                $dInfo['audience_type'] = 'all';
        }

        $dInfo['audience_user_id'] = isset($dInfo['audience_user_id']) ? (int)$dInfo['audience_user_id'] : 0;

        if (!achbotDiscountCreationStep('addDiscountTargetType' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;

        $keys = [
            'inline_keyboard' => [
                [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.cd7a54c9e2'),       'callback_data' => 'setDiscountTarget_all'],
                ],
                [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.ca013ac6e2'),      'callback_data' => 'setDiscountTarget_server'],
                ],
                [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.9cc8fb5765'), 'callback_data' => 'setDiscountTarget_category'],
                ],
                [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.14a5228ae9'),       'callback_data' => 'setDiscountTarget_plan'],
                ],
            ]
        ];

        sendMessage(
            \achbotMessage('payment.discount_administration.add_discount_code.message.075324686f'),
            json_encode($keys), 'HTML'
        );
        return;
    }
}

// اگر audience_type = user باشد → گرفتن userid کاربر
if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^addDiscountAudienceUser(.*)/',$userInfo['step'],$match) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    
    if(achbotDiscountInteger(trim($text),1,PHP_INT_MAX)===null){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.5472913e1d'), null, 'HTML');
        return;
    }

    $dInfo = json_decode($match[1], true);
    if(!is_array($dInfo)) $dInfo = array();

    $dInfo['audience_type']    = 'user';
    $dInfo['audience_user_id'] = (int)$text;

    if (!achbotDiscountCreationStep('addDiscountTargetType' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;

    $keys = [
        'inline_keyboard' => [
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.cd7a54c9e2'),       'callback_data' => 'setDiscountTarget_all'],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.ca013ac6e2'),      'callback_data' => 'setDiscountTarget_server'],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.9cc8fb5765'), 'callback_data' => 'setDiscountTarget_category'],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.14a5228ae9'),       'callback_data' => 'setDiscountTarget_plan'],
            ],
        ]
    ];

    \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.receving_information'));
    sendMessage(
        \achbotMessage('payment.discount_administration.add_discount_code.message.075324686f'),
        json_encode($keys), 'HTML'
    );
}

// انتخاب نوع هدف سرویس (target_type)
if(preg_match('/^addDiscountTargetType(.*)/',$userInfo['step'],$match) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    
    if(preg_match('/^setDiscountTarget_(.+)$/', $data, $m)){
        $choice = $m[1];

        $dInfo = json_decode($match[1], true);
        if(!is_array($dInfo)) $dInfo = array();

        if($choice == 'all'){
            $dInfo['target_type'] = 'all';
            $dInfo['target_id']   = 0;

            // میریم سراغ حداقل مبلغ
            if (!achbotDiscountCreationStep('addDiscountMinPrice' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;
            sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.ffc049ded2'), $cancelKey, 'HTML');
            return;
        }

        // اگر نیاز به انتخاب سرور / دسته / پلن داریم:
        if($choice == 'server'){
            $dInfo['target_type'] = 'server';
            if (!achbotDiscountCreationStep('addDiscountTargetServer' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;

            $keys = ['inline_keyboard' => []];
            $stmt = $connection->prepare("SELECT `id`,`title` FROM `server_info` WHERE `active` = 1");
            $stmt->execute();
            $res = $stmt->get_result();
            $stmt->close();

            if($res->num_rows > 0){
                while($row = $res->fetch_assoc()){
                    $keys['inline_keyboard'][] = [
                        ['text' => $row['title'], 'callback_data' => 'setDiscountTargetServerId_' . $row['id']]
                    ];
                }
            }else{
                $keys['inline_keyboard'][] = [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.7f3ca89659'), 'callback_data' => 'wizwizch']
                ];
            }

            sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.4554eff310'), json_encode($keys), 'HTML');
            return;
        }

        if($choice == 'category'){
            $dInfo['target_type'] = 'category';
            if (!achbotDiscountCreationStep('addDiscountTargetCategory' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;

            $keys = ['inline_keyboard' => []];
            $stmt = $connection->prepare("SELECT `id`,`title` FROM `server_categories` WHERE `active` = 1");
            $stmt->execute();
            $res = $stmt->get_result();
            $stmt->close();

            if($res->num_rows > 0){
                while($row = $res->fetch_assoc()){
                    $keys['inline_keyboard'][] = [
                        ['text' => $row['title'], 'callback_data' => 'setDiscountTargetCategoryId_' . $row['id']]
                    ];
                }
            }else{
                $keys['inline_keyboard'][] = [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.0a243a6b6f'), 'callback_data' => 'wizwizch']
                ];
            }

            sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.3008556faf'), json_encode($keys), 'HTML');
            return;
        }

        if($choice == 'plan'){
            $dInfo['target_type'] = 'plan';
            if (!achbotDiscountCreationStep('addDiscountTargetPlan' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;

            $keys = ['inline_keyboard' => []];
            $stmt = $connection->prepare("SELECT `id`,`title` FROM `server_plans` WHERE `active` = 1");
            $stmt->execute();
            $res = $stmt->get_result();
            $stmt->close();

            if($res->num_rows > 0){
                while($row = $res->fetch_assoc()){
                    $keys['inline_keyboard'][] = [
                        ['text' => $row['title'], 'callback_data' => 'setDiscountTargetPlanId_' . $row['id']]
                    ];
                }
            }else{
                $keys['inline_keyboard'][] = [
                    ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.b9342f92d9'), 'callback_data' => 'wizwizch']
                ];
            }

            sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.b4a5143f89'), json_encode($keys), 'HTML');
            return;
        }
    }
}

// انتخاب سرور
if(preg_match('/^addDiscountTargetServer(.*)/',$userInfo['step'],$match) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    if(preg_match('/^setDiscountTargetServerId_(\d+)$/', $data, $m)){
        $dInfo = json_decode($match[1], true);
        if(!is_array($dInfo)) $dInfo = array();

        $dInfo['target_id'] = (int)$m[1];

        if (!achbotDiscountCreationStep('addDiscountMinPrice' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.ffc049ded2'), $cancelKey, 'HTML');
    }
}

// انتخاب دسته‌بندی
if(preg_match('/^addDiscountTargetCategory(.*)/',$userInfo['step'],$match) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    if(preg_match('/^setDiscountTargetCategoryId_(\d+)$/', $data, $m)){
        $dInfo = json_decode($match[1], true);
        if(!is_array($dInfo)) $dInfo = array();

        $dInfo['target_id'] = (int)$m[1];

        if (!achbotDiscountCreationStep('addDiscountMinPrice' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.ffc049ded2'), $cancelKey, 'HTML');
    }
}

// انتخاب پلن
if(preg_match('/^addDiscountTargetPlan(.*)/',$userInfo['step'],$match) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    if(preg_match('/^setDiscountTargetPlanId_(\d+)$/', $data, $m)){
        $dInfo = json_decode($match[1], true);
        if(!is_array($dInfo)) $dInfo = array();

        $dInfo['target_id'] = (int)$m[1];

        if (!achbotDiscountCreationStep('addDiscountMinPrice' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.ffc049ded2'), $cancelKey, 'HTML');
    }
}

// تعیین حداقل مبلغ سفارش
if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^addDiscountMinPrice(.*)/',$userInfo['step'],$match) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){

    if(achbotDiscountInteger(trim($text),0,2147483647)===null){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.475dad85d1'), null, 'HTML');
        return;
    }

    $dInfo = json_decode($match[1], true);
    if(!is_array($dInfo)) $dInfo = array();

    $minPrice = (int)$text;
    $dInfo['min_price'] = $minPrice > 0 ? $minPrice : 0;

    if (!achbotDiscountCreationStep('addDiscountMaxDiscount' . json_encode($dInfo, JSON_UNESCAPED_UNICODE))) return;
    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.685284b2e1'), $cancelKey, 'HTML');
}

// تعیین سقف تخفیف و ثبت نهایی
if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^addDiscountMaxDiscount(.*)/',$userInfo['step'],$match) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){

    if(achbotDiscountInteger(trim($text),0,2147483647)===null){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.ed39e0ee1b'), null, 'HTML');
        return;
    }

    $dInfo = json_decode($match[1], true);
    if(!is_array($dInfo)) $dInfo = array();

    $maxDiscount = (int)$text;
    $dInfo['max_discount'] = $maxDiscount > 0 ? $maxDiscount : 0;

    // Do not coerce a malformed stored wizard draft into a valid rule.
    foreach (['amount','date','count','can_use'] as $field) {
        if (!is_int($dInfo[$field]??null)) {
            sendMessage(achbotMessage('payment.discounts.admin_changed'),null,'HTML');return;
        }
    }
    foreach (['audience_user_id','target_id','min_price'] as $field) {
        if (isset($dInfo[$field]) && !is_int($dInfo[$field])) {
            sendMessage(achbotMessage('payment.discounts.admin_changed'),null,'HTML');return;
        }
    }
    if (!is_string($dInfo['hash_id']??null) || !is_string($dInfo['type']??null)) {
        sendMessage(achbotMessage('payment.discounts.admin_changed'),null,'HTML');return;
    }

    // ثبت نهایی در دیتابیس
    $hashId   = $dInfo['hash_id']; 
    $type     = $dInfo['type'];
    $amount   = (int)$dInfo['amount'];
    $date     = (int)$dInfo['date'];
    $count    = (int)$dInfo['count'];
    $canUse   = (int)$dInfo['can_use'];

    $audienceType   = isset($dInfo['audience_type'])    ? $dInfo['audience_type']    : 'all';
    $audienceUserId = isset($dInfo['audience_user_id']) ? (int)$dInfo['audience_user_id'] : 0;
    $targetType     = isset($dInfo['target_type'])      ? $dInfo['target_type']      : 'all';
    $targetId       = isset($dInfo['target_id'])        ? (int)$dInfo['target_id']   : 0;
    $minPrice       = isset($dInfo['min_price'])        ? (int)$dInfo['min_price']   : 0;
    $maxDiscount    = isset($dInfo['max_discount'])     ? (int)$dInfo['max_discount'] : 0;

    $actor=(int)$from_id;
    if (\AchBot\Telegram\Conversation\editorOpeningGeneration($userInfo)===null) {
        sendMessage(achbotMessage('payment.discounts.admin_changed'),null,'HTML');return;
    }
    $lease=achbotDatabaseLockName($connection,'discount-code:'.strtolower($hashId));
    $acquired=achbotProviderRow($connection,'SELECT GET_LOCK(?,0) AS acquired','s',[$lease]);
    if ((int)($acquired['acquired']??0)!==1) {
        sendMessage(achbotMessage('instance_content.save_unavailable'),null,'HTML');
        return;
    }
    $duplicate=false;
    try {
        $closed=\AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$userInfo,'none',null,
            static function(mysqli $db) use($actor,$admin,$hashId,$type,$amount,$date,$count,$canUse,
                $audienceType,$audienceUserId,$targetType,$targetId,$minPrice,$maxDiscount,&$duplicate): void {
                if (!achbotAdminCanLocked($db,$actor,(int)$admin,'operations'))
                    throw new DomainException('discount_editor_role_changed');
                achbotDiscountRequireFreshInputLocked($db,$actor,$GLOBALS['update']??null);
                $candidate=['hash_id'=>$hashId,'type'=>$type,'amount'=>$amount,'expire_date'=>$date,
                    'expire_count'=>$count,'can_use'=>$canUse,'min_price'=>$minPrice,'max_discount'=>$maxDiscount,
                    'audience_type'=>$audienceType,'audience_user_id'=>$audienceUserId,
                    'target_type'=>$targetType,'target_id'=>$targetId];
                if (!preg_match('/\A[A-Za-z0-9_]{1,100}\z/D',$hashId) ||
                    achbotDiscountTerms($candidate)===null ||
                    !in_array($audienceType,['all','user','agents','non_agents','buyers','non_buyers','has_active_order','no_active_order'],true) ||
                    ($audienceType==='user' && $audienceUserId<=0) ||
                    !achbotDiscountAdminTargetLocked($db,$targetType,$targetId))
                    throw new DomainException('discount_configuration_invalid');
                if (achbotProviderRow($db,'SELECT id FROM discounts WHERE hash_id=? AND archived_at IS NULL LIMIT 1','s',[$hashId])) {
                    $duplicate=true;throw new DomainException('discount_code_exists');
                }
                $q=achbotProviderStatement($db,'INSERT INTO discounts
                    (hash_id,type,amount,expire_date,expire_count,used_by,can_use,audience_type,
                    audience_user_id,target_type,target_id,min_price,max_discount)
                    VALUES (?,?,?,?,?,NULL,?,?,?,?,?,?,?)','ssiiiisisiii',
                    [$hashId,$type,$amount,$date,$count,$canUse,$audienceType,$audienceUserId,$targetType,$targetId,$minPrice,$maxDiscount]);
                $q->close();
            },$update);
    } finally {
        try {$q=achbotProviderStatement($connection,'SELECT RELEASE_LOCK(?)','s',[$lease]);$q->close();}
        catch (Throwable $ignored) {}
    }
    if (!$closed) {
        sendMessage($duplicate?achbotMessage('payment.discount_administration.add_discount_code.message.d4e0464259'):
            achbotMessage('instance_content.save_unavailable'),null,'HTML');
        return;
    }

    sendMessage(\achbotMessageHtml('payment.discount_administration.add_discount_code.message.f12309f24f', ['hashId' => $hashId]), $removeKeyboard, "HTML");
    sendMessage(\achbotMessage('payment.discount_administration.message.bfaa0cb7fb'), getDiscountCodeKeys(), 'HTML');
} 

// ❓ درخواست تأیید حذف
if(preg_match('/^delDiscountConfirm(\d+)$/D', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    $confirmation=achbotDiscountAdminOpen($discountId,'discountArchive'.$discountId,'archive');
    if ($confirmation===null) return;
    $keys = [
        'inline_keyboard' => [
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.689da8336a'), 'callback_data' => "delDiscount" . $discountId . '_' . $confirmation],
                ['text' => \achbotMessage('legacy_buttons.back_button'), 'callback_data' => "discount_codes"],
            ]
        ]
    ];

    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.e8830dbcad'), json_encode($keys), 'HTML');
}

// 🗑 حذف نهایی کد تخفیف
if(preg_match('/^delDiscount(\d+)_([a-f0-9]{24})$/D',$data,$match) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$match[1];

    $token=json_decode((string)($userInfo['temp']??''),true);
    if (($userInfo['step']??'')!=='discountArchive'.$discountId ||
        !is_string($token['confirmation']??null) || !hash_equals($token['confirmation'],$match[2]) ||
        !achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
            "UPDATE discounts SET archived_at=NOW(6),is_active=0 WHERE id=?",'i',[$discountId])) return;
    alert(\achbotMessage('payment.discount_administration.add_discount_code.alert.f007c663c6'));
    editText($message_id,\achbotMessage('payment.discount_administration.message.bfaa0cb7fb'),getDiscountCodeKeys(1));
}

// ✏️ نمایش منوی ویرایش برای یک کد تخفیف
function achbotDiscountAdminDetails(mysqli $connection,int $discountId): ?array {
    $stmt = $connection->prepare("SELECT * FROM `discounts` WHERE `id` = ? LIMIT 1");
    $stmt->bind_param("i", $discountId);
    $stmt->execute();
    $row = $stmt->get_result()->fetch_assoc();
    $stmt->close();

    if(!$row){
        return null;
    }

    $hashId = $row['hash_id'];

    // ساخت خلاصه برای نمایش
    $dateText  = $row['expire_date'] != 0 ? jdate("Y/n/j H:i", $row['expire_date']) : \achbotMessage('payment.discount_administration.add_discount_code.text.5e6ee5eaa1');
    $countText = $row['expire_count'] != -1 ? $row['expire_count'] : \achbotMessage('payment.discount_administration.add_discount_code.text.5e6ee5eaa1');
    $canUse    = $row['can_use'];
    $canUseText = $canUse != -1 ? $canUse : \achbotMessage('payment.discount_administration.add_discount_code.text.5e6ee5eaa1');

    if($row['type'] == 'percent'){
        $amountText = $row['amount'] . "%";
    }else{
        $amountText = number_format($row['amount']) . \achbotMessage('labels.currency_toman_suffix');
    }

    $minPrice     = isset($row['min_price']) ? (int)$row['min_price'] : 0;
    $minPriceText = $minPrice > 0 ? number_format($minPrice) . \achbotMessage('labels.currency_toman_suffix') : \achbotMessage('payment.discount_administration.add_discount_code.text.21799b16ee');

    $maxDiscount     = isset($row['max_discount']) ? (int)$row['max_discount'] : 0;
    $maxDiscountText = $maxDiscount > 0 ? number_format($maxDiscount) . \achbotMessage('labels.currency_toman_suffix') : \achbotMessage('payment.discount_administration.add_discount_code.text.b86208d3b3');

    $audienceType   = isset($row['audience_type']) ? $row['audience_type'] : 'all';
    $audienceUserId = isset($row['audience_user_id']) ? (int)$row['audience_user_id'] : 0;

    switch($audienceType){
        case 'user':
            $audienceText = \achbotMessage('payment.discount_administration.add_discount_code.audience_text.c193cf44ad', ['audienceUserId' => $audienceUserId]);
            break;
        case 'agents':
            $audienceText = \achbotMessage('labels.labels.audience.label.452a2d6fed');
            break;
        case 'non_agents':
            $audienceText = \achbotMessage('payment.discount_administration.add_discount_code.button.04640cdbe9');
            break;
        case 'buyers':
            $audienceText = \achbotMessage('payment.discount_administration.add_discount_code.audience_text.c94f068cde');
            break;
        case 'non_buyers':
            $audienceText = \achbotMessage('payment.payment_lifecycle.pay_ux_audience_modes.text.711a7d07d3');
            break;
        case 'has_active_order':
            $audienceText = \achbotMessage('payment.discount_administration.add_discount_code.audience_text.515071f607');
            break;
        case 'no_active_order':
            $audienceText = \achbotMessage('payment.discount_administration.add_discount_code.audience_text.499d8f3057');
            break;
        case 'all':
        default:
            $audienceText = \achbotMessage('labels.all_users_button');
    }

    $targetType = isset($row['target_type']) ? $row['target_type'] : 'all';
    $targetId   = isset($row['target_id']) ? (int)$row['target_id'] : 0;
    $targetText = \achbotMessage('payment.discount_administration.add_discount_code.button.cd7a54c9e2');

    if($targetType == 'server' && $targetId > 0){
        $stmt2 = $connection->prepare("SELECT `title` FROM `server_info` WHERE `id` = ? LIMIT 1");
        $stmt2->bind_param("i", $targetId);
        $stmt2->execute();
        $res2 = $stmt2->get_result()->fetch_assoc();
        $stmt2->close();
        $title = $res2 ? $res2['title'] : (\achbotMessage('payment.discount_administration.add_discount_code.i_d.efb046db8c') . $targetId);
        $targetText = \achbotMessage('payment.discount_administration.add_discount_code.target_text.415cdbdd27') . $title;
    }elseif($targetType == 'category' && $targetId > 0){
        $stmt2 = $connection->prepare("SELECT `title` FROM `server_categories` WHERE `id` = ? LIMIT 1");
        $stmt2->bind_param("i", $targetId);
        $stmt2->execute();
        $res2 = $stmt2->get_result()->fetch_assoc();
        $stmt2->close();
        $title = $res2 ? $res2['title'] : (\achbotMessage('payment.discount_administration.add_discount_code.i_d.efb046db8c') . $targetId);
        $targetText = \achbotMessage('payment.discount_administration.add_discount_code.target_text.88c387668b') . $title;
    }elseif($targetType == 'plan' && $targetId > 0){
        $stmt2 = $connection->prepare("SELECT `title` FROM `server_plans` WHERE `id` = ? LIMIT 1");
        $stmt2->bind_param("i", $targetId);
        $stmt2->execute();
        $res2 = $stmt2->get_result()->fetch_assoc();
        $stmt2->close();
        $title = $res2 ? $res2['title'] : (\achbotMessage('payment.discount_administration.add_discount_code.i_d.efb046db8c') . $targetId);
        $targetText = \achbotMessage('payment.discount_administration.add_discount_code.target_text.f172411291') . $title;
    }

    $text = \achbotMessageHtml('payment.discount_administration.add_discount_code.text.3a4c0517b4', ['hashId' => $hashId]).
            \achbotMessageHtml('payment.discount_administration.add_discount_code.text.66fafb9fd4', ['amountText' => $amountText]).
            \achbotMessageHtml('payment.discount_administration.add_discount_code.text.d4169dd62d', ['dateText' => $dateText]).
            \achbotMessageHtml('payment.discount_administration.add_discount_code.text.9cd9d5658f', ['countText' => $countText]).
            \achbotMessageHtml('payment.discount_administration.add_discount_code.text.5919cd752d', ['canUseText' => $canUseText]).
            \achbotMessageHtml('payment.discount_administration.add_discount_code.text.b7cf332a32', ['audienceText' => $audienceText]).
            \achbotMessageHtml('payment.discount_administration.add_discount_code.text.77f1958ae0', ['targetText' => $targetText]).
            \achbotMessageHtml('payment.discount_administration.add_discount_code.text.d2d2b624b9', ['minPriceText' => $minPriceText]).
            \achbotMessageHtml('payment.discount_administration.add_discount_code.text.0b9a6e5bc7', ['maxDiscountText' => $maxDiscountText]);

    $usage=achbotProviderRow($connection,"SELECT COALESCE(SUM(state='held'),0) AS held,
        COALESCE(SUM(state IN ('consumed','restored')),0) AS consumed,COALESCE(SUM(state='restored'),0) AS restored
        FROM discount_redemptions WHERE discount_id=?",'i',[$discountId]);
    try {
        $legacyCount=count(achbotDiscountLegacyUses($row));
    } catch (RuntimeException $error) {
        $legacyCount=achbotMessage('payment.discounts.admin_history_invalid');
        achbotDiagnosticEvent('achbot.finance.discount_history_invalid',[
            'discount_id'=>$discountId
        ]+achbotDiagnosticLocalFailure($error),'warning');
    }
    $text.="\n".achbotMessageHtml('payment.discounts.admin_usage',[
        'available'=>(int)$row['expire_count']===-1?achbotMessage('payment.discount_administration.add_discount_code.text.5e6ee5eaa1'):
            max(0,(int)$row['expire_count']-(int)$usage['held']),
        'held'=>(int)$usage['held'],'consumed'=>(int)$usage['consumed'],'restored'=>(int)$usage['restored'],
        'legacy'=>$legacyCount]);
    if ($row['archived_at']!==null) return [$text,json_encode(['inline_keyboard'=>[[[
        'text'=>achbotMessage('legacy_buttons.back_button'),'callback_data'=>'discount_codes_archived'
    ]]]],JSON_THROW_ON_ERROR)];

    $keys = [
        'inline_keyboard' => [
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.6928c28094'),    'callback_data' => "editD_{$discountId}_amount"],
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.500a41c19c'),    'callback_data' => "editD_{$discountId}_expire"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.2a9c76274d'),       'callback_data' => "editD_{$discountId}_count"],
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.aa2cf0b48b'), 'callback_data' => "editD_{$discountId}_canuse"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.de8e46e3ed'),   'callback_data' => "editD_{$discountId}_audience"],
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.81302c92dd'),      'callback_data' => "editD_{$discountId}_target"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.c74b84ea09'),     'callback_data' => "editD_{$discountId}_minprice"],
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.39009afb83'),      'callback_data' => "editD_{$discountId}_maxdiscount"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.e6eabe4b9d'), 'callback_data' => "editDGrantUser{$discountId}"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.6b16e7f231'), 'callback_data' => "discount_codes"],
            ],
        ]
    ];

    return [$text,json_encode($keys,JSON_THROW_ON_ERROR)];
}
function achbotDiscountAdminShow(mysqli $db,int $discountId,?int $source=null): void {
    $view=achbotDiscountAdminDetails($db,$discountId);
    if (!$view) {
        sendMessage(achbotMessage('payment.discount_administration.add_discount_code.alert.fa58f63a4f'),null,'HTML');
        return;
    }
    if ($source!==null)
        \AchBot\Telegram\Conversation\replaceTransient((int)$GLOBALS['from_id'],$source,$view[0],$view[1]);
    else sendMessage($view[0],$view[1],'HTML');
}
if(preg_match('/^editDiscount([1-9][0-9]*)$/D', (string)$data, $m) &&
    achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')) {
    if (!\AchBot\Telegram\Conversation\source($update,(int)$from_id,true)) return;
    achbotDiscountAdminShow($connection,(int)$m[1],(int)$message_id);
    return;
}

/** Consume a current typed discount editor and its single SQL write in
 * the same transaction. Lock the discount row shared with redemption. */
function achbotDiscountAdminAmount(string $text): ?array {
    if (!preg_match('/\A(0|[1-9][0-9]*)(%)?\z/D',trim($text),$m)) return null;
    $type=isset($m[2])?'percent':'amount';
    $value=achbotDiscountInteger($m[1],1,$type==='percent'?100:2147483647);
    return $value===null?null:[$type,$value];
}

function achbotDiscountAdminTargetLocked(mysqli $db,string $type,int $id): bool {
    if ($type==='all') return $id===0;
    $table=match($type) {'server'=>'server_info','category'=>'server_categories','plan'=>'server_plans',default=>null};
    return $table!==null && $id>0 && achbotProviderRow($db,"SELECT id FROM $table WHERE id=? AND active=1 FOR UPDATE",'i',[$id])!==null;
}

function achbotDiscountAdminField(array $row,string $field): string {
    $keys=match($field) {
        'amount'=>['type','amount'],'expire'=>['expire_date'],'count'=>['expire_count'],
        'canuse'=>['can_use'],'audience'=>['audience_type','audience_user_id'],
        'target'=>['target_type','target_id'],'minprice'=>['min_price'],'maxdiscount'=>['max_discount'],
        'grant'=>['can_use'],'archive'=>['is_active','hash_id','admin_state_token'],
        default=>throw new LogicException('discount_admin_field')
    };
    return hash('sha256',achbotServiceJson(array_intersect_key($row,array_flip($keys))));
}

/** The callback query ID is Telegram's original action identity, not a
 * processing timestamp or a global monotonic update-ID watermark. */
function achbotDiscountAdminOpeningRef($update,int $actor,int $id,string $field): ?string {
    if (!\AchBot\Telegram\Conversation\source($update,$actor,true)) return null;
    $callback=$update->callback_query->id??null;
    if (!is_string($callback) || $callback==='') return null;
    return hash('sha256',achbotServiceJson(['discount_admin_open', $actor,$id,$field,$callback]));
}

/** Pin the current editable field rather than unrelated counters or a
 * manually maintained revision. Current configuration remains authoritative. */
function achbotDiscountAdminOpen(int $id,string $step,string $field): ?string {
    global $connection,$from_id,$admin,$userInfo,$update;
    $actor=(int)$from_id;
    $row=achbotProviderRow($connection,'SELECT * FROM discounts WHERE id=? AND archived_at IS NULL','i',[$id]);
    if (!$row) return null;
    $fingerprint=achbotDiscountAdminField($row,$field);
    $event=$update->update_id??null;
    $source=achbotDiscountAdminOpeningRef($update,$actor,$id,$field);
    if (!is_int($event) || $event<=0 || $source===null) return null;
    $confirmation=$field==='archive'?bin2hex(random_bytes(12)):$source;
    $temp=achbotServiceJson(['discount'=>$id,'field'=>$field,'fingerprint'=>$fingerprint,'source_ref'=>$source,'confirmation'=>$confirmation,
        'update'=>$event,'opened_at'=>time()]);
    return \AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$userInfo,$step,$temp,
        static function(mysqli $db) use($actor,$admin,$id,$field,$fingerprint,$source): void {
            $current=achbotProviderRow($db,'SELECT * FROM discounts WHERE id=? AND archived_at IS NULL FOR UPDATE','i',[$id]);
            if (!achbotAdminCanLocked($db,$actor,(int)$admin,'operations') ||
                !$current || achbotDiscountAdminField($current,$field)!==$fingerprint)
                throw new DomainException('discount_editor_target_changed');
            // Do not let replay of a completed allowance opening replace
            // a legitimate current editor, even after idle or ID rollover.
            if (in_array($field,['count','grant'],true) &&
                achbotProviderRow($db,'SELECT id FROM discount_allowance_adjustments WHERE source_ref=?','s',[$source]))
                throw new DomainException('discount_editor_already_consumed');
        },$update)!==null?$confirmation:null;
}
function achbotDiscountAdminCurrentLocked(mysqli $db,int $actor,int $primary,array $editor,int $id): array {
    if (!achbotAdminCanLocked($db,$actor,$primary,'operations')) throw new DomainException('discount_editor_role_changed');
    $token=json_decode((string)($editor['temp']??''),true);
    $rule=achbotProviderRow($db,'SELECT * FROM discounts WHERE id=? AND archived_at IS NULL FOR UPDATE','i',[$id]);
    if (!$rule || !is_array($token) || \AchBot\Telegram\Conversation\editorOpeningGeneration($editor)===null || ($token['discount']??null)!==$id ||
        !is_string($token['field']??null) || !preg_match('/\A[a-f0-9]{64}\z/D',(string)($token['source_ref']??'')) ||
        achbotDiscountAdminField($rule,$token['field'])!==($token['fingerprint']??null))
        throw new DomainException('discount_editor_target_changed');
    $input=achbotDiscountRequireFreshInputLocked($db,$actor,$GLOBALS['update']??null);
    return [$rule,$token['field'],$input];
}

/** A consumed allowance input cannot become a command for any later
 * discount editor. Keep this check under the existing actor lock, even
 * when the later editor writes a different field or rule. */
function achbotDiscountRequireFreshInputLocked(mysqli $db,int $actor,$update): ?string {
    if (isset($update->callback_query)) return null;
    $message=\AchBot\Telegram\Conversation\source($update,$actor,false);
    if (!$message) throw new DomainException('discount_editor_target_changed');
    $input=hash('sha256',achbotServiceJson(['discount_admin_input',$actor,$message->message_id]));
    if (achbotProviderRow($db,'SELECT id FROM discount_allowance_adjustments WHERE input_ref=?','s',[$input]))
        throw new DomainException('discount_editor_already_consumed');
    return $input;
}
function achbotDiscountAdjustmentRef(array $editor): string {
    $token=json_decode((string)$editor['temp'],true,32,JSON_THROW_ON_ERROR);
    $source=$token['source_ref']??null;
    if (!is_string($source) || !preg_match('/\A[a-f0-9]{64}\z/D',$source))
        throw new DomainException('discount_editor_target_changed');
    return $source;
}

/** The same typed message must never apply under a different opening.
 * Telegram message identity is chat-local and independent of update-ID
 * rollover. Both durable identities commit with the actual adjustment. */
function achbotDiscountRecordAdjustmentLocked(mysqli $db,array $editor,int $actor,int $id,
    string $kind,?int $uid,int $amount,?int $previous,?string $input): void {
    if ($input===null) throw new DomainException('discount_editor_target_changed');
    $source=achbotDiscountAdjustmentRef($editor);
    if (achbotProviderRow($db,'SELECT id FROM discount_allowance_adjustments WHERE source_ref=?','s',[$source]))
        throw new DomainException('discount_editor_already_consumed');
    $q=achbotProviderStatement($db,"INSERT INTO discount_allowance_adjustments
        (discount_id,userid,actor_userid,kind,source_ref,input_ref,amount,previous_remaining,created_at)
        VALUES (?,?,?,?,?,?,?,?,NOW(6))",'iiisssii',[$id,$uid,$actor,$kind,$source,$input,$amount,$previous]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1) throw new RuntimeException('discount_adjustment_write');
}

function achbotDiscountAdminWrite(mysqli $db,int $actor,int $primary,array $editor,int $id,
    string $sql,string $types,array $values): bool {
    $reason=null;
    $result=\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$editor,'none',null,
        static function(mysqli $db,array $owned) use($actor,$primary,$id,$sql,$types,$values,&$reason): void {
            try {
                $token=json_decode((string)($owned['temp']??''),true);
                if (($token['field']??null)==='target' && !achbotDiscountAdminTargetLocked($db,(string)$values[0],(int)$values[1]))
                    throw new DomainException('discount_target_changed');
                [$rule,$field,$input]=achbotDiscountAdminCurrentLocked($db,$actor,$primary,$owned,$id);
                if ($field==='count') {
                    $remaining=(int)$values[0];
                    if ($remaining!==-1 && $remaining<achbotDiscountHeldLocked($db,$id))
                        throw new DomainException('discount_capacity_below_holds');
                    if ($remaining!==-1 && $remaining>2147483647-(int)achbotProviderRow($db,"SELECT COUNT(*) AS n FROM discount_redemptions FORCE INDEX (idx_discount_quota) WHERE discount_id=? AND state='consumed' FOR UPDATE",'i',[$id])['n'])
                        throw new DomainException('discount_capacity_restore_headroom');
                    achbotDiscountRecordAdjustmentLocked($db,$owned,$actor,$id,'remaining_edit',null,
                        $remaining,(int)$rule['expire_count'],$input);
                }
                $q=achbotProviderStatement($db,$sql,$types,$values);$q->close();
            } catch (Throwable $e) {
                $reason=$e instanceof DomainException?$e->getMessage():'discount_admin_write_failed';
                if (!($e instanceof DomainException)) achbotDiagnosticEvent('achbot.finance.discount_admin_deferred',
                    ['discount_id'=>$id,'actor_id'=>$actor]+achbotDiagnosticLocalFailure($e),'warning');
                throw $e;
            }
        },$GLOBALS['update']??null);
    if ($result===null) sendMessage(achbotMessage($reason==='discount_capacity_below_holds'?
        'payment.discounts.admin_below_holds':'payment.discounts.admin_changed'),null,'HTML');
    return $result!==null;
}

// ویرایش مقدار تخفیف
if(preg_match('/^editD_(\d+)_amount$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if (!achbotDiscountAdminOpen($discountId,"editDiscountAmount{$discountId}","amount")) return;
    sendMessage(
        \achbotMessage('payment.discount_administration.add_discount_code.message.d2ff3672fa').
        \achbotMessage('payment.discount_administration.add_discount_code.message.78fa15f8f0').
        \achbotMessage('payment.discount_administration.add_discount_code.message.90e96f0615'),
        $cancelKey, 'HTML'
    );
}

if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^editDiscountAmount(\d+)$/', $userInfo['step'], $m) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    $parsed=achbotDiscountAdminAmount($text);
    if ($parsed===null) {
        sendMessage(achbotMessage('payment.discount_administration.add_discount_code.message.84d623bbac'),null,'HTML');
        return;
    }
    [$newType,$amount]=$parsed;
    if (!achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
        'UPDATE `discounts` SET `type` = ?, `amount` = ? WHERE `id` = ?','sii',[$newType, $amount, $discountId])) return;

    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.04d142737e'), $removeKeyboard, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

// ویرایش تاریخ انقضا
if(preg_match('/^editD_(\d+)_expire$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if (!achbotDiscountAdminOpen($discountId,"editDiscountExpire{$discountId}","expire")) return;
    sendMessage(
        \achbotMessage('payment.discount_administration.add_discount_code.message.a12d0d9f77').
        \achbotMessage('payment.discount_administration.add_discount_code.message.615519a0c3'),
        $cancelKey, 'HTML'
    );
}

if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^editDiscountExpire(\d+)$/', $userInfo['step'], $m) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if(achbotDiscountInteger(trim($text),0,max(0,intdiv(2147483647-time(),86400)))===null){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.50cd9cde9a'), null, 'HTML');
        return;
    }

    $days = (int)$text;
    $newDate = $days != 0 ? time() + ($days * 24 * 60 * 60) : 0;

    if (!achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
        'UPDATE `discounts` SET `expire_date` = ? WHERE `id` = ?','ii',[$newDate, $discountId])) return;
    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.15c9736bbe'), $removeKeyboard, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

// ویرایش تعداد کل استفاده
if(preg_match('/^editD_(\d+)_count$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if (!achbotDiscountAdminOpen($discountId,"editDiscountCount{$discountId}","count")) return;
    sendMessage(
        achbotMessage('payment.discounts.admin_remaining_prompt'),
        $cancelKey, 'HTML'
    );
}

if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^editDiscountCount(\d+)$/', $userInfo['step'], $m) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if(achbotDiscountInteger(trim($text),-1,2147483647)===null){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.50cd9cde9a'), null, 'HTML');
        return;
    }

    $count = (int)$text;
    $newCount = $count;

    if (!achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
        'UPDATE `discounts` SET `expire_count` = ? WHERE `id` = ?','ii',[$newCount, $discountId])) return;
    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.ca05319dfd'), $removeKeyboard, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

// ویرایش تعداد استفاده هر کاربر
if(preg_match('/^editD_(\d+)_canuse$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if (!achbotDiscountAdminOpen($discountId,"editDiscountCanUse{$discountId}","canuse")) return;
    sendMessage(
        \achbotMessage('payment.discount_administration.add_discount_code.message.dfbb7e73b3').
        \achbotMessage('payment.discount_administration.add_discount_code.message.ccba40e01f'),
        $cancelKey, 'HTML'
    );
}

if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^editDiscountCanUse(\d+)$/', $userInfo['step'], $m) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if(achbotDiscountInteger(trim($text),-1,2147483647)===null){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.50cd9cde9a'), null, 'HTML');
        return;
    }

    $v = (int)$text;
    $newVal = $v;

    if (!achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
        'UPDATE `discounts` SET `can_use` = ? WHERE `id` = ?','ii',[$newVal, $discountId])) return;
    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.52e38e4607'), $removeKeyboard, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

// شروع ویرایش گروه کاربران
if(preg_match('/^editD_(\d+)_audience$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if (!achbotDiscountAdminOpen($discountId,'discountAudience'.$discountId,'audience')) return;
    $keys = [
        'inline_keyboard' => [
            [
                ['text' => \achbotMessage('labels.all_users_button'),        'callback_data' => "editDAud_{$discountId}_all"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.8d713207b6'),       'callback_data' => "editDAud_{$discountId}_user"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.921ac284c7'),   'callback_data' => "editDAud_{$discountId}_agents"],
            ],
			[
				['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.04640cdbe9'),  'callback_data' => "editDAud_{$discountId}_non_agents"],
			],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.3f8deb4819'), 'callback_data' => "editDAud_{$discountId}_buyers"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.2e948917ed'),  'callback_data' => "editDAud_{$discountId}_non_buyers"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.audience_text.515071f607'),        'callback_data' => "editDAud_{$discountId}_has_active_order"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.audience_text.499d8f3057'),         'callback_data' => "editDAud_{$discountId}_no_active_order"],
            ],
        ]
    ];

    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.9c822477c9'), json_encode($keys), 'HTML');
}

// ست کردن audience (به جز حالت user)
if(preg_match('/^editDAud_(\d+)_(all|user|agents|non_agents|buyers|non_buyers|has_active_order|no_active_order)$/D', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];
    $choice     = $m[2];

    if (($userInfo['step']??'')!=='discountAudience'.$discountId) return;
    if($choice == 'user'){
        if (!\AchBot\Telegram\Conversation\transitionEditor($connection,(int)$from_id,$userInfo,"editDiscountAudienceUser{$discountId}",achbotServiceJson(array_replace(json_decode($userInfo['temp'],true),['update'=>(int)$update->update_id,'opened_at'=>time()])),update:$update)) return;
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.9480571c47'), $cancelKey, 'HTML');
        return;
    }

    $audienceType = 'all';
    switch($choice){
        case 'all':               $audienceType = 'all'; break;
        case 'agents':            $audienceType = 'agents'; break;
		case 'non_agents':        $audienceType = 'non_agents'; break;
        case 'buyers':            $audienceType = 'buyers'; break;
        case 'non_buyers':        $audienceType = 'non_buyers'; break;
        case 'has_active_order':  $audienceType = 'has_active_order'; break;
        case 'no_active_order':   $audienceType = 'no_active_order'; break;
    }

    $audienceUserId = 0;

    if (!achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
        'UPDATE discounts SET audience_type=?,audience_user_id=? WHERE id=?','sii',[$audienceType,$audienceUserId,$discountId])) return;
    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.2cdb116acd'), $removeKeyboard, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

// گرفتن userid برای audience = user
if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^editDiscountAudienceUser(\d+)$/', $userInfo['step'], $m) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if(achbotDiscountInteger(trim($text),1,PHP_INT_MAX)===null){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.575c043c0e'), null, 'HTML');
        return;
    }

    $uid = (int)$text;

    $audienceType = 'user';
    if (!achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
        'UPDATE `discounts` SET `audience_type` = ?, `audience_user_id` = ? WHERE `id` = ?','sii',[$audienceType, $uid, $discountId])) return;
    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.12c329225f', ['uid' => $uid]), $removeKeyboard, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

// شروع ویرایش هدف سرویس
if(preg_match('/^editD_(\d+)_target$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if (!achbotDiscountAdminOpen($discountId,'discountTarget'.$discountId,'target')) return;
    $keys = [
        'inline_keyboard' => [
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.cd7a54c9e2'),       'callback_data' => "editDT_{$discountId}_all"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.ca013ac6e2'),      'callback_data' => "editDT_{$discountId}_server"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.9cc8fb5765'), 'callback_data' => "editDT_{$discountId}_category"],
            ],
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.14a5228ae9'),       'callback_data' => "editDT_{$discountId}_plan"],
            ],
        ]
    ];

    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.44690baef6'), json_encode($keys), 'HTML');
}

if(preg_match('/^editDT_(\d+)_(.+)$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];
    $choice     = $m[2];

    if (($userInfo['step']??'')!=='discountTarget'.$discountId) return;
    if($choice == 'all'){
        $targetType = 'all';
        $targetId   = 0;

        if (($userInfo['step']??'')!=='discountTarget'.$discountId ||
            !achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
                'UPDATE discounts SET target_type=?,target_id=? WHERE id=?','sii',[$targetType,$targetId,$discountId])) return;

        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.d0ed7fc76f'), null, 'HTML');
        achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
        return;
    }

    // برای حالت‌های server/category/plan باید لیست را نشان دهیم
    if($choice == 'server'){
        // لیست سرورها
        $keys = ['inline_keyboard' => []];
        $stmt = $connection->prepare("SELECT `id`,`title` FROM `server_info` WHERE `active` = 1");
        $stmt->execute();
        $res = $stmt->get_result();
        $stmt->close();
        if($res->num_rows > 0){
            while($row = $res->fetch_assoc()){
                $keys['inline_keyboard'][] = [
                    ['text' => $row['title'], 'callback_data' => "editDTServer_{$discountId}_".$row['id']]
                ];
            }
        }else{
            $keys['inline_keyboard'][] = [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.7f3ca89659'), 'callback_data' => 'wizwizch']
            ];
        }

        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.4554eff310'), json_encode($keys), 'HTML');
        return;
    }

    if($choice == 'category'){
        $keys = ['inline_keyboard' => []];
        $stmt = $connection->prepare("SELECT `id`,`title` FROM `server_categories` WHERE `active` = 1");
        $stmt->execute();
        $res = $stmt->get_result();
        $stmt->close();
        if($res->num_rows > 0){
            while($row = $res->fetch_assoc()){
                $keys['inline_keyboard'][] = [
                    ['text' => $row['title'], 'callback_data' => "editDTCategory_{$discountId}_".$row['id']]
                ];
            }
        }else{
            $keys['inline_keyboard'][] = [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.0a243a6b6f'), 'callback_data' => 'wizwizch']
            ];
        }

        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.3008556faf'), json_encode($keys), 'HTML');
        return;
    }

    if($choice == 'plan'){
        $keys = ['inline_keyboard' => []];
        $stmt = $connection->prepare("SELECT `id`,`title` FROM `server_plans` WHERE `active` = 1");
        $stmt->execute();
        $res = $stmt->get_result();
        $stmt->close();
        if($res->num_rows > 0){
            while($row = $res->fetch_assoc()){
                $keys['inline_keyboard'][] = [
                    ['text' => $row['title'], 'callback_data' => "editDTPlan_{$discountId}_".$row['id']]
                ];
            }
        }else{
            $keys['inline_keyboard'][] = [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.b9342f92d9'), 'callback_data' => 'wizwizch']
            ];
        }

        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.b4a5143f89'), json_encode($keys), 'HTML');
        return;
    }
}

// انتخاب سرور
if(preg_match('/^editDTServer_(\d+)_(\d+)$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];
    $serverId   = (int)$m[2];

    $targetType = 'server';
    if (($userInfo['step']??'')!=='discountTarget'.$discountId ||
        !achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
            'UPDATE discounts SET target_type=?,target_id=? WHERE id=?','sii',[$targetType,$serverId,$discountId])) return;

    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.e8670a5dc8'), null, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

// انتخاب دسته
if(preg_match('/^editDTCategory_(\d+)_(\d+)$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];
    $catId      = (int)$m[2];

    $targetType = 'category';
    if (($userInfo['step']??'')!=='discountTarget'.$discountId ||
        !achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
            'UPDATE discounts SET target_type=?,target_id=? WHERE id=?','sii',[$targetType,$catId,$discountId])) return;

    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.7c7e281370'), null, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

// انتخاب پلن
if(preg_match('/^editDTPlan_(\d+)_(\d+)$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];
    $planId     = (int)$m[2];

    $targetType = 'plan';
    if (($userInfo['step']??'')!=='discountTarget'.$discountId ||
        !achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
            'UPDATE discounts SET target_type=?,target_id=? WHERE id=?','sii',[$targetType,$planId,$discountId])) return;

    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.cbc249f44a'), null, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

// شروع ویرایش حداقل مبلغ
if(preg_match('/^editD_(\d+)_minprice$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if (!achbotDiscountAdminOpen($discountId,"editDiscountMinPrice{$discountId}","minprice")) return;
    sendMessage(
        \achbotMessage('payment.discount_administration.add_discount_code.message.06fba4d16a').
        \achbotMessage('payment.discount_administration.add_discount_code.message.2bf46895aa'),
        $cancelKey, 'HTML'
    );
}

if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^editDiscountMinPrice(\d+)$/', $userInfo['step'], $m) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if(achbotDiscountInteger(trim($text),0,2147483647)===null){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.081d45bfa6'), null, 'HTML');
        return;
    }

    $v = (int)$text;
    $minPrice = $v > 0 ? $v : 0;

    if (!achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
        'UPDATE `discounts` SET `min_price` = ? WHERE `id` = ?','ii',[$minPrice, $discountId])) return;
    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.e996f76ad0'), $removeKeyboard, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

// شروع ویرایش سقف تخفیف
if(preg_match('/^editD_(\d+)_maxdiscount$/', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if (!achbotDiscountAdminOpen($discountId,"editDiscountMaxDiscount{$discountId}","maxdiscount")) return;
    sendMessage(
        \achbotMessage('payment.discount_administration.add_discount_code.message.516eca7a7b').
        \achbotMessage('payment.discount_administration.add_discount_code.message.ef6e2a0bbd'),
        $cancelKey, 'HTML'
    );
}

if(isset($update->message->text) && !isset($update->callback_query) && preg_match('/^editDiscountMaxDiscount(\d+)$/', $userInfo['step'], $m) && $text != \achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    if(achbotDiscountInteger(trim($text),0,2147483647)===null){
        sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.081d45bfa6'), null, 'HTML');
        return;
    }

    $v = (int)$text;
    $maxDiscount = $v > 0 ? $v : 0;

    if (!achbotDiscountAdminWrite($connection,(int)$from_id,(int)$admin,$userInfo,$discountId,
        'UPDATE `discounts` SET `max_discount` = ? WHERE `id` = ?','ii',[$maxDiscount, $discountId])) return;
    sendMessage(\achbotMessage('payment.discount_administration.add_discount_code.message.81f7d3347d'), $removeKeyboard, 'HTML');
    achbotDiscountAdminShow($connection,$discountId,isset($update->callback_query)?(int)$message_id:null);
    return;
}

if (preg_match('/^editDGrantUser(\d+)$/D',$data,$m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')) {
    $discountId=(int)$m[1];
    if (!achbotDiscountAdminOpen($discountId,'grantDiscountUser'.$discountId,'grant')) return;
    sendMessage(achbotMessage('payment.discounts.admin_grant_prompt'),$cancelKey,'HTML');
    return;
}
if (isset($update->message->text) && !isset($update->callback_query) &&
    preg_match('/^grantDiscountUser(\d+)$/D',$userInfo['step'],$m) &&
    $text!==achbotMessage('legacy_buttons.cancel') && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')) {
    $id=(int)$m[1];$actor=(int)$from_id;
    if (!preg_match('/\A([1-9][0-9]*) +([1-9][0-9]*)\z/D',trim($text),$input) ||
        ($uid=achbotDiscountInteger($input[1],1,PHP_INT_MAX))===null ||
        ($grant=achbotDiscountInteger($input[2],1,2147483647))===null) {
        sendMessage(achbotMessage('payment.discounts.admin_grant_prompt'),null,'HTML');return;
    }
    $done=\AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$userInfo,'none',null,
        static function(mysqli $db,array $owned) use($actor,$admin,$id,$uid,$grant): void {
            [, $field,$input]=achbotDiscountAdminCurrentLocked($db,$actor,(int)$admin,$owned,$id);
            if ($field!=='grant') throw new DomainException('discount_editor_target_changed');
            achbotDiscountRecordAdjustmentLocked($db,$owned,$actor,$id,'user_grant',$uid,$grant,null,$input);
        },$update);
    if (!$done) {sendMessage(achbotMessage('payment.discounts.admin_changed'),null,'HTML');return;}
    sendMessage(achbotMessage('payment.discounts.admin_granted',['user'=>$uid,'count'=>$grant]),$removeKeyboard,'HTML');
    achbotDiscountAdminShow($connection,$id);
    return;
}

// 🔄 فعال / غیرفعال کردن کد تخفیف
if(preg_match('/^toggleDiscount(\d+)_([01])_([a-f0-9]{16})$/D',$data,$m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $id=(int)$m[1];$expected=(int)$m[2];$revision=$m[3];$actor=(int)$from_id;
    $begun=false;
    try {
        if (!$connection->begin_transaction()) throw new RuntimeException('discount_admin_begin');
        $begun=true;
        if (!achbotAdminCanLocked($connection,$actor,(int)$admin,'operations')) throw new DomainException('discount_editor_role_changed');
        $rule=achbotProviderRow($connection,'SELECT * FROM discounts WHERE id=? AND archived_at IS NULL FOR UPDATE','i',[$id]);
        if (!$rule || (int)$rule['is_active']!==$expected || !hash_equals($rule['admin_state_token'],$revision) ||
            (!$expected && achbotDiscountTerms($rule)===null)) throw new DomainException('discount_editor_target_changed');
        $q=achbotProviderStatement($connection,'UPDATE discounts SET is_active=?,admin_state_token=? WHERE id=?','isi',[1-$expected,bin2hex(random_bytes(8)),$id]);$q->close();
        if (!$connection->commit()) throw new RuntimeException('discount_admin_commit');
        $begun=false;
        alert(achbotMessage($expected?'payment.discount_administration.add_discount_code.alert.979e079c2c':
            'payment.discount_administration.add_discount_code.alert.8b32b4f3d7'));
        editText($message_id,achbotMessage('payment.discount_administration.message.bfaa0cb7fb'),getDiscountCodeKeys(1));
    } catch (Throwable $e) {
        if ($begun) try {$connection->rollback();} catch (Throwable $ignored) {}
        if (!($e instanceof DomainException)) achbotDiagnosticEvent('achbot.finance.discount_admin_deferred',
            ['discount_id'=>$id,'actor_id'=>$actor]+achbotDiagnosticLocalFailure($e),'warning');
        alert(achbotMessage('payment.discounts.admin_changed'),true);
    }
    return;
}
if(preg_match('/^copyHashId(\d+)$/D',$data,$m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $row=achbotProviderRow($connection,'SELECT hash_id FROM discounts WHERE id=?','i',[(int)$m[1]]);
    if ($row) sendMessage('<code>'.htmlspecialchars($row['hash_id'],ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8').'</code>',null,'HTML');
    return;
}
// END Manage discount

