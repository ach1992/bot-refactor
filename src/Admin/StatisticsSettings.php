<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Access.php';
require_once __DIR__.'/../Finance/ServiceHistory.php';
require_once __DIR__.'/../Presentation/AdminRich.php';
require_once __DIR__.'/../Telegram/Conversation.php';

function achbotStatisticsExclusionInput(string $text): ?array {
    $text=trim(\AchBot\Presentation\Text\copiedNumericRuns(\AchBot\Presentation\Text\decimalDigits($text)));
    if ($text==='0') return [];
    $parts=preg_split('/[\s,\x{060C}]+/u',$text,-1,PREG_SPLIT_NO_EMPTY);
    if (!$parts) return null;
    try {return achbotStatisticsNormalizeIds($parts);}
    catch (InvalidArgumentException $error) {return null;}
}

function achbotStatisticsExclusionView(array $state,int $page=0): array {
    try {
        $ids=achbotStatisticsConfiguredIds($state);
        $lines=$ids?:[achbotMessage('admin_settings.statistics_exclusions.empty')];
    } catch (InvalidArgumentException $error) {
        $lines=[achbotMessage('admin_settings.statistics_exclusions.invalid_stored')];
    }
    $frame=[
        \AchBot\Presentation\AdminRich\heading(achbotMessage('admin_settings.statistics_exclusions.menu'),1),
        \AchBot\Presentation\AdminRich\paragraph(achbotMessage('admin_settings.statistics_exclusions.description'))
    ];
    $pages=\AchBot\Presentation\AdminRich\textPages([
        ['intro'=>[],'items'=>[['intro'=>[],'lines'=>$lines]]]
    ],$frame);
    $page=max(0,min($page,count($pages)-1));
    $keys=[];$nav=[];
    if ($page>0) $nav[]=['text'=>achbotMessage('purchase.catalogue.previous_page'),'callback_data'=>'stats_exclusions_p'.($page-1)];
    if ($page+1<count($pages)) $nav[]=['text'=>achbotMessage('purchase.catalogue.next_page'),'callback_data'=>'stats_exclusions_p'.($page+1)];
    if ($nav) $keys[]=$nav;
    $keys[]=[['text'=>achbotMessage('admin_settings.statistics_exclusions.edit'),'callback_data'=>'stats_exclusions_edit']];
    $keys[]=[['text'=>achbotMessage('legacy_buttons.back_button'),'callback_data'=>'show_stats_menu']];
    return ['body'=>\AchBot\Presentation\AdminRich\document(array_merge($frame,$pages[$page])),
        'keyboard'=>json_encode(['inline_keyboard'=>$keys],JSON_THROW_ON_ERROR)];
}

function achbotStatisticsExclusionsRoute(mysqli $db,int $actor,$update,array $cached,string $cancelKey): bool {
    $action=$update->callback_query->data??null;
    $callback=is_string($action) && preg_match('/\Astats_exclusions(?:_edit|_p([0-9]+))?\z/D',$action,$page)===1;
    $pending=($cached['step']??null)==='stats_exclusions_input';
    $text=$update->message->text??null;
    if (!$callback && (!$pending || isset($update->callback_query) ||
        $text===achbotMessage('legacy_buttons.cancel') ||
        \AchBot\Telegram\Conversation\homeRequested($update,$actor))) return false;
    $source=\AchBot\Telegram\Conversation\source($update,$actor,$callback);
    $primary=(int)$GLOBALS['admin'];
    if (!$source || !achbotAdminCanFor($db,$actor,$primary,'stats')) return true;
    if ($callback) {
        if (!\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$source->message_id)) return true;
        $edit=$action==='stats_exclusions_edit';
        $updateId=$update->update_id??null;
        if ($edit && (!is_int($updateId)||$updateId<=0)) return true;
        $row=\AchBot\Telegram\Conversation\transitionEditor($db,$actor,$cached,
            $edit?'stats_exclusions_input':'none',$edit?$updateId.':'.time():null,
            static function(mysqli $db) use($actor,$primary): void {
                if (!achbotAdminCanLocked($db,$actor,$primary,'stats'))
                    throw new DomainException('statistics_settings_role_revoked');
            },$update);
        if (!$row) return true;
        if ($edit) {
            $res=sendMessage(achbotMessage('admin_settings.statistics_exclusions.prompt'),$cancelKey,'HTML',$actor);
            $id=\AchBot\Telegram\Conversation\acknowledgedMessage($res,$actor);
            if ($id!==null && $id!==$source->message_id)
                try {delMessage($source->message_id,$actor);} catch(Throwable $ignored){}
        } else {
            if ($row['step']!=='none' && \AchBot\Telegram\Conversation\abandonedEditorPresentation($row,$actor)==='reply')
                \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.operation_canceled'),$actor);
            $view=achbotStatisticsExclusionView($GLOBALS['botState']??[],(int)($page[1]??0));
            \AchBot\Telegram\Conversation\replaceTransient($actor,$source->message_id,$view['body'],$view['keyboard']);
        }
        return true;
    }
    $generation=\AchBot\Telegram\Conversation\editorOpeningGeneration($cached);
    if (!$generation || !\AchBot\Telegram\Conversation\updateAfterOpening($generation,$update->update_id??null,$source->date??null) ||
        !is_string($text)) return true;
    $ids=achbotStatisticsExclusionInput($text);
    if ($ids===null) {
        sendMessage(achbotMessage('admin_settings.statistics_exclusions.invalid_input'),$cancelKey,'HTML',$actor);
        return true;
    }
    $saved=achbotMutateBotStates(static function(array $state) use($ids): array {
        $state['statisticsExcludedUserIds']=$ids;
        return $state;
    },static function(mysqli $db) use($actor,$primary,$cached,$update): void {
        $row=\AchBot\Telegram\Conversation\lockEditor($db,$actor,$cached);
        if (!achbotAdminCanLocked($db,$actor,$primary,'stats') ||
            !\AchBot\Telegram\Conversation\editorOpeningGeneration($row))
            throw new DomainException('statistics_settings_role_revoked_or_invalid');
        \AchBot\Telegram\Conversation\writeEditorLocked($db,$row,'none',null,$update);
    });
    if (!$saved) {
        sendMessage(achbotMessage('admin_settings.statistics_exclusions.save_unavailable'),$cancelKey,'HTML',$actor);
        return true;
    }
    \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('legacy_messages.saved_successfuly'),$actor);
    $view=achbotStatisticsExclusionView($GLOBALS['botState']??[]);
    sendMessage($view['body'],$view['keyboard'],'HTML',$actor);
    return true;
}
