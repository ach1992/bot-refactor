#!/usr/bin/env python3
"""Current instance text precedence, context substitution and escaping."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PHP = r'''
error_reporting(E_ALL);
set_error_handler(static function(int $code,string $message): never {
    throw new ErrorException($message,0,$code);
});
require 'messages/loader.php';
require 'src/Admin/InstanceContent.php';
$checks=[];
function check(bool $pass,string $case):void {
    if (!$pass) throw new RuntimeException($case);
    $GLOBALS['checks'][]=$case;
}
$actor='fixture<&userid';
$support='@support_<&LOCKCHANNEL';
$channel='-100123456';
$state=['supportID'=>$support,'lockChannel'=>$channel,
        'helpChannel'=>'@help','cooperationUrl'=>'@partner',
        'instanceMessages'=>[
          'start_message'=>['format'=>'html','text'=>'<b>userid</b> SUPPORTID LOCKCHANNEL HELPCHANNEL COOPERATIONURL'],
          'user_welcome_message'=>['format'=>'html','text'=>'<i>userid</i>'],
          'reached_main_menu'=>['format'=>'html','text'=>'<code>menu</code>'],
          'purchase_note'=>['format'=>'html','text'=>'<b>note userid</b>']],
        'start_message'=>'obsolete start',
        'purchase_note'=>'obsolete note'];
$GLOBALS['botState']=$state;
$GLOBALS['from_id']=$actor;
$escape=static fn($v)=>htmlspecialchars($v,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
check(achbotCurrentMessage('start_message')===
    '<b>'.$escape($actor).'</b> '.$escape($support).' '.$channel.' @help @partner',
    'instance_override_one_pass_escaping');
check(achbotCurrentMessage('user_welcome_message')==='<i>'.$escape($actor).'</i>',
      'welcome_current_actor');
check(achbotCurrentMessage('reached_main_menu')==='<code>menu</code>', 'main_menu_override');
check(achbotInstanceMessage($state,'purchase_note',$actor)==='<b>note '.$escape($actor).'</b>',
      'purchase_note_override');
foreach(['buy_subscription_detail','buy_much_subscription_detail'] as $key) {
    check(achbotCurrentMessage($key)===achbotMessage('legacy_messages.'.$key),
        'separate_checkout_copy_'.$key);
}
foreach(['banned','join_channel_message','send_config_uuid','agency_request_declined','new_member_joined'] as $key){
    $html=in_array($key,['banned','join_channel_message','send_config_uuid'],true);
    $original=achbotMessage('legacy_messages.'.$key);
    if($key==='join_channel_message') $original=str_replace('CHANNEL-ID','LOCKCHANNEL',$original);
    $expected=strtr($original,['SUPPORTID'=>$html?$escape($support):$support,
                               'LOCKCHANNEL'=>$html?$escape($channel):$channel,
                               'userid'=>$html?$escape($actor):$actor]);
    check(achbotCurrentMessage($key)===$expected,'context_'.$key);
}
check(achbotInstanceStored(['start_message'=>'<b>legacy</b>'],'start_message')==='&lt;b&gt;legacy&lt;/b&gt;',
      'legacy_plain_is_escaped');
$cleared=['start_message'=>'obsolete','instanceMessages'=>['start_message'=>null]];
check(achbotInstanceMessage($cleared,'start_message',$actor)===
    achbotMessage('instance_content.default_start'),'explicit_clear_not_resurrected');
check(achbotInstanceMessage([],'start_message',$actor)===
    achbotMessage('instance_content.default_start'),'unconfigured_fallback');
check(achbotInstanceMessage([],'purchase_note',$actor)==='', 'unset_purchase_note_omitted');
check(achbotInstanceMessage([],'user_welcome_message',$actor)===achbotMessage('instance_content.default_welcome'),'unset_welcome');
check(achbotInstanceMessage([],'reached_main_menu',$actor)===achbotMessage('instance_content.default_return'),'unset_return');
try {achbotCurrentMessage('unexpected_context_key');}
catch(OutOfBoundsException $expected) {
    $checks[]='unknown_key_rejected';
    echo json_encode(['status'=>'PASS','complete'=>true,'cases'=>count($checks),
       'checks'=>$checks,'network_calls'=>0],JSON_THROW_ON_ERROR);
    exit(0);
}
throw new RuntimeException('unknown_context_key_did_not_fail');
'''


if __name__ == "__main__":
    print(subprocess.check_output(["php", "-r", PHP], cwd=ROOT, text=True).strip())
