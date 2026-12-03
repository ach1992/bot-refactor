<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/MarketingPreference.php';
require_once __DIR__.'/../Telegram/Conversation.php';
require_once __DIR__.'/../../messages/loader.php';

/** Opt-out is reachable from a broadcast even while another editor is
 * active or service/registration gates intervene. No editor mutation. */
function achbotMarketingHandlePreference(mysqli $db,int $actor,$update): bool {
    $data=$update->callback_query->data??null;
    if (!is_string($data) || ($data!=='mksettings' && $data!=='mkoff' &&
        !preg_match('/^mkpref_([0-9]+)_([01])$/D',$data,$m))) return false;
    $frame=\AchBot\Telegram\Conversation\source($update,$actor,true);
    if (!$frame || !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) return true;
    $pref=null;
    if ($data==='mkoff') {
        $pref=achbotMarketingSetPreference($db,$actor,false,null);
        alert(achbotMessage($pref===null?'customer_marketing.save_failed':'customer_marketing.opted_out'),true);
        return true;
    }
    if ($data==='mksettings') $pref=achbotMarketingPreference($db,$actor);
    else {
        $revision=filter_var($m[1],FILTER_VALIDATE_INT,['options'=>['min_range'=>0]]);
        if ($revision!==false) $pref=achbotMarketingSetPreference($db,$actor,$m[2]==='1',$revision);
        if ($pref===null) {
            alert(achbotMessage('customer_marketing.save_failed'),true);
            $pref=achbotMarketingPreference($db,$actor);
        }
    }
    if ($pref===null) {alert(achbotMessage('customer_marketing.save_failed'),true);return true;}
    $enabled=$pref['enabled']===true;
    $status=achbotMessage($enabled?($pref['reenabled_by']!==null?'customer_marketing.enabled_by_admin':'customer_marketing.enabled'):'customer_marketing.disabled');
    $keys=json_encode(['inline_keyboard'=>[
        [['text'=>achbotMessage($enabled?'customer_marketing.disable':'customer_marketing.enable'),
          'callback_data'=>'mkpref_'.$pref['revision'].'_'.($enabled?'0':'1')]],
        [['text'=>achbotMessage('legacy_buttons.back_button'),'callback_data'=>'myInfo']]
    ]]);
    $text=achbotMessageHtml('customer_marketing.settings',['status'=>$status]);
    if ($data==='mksettings') \AchBot\Telegram\Conversation\replaceTransient($actor,$frame->message_id,$text,$keys);
    else editText($frame->message_id,$text,$keys,'HTML',$actor);
    return true;
}
