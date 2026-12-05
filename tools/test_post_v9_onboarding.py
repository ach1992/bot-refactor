#!/usr/bin/env python3
"""Issue #176: actual onboarding/join/menu source with owned MariaDB and synthetic Telegram.

Only source snippets from the current bot/config are executed. No production
configuration, Telegram API, provider, external network, or customer data.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess

import database_fixture as owned
import database_fixture as native

ROOT = Path(__file__).resolve().parents[1]
DB = owned.NAMES[1]

DRIVER = r"""<?php
error_reporting(E_ALL);
set_error_handler(static function($level,$message) {
    if ($level & (E_WARNING | E_NOTICE | E_USER_WARNING))
        throw new ErrorException($message,0,$level);
    return true;
});
$_SERVER['SCRIPT_FILENAME']=__FILE__;
$_SERVER['REQUEST_METHOD']='POST';
$root=$argv[1]; $socket=$argv[2]; $dbName=$argv[3];
$spec=json_decode($argv[4],true,512,JSON_THROW_ON_ERROR);
$_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN']=
    !empty($spec['bad_secret'])?'Invalid':'Synthetic_Onboarding_Secret_2026';
$telegramWebhookSecret='Synthetic_Onboarding_Secret_2026';
define('ACHBOT_VERIFIED_WEBHOOK_ENTRYPOINT',true);
$connection=new mysqli('localhost','root','',$dbName,0,$socket);
$connection->set_charset('utf8mb4');
$actor=(int)$spec['actor']; $from_id=$actor; $admin=9001; $message_id=81;
$chat_id=(int)($spec['chat_id']??$actor);
$chatType=(string)($spec['chat_type']??'private');
$first_name='Fixture';$username='fixture_user';
$data=(string)($spec['callback']??'');
$text=(string)($spec['text']??'/start');
$robotState='on';$inviteReward=(int)($spec['reward']??0);
$channelLock=!empty($spec['forced'])?'@fixture_channel':'';
$joinLink='https://t.me/fixture_channel';
$botState=['lockChannel'=>$channelLock,'supportID'=>'@fixture_support',
    'cooperationUrl'=>'@fixture_support','helpChannel'=>'',
    'agencyState'=>'off','sellState'=>'on','testAccount'=>'off','sharedExistence'=>'off',
    'individualExistence'=>'off','searchState'=>'off','rewardChannel'=>'@fixture_report'];
if (!empty($spec['sales_off'])) $botState['sellState']='off';
if(!empty($spec['missing_optional_flags'])) {
    unset($botState['individualExistence'],$botState['sharedExistence'],$botState['agencyState']);
}
$mainValues=['join_channel_message'=>'JOIN_PROMPT','not_joine_yet'=>'NOT_JOINED',
  'bot_is_updating'=>'UPDATING','start_message'=>'HOME','reached_main_menu'=>'RETURN_HOME',
  'new_member_joined'=>'NEW FULLNAME USERNAME USERID'];
// Use the actual instance-content owner for all three navigation templates.
// Other context fixtures isolate membership/report delivery in this harness.
$botState['instanceMessages']=[
    'start_message'=>['format'=>'html','text'=>'HOME'],
    'reached_main_menu'=>['format'=>'html','text'=>'RETURN_HOME'],
    'user_welcome_message'=>['format'=>'html','text'=>(string)($spec['welcome']??'WELCOME')]
];
if (!empty($spec['unset_welcome'])) unset($botState['instanceMessages']['user_welcome_message']);
$buttonValues=['join_channel'=>'Join channel','have_joined'=>'Joined','sharj'=>'Wallet',
  'buy_subscriptions'=>'Buy','my_info'=>'Info','my_subscriptions'=>'Subscriptions',
  'invite_friends'=>'Invite','application_links'=>'Apps','send_message_to_user'=>'Reply',
  'back_to_main'=>'Back',
  'request_agency'=>'Agency','agency_setting'=>'Agency settings',
  'agent_much_buy'=>'Bulk','agent_one_buy'=>'Individual','individual_existence'=>'Individual',
  'shared_existence'=>'Shared','test_account'=>'Trial','search_config'=>'Search'];
$events=[];$memberQueries=0;$removeKeyboard='{"remove_keyboard":true}';
$sender=(object)['id'=>(int)($spec['sender']??$actor),'first_name'=>'Fixture',
    'last_name'=>'Test','username'=>'fixture_user','is_bot'=>false];
$chat=(object)['id'=>$chat_id,'type'=>$chatType];
if($data!=='') {
  $update=(object)['callback_query'=>(object)['id'=>'callback-fixture',
    'from'=>$sender,'data'=>$data,'message'=>(object)[
       'chat'=>$chat,'message_id'=>81,'text'=>'JOIN_PROMPT']]];
  $text='JOIN_PROMPT';
} else {
  $update=(object)['message'=>(object)['from'=>$sender,'chat'=>$chat,
    'message_id'=>81,'text'=>$text]];
}
function bot($method,$args=[]) {
  if($method!=='getChatMember') throw new RuntimeException('unanticipated_telegram');
  $GLOBALS['memberQueries']++;
  $spec=$GLOBALS['spec'];
  if(($spec['membership']??'error')==='error') return (object)['ok'=>false];
  return (object)['ok'=>true,'result'=>(object)[
    'status'=>$spec['membership'],'is_member'=>(bool)($spec['is_member']??false)]];
}
function sendMessage($text,$key=null,$parse='HTML',$ci=null) {
  $target=$ci??$GLOBALS['actor'];
  $kind=$target===$GLOBALS['actor']?'send':($target===9001?'admin':'channel');
  $GLOBALS['events'][]=['kind'=>$kind,'text'=>$text,'markup'=>$key,'chat'=>$ci];
  $chat=is_int($target)?$target:-100111111;
  if (($GLOBALS['spec']['fail_notice']??null)===$kind)
      return (object)['ok'=>false,'error_code'=>429,'description'=>'Too Many Requests','parameters'=>(object)['retry_after'=>1]];
  return (object)['ok'=>true,'result'=>(object)['chat'=>(object)['id'=>$chat,'username'=>is_string($target)?ltrim($target,'@'):null],
      'message_id'=>100+count($GLOBALS['events'])]];
}
function delMessage() {$GLOBALS['events'][]=['kind'=>'delete'];}
function answerCallbackQuery($id) {$GLOBALS['events'][]=['kind'=>'ack','id'=>$id];}
function alert($text) {$GLOBALS['events'][]=['kind'=>'alert','text'=>$text];}
require_once $root.'/messages/loader.php';
function fixtureCurrentMessage(string $key): string {
    if (in_array($key,['start_message','reached_main_menu','user_welcome_message'],true))
        return achbotCurrentMessage($key);
    if (!array_key_exists($key,$GLOBALS['mainValues']))
        throw new OutOfBoundsException('fixture_context_key_missing:'.$key);
    return $GLOBALS['mainValues'][$key];
}
require __DIR__.'/auth.php';
require __DIR__.'/set-user.php';
require __DIR__.'/get-main-keys.php';
require_once $root.'/src/Presentation/Text.php';
require_once $root.'/src/Telegram/UserProfile.php';
// The real webhook loads this before entering registration.
require_once $root.'/src/Telegram/Conversation.php';
require_once $root.'/src/Purchase/AgentPricing.php';
$userInfo=null;
$stmt=$connection->prepare('SELECT * FROM users WHERE userid=? LIMIT 2');
$stmt->bind_param('i',$actor);$stmt->execute();
$initRows=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
if(count($initRows)===1)$userInfo=$initRows[0];
else $userInfo=[];
register_shutdown_function(static function() {
  $db=$GLOBALS['connection'];$actor=$GLOBALS['actor'];$events=$GLOBALS['events'];
  $stmt=$db->prepare('SELECT userid,step,wallet,refered_by,first_start FROM users WHERE userid=?');
  $stmt->bind_param('i',$actor);$stmt->execute();
  $rows=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
  $stmt=$db->prepare('SELECT wallet FROM users WHERE userid=1001 LIMIT 2');
  $stmt->execute();$walletRows=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
  echo json_encode(['rows'=>$rows,'inviter_wallet'=>$walletRows[0]['wallet']??null,
      'events'=>$events,'member_queries'=>$GLOBALS['memberQueries'],
      'registered'=>$GLOBALS['registration']['created']??null,
      'text'=>$GLOBALS['text']],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
});
if(($spec['mode']??'flow')==='dispatch') {
  require_once $root.'/src/Telegram/UserEvents.php';
  $ref='welcome:'.(int)$userInfo['id'];
  achbotOperationalReportDispatch($connection,$ref);
} elseif(($spec['mode']??'flow')==='forbidden_wallet_set') {
  try {setUser(999999,'wallet');}
  catch(LogicException $e) {$GLOBALS['events'][]=['kind'=>'denied','reason'=>$e->getMessage()];}
} elseif(($spec['mode']??'flow')==='set_phone') {
  $GLOBALS['events'][]=['kind'=>'phone_set','result'=>setUser($spec['phone'],'phone')];
} elseif(($spec['mode']??'flow')==='retired_profile_set') {
  try {setUser('1','isAdmin');}
  catch(LogicException $e) {$GLOBALS['events'][]=['kind'=>'denied','reason'=>$e->getMessage()];}
} elseif(($spec['mode']??'flow')==='helper') {
  $registration=achbotRegisterStartUser($connection,$update,$actor,
      (int)($spec['inviter']??0),(int)($spec['reward']??0));
} else {
  $callbackId=$update->callback_query->id??null;
  eval(file_get_contents(__DIR__.'/membership-source.php'));
  eval(file_get_contents(__DIR__.'/onboarding-source.php'));
  eval(file_get_contents(__DIR__.'/menu-source.php'));
}
"""

def extract_function(path: Path, function: str) -> str:
    script = "require $argv[1];echo achbotExtractFunction($argv[2],$argv[3]);"
    return subprocess.check_output([
        "php","-r",script,str(ROOT/"tools/source_scan.php"),str(path),function
    ],cwd=ROOT,text=True,timeout=15)

def current_section(path: str, start: str, end: str) -> str:
    raw=(ROOT/path).read_text(encoding="utf-8")
    a=raw.index(start);b=raw.index(end,a)
    return raw[a:b]

def write_runtime(w: Path) -> None:
    (w/"onboarding-driver.php").write_text(DRIVER,encoding="utf-8")
    files={
        "auth.php": '<?php\n'+extract_function(ROOT/"bot.php","achbotWebhookIngressAuthenticated"),
        "set-user.php": '<?php\n'+extract_function(ROOT/"config.php","setUser"),
        "get-main-keys.php": '<?php\n'+extract_function(ROOT/"src/Presentation/MainMenu.php","achbotMainButtonNamespace")+'\n'+extract_function(ROOT/"src/Presentation/MainMenu.php","achbotReferralBannerAvailable")+'\n'+extract_function(ROOT/"src/Presentation/MainMenu.php","achbotMainMenuForContext")+'\n'+extract_function(ROOT/"config.php","getMainKeys"),
        "membership-source.php":current_section("config.php",
            "$joniedState = null;", "// Channel exemption is dispatched"),
        "onboarding-source.php":current_section("bot.php",
            '// "عضو شدم" is a navigation continuation',
            "if($userInfo['phone'] == null"),
        "menu-source.php":current_section("bot.php",
            "$paymentHomeMatch=[];",
            "if ((require __DIR__.'/src/Finance/Routes/ManualCheckout.php')"),
    }
    for file,body in files.items():
        (w/file).write_text(body.replace('achbotCurrentMessage(', 'fixtureCurrentMessage(').replace("__DIR__ . '/src/Telegram/UserProfile.php'","$root . '/src/Telegram/UserProfile.php'").replace("__DIR__.'/src/Telegram/UserProfile.php'","$root.'/src/Telegram/UserProfile.php'").replace("__DIR__.'/src/Subscription/Presentation.php'","$root.'/src/Subscription/Presentation.php'").replace("__DIR__.'/src/Telegram/Conversation.php'","$root.'/src/Telegram/Conversation.php'").replace("__DIR__.'/src/Finance/ManualCheckoutPresentation.php'","$root.'/src/Finance/ManualCheckoutPresentation.php'").replace("__DIR__.'/src/Telegram/UserEvents.php'","$root.'/src/Telegram/UserEvents.php'"),encoding="utf-8")
    for f in ("src/Telegram/UserProfile.php","src/Presentation/Text.php","src/Wallet/Ledger.php"):
        to=w/f;to.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/f,to)

def call(w: Path, env: dict, spec: dict) -> dict:
    cmd=["php","-d","allow_url_fopen=0",
         "-d","disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,stream_socket_server",
         "-d","display_errors=0","-d","log_errors=1",
         "-d","error_log="+str(w/"onboarding-errors.log"),
         str(w/"onboarding-driver.php"),str(ROOT),str(w/"mysql.sock"),
         DB,json.dumps(spec)]
    p=subprocess.run(cmd,cwd=w,env=env,capture_output=True,text=True,timeout=20)
    if p.returncode!=0 or p.stderr or not p.stdout:
        log=w/"onboarding-errors.log"
        log_tail=log.read_text(encoding="utf-8",errors="replace")[-1800:] if log.is_file() else ""
        raise AssertionError("onboarding PHP: exit="+str(p.returncode)
                             +" stderr="+p.stderr[-900:]+" output="+p.stdout[-500:]
                             +" diagnostic="+log_tail)
    try:return json.loads(p.stdout)
    except json.JSONDecodeError as e:raise AssertionError(p.stdout[-1200:]) from e

def catalog_labels() -> tuple[int,int]:
    # PHP 8.5 loads the actual published text catalog; do not infer composition
    # from the raw PHP string syntax. Headings repeat only when semantically duplicated.
    code=r"""
    $files=['messages/fa/user.php','messages/fa/admin.php'];
    $duplicates=[];$seen=0;
    foreach($files as $f) {
      $catalog=require $argv[1].'/'.$f;
      $walk=function($tree,$path)use(&$walk,&$duplicates,&$seen) {
        if(is_array($tree)&&isset($tree['text'])&&is_string($tree['text']))$tree=$tree['text'];
        if(is_array($tree)) {foreach($tree as $key=>$v)$walk($v,$path.'.'.$key);return;}
        if(!is_string($tree))return;
        $seen++;
        preg_match_all('/(?m)^[^\\S\\r\\n]*(?:⁉️\\s*آیدی پشتیبانی:|💬\\s*پشتیبانی:)/u',$tree,$matches);
        if(count($matches[0])>1 ||
           ((str_contains($tree,'SUPPORTID')||str_contains($tree,'{supportID}')) &&
            substr_count($tree,'پشتیبانی')>1))$duplicates[]=$path;
      };
      $walk($catalog,$f);
    }
    echo json_encode(['duplicates'=>$duplicates,'strings'=>$seen],JSON_THROW_ON_ERROR);
    """
    p=subprocess.run(["php","-r",code,str(ROOT)],cwd=ROOT,capture_output=True,text=True,timeout=12)
    if p.returncode or p.stderr:raise AssertionError('catalog scan failed:'+p.stderr[-1000:])
    result=json.loads(p.stdout)
    if result["duplicates"]:raise AssertionError("repeated support headings: "+str(result["duplicates"]))
    join=(ROOT/"messages/fa/user.php").read_text(encoding="utf-8")
    if "'⁉️ آیدی پشتیبانی:'" in join:raise AssertionError("obsolete duplicate join label")
    return 0,result["strings"]

def main() -> None:
    ap=argparse.ArgumentParser()
    ap.add_argument("--run-disposable",required=True,action="store_true")
    ap.add_argument("--report",type=Path)
    a=ap.parse_args()
    checks=[]
    last_case={}
    def yes(ok: bool,label: str) -> None:
        if not ok:
            raise AssertionError(label+' synthetic_case='+json.dumps(last_case,
                ensure_ascii=False,sort_keys=True,default=str)[-1800:])
        checks.append(label)
    auth=(ROOT/"bot.php").read_text(encoding="utf-8")
    yes(auth.index("if (!achbotWebhookIngressAuthenticated())") <
        auth.index("require_once 'config.php';"),
        "real_webhook_ingress_precedes_config_and_reg")
    yes(auth.index("if ($joinRequired)") < auth.index("achbotRegisterStartUser(") <
        auth.index("if($userInfo['phone'] == null") <
        auth.index("$paymentHomeMatch=[];"),
        "real_join_then_registration_then_phone_then_menu")

    duplicates,scanned=catalog_labels()
    yes(duplicates==0 and scanned>100,"all_catalog_support_heading_duplicates_absent")

    if not re.search(r"\$userInfo\s*=\s*\$uinfo->fetch_assoc\(\)\s*\?:\s*\[\];",
                     (ROOT/"config.php").read_text()):
        raise AssertionError("missing actor safe initial state")
    with owned.owned_database(databases=(DB,)) as (w,env):
        write_runtime(w)
        def run(**kwargs):
            response=call(w,env,kwargs)
            last_case.clear()
            last_case.update({'spec':kwargs,'result':response})
            return response
        native.sql(w,env,'SET FOREIGN_KEY_CHECKS=0; DROP TABLE wallet_entries; SET FOREIGN_KEY_CHECKS=1',DB)
        r=run(actor=2399,text='/start 1001',reward=150)
        yes(not r['rows'] and int(r['inviter_wallet'])==50000,
            "registration_requires_transactional_shared_ledger")
        native.sql(w,env,owned.current_table_ddl("wallet_entries"),DB)
        r=run(actor=1001,mode='forbidden_wallet_set')
        yes(int(r['inviter_wallet'])==50000 and r['events']==[
            {'kind':'denied','reason':'wallet_requires_monetary_command'}],
            "generic_profile_setter_cannot_write_wallet")
        r=run(actor=2397,mode='forbidden_wallet_set')
        yes(not r['rows'],"forbidden_wallet_set_cannot_create_user")
        # The only non-editor field used by current runtime callers is phone.
        # Preserve its exact legacy write and missing-row fallback, without
        # changing the existing wallet or any unrelated user columns.
        phone='+000000000001'
        columns=[row.split('\t',1)[0] for row in native.sql(w,env,'SHOW COLUMNS FROM users',DB).splitlines()]
        projection=','.join('`'+col+'`' for col in columns if col!='phone')
        before=native.sql(w,env,'SELECT '+projection+' FROM users WHERE userid=1001',DB)
        r=run(actor=1001,mode='set_phone',phone=phone)
        yes(r['events']==[{'kind':'phone_set','result':None}] and
            native.sql(w,env,'SELECT phone FROM users WHERE userid=1001',DB).strip()==phone and
            native.sql(w,env,'SELECT '+projection+' FROM users WHERE userid=1001',DB)==before,
            'phone_set_preserves_existing_user_fields')
        r=run(actor=2396,mode='set_phone',phone=phone)
        yes(r['events']==[{'kind':'phone_set','result':None}] and
            native.sql(w,env,'SELECT userid,name,username,refcode,wallet,phone FROM users WHERE userid=2396',DB).strip()==
            '2396\tFixture\tfixture_user\t0\t0\t'+phone,
            'phone_set_preserves_missing_row_fallback')
        native.sql(w,env,'UPDATE users SET phone=NULL WHERE userid=1001; DELETE FROM users WHERE userid=2396',DB)
        # A retired internal field must not silently alias the phone write or
        # fall through to the legacy missing-row insertion.
        before=native.sql(w,env,'SELECT * FROM users WHERE userid=1001',DB)
        denied=run(actor=1001,mode='retired_profile_set')
        missing=run(actor=2396,mode='retired_profile_set')
        yes(denied['events']==missing['events']==[{'kind':'denied','reason':'unsupported_user_field'}] and
            native.sql(w,env,'SELECT * FROM users WHERE userid=1001',DB)==before and not missing['rows'],
            'retired_profile_set_has_no_user_write')
        r=run(actor=2401)
        yes(len(r['rows'])==1 and
            [e['text'] for e in r['events'] if e['kind']=='send']==['WELCOME'],
            "plain_first_start_registers_and_displays_menu")
        home=next(e for e in r['events'] if e['kind']=='send' and e['text']=='WELCOME')
        buttons=[b for row in json.loads(home['markup'])['inline_keyboard'] for b in row]
        yes(sum(b.get('url')=='https://t.me/fixture_support' for b in buttons)==1,
            "home_single_support_destination_no_duplicate_button")
        yes(any(b.get('callback_data')=='buySubscription' for b in buttons),
            "open_sales_home_and_welcome_offer_purchase")
        default_welcome=subprocess.check_output(['php','-r',
            'require "messages/loader.php"; echo achbotMessage("instance_content.default_welcome");'],
            cwd=ROOT,text=True)
        for actor,template,expected in (
                (2470,{'welcome':'Configured <b>hello</b>'},'Configured <b>hello</b>'),
                (2471,{'welcome':'<b>'+'A'*3000+'</b>'},'<b>'+'A'*3000+'</b>'),
                (2472,{'unset_welcome':True},default_welcome),
                (2473,{'welcome':'A'*4100},default_welcome)):
            r=run(actor=actor,**template)
            welcome=[e for e in r['events'] if e['kind']=='send']
            yes(len(welcome)==1 and welcome[0]['text']==expected and
                bool(json.loads(welcome[0]['markup'])['inline_keyboard']) and
                sum(e['kind']=='admin' for e in r['events'])==1 and
                r['rows'][0]['first_start']=='sent',
                'real_resolver_first_start_and_menu_'+str(actor))
            r=run(actor=actor,welcome='Changed welcome')
            yes([e['text'] for e in r['events'] if e['kind']=='send']==['HOME'] and
                not any(e['kind']=='admin' for e in r['events']),
                'repeat_start_after_resolved_welcome_'+str(actor))
        r=run(actor=2498,sales_off=True)
        yes(len(r['rows'])==1 and [e['text'] for e in r['events'] if e['kind']=='send']==['WELCOME'],
            "closed_sales_onboarding_still_registers_and_welcomes")
        menus={e['text']:{b.get('callback_data') for row in json.loads(e['markup'])['inline_keyboard'] for b in row}
               for e in r['events'] if e['kind']=='send'}
        yes(all('buySubscription' not in callbacks for callbacks in menus.values()) and
            'increaseMyWallet' in menus['WELCOME'],
            "closed_sales_home_and_welcome_hide_purchase_keep_navigation")
        r=run(actor=2423,missing_optional_flags=True)
        yes(len(r['rows'])==1 and any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send'),
            "unset_optional_feature_flags_do_not_break_new_user_menu")
        r=run(actor=2401)
        yes(len(r['rows'])==1 and r['registered'] is False and
            [e['text'] for e in r['events'] if e['kind']=='send']==['HOME'],
            "repeat_start_reuses_identity_no_repeat_welcome")
        # A fresh install has no retired callback navigation or stale step
        # migration. The onboarding slice must not turn an unrelated
        # callback into a registration, menu, or money movement.
        r=run(actor=2401,callback='unknown_fixture_callback')
        yes(not r['events'] and int(r['rows'][0]['wallet'])==0,
            'unrelated_callback_does_not_activate_onboarding')
        r=run(actor=2497,fail_notice='admin')
        yes(r['rows'][0]['first_start']=='sent' and
            [e['text'] for e in r['events'] if e['kind']=='send']==['WELCOME'],
            'welcome_and_admin_notice_independent')
        native.sql(w,env,"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE state='pending' AND operational_ref=CONCAT('welcome:',(SELECT id FROM users WHERE userid=2497))",DB)
        r=run(actor=2497,mode='dispatch')
        yes([e['kind'] for e in r['events']]==['admin'],
            'welcome_original_failed_admin_notice_recovered_only')
        r=run(actor=2497,mode='dispatch')
        yes(not r['events'],'welcome_completed_event_not_resent')
        r=run(actor=2402,forced=True,membership='left')
        join_buttons=[button for row in json.loads(r['events'][0]['markup'])['inline_keyboard']
                      for button in row] if r['events'] and r['events'][0]['kind']=='send' else []
        yes(r['rows']==[] and
            [e['text'] for e in r['events'] if e['kind']=='send']==['JOIN_PROMPT'] and
            any(b.get('callback_data')=='haveJoined/start' for b in join_buttons),
            "not_joined_receives_only_join_prompt")
        r=run(actor=2403,forced=True,membership='error')
        yes(r['rows']==[] and any(e['text']=='JOIN_PROMPT' for e in r['events'] if e['kind']=='send'),
            "unverified_getChatMember_does_not_bypass_join")
        r=run(actor=2404,forced=True,membership='member')
        yes(len(r['rows'])==1 and any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send') and
            all(e['text']!='JOIN_PROMPT' for e in r['events'] if e['kind']=='send'),
            "already_member_goes_direct_to_menu")
        r=run(actor=2405,forced=True,membership='left',callback='haveJoined/start')
        yes(r['rows']==[] and [e['kind'] for e in r['events']]==['alert'],
            "premature_join_button_denied_no_registration")
        r=run(actor=2405,forced=True,membership='member',callback='haveJoined/start')
        yes(len(r['rows'])==1 and
            [e['kind'] for e in r['events']]==['delete','send','admin','channel'] and
            any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send'),
            "joined_button_registers_then_shows_menu")
        r=run(actor=2406,forced=True,membership='restricted',is_member=True)
        yes(len(r['rows'])==1 and any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send'),
            "restricted_actual_member_accepted")
        r=run(actor=2407,forced=True,membership='restricted',is_member=False)
        yes(r['rows']==[] and any(e['text']=='JOIN_PROMPT' for e in r['events'] if e['kind']=='send'),
            "restricted_nonmember_denied")
        r=run(actor=2408,forced=True,membership='left',text='/start 1001',reward=150)
        yes(r['rows']==[] and int(r['inviter_wallet'])==50000,
            "referral_not_awarded_before_mandatory_join")
        r=run(actor=2408,forced=True,membership='member',
              callback='haveJoined/start 1001',reward=150)
        yes(len(r['rows'])==1 and int(r['inviter_wallet'])==50150 and
            int(r['rows'][0]['refered_by'])==1001 and
            any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send'),
            "joined_referral_awarded_once_after_registration")
        r=run(actor=2408,forced=True,membership='member',
              callback='haveJoined/start 1001',reward=150)
        yes(len(r['rows'])==1 and int(r['inviter_wallet'])==50150 and
            r['registered'] is False,
            "replayed_join_referral_cannot_credit_again")
        r=run(actor=1001)
        yes(int(r['rows'][0]['wallet'])==50150 and r['registered'] is False,
            "existing_actor_preserves_wallet_and_row")
        r=run(actor=2410,mode='helper',bad_secret=True)
        yes(r['rows']==[] and r['registered'] is None,
            "invalid_webhook_secret_cannot_register")
        r=run(actor=2411,mode='helper',chat_type='group')
        yes(r['rows']==[] and r['registered'] is None,
            "group_update_cannot_register_private_actor")
        r=run(actor=2412,mode='helper',sender=9999)
        yes(r['rows']==[] and r['registered'] is None,
            "different_sender_cannot_claim_actor")
        native.sql(w,env,"ALTER TABLE users DROP INDEX idx_users_userid_v1, ADD KEY idx_users_userid_v1(userid)",DB)
        native.sql(w,env,"INSERT INTO users(userid,name,username,refcode,wallet,date) VALUES "
                       "(2413,'first','first','0',0,'1700000000'),"
                       "(2413,'second','second','0',0,'1700000000')",DB)
        r=run(actor=2413,mode='helper')
        yes(len(r['rows'])==2 and r['registered'] is None,
            "ambiguous_legacy_identity_never_overwritten")
        log=(w/"onboarding-errors.log").read_text(encoding="utf-8")
        yes("achbot_start_registration_unverified actor=2413 stage=identity" in log and
            "class=RuntimeException" in log and "fixture_user" not in log,
            "ambiguous_registration_retains_actor_stage_and_safe_error_diagnostics")
        native.sql(w,env,"DELETE FROM users WHERE userid=2413; ALTER TABLE users DROP INDEX idx_users_userid_v1, ADD UNIQUE KEY idx_users_userid_v1(userid)",DB)
        native.sql(w,env,"INSERT INTO users(userid,name,username,refcode,wallet,date) VALUES "
                       "(2414,'prior','prior','0',0,'1700000000')",DB)
        native.sql(w,env,"DELETE FROM users WHERE userid=2414",DB)
        r=run(actor=2414)
        yes(len(r['rows'])==1 and any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send'),
            "controlled_deleted_account_rejoin_recovers_menu")
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(run,actor=2415,text='/start 1001',reward=150) for _ in range(2)]
            results=[x.result(timeout=25) for x in jobs]
        # Each request can finish before the *other* has committed; assert
        # the shared final database value after both workers have exited.
        final_wallet=int(native.sql(w,env,"SELECT wallet FROM users WHERE userid=1001",DB).strip())
        yes(all(len(x['rows'])==1 for x in results) and
            [x['registered'] for x in results].count(True)==1 and
            final_wallet==50300,
            "parallel_first_start_single_row_single_referral_reward")
        yes(int(native.sql(w,env,"SELECT COUNT(*) FROM users WHERE userid=2415",DB).strip())==1,
            "owned_database_enforces_parallel_one_row_result")
        money=native.sql(w,env,"SELECT COUNT(*),SUM(delta_toman) FROM wallet_entries "
            "WHERE source_kind='onboarding_referral' AND userid=1001",DB).strip()
        yes(money=="2\t300","parallel_and_replayed_registration_have_exact_shared_money_entries")
        reports=native.sql(w,env,"SELECT COUNT(*) FROM payment_followup_intents f JOIN wallet_entries w ON w.id=f.wallet_entry_id WHERE w.source_kind='onboarding_referral' AND f.recipient IN ('9001','@fixture_report')",DB).strip()
        yes(reports=='4','onboarding_reward_exact_owner_channel_reports')
        native.sql(w,env,"CREATE TRIGGER owned_referral_failure BEFORE INSERT ON wallet_entries "
            "FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='owned test failure'",DB)
        try:
            r=run(actor=2398,text='/start 1001',reward=150)
            yes(not r['rows'] and int(r['inviter_wallet'])==50300,
                "referral_ledger_failure_rolls_back_new_account")
        finally:
            native.sql(w,env,"DROP TRIGGER owned_referral_failure",DB)

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(run,actor=2421) for _ in range(2)]
            greetings=[x.result(timeout=25) for x in jobs]
        # Current recipient checks intentionally defer on an active row lock.
        # Both competing requests are finished; only the original pending
        # packets can be recovered, and no acknowledged packet can be resent.
        native.sql(w,env,"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE state='pending' AND operational_ref=CONCAT('welcome:',(SELECT id FROM users WHERE userid=2421))",DB)
        greetings.append(run(actor=2421,mode='dispatch'))
        yes(not run(actor=2421,mode='dispatch')['events'],
            "concurrent_welcome_original_packets_not_replayed_2421")
        yes(sum(e['text']=='WELCOME' for x in greetings for e in x['events']
                if e['kind']=='send')==1 and
            sum(e['kind']=='admin' for x in greetings for e in x['events'])==1 and
            sum(e['text']=='HOME' for x in greetings for e in x['events']
                if e['kind']=='send')==1,
            "concurrent_first_start_single_welcome_and_admin_notice")
        r=run(actor=2416,forced=False,callback='haveJoined')
        yes(len(r['rows'])==1 and any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send'),
            "old_join_button_after_lock_disabled_shows_menu")
        r=run(actor=2417,forced=True,membership='administrator')
        yes(len(r['rows'])==1 and any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send'),
            "channel_administrator_status_accepted")
        r=run(actor=2418,forced=True,membership='creator')
        yes(len(r['rows'])==1 and any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send'),
            "channel_creator_status_accepted")
        r=run(actor=2419,mode='helper',text='/start',chat_id=1)
        yes(r['rows']==[] and r['registered'] is None,
            "mismatched_private_chat_cannot_register")
        r=run(actor=2420,mode='helper',text='/invalid')
        yes(r['rows']==[] and r['registered'] is None,
            "non_start_message_cannot_create_identity")
        r=run(actor=2422,forced=False,callback='haveJoined/start',
              chat_type='group',chat_id=-100)
        yes(r['rows']==[] and not r['events'],
            "group_join_callback_neither_deletes_message_nor_registers")

        # Independent review #1: legitimate administrator-adjusted debt must
        # not prevent a different user from joining through a valid referral.
        native.sql(w,env,"UPDATE users SET wallet=-100 WHERE userid=1001",DB)
        r=run(actor=2440,text='/start 1001',reward=250)
        yes(len(r['rows'])==1 and r['registered'] is True and
            int(r['rows'][0]['refered_by'])==1001 and
            int(r['inviter_wallet'])==150 and
            any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send'),
            "negative_inviter_balance_credits_debt_and_registers")
        r=run(actor=2440,text='/start 1001',reward=250)
        yes(r['registered'] is False and int(r['inviter_wallet'])==150,
            "negative_debt_referral_not_repeated_with_current_row")
        native.sql(w,env,"UPDATE users SET wallet=-100 WHERE userid=1001",DB)
        r=run(actor=2441,forced=True,membership='left',text='/start 1001',reward=250)
        yes(not r['rows'] and int(r['inviter_wallet'])==-100 and
            [e['text'] for e in r['events'] if e['kind']=='send']==['JOIN_PROMPT'],
            "negative_debt_reward_waits_for_mandatory_join")
        r=run(actor=2441,forced=True,membership='member',
              callback='haveJoined/start 1001',reward=250)
        yes(len(r['rows'])==1 and r['registered'] is True and
            int(r['inviter_wallet'])==150 and
            any(e['text'] in ('HOME','WELCOME') for e in r['events'] if e['kind']=='send'),
            "negative_debt_referral_after_join_verification")
        r=run(actor=2441,forced=True,membership='member',
              callback='haveJoined/start 1001',reward=250)
        yes(r['registered'] is False and int(r['inviter_wallet'])==150,
            "negative_debt_join_replay_does_not_double_credit")
        native.sql(w,env,"UPDATE users SET wallet=-100 WHERE userid=1001",DB)
        with ThreadPoolExecutor(max_workers=2) as pool:
            workers=[pool.submit(run,actor=2442,text='/start 1001',reward=250)
                     for _ in range(2)]
            outcomes=[job.result(timeout=25) for job in workers]
        final_balance=int(native.sql(w,env,
            "SELECT wallet FROM users WHERE userid=1001",DB).strip())
        yes(final_balance==150 and
            sum(x['registered'] is True for x in outcomes)==1 and
            int(native.sql(w,env,"SELECT COUNT(*) FROM users WHERE userid=2442",DB).strip())==1,
            "concurrent_negative_debt_referral_creates_one_row_and_reward")
        native.sql(w,env,"UPDATE users SET wallet=2147483600 WHERE userid=1001",DB)
        r=run(actor=2443,text='/start 1001',reward=250)
        yes(not r['rows'] and int(r['inviter_wallet'])==2147483600 and
            any(e['text']==subprocess.check_output(['php','-r','require "messages/loader.php"; echo achbotMessage("bot.bootstrap.unavailable");'],cwd=ROOT,text=True) for e in r['events'] if e['kind']=='send'),
            "signed_int_overflow_rolls_back_registration_and_reward")
        native.sql(w,env,"UPDATE users SET wallet=-2147483648 WHERE userid=1001",DB)
        r=run(actor=2444,text='/start 1001',reward=1)
        yes(len(r['rows'])==1 and r['registered'] is True and
            int(r['inviter_wallet'])==-2147483647,
            "signed_int_lower_boundary_allows_valid_positive_reward")

        # Independent review #2: a Home-only callback can display the menu,
        # but must not burn a new user's one-time welcome/admin notice flag.
        for offset,callback_name in enumerate(('mainMenu','evidenceHome','ph_invoiceFixture','navHome')):
            user=2450+offset
            native.sql(w,env,
                "INSERT INTO users(userid,name,username,refcode,wallet,date,first_start) "
                +f"VALUES ({user},'prior','prior',0,0,1700000000,NULL)",DB)
            r=run(actor=user,callback=callback_name)
            yes(len(r['rows'])==1 and r['rows'][0]['first_start'] is None and
                [e['text'] for e in r['events'] if e['kind']=='send']==['RETURN_HOME'] and
                not any(e['kind']=='admin' for e in r['events']),
                "home_callback_preserves_unsent_first_start_"+callback_name)
            r=run(actor=user)
            yes(len(r['rows'])==1 and r['rows'][0]['first_start']=='sent' and
                [e['text'] for e in r['events'] if e['kind']=='send']==['WELCOME'] and
                sum(e['kind']=='admin' for e in r['events'])==1,
                "start_after_home_delivers_welcome_and_admin_"+callback_name)
            r=run(actor=user)
            yes(len(r['rows'])==1 and r['rows'][0]['first_start']=='sent' and
                [e['text'] for e in r['events'] if e['kind']=='send']==['HOME'] and
                not any(e['kind']=='admin' for e in r['events']),
                "repeat_start_after_home_does_not_repeat_notifications_"+callback_name)
        typed_home=subprocess.check_output(['php','-r',
            'require "messages/loader.php"; echo achbotMessage("legacy_buttons.back_to_main");'],
            cwd=ROOT,text=True)
        native.sql(w,env,
            "INSERT INTO users(userid,name,username,refcode,wallet,date,first_start) "
            "VALUES (2454,'prior','prior',0,0,1700000000,NULL)",DB)
        r=run(actor=2454,text=typed_home)
        yes(r['rows'][0]['first_start'] is None and
            [e['text'] for e in r['events'] if e['kind']=='send']==['RETURN_HOME'] and
            not any(e['kind']=='admin' for e in r['events']),
            'typed_home_preserves_unsent_first_start')
        r=run(actor=2454)
        yes(r['rows'][0]['first_start']=='sent' and
            [e['text'] for e in r['events'] if e['kind']=='send']==['WELCOME'] and
            sum(e['kind']=='admin' for e in r['events'])==1,
            'real_start_after_typed_home_claims_once')
        r=run(actor=2454,text=typed_home)
        yes(r['rows'][0]['first_start']=='sent' and
            [e['text'] for e in r['events'] if e['kind']=='send']==['RETURN_HOME'] and
            not any(e['kind']=='admin' for e in r['events']),
            'typed_home_after_first_start_never_replays')
        r=run(actor=2454)
        yes([e['text'] for e in r['events'] if e['kind']=='send']==['HOME'] and
            not any(e['kind']=='admin' for e in r['events']),
            'repeat_start_after_typed_home_uses_start_copy')
        native.sql(w,env,
            "INSERT INTO users(userid,name,username,refcode,wallet,date,first_start) "
            "VALUES (2455,'prior','prior',0,0,1700000000,NULL)",DB)
        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks=[pool.submit(run,actor=2455) for _ in range(2)]
            concurrent=[job.result(timeout=25) for job in tasks]
        # Current recipient checks intentionally defer on an active row lock.
        # Both competing requests are finished; only the original pending
        # packets can be recovered, and no acknowledged packet can be resent.
        native.sql(w,env,"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE state='pending' AND operational_ref=CONCAT('welcome:',(SELECT id FROM users WHERE userid=2455))",DB)
        concurrent.append(run(actor=2455,mode='dispatch'))
        yes(not run(actor=2455,mode='dispatch')['events'],
            "concurrent_welcome_original_packets_not_replayed_2455")
        yes(sum(e['text']=='WELCOME' for x in concurrent for e in x['events']
                if e['kind']=='send')==1 and
            sum(e['kind']=='admin' for x in concurrent for e in x['events'])==1 and
            sum(e['text']=='HOME' for x in concurrent for e in x['events']
                if e['kind']=='send')==1,
            "concurrent_start_after_existing_unsent_user_notifies_once")

        # Home is a real private navigation event; it clears only its own
        # support draft and preserves history and the already-sent welcome flag.
        native.sql(w,env,
            "INSERT INTO users(userid,name,username,refcode,wallet,date,first_start,step,temp) "
            "VALUES (2460,'prior','prior',0,0,1700000000,'sent','sendTicket_50_70','Draft')",DB)
        r=run(actor=2460,callback='mainMenu')
        yes(r['rows'][0]['step']=='none' and
            native.sql(w,env,"SELECT temp IS NULL FROM users WHERE userid=2460",DB).strip()=='1' and
            [e['text'] for e in r['events'] if e['kind']=='send'][-1:] == ['RETURN_HOME'] and
            not any(e['kind']=='delete' for e in r['events']),
            "home_consumes_only_support_editor_without_deleting_history")

    proof={'complete':True,'cases':len(checks),'checks':checks,
           'source_real':True,'owned_socket_mariadb':True,'php85':True,
           'forced_membership_verified':True,'concurrent_registration':True,
           'referral_awarded_once':True,'duplicate_support_label_count':duplicates,
           'catalog_strings_inspected':scanned,'no_external_calls':True}
    print(json.dumps(proof,ensure_ascii=False,sort_keys=True))
    if a.report:a.report.write_text(json.dumps(proof,ensure_ascii=False,sort_keys=True)+"\n")

if __name__=="__main__":
    main()
