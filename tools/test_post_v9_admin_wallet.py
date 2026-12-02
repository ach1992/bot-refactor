#!/usr/bin/env python3
"""Source-only native admin-wallet journal tests on disposable, socket-only MariaDB.

Executes the actual current post-V9 PHP route; fake Telegram functions and
local PHP/MariaDB worker processes only. No live account, payment, or provider.
"""
from __future__ import annotations
from catalog_fixture import message as catalog_message
import argparse
import json
import subprocess
import time
from pathlib import Path

import database_fixture as owned
import database_fixture as native

ROOT = Path(__file__).resolve().parents[1]
DB = "achbot_v4_new"

PHP = r"""<?php
if (PHP_SAPI!=='cli' || !extension_loaded('mysqli')) exit(3);
error_reporting(E_ALL & ~E_DEPRECATED);
set_error_handler(function($n,$m){ throw new ErrorException($m,0,$n); });
$_SERVER['SCRIPT_FILENAME']='owned-wallet-driver.php';
$root=$argv[1];
$spec=json_decode($argv[4],true,512,JSON_THROW_ON_ERROR);
$connection=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$connection->set_charset('utf8mb4');
if (!empty($spec['mysqli_report_off'])) {
    mysqli_report(MYSQLI_REPORT_OFF);
    set_error_handler(function($n,$m){return true;});
}
$admin=9001;$telegramWebhookSecret='fixture-admin-wallet-report-secret-2026';
$actor=(int)($spec['actor']??9001);
$wireType=(string)($spec['update_kind']??(
    !empty($spec['data'])?'callback':'message'));
$wireActor=(int)($spec['wire_actor']??$actor);
$wireChat=(int)($spec['wire_chat']??$actor);
$wireChatType=(string)($spec['wire_chat_type']??'private');
$wireMessageId=(int)($spec['wire_message_id']??($spec['message_id']??91));
$wireUpdateId=(int)($spec['wire_update_id']??($spec['update_id']??701));
$wireText=(string)($spec['wire_text']??($spec['text']??''));
$sender=(object)['id'=>$wireActor,'is_bot'=>false,
    'username'=>'fixture_admin','first_name'=>'Fixture'];
$chat=(object)['id'=>$wireChat,'type'=>$wireChatType];
$message=(object)['from'=>$sender,'chat'=>$chat,
    'message_id'=>$wireMessageId];
$update=(object)['update_id'=>$wireUpdateId];
if ($wireType==='message') {
    $message->text=$wireText;
    $update->message=$message;
} elseif ($wireType==='service') {
    $message->new_chat_members=[$sender];
    $update->message=$message;
} elseif ($wireType==='callback' || $wireType==='mixed') {
    $message->text=$wireText!==''?$wireText:'Old synthetic bot menu';
    $message->reply_markup=(object)['inline_keyboard'=>[]];
    $update->callback_query=(object)[
        'id'=>'fixture-callback-id',
        'data'=>(string)($spec['data']??'managePanel'),
        'from'=>$sender,
        'message'=>$message
    ];
    if ($wireType==='mixed') {
        $update->message=(object)['from'=>$sender,'chat'=>$chat,
            'message_id'=>$wireMessageId,'text'=>'unexpected second message'];
    }
} elseif ($wireType==='edited_message') {
    $message->text=$wireText;
    $update->edited_message=$message;
} elseif ($wireType==='channel_post') {
    $message->text=$wireText;
    $update->channel_post=$message;
} else {
    throw new RuntimeException('Unknown test update type');
}
// Use the REAL binding implementation; callback binds $text to the OLD
// bot message, which must never satisfy a new financial reason.
$from_id=$actor;
$chat_id=$actor;
$message_id=$wireMessageId;
$data='';
$text=null;
require $root.'/src/Telegram/UpdateBindings.php';
if (array_key_exists('bound_actor_override',$spec)) {
    $from_id=(int)$spec['bound_actor_override'];
}
if (array_key_exists('bound_chat_override',$spec)) {
    $chat_id=(int)$spec['bound_chat_override'];
}
if (array_key_exists('bound_message_override',$spec)) {
    $message_id=(int)$spec['bound_message_override'];
}
if (array_key_exists('bound_text_override',$spec)) {
    $text=$spec['bound_text_override'];
}
$events=[];
$stmt=$connection->prepare('SELECT * FROM users WHERE userid=?');
$stmt->bind_param('i',$from_id);
$stmt->execute();
$userInfo=$stmt->get_result()->fetch_assoc() ?: ['step'=>'none','isAdmin'=>0];
$stmt->close();
if (!empty($spec['cached_admin_override'])) {
    $userInfo['isAdmin']=1;
}
// Runtime labels are resolved by the real two-file source catalog; no
// synthetic translation arrays can make this fixture pass incorrectly.
$botState=['rewardChannel'=>'@fixture_report','instanceMessages'=>[
    'reached_main_menu'=>['format'=>'html','text'=>'main']]];
$cancelKey='cancel';
$removeKeyboard='remove';
function sendMessage(...$args) {
    $GLOBALS['events'][]=['kind'=>'sendMessage','args'=>$args];
    if (($GLOBALS['spec']['cleanup_failure']??false) && ($args[1]??null)==='{"remove_keyboard":true}')
        throw new RuntimeException('owned_cleanup_failure');
    if ($GLOBALS['spec']['notification_failure']??false) return null;
    return isset($GLOBALS['achbotTelegramDiagnosticContext']['followup_id'])?fixtureMessageAck($args[3]):(object)['ok'=>true];
}
function delMessage(...$args) {$GLOBALS['events'][]=['kind'=>'delMessage'];}
function getMainKeys() {return 'main-keys';}
function getAdminKeys() {return 'admin-keys';}
function editText(...$args) {
    $GLOBALS['events'][]=['kind'=>'editText','args'=>$args];
    return (object)['ok'=>true];
}
require_once $root.'/src/Telegram/Conversation.php';
function setUser($step='none') {
    $closed=\AchBot\Telegram\Conversation\transitionEditor(
        $GLOBALS['connection'],(int)$GLOBALS['from_id'],$GLOBALS['userInfo'],$step,update:$GLOBALS['update']);
    if ($closed===null) return false;
    $GLOBALS['events'][]=['kind'=>'setUser','step'=>$step];
    return true;
}
if (!empty($spec['barrier'])) {
    $barrier=(string)$spec['barrier'];
    file_put_contents($barrier.'.'.$update->update_id,'ready');
    $end=microtime(true)+8;
    while (!file_exists($barrier.'.go')) {
        if (microtime(true)>$end) throw new RuntimeException('barrier_expired');
        usleep(10000);
    }
}
if (isset($spec['report_id'])) {
    require_once $root.'/src/Finance/FollowupOutbox.php';
    $status=achbotFollowupDispatchOne($connection,(int)$spec['report_id']);
    echo json_encode(['events'=>$events,'status'=>$status],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
    exit;
}
require $root.'/src/Finance/Routes/AdminWallet.php';
// Execute the EXACT existing managePanel handler extracted from the real
// bot.php source. The binding + finance module run before this handler,
// matching their actual order in bot.php. Do not recreate a test-only
// approximation of the cancellation behavior.
if (!empty($spec['run_real_manage_panel_route'])) {
    $botSource=file_get_contents($root.'/bot.php');
    $marker='if($data == "managePanel"';
    $following="if(\$data == 'reciveApplications')";
    if (substr_count($botSource,$marker)!==1 ||
        substr_count($botSource,$following)!==1 ||
        strpos($botSource,"src/Finance/Routes/AdminWallet.php") >=
            strpos($botSource,$marker)) {
        throw new RuntimeException('Real managePanel handler shape changed');
    }
    $begin=strpos($botSource,$marker);
    $end=strpos($botSource,$following,$begin);
    if ($end===false || $end<=$begin) {
        throw new RuntimeException('Real managePanel route missing');
    }
    eval(substr($botSource,$begin,$end-$begin));
}
echo json_encode(['events'=>$events],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
"""

from operational_report_fixture import with_message_ack
PHP=with_message_ack(PHP)

def sql(work, env, query):
    return native.sql(work, env, query, DB).strip()

def balance(work, env, who=1001):
    return int(sql(work,env,f"SELECT wallet FROM users WHERE userid={who}"))

def step(work, env, who=9001):
    return sql(work,env,f"SELECT step FROM users WHERE userid={who}")

def nledger(work, env):
    return int(sql(work,env,"SELECT COUNT(*) FROM wallet_adjustments"))

def journal(work, env, update_id):
    return sql(work,env,"SELECT CONCAT(actor_userid,':',target_userid,':',"
        "adjustment_type,':',amount_toman,':',before_balance,':',after_balance) "
        "FROM wallet_adjustments WHERE telegram_update_id="+str(update_id))

def setstep(work,env,act,expected):
    safe=expected.replace("'","''")
    sql(work,env,f"UPDATE users SET step='{safe}' WHERE userid={act}")

def cmd(work, spec):
    return ['php','-n','-d','extension=mysqlnd','-d','extension=mysqli','-d','extension=mbstring',
        '-d','allow_url_fopen=0','-d','log_errors=1',
        '-d','disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail',
        str(work/'owned-wallet-driver.php'),str(ROOT),str(work/'mysql.sock'),
        DB,json.dumps(spec)]

def execute(work,env,**spec):
    p=subprocess.run(cmd(work,spec),env=env,cwd=work,capture_output=True,timeout=18)
    if p.returncode or not p.stdout:
        raise RuntimeError(f'wallet PHP failed rc={p.returncode}: {p.stderr[-1000:]!r}')
    try: obj=json.loads(p.stdout)
    except ValueError as ex: raise RuntimeError(repr(p.stdout[-400:])) from ex
    obj['stderr']=p.stderr.decode(errors='replace')
    return obj


def start_worker_with_cached_step(work, env, name, **spec):
    """Pause a real PHP process AFTER loading stale userInfo from MariaDB."""
    barrier = work / name
    spec['barrier'] = str(barrier)
    uid = int(spec.get('wire_update_id', spec.get('update_id', 701)))
    process = subprocess.Popen(cmd(work, spec), env=env, cwd=work,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    ready = Path(str(barrier) + '.' + str(uid))
    until = time.monotonic() + 8
    while not ready.exists():
        if process.poll() is not None:
            out, err = process.communicate(timeout=2)
            raise RuntimeError(
                f'Paused PHP worker exited: {process.returncode}, '
                f'{out[-400:]!r}, {err[-400:]!r}')
        if time.monotonic() > until:
            process.kill()
            process.wait(timeout=3)
            raise RuntimeError('Paused PHP worker timed out awaiting cached snapshot')
        time.sleep(.015)
    return process, barrier


def finish_paused_worker(process, barrier):
    Path(str(barrier) + '.go').write_text('go')
    out, err = process.communicate(timeout=15)
    assert process.returncode == 0, (process.returncode, out[-600:], err[-600:])
    result = json.loads(out)
    result['stderr'] = err.decode(errors='replace')
    return result


def messages(result):
    return [str(e['args'][0]) for e in result['events'] if e['kind']=='sendMessage']

def keyboard_removals(result):
    return [e['args'] for e in result['events']
            if e['kind']=='sendMessage' and e['args'][1:2]==['{"remove_keyboard":true}']]

def move_to_reason(work,env,kind,amount,actor=9001,target=1001,
                   amount_message_id=90,amount_update_id=1):
    setstep(work,env,actor,
        f'achbotWalletReason:{kind}:{target}:{amount}:'
        f'{amount_message_id}:{amount_update_id}')

def assert_state(work,env,expected_wallet,expected_rows):
    assert balance(work,env)==expected_wallet,(balance(work,env),expected_wallet)
    assert nledger(work,env)==expected_rows,(nledger(work,env),expected_rows)
    assert sql(work,env,"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='admin_adjustment'").strip()==str(expected_rows)
    assert sql(work,env,"SELECT COUNT(*) FROM wallet_adjustments a JOIN wallet_entries w "
        "ON w.source_kind='admin_adjustment' AND w.source_ref=a.source_id AND w.leg=a.entry_no "
        "AND w.userid=a.target_userid AND w.actor_userid=a.actor_userid "
        "AND w.balance_before=a.before_balance AND w.balance_after=a.after_balance "
        "AND w.delta_toman=a.after_balance-a.before_balance").strip()==str(expected_rows)


def main():
    a=argparse.ArgumentParser()
    a.add_argument('--run-disposable',action='store_true',required=True)
    a.add_argument('--report',type=Path)
    args=a.parse_args()
    cases=[]
    labels=json.loads(subprocess.check_output(
        ['php','-r',('require "messages/loader.php";echo json_encode(['
          '"send"=>achbotMessage("legacy_messages.send_user_id"),'
          '"increase"=>achbotMessage("legacy_messages.enter_increase_amount")'
          '],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);')],
        cwd=ROOT, text=True))
    with owned.owned_database(databases=(DB,)) as (work,env):
        (work/'owned-wallet-driver.php').write_text(PHP)
        # Deliberate missing-journal negative fixture.
        sql(work,env,"SET FOREIGN_KEY_CHECKS=0; DROP TABLE wallet_adjustments; SET FOREIGN_KEY_CHECKS=1")
        sql(work,env,"SET FOREIGN_KEY_CHECKS=0; DROP TABLE wallet_entries; SET FOREIGN_KEY_CHECKS=1")
        before=balance(work,env)
        out=execute(work,env,data='increaseUserWallet')
        assert step(work,env)=='none' and balance(work,env)==before
        assert any(catalog_message('wallet.admin_wallet.admin_wallet_report_result.message.7f5443f0df').strip() in m for m in messages(out))
        cases.append('missing_005_fails_closed_at_ui')

        move_to_reason(work,env,'credit',300)
        out=execute(work,env,text='reason',update_id=700)
        assert balance(work,env)==before
        assert any('مشخص نیست' in m for m in messages(out))
        cases.append('missing_005_fails_closed_at_commit')

        sql(work,env,owned.current_table_ddl("wallet_adjustments"))
        assert nledger(work,env)==0
        move_to_reason(work,env,'credit',17)
        before=balance(work,env)
        blocked=execute(work,env,text='requires shared ledger',update_id=699)
        assert balance(work,env)==before and nledger(work,env)==0
        assert not any('✅' in m for m in messages(blocked))
        cases.append('missing_024_fails_closed_without_legacy_balance_fallback')
        sql(work,env,owned.current_table_ddl("wallet_entries"))

        # F1 regression uses real UpdateBindings.php, NOT a fabricated
        # $text independent of the Telegram update. Old inline bot text
        # must never be mistaken for a newly submitted financial reason.
        move_to_reason(work,env,'credit',350)
        pending=step(work,env)
        old_inline=execute(work,env,update_kind='callback',data='wizwizch',
            wire_text='Old bot message text',update_id=681)
        assert_state(work,env,50000,0)
        assert step(work,env)==pending
        assert not any('✅' in m for m in messages(old_inline))
        cases.append('f1_old_inline_bot_text_cannot_submit_reason')

        manage_panel=execute(work,env,update_kind='callback',data='managePanel',
            wire_text='Previous administration menu',update_id=682)
        assert_state(work,env,50000,0)
        assert step(work,env)==pending
        assert not any('✅' in m for m in messages(manage_panel))
        cases.append('f1_managepanel_finance_module_never_commits')

        mixed=execute(work,env,update_kind='mixed',data='managePanel',
            wire_text='Bot message not operator intent',update_id=683)
        assert_state(work,env,50000,0)
        assert step(work,env)==pending
        assert not any('✅' in m for m in messages(mixed))
        cases.append('f1_mixed_callback_message_envelope_refused')

        for kind in ('edited_message','channel_post','service'):
            old=execute(work,env,update_kind=kind,
                wire_text='preexisting text',update_id=684)
            assert_state(work,env,50000,0)
            assert step(work,env)==pending
            assert not any('✅' in m for m in messages(old)),kind
        cases.append('f1_edited_service_channel_updates_refused')

        # This module-only callback proof does not execute the main bot
        # menu handler. The ACTUAL managePanel cancellation is tested below;
        # the normal genuine text-message test must still succeed.
        # Native three-stage Telegram flow and durable final transaction.
        setstep(work,env,9001,'none')
        start=execute(work,env,data='increaseUserWallet',update_id=695,message_id=88)
        assert step(work,env)=='increaseUserWallet' and labels['send'] in messages(start)
        choose=execute(work,env,text='1001',update_id=696,message_id=89)
        assert step(work,env)=='increaseWalletUser1001'
        assert labels['increase'] in messages(choose)
        amount=execute(work,env,text='350',update_id=697,message_id=90)
        assert step(work,env)=='achbotWalletReason:credit:1001:350:90:697'
        assert any('دلیل' in m for m in messages(amount))
        final=execute(work,env,text='synthetic operator reason',update_id=701)
        assert_state(work,env,50350,1)
        assert step(work,env)=='none'
        assert journal(work,env,701)=='9001:1001:credit:350:50000:50350'
        assert any('✅' in m for m in messages(final))
        cases.append('credit_full_ui_and_single_atomic_audit')
        targets=sql(work,env,"SELECT GROUP_CONCAT(f.recipient ORDER BY f.recipient) FROM payment_followup_intents f JOIN wallet_entries w ON w.id=f.wallet_entry_id WHERE w.source_kind='admin_adjustment' AND w.source_ref='701'")
        assert targets=="9001,@fixture_report",targets
        cases.append('actual_adjustment_stages_owner_and_channel_report')

        replay=execute(work,env,text='synthetic operator reason',update_id=701)
        assert_state(work,env,50350,1)
        assert not any('✅' in m for m in messages(replay))
        cases.append('replayed_update_no_second_credit')
        assert sql(work,env,"SELECT COUNT(*) FROM payment_followup_intents f JOIN wallet_entries w ON w.id=f.wallet_entry_id WHERE w.source_ref='701'")=='2'
        rid=int(sql(work,env,"SELECT f.id FROM payment_followup_intents f JOIN wallet_entries w ON w.id=f.wallet_entry_id WHERE w.source_ref='701' AND f.recipient='@fixture_report'"))
        out=execute(work,env,report_id=rid)
        assert out['status']=='acknowledged' and len(out['events'])==1,out
        assert '701' in messages(out)[0] and '350' in messages(out)[0],out
        assert execute(work,env,report_id=rid)['events']==[]
        assert_state(work,env,50350,1)
        cases.append('actual_standalone_wallet_report_delivered_once_without_money_replay')

        # Even after another admin starts a distinct operation, old identity
        # can never authorize a second wallet effect.
        move_to_reason(work,env,'credit',350)
        blocked=execute(work,env,text='different reason',update_id=701)
        assert_state(work,env,50350,1)
        assert not any('✅' in m for m in messages(blocked))
        cases.append('cross_operation_id_reuse_refused')

        # mysqli_REPORT_OFF must NOT allow a duplicate-key insert to
        # commit money without the corresponding audit entry.
        move_to_reason(work,env,'credit',350)
        off=execute(work,env,text='different reason',update_id=701,
                    mysqli_report_off=True)
        assert_state(work,env,50350,1)
        assert not any('✅' in m for m in messages(off))
        cases.append('nonthrowing_mysqli_duplicate_key_cannot_credit')

        # Ordinary debit does not create debt.
        move_to_reason(work,env,'debit',50351)
        out=execute(work,env,text='routine debit',update_id=702)
        assert_state(work,env,50350,1)
        assert any('تأیید' in m and catalog_message('wallet.admin_wallet.admin_wallet_report_result.text.bacd083a7f').strip() in m for m in messages(out))
        assert step(work,env).startswith('achbotWalletDebt:1001:50351:50350:')
        cases.append('routine_debit_cannot_create_debt')

        move_to_reason(work,env,'debit',50)
        execute(work,env,text='routine debit',update_id=703)
        assert_state(work,env,50300,2)
        assert journal(work,env,703)=='9001:1001:debit:50:50350:50300'
        cases.append('routine_debit_guarded_and_audited')

        # Explicit privileged debt mode may cross below zero.
        move_to_reason(work,env,'debit',50400)
        debt_callback=execute(work,env,update_kind='callback',data='managePanel',
            wire_text='Old admin debt confirmation',update_id=704)
        assert_state(work,env,50300,2)
        assert step(work,env)=='achbotWalletReason:debit:1001:50400:90:1'
        assert not any('✅' in m for m in messages(debt_callback))
        cases.append('f1_privileged_debt_needs_new_message_reason')
        preview=execute(work,env,text='contractually approved debt',update_id=704)
        assert_state(work,env,50300,2)
        keys=[json.loads(e['args'][1]) for e in preview['events']
              if e['kind']=='sendMessage' and len(e['args'])>1
              and isinstance(e['args'][1],str) and e['args'][1].startswith('{')]
        token=keys[0]['inline_keyboard'][0][0]['callback_data']
        execute(work,env,data=token,update_id=709,message_id=92)
        assert_state(work,env,-100,3)
        assert journal(work,env,709)=='9001:1001:debt:50400:50300:-100'
        cases.append('explicit_privileged_negative_debt')

        move_to_reason(work,env,'debit',10)
        execute(work,env,text='cannot deepen debt',update_id=705)
        assert_state(work,env,-100,3)
        cases.append('routine_debit_cannot_deepen_debt')

        move_to_reason(work,env,'credit',200)
        execute(work,env,text='repay debt',update_id=706)
        assert_state(work,env,100,4)
        cases.append('credit_offsets_signed_debt')

        # Unauthorized user with forged stored step cannot move money.
        move_to_reason(work,env,'credit',500,actor=1001,target=9002)
        original=balance(work,env,9002)
        out=execute(work,env,actor=1001,text='forged operator',update_id=707)
        assert balance(work,env,9002)==original and nledger(work,env)==4
        assert not any('✅' in m for m in messages(out))
        cases.append('nonadmin_step_forgery_no_effect')

        # Validation of raw amount input, including PHP numeric traps.
        for bad in ('-1','0','3e2','1.5','2147483648','999999999999','+1'):
            setstep(work,env,9001,'increaseWalletUser1001')
            out=execute(work,env,text=bad,update_id=710)
            assert step(work,env)=='increaseWalletUser1001'
            assert nledger(work,env)==4
            assert not any('✅' in m for m in messages(out)),bad
        cases.append('strict_amount_input_no_decimal_exponent_or_overflow')

        # Signed INT overflow and underflow do not mutate either side.
        sql(work,env,'UPDATE users SET wallet=2147483647 WHERE userid=1001')
        move_to_reason(work,env,'credit',1)
        execute(work,env,text='overflow attempt',update_id=720)
        assert_state(work,env,2147483647,4)
        sql(work,env,'UPDATE users SET wallet=-2147483648 WHERE userid=1001')
        move_to_reason(work,env,'debit',1)
        execute(work,env,text='underflow attempt',update_id=721)
        assert_state(work,env,-2147483648,4)
        cases.append('int32_signed_bounds_preserved')
        sql(work,env,'UPDATE users SET wallet=1000 WHERE userid=1001')

        # Actual two-worker race against one operator step, different IDs.
        move_to_reason(work,env,'credit',100)
        barrier=work/'admin-wallet-race'
        ids=(730,731)
        procs=[]
        try:
            for uid in ids:
                spec=dict(text='race',update_id=uid,barrier=str(barrier))
                procs.append(subprocess.Popen(cmd(work,spec),env=env,cwd=work,
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE))
            until=time.monotonic()+8
            while not all(Path(str(barrier)+'.'+str(uid)).exists() for uid in ids):
                if any(p.poll() is not None for p in procs):
                    raise RuntimeError('Race worker failed before barrier')
                if time.monotonic()>until: raise RuntimeError('Race barrier timed out')
                time.sleep(.02)
            Path(str(barrier)+'.go').write_text('go')
            results=[]
            for p in procs:
                out,err=p.communicate(timeout=15)
                assert p.returncode==0,(p.returncode,out[-500:],err[-500:])
                results.append(json.loads(out))
            assert_state(work,env,1100,5)
            assert sum(any('✅' in m for m in messages(x)) for x in results)==1
        finally:
            for p in procs:
                if p.poll() is None:p.kill();p.wait(timeout=4)
        cases.append('concurrent_admin_updates_exactly_once')

        # Failed wallet update cannot leave orphan ledger entry.
        sql(work,env, "CREATE TRIGGER achbot_admin_wallet_owned_failure "
            "BEFORE UPDATE ON users FOR EACH ROW "
            "SET NEW.wallet=IF(NEW.userid=1001 AND NEW.wallet>OLD.wallet,"
            "999999999999999,NEW.wallet)")
        try:
            move_to_reason(work,env,'credit',5)
            out=execute(work,env,text='failure fixture',update_id=740)
            assert_state(work,env,1100,5)
            assert not any('✅' in m for m in messages(out))
        finally:
            sql(work,env,"DROP TRIGGER achbot_admin_wallet_owned_failure")
        cases.append('wallet_sql_failure_rolls_back_audit')

        # No mysqli exception mode: the same failed balance UPDATE must
        # still roll back the previously inserted InnoDB journal.
        sql(work,env, "CREATE TRIGGER achbot_admin_wallet_owned_failure "
            "BEFORE UPDATE ON users FOR EACH ROW "
            "SET NEW.wallet=IF(NEW.userid=1001 AND NEW.wallet>OLD.wallet,"
            "999999999999999,NEW.wallet)")
        try:
            move_to_reason(work,env,'credit',5)
            pending=step(work,env)
            silent=execute(work,env,text='silent failure fixture',update_id=742,
                           mysqli_report_off=True)
            assert_state(work,env,1100,5)
            assert step(work,env)==pending
            assert not any('✅' in m for m in messages(silent))
        finally:
            sql(work,env,"DROP TRIGGER achbot_admin_wallet_owned_failure")
        cases.append('silent_wallet_update_error_rolls_back_journal')

        # Different owned messages remain separately auditable.
        move_to_reason(work,env,'credit',5)
        notice=execute(work,env,text='later independent credit',update_id=741,
                notification_failure=True)
        assert_state(work,env,1105,6)
        assert 'stage=operator_confirmation' in notice['stderr']
        assert 'stage=operator_menu' in notice['stderr']
        assert 'stage=target_notice' in notice['stderr']
        cases.append('postcommit_telegram_failure_preserves_effect')

        # Missing crucial unique key => no permission to spend.
        sql(work,env,'ALTER TABLE wallet_adjustments DROP INDEX uq_wallet_source_entry')
        move_to_reason(work,env,'credit',7)
        execute(work,env,text='schema broken',update_id=750)
        assert_state(work,env,1105,6)
        sql(work,env,'ALTER TABLE wallet_adjustments '
            'ADD UNIQUE KEY uq_wallet_source_entry (source_type,source_id,entry_no)')
        cases.append('schema_without_unique_identity_fails_closed')

        # Event identity must span operation types, independently of source_type.
        sql(work,env,'ALTER TABLE wallet_adjustments DROP INDEX uq_wallet_telegram_entry')
        move_to_reason(work,env,'credit',7)
        execute(work,env,text='missing cross-operation event key',update_id=754)
        assert_state(work,env,1105,6)
        sql(work,env,'ALTER TABLE wallet_adjustments '
            'ADD UNIQUE KEY uq_wallet_telegram_entry (telegram_update_id,entry_no)')
        cases.append('schema_without_cross_operation_event_key_fails_closed')

        sql(work,env,'ALTER TABLE wallet_adjustments MODIFY '
            'adjustment_type VARCHAR(16) COLLATE utf8mb4_unicode_ci NOT NULL')
        move_to_reason(work,env,'credit',7)
        execute(work,env,text='schema wrong collation',update_id=752)
        assert_state(work,env,1105,6)
        sql(work,env,'ALTER TABLE wallet_adjustments MODIFY '
            'adjustment_type VARCHAR(16) COLLATE utf8mb4_bin NOT NULL')
        cases.append('schema_wrong_binary_identity_collation_fails_closed')

        sql(work,env,'ALTER TABLE wallet_adjustments MODIFY '
            'reason VARCHAR(200) NOT NULL')
        move_to_reason(work,env,'credit',7)
        execute(work,env,text='schema wrong reason length',update_id=753)
        assert_state(work,env,1105,6)
        sql(work,env,'ALTER TABLE wallet_adjustments MODIFY '
            'reason VARCHAR(500) NOT NULL')
        cases.append('schema_incompatible_reason_contract_fails_closed')

        # Engine mismatch cannot turn ledger+wallet writes into nontransactional
        # nonrollbackable partial state; test in disposable database only.
        sql(work,env,'ALTER TABLE wallet_adjustments ENGINE=MyISAM')
        move_to_reason(work,env,'credit',7)
        execute(work,env,text='schema unsafe engine',update_id=751)
        assert_state(work,env,1105,6)
        cases.append('schema_nontransactional_engine_fails_closed')
        sql(work,env,'ALTER TABLE wallet_adjustments ENGINE=InnoDB')

        # Deliberately weaken the current unique index for corrupt-storage cases.
        sql(work,env,"ALTER TABLE users DROP INDEX idx_users_userid_v1, ADD KEY idx_users_userid_v1(userid)")
        sql(work,env,"INSERT INTO users (userid,name,username,refcode,wallet,date) "
            "VALUES (1001,'Fixture duplicate','ambiguous-target','0',99,'1700000000')")
        setstep(work,env,9001,'increaseUserWallet')
        selection=execute(work,env,text='1001',update_id=760)
        assert step(work,env,9001)=='none'
        assert any(catalog_message('wallet.admin_wallet.admin_wallet_report_result.message.840dca2362').strip() in m for m in messages(selection))
        cases.append('duplicate_target_refused_at_selection')

        move_to_reason(work,env,'credit',10)
        result=execute(work,env,text='ambiguous target',update_id=761)
        assert sql(work,env,'SELECT wallet FROM users WHERE userid=1001 ORDER BY id').splitlines()==['1105','99']
        assert nledger(work,env)==6
        assert any('معتبر نیست' in m for m in messages(result))
        sql(work,env,"DELETE FROM users WHERE username='ambiguous-target'")
        cases.append('duplicate_target_rejected_before_financial_change')

        sql(work,env,"INSERT INTO users (userid,name,username,refcode,wallet,date,isAdmin) "
            "VALUES (9001,'Fixture admin duplicate','ambiguous-admin','0',1,'1700000000',1)")
        move_to_reason(work,env,'credit',10,target=9002)
        target_before=balance(work,env,9002)
        result=execute(work,env,text='ambiguous operator',update_id=762)
        assert balance(work,env,9002)==target_before and nledger(work,env)==6
        assert any('معتبر نیست' in m for m in messages(result))
        sql(work,env,"DELETE FROM users WHERE username='ambiguous-admin'")
        cases.append('duplicate_operator_rejected_before_financial_change')
        sql(work,env,"ALTER TABLE users DROP INDEX idx_users_userid_v1, ADD UNIQUE KEY idx_users_userid_v1(userid)")

        move_to_reason(work,env,'credit',10,target=9001)
        result=execute(work,env,text='self-credit',update_id=763)
        assert balance(work,env,9001)==10 and nledger(work,env)==7
        assert step(work,env,9001)=='none'
        cases.append('operator_and_target_same_identity_atomic')

        # F1: strict binding identity — no arbitrarily rebound fields or
        # stale callback text, even if the stored operator step is valid.
        for name,sp in [
            ('actor',dict(wire_actor=9002,bound_actor_override=9001)),
            ('chat',dict(wire_chat=9002,bound_chat_override=9001)),
            ('message_id',dict(wire_message_id=190,bound_message_override=91)),
            ('text',dict(wire_text='real body',bound_text_override='forged body')),
            ('update_id',dict(wire_update_id=0)),
        ]:
            move_to_reason(work,env,'credit',17)
            attempt=execute(work,env,text='real body',update_id=770,**sp)
            assert_state(work,env,1105,7)
            assert step(work,env)=='achbotWalletReason:credit:1001:17:90:1',name
            assert not any('✅' in m for m in messages(attempt)),name
        cases.append('f1_bound_actor_chat_message_text_and_update_identity')

        # F1: an actual NEW user-originated Telegram message after unrelated
        # callbacks applies once; the same update cannot apply twice.
        confirmed=execute(work,env,text='explicit new operator explanation',
                          update_id=775)
        assert_state(work,env,1122,8)
        assert step(work,env)=='none'
        assert journal(work,env,775)=='9001:1001:credit:17:1105:1122'
        audit=sql(work,env,
            'SELECT CONCAT(source_chat_id,":",source_message_id,":",reason) '
            'FROM wallet_adjustments WHERE telegram_update_id=775')
        assert audit=='9001:91:explicit new operator explanation',audit
        replay=execute(work,env,text='explicit new operator explanation',update_id=775)
        assert_state(work,env,1122,8)
        assert not any('✅' in m for m in messages(replay))
        cases.append('f1_real_new_text_commits_exactly_once_after_callbacks')

        # F2: source-only negative drift fixtures for original users table.
        # Journal 005 remains InnoDB; unsupported users storage must not
        # consume step or modify wallet, even with transaction APIs called.
        sql(work,env,'ALTER TABLE users ENGINE=MyISAM')
        move_to_reason(work,env,'credit',9)
        pending=step(work,env)
        invalid_engine=execute(work,env,text='cannot transact MyISAM',update_id=780)
        assert_state(work,env,1122,8)
        assert step(work,env)==pending
        assert not any('✅' in m for m in messages(invalid_engine))
        sql(work,env,'ALTER TABLE users ENGINE=InnoDB')
        cases.append('f2_users_myisam_with_innodb_005_refused')

        # A wrong signed-wallet type can invalidate source arithmetic
        # while the 005 table looks perfectly compatible.
        sql(work,env,'ALTER TABLE users MODIFY wallet BIGINT NOT NULL DEFAULT 0')
        move_to_reason(work,env,'credit',9)
        pending=step(work,env)
        invalid_wallet=execute(work,env,text='wrong wallet width',update_id=781)
        assert_state(work,env,1122,8)
        assert step(work,env)==pending
        assert not any('✅' in m for m in messages(invalid_wallet))
        sql(work,env,'ALTER TABLE users MODIFY wallet INT NOT NULL DEFAULT 0')
        cases.append('f2_users_wallet_int32_contract_required')

        sql(work,env,
            "ALTER TABLE users MODIFY step VARCHAR(128) NOT NULL DEFAULT 'none'")
        move_to_reason(work,env,'credit',9)
        pending=step(work,env)
        invalid_step=execute(work,env,text='wrong step contract',update_id=782)
        assert_state(work,env,1122,8)
        assert step(work,env)==pending
        sql(work,env,
            "ALTER TABLE users MODIFY step VARCHAR(1000) NOT NULL DEFAULT 'none'")
        cases.append('f2_users_operator_step_contract_required')

        sql(work,env,
            'ALTER TABLE users MODIFY isAdmin TINYINT UNSIGNED NOT NULL DEFAULT 0')
        move_to_reason(work,env,'credit',9)
        pending=step(work,env)
        invalid_admin=execute(work,env,text='unsigned delegated role',update_id=783)
        assert_state(work,env,1122,8)
        assert step(work,env)==pending
        sql(work,env,
            'ALTER TABLE users MODIFY isAdmin TINYINT NOT NULL DEFAULT 0')
        cases.append('f2_users_admin_identity_contract_required')

        # Explicit revocation while old in-memory UI eligibility remains
        # true must fail at the locked transaction authorization boundary.
        move_to_reason(work,env,'credit',9,actor=9002)
        sql(work,env,'UPDATE users SET isAdmin=0 WHERE userid=9002')
        revoked=execute(work,env,actor=9002,text='previously authorized',
            cached_admin_override=True,update_id=784)
        assert_state(work,env,1122,8)
        assert step(work,env,9002)=='achbotWalletReason:credit:1001:9:90:1'
        assert not any('✅' in m for m in messages(revoked))
        sql(work,env,'UPDATE users SET isAdmin=1 WHERE userid=9002')
        cases.append('delegated_admin_revoked_before_commit_refused')

        # R1: authentic administrator updates must be restricted to the
        # operator's OWN Telegram DM for every financial input stage.
        base_wallet=balance(work,env)
        base_rows=nledger(work,env)
        group_chat=-1001234005678
        setstep(work,env,9001,'none')
        group_entry=execute(work,env,update_kind='callback',
            data='increaseUserWallet',update_id=810,
            wire_chat=group_chat,wire_chat_type='supergroup')
        assert step(work,env)=='none'
        assert_state(work,env,base_wallet,base_rows)
        assert labels['send'] not in messages(group_entry)
        cases.append('r1_group_callback_cannot_begin_admin_adjustment')

        setstep(work,env,9001,'increaseUserWallet')
        group_target=execute(work,env,text='1001',update_id=811,
            wire_chat=group_chat,wire_chat_type='supergroup')
        assert step(work,env)=='increaseUserWallet'
        assert_state(work,env,base_wallet,base_rows)
        assert labels['increase'] not in messages(group_target)
        cases.append('r1_group_user_selection_cannot_advance_adjustment')

        setstep(work,env,9001,'increaseWalletUser1001')
        group_amount=execute(work,env,text='10',update_id=812,
            wire_chat=group_chat,wire_chat_type='supergroup')
        assert step(work,env)=='increaseWalletUser1001'
        assert_state(work,env,base_wallet,base_rows)
        assert not any('دلیل' in m for m in messages(group_amount))
        cases.append('r1_group_amount_cannot_advance_adjustment')

        move_to_reason(work,env,'debit',10)
        pending=step(work,env)
        group_reason=execute(work,env,text='unrelated genuine group message',
            update_id=813,wire_chat=group_chat,wire_chat_type='supergroup')
        assert step(work,env)==pending
        assert_state(work,env,base_wallet,base_rows)
        assert not any('✅' in m for m in messages(group_reason))
        cases.append('r1_genuine_admin_group_reason_no_financial_effect')

        # A consistent sender/chat binding is NOT enough: Telegram private
        # chat ID must equal the authentic operator's Telegram identity.
        other_private=execute(work,env,text='wrong DM session',
            update_id=814,wire_chat=9003,wire_chat_type='private')
        assert step(work,env)==pending
        assert_state(work,env,base_wallet,base_rows)
        assert not any('✅' in m for m in messages(other_private))
        cases.append('r1_private_chat_identity_must_equal_operator')

        # An unrelated callback must not restart/corrupt a pending debt,
        # even though it carries a real callback and a valid update ID.
        group_reentry=execute(work,env,update_kind='callback',
            data='createUserWalletDebt',update_id=815,
            wire_chat=group_chat,wire_chat_type='supergroup')
        assert step(work,env)==pending
        assert_state(work,env,base_wallet,base_rows)
        assert not any('✅' in m for m in messages(group_reentry))
        cases.append('r1_group_reentry_cannot_override_pending_debt')

        # The current Decrease flow can commit in the genuine private DM.
        real_private=execute(work,env,text='Explicit fresh debt reason',
            update_id=816,message_id=91)
        assert step(work,env)=='none'
        assert_state(work,env,base_wallet-10,base_rows+1)
        assert journal(work,env,816)==(
            f'9001:1001:debit:10:{base_wallet}:{base_wallet-10}')
        assert any('✅' in m for m in messages(real_private))
        repeat=execute(work,env,text='Explicit fresh debt reason',
            update_id=816,message_id=91)
        assert_state(work,env,base_wallet-10,base_rows+1)
        assert not any('✅' in m for m in messages(repeat))
        cases.append('r1_genuine_private_reason_after_group_commits_once')

        # Freshness characterization: after the amount message, BOTH the
        # DM-local Telegram message ID and global update ID must increase.
        # Delayed older private messages must not authorize a new transfer.
        current_wallet=balance(work,env)
        current_rows=nledger(work,env)
        move_to_reason(work,env,'credit',13,
            amount_message_id=120,amount_update_id=900)
        pending=step(work,env)
        for invalid in [
            dict(text='older message ID',message_id=119,update_id=901),
            dict(text='older update ID',message_id=121,update_id=899),
            dict(text='equal update/message',message_id=120,update_id=900),
        ]:
            ignored=execute(work,env,**invalid)
            assert_state(work,env,current_wallet,current_rows)
            assert step(work,env)==pending
            assert not any('✅' in m for m in messages(ignored)),invalid
        cases.append('r1_delayed_or_out_of_order_reason_update_refused')
        fresh=execute(work,env,text='New later operator reason',
            message_id=121,update_id=902)
        assert_state(work,env,current_wallet+13,current_rows+1)
        assert step(work,env)=='none'
        assert any('✅' in m for m in messages(fresh))
        cases.append('r1_monotonic_new_private_reason_can_commit')

        # R2: run the ACTUAL managePanel handler extracted from bot.php,
        # in the correct order AFTER real bindings and AdminWallet.php.
        current_wallet=balance(work,env)
        current_rows=nledger(work,env)
        move_to_reason(work,env,'credit',20)
        canceled=execute(work,env,update_kind='callback',
            data='managePanel',update_id=820,
            wire_text='Old bot admin menu',run_real_manage_panel_route=True)
        assert_state(work,env,current_wallet,current_rows)
        assert step(work,env)=='none'
        edited=[e['args'][1] for e in canceled['events'] if e['kind']=='editText']
        assert len(edited)==1 and 'لغو شد' in edited[0],edited
        assert not any('✅' in m for m in messages(canceled))
        assert len(keyboard_removals(canceled))==1 and keyboard_removals(canceled)[0][2:]==['HTML',9001]
        stale_reason=execute(work,env,text='Should be canceled',
            update_id=821,message_id=91)
        assert_state(work,env,current_wallet,current_rows)
        assert step(work,env)=='none'
        assert not any('✅' in m for m in messages(stale_reason))
        cases.append('r2_actual_bot_managepanel_cancels_and_announces_no_funds')

        # The full main-route cancellation contract applies at all stages
        # and does NOT require activating any historical direct wallet write.
        for idx,pending_step in enumerate([
            'increaseUserWallet',
            'decreaseUserWallet',
            'increaseWalletUser1001',
            'decreaseWalletUser1001',
            'achbotWalletReason:debit:1001:99:90:1'
        ]):
            setstep(work,env,9001,pending_step)
            out=execute(work,env,update_kind='callback',
                data='managePanel',update_id=830+idx,cleanup_failure=True,
                run_real_manage_panel_route=True)
            assert_state(work,env,current_wallet,current_rows)
            assert step(work,env)=='none'
            edits=[e['args'][1] for e in out['events'] if e['kind']=='editText']
            assert len(edits)==1 and 'لغو شد' in edits[0],pending_step
            assert len(keyboard_removals(out))==1 and keyboard_removals(out)[0][2:]==['HTML',9001]
            assert not any('✅' in m for m in messages(out))
        cases.append('r2_actual_managepanel_cancels_every_financial_stage')
        # Fresh installation must not re-enter removed debt alias routes.
        for index, retired in enumerate(['createUserWalletDebt','debtWalletUser1001',
                'achbotWalletReason:debt:1001:99:90:1']):
            setstep(work,env,9001,'none' if index==0 else retired)
            if index==0:
                result=execute(work,env,update_kind='callback',data=retired,update_id=838)
                assert step(work,env)=='none'
            else:
                result=execute(work,env,text='123' if index==1 else 'old reason',
                               update_id=839,message_id=92)
                assert step(work,env)==retired
            assert_state(work,env,current_wallet,current_rows)
            assert not any('✅' in m for m in messages(result))
        setstep(work,env,9001,'none')
        cases.append('retired_debt_aliases_never_activate_or_debit')


        # An old unrelated callback is NOT managePanel; when only the
        # finance route is executed it does not consume its pending step.
        move_to_reason(work,env,'credit',20)
        pending=step(work,env)
        inert=execute(work,env,update_kind='callback',
            data='wizwizch',update_id=840,
            wire_text='Old inline menu')
        assert_state(work,env,current_wallet,current_rows)
        assert step(work,env)==pending
        assert not any('✅' in m for m in messages(inert))
        cases.append('r2_unrelated_callback_not_financial_authorization')

        # R3 — two genuinely independent PHP workers load the same pending
        # step and then contend on the same real InnoDB operator row.
        # FINANCE FIRST: navigation had already cached an obsolete step,
        # but must NOT send a false "nothing applied" cancellation notice.
        move_to_reason(work,env,'credit',23)
        before_balance=balance(work,env)
        before_rows=nledger(work,env)
        nav,nav_barrier=start_worker_with_cached_step(
            work,env,'r3-finance-first-navigation',
            update_kind='callback',data='managePanel',update_id=851,
            run_real_manage_panel_route=True)
        try:
            financial=execute(work,env,text='Explicit reason wins',update_id=850)
            assert_state(work,env,before_balance+23,before_rows+1)
            assert journal(work,env,850)==(
                f'9001:1001:credit:23:{before_balance}:{before_balance+23}')
            assert any('✅' in m for m in messages(financial))
            nav_after=finish_paused_worker(nav,nav_barrier)
            assert step(work,env)=='none'
            edited=[e['args'][1] for e in nav_after['events']
                    if e['kind']=='editText']
            assert len(edited)==1 and 'در حال بررسی' in edited[0],edited
            assert 'مبلغی از این درخواست اعمال نشد' not in edited[0],edited
            assert not keyboard_removals(nav_after)
            assert not any('✅' in m for m in messages(nav_after))
            assert_state(work,env,before_balance+23,before_rows+1)
        finally:
            if nav.poll() is None:
                nav.kill()
                nav.wait(timeout=4)
        cases.append('r3_finance_commit_wins_stale_managepanel_no_false_cancel')
        move_to_reason(work,env,'credit',17)
        before_balance=balance(work,env); before_rows=nledger(work,env)
        sql(work,env,"CREATE TRIGGER owned_wallet_entry_failure BEFORE INSERT ON wallet_entries "
            "FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='owned test failure'")
        try:
            result=execute(work,env,text='shared journal insert failure',update_id=1860)
            assert_state(work,env,before_balance,before_rows)
            assert not any('✅' in m for m in messages(result))
        finally:
            sql(work,env,"DROP TRIGGER owned_wallet_entry_failure")
        cases.append('shared_wallet_entry_failure_rolls_back_operator_evidence_and_money')


        # NAVIGATION FIRST: finance reason worker has cached the pending
        # flow, then conditional cancellation wins the lock/step claim.
        move_to_reason(work,env,'debit',19)
        before_balance=balance(work,env)
        before_rows=nledger(work,env)
        finance,finance_barrier=start_worker_with_cached_step(
            work,env,'r3-navigation-first-finance',
            text='Late debt reason',update_id=853)
        try:
            navigation=execute(work,env,update_kind='callback',
                data='managePanel',update_id=852,
                run_real_manage_panel_route=True)
            assert_state(work,env,before_balance,before_rows)
            assert step(work,env)=='none'
            edited=[e['args'][1] for e in navigation['events']
                    if e['kind']=='editText']
            assert len(edited)==1 and 'لغو شد' in edited[0],edited
            assert 'مبلغی از این درخواست اعمال نشد' in edited[0],edited
            late_financial=finish_paused_worker(finance,finance_barrier)
            assert_state(work,env,before_balance,before_rows)
            assert step(work,env)=='none'
            assert not any('✅' in m for m in messages(late_financial))
        finally:
            if finance.poll() is None:
                finance.kill()
                finance.wait(timeout=4)
        cases.append('r3_navigation_wins_loaded_financial_reason_no_money')

        # A completely separate navigation event racing the same cached
        # pending step can never produce TWO confirmed cancellations.
        move_to_reason(work,env,'credit',7)
        before_balance=balance(work,env)
        before_rows=nledger(work,env)
        nav2,second_barrier=start_worker_with_cached_step(
            work,env,'r3-second-navigation',
            update_kind='callback',data='managePanel',update_id=855,
            run_real_manage_panel_route=True)
        try:
            first_navigation=execute(work,env,update_kind='callback',
                data='managePanel',update_id=854,
                run_real_manage_panel_route=True)
            second_navigation=finish_paused_worker(nav2,second_barrier)
            first_edit=[e['args'][1] for e in first_navigation['events']
                        if e['kind']=='editText']
            second_edit=[e['args'][1] for e in second_navigation['events']
                         if e['kind']=='editText']
            assert len(first_edit)==1 and 'لغو شد' in first_edit[0]
            assert len(second_edit)==1 and 'در حال بررسی' in second_edit[0]
            assert not keyboard_removals(second_navigation)
            assert 'مبلغی از این درخواست اعمال نشد' not in second_edit[0]
            assert_state(work,env,before_balance,before_rows)
            assert step(work,env)=='none'
        finally:
            if nav2.poll() is None:
                nav2.kill()
                nav2.wait(timeout=4)
        cases.append('r3_duplicate_navigation_only_one_confirmed_cancellation')

        # A failed UPDATE under mysqli_REPORT_OFF must not be mistaken for
        # an affected-row or transaction success; preserve the exact step.
        move_to_reason(work,env,'credit',17)
        before_balance=balance(work,env)
        before_rows=nledger(work,env)
        pending=step(work,env)
        sql(work,env,
            "CREATE TRIGGER achbot_cancel_owned_failure "
            "BEFORE UPDATE ON users FOR EACH ROW "
            "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='owned-cancel-failure'")
        try:
            failed=execute(work,env,update_kind='callback',
                data='managePanel',update_id=856,
                run_real_manage_panel_route=True,mysqli_report_off=True)
            assert_state(work,env,before_balance,before_rows)
            assert step(work,env)==pending
            edited=[e['args'][1] for e in failed['events']
                    if e['kind']=='editText']
            assert len(edited)==1 and 'در حال بررسی' in edited[0],edited
            assert 'مبلغی از این درخواست اعمال نشد' not in edited[0]
            assert not keyboard_removals(failed)
            assert 'achbot_admin_wallet_cancellation_review' in failed['stderr']
        finally:
            sql(work,env,'DROP TRIGGER achbot_cancel_owned_failure')
        cases.append('r3_nonthrowing_sql_error_preserves_step_and_neutral_notice')

        # A stale initial snapshot cannot clear a NEW financial step that
        # replaced the original one before navigation obtained its lock.
        move_to_reason(work,env,'credit',11)
        before_balance=balance(work,env)
        before_rows=nledger(work,env)
        nav3,newstep_barrier=start_worker_with_cached_step(
            work,env,'r3-new-step-wins',
            update_kind='callback',data='managePanel',update_id=858,
            run_real_manage_panel_route=True)
        try:
            new_step='achbotWalletReason:debit:1001:12:90:1'
            setstep(work,env,9001,new_step)
            stale_nav=finish_paused_worker(nav3,newstep_barrier)
            assert_state(work,env,before_balance,before_rows)
            assert step(work,env)==new_step
            edited=[e['args'][1] for e in stale_nav['events']
                    if e['kind']=='editText']
            assert len(edited)==1 and 'در حال بررسی' in edited[0]
            assert 'مبلغی از این درخواست اعمال نشد' not in edited[0]
        finally:
            if nav3.poll() is None:
                nav3.kill()
                nav3.wait(timeout=4)
        assert not keyboard_removals(stale_nav)
        cases.append('r3_stale_navigation_does_not_clobber_new_operator_step')

        # A revoked delegated administrator may have a stale in-memory
        # isAdmin=1, but fresh row authorization must still reject cancel.
        move_to_reason(work,env,'credit',13,actor=9002)
        pending=step(work,env,9002)
        before_balance=balance(work,env)
        before_rows=nledger(work,env)
        sql(work,env,'UPDATE users SET isAdmin=0 WHERE userid=9002')
        try:
            revoked_cancel=execute(work,env,actor=9002,
                update_kind='callback',data='managePanel',
                update_id=859,run_real_manage_panel_route=True,
                cached_admin_override=True)
            assert_state(work,env,before_balance,before_rows)
            assert step(work,env,9002)==pending
            edited=[e['args'][1] for e in revoked_cancel['events']
                    if e['kind']=='editText']
            assert len(edited)==1 and 'در حال بررسی' in edited[0]
            assert 'مبلغی از این درخواست اعمال نشد' not in edited[0]
        finally:
            sql(work,env,'UPDATE users SET isAdmin=1 WHERE userid=9002')
        assert not keyboard_removals(revoked_cancel)
        cases.append('r3_delegated_admin_revocation_guarded_cancellation')


    report=dict(complete=True,cases=len(cases),scenarios=cases,
                real_php_workers=2,disposable_db=True,
                production_mutations=0,external_provider_calls=0)
    if args.report:args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='scenarios'}))

if __name__=='__main__':main()
