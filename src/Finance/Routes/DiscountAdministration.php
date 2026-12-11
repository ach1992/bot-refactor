<?php
require_once __DIR__.'/../../Presentation/Text.php';
/** Current administrator discount configuration and presentation. */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__ . '/../../../messages/loader.php'; // ACHBOT_TEXT_CATALOG

require_once __DIR__ . '/../../Admin/Access.php';
require_once __DIR__.'/../../Telegram/Conversation.php';
require_once __DIR__.'/../../Panel/ProviderStorage.php';
require_once __DIR__.'/../PromotionEditor.php';
require_once __DIR__.'/../Discounts.php';
require_once __DIR__.'/../../Services/Funding.php';
if (!achbotAdminRequestAllowed(is_string($data??null)?$data:null,is_string($text??null)?$text:null,(string)($userInfo['step']??''))) {achbotAdminDeny();return;}


// All discount administration is private; other route includes remain independent.
if (!\AchBot\Telegram\Conversation\source($update,(int)$from_id,isset($update->callback_query))) return true;
if ((preg_match('/\A(?:discount_codes|delDiscount|editDGrantUser|toggleDiscount|copyHash)/',(string)$data) ||
    preg_match('/\A(?:discountArchive|grantDiscountUser)/',(string)$userInfo['step'])) &&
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
    if ((str_starts_with((string)$userInfo['step'],'discountArchive') || $userInfo['step']==='promoEdit') &&
        !\AchBot\Telegram\Conversation\transitionEditor($connection,(int)$from_id,$userInfo,'none',null,null,$update)) return;

    [$body,$keys]=achbotCouponListView($connection,$page);editText($message_id,$body,$keys);
    return;
}

if (preg_match('/^discount_codes_archived(?:_(\d+))?$/D',$data,$m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')) {
    if ((str_starts_with((string)$userInfo['step'],'discountArchive') || $userInfo['step']==='promoEdit') &&
        !\AchBot\Telegram\Conversation\transitionEditor($connection,(int)$from_id,$userInfo,'none',null,null,$update)) return;
    [$body,$keys]=achbotCouponListView($connection,(int)($m[1]??1),null,null,true);editText($message_id,$body,$keys);
    return;
}
// ❓ درخواست تأیید حذف
if(preg_match('/^delDiscountConfirm(\d+)(?:_([1-9][0-9]*))?$/D', $data, $m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $discountId = (int)$m[1];

    $page=isset($m[2])?(int)$m[2]:null;
    $nav=$page===null?achbotPromotionUserNavigation($userInfo,'coupon',$discountId):null;
    $confirmation=achbotDiscountAdminOpen($discountId,'discountArchive'.$discountId,'archive',$page);
    if ($confirmation===null) return;
    $keys = [
        'inline_keyboard' => [
            [
                ['text' => \achbotMessage('payment.discount_administration.add_discount_code.button.689da8336a'), 'callback_data' => "delDiscount" . $discountId . '_' . $confirmation],
                ['text' => \achbotMessage('legacy_buttons.back_button'), 'callback_data' => $nav!==null?'promoView_coupon_'.$discountId:($page===null?'discount_codes':'discount_codes_'.$page)],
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
        !achbotDiscountAdminArchive($connection,(int)$from_id,(int)$admin,$userInfo,$discountId)) return;
    alert(\achbotMessage('payment.discount_administration.add_discount_code.alert.f007c663c6'));
    if (achbotPromotionUserNavigation($userInfo,'coupon',$discountId)!==null) achbotDiscountAdminShow($connection,$discountId,(int)$message_id);
    else {[$body,$keys]=achbotCouponListView($connection,$token['list_page']??1);editText($message_id,$body,$keys);}
    return;
}

// ✏️ نمایش منوی ویرایش برای یک کد تخفیف
function achbotDiscountAdminDetails(mysqli $connection,int $discountId): ?array {
    require_once __DIR__.'/../PromotionEditor.php';
    if (!achbotPromotionAdminRule($connection,$discountId,'coupon')) return null;
    return achbotPromotionDetailView($connection,'coupon',$discountId,nav:achbotPromotionUserNavigation($GLOBALS['userInfo']??[],'coupon',$discountId));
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
function achbotDiscountAdminField(array $row,string $field): string {
    $keys=match($field) {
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
function achbotDiscountAdminOpen(int $id,string $step,string $field,?int $listPage=null): ?string {
    global $connection,$from_id,$admin,$userInfo,$update;
    $actor=(int)$from_id;
    $row=achbotProviderRow($connection,"SELECT * FROM discounts WHERE id=? AND rule_mode='coupon' AND archived_at IS NULL",'i',[$id]);
    if (!$row) return null;
    $fingerprint=achbotDiscountAdminField($row,$field);
    $event=$update->update_id??null;
    $source=achbotDiscountAdminOpeningRef($update,$actor,$id,$field);
    if (!is_int($event) || $event<=0 || $source===null) return null;
    $confirmation=$field==='archive'?bin2hex(random_bytes(12)):$source;
    $editor=['discount'=>$id,'field'=>$field,'fingerprint'=>$fingerprint,'source_ref'=>$source,'confirmation'=>$confirmation,
        'update'=>$event,'opened_at'=>time()];
    if ($listPage!==null) $editor['list_page']=$listPage;
    elseif (($nav=achbotPromotionUserNavigation($userInfo,'coupon',$id))!==null) $editor['nav']=$nav;
    $temp=achbotServiceJson($editor);
    return \AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$userInfo,$step,$temp,
        static function(mysqli $db) use($actor,$admin,$id,$field,$fingerprint,$source): void {
            $current=achbotProviderRow($db,"SELECT * FROM discounts WHERE id=? AND rule_mode='coupon' AND archived_at IS NULL FOR UPDATE",'i',[$id]);
            if (!achbotAdminCanLocked($db,$actor,(int)$admin,'operations') ||
                !$current || achbotDiscountAdminField($current,$field)!==$fingerprint)
                throw new DomainException('discount_editor_target_changed');
            // Do not let replay of a completed allowance opening replace
            // a legitimate current editor, even after idle or ID rollover.
            if ($field==='grant' &&
                achbotProviderRow($db,'SELECT id FROM discount_allowance_adjustments WHERE source_ref=?','s',[$source]))
                throw new DomainException('discount_editor_already_consumed');
        },$update)!==null?$confirmation:null;
}
function achbotDiscountAdminCurrentLocked(mysqli $db,int $actor,int $primary,array $editor,int $id): array {
    if (!achbotAdminCanLocked($db,$actor,$primary,'operations')) throw new DomainException('discount_editor_role_changed');
    $token=json_decode((string)($editor['temp']??''),true);
    $rule=achbotProviderRow($db,"SELECT * FROM discounts WHERE id=? AND rule_mode='coupon' AND archived_at IS NULL FOR UPDATE",'i',[$id]);
    if (!$rule || !is_array($token) || \AchBot\Telegram\Conversation\editorOpeningGeneration($editor)===null || ($token['discount']??null)!==$id ||
        !is_string($token['field']??null) || !preg_match('/\A[a-f0-9]{64}\z/D',(string)($token['source_ref']??'')) ||
        achbotDiscountAdminField($rule,$token['field'])!==($token['fingerprint']??null))
        throw new DomainException('discount_editor_target_changed');
    $input=achbotDiscountRequireFreshInputLocked($db,$actor,$GLOBALS['update']??null);
    return [$rule,$token['field'],$input];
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
    achbotDiscountAdjustmentWriteLocked($db,$id,$actor,$kind,$uid,$amount,$previous,$source,$input);
}

function achbotDiscountAdminArchive(mysqli $db,int $actor,int $primary,array $editor,int $id): bool {
    $nav=achbotPromotionUserNavigation($editor,'coupon',$id);
    $next=achbotPromotionBrowseState($nav);
    if ($next!==null) $next+=['update'=>(int)($GLOBALS['update']->update_id??0),'opened_at'=>time()];
    return \AchBot\Telegram\Conversation\transitionEditor($db,$actor,$editor,$next===null?'none':'promoEdit',
        $next===null?null:achbotServiceJson($next),static function(mysqli $db,array $owned) use($actor,$primary,$id): void {
            [, $field]=achbotDiscountAdminCurrentLocked($db,$actor,$primary,$owned,$id);
            if ($field!=='archive') throw new DomainException('discount_editor_target_changed');
            $q=achbotProviderStatement($db,"UPDATE discounts SET archived_at=NOW(6),is_active=0,admin_state_token=? WHERE id=?",
                'si',[bin2hex(random_bytes(8)),$id]);$q->close();
        },$GLOBALS['update']??null)!==null;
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
    $next=achbotPromotionBrowseState(achbotPromotionUserNavigation($userInfo,'coupon',$id));
    if ($next!==null) $next+=['update'=>(int)($update->update_id??0),'opened_at'=>time()];
    $done=\AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$userInfo,$next===null?'none':'promoEdit',$next===null?null:achbotServiceJson($next),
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
if(preg_match('/^toggleDiscount(\d+)_([01])_([a-f0-9]{16})(?:_([0-9]+))?$/D',$data,$m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $id=(int)$m[1];$expected=(int)$m[2];$revision=$m[3];$actor=(int)$from_id;
    try {
        achbotDiscountAdminToggle($connection,$actor,(int)$admin,$id,$expected,$revision);
        alert(achbotMessage($expected?'payment.discount_administration.add_discount_code.alert.979e079c2c':
            'payment.discount_administration.add_discount_code.alert.8b32b4f3d7'));
        if (($m[4]??'1')==='0') achbotDiscountAdminShow($connection,$id,(int)$message_id);
        else {[$body,$keys]=achbotCouponListView($connection,(int)($m[4]??1));editText($message_id,$body,$keys);}
    } catch (Throwable $e) {
        if (!($e instanceof DomainException)) achbotDiagnosticEvent('achbot.finance.discount_admin_deferred',
            ['discount_id'=>$id,'actor_id'=>$actor]+achbotDiagnosticLocalFailure($e),'warning');
        alert(achbotMessage('payment.discounts.admin_changed'),true);
    }
    return;
}
if(preg_match('/^copyHashId(\d+)$/D',$data,$m) && achbotAdminCanFor($connection,(int)$from_id,(int)$admin,'operations')){
    $row=achbotProviderRow($connection,"SELECT hash_id FROM discounts WHERE id=? AND rule_mode IN ('coupon','gift')",'i',[(int)$m[1]]);
    if ($row) sendMessage('<code>'.htmlspecialchars($row['hash_id'],ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8').'</code>',null,'HTML');
    return;
}
// END Manage discount

