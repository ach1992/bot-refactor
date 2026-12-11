#!/usr/bin/env python3
"""Manual issuer and actual API evidence acquisition -> common Wallet owner."""
from __future__ import annotations
from catalog_fixture import message as catalog_message

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import subprocess
import threading
import time

import database_fixture as owned
import payment_evidence_fixture as evidence

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
PHP=evidence.DRIVER[:evidence.DRIVER.index("switch($spec['op'])")].replace(
    'mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);',
    'mysqli_report(($argv[5]??"strict")==="strict"?MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT:MYSQLI_REPORT_OFF);'
)+r"""
require_once dirname($argv[1]).'/ManualReceipt.php';
require_once dirname($argv[1],3).'/tools/admitted_receipt_fixture.php';
require_once dirname($argv[1]).'/ApiPayments.php';
require_once dirname($argv[1]).'/GatewayReview.php';
require_once dirname($argv[1]).'/ReceiptNotices.php';
$GLOBALS['supportID']='@fixture_support';
function sendPhoto(...$args) {
    $GLOBALS['review_sends'][]=['kind'=>'photo','args'=>$args];
    if ($GLOBALS['spec']['approve_during_send']??false) {
        $GLOBALS['spec']['approve_during_send']=false;
        achbotCheckoutSettleReceipt($GLOBALS['connection'],(int)$GLOBALS['id'],1001,'manual',[],9001,9001);
    }
    if (array_key_exists('response',$GLOBALS['spec'])) return json_decode(json_encode($GLOBALS['spec']['response']));
    if ($GLOBALS['spec']['fail_send']??false) return null;
    return fixtureMessageAck($args[4],222);
}
function sendMessage(...$args) {
    $GLOBALS['review_sends'][]=['kind'=>'message','args'=>$args];
    if (isset($GLOBALS['achbotTelegramDiagnosticContext']['followup_id'])) {
        if (array_key_exists('response',$GLOBALS['spec'])) return json_decode(json_encode($GLOBALS['spec']['response']));
        if (!($GLOBALS['spec']['fail_send']??false)) return fixtureMessageAck($args[3],((int)$args[3]===9001 && str_contains($args[0],'AG2-'))?222:null);
    }
    if (isset($GLOBALS['spec']['attention_send_mid'])) {
        $mid=(int)$GLOBALS['spec']['attention_send_mid'];
        if ($GLOBALS['spec']['attention_interleave']??false) {
            $other=new mysqli('localhost','root','',$GLOBALS['argv'][3],0,$GLOBALS['argv'][2]);
            $other->set_charset('utf8mb4');
            $saved=$GLOBALS['update'];
            $actor=(int)$args[3];
            $GLOBALS['update']=(object)['update_id'=>$saved->update_id+1,'callback_query'=>(object)[
                'data'=>'attentionInbox','from'=>(object)['id'=>$actor],
                'message'=>(object)['message_id'=>$mid,'chat'=>(object)['id'=>$actor,'type'=>'private']]]];
            try {
                achbotAttentionCallbackMutation($other,'editMessageText',['chat_id'=>$actor,'message_id'=>$mid],
                    static function() use ($actor,$mid) {
                        $GLOBALS['review_sends'][]=['kind'=>'interleaved_edit','args'=>[$actor,$mid]];
                        return fixtureMessageAck($actor,$mid);
                    });
            } finally {$GLOBALS['update']=$saved;$other->close();}
        }
        return ($GLOBALS['spec']['attention_send_unknown']??false)?null:fixtureMessageAck($args[3],$mid);
    }
    return (object)['ok'=>!($GLOBALS['spec']['fail_send']??false),'result'=>(object)['message_id'=>333]];
}
function answerCallbackQuery(...$args) {$GLOBALS['review_alerts'][]=$args;}
function alert(...$args) {$GLOBALS['review_alerts'][]=$args;}
function editKeys(...$args) {
    $GLOBALS['review_sends'][]=['kind'=>'edit_keys','args'=>$args];
    if (isset($GLOBALS['achbotTelegramDiagnosticContext']['followup_id'])) {
        if (array_key_exists('response',$GLOBALS['spec'])) return json_decode(json_encode($GLOBALS['spec']['response']));
        return fixtureMessageAck($args[2],(int)$args[1]);
    }
    return (object)['ok'=>true];
}
function editText(...$args) {
    $send=static function() use ($args) {
        $GLOBALS['review_sends'][]=['kind'=>'edit','args'=>$args];
        if (array_key_exists('attention_edit_reply',$GLOBALS['spec']))
            return json_decode(json_encode($GLOBALS['spec']['attention_edit_reply']));
        if ($GLOBALS['spec']['attention_ack']??false) return fixtureMessageAck($args[4],(int)$args[0]);
        return (object)['ok'=>true];
    };
    if ($GLOBALS['spec']['attention_ack']??false) {
        require_once dirname($GLOBALS['argv'][1]).'/AttentionMessages.php';
        return achbotAttentionCallbackMutation($GLOBALS['connection'],'editMessageText',
            ['chat_id'=>$args[4],'message_id'=>$args[0]],$send);
    }
    return $send();
}
// Exact message-identity acknowledgements for the real automatic
// projection and the actual customer status callback. No Telegram network.
function bot($method,$payload) {
    if (!in_array($method,['editMessageText','editMessageReplyMarkup'],true))
        throw new RuntimeException('unexpected fixture projection '.$method);
    $GLOBALS['review_sends'][]=['kind'=>$method,'args'=>$payload];
    $spec=$GLOBALS['spec'];
    if (($spec['fault_actor']??null)===(int)$payload['chat_id'] &&
        ($spec['fault_message']??null)===(int)$payload['message_id'] && array_key_exists('fault_reply',$spec))
        return json_decode(json_encode($spec['fault_reply']));
    return fixtureMessageAck($payload['chat_id'],(int)$payload['message_id']);
}
function fixtureCustomerStatus(mysqli $db,array $pay,array $spec): array {
    $connection=$db;$from_id=(int)$pay['user_id'];$message_id=(int)$spec['message_id'];
    $data='ps_'.$pay['hash_id'];$callbackId='fixture-status';
    $GLOBALS['botToken']='999999:fixture';
    $update=(object)['update_id'=>(int)($spec['update_id']??12345),'callback_query'=>(object)[
        'data'=>$data,'from'=>(object)['id'=>$from_id],'message'=>(object)[
            'message_id'=>$message_id,'chat'=>(object)['id'=>$from_id,'type'=>'private'],
            'from'=>(object)['id'=>999999,'is_bot'=>true],
            'reply_markup'=>(object)['inline_keyboard'=>[[(object)['callback_data'=>$data]]]]]]];
    $GLOBALS['review_sends']=[];$GLOBALS['review_alerts']=[];
    require dirname($GLOBALS['argv'][1]).'/Routes/PrePayment.php';
    return ['sends'=>$GLOBALS['review_sends'],'alerts'=>$GLOBALS['review_alerts']];
}
function fixtureProjection(mysqli $db,int $id,bool $check): array {
    $GLOBALS['review_sends']=[];
    $status=$check?achbotApiPaymentCheck($db,$id):null;
    if (!$check) {
        achbotApiPaymentNotice($db,$id);
        achbotPayUxSyncMessages($db,$id);
    }
    return ['status'=>$status,'sends'=>$GLOBALS['review_sends']];
}
function fixtureAttentionNavigation(mysqli $db,array $spec): array {
    require_once dirname($GLOBALS['argv'][1]).'/AttentionMessages.php';
    $actor=(int)$spec['actor'];$mid=(int)$spec['message_id'];
    $GLOBALS['update']=(object)['update_id'=>(int)$spec['update_id'],'callback_query'=>(object)[
        'data'=>'managePanel','from'=>(object)['id'=>$actor],
        'message'=>(object)['message_id'=>$mid,'chat'=>(object)['id'=>$actor,'type'=>'private']]]];
    $GLOBALS['userInfo']=achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$actor]);
    $GLOBALS['review_sends']=[];
    $send=static function() use ($actor,$mid,$spec) {
        $GLOBALS['review_sends'][]=['kind'=>'ordinary_navigation','args'=>[$actor,$mid]];
        return array_key_exists('navigation_reply',$spec)?json_decode(json_encode($spec['navigation_reply'])):
            fixtureMessageAck($actor,$mid);
    };
    for ($i=0;$i<(int)($spec['same_request_edits']??1);$i++)
        achbotAttentionCallbackMutation($db,'editMessageText',['chat_id'=>$actor,'message_id'=>$mid],$send);
    return ['sends'=>$GLOBALS['review_sends']];
}
function fixtureReview(mysqli $db,array $spec): array {
    $connection=$db;$admin=9001;$from_id=(int)($spec['actor']??9001);
    $chat_id=(int)($spec['chat']??$from_id);$message_id=(int)($spec['message_id']??111);$callbackId='test-review';
    $data=$spec['callback'];$text=$spec['text']??'';
    $userInfo=achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$from_id])??['step'=>'none'];
    if (isset($spec['step'])) $userInfo['step']=$spec['step'];
    $botUsername='fixture_bot';$cancelKey=null;
    $update=(object)['update_id'=>(int)($spec['update_id']??12345),'callback_query'=>(object)[
        'data'=>$data,'from'=>(object)['id'=>$from_id],'message'=>(object)['message_id'=>$message_id,
        'chat'=>(object)['id'=>$chat_id,'type'=>$chat_id===$from_id?'private':'group']]]];
    if ($data==='') $update=(object)['update_id'=>(int)($spec['update_id']??12345),
        'message'=>(object)['message_id'=>$message_id,'text'=>$text,'from'=>(object)['id'=>$from_id],
        'chat'=>(object)['id'=>$chat_id,'type'=>$chat_id===$from_id?'private':'group']]];
    $GLOBALS['from_id']=$from_id;$GLOBALS['chat_id']=$chat_id;$GLOBALS['data']=$data;$GLOBALS['callbackId']=$callbackId;
    $GLOBALS['review_sends']=[];$GLOBALS['review_alerts']=[];
    if ($spec['attention_ack']??false) {
        $GLOBALS['update']=$update;$GLOBALS['userInfo']=$userInfo;
    }
    require dirname($GLOBALS['argv'][1]).'/Routes/'.(str_starts_with($data,'pa_')?'PaymentActions.php':'ManualReceipts.php');
    return ['sends'=>$GLOBALS['review_sends'],'alerts'=>$GLOBALS['review_alerts']];
}

$GLOBALS['admin']=9001;$GLOBALS['connection']=$db;
$GLOBALS['paymentKeys']=$keys+['bankAccount'=>'fixture-bank','holderName'=>'fixture-holder',
    'giftCardUrl'=>'https://fixture.invalid/gift',
    'manualUsdtWalletERC20'=>'0x'.str_repeat('1',40),'manualUsdtRateToman'=>100000,
    'manualTrxWallet'=>'TJRabPrwbZy45sbavfcjinPJC18kjpRTv8','manualTrxRateToman'=>10000];
$GLOBALS['botState']=$states+['cartToCartState'=>'on','giftCardState'=>'on','manualUsdtState'=>'on','rewardChannel'=>'@fixture_report'];
if (array_key_exists('report_channel',$spec)) $GLOBALS['botState']['rewardChannel']=$spec['report_channel'];
if (!($spec['api']??false)) {$GLOBALS['botState']['smsApiVerifyState']='off';$GLOBALS['botState']['giftApiVerifyState']='off';}
try {
    if (isset($spec['issued_time'])) $db->query('SET timestamp='.(int)$spec['issued_time']);
    if (isset($spec['random_seed'])) mt_srand((int)$spec['random_seed']);
    $result=match ($spec['op']) {
        'attention'=>achbotGatewayAttentionCaseOpen($db,$id),
        'expire'=>achbotPayUxExpireInvoice($db,$id,(int)$spec['clock']),
        'receipt_deadline'=>achbotPayUxReceiptDeadline($spec['attempt']),
        'maintain'=>achbotApiPaymentMaintain($db,(int)($spec['limit']??1)),
        'duplicate_guard'=>(static function() use ($db,$pay,$spec) {
            $GLOBALS['botState']=array_replace($GLOBALS['botState'],$spec['policy']??[]);
            return duplicateReceiptGuard($db,$pay,(int)($spec['clock']??time()));
        })(),
        'reject'=>(static function() use ($db,$id,$pay,$spec) {
            $db->begin_transaction();
            $r=achbotCheckoutRejectReceiptLocked($db,$id,(int)$pay['user_id'],(int)($spec['actor']??9001),9001,$pay['hash_id']);
            $db->commit();return $r['state'];
        })(),
        'outcome'=>achbotCheckoutReceiptOutcome($db,$id),
        'review'=>fixtureReview($db,$spec),
        'attention_navigation'=>fixtureAttentionNavigation($db,$spec),
        'retention'=>(static function() use ($db,$spec) {
            require_once dirname(dirname($GLOBALS['argv'][1])).'/Storage/Maintenance.php';
            $GLOBALS['review_sends']=[];
            $start=achbotStorageBeginPreview($db,9001,9001,$spec['category']??'delivery');
            if ($start['status']!=='previewing') throw new RuntimeException('fixture_retention_preview');
            $token=$start['request']['token'];
            // Test-only representation of a request admitted by an older
            // source roster. The newer runtime must not expand this plan.
            if ($spec['pinned_first_only']??false) {
                $plan=json_decode($start['request']['source_plan'],true,32,JSON_THROW_ON_ERROR);
                $q=achbotProviderStatement($db,'UPDATE storage_maintenance SET source_plan=? WHERE token=?',
                    'ss',[json_encode([$plan[0]],JSON_THROW_ON_ERROR),$token]);
                $q->close();
            }
            $drain=static function() use ($db,$token) {
                for ($i=0;$i<1000;$i++) {
                    $r=achbotStorageSlice($db,9001,100);
                    if (in_array($r['status'],['ready','done'],true)) return achbotStorageRequest($db,$token);
                    if ($r['status']!=='progress') throw new RuntimeException('fixture_retention_slice_'.$r['status']);
                }
                throw new RuntimeException('fixture_retention_incomplete');
            };
            $preview=$drain();
            $q=achbotStorageControl($db,9001,9001,$token,(int)$preview['control_version'],'confirm');
            if ($q['status']!=='queued') throw new RuntimeException('fixture_retention_confirm');
            return ['preview'=>$preview,'done'=>$drain(),'sends'=>$GLOBALS['review_sends']];
        })(),
        'retention_wallet_fixture'=>(static function() use ($db,$spec) {
            require_once dirname($GLOBALS['argv'][1]).'/WalletReports.php';
            $db->begin_transaction();
            try {
                $e=achbotWalletApplyLocked($db,9002,'admin_adjustment',$spec['ref'],1,100,9001);
                achbotWalletReportStageLocked($db,$e['id'],9001);
                $r=achbotProviderRow($db,"SELECT id FROM payment_followup_intents WHERE wallet_entry_id=? AND recipient='9001'",'i',[$e['id']]);
                $db->commit();
            } catch (Throwable $error) {$db->rollback();throw $error;}
            return (int)$r['id'];
        })(),
        'report'=>(static function() use ($db,$spec) {
            require_once dirname($GLOBALS['argv'][1]).'/FollowupOutbox.php';
            $GLOBALS['review_sends']=[];
            $status=achbotFollowupDispatchOne($db,(int)$spec['report']);
            return ['status'=>$status,'sends'=>$GLOBALS['review_sends']];
        })(),
        'issue'=>fixtureManualReceiptIssue($db,$id,(int)($spec['owner']??1001),$method,$spec['service']??null,$spec['network']??null),
        'start'=>achbotPayUxStartManualReceipt($db,$id,$method,(int)($spec['owner']??1001),$spec['expected_mode']??null),
        'admit'=>achbotManualAdmitReceipt($db,$pay,$method,(int)($spec['owner']??1001),$spec['file'],
            'fixture original receipt',inlineKeyboard([[['text'=>'approve','callback_data'=>achbotManualApprovalCallbackData($pay)]]]),
            $spec['expected_mode']??null),
        'approve'=>achbotCheckoutSettleReceipt($db,$id,(int)($spec['owner']??1001),$spec['basis']??'manual',[],(int)($spec['actor']??9001),9001),
        'check'=>achbotManualReceiptCheckApi($db,$id),
        'check_projected'=>fixtureProjection($db,$id,true),
        'project'=>fixtureProjection($db,$id,false),
        'status_click'=>fixtureCustomerStatus($db,$pay,$spec),
        'quote'=>achbotServiceIssueLocked($db,1001,'fixture',$spec['reference'],$spec['request']),
        default=>throw new RuntimeException('fixture_unknown_op'),
    };
    echo json_encode(['ok'=>true,'result'=>$result],JSON_THROW_ON_ERROR);
} catch (Throwable $e) {
    $db->rollback();echo json_encode(['ok'=>false,'reason'=>$e->getMessage()],JSON_THROW_ON_ERROR);
}
"""
# The quote operation must own its SQL transaction just like the real route.
PHP=PHP.replace("    $result=match ($spec['op']) {","    if ($spec['op']==='quote') $db->begin_transaction();\n    $result=match ($spec['op']) {").replace(
    "    echo json_encode(['ok'=>true", "    if ($spec['op']==='quote' && !$db->commit()) throw new RuntimeException('fixture_commit');\n    echo json_encode(['ok'=>true")


from operational_report_fixture import with_message_ack
PHP=with_message_ack(PHP)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-disposable',required=True,action='store_true')
    ap.add_argument('--report',type=Path)
    args=ap.parse_args();cases=[]
    with owned.owned_database(databases=(DB,)) as (work,env):
        cli=['mariadb','--no-defaults','--default-character-set=utf8mb4','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),'-uroot','--batch','--skip-column-names',DB]
        def sql(q):
            return subprocess.run(cli,input="SET time_zone='+00:00';"+q,text=True,encoding="utf-8",env=env,check=True,capture_output=True,timeout=20).stdout.strip()
        sql("""INSERT INTO setting(type,value) VALUES ('BOT_STATES','{"cartToCartAutoAcceptState":"on","cartToCartAutoAcceptTime":5,"cartToCartAutoAcceptType":2}');
            INSERT INTO server_config(id,panel_url,type,username,password)
            VALUES (2,'https://fixture.invalid','pasarguard','fixture','fixture');
            INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES(2,'Fixture','100','fixture','',1,1);
            UPDATE server_config SET provider_connection_id=2,provider_instance_key=REPEAT('a',32),provider_version='5.5.1',provider_enabled=1 WHERE id=2;
            INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
            VALUES(7,1,2,'Fixture',2592000,2147483648,100,'description',1,'fixture','[1,2]');""")
        server=evidence.Server(lambda:sql('SET innodb_lock_wait_timeout=1; UPDATE payment_attempts SET last_checked_at=NOW()'))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        driver=work/'manual.php';driver.write_text(PHP)
        base='http://127.0.0.1:'+str(server.server_port)
        try:
            def run(mode,op,pid=0,**kw):
                p=subprocess.run(['php','-n','-d','extension=mysqlnd','-d','extension=mysqli','-d','extension=curl','-d','extension=mbstring',
                    '-d','allow_url_fopen=0','-d','disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail',
                    str(driver),str(ROOT/'src/Finance/PaymentEvidence.php'),str(work/'mysql.sock'),DB,
                    json.dumps(dict(op=op,pay_id=pid,base=base,**kw)),mode],
                    env=env,capture_output=True,text=True,timeout=25)
                assert p.returncode==0,(p.returncode,p.stdout,p.stderr)
                assert all(x.startswith('[AChBot] ') or x.startswith('achbot_') for x in p.stderr.splitlines()),p.stderr
                return json.loads(p.stdout)
            def result(mode,op,pid=0,**kw):
                r=run(mode,op,pid,**kw);assert r['ok'],r
                return r['result']
            def seed(name,price=1000,kind='INCREASE_WALLET'):
                sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('{name}',1001,'{kind}',{price},UNIX_TIMESTAMP()-600,'pending')")
                return int(sql(f"SELECT id FROM pays WHERE hash_id='{name}'"))
            def balance():return int(sql('SELECT wallet FROM users WHERE userid=1001'))
            def notice(pid,recipient=9001):
                role='customer' if recipient==1001 else 'receipt_notice'
                return int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='receipt_admitted' AND recipient='{recipient}' AND role='{role}'"))
            def send_original(mode,pid,**kw):
                return result(mode,'report',pid,report=notice(pid),**kw)
            def submit(mode,pid,method,file,api=False):
                assert result(mode,'admit',pid,method=method,file=file,api=api) is True
                assert send_original(mode,pid,api=api)['status']=='acknowledged'
            receipt_wait='⏳ رسید در انتظار بررسی است؛ معمولا در کمتر از 3 دقیقه تایید می شود، در ساعات غیر کاری ممکن است تا 30 دقیقه و بیشتر طول بکشد.'
            gift_wait=receipt_wait.replace('رسید در انتظار','درخواست در انتظار')
            unavailable_label='⚠️ اطلاعات پرداخت فعلاً قابل بررسی نیست.'
            monitoring_label='⏳ در انتظار بررسی خودکار'
            def acknowledge_view(mode,pid,waiting):
                r=result(mode,'report',pid,report=notice(pid,1001),api=True)
                assert r['status']=='acknowledged' and len(r['sends'])==1,r
                assert r['sends'][0]['args'][0].count(waiting)==1,r
                assert all(word not in r['sends'][0]['args'][0] for word in ('خودکار','بررسی مدیر','API')),r
                message,digest=sql(f"SELECT message_id,synced_digest FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='receipt_view'").split('\t')
                assert len(digest)==64
                return int(message),digest
            def staff_ack(mode,pid):
                mid=600000+pid
                r=send_original(mode,pid,api=True,response={'ok':True,'result':{'chat':{'id':9001},'message_id':mid}})
                assert r['status']=='acknowledged',r
                return mid
            def staff_buttons(r,mid):
                edits=[e['args'] for e in r['sends'] if e['kind']=='editMessageReplyMarkup' and e['args']['chat_id']==9001]
                assert len(edits)==1 and edits[0]['message_id']==mid,r
                return [b for row in json.loads(edits[0]['reply_markup'])['inline_keyboard'] for b in row]
            def assert_staff(r,mid,pid,label,reject=True):
                buttons=staff_buttons(r,mid)
                h=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                keys={b['callback_data'] for b in buttons}
                assert 'pa_'+h in keys and ('declineAction_'+h in keys)==reject,r
                if label==unavailable_label:
                    assert f'attentionOpenCase_{pid}' not in keys and all(b['text']!=label for b in buttons),r
                else:
                    assert any(b['callback_data']==f'attentionOpenCase_{pid}' and b['text']==label for b in buttons),r
            def assert_credit_notice(r,amount):
                args=r['sends'][0]['args']
                expected=("✅ افزایش حساب شما با موفقیت تایید شد.\n"
                    f"💰 مبلغ <b>{amount:,} تومان</b> به کیف پول شما اضافه شد.\n"
                    "🧰 جهت <b>استفاده از موجودی</b> روی یکی از دکمه های زیر بزنید. همچنین اگر اشتراک دارید می توانید <b>تمدید خودکار</b> را برای آن <b>روشن</b> کنید.\n\n"
                    "💬 پشتیبانی: @fixture_support")
                assert args[0]==expected and args[2]=='HTML' and int(args[3])==1001,r
                assert json.loads(args[1])=={'inline_keyboard':[[
                    {'text':catalog_message('legacy_buttons.buy_subscriptions'),'callback_data':'shortcutBuy'},
                    {'text':catalog_message('legacy_buttons.my_subscriptions'),'callback_data':'shortcutMySubs'}]]},r
            def assert_same_view(mode,pid,view,r):
                message,digest=view
                assert not any(e['kind'] in ('message','photo','editMessageText') for e in r['sends']),r
                assert sql(f"SELECT CONCAT(message_id,':',synced_digest) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='receipt_view'")==f'{message}:{digest}'
                click=result(mode,'status_click',pid,message_id=message)
                assert not click['sends'] and len(click['alerts'])==1,click
                assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='receipt_admitted' AND role='customer'")=='1'
            def roles(pid):
                return sql(f"SELECT GROUP_CONCAT(role ORDER BY role) FROM payment_followup_intents WHERE pay_row_id={pid} AND service_operation_id IS NULL AND stage='wallet_credit'")
            for mode in ('strict','off'):
                def case(name):cases.append(mode+':'+name)
                for method in ('bank_transfer','gift_card','manual_usdt','manual_trx'):
                    pid=seed(mode+'-'+method)
                    r=result(mode,'issue',pid,method=method)
                    assert r['status']=='issued' and result(mode,'issue',pid,method=method)==r,r
                    if method=='bank_transfer':assert 1100<=float(r['amount'])<=1999
                    if method=='gift_card':assert float(r['amount'])==1000
                    if method=='manual_usdt':assert float(r['amount'])==0.01
                    if method=='manual_trx':assert float(r['amount'])==0.1
                    assert run(mode,'issue',pid,method=method,owner=9002)['ok'] is False
                    assert result(mode,'admit',pid,method=method,file='fixture-photo',owner=9002) is False
                    submit(mode,pid,method,'fixture-photo')
                    b=balance()
                    assert run(mode,'approve',pid,actor=1001)['ok'] is False and balance()==b
                    r=result(mode,'approve',pid,actor=9001)
                    assert r['funding']=='wallet_only' and balance()==b+1000 and not r['credit']['replayed'],r
                    assert result(mode,'approve',pid)['credit']['replayed'] and balance()==b+1000
                    assert roles(pid)=='customer,receipt_primary,service_admin,service_channel',roles(pid)
                    case(method+'_actual_issue_and_manual_approval')
                for label,response,expected in (
                    ('exact',{'ok':True,'result':{'chat':{'id':9001},'message_id':222}},'acknowledged'),
                    ('no_op',{'ok':False,'error_code':400,'description':'Bad Request: message is not modified'},'acknowledged'),
                    ('deleted_receipt',{'ok':False,'error_code':400,'description':'Bad Request: message to edit not found'},'skipped'),
                    ('foreign_message',{'ok':True,'result':{'chat':{'id':9001},'message_id':223}},'unknown'),
                    ('foreign_chat',{'ok':True,'result':{'chat':{'id':9002},'message_id':222}},'unknown'),
                ):
                    pid=seed(mode+'-receipt-edit-'+label)
                    result(mode,'issue',pid,method='bank_transfer')
                    submit(mode,pid,'bank_transfer','fixture-identity-edit')
                    assert result(mode,'approve',pid)['funding']=='wallet_only'
                    rid=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND role='receipt_primary' AND kind='edit'"))
                    b=balance()
                    report=result(mode,'report',pid,report=rid,response=response)
                    assert report['status']==('pending' if expected=='unknown' else expected) and len(report['sends'])==1,report
                    assert report['sends'][0]['kind']=='edit_keys' and report['sends'][0]['args'][1:]==[222,9001],report
                    identity=sql(f"SELECT CONCAT(result,':',COALESCE(ack_chat_id,'null'),':',COALESCE(ack_message_id,'null')) FROM payment_followup_attempts WHERE intent_id={rid}")
                    assert identity==(('rejected' if expected=='skipped' else expected)+(':9001:222' if expected=='acknowledged' else ':null:null')),identity
                    assert result(mode,'report',pid,report=rid)['sends']==[] and balance()==b
                    if expected=='unknown':
                        sql(f"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE id={rid}")
                        recovered=result(mode,'report',pid,report=rid)
                        assert recovered['status']=='acknowledged' and recovered['sends'][0]['args'][1:]==[222,9001],recovered
                        assert balance()==b
                    case('original_receipt_edit_identity_'+label)
                # The approving operator receives a standalone report even
                # when general unsolicited notifications are disabled.
                sql("INSERT INTO setting(type,value) VALUES ('ADMIN_NOTIFY_9002','off')")
                pid=seed(mode+'-operator-report')
                result(mode,'issue',pid,method='bank_transfer')
                submit(mode,pid,'bank_transfer','fixture-operator-report')
                b=balance()
                assert result(mode,'approve',pid,actor=9002)['funding']=='wallet_only'
                assert balance()==b+1000
                targets=sql(f"SELECT CONCAT(role,':',recipient) FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit' AND kind='send' ORDER BY role").splitlines()
                assert targets==['customer:1001','report_actor:9002','service_admin:9001','service_channel:@fixture_report'],targets
                for target in ('9001','9002','@fixture_report'):
                    rid=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit' AND recipient='{target}' AND kind='send'"))
                    report=result(mode,'report',pid,report=rid)
                    assert report['status']=='acknowledged' and len(report['sends'])==1,report
                    assert mode+'-operator-report' in report['sends'][0]['args'][0] and '9002' in report['sends'][0]['args'][0],report
                    assert result(mode,'report',pid,report=rid)['sends']==[]
                assert balance()==b+1000
                sql("DELETE FROM setting WHERE type='ADMIN_NOTIFY_9002'")
                case('actual_approver_owner_channel_reports_without_duplicate_money')
                # A malformed, missing, or overlapping configured channel
                # cannot veto an authenticated credit or duplicate the owner.
                for channel_case,destination in (('blank',' '),('malformed','not-a-telegram-destination'),('overflow','9223372036854775808'),('owner_overlap','9001')):
                    pid=seed(mode+'-channel-'+str(len(cases)))
                    result(mode,'issue',pid,method='bank_transfer')
                    submit(mode,pid,'bank_transfer','fixture-report-channel')
                    b=balance()
                    r=result(mode,'approve',pid,report_channel=destination)
                    assert r['funding']=='wallet_only' and balance()==b+1000,r
                    assert result(mode,'approve',pid,report_channel=destination)['credit']['replayed']
                    targets=sql(f"SELECT CONCAT(role,':',recipient) FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit' AND kind='send' ORDER BY role").splitlines()
                    assert targets==['customer:1001','service_admin:9001'],(destination,targets)
                    rid=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND role='service_admin'"))
                    report=result(mode,'report',pid,report=rid,report_channel=destination)
                    assert report['status']=='acknowledged' and len(report['sends'])==1,report
                    assert balance()==b+1000
                    case('report_channel_'+channel_case+'_financial_finality')
                # Telegram usernames are case insensitive; one immutable
                # recipient remains valid if only casing changes.
                pid=seed(mode+'-report-case')
                result(mode,'issue',pid,method='gift_card')
                submit(mode,pid,'gift_card','fixture-report-case')
                assert result(mode,'approve',pid,report_channel='@Fixture_Report')['funding']=='wallet_only'
                rid=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND role='service_channel' AND recipient='@fixture_report'"))
                assert result(mode,'report',pid,report=rid,report_channel='@FIXTURE_REPORT')['status']=='acknowledged'
                case('configured_username_case_normalization')
                # Real typed manual rejection: one report per authorized recipient,
                # moderation control for the acting operator only, no Wallet credit.
                sql("INSERT INTO setting(type,value) VALUES ('ADMIN_NOTIFY_9002','off')")
                for actor in (9001,9002):
                    h=mode+'-reject-report-'+str(actor)
                    pid=seed(h)
                    result(mode,'issue',pid,method='bank_transfer')
                    submit(mode,pid,'bank_transfer','fixture-reject-report')
                    editor='declineActionReason_'+h+'_222'
                    sql(f"UPDATE users SET step='{editor}' WHERE userid={actor}")
                    b=balance()
                    rendered=result(mode,'review',pid,callback='',text='fixture <reason>',step=editor,actor=actor)
                    assert sql(f"SELECT CONCAT(state,':',approved_by) FROM pays WHERE id={pid}")==f'declined:{actor}'
                    targets=sql(f"SELECT recipient FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='manual_reject' AND kind='send' ORDER BY recipient").splitlines()
                    assert targets==(['1001','9001','9002','@fixture_report'] if actor==9002 else ['1001','9001','@fixture_report']),targets
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='manual_reject' AND state<>'acknowledged'")=='0',(rendered,sql(f"SELECT role,recipient,state,last_result FROM payment_followup_intents WHERE pay_row_id={pid}"))
                    sends=[v['args'] for v in rendered['sends'] if v['kind']=='message']
                    cleanup=[v for v in sends if v[1] and json.loads(v[1]).get('remove_keyboard') is True]
                    assert len(cleanup)==1 and cleanup[0][3]==actor,rendered
                    assert sql(f"SELECT CONCAT(step,':',temp IS NULL) FROM users WHERE userid={actor}")=='none:1'
                    sends=[v for v in sends if v not in cleanup]
                    assert sorted(str(v[3]) for v in sends)==targets,(rendered,targets)
                    for body,keys,parse_mode,recipient in sends:
                        assert parse_mode=='HTML'
                        if recipient==1001: assert '&lt;reason&gt;' in body and '<reason>' not in body
                        else:
                            assert str(actor) in body and h in body
                            assert ('banUserDirect_' in (keys or ''))==(recipient==actor),(keys,recipient,actor)
                    result(mode,'review',pid,callback='',text='fixture <reason>',step=editor,actor=actor)
                    assert balance()==b
                    assert int(sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='manual_reject' AND kind='send'"))==len(targets)
                    case('manual_rejection_dedup_owner_actor_channel_'+str(actor))
                sql("DELETE FROM setting WHERE type='ADMIN_NOTIFY_9002'")
                # Real attention detail route: two staff message identities,
                # same-message convergence and retry without a second credit.
                for method in ('bank_transfer','gift_card','manual_usdt','manual_trx'):
                    h=mode+'-attention-'+method
                    pid=seed(h)
                    result(mode,'issue',pid,method=method)
                    submit(mode,pid,method,'fixture-attention-photo')
                    mids={9001:710000+pid,9002:810000+pid}
                    def attention_click(actor,callback,update_id=42001):
                        return result(mode,'review',pid,actor=actor,callback=callback,
                                      message_id=mids[actor],update_id=update_id,attention_ack=True)
                    def callbacks(keys):
                        return {b.get('callback_data') for row in json.loads(keys)['inline_keyboard'] for b in row}
                    for actor,mid in mids.items():
                        opened=attention_click(actor,f'attentionCase_{pid}')
                        edits=[e['args'] for e in opened['sends'] if e['kind']=='edit']
                        assert len(edits)==1 and edits[0][0]==mid,opened
                        assert {'pa_'+h,'declineAction_'+h,f'attentionReceipt_{pid}','attentionInbox'} <= callbacks(edits[0][2]),opened
                    assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='attention' AND retired_reason IS NULL")=='2'
                    b=balance()
                    decision=result(mode,'approve',pid,actor=9002)
                    assert decision['funding']=='wallet_only' and balance()==b+1000,decision
                    fault=dict(fault_actor=9002,fault_message=mids[9002],fault_reply=None)
                    projected=result(mode,'project',pid,**fault)
                    edits=[e['args'] for e in projected['sends'] if e['kind']=='editMessageText' and e['args']['message_id'] in mids.values()]
                    assert {e['chat_id'] for e in edits}==set(mids),projected
                    for e in edits:
                        keys=callbacks(e['reply_markup'])
                        assert not {'pa_'+h,'declineAction_'+h}&keys and {f'attentionReceipt_{pid}','attentionInbox'}<=keys,e
                        assert catalog_message('manual_receipt_final.status_wallet_credited').strip() in e['text'],e
                    assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='attention' AND updated_at>NOW(6)")=='1'
                    sql(f"UPDATE payment_message_refs SET updated_at=NOW(6) WHERE pay_row_id={pid} AND purpose='attention'")
                    retried=result(mode,'project',pid)
                    edits=[e['args'] for e in retried['sends'] if e['kind']=='editMessageText' and e['args']['message_id'] in mids.values()]
                    assert len(edits)==1 and edits[0]['message_id']==mids[9002],retried
                    assert result(mode,'approve',pid)['credit']['replayed'] and balance()==b+1000
                    evidence_view=attention_click(9001,f'attentionReceipt_{pid}',42002)
                    assert any(e['kind']=='photo' for e in evidence_view['sends']),evidence_view
                    attention_click(9001,'attentionInbox',42003)
                    assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE chat_id=9001 AND message_id={mids[9001]}")=='navigation'
                    assert not [e for e in result(mode,'project',pid)['sends'] if e['kind']=='editMessageText' and e['args']['message_id']==mids[9001]]
                    assert balance()==b+1000
                    case('attention_detail_multi_admin_unknown_ack_retry_navigation_'+method)
                # Exercise real attention open/inbox routes plus the common
                # transport mutation boundary. Interleave on a second SQL
                # session while the first send exposes its new message.
                pid=seed(mode+'-attention-generation')
                result(mode,'issue',pid,method='bank_transfer')
                submit(mode,pid,'bank_transfer','fixture-generation-photo')
                other_pid=seed(mode+'-attention-generation-other')
                result(mode,'issue',other_pid,method='bank_transfer')
                submit(mode,other_pid,'bank_transfer','fixture-generation-other-photo')
                actor=9001
                mid=910000+pid
                def open_case(source,update_id,case_id=pid,evidence=False,**kw):
                    return result(mode,'review',case_id,actor=actor,
                        callback=('attentionOpenCase_' if evidence else 'attentionCase_')+str(case_id),
                        message_id=source,update_id=update_id,attention_ack=True,**kw)
                def navigate(source,update_id,**kw):
                    return result(mode,'attention_navigation',pid,actor=actor,
                                  message_id=source,update_id=update_id,**kw)
                assert len(open_case(mid,50001)['sends'])==1
                result(mode,'review',pid,actor=actor,callback='attentionInbox',
                       message_id=mid,update_id=50003,attention_ack=True)
                assert len(navigate(mid,50005,same_request_edits=2)['sends'])==2
                assert not navigate(mid,50005)['sends']
                assert not open_case(mid,50004,case_id=other_pid)['sends']
                assert sql(f"SELECT CONCAT(pay_row_id,':',last_status_update_id,':',retired_reason) FROM payment_message_refs WHERE chat_id={actor} AND message_id={mid}")==f'{pid}:50005:navigation'
                # Fresh deliberate reopen remains usable. Unknown navigation
                # consumes the update and fences the projector.
                assert open_case(mid,50006,case_id=other_pid)['sends']
                assert len(navigate(mid,50007,navigation_reply=None)['sends'])==1
                assert not open_case(mid,50007,case_id=pid)['sends']
                assert sql(f"SELECT CONCAT(pay_row_id,':',last_status_update_id,':',retired_reason) FROM payment_message_refs WHERE chat_id={actor} AND message_id={mid}")==f'{other_pid}:50007:navigation_unknown'
                assert not [e for e in result(mode,'project',other_pid)['sends']
                            if e['kind']=='editMessageText' and e['args']['message_id']==mid]
                # A new epoch may restart the update sequence. A definite
                # target loss is not an ordinary navigation tombstone.
                sql(f"UPDATE payment_message_refs SET last_status_requested_at=DATE_SUB(NOW(6),INTERVAL 8 DAY) WHERE chat_id={actor} AND message_id={mid}")
                replacement=mid+1000000
                reopened=open_case(mid,101,attention_edit_reply={'ok':False,'error_code':400,'description':'Bad Request: message to edit not found'},attention_send_mid=replacement,attention_interleave=True)
                assert [e['kind'] for e in reopened['sends']]==['edit','message'],reopened
                assert sql(f"SELECT CONCAT(last_status_update_id,':',retired_reason) FROM payment_message_refs WHERE chat_id={actor} AND message_id={mid}")=='101:message_missing'
                assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE chat_id={actor} AND message_id={replacement} AND purpose='attention' AND retired_reason IS NULL")=='1'
                assert not open_case(mid,101,attention_send_mid=replacement+1)['sends']
                case('attention_navigation_generation_replay_and_unknown_ack')
                # An acknowledged separate send cannot be navigated before
                # registration. A fresh action afterwards can retire it.
                origin=920000+pid
                first=930000+pid
                second=940000+pid
                third=950000+pid
                opened=open_case(origin,51001,evidence=True,attention_send_mid=first,attention_interleave=True)
                assert [e['kind'] for e in opened['sends']]==['message'],opened
                assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE chat_id={actor} AND message_id={first} AND pay_row_id={pid} AND purpose='attention' AND retired_reason IS NULL")=='1'
                assert sql(f"SELECT CONCAT(purpose,':',last_status_update_id) FROM payment_message_refs WHERE chat_id={actor} AND message_id={origin}")=='staff:51001'
                assert not open_case(origin,51001,evidence=True,attention_send_mid=second)['sends']
                unknown=open_case(origin,51003,evidence=True,attention_send_mid=second,attention_send_unknown=True)
                assert [e['kind'] for e in unknown['sends']]==['message'],unknown
                assert not open_case(origin,51003,evidence=True,attention_send_mid=third)['sends']
                assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE chat_id={actor} AND message_id={second}")=='0'
                assert open_case(origin,51005,evidence=True,attention_send_mid=third)['sends']
                assert len(navigate(first,51006)['sends'])==1
                assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE chat_id={actor} AND message_id={first}")=='navigation'
                before=balance()
                assert result(mode,'approve',pid)['funding']=='wallet_only'
                assert balance()==before+1000
                changed=result(mode,'project',pid)['sends']
                assert any(e['kind']=='editMessageText' and e['args']['message_id']==third for e in changed),changed
                assert not [e for e in changed if e['kind']=='editMessageText' and e['args']['message_id']==first]
                case('attention_publication_interleave_and_evidence_send_replay')
                # Cross-case navigation must distinguish a definite rejection
                # from an unknown edit. The previous card remains visible
                # after a complete 429 or other non-target rejection.
                first_case=seed(mode+'-attention-rejected-switch')
                next_case=seed(mode+'-attention-rejected-switch-next')
                for pay_id in (first_case,next_case):
                    result(mode,'issue',pay_id,method='bank_transfer')
                    submit(mode,pay_id,'bank_transfer','fixture-switch-photo')
                def click_case(pay_id,actor,mid,update_id,**kw):
                    return result(mode,'review',pay_id,actor=actor,callback=f'attentionCase_{pay_id}',
                                  message_id=mid,update_id=update_id,attention_ack=True,**kw)
                def ownership(actor,mid):
                    return sql(f"SELECT CONCAT(pay_row_id,':',IFNULL(retired_reason,'active'),':',last_status_update_id) FROM payment_message_refs WHERE chat_id={actor} AND message_id={mid}")
                rejection_cases=[
                    {'ok':False,'error_code':429,'description':'Too Many Requests','parameters':{'retry_after':60}},
                    {'ok':False,'error_code':400,'description':'Bad Request: can not parse entities'},
                    None,
                ]
                targets=[2100000+first_case*10+i for i in range(len(rejection_cases))]
                for mid in targets:
                    assert [e['kind'] for e in click_case(first_case,9001,mid,52001)['sends']]==['edit']
                for mid,reply in zip(targets,rejection_cases):
                    before_ref=sql(f"SELECT CONCAT(synced_digest,':',updated_at) FROM payment_message_refs WHERE chat_id=9001 AND message_id={mid}")
                    switched=click_case(next_case,9001,mid,52002,attention_edit_reply=reply)
                    assert [e['kind'] for e in switched['sends']]==['edit'],switched
                    expected='navigation_unknown' if reply is None else 'active'
                    assert ownership(9001,mid)==f'{first_case}:{expected}:52002',(reply,ownership(9001,mid))
                    if reply is not None:
                        assert sql(f"SELECT CONCAT(synced_digest,':',updated_at) FROM payment_message_refs WHERE chat_id=9001 AND message_id={mid}")==before_ref
                    assert not click_case(next_case,9001,mid,52002)['sends']
                # A proven uneditable target is retired even when its
                # replacement send has an unknown result. Replaying the
                # opening cannot publish another replacement.
                lost=targets[-1]+1
                new_lost=lost+100000
                assert click_case(first_case,9001,lost,52001)['sends']
                failed=click_case(next_case,9001,lost,52002,
                    attention_edit_reply={'ok':False,'error_code':400,'description':"Bad Request: message can't be edited"},
                    attention_send_mid=new_lost,attention_send_unknown=True)
                assert [e['kind'] for e in failed['sends']]==['edit','message'],failed
                assert ownership(9001,lost)==f'{first_case}:message_not_editable:52002'
                assert not ownership(9001,new_lost)
                assert not click_case(next_case,9001,lost,52002,attention_send_mid=new_lost+1)['sends']
                b=balance()
                assert result(mode,'approve',first_case,actor=9002)['funding']=='wallet_only'
                assert balance()==b+1000
                changes=result(mode,'project',first_case)['sends']
                edits=[e['args'] for e in changes if e['kind']=='editMessageText' and e['args']['message_id'] in targets+[lost]]
                assert {e['message_id'] for e in edits}==set(targets[:2]),changes
                h=sql(f"SELECT hash_id FROM pays WHERE id={first_case}")
                for e in edits:
                    assert not {'pa_'+h,'declineAction_'+h}&callbacks(e['reply_markup']),e
                assert result(mode,'approve',first_case)['credit']['replayed'] and balance()==b+1000
                assert sql(f"SELECT state FROM pays WHERE id={next_case}")=='have_sent'
                case('attention_cross_case_definite_rejection_keeps_active_projection')
                # The same physically editable card may have been retired
                # permanently after a permission change. Preserve its
                # tombstone while publishing and registering a new card.
                actor=9002
                old=2200000+next_case*10
                fresh=old+1
                receipt_before=sql(f"SELECT payid,message_id,chat_id,admins_messages FROM pays WHERE id={next_case}")
                assert [e['kind'] for e in click_case(next_case,actor,old,53001)['sends']]==['edit']
                sql(f"UPDATE users SET isAdmin=0 WHERE userid={actor}")
                try:
                    result(mode,'project',next_case)
                    assert ownership(actor,old)==f'{next_case}:access_revoked:53001'
                    assert not click_case(next_case,actor,old,53002)['sends']
                finally:
                    sql(f"UPDATE users SET isAdmin=1 WHERE userid={actor}")
                inbox=result(mode,'review',next_case,actor=actor,callback='attentionInbox',
                             message_id=old,update_id=53003,attention_ack=True)
                assert [e['kind'] for e in inbox['sends']]==['edit'],inbox
                assert ownership(actor,old)==f'{next_case}:access_revoked:53003'
                b=balance()
                reopened=click_case(next_case,actor,old,53004,attention_send_mid=fresh,attention_interleave=True)
                assert [e['kind'] for e in reopened['sends']]==['message'],reopened
                assert ownership(actor,old)==f'{next_case}:access_revoked:53004'
                assert ownership(actor,fresh)==f'{next_case}:active:53004'
                assert not click_case(next_case,actor,old,53004,attention_send_mid=fresh+1)['sends']
                assert sql(f"SELECT payid,message_id,chat_id,admins_messages FROM pays WHERE id={next_case}")==receipt_before
                assert balance()==b
                assert result(mode,'approve',next_case,actor=9001)['funding']=='wallet_only'
                assert balance()==b+1000
                changes=result(mode,'project',next_case)['sends']
                edits=[e['args'] for e in changes if e['kind']=='editMessageText' and e['args']['message_id'] in (old,fresh)]
                assert [e['message_id'] for e in edits]==[fresh],changes
                h=sql(f"SELECT hash_id FROM pays WHERE id={next_case}")
                assert not {'pa_'+h,'declineAction_'+h}&callbacks(edits[0]['reply_markup']),edits
                assert ownership(actor,old)==f'{next_case}:access_revoked:53004'
                assert result(mode,'approve',next_case)['credit']['replayed'] and balance()==b+1000
                case('attention_restored_admin_reopens_with_new_tracked_card')
                # Original admission commits without Telegram. Lost ACK never
                # causes auto-resend, changes evidence, or gates money.
                for method in ('bank_transfer','gift_card','manual_usdt','manual_trx'):
                    pid=seed(mode+'-recover-'+method)
                    result(mode,'issue',pid,method=method)
                    assert result(mode,'attention',pid) is False
                    assert result(mode,'admit',pid,method=method,file='fixture-original-photo')
                    assert result(mode,'attention',pid) is True
                    assert sql(f"SELECT CONCAT(p.state,':',a.stage,':',p.message_id IS NULL) FROM pays p JOIN payment_attempts a ON a.pay_row_id=p.id WHERE p.id={pid}")=='have_sent:review:1'
                    b=balance();cb=f'attentionReceipt_{pid}'
                    assert not result(mode,'review',pid,callback=cb,actor=1001)['sends']
                    assert not result(mode,'review',pid,callback=cb,chat=1001)['sends']
                    assert result(mode,'admit',pid,method=method,file='replacement-photo') is False
                    lost=send_original(mode,pid,method=method,fail_send=True)
                    assert lost['status']=='unknown' and len(lost['sends'])==1 and lost['sends'][0]['args'][0]=='fixture-original-photo',lost
                    assert send_original(mode,pid)['sends']==[]
                    assert result(mode,'report',pid,report=notice(pid,1001))['status']=='acknowledged'
                    recovered=result(mode,'review',pid,callback=cb,update_id=10001)
                    assert len(recovered['sends'])==1 and recovered['sends'][0]['args'][0]=='fixture-original-photo',recovered
                    assert not result(mode,'review',pid,callback=cb,update_id=10001)['sends']
                    assert balance()==b and result(mode,'attention',pid)
                    assert result(mode,'approve',pid)['funding']=='wallet_only'
                    assert result(mode,'approve',pid)['credit']['replayed'] and balance()==b+1000
                    assert not result(mode,'review',pid,callback=cb,update_id=10002)['sends']
                    assert result(mode,'attention',pid) is True # original unknown remains auditable
                    assert result(mode,'outcome',pid)=='wallet_credited'
                    case(method+'_lost_receipt_ack_recovery_and_independent_report')
                # A failed outbox write must roll back the entire admission.
                pid=seed(mode+'-admit-rollback')
                result(mode,'issue',pid,method='bank_transfer')
                sql("CREATE TRIGGER fixture_receipt_outbox_fail BEFORE INSERT ON payment_followup_intents FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture admission failure'")
                try:
                    assert result(mode,'admit',pid,file='rolled-back-photo') is False
                    assert sql(f"SELECT state FROM pays WHERE id={pid}")=='pending'
                    assert sql(f"SELECT stage FROM payment_attempts WHERE pay_row_id={pid}")=='pending'
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid}")=='0'
                finally:
                    sql('DROP TRIGGER fixture_receipt_outbox_fail')
                assert result(mode,'admit',pid,file='real-photo') is True
                assert send_original(mode,pid)['sends'][0]['args'][0]=='real-photo'
                case('receipt_outbox_atomic_rollback')
                # Concurrent uploads cannot replace the first admitted evidence.
                pid=seed(mode+'-admit-concurrent')
                result(mode,'issue',pid,method='bank_transfer')
                files=['race-photo-a','race-photo-b']
                with ThreadPoolExecutor(max_workers=2) as pool:
                    admitted=list(pool.map(lambda f:result(mode,'admit',pid,file=f),files))
                assert sum(admitted)==1,admitted
                winner=files[admitted.index(True)]
                assert send_original(mode,pid)['sends'][0]['args'][0]==winner
                assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='receipt_admitted' AND role='customer'")=='1'
                case('receipt_concurrent_original_winner')
                # The financial decision may commit while the staff send is in flight.
                pid=seed(mode+'-late-staff-ack')
                result(mode,'issue',pid,method='bank_transfer')
                assert result(mode,'admit',pid,file='late-staff-photo')
                b=balance()
                wire=send_original(mode,pid,approve_during_send=True)
                assert wire['status']=='acknowledged' and balance()==b+1000,wire
                assert 'pa_' in wire['sends'][0]['args'][2]
                edit=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit' AND kind='edit' AND recipient='9001'"))
                wire=result(mode,'report',pid,report=edit)
                assert wire['status']=='acknowledged' and wire['sends'][0]['args'][1]==222 and 'pa_' not in wire['sends'][0]['args'][0],wire
                customer=result(mode,'report',pid,report=notice(pid,1001))
                assert customer['status']=='acknowledged' and len(customer['sends'])==1,customer
                assert 'کیف پول' in customer['sends'][0]['args'][0] and 'مهلت پرداخت' not in customer['sends'][0]['args'][0],customer
                assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='receipt_view'")=='1'
                assert result(mode,'approve',pid)['credit']['replayed'] and balance()==b+1000
                case('receipt_late_ack_after_financial_commit')
                # A definite 429 is retryable only after retry_after; each recipient is independent.
                pid=seed(mode+'-receipt-rate-limit')
                result(mode,'issue',pid,method='bank_transfer')
                assert result(mode,'admit',pid,file='rate-limit-photo')
                r=send_original(mode,pid,response={'ok':False,'error_code':429,'description':'Too Many Requests','parameters':{'retry_after':60}})
                assert r['status']=='pending',r
                assert not send_original(mode,pid)['sends']
                assert result(mode,'report',pid,report=notice(pid,1001))['status']=='acknowledged'
                assert sql(f"SELECT retry_after_seconds FROM payment_followup_attempts WHERE intent_id={notice(pid)} ORDER BY id DESC LIMIT 1")=='60'
                sql(f"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE id={notice(pid)}")
                assert send_original(mode,pid)['status']=='acknowledged'
                case('receipt_rate_limit_and_independent_customer')
                pid=seed(mode+'-recover-typed-gift')
                result(mode,'issue',pid,method='gift_card',api=True)
                code=evidence.fixture_gift_code(mode+'-recover-typed-gift')
                assert result(mode,'admit',pid,method='gift_card',file=code,api=True)
                # Preserve the exact established typed-gift waiting line
                # in the real receipt-admitted customer delivery.
                customer=result(mode,'report',pid,report=notice(pid,1001),api=True)
                waiting='⏳ درخواست در انتظار بررسی است؛ معمولا در کمتر از 3 دقیقه تایید می شود، در ساعات غیر کاری ممکن است تا 30 دقیقه و بیشتر طول بکشد.'
                assert customer['status']=='acknowledged' and len(customer['sends'])==1,customer
                assert customer['sends'][0]['args'][0].count(waiting)==1,customer
                recovered=result(mode,'review',pid,callback=f'attentionReceipt_{pid}',api=True)
                assert len(recovered['sends'])==1 and recovered['sends'][0]['kind']=='message' and code in recovered['sends'][0]['args'][0],recovered
                assert sql(f'SELECT state FROM pays WHERE id={pid}')=='have_sent'
                b=balance()
                assert result(mode,'approve',pid)['funding']=='wallet_only' and balance()==b+1000
                assert result(mode,'approve',pid)['credit']['replayed'] and balance()==b+1000
                case('typed_gift_lost_receipt_ack_recovery')
                pid=seed(mode+'-rejected-receipt')
                result(mode,'issue',pid,method='bank_transfer')
                assert result(mode,'admit',pid,file='original-photo')
                aid=sql(f'SELECT id FROM payment_attempts WHERE pay_row_id={pid}')
                assert result(mode,'attention',pid) is True
                assert not result(mode,'review',pid,callback=f'gatewayReview_H_{aid}')['sends']
                assert result(mode,'attention',pid) is True
                b=balance()
                assert run(mode,'reject',pid,actor=1001)['ok'] is False
                assert result(mode,'reject',pid)=='declined'
                assert result(mode,'attention',pid) is False
                assert result(mode,'admit',pid,file='original-photo') is False
                late=send_original(mode,pid)
                assert late['status']=='acknowledged' and 'pa_' not in late['sends'][0]['args'][2]
                assert not result(mode,'review',pid,callback=f'attentionReceipt_{pid}')['sends']
                assert run(mode,'approve',pid)['ok'] is False and balance()==b
                case('rejected_receipt_cannot_reopen_archive_callback_inert')
                pid=seed(mode+'-orphan',kind='BUY_SUB')
                assert run(mode,'issue',pid,method='bank_transfer')['reason']=='checkout_service_invoice_missing'
                assert sql(f'SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}')=='0'
                case('no_orphan_service_invoice')
                pid=seed(mode+'-timer')
                result(mode,'issue',pid,method='bank_transfer')
                submit(mode,pid,'bank_transfer','fixture-timer')
                b=balance()
                assert run(mode,'approve',pid,basis='bank_timer',actor=0)['ok'] is False and balance()==b
                assert result(mode,'approve',pid)['funding']=='wallet_only' and balance()==b+1000
                assert roles(pid)=='customer,receipt_primary,service_admin,service_channel',roles(pid)
                case('retired_timer_cannot_credit')
                # The real bank checker must find and consume exactly the
                # provider-owned original SMS, then use the common funding
                # transaction even when the local service is invalidated.
                q=dict(kind='BUY',variant='standard',price=100,server_id=2,plan_id=7,order_id=0,
                    quantity=1,days=30,volume=2,remark='fixture',uuid='',naming_mode='fixed',explicit_name=True)
                # A committed service supersession between receipt claim and
                # Telegram ACK must not lose the original evidence or reopen
                # the retired service. All photo methods share this path.
                for method in ('bank_transfer','gift_card','manual_usdt','manual_trx'):
                    for lost in (False,True):
                        name=mode+'-inflight-'+method+('-lost' if lost else '-ack')
                        oid=result(mode,'quote',reference=name,request=q)
                        pid=seed(name,price=100,kind='BUY_SUB')
                        result(mode,'issue',pid,method=method,service=oid)
                        token=result(mode,'admit',pid,method=method,file='original-inflight-photo')
                        assert token
                        sql(f"UPDATE pays SET state='service_superseded' WHERE id={pid}; UPDATE service_operations SET stage='cancelled' WHERE id={oid}")
                        b=balance()
                        if lost:
                            assert result(mode,'attention',pid) is True
                            assert result(mode,'admit',pid,method=method,file='replacement-photo') is False
                            recovered=send_original(mode,pid,fail_send=True)
                            assert recovered['status']=='unknown' and len(recovered['sends'])==1
                            recovered=result(mode,'review',pid,callback=f'attentionReceipt_{pid}')
                            assert len(recovered['sends'])==1 and recovered['sends'][0]['args'][0]=='original-inflight-photo'
                        else:
                            assert send_original(mode,pid)['status']=='acknowledged'
                        assert sql(f"SELECT state FROM pays WHERE id={pid}")=='service_superseded'
                        assert result(mode,'attention',pid) is True
                        assert run(mode,'approve',pid,basis='bank_timer',actor=0)['ok'] is False and balance()==b
                        assert result(mode,'approve',pid)['funding']=='request_invalidated'
                        assert balance()==b+100 and result(mode,'approve',pid)['credit']['replayed']
                        assert sql(f"SELECT stage FROM service_operations WHERE id={oid}")=='cancelled'
                        assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{oid}'")=='0'
                case('superseded_receiving_ack_and_recovery_all_photo_methods')
                case('superseded_receipt_requires_verified_or_staff_approval')
                # Typed gift code and receipt claim must commit atomically.
                name=mode+'-atomic-typed-gift'
                oid=result(mode,'quote',reference=name,request=q)
                pid=seed(name,price=100,kind='BUY_SUB')
                result(mode,'issue',pid,method='gift_card',api=True,service=oid)
                code=evidence.fixture_gift_code(name)
                sql("""\nDELIMITER //
CREATE TRIGGER fixture_receiving_fail BEFORE UPDATE ON payment_attempts
FOR EACH ROW BEGIN
    IF NEW.stage='review' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture receiving rollback';
    END IF;
END//
DELIMITER ;
""")
                try:
                    assert result(mode,'admit',pid,method='gift_card',file=code,api=True) is False
                    assert sql(f"SELECT CONCAT(stage,':',evidence_code IS NULL,':',review_notice_claim_token IS NULL) FROM payment_attempts WHERE pay_row_id={pid}")=='pending:1:1'
                finally:sql('DROP TRIGGER fixture_receiving_fail')
                assert result(mode,'admit',pid,method='gift_card',file=code,api=True)
                sql(f"UPDATE pays SET state='service_superseded' WHERE id={pid}; UPDATE service_operations SET stage='cancelled' WHERE id={oid}")
                assert result(mode,'attention',pid)
                assert result(mode,'admit',pid,method='gift_card',file=evidence.fixture_gift_code(name+'-other'),api=True) is False
                recovered=result(mode,'review',pid,callback=f'attentionReceipt_{pid}',api=True)
                assert len(recovered['sends'])==1 and code in recovered['sends'][0]['args'][0]
                assert sql(f"SELECT state FROM pays WHERE id={pid}")=='service_superseded'
                b=balance()
                assert result(mode,'approve',pid)['funding']=='request_invalidated' and balance()==b+100
                assert result(mode,'approve',pid)['credit']['replayed'] and balance()==b+100
                case('typed_gift_claim_atomic_and_superseded_recovery')
                # A closed service can receive original late proof but never a new service.
                name=mode+'-unstarted-superseded'
                oid=result(mode,'quote',reference=name,request=q)
                pid=seed(name,price=100,kind='BUY_SUB')
                result(mode,'issue',pid,method='bank_transfer',service=oid)
                sql(f"UPDATE pays SET state='service_superseded' WHERE id={pid}; UPDATE service_operations SET stage='cancelled' WHERE id={oid}")
                assert result(mode,'issue',pid,method='bank_transfer',service=oid)['status']=='closed'
                assert result(mode,'admit',pid,file='new-photo',owner=9002) is False
                submit(mode,pid,'bank_transfer','original-late-photo')
                assert result(mode,'attention',pid) is True
                b=balance()
                assert result(mode,'approve',pid)['funding']=='request_invalidated' and balance()==b+100
                assert result(mode,'approve',pid)['credit']['replayed'] and balance()==b+100
                assert sql(f"SELECT stage FROM service_operations WHERE id={oid}")=='cancelled'
                case('superseded_unstarted_late_evidence_wallet_only_never_reopens')

                # Deadline is fixed on issuance; settings and repeated clicks do not move it.
                # Inject only the clock into the genuine expiry transaction.
                name=mode+'-invoice-expiry'
                oid=result(mode,'quote',reference=name,request=q)
                pid=seed(name,price=100,kind='BUY_SUB')
                result(mode,'issue',pid,method='bank_transfer',service=oid)
                issued,deadline,grace=map(int,sql(f"SELECT CONCAT(UNIX_TIMESTAMP(created_at),':',invoice_expires_at,':',receipt_grace_seconds) FROM payment_attempts WHERE pay_row_id={pid}").split(':'))
                assert deadline-issued==21600 and grace==900
                sql("UPDATE setting SET value=JSON_SET(value,'$.paymentManualHours',1,'$.paymentReceiptGraceMinutes',1) WHERE type='BOT_STATES'")
                assert result(mode,'issue',pid,method='bank_transfer',service=oid)['status']=='issued'
                assert result(mode,'start',pid,method='bank_transfer',owner=9002) is False
                assert result(mode,'start',pid,method='bank_transfer') is True
                start=int(sql(f"SELECT receipt_started_at FROM payment_attempts WHERE pay_row_id={pid}"))
                assert result(mode,'start',pid,method='bank_transfer') is True
                assert sql(f"SELECT CONCAT(invoice_expires_at,':',receipt_grace_seconds,':',receipt_started_at) FROM payment_attempts WHERE pay_row_id={pid}")==f'{deadline}:{grace}:{start}'
                sql("UPDATE setting SET value=JSON_REMOVE(value,'$.paymentManualHours','$.paymentReceiptGraceMinutes') WHERE type='BOT_STATES'")
                assert result(mode,'receipt_deadline',attempt={'invoice_expires_at':deadline,'receipt_grace_seconds':grace,'receipt_started_at':deadline-1})==deadline-1+grace
                assert result(mode,'receipt_deadline',attempt={'invoice_expires_at':deadline,'receipt_grace_seconds':grace,'receipt_started_at':deadline})==deadline
                assert result(mode,'expire',pid,clock=deadline-1) is False
                assert result(mode,'expire',pid,clock=deadline) is True
                assert result(mode,'expire',pid,clock=deadline+1) is False
                assert sql(f"SELECT state FROM pays WHERE id={pid}")=='expired'
                assert result(mode,'issue',pid,method='bank_transfer',service=oid)['status']=='closed'
                assert sql(f"SELECT stage FROM service_operations WHERE id={oid}")=='cancelled'
                submit(mode,pid,'bank_transfer','late-expired-original-photo')
                b=balance()
                assert result(mode,'approve',pid)['funding']=='request_invalidated' and balance()==b+100
                assert result(mode,'approve',pid)['credit']['replayed'] and balance()==b+100
                assert sql(f"SELECT stage FROM service_operations WHERE id={oid}")=='cancelled'
                case('pinned_deadline_nonextendable_grace_late_wallet_once')
                for method in ('bank_transfer','gift_card'):
                    name=mode+'-started-superseded-'+method
                    oid=result(mode,'quote',reference=name,request=q)
                    pid=seed(name,price=100,kind='BUY_SUB')
                    api=method=='gift_card'
                    result(mode,'issue',pid,method=method,service=oid,api=api)
                    assert result(mode,'start',pid,method=method,expected_mode='topup',api=api) is False
                    assert result(mode,'start',pid,method=method,expected_mode='standard',api=api) is True
                    sql(f"UPDATE pays SET state='service_superseded' WHERE id={pid}; UPDATE service_operations SET stage='cancelled' WHERE id={oid}")
                    file=evidence.fixture_gift_code(name) if api else 'original-photo'
                    assert result(mode,'admit',pid,method=method,file=file,expected_mode='topup',api=api) is False
                    token=result(mode,'admit',pid,method=method,file=file,expected_mode='standard',api=api)
                    assert token is True
                    assert send_original(mode,pid,api=api)['status']=='acknowledged'
                    b=balance()
                    assert result(mode,'approve',pid)['funding']=='request_invalidated' and balance()==b+100
                    assert result(mode,'approve',pid)['credit']['replayed'] and balance()==b+100
                case('superseded_started_receipt_preserves_original_family_and_money')
                oid=result(mode,'quote',reference=mode+'-buy',request=q)
                pid=seed(mode+'-sms',price=100,kind='BUY_SUB')
                r=result(mode,'issue',pid,method='bank_transfer',api=True,service=oid)
                assert result(mode,'admit',pid,file='fixture-sms',api=True)
                assert send_original(mode,pid,api=True,fail_send=True)['status']=='unknown'
                # Exercise the actual checker through admission and durable
                # observations, not an injected evidence_state renderer row.
                b=balance()
                def check_observation(expected,stored):
                    sql(f"UPDATE payment_attempts SET evidence_next_check_at=NOW() WHERE pay_row_id={pid}")
                    assert result(mode,'check',pid)==expected
                    assert sql(f"SELECT CONCAT(stage,':',evidence_state,':',evidence_claim_token IS NULL,':',evidence_next_check_at>NOW()) FROM payment_attempts WHERE pay_row_id={pid}")==f'review:{stored}:1:1'
                    assert sql(f"SELECT state FROM pays WHERE id={pid}")=='have_sent'
                    assert balance()==b
                check_observation('monitoring','monitoring')
                reads=server.read_requests
                server.read_faults=[503]
                check_observation('monitoring','monitoring')
                assert not server.read_faults and server.read_requests>reads+1
                reads=server.read_requests
                server.read_faults=[503]*3
                check_observation('unavailable','unavailable')
                assert not server.read_faults and server.read_requests==reads+3
                assert result(mode,'attention',pid) is True
                assert sql(f"SELECT COUNT(*) FROM payment_transactions WHERE attempt_id=(SELECT id FROM payment_attempts WHERE pay_row_id={pid})")=='0'
                assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='receipt_admitted' AND role='customer'")=='1'
                check_observation('monitoring','monitoring')
                case('bank_read_unavailable_persists_and_recovers_to_monitoring')
                sql(f"UPDATE payment_attempts SET evidence_next_check_at=NOW() WHERE pay_row_id={pid}")
                ident='100' if mode=='strict' else '200'
                now=datetime.now(timezone.utc).replace(microsecond=0)
                server.messages[ident]=dict(id=int(ident),public_uid='UID'+ident,provider='BANK_FIXTURE',provider_sms_id='sms'+ident,
                    sender='BANK',mobile_source='phone',bank_key='fixture',rule_id=7,amount=int(float(r['amount'])),display_unit='toman',
                    sms_date=now.strftime('%Y-%m-%d'),sms_time=now.strftime('%H:%M:%S'),created_at=now.strftime('%Y-%m-%d %H:%M:%S'),status='ready')
                sql('UPDATE server_info SET active=0 WHERE id=2')
                b=balance();server.fail_once=True
                assert result(mode,'check',pid)=='pending' and balance()==b
                # An unavailable readback after durable consumption dispatch
                # is an uncertain effect, NOT the pre-dispatch outage state.
                assert sql(f"SELECT evidence_state FROM payment_attempts WHERE pay_row_id={pid}")=='uncertain'
                server.read_faults=[503]*3
                check_observation('pending','uncertain')
                assert not server.read_faults and server.consumes[ident]==1
                assert run(mode,'reject',pid)['reason']=='manual_reject_original_evidence_pending'
                sql(f'UPDATE payment_attempts SET evidence_next_check_at=NOW() WHERE pay_row_id={pid}')
                assert result(mode,'check',pid)=='settled' and balance()==b+100
                assert result(mode,'check',pid)=='settled' and balance()==b+100 and server.consumes[ident]==1
                assert sql(f'SELECT wallet_funding_result FROM payment_attempts WHERE pay_row_id={pid}')=='request_invalidated'
                sql('UPDATE server_info SET active=1 WHERE id=2')
                assert roles(pid)=='customer,service_admin,service_channel',roles(pid)
                assert sql(f"SELECT COUNT(*) FROM payment_followup_attempts a JOIN payment_followup_intents f ON f.id=a.intent_id WHERE f.pay_row_id={pid} AND f.stage='receipt_admitted' AND a.result='acknowledged'")=='0'
                case('actual_bank_scan_without_staff_ack_service_invalidated')
                case('dispatched_bank_read_failure_retains_uncertain_effect')
                # A receipt already submitted before service supersession is
                # still real money. Never revive the invalidated service.
                oid=result(mode,'quote',reference=mode+'-superseded',request=q)
                pid=seed(mode+'-superseded',price=100,kind='BUY_SUB')
                issued=result(mode,'issue',pid,method='bank_transfer',api=True,service=oid)
                submit(mode,pid,'bank_transfer','fixture-late-sms',api=True)
                sql(f"UPDATE pays SET state='service_superseded' WHERE id={pid}")
                ident='101' if mode=='strict' else '201'
                now=datetime.now(timezone.utc).replace(microsecond=0)
                server.messages[ident]=dict(id=int(ident),public_uid='UID'+ident,provider='BANK_FIXTURE',provider_sms_id='sms'+ident,
                    sender='BANK',mobile_source='phone',bank_key='fixture',rule_id=7,amount=int(float(issued['amount'])),display_unit='toman',
                    sms_date=now.strftime('%Y-%m-%d'),sms_time=now.strftime('%H:%M:%S'),created_at=now.strftime('%Y-%m-%d %H:%M:%S'),status='ready')
                b=balance()
                assert result(mode,'check',pid)=='settled' and balance()==b+100
                assert result(mode,'check',pid)=='settled' and balance()==b+100 and server.consumes[ident]==1
                assert sql(f"SELECT wallet_funding_result FROM payment_attempts WHERE pay_row_id={pid}")=='request_invalidated'
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{oid}'")=='0'
                assert sql(f"SELECT GROUP_CONCAT(recipient ORDER BY recipient) FROM payment_followup_intents WHERE pay_row_id={pid} AND role IN ('service_admin','service_channel')")=='9001,@fixture_report'
                rid=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND role='service_channel'"))
                report=result(mode,'report',pid,report=rid)
                assert report['status']=='acknowledged' and len(report['sends'])==1,report
                text=report['sends'][0]['args'][0]
                assert 'API' in text and mode+'-superseded' in text and catalog_message('operational_reports.service_superseded').strip() in text,text
                case('superseded_api_wallet_report_searchable_and_delivered')
                case('superseded_submitted_api_receipt_credits_without_service')
                # An unfunded superseded receipt must still allow a real reject,
                # not require a removed archive or silently remain in review.
                oid=result(mode,'quote',reference=mode+'-superseded-reject',request=q)
                pid=seed(mode+'-superseded-reject',price=100,kind='BUY_SUB')
                result(mode,'issue',pid,method='bank_transfer',service=oid)
                submit(mode,pid,'bank_transfer','fixture-superseded-reject')
                sql(f"UPDATE pays SET state='service_superseded' WHERE id={pid}")
                b=balance()
                assert result(mode,'attention',pid) is True
                assert result(mode,'reject',pid)=='declined' and balance()==b
                assert result(mode,'attention',pid) is False
                assert sql(f"SELECT stage FROM service_operations WHERE id={oid}")=='cancelled'
                case('superseded_unfunded_receipt_reject_without_archive')
                pid=seed(mode+'-gift-api',price=1000)
                result(mode,'issue',pid,method='gift_card',api=True)
                code=evidence.fixture_gift_code(mode+'-gift-api')
                server.card=dict(card_uuid='CARD_'+mode,status='active',game_key='fixture',redeem_value_id=42,
                    redeem_amount=1000,display_amount=1000,face_value=10,currency_label='fixture',order_id=1234,
                    order_number='WEB-2026-0042',order_created_at='2026-09-09T07:00:00+00:00',created_at='2026-09-10T08:05:00+00:00')
                assert result(mode,'admit',pid,method='gift_card',api=True,file=code)
                mid=staff_ack(mode,pid);view=acknowledge_view(mode,pid,gift_wait)
                b=balance();consumes=server.gift_consumes
                verifies=server.verify_requests
                server.verify_faults=[503]*3
                check_observation('unavailable','unavailable')
                assert not server.verify_faults and server.verify_requests==verifies+3
                projected=result(mode,'project',pid,api=True)
                assert_staff(projected,mid,pid,unavailable_label)
                assert_same_view(mode,pid,view,projected)
                assert server.gift_consumes==consumes
                assert result(mode,'attention',pid) is True
                assert sql(f"SELECT COUNT(*) FROM payment_transactions WHERE attempt_id=(SELECT id FROM payment_attempts WHERE pay_row_id={pid})")=='0'
                sql(f"UPDATE payment_attempts SET evidence_next_check_at=NOW() WHERE pay_row_id={pid}")
                # Recovery uses the existing read retry and original proof owner.
                server.verify_faults=[503]
                # The original issuer commits the redeem but returns a failed
                # response. Both the initial and pending-handle gift checker
                # must retain the same journal identity without double redeem.
                server.gift_fail_once=True
                assert result(mode,'check',pid)=='pending' and balance()==b
                assert not server.verify_faults and server.gift_consumes==consumes+1
                assert sql(f"SELECT evidence_state FROM payment_attempts WHERE pay_row_id={pid}")=='uncertain'
                original_op=sql(f"SELECT evidence_operation FROM payment_transactions WHERE attempt_id=(SELECT id FROM payment_attempts WHERE pay_row_id={pid})")
                assert len(original_op)==64
                assert run(mode,'reject',pid)['reason']=='manual_reject_original_evidence_pending'
                sql(f"UPDATE payment_attempts SET evidence_next_check_at=NOW() WHERE pay_row_id={pid}")
                # Fail the actual local money insertion after recovery of the
                # original external consume. The protected proof must survive.
                sql("CREATE TRIGGER fixture_credit_fail BEFORE INSERT ON wallet_entries FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture'")
                try:
                    r=run(mode,'check',pid)
                    assert not r['ok'] and balance()==b,r
                    assert not server.verify_faults and server.gift_consumes==consumes+1
                    assert sql(f"SELECT evidence_state FROM payment_attempts WHERE pay_row_id={pid}")=='proven'
                    assert sql(f"SELECT evidence_operation FROM payment_transactions WHERE attempt_id=(SELECT id FROM payment_attempts WHERE pay_row_id={pid})")==original_op
                finally:sql('DROP TRIGGER fixture_credit_fail')
                case('gift_pending_original_handle_resumes_without_duplicate_consume')
                projected=result(mode,'project',pid,api=True)
                assert_staff(projected,mid,pid,'⏳ در حال تأیید شواهد پرداخت',reject=False)
                assert_same_view(mode,pid,view,projected)
                assert run(mode,'reject',pid)['reason']=='manual_reject_original_evidence_pending'
                assert result(mode,'check',pid)=='settled' and balance()==b+1000
                assert result(mode,'check',pid)=='settled' and balance()==b+1000
                assert roles(pid)=='customer,receipt_primary,service_admin,service_channel',roles(pid)
                case('actual_gift_proven_local_rollback_recovery_reject_denied')
                projected=result(mode,'project',pid)
                edits=[e['args'] for e in projected['sends'] if e['kind']=='editMessageText']
                assert len(edits)==1 and edits[0]['message_id']==view[0] and gift_wait not in edits[0]['text'],projected
                assert 'به کیف پول شما اضافه شد' in edits[0]['text'],projected
                iid=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit' AND role='customer'"))
                delivered=result(mode,'report',pid,report=iid)
                assert delivered['status']=='acknowledged' and len(delivered['sends'])==1,delivered
                assert_credit_notice(delivered,1000)
                assert not result(mode,'report',pid,report=iid)['sends']
                assert not result(mode,'status_click',pid,message_id=view[0])['sends']
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{pid}'")=='1'
                case('gift_verify_unavailable_recovers_original_proof')
                case('actual_gift_outage_staff_distinction_shared_customer_view')

                # Existing cooldown policy must use current receipt facts,
                # not retired approved rows or automatic settlements.
                price=5421 if mode=='strict' else 5422
                now=int(datetime.now(timezone.utc).timestamp())
                old=seed(mode+'-cooldown-paid',price=price)
                sql(f'UPDATE pays SET request_date={now-500} WHERE id={old}')
                result(mode,'issue',old,method='bank_transfer')
                submit(mode,old,'bank_transfer','cooldown-paid-photo')
                result(mode,'approve',old)
                fresh=seed(mode+'-cooldown-fresh',price=price)
                result(mode,'issue',fresh,method='bank_transfer')
                msg=result(mode,'duplicate_guard',fresh,clock=now)
                assert isinstance(msg,str) and 'تایید' in msg,msg
                assert result(mode,'duplicate_guard',fresh,clock=now,policy={'receiptApprovedMinutes':5}) is None
                assert result(mode,'duplicate_guard',fresh,clock=now,policy={'receiptApprovedMinutes':0})==msg
                case('current_manual_approval_cooldown_preserves_configured_policy')

                price+=100
                old=seed(mode+'-cooldown-review',price=price)
                sql(f'UPDATE pays SET request_date={now-500} WHERE id={old}')
                result(mode,'issue',old,method='bank_transfer')
                submit(mode,old,'bank_transfer','cooldown-review-photo')
                fresh=seed(mode+'-cooldown-review-fresh',price=price)
                result(mode,'issue',fresh,method='bank_transfer')
                msg=result(mode,'duplicate_guard',fresh,clock=now)
                assert isinstance(msg,str) and 'بررسی' in msg,msg
                assert result(mode,'duplicate_guard',fresh,clock=now,policy={'receiptReviewMinutes':5}) is None
                assert result(mode,'admit',fresh,file='same-recovery-photo')
                assert result(mode,'duplicate_guard',fresh,clock=now) is not None
                assert result(mode,'reject',old)=='declined'
                case('current_review_cooldown_does_not_block_original_recovery')

                price+=100
                historical=seed(mode+'-cooldown-historical',price=price)
                sql(f"UPDATE pays SET state='approved',request_date={now-30} WHERE id={historical}")
                fresh=seed(mode+'-cooldown-automatic-fresh',price=price)
                result(mode,'issue',fresh,method='bank_transfer')
                assert result(mode,'duplicate_guard',fresh,clock=now) is None
                case('historical_payments_do_not_create_manual_cooldown')

                # A corrupt current profile can fail before obtaining a claim.
                # It must not permanently occupy the only worker/projection
                # slot while another legitimate payment is ready.
                sql("UPDATE payment_attempts SET evidence_next_check_at=DATE_ADD(NOW(),INTERVAL 1 DAY),evidence_projection_checked_at=NOW() WHERE evidence_profile IS NOT NULL")
                queue_base=700000 if mode=='strict' else 800000
                historic=seed(mode+'-historical-projection',price=queue_base+1000)
                result(mode,'issue',historic,method='bank_transfer',api=True)
                sql(f"UPDATE payment_attempts SET wallet_invoice_sha256=NULL WHERE pay_row_id={historic}")
                bad=seed(mode+'-bad-profile',price=queue_base+3000)
                result(mode,'issue',bad,method='bank_transfer',api=True)
                submit(mode,bad,'bank_transfer','bad-profile-photo',api=True)
                sql(f"UPDATE payment_attempts SET evidence_profile='fixture-corrupt-profile',evidence_next_check_at=NOW()-INTERVAL 10 MINUTE WHERE pay_row_id={bad}")
                good_price=queue_base+5000
                good=seed(mode+'-healthy-behind-bad',price=good_price)
                r=result(mode,'issue',good,method='bank_transfer',api=True)
                submit(mode,good,'bank_transfer','healthy-profile-photo',api=True)
                ident='102' if mode=='strict' else '202'
                nowdt=datetime.now(timezone.utc).replace(microsecond=0)
                server.messages[ident]=dict(id=int(ident),public_uid='UID'+ident,provider='BANK_FIXTURE',provider_sms_id='sms'+ident,
                    sender='BANK',mobile_source='phone',bank_key='fixture',rule_id=7,amount=int(float(r['amount'])),display_unit='toman',
                    sms_date=nowdt.strftime('%Y-%m-%d'),sms_time=nowdt.strftime('%H:%M:%S'),created_at=nowdt.strftime('%Y-%m-%d %H:%M:%S'),status='ready')
                sql(f"UPDATE payment_attempts SET evidence_next_check_at=NOW()-INTERVAL 1 MINUTE WHERE pay_row_id={good}")
                b=balance()
                assert result(mode,'maintain',good)['checked']==1
                assert balance()==b
                assert sql(f"SELECT evidence_next_check_at>NOW() AND evidence_projection_checked_at IS NOT NULL FROM payment_attempts WHERE pay_row_id={bad}")=='1'
                assert sql(f"SELECT evidence_projection_checked_at IS NULL FROM payment_attempts WHERE pay_row_id={historic}")=='1'
                queue_result=result(mode,'maintain',good)
                assert queue_result['checked']==1,queue_result
                actual_balance=balance()
                assert actual_balance==b+good_price and server.consumes.get(ident,0)==1,(
                    mode,queue_result,actual_balance,b+good_price,server.consumes.get(ident,0),
                    sql(f"SELECT CONCAT_WS(':',stage,evidence_state,COALESCE(wallet_credit_entry_id,0)) FROM payment_attempts WHERE pay_row_id={good}"))
                # Once credited, the durable Wallet followups, not the API
                # evidence projection sweep, own the original receipt edit.
                assert sql(f"SELECT evidence_projection_checked_at IS NULL FROM payment_attempts WHERE pay_row_id={good}")=='1'
                assert roles(good)=='customer,receipt_primary,service_admin,service_channel',roles(good)
                rid=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={good} AND stage='wallet_credit' AND role='receipt_primary' AND kind='edit' AND recipient='9001' AND message_id=222"))
                final_receipt=result(mode,'report',good,report=rid)
                assert final_receipt['status']=='acknowledged',final_receipt
                assert sql(f"SELECT COUNT(*) FROM payment_followup_attempts WHERE intent_id={rid} AND result='acknowledged' AND ack_chat_id=9001 AND ack_message_id=222")=='1'
                assert result(mode,'report',good,report=rid)['sends']==[]
                assert balance()==b+good_price and server.consumes.get(ident,0)==1
                assert sql(f"SELECT wallet_credit_entry_id IS NULL AND evidence_profile='fixture-corrupt-profile' FROM payment_attempts WHERE pay_row_id={bad}")=='1'
                case('api_maintenance_rotates_broken_pin_and_skips_historical_projection')

                # Isolate the scheduler test above from random quote overlap,
                # but explicitly preserve the independent collision guard. A
                # matching SMS must not settle two original invoices, including
                # when the competing original pin is no longer readable.
                shared_price=queue_base+10000
                competing=seed(mode+'-exact-sms-competing',price=shared_price)
                candidate=seed(mode+'-exact-sms-candidate',price=shared_price)
                collision_quotes=[result(mode,'issue',p,method='bank_transfer',api=True,random_seed=1729)
                                  for p in (competing,candidate)]
                assert collision_quotes[0]['amount']==collision_quotes[1]['amount'],collision_quotes
                for p in (competing,candidate): submit(mode,p,'bank_transfer','collision-photo',api=True)
                ident='32000' if mode=='strict' else '33000'
                nowdt=datetime.now(timezone.utc)
                server.messages[ident]=dict(id=int(ident),public_uid='UID'+ident,provider='BANK_FIXTURE',provider_sms_id='sms'+ident,
                    sender='BANK',mobile_source='phone',bank_key='fixture',rule_id=7,amount=int(float(collision_quotes[1]['amount'])),display_unit='toman',
                    sms_date=nowdt.strftime('%Y-%m-%d'),sms_time=nowdt.strftime('%H:%M:%S'),created_at=nowdt.strftime('%Y-%m-%d %H:%M:%S'),status='ready')
                b=balance()
                assert result(mode,'check',candidate)=='review'
                assert balance()==b and server.consumes.get(ident,0)==0
                sql(f"UPDATE payment_attempts SET evidence_profile='fixture-corrupt-overlapping-profile' WHERE pay_row_id={competing}")
                sql(f"UPDATE payment_attempts SET evidence_next_check_at=NOW() WHERE pay_row_id={candidate}")
                assert result(mode,'check',candidate)=='review'
                assert balance()==b and server.consumes.get(ident,0)==0
                del server.messages[ident]
                case('same_exact_sms_amount_with_competing_or_corrupt_original_never_auto_credits')

                # Source-issued old invoices: transfer may be timely even
                # when first submitted after closure. The SMS search duration
                # does not extend the actual transfer window.
                for offset,expected in [(0,'settled'),(1,'monitoring')]:
                    late=seed(mode+'-delayed-transfer-'+str(offset),price=queue_base+20000+offset*2000)
                    issued_time=int(datetime.now(timezone.utc).timestamp())-7*3600
                    r=result(mode,'issue',late,method='bank_transfer',api=True,issued_time=issued_time)
                    deadline=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={late}"))
                    assert deadline==issued_time+21600 and r['status']=='closed'
                    assert result(mode,'expire',late,clock=deadline) is True
                    submit(mode,late,'bank_transfer','delayed-transfer-photo',api=True)
                    ident=str((30000 if mode=='strict' else 31000)+offset)
                    transfer=datetime.fromtimestamp(deadline+offset,timezone.utc)
                    received=datetime.now(timezone.utc)
                    server.messages[ident]=dict(id=int(ident),public_uid='UID'+ident,provider='BANK_FIXTURE',provider_sms_id='sms'+ident,
                        sender='BANK',mobile_source='phone',bank_key='fixture',rule_id=7,amount=int(float(r['amount'])),display_unit='toman',
                        sms_date=transfer.strftime('%Y-%m-%d'),sms_time=transfer.strftime('%H:%M:%S'),created_at=received.strftime('%Y-%m-%d %H:%M:%S'),status='ready')
                    b=balance()
                    assert result(mode,'check',late)==expected
                    if offset==0:
                        assert balance()==b+queue_base+20000 and server.consumes[ident]==1
                        assert result(mode,'check',late)=='settled' and server.consumes[ident]==1
                    else:
                        assert balance()==b and server.consumes.get(ident,0)==0
                        assert result(mode,'attention',late) is True
                    del server.messages[ident]
                case('source_issued_expiry_delayed_sms_exact_transfer_boundary_and_review')

                # More than four exact-amount pages is a scheduling budget,
                # never an operator-only threshold or permanent first-page loop.
                scan=seed(mode+'-paged-bank-proof',price=8371)
                r=result(mode,'issue',scan,method='bank_transfer',api=True)
                submit(mode,scan,'bank_transfer','paged-bank-photo',api=True)
                first=10000 if mode=='strict' else 20000
                unit='toman' if mode=='strict' else 'rial'
                multiplier=1 if unit=='toman' else 10
                nowdt=datetime.now(timezone.utc).replace(microsecond=0)
                older=nowdt-timedelta(minutes=10)
                for n in range(401):
                    ident=str(first+n)
                    transfer=nowdt if n==400 else older
                    server.messages[ident]=dict(id=int(ident),public_uid='UID'+ident,provider='BANK_FIXTURE',provider_sms_id='sms'+ident,
                        sender='BANK',mobile_source='phone',bank_key='fixture',rule_id=7,amount=int(float(r['amount']))*multiplier,display_unit=unit,
                        sms_date=transfer.strftime('%Y-%m-%d'),sms_time=transfer.strftime('%H:%M:%S'),created_at=nowdt.strftime('%Y-%m-%d %H:%M:%S'),status='ready')
                b=balance()
                assert result(mode,'check',scan)=='monitoring'
                assert balance()==b
                assert int(sql(f"SELECT evidence_cursor_id FROM payment_attempts WHERE pay_row_id={scan}"))>=first+399
                sql(f"UPDATE payment_attempts SET evidence_next_check_at=NOW() WHERE pay_row_id={scan}")
                assert result(mode,'check',scan)=='settled' and balance()==b+8371
                assert result(mode,'check',scan)=='settled' and server.consumes[str(first+400)]==1
                for n in range(401):del server.messages[str(first+n)]
                case('bank_filtered_search_resumes_after_page_budget')
                pid=seed(mode+'-bank-manual-horizon',price=93871)
                old=int(datetime.now(timezone.utc).timestamp())-31*3600
                r=result(mode,'issue',pid,method='bank_transfer',api=True,issued_time=old)
                assert r['status']=='closed'
                deadline=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={pid}"))
                assert result(mode,'expire',pid,clock=deadline) is True
                submit(mode,pid,'bank_transfer','manual-horizon-photo',api=True)
                reads=server.read_requests;b=balance()
                assert result(mode,'check',pid)=='manual'
                assert server.read_requests==reads
                assert sql(f"SELECT evidence_state FROM payment_attempts WHERE pay_row_id={pid}")=='manual'
                assert result(mode,'attention',pid) is True
                assert result(mode,'reject',pid)=='declined' and balance()==b
                case('bank_review_horizon_remains_manual_not_unavailable')
                # Actual checker -> persisted status -> the original staff
                # receipt and customer ACK, then explicit status click.
                # The backend distinction is real but invisible to customers.
                pid=seed(mode+'-bank-projected-outage',price=94731)
                result(mode,'issue',pid,method='bank_transfer',api=True)
                assert result(mode,'admit',pid,api=True,file='projection-original-photo')
                mid=staff_ack(mode,pid);view=acknowledge_view(mode,pid,receipt_wait)
                b=balance()
                r=result(mode,'check_projected',pid,api=True)
                assert r['status']=='monitoring',r
                assert_staff(r,mid,pid,monitoring_label)
                assert_same_view(mode,pid,view,r)
                sql(f"UPDATE payment_attempts SET evidence_next_check_at=NOW() WHERE pay_row_id={pid}")
                server.read_faults=[503]*3
                r=result(mode,'check_projected',pid,api=True)
                assert r['status']=='unavailable' and not server.read_faults,r
                assert_staff(r,mid,pid,unavailable_label)
                assert_same_view(mode,pid,view,r)
                assert sql(f"SELECT evidence_state FROM payment_attempts WHERE pay_row_id={pid}")=='unavailable'
                assert balance()==b
                sql(f"UPDATE payment_attempts SET evidence_next_check_at=NOW() WHERE pay_row_id={pid}")
                r=result(mode,'check_projected',pid,api=True)
                assert r['status']=='monitoring',r
                assert_staff(r,mid,pid,monitoring_label)
                assert_same_view(mode,pid,view,r)
                # The previously admitted manual approval remains available;
                # actual credit changes the same status, not its identity.
                assert result(mode,'approve',pid)['funding']=='wallet_only' and balance()==b+94731
                r=result(mode,'project',pid)
                edits=[e['args'] for e in r['sends'] if e['kind']=='editMessageText']
                assert len(edits)==1 and edits[0]['chat_id']==1001 and edits[0]['message_id']==view[0],r
                assert receipt_wait not in edits[0]['text'] and 'به کیف پول شما اضافه شد' in edits[0]['text'],r
                iid=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit' AND role='customer'"))
                r=result(mode,'report',pid,report=iid)
                assert r['status']=='acknowledged' and len(r['sends'])==1,r
                assert_credit_notice(r,94731)
                r=result(mode,'report',pid,report=iid)
                assert r['status']=='acknowledged' and not r['sends'],r
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{pid}'")=='1'
                r=result(mode,'status_click',pid,message_id=view[0])
                assert not r['sends'],r
                case('actual_bank_outage_staff_distinction_shared_customer_view')
                # Age only this real, settled receipt and its completed report
                # projections. The admitted receipt packet, original pay,
                # attempt and money journal must stay byte-for-byte intact.
                targets=dict((role,int(fid)) for role,fid in
                    (line.split('\t') for line in sql(f"SELECT role,id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit'").splitlines()))
                edit=targets['receipt_primary']
                admin_report=targets['service_admin']
                channel=targets['service_channel']
                assert result(mode,'report',pid,report=edit)['status']=='acknowledged'
                assert result(mode,'report',pid,report=admin_report)['status']=='acknowledged'
                # This actual send has no proven ACK, and may not be compacted.
                assert result(mode,'report',pid,report=channel,fail_send=True)['status']=='unknown'
                sql(f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY,dispatched_at=dispatched_at-INTERVAL 100 DAY,acknowledged_at=acknowledged_at-INTERVAL 100 DAY WHERE pay_row_id={pid}; UPDATE payment_followup_attempts a JOIN payment_followup_intents i ON i.id=a.intent_id SET a.started_at=a.started_at-INTERVAL 100 DAY,a.finished_at=a.finished_at-INTERVAL 100 DAY WHERE i.pay_row_id={pid}")
                # A forged original report digest must be preserved as a
                # blocked target, without preventing other valid compaction.
                def packets():
                    return {int(fid): (stage,state,bytes.fromhex(body).decode('utf-8'),digest) for fid,stage,state,body,digest in
                        (line.split('\t') for line in sql(f"SELECT id,stage,state,HEX(sealed_payload),payload_sha256 FROM payment_followup_intents WHERE pay_row_id={pid} ORDER BY id").splitlines())}
                original=packets()
                sql(f"UPDATE payment_followup_intents SET payload_sha256=REPEAT('f',64),updated_at=updated_at WHERE id={admin_report}")
                before=packets()
                def wallet_projection(ref):
                    fid=result(mode,'retention_wallet_fixture',ref=mode+'-'+ref,report_channel='')
                    assert sql(f'SELECT COUNT(*) FROM payment_followup_intents WHERE body_source_intent_id={fid}')=='0'
                    rr=result(mode,'report',pid,report=fid)
                    assert rr['status']=='acknowledged' and len(rr['sends'])==1,rr
                    sql(f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY,dispatched_at=dispatched_at-INTERVAL 100 DAY,acknowledged_at=acknowledged_at-INTERVAL 100 DAY WHERE id={fid}; UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 100 DAY,finished_at=finished_at-INTERVAL 100 DAY WHERE intent_id={fid}")
                    return fid
                earlier=wallet_projection('old-plan-report')
                money=sql('CHECKSUM TABLE pays,payment_attempts,payment_transactions,wallet_entries,payment_followup_attempts')
                # A previous-roster request cannot silently acquire the new
                # paid-credit source, even though eligible old IDs exist.
                r=result(mode,'retention',pid,pinned_first_only=True)
                assert int(r['preview']['preview_eligible'])==1 and int(r['done']['processed_count'])==1 and not r['sends'],r
                assert [p['source'] for p in json.loads(r['done']['source_plan'])]==['terminal-reports-v1']
                assert packets()==before and sql(f"SELECT LEFT(sealed_payload,7) FROM payment_followup_intents WHERE id={earlier}")=='achfr1:'
                assert sql('CHECKSUM TABLE pays,payment_attempts,payment_transactions,wallet_entries,payment_followup_attempts')==money
                # A new request covers both real source families, with a
                # fresh cursor for the second even if its IDs are smaller.
                mixed=wallet_projection('mixed-plan-report')
                mixed_bytes=int(sql(f"SELECT OCTET_LENGTH(sealed_payload) FROM payment_followup_intents WHERE id={mixed}"))-71
                money=sql('CHECKSUM TABLE pays,payment_attempts,payment_transactions,wallet_entries,payment_followup_attempts')
                r=result(mode,'retention',pid)
                assert not r['sends'] and r['preview']['state']=='ready' and r['done']['state']=='done',r
                assert int(r['preview']['preview_eligible'])==3 and int(r['preview']['preview_blocked'])==1,r
                assert int(r['done']['processed_count'])==3 and int(r['done']['blocked_targets'])==1,r
                assert int(r['preview']['source_index'])==0 and int(r['done']['source_index'])==9
                assert [p['source'] for p in json.loads(r['done']['source_plan'])]==['terminal-reports-v1','paid-credit-v1','service-delivery-v1','nonpaid-delivery-v1','completed-message-edit-v1','ended-automation-members-v1','discarded-broadcast-draft-v1','terminal-schedule-members-v1','operational-duplicate-v1','service-report-extras-v1']
                assert result(mode,'report',pid,report=mixed)=={'status':'acknowledged','sends':[]}
                assert sql(f"SELECT LEFT(sealed_payload,7) FROM payment_followup_intents WHERE id={mixed}")=='achfr1:'
                case('pinned_previous_source_roster_and_mixed_terminal_report_sources')
                after=packets()
                assert set(after)==set(before)
                for fid,fields in before.items():
                    if fid in (iid,edit):
                        assert after[fid][:2]==fields[:2] and after[fid][3]==fields[3]
                        assert after[fid][2].startswith('achfr1:') and len(after[fid][2])==71
                        rr=result(mode,'report',pid,report=fid)
                        assert rr['status']=='acknowledged' and not rr['sends'],rr
                    else: assert after[fid]==fields,(fid,fields,after[fid])
                assert int(r['done']['payload_bytes'])==mixed_bytes+sum(len(before[f][2].encode('utf-8'))-71 for f in (iid,edit)),r
                assert sql('CHECKSUM TABLE pays,payment_attempts,payment_transactions,wallet_entries,payment_followup_attempts')==money
                assert result(mode,'approve',pid)['credit']['replayed'] and balance()==b+94731
                assert not result(mode,'status_click',pid,message_id=view[0])['sends']
                # Repair the synthetic fault, but preserve the root while
                # the independent UNKNOWN channel send needs its exact body.
                sql(f"UPDATE payment_followup_intents SET payload_sha256='{original[admin_report][3]}',updated_at=updated_at WHERE id={admin_report}")
                assert sql(f"SELECT body_source_intent_id FROM payment_followup_intents WHERE id={channel}")==str(admin_report)
                r=result(mode,'retention',pid)
                assert int(r['preview']['preview_eligible'])==0 and int(r['done']['processed_count'])==0 and not r['sends'],r
                assert packets()[admin_report]==original[admin_report] and packets()[channel]==original[channel]
                assert result(mode,'report',pid,report=admin_report)['sends']==[]
                # The original ACK is part of the retained proof.
                ack=int(sql(f"SELECT ack_message_id FROM payment_followup_attempts WHERE intent_id={iid}"))
                sql(f"UPDATE payment_followup_attempts SET ack_message_id={ack+1} WHERE intent_id={iid}")
                rr=result(mode,'report',pid,report=iid)
                assert rr['status']=='unavailable' and not rr['sends'],rr
                sql(f"UPDATE payment_followup_attempts SET ack_message_id={ack} WHERE intent_id={iid}")
                rr=result(mode,'report',pid,report=iid)
                assert rr['status']=='acknowledged' and not rr['sends'],rr
                r=result(mode,'retention',pid)
                assert int(r['preview']['preview_eligible'])==0 and int(r['done']['processed_count'])==0 and not r['sends'],r
                case('paid_receipt_terminal_projection_compaction_keeps_original_money_and_ack')
                # A late payment for an invalidated service can retain a
                # finer original disposition in its operator report than
                # wallet_funding_result. Keep this original sealed report.
                late=int(sql(f"SELECT id FROM pays WHERE hash_id='{mode}-invoice-expiry'"))
                late_report=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={late} AND stage='wallet_credit' AND role='service_admin'"))
                assert sql(f"SELECT wallet_funding_result FROM payment_attempts WHERE pay_row_id={late}")=='request_invalidated'
                assert result(mode,'report',late,report=late_report)['status']=='acknowledged'
                sql(f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY,dispatched_at=dispatched_at-INTERVAL 100 DAY,acknowledged_at=acknowledged_at-INTERVAL 100 DAY WHERE id={late_report}; UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 100 DAY,finished_at=finished_at-INTERVAL 100 DAY WHERE intent_id={late_report}")
                sealed=sql(f"SELECT sealed_payload FROM payment_followup_intents WHERE id={late_report}")
                r=result(mode,'retention',late)
                assert int(r['preview']['preview_eligible'])==0 and int(r['done']['processed_count'])==0 and not r['sends'],r
                assert sql(f"SELECT sealed_payload FROM payment_followup_intents WHERE id={late_report}")==sealed
                case('late_invalidated_operator_report_preserves_original_disposition')
                # An issued invoice already older than the seven-day storage
                # cutoff still accepts authenticated late money exactly once.
                # The synthetic SQL clock only creates historical fixture data.
                old=int(time.time())-10*86400
                aged=seed(mode+'-retention-late',price=94612)
                sql(f"UPDATE pays SET request_date={old} WHERE id={aged}")
                r=result(mode,'issue',aged,method='bank_transfer',issued_time=old)
                assert r['status']=='closed',r
                deadline=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={aged}"))
                assert result(mode,'expire',aged,clock=deadline) is True
                sql(f"UPDATE pays SET updated_at=FROM_UNIXTIME({old+86400}) WHERE id={aged}; UPDATE payment_attempts SET updated_at=FROM_UNIXTIME({old+86400}) WHERE pay_row_id={aged}")
                money=sql('CHECKSUM TABLE pays,payment_attempts,payment_transactions,wallet_entries')
                r=result(mode,'retention',aged,category='abandoned_checkout')
                assert int(r['preview']['preview_eligible'])==0 and int(r['done']['processed_count'])==0 and not r['sends'],r
                assert sql('CHECKSUM TABLE pays,payment_attempts,payment_transactions,wallet_entries')==money
                submit(mode,aged,'bank_transfer','fixture-original-aged-receipt')
                b=balance()
                assert result(mode,'approve',aged)['funding']=='wallet_only' and balance()==b+94612
                assert result(mode,'approve',aged)['credit']['replayed'] and balance()==b+94612
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{aged}'")=='1'
                case('issued_expired_storage_cutoff_preserves_late_money_once')



            assert sum(server.consumes.values())==10 and server.gift_consumes==2
        finally:server.shutdown();server.server_close();thread.join(timeout=5)
    report=dict(complete=True,cases=len(cases),checks=cases,owned_socket_mariadb=True,
        actual_protected_api_http=True,actual_manual_receipt_ack_contract=True,external_requests=0,production_effects=0)
    if args.report:args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
if __name__=='__main__':main()
