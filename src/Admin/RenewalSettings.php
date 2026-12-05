<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Access.php';
require_once __DIR__.'/../Panel/ServiceLifecycle.php';
require_once __DIR__.'/../Telegram/Conversation.php';

function achbotAutoRenewSettingsKeys(array $state): string {
    $values=achbotAutoRenewThresholdValues($state);
    $invalid=achbotMessage('admin_settings.auto_renew.invalid_stored');
    return json_encode(['inline_keyboard'=>[
        [['text'=>achbotMessage('admin_settings.auto_renew.hours_value',[
            'value'=>$values['hours']['decimal']??$invalid]),'callback_data'=>'ar|e|hours']],
        [['text'=>achbotMessage('admin_settings.auto_renew.volume_value',[
            'value'=>$values['volume']['decimal']??$invalid]),'callback_data'=>'ar|e|volume']],
        [['text'=>achbotMessage('legacy_buttons.back_button'),'callback_data'=>'botSettings']]
    ]],JSON_THROW_ON_ERROR);
}
function achbotAutoRenewSettingsRoute(mysqli $db,int $actor,$update,array $cached,string $cancelKey): bool {
    $action=$update->callback_query->data??null;
    $callback=is_string($action) && str_starts_with($action,'ar|');
    $pending=preg_match('/\AautoRenewThreshold_(hours|volume)\z/D',(string)($cached['step']??''),$m)===1;
    $text=$update->message->text??null;
    if (!$callback && (!$pending || isset($update->callback_query) ||
        $text===achbotMessage('legacy_buttons.cancel') ||
        \AchBot\Telegram\Conversation\homeRequested($update,$actor))) return false;
    $source=\AchBot\Telegram\Conversation\source($update,$actor,$callback);
    $primary=(int)$GLOBALS['admin'];
    if (!$source || !achbotAdminCanFor($db,$actor,$primary,'bot_settings')) return true;
    if ($callback) {
        if (!\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$source->message_id)) return true;
        $edit=preg_match('/\Aar\|e\|(hours|volume)\z/D',$action,$field)===1;
        if (!$edit && $action!=='ar|m') return true;
        $updateId=$update->update_id??null;
        if ($edit && (!is_int($updateId)||$updateId<=0)) return true;
        $row=\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,
            $edit?'autoRenewThreshold_'.$field[1]:'none',$edit?$updateId.':'.time():null,
            static function(mysqli $db) use($actor,$primary): void {
                if (!achbotAdminCanLocked($db,$actor,$primary,'bot_settings'))
                    throw new DomainException('auto_renew_settings_role_revoked');
            },$update);
        if (!$row) return true;
        if ($edit) {
            $prompt=$field[1]==='hours'?achbotMessage('admin_settings.auto_renew.hours_prompt'):
                achbotMessage('admin_settings.auto_renew.volume_prompt');
            $res=sendMessage($prompt,$cancelKey,'HTML',$actor);
            $id=\AchBot\Telegram\Conversation\acknowledgedMessage($res,$actor);
            if ($id!==null && $id!==$source->message_id)
                try {delMessage($source->message_id,$actor);} catch(Throwable $ignored){}
        } else {
            if ($row['step']!=='none' && \AchBot\Telegram\Conversation\abandonedEditorPresentation($row,$actor)==='reply')
                \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.operation_canceled'),$actor);
            \AchBot\Telegram\Conversation\replaceTransient($actor,$source->message_id,
                achbotMessage('admin_settings.auto_renew.title'),achbotAutoRenewSettingsKeys($GLOBALS['botState']??[]));
        }
        return true;
    }
    $generation=\AchBot\Telegram\Conversation\editorOpeningGeneration($cached);
    if (!$generation || !\AchBot\Telegram\Conversation\updateAfterOpening($generation,$update->update_id??null,$source->date??null) ||
        !is_string($text)) return true;
    $parsed=achbotAutoRenewThresholdInput($m[1],$text);
    if ($parsed===null) {
        sendMessage(achbotMessage('admin_settings.auto_renew.invalid_input'),$cancelKey,'HTML',$actor);
        return true;
    }
    $key=$m[1]==='hours'?'autoRenewHours':'autoRenewGiB';
    // Same named settings writer and actor -> current setting lock order.
    // Consume only this exact, still-authorized generation in the commit.
    $saved=achbotMutateBotStates(static function(array $state) use($key,$parsed): array {
        $state[$key]=$parsed['decimal'];return $state;
    },static function(mysqli $db) use($actor,$primary,$cached,$update): void {
        $row=\AchBot\Telegram\Conversation\lockEditor($db,$actor,$cached);
        if (!achbotAdminCanLocked($db,$actor,$primary,'bot_settings') ||
            !\AchBot\Telegram\Conversation\editorOpeningGeneration($row))
            throw new DomainException('auto_renew_settings_role_revoked_or_invalid');
        \AchBot\Telegram\Conversation\writeEditorLocked($db,$row,'none',null,$update);
    });
    if (!$saved) {
        sendMessage(achbotMessage('admin_settings.auto_renew.save_unavailable'),$cancelKey,'HTML',$actor);
        return true;
    }
    \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.saved_successfuly'),$actor);
    sendMessage(achbotMessage('admin_settings.auto_renew.title'),achbotAutoRenewSettingsKeys($GLOBALS['botState']??[]),'HTML',$actor);
    return true;
}
