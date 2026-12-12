"""Reusable current-schema test fixture; not a standalone historical suite."""
from __future__ import annotations
import json
import re
import shutil
import subprocess
from pathlib import Path
import database_fixture as native
ROOT = Path(__file__).resolve().parents[1]
DB = native.DBS[1]
OLD_EXPIRY = 1800000100
SECRET = "fixture-direct-gift-token-NotReal_2026"
PHP = r'''<?php
if (PHP_SAPI !== 'cli') exit(3);
error_reporting(E_ALL & ~E_DEPRECATED);
set_error_handler(static function($n,$m) {throw new ErrorException($m,0,$n);});
$spec=json_decode($argv[1],true,512,JSON_THROW_ON_ERROR);
$GLOBALS['spec']=$spec;
$GLOBALS['plan_mutations']=[];
class DirectGiftMysqli extends mysqli {
    private function recordPlanMutation(string $sql): void {
        if (preg_match('/^\s*(?:DELETE\s+FROM|UPDATE|INSERT\s+INTO|REPLACE\s+INTO)\s+\x60?server_plans\x60?(?:\s|$)/i',$sql))
            $GLOBALS['plan_mutations'][]=$sql;
    }
    public function prepare(string $query): mysqli_stmt|false {
        $this->recordPlanMutation($query);
        return parent::prepare($query);
    }
    public function query(string $query,int $result_mode=MYSQLI_STORE_RESULT): mysqli_result|bool {
        $this->recordPlanMutation($query);
        return parent::query($query,$result_mode);
    }
    private function fixtureGate(string $announce,string $release): void {
        file_put_contents($GLOBALS['spec'][$announce],'ready');
        $deadline=microtime(true)+25;
        while (!file_exists($GLOBALS['spec'][$release])) {
            if (microtime(true)>$deadline)
                throw new RuntimeException('synthetic_gate_timeout_'.$announce);
            usleep(10000);
        }
    }
    public function begin_transaction(int $flags=0,?string $name=null): bool {
        $begun=parent::begin_transaction($flags,$name);
        if ($begun && ($GLOBALS['spec']['mode']??'')==='probe_second_started')
            file_put_contents($GLOBALS['spec']['second_begin'],'ready');
        return $begun;
    }
    public function commit(int $flags=0,?string $name=null): bool {
        $pausing=($GLOBALS['spec']['mode']??'')==='pause_claim_commit' &&
            !($GLOBALS['paused_claim']??false);
        if ($pausing) {
            $rows=$this->query("SELECT id FROM setting WHERE type LIKE 'ACHBOT_DIRECT_GIFT_SOURCE_%' LIMIT 1");
            $pausing=$rows && $rows->num_rows===1;
            if ($pausing) {
                $GLOBALS['paused_claim']=true;
                $this->fixtureGate('pause_ready','release_commit');
            }
        }
        $done=parent::commit($flags,$name);
        if ($done && $pausing)
            $this->fixtureGate('post_commit_ready','release_effect');
        if ($done && in_array(($GLOBALS['spec']['mode']??''),
            ['moderation_commit_unknown','manual_commit_unknown','exempt_commit_unknown'],true))
            throw new RuntimeException('synthetic_lost_moderation_or_manual_ack');
        if ($done && ($GLOBALS['spec']['mode']??'')==='cancel_commit_unknown')
            throw new RuntimeException('synthetic_cancel_commit_ack_lost');
        if ($done && ($GLOBALS['spec']['mode']??'')==='commit_unknown' &&
            !($GLOBALS['did_unknown']??false)) {
            $rows=$this->query("SELECT id FROM setting WHERE type LIKE 'ACHBOT_DIRECT_GIFT_SOURCE_%' LIMIT 1");
            if ($rows && $rows->num_rows===1) {
                $GLOBALS['did_unknown']=true;
                throw new RuntimeException('synthetic_claim_commit_ack_lost');
            }
        }
        return $done;
    }
}
$connection=new DirectGiftMysqli('localhost','root','',
    getenv('ACHBOT_DIRECT_DB'),0,getenv('ACHBOT_DIRECT_SOCKET'));
$connection->set_charset('utf8mb4');
$_SERVER['REQUEST_METHOD']=($spec['bad_method']??false)?'GET':'POST';
$username='fixture';$first_name='Fixture';
$admin=9001;
$kind=(string)($spec['kind']??'message');
$actor=(int)($spec['actor']??9001);
$wireActor=(int)($spec['wire_actor']??$actor);
$wireChat=(int)($spec['wire_chat']??$wireActor);
$messageId=(int)($spec['message_id']??52);
$updateId=(int)($spec['update_id']??502);
$input=(string)($spec['text']??'');
$wireType=(string)($spec['chat_type']??'private');
$sender=(object)['id'=>$wireActor,'is_bot'=>($spec['is_bot']??false),
                 'first_name'=>'Synthetic','username'=>'fixture'];
$chat=(object)['id'=>$wireChat,'type'=>$wireType];
$msg=(object)['from'=>$sender,'chat'=>$chat,'message_id'=>$messageId,
             'text'=>$kind==='callback'?(string)($spec['callback_bot_text']??'Synthetic old bot text'):$input];
$update=(object)['update_id'=>$updateId];
if ($kind==='callback') {
    $msg->reply_markup=(object)['inline_keyboard'=>[]];
    $update->callback_query=(object)[
        'id'=>'fixture','data'=>$input,'from'=>$sender,'message'=>$msg
    ];
} elseif ($kind==='message') $update->message=$msg;
elseif ($kind==='mixed') {
    $msg->reply_markup=(object)['inline_keyboard'=>[]];
    $update->message=$msg;
    $update->callback_query=(object)['id'=>'fixture','data'=>$input,
                                     'from'=>$sender,'message'=>$msg];
} else throw new RuntimeException('fixture_invalid_kind');
require_once __DIR__.'/baseInfo.php';
$from_id=$actor;$chat_id=$wireChat;$message_id=$messageId;
$data=null;$text=null;
require __DIR__.'/src/Telegram/UpdateBindings.php';
if (isset($spec['bound_actor'])) $from_id=(int)$spec['bound_actor'];
if (isset($spec['bound_text'])) $text=$spec['bound_text'];
if (!($spec['missing_header']??false)) {
    $_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN']=
        ($spec['bad_header']??false)?'bad-secret':$telegramWebhookSecret;
}
$stmt=$connection->prepare('SELECT id,userid,isAdmin,is_agent,step,temp FROM users WHERE userid=?');
$stmt->bind_param('i',$from_id);$stmt->execute();
$userInfo=$stmt->get_result()->fetch_assoc()?:['step'=>'none','isAdmin'=>0];
$stmt->close();
if (isset($spec['stale_step']))$userInfo['step']=$spec['stale_step'];
if (isset($spec['cached_admin']))$userInfo['isAdmin']=$spec['cached_admin'];
if (in_array(($spec['mode']??''),['pause_before_route','stale_legacy_set_user'],true)) {
    // A has read the same cached userInfo that config.php populates.
    file_put_contents($spec['cached_ready'],'ready');
    $deadline=microtime(true)+25;
    while (!file_exists($spec['release_route'])) {
        if (microtime(true)>$deadline)
            throw new RuntimeException('synthetic_cached_route_gate_timeout');
        usleep(10000);
    }
}
$buttonValues=['cancel'=>'CANCEL','back_to_main'=>'BACK'];$mainValues=['reached_main_menu'=>'MAIN','waiting_message'=>'WAIT','start_message'=>'WELCOME','banned'=>'BANNED'];
$botState=['sellState'=>'on'];
$removeKeyboard='REMOVE';$cancelKey='CANCEL';
$GLOBALS['events']=[];
$GLOBALS['fixture_printed']=false;
register_shutdown_function(static function() {
    if (!$GLOBALS['fixture_printed'])
        echo json_encode(['events'=>$GLOBALS['events'],'plan_mutations'=>$GLOBALS['plan_mutations'],'customer_notices'=>$GLOBALS['customer_notices']??[]],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
});
function bot($method,$args=[]) {
    if ($method==='editMessageReplyMarkup') $GLOBALS['events'][]='MOD_NOTICE';
    return (object)['ok'=>true];
}
function getUserInfoKeys($id) { return 'FIXTURE_MODERATION_KEYS'; }
function alert($msg=null,$show=false) { $GLOBALS['events'][]='ALERT:'.(string)$msg; }
function editKeys(...$args) { $GLOBALS['events'][]='EDIT_KEYS'; }
function delMessage(...$args) { $GLOBALS['events'][]='DELETE_MESSAGE'; }
function getAdminKeys() { return 'ADMIN_KEYS'; }
function editText($mid,$body,$keys=null) {
    $GLOBALS['events'][]='EDIT_TEXT:'.(string)$body;
    return (object)['ok'=>true];
}
function sendMessage($body=null,$key=null,$parseMode=null,$recipient=null) {
    $GLOBALS['events'][]=(string)$body;
    $GLOBALS['customer_notices'][]=['recipient'=>$recipient,'text'=>(string)$body,'parse_mode'=>$parseMode];
    if (($GLOBALS['spec']['mode']??'')==='notice_fail' &&
        str_contains((string)$body,'✅'))
        throw new RuntimeException('synthetic_notification_lost');
    return isset($GLOBALS['achbotTelegramDiagnosticContext']['followup_id'])?fixtureMessageAck($recipient):(object)['ok'=>true];
}
function getMainKeys(){return 'MAIN_KEYS';}
function editMarzbanConfig($sid,$change,?array $target=null): object {
    $mode=(string)($GLOBALS['spec']['mode']??'verified');
    file_put_contents(getenv('ACHBOT_DIRECT_LOG'),
        json_encode(['sid'=>$sid,'change'=>$change,
            'target'=>$target['panel_url']??null],JSON_THROW_ON_ERROR)."\n",
        FILE_APPEND|LOCK_EX);
    if ($mode==='slow_provider') usleep(350000);
    if ($mode==='provider_throw') throw new RuntimeException('synthetic_lost_provider_ack');
    if ($mode==='sql_drift') {
        $GLOBALS['connection']->query('UPDATE orders_list SET expire_date=1800000101 WHERE id=91');
    }
    if ($mode==='config_drift') {
        $GLOBALS['connection']->query("UPDATE server_config SET panel_url='http://127.0.0.1:10' WHERE id=2");
    }
    if ($mode==='provider_false')
        return (object)['success'=>false,'uncertain'=>false,'msg'=>'synthetic_refused'];
    if ($mode==='provider_unknown')
        return (object)['success'=>false,'uncertain'=>true,'msg'=>'synthetic_unknown'];
    if ($mode==='provider_unverified')
        return (object)['success'=>true,'verified'=>false,'uncertain'=>true];
    if ($mode==='provider_ambiguous_success')
        return (object)['success'=>true,'verified'=>true,'uncertain'=>true,
            'applied_expire'=>1802000100,'applied_bytes'=>4294967296];
    if ($mode==='provider_bad_expiry')
        return (object)['success'=>true,'verified'=>true,
            'applied_expire'=>2147483648,'applied_bytes'=>4294967296];
    if ($mode==='provider_bad_bytes')
        return (object)['success'=>true,'verified'=>true,
            'applied_expire'=>1802000100,'applied_bytes'=>-1];
    $expire=isset($change['plus_day']) ? 1802000100 : 1800000100;
    $before=match($mode) {
        'provider_null_before'=>null,'provider_string_before'=>'1800000100',
        'provider_negative_before'=>-1,'provider_float_before'=>1800000100.5,
        'provider_overflow_before'=>2147483648,'provider_unchanged_before'=>1802000100,
        'provider_decreased_after'=>1802000101,default=>1800000100
    };
    $result=(object)['success'=>true,'verified'=>true,'uncertain'=>false,
        'before_expire'=>$before,'applied_expire'=>$expire,'applied_bytes'=>4294967296];
    if ($mode==='provider_missing_before') unset($result->before_expire);
    return $result;
}
require_once __DIR__.'/src/Purchase/Core.php';
require_once __DIR__.'/src/Telegram/Conversation.php';
require __DIR__.'/ingress-source.php';
// The same source functions defined by the actual config.php are available
// to every legacy administrative route in the real bot.
require __DIR__.'/moderation-route.php';
if (!achbotWebhookIngressAuthenticated()) {
    http_response_code(403);
} elseif (($spec['route']??'gift')==='moderation') {
    handleToggleCallbacks($data,$chat_id,$message_id);
} elseif (($spec['route']??'gift')==='legacy_ban_start' ||
          ($spec['route']??'gift')==='legacy_unban_start') {
    require __DIR__.'/legacy-ban-start.php';
} elseif (($spec['route']??'gift')==='exemption') {
    require __DIR__.'/exemption-route.php';
    achbotHandleChannelExemption($data,$text,$userInfo);
} elseif (($spec['route']??'gift')==='main_menu') {
    require __DIR__.'/legacy-set-user.php';
    require __DIR__.'/main-menu.php';
} elseif (($spec['route']??'gift')==='legacy_unban') {
    require __DIR__.'/legacy-set-user.php';
    require __DIR__.'/legacy-unban.php';
} elseif (($spec['route']??'gift')==='manual') {
    require __DIR__.'/src/Subscription/manual-route.php';
} elseif (($spec['route']??'gift')==='legacy_ban') {
    require __DIR__.'/legacy-set-user.php';
    require __DIR__.'/legacy-ban.php';
} elseif (($spec['route']??'gift')==='legacy_receipt_ban') {
    require __DIR__.'/legacy-receipt-ban.php';
} elseif (($spec['route']??'gift')==='broadcast') {
    require_once __DIR__.'/src/Broadcast/Storage.php';
    achbotBroadcastMarkBlocked($connection,(int)($spec['target']??9001));
} else {
    require __DIR__.'/legacy-set-user.php';
    if (($spec['mode']??'')==='stale_legacy_set_user')
        setUser('obsoleteLegacyStep');
    require __DIR__.'/gift-route.php';
}
$GLOBALS['fixture_printed']=true;
echo json_encode(['events'=>$GLOBALS['events'],'plan_mutations'=>$GLOBALS['plan_mutations'],'customer_notices'=>$GLOBALS['customer_notices']??[]],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
'''
from operational_report_fixture import with_message_ack
PHP=with_message_ack(PHP)
def ensure(ok: bool, why: str) -> None:
    if not ok:
        raise RuntimeError(why)
def q(work: Path, env: dict, query: str) -> str:
    return native.sql(work, env, query, DB).strip()
def setup(work: Path, env: dict) -> Path:
    native.seed(work, env, 'http://127.0.0.1:9', databases=(DB,))
    stage=work/'owned-direct-gift'
    # Use the complete actual common-bootstrap dependency tree in this owned
    # fixture; route extraction, authority/effect spies and RED checks stay exact.
    shutil.copytree(ROOT/'src',stage/'src')
    shutil.copytree(ROOT/'messages',stage/'messages')
    bot=(ROOT/'botRuntime.php').read_text()
    begin=bot.index('// ACHBOT_DIRECT_GIFT_ROUTE_BEGIN')
    end=bot.index('// ACHBOT_DIRECT_GIFT_ROUTE_END',begin)+len('// ACHBOT_DIRECT_GIFT_ROUTE_END')
    route=bot[begin:end]
    ensure('achbotDirectGiftClaim(' in route and
           'achbotApplyServiceEdit(' in route and
           'editMarzbanConfig(' not in route and
           'achbotDirectGiftComplete(' in route,
           'Current bot.php no longer uses strictly guarded direct-gift source')
    # Execute the *actual* final global CANCEL fallback after the protected
    # route; otherwise an obsolete config.php userInfo snapshot can bypass it.
    legacy_start=bot.rfind("if ($text===\\achbotMessage('legacy_buttons.cancel') &&")
    ensure(legacy_start>end,
           'Actual final legacy CANCEL fallback unavailable or unexpected')
    legacy_end=bot.index('\n?>',legacy_start)
    fallback=bot[legacy_start:legacy_end]
    ensure(fallback.count('Conversation\\transitionEditor(')==1 and
           fallback.index('Conversation\\transitionEditor(') <
               fallback.index("Conversation\\removeReplyKeyboard("),
           'Actual final CANCEL no longer guards persisted actor/step before feedback')
    ensure(re.search(r'\bDELETE\s+FROM\s+\x60?server_plans\x60?(?:\s|$)',
                     fallback,re.I) is None,
           'Global CANCEL must not delete another administrator\'s inactive plans')
    config=(ROOT/'config.php').read_text()
    set_start=config.index("function setUser($value = 'none', $field = 'step'){")
    set_end=config.index('function sumerize(',set_start)
    (stage/'legacy-set-user.php').write_text('<?php\n'+config[set_start:set_end])
    ingress=(ROOT/'bot.php').read_text()
    guard_start=ingress.index('// ACHBOT_WEBHOOK_INGRESS_BEGIN')
    guard_end=ingress.index('if (!achbotWebhookIngressAuthenticated())',guard_start)
    admission=ingress.index('Gate::enter(__DIR__)',guard_end)
    dispatch=ingress.index("require __DIR__.'/botRuntime.php';",admission)
    # The secret is verified in bot.php. The included config now owns
    # actual socket-peer validation *before* DB bootstrap or request
    # binding; the endpoint tests exercise this path on real HTTP.
    verified=bot.index("define('ACHBOT_VERIFIED_WEBHOOK_ENTRYPOINT', true);")
    config_include=bot.index("require_once 'config.php';")
    peer_guard=config.index("if (defined('ACHBOT_VERIFIED_WEBHOOK_ENTRYPOINT')) check();")
    ensure(guard_start<guard_end<admission<dispatch and
           "return;" in ingress[guard_end:admission] and
           "return;" in ingress[admission:dispatch] and
           verified<config_include<bot.index('if (handleToggleCallbacks(') and
           config.index('Transport\\endpointSettings();')<peer_guard<
               config.index('new mysqli(')<config.index('$update = defined(') and
           'handleToggleCallbacks($data, $chat_id, $message_id);' not in config,
           'Moderation can run before HTTP provenance/IP checks')
    (stage/'ingress-source.php').write_text('<?php\n'+ingress[guard_start:guard_end])
    (stage/'baseInfo.php').write_text("<?php\n$telegramWebhookSecret='"+SECRET+"';\n")
    moderation_start=config.index('function handleToggleCallbacks(')
    moderation_end=config.index('\n//---',moderation_start)
    (stage/'moderation-route.php').write_text(
        '<?php\n'+config[moderation_start:moderation_end])
    exemption_start=config.index('function achbotHandleChannelExemption(')
    # The membership binding is explicitly guarded against Cron/anonymous
    # callbacks now. Search the actual section by its stable role boundary,
    # retaining both negative controls against pre-ingress state mutations.
    membership_start=re.search(r"(?m)^\$channelLock\s*=\s*\$botState\['lockChannel'\][^;]*;",config)
    ensure(membership_start is not None,'Current membership binding missing')
    membership_section=config[membership_start.start():
                              config.index('// تابع مشترک ساخت درخواست پرداخت')]
    ensure(exemption_start<moderation_start and
           'if ($data == "addExemptUser")' not in membership_section and
           'if ($userInfo[\'step\'] == "awaitingExemptUserID")' not in membership_section and
           "defined('ACHBOT_VERIFIED_WEBHOOK_ENTRYPOINT')" in membership_section and
           "bot('getChatMember'" in membership_section,
           'Exemption still mutates during config.php bootstrap')
    ensure(config_include<bot.index('if (achbotHandleChannelExemption('),
           'Exemption route precedes the guarded config include')
    (stage/'exemption-route.php').write_text(
        '<?php\n'+config[exemption_start:moderation_start])
    menu_start=bot.index("$paymentHomeMatch=[];")
    menu_end=bot.index("if ((require __DIR__.'/src/Finance/Routes/ManualCheckout.php')",menu_start)
    (stage/'main-menu.php').write_text('<?php\n'+bot[menu_start:menu_end])
    manual=(ROOT/'src/Subscription/ManualAccounts.php').read_text()
    manual_start=manual.index('function achbotManualAccountConsumeSelection(')
    manual_end=manual.index("if (preg_match('/^addToOrders",manual_start)
    (stage/'src/Subscription/manual-route.php').write_text(
        '<?php\n'+manual[manual_start:manual_end])
    legacy_ban=(ROOT/'src/Admin/Bans.php').read_text()
    ban_start=legacy_ban.index("if (($userInfo['step']??null)==='banUser'")
    start_begin=legacy_ban.index('if ($data === "banUser")')
    (stage/'legacy-ban-start.php').write_text(
        '<?php\n'+legacy_ban[start_begin:ban_start])
    (stage/'legacy-ban.php').write_text('<?php\n'+legacy_ban[ban_start:])
    unban=(ROOT/'src/Admin/Unban.php').read_text()
    unban_start=unban.index("if (($userInfo['step']??null)==='unbanUser'")
    (stage/'legacy-unban.php').write_text('<?php\n'+unban[unban_start:])
    receipt=(ROOT/'src/Finance/Routes/ManualReceipts.php').read_text()
    receipt_start=receipt.index("if (is_string($data) &&")
    receipt_end=receipt.index('// END Decline Cart To Cart by ACh',receipt_start)
    (stage/'legacy-receipt-ban.php').write_text(
        '<?php\n'+receipt[receipt_start:receipt_end])
    (stage/'gift-route.php').write_text('<?php\n'+route+'\n'+fallback+'\n')
    (stage/'driver.php').write_text(PHP)
    return stage
def reset(work: Path, env: dict) -> None:
    q(work,env,"DELETE FROM setting WHERE type LIKE 'ACHBOT_DIRECT_GIFT_%'")
    q(work,env,"DELETE FROM setting WHERE type LIKE 'ACHBOT_ADMIN_MOD_SOURCE_%'")
    q(work,env,"DELETE FROM setting WHERE type LIKE 'ACHBOT_ADMIN_TARGET_MOD_%'")
    q(work,env,"DELETE FROM setting WHERE type LIKE 'ACHBOT_EXEMPT_SOURCE_%'")
    q(work,env,"DELETE FROM setting WHERE type='EXEMPTED_USERS'")
    q(work,env,"DELETE FROM orders_list WHERE id=92")
    q(work,env,"UPDATE users SET is_agent=0,temp=NULL WHERE userid IN (9001,9002,1001)")
    q(work,env,"DELETE FROM server_plans WHERE id=987")
    q(work,env,"UPDATE users SET step='none',isAdmin=CASE WHEN userid=9002 THEN 1 ELSE 0 END "
      "WHERE userid IN (9001,9002,1001)")
    q(work,env,"UPDATE orders_list SET server_id=2,remark='fixture-user',"
      "status=1,expire_date=1800000100 WHERE id=91")
    q(work,env,"INSERT INTO server_info (id,title,ucount,remark,flag,active,state) "
      "VALUES(2,'Fixture',5,'fixture','','1',1) "
      "ON DUPLICATE KEY UPDATE title='Fixture',active=1,state=1")
    q(work,env,"UPDATE server_config SET panel_url='http://127.0.0.1:9',"
      "username='fixture-admin',password='fixture-password',type='marzban' WHERE id=2")
def call(work: Path, env: dict, stage: Path, **spec) -> dict:
    log=stage/'effects.jsonl'
    proc=subprocess.run(
        ['php','-n','-d','extension=mysqlnd','-d','extension=mysqli',
         '-d','display_errors=1',
         '-d','disable_functions=curl_exec,curl_init,exec,shell_exec,system,passthru,popen,proc_open,mail',
         '-d','allow_url_fopen=0',
         '-d','open_basedir='+str(stage)+':'+str(work),
         str(stage/'driver.php'),json.dumps(spec)],
        cwd=stage,env={**env,'ACHBOT_DIRECT_DB':DB,
            'ACHBOT_DIRECT_SOCKET':str(work/'mysql.sock'),
            'ACHBOT_DIRECT_LOG':str(log)},
        capture_output=True,text=True,timeout=38)
    ensure(proc.returncode==0,
        f'Actual PHP source route exception: rc={proc.returncode} stdout={proc.stdout[-500:]} stderr={proc.stderr[-1200:]} mode={spec}')
    # The PHP route deliberately emits narrowly scoped internal diagnostic
    # strings on expected negative cases. It must not leak private values.
    ensure('fixture-password' not in proc.stderr and SECRET not in proc.stderr,
           'Source execution emitted private diagnostic material')
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise RuntimeError(f'Malformed actual PHP route response: {proc.stdout[-700:]} {proc.stderr[-700:]}') from e
def rows(work: Path, env: dict, name: str) -> list[dict]:
    raw=q(work,env,"SELECT value FROM setting WHERE type LIKE 'ACHBOT_DIRECT_GIFT_"+name+"_%' ORDER BY id")
    return [json.loads(line) for line in raw.splitlines() if line]
def begin(work: Path, env: dict, stage: Path, *, actor: int=9001,
          update_id: int=500) -> None:
    r=call(work,env,stage,kind='callback',actor=actor,
           update_id=update_id,message_id=50,text='giftToUser2')
    ensure(any('نام کاربری' in m for m in r['events']),
           'Fresh authenticated callback failed to arm direct gift')
