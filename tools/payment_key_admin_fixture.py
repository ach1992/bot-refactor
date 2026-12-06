"""Reusable current-schema test fixture; not a standalone historical suite."""
from __future__ import annotations
import json
from database_fixture import sql_command
import database_fixture as fixture
DB=fixture.SIDE[1]
DRIVER=r"""<?php
error_reporting(E_ALL);
set_error_handler(static function($level,$message){
    if ($level===E_DEPRECATED) return true;
    throw new ErrorException($message,0,$level);
});
$_SERVER['SCRIPT_FILENAME']=__FILE__;
$_SERVER['REQUEST_METHOD']='POST';
$root=$argv[1];$socket=$argv[2];$dbname=$argv[3];
$webhook=$argv[4];$menu=$argv[5];$route=$argv[6];
$spec=json_decode($argv[7],true,512,JSON_THROW_ON_ERROR);
$telegramWebhookSecret='ownedSyntheticMerchantToken2026';
$_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN']='ownedSyntheticMerchantToken2026';
$connection=new mysqli('localhost','root','',$dbname,0,$socket);
$connection->set_charset('utf8mb4');
if (($spec['isolation']??'')==='READ-COMMITTED')
    $connection->query('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED');
elseif (($spec['isolation']??'')==='REPEATABLE-READ')
    $connection->query('SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ');
$from_id=(int)($spec['actor']??9002);
$admin=9001;
$chat_id=(int)($spec['chat']??$from_id);
$message_id=(int)($spec['message_id']??77);
$data=(string)($spec['data']??'');
$text=$spec['text']??'';
$userInfo=['isAdmin'=>(int)($spec['cached_admin']??1),
           'step'=>(string)($spec['cached_step']??'none')];
if (!array_key_exists('cached_step',$spec)) {
    $st=$connection->prepare('SELECT step FROM users WHERE userid=? LIMIT 1');
    $st->bind_param('i',$from_id);$st->execute();
    $found=$st->get_result()->fetch_assoc();$st->close();
    $userInfo['step']=(string)($found['step']??'none');
}
$mainValues=['saved_successfuly'=>'SAVED','change_bot_settings_message'=>'SETTINGS'];
$buttonValues=['cancel'=>'Cancel','on'=>'ON','off'=>'OFF','back_button'=>'BACK'];
$cancelKey='CANCEL-KEY';$removeKeyboard='REMOVE-KEY';
$callbackId='test-callback';
$botState=['cartToCartState'=>'on','walletState'=>'on','sellState'=>'on',
    'giftCardState'=>'on','manualUsdtState'=>'on','botState'=>'on',
    'nowPaymentWallet'=>'on','nowPaymentOther'=>'on','nextpay'=>'on','zarinpal'=>'on'];
$kind=$spec['kind']??'callback';
$source=(object)['id'=>$from_id,'is_bot'=>false];
$chat=(object)['id'=>$chat_id,'type'=>'private'];
if ($kind==='callback' || $kind==='menu_callback') {
    $update=(object)['update_id'=>(int)($spec['update_id']??100),
        'callback_query'=>(object)['id'=>'owned-'.(int)($spec['update_id']??100),
            'from'=>$source,
            'message'=>(object)['message_id'=>$message_id,'chat'=>$chat],
            'data'=>$data]];
} else {
    $update=(object)['update_id'=>(int)($spec['update_id']??100),
        'message'=>(object)['message_id'=>$message_id,'from'=>$source,
            'chat'=>$chat,'text'=>$text]];
}
if (($spec['invalid']??null)==='token')
    unset($_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN']);
if (($spec['invalid']??null)==='group') $chat->type='group';
if (($spec['invalid']??null)==='sender') $source->id++;
if (($spec['invalid']??null)==='message') $update->callback_query->message->message_id++;
if (($spec['invalid']??null)==='text' && $kind==='message')
    $update->message->text='synthetic-tampered-text';
$GLOBALS['events']=[];
function sendMessage(...$args) {$GLOBALS['events'][]=['send',(string)($args[0]??''),(string)($args[1]??'')];}
function answerCallbackQuery(...$args) {$GLOBALS['events'][]=['deny',(string)($args[1]??'')];}
function delMessage(...$args) {$GLOBALS['events'][]=['delete'];}
function editText(...$args) {
    $GLOBALS['events'][]=['edit',(string)($args[1]??''),(string)($args[2]??'')];
}
function setUser($step='none') {
    global $connection,$from_id;
    $stmt=$connection->prepare('UPDATE users SET step=? WHERE userid=?');
    $stmt->bind_param('si',$step,$from_id);$stmt->execute();$stmt->close();
}
require $webhook;
require $menu;
require $root.'/src/Admin/InstanceContent.php';
require $root.'/src/Finance/PaymentKeyAdmin.php';
require $root.'/src/Finance/GatewayRuleAdmin.php';
if ($kind==='reward_value') {
    $inviteReward=777777; // Retired private value must never authorize a gift.
    $source=file_get_contents($root.'/bot.php');
    $binding='$inviteReward = achbotInviteReward($connection);';
    if (substr_count($source,$binding)!==1) throw new RuntimeException('managed_reward_binding_missing');
    eval($binding);
    $GLOBALS['events'][]=['reward',$inviteReward];
} elseif ($kind==='menu') {
    $GLOBALS['events'][]=['menu',getGateWaysKeys()];
} elseif ($kind==='menu_callback') {
    require $argv[8];
} else {
    require $route;
}
echo json_encode(['events'=>$GLOBALS['events']],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
"""
def extract(bot:bytes,cfg:bytes):
    start=bot.index(b'function achbotWebhookIngressAuthenticated(): bool')
    stop=bot.index(b'if (!achbotWebhookIngressAuthenticated())',start)
    webhook=b'<?php\n'+bot[start:stop]
    start=cfg.index(b'function getGateWaysKeys(){')
    stop=cfg.index(b'\nfunction ',start+1)
    menu=b'<?php\n'+cfg[start:stop]
    # Rebase only the real runtime dependencies of the extracted menu.
    for before,dependency in [
        (b"require_once __DIR__ . '/src/Finance/ReceiptHelpers.php';",b'/src/Finance/ReceiptHelpers.php'),
        (b"require_once __DIR__.'/src/Finance/FollowupOutbox.php';",b'/src/Finance/FollowupOutbox.php'),
    ]:
        assert menu.count(before)==1
        menu=menu.replace(before,b"require_once $GLOBALS['root'] . '"+dependency+b"';",1)
    if b'// Privileged PAYMENT_KEYS editor:' in bot:
        start=bot.index(b'// Privileged PAYMENT_KEYS editor:')
    else:
        start=bot.index(b"if(preg_match('/^changePaymentKeys(")
    stop=bot.index(b"require __DIR__ . '/src/Agent/Discounts.php';",start)
    route=b'<?php\n'+bot[start:stop]
    a=bot.index(b'if(($data=="gateWays_Channels"')
    b=bot.index(b'// Unified policy editor is the sole access/requirement writer.',a)
    gateway_menu_route=b'<?php\n'+bot[a:b]
    return webhook,menu,route,gateway_menu_route
def sql(w,e,q):
    return sql_command(w,e,q,DB).strip()
def setup(w,e):
    fixture.init(w,e,'http://127.0.0.1:9',databases=(DB,))
    assert set(sql(w,e,'SHOW TABLES').splitlines())==fixture.current_schema_tables()
    flags={k:'on' for k in ('nowPaymentOther','nowPaymentWallet','walletState',
          'cartToCartState','giftCardState','manualUsdtState','sellState',
          'botState','nextpay','zarinpal')}
    flags.update({'rewardChannel':'','lockChannel':'','supportID':''})
    raw=json.dumps(flags).replace("'","''")
    sql(w,e,"INSERT INTO setting(type,value) VALUES ('BOT_STATES','"+raw+"')")
    sql(w,e,'DELETE FROM users WHERE userid IN (9001,9002,9003)')
    sql(w,e,"INSERT INTO users(userid,name,username,refcode,date,isAdmin) VALUES "
        "(9001,'Primary','first','0','1700000000',1),"
        "(9002,'Delegate','second','0','1700000000',1),"
        "(9003,'Delegate2','third','0','1700000000',1)")
    sql(w,e,"INSERT INTO setting(type,value) VALUES ('PAYMENT_KEYS','{}')")

    # Deliberately privileged delegated editors, not untyped legacy Operators.
    sql(w,e,"INSERT INTO setting(type,value) VALUES "
        "('ADMIN_ROLE_9002','manager'),('ADMIN_ROLE_9003','manager')")
def store(w,e,doc):
    raw=json.dumps(doc,ensure_ascii=False,separators=(',',':')).replace("'","''")
    sql(w,e,"DELETE FROM setting WHERE type='PAYMENT_KEYS'; "
        "INSERT INTO setting(type,value) VALUES ('PAYMENT_KEYS','"+raw+"')")
def state(w,e):
    raw=sql(w,e,"SELECT value FROM setting WHERE type='PAYMENT_KEYS'")
    return json.loads(raw) if raw else {}
def step(w,e,actor=9002):
    return sql(w,e,f'SELECT step FROM users WHERE userid={actor}')
def marker(w,e):
    raw=sql(w,e,"SELECT value FROM setting WHERE type='ACHBOT_ADMIN_PAYMENT_KEYS_SOURCE'")
    return json.loads(raw) if raw else None
