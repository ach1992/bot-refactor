<?php
/** Authenticated private gift-code redemption. Credit and editor closure
 * share one transaction; Telegram acknowledgement is a separate outbox. */
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../../Telegram/Conversation.php';
$giftActor=(int)$from_id;
$giftStep=(string)($userInfo['step']??'');
$giftOpening=str_starts_with($giftStep,'achbotWalletGiftOpening:');
$giftEditing=preg_match('/\AachbotWalletGift:([1-9][0-9]*):([1-9][0-9]*):([1-9][0-9]*)\z/D',$giftStep,$giftGeneration)===1;
$giftCallback=isset($update->callback_query);
if ($giftCallback && ($data??'')==='walletGift') {
    if (!\AchBot\Telegram\Conversation\verifiedCallback($update,$giftActor,(int)$message_id) ||
        !is_int($update->update_id??null) || $update->update_id<=0) return;
    $generation=$update->update_id.':'.time().':';
    $opening='achbotWalletGiftOpening:'.$generation.(int)$message_id;
    if (!\AchBot\Telegram\Conversation\transitionEditor($connection,$giftActor,$userInfo,$opening,null,null,$update)) return;
    $keys=json_encode(['inline_keyboard'=>[[['text'=>achbotMessage('legacy_buttons.back_button'),'callback_data'=>'myInfo']]]],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
    // The authenticated existing profile message is the prompt. A later
    // typed message must be newer than this message and its opening update.
    $prompt=\AchBot\Telegram\Conversation\replaceTransient($giftActor,(int)$message_id,achbotMessage('wallet_promotion.gift_prompt'),$keys);
    if ($prompt!==null) {
        try {
            $q=achbotProviderStatement($connection,'UPDATE users SET step=? WHERE id=? AND userid=? AND BINARY step=BINARY ? AND temp IS NULL',
                'siis',['achbotWalletGift:'.$generation.$prompt,(int)$userInfo['id'],$giftActor,$opening]);
            $q->close();
        } catch (Throwable $e) {error_log('achbot_wallet_gift_prompt_deferred actor='.$giftActor.' class='.get_class($e));}
    }
    return;
}
if (($giftEditing || $giftOpening) && $giftCallback && ($data??'')==='myInfo') {
    if (!\AchBot\Telegram\Conversation\verifiedCallback($update,$giftActor,(int)$message_id) ||
        !\AchBot\Telegram\Conversation\transitionEditor($connection,$giftActor,$userInfo,'none',null,null,$update)) return;
    return true;
}
if (!$giftEditing || $giftCallback || !isset($update->message->text) ||
    $text===achbotMessage('legacy_buttons.cancel')) return true;
$giftMessage=\AchBot\Telegram\Conversation\source($update,$giftActor,false);
if (!$giftMessage || $giftMessage->message_id<=(int)$giftGeneration[3] ||
    !\AchBot\Telegram\Conversation\editorAcceptsUpdate($userInfo,$giftActor,$update)) return;
require_once __DIR__.'/../WalletPromotions.php';
$committed=false;
// The complete local transaction may retry a database-confirmed deadlock or snapshot conflict.
// Never retry an ambiguous commit or a post-commit delivery.
for ($attempt=0;$attempt<2;$attempt++) {
    $commitStarted=false;
    try {
        if (!$connection->begin_transaction()) throw new RuntimeException('wallet_gift_begin');
        $row=\AchBot\Telegram\Conversation\lockEditor($connection,$giftActor,$userInfo);
        if (!\AchBot\Telegram\Conversation\editorAcceptsUpdate($row,$giftActor,$update)) throw new DomainException('conversation_editor_update_stale');
        $result=achbotWalletGiftRedeemLocked($connection,$giftActor,$giftMessage->message_id,$giftMessage->text,time(),(int)$admin);
        \AchBot\Telegram\Conversation\writeEditorLocked($connection,$row,'none',null,$update);
        $commitStarted=true;
        if (!$connection->commit()) throw new RuntimeException('wallet_gift_commit');
        $committed=true;
        $intent=achbotProviderRow($connection,"SELECT id FROM payment_followup_intents WHERE wallet_entry_id=? AND stage='wallet_movement' AND role='customer' AND recipient=?",'is',[$result['entry']['id'],(string)$giftActor]);
        if ($intent) achbotFollowupDispatchOne($connection,(int)$intent['id']);
    } catch (Throwable $e) {
        $rolledBack=false;
        if (!$committed) try {$rolledBack=$connection->rollback();} catch(Throwable $ignored){}
        $errno=$e instanceof AchbotProviderStorageException?$e->sqlErrno:
            ($e instanceof mysqli_sql_exception?(int)$e->getCode():0);
        if (!$commitStarted && $rolledBack && in_array($errno,[1213,1020],true) && $attempt===0) continue;
        if (!$committed && $e instanceof DomainException) {
            $body=match($e->getMessage()) {
                'discount_user_limit'=>achbotMessage('wallet_promotion.gift_used'),
                'discount_not_for_user'=>achbotMessage('wallet_promotion.gift_ineligible'),
                'wallet_promotion_balance_overflow'=>achbotMessage('wallet_promotion.gift_overflow'),
                'discount_not_found'=>achbotMessage('wallet_promotion.gift_invalid'),
                default=>achbotMessage('wallet_promotion.gift_pending')};
            sendMessage($body,null,'HTML');
        } else {
            error_log('achbot_wallet_gift_deferred actor='.$giftActor.' class='.get_class($e).' sql_errno='.$errno);
            if (!$committed) sendMessage(achbotMessage('wallet_promotion.gift_pending'),null,'HTML');
        }
    }
    break;
}
return;
