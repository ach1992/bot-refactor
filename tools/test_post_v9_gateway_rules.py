#!/usr/bin/env python3
"""Source-real per-method/category dynamic eligibility and Telegram editor.

Own disposable socket-only MariaDB, real PHP + consolidated current schema,
actual config.php writer and bot.php route extraction, no provider/Telegram calls.
"""
from __future__ import annotations
from catalog_fixture import message as catalog_message
import argparse
import json
import subprocess
import time
from pathlib import Path
import database_fixture as owned
from database_fixture import sql_command
import gateway_admin_fixture as gateway_source

ROOT=Path(__file__).resolve().parents[1]
DB=gateway_source.DB
EVAL=r'''<?php
error_reporting(E_ALL & ~E_DEPRECATED);
set_error_handler(static function($level,$message){
    if ($level===E_DEPRECATED) return true;
    throw new ErrorException($message,0,$level);
});
$_SERVER['SCRIPT_FILENAME']=__FILE__;
$spec=json_decode($argv[4],true,512,JSON_THROW_ON_ERROR);
$connection=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$connection->set_charset('utf8mb4');
$botState=$spec['snapshot']??[];
require $argv[1].'/src/Finance/PaymentLifecycle.php';
require_once $argv[1].'/src/Finance/CheckoutAdmission.php';
require_once $argv[1].'/tools/legacy_payment_policy_oracle.php';
if (!empty($spec['history_boundary'])) {
    $result=achbotCustomerHistoryCount(
       $connection,(int)$spec['actor'],'buy',90,
       (string)$spec['direction'],false,(int)$spec['clock']);
    echo json_encode(['count'=>$result],JSON_THROW_ON_ERROR);
    exit;
}
if (!empty($spec['isolation']) && $spec['isolation']==='READ-COMMITTED')
    $connection->query('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED');
$allowed=false;
try {
    if ($spec['final']) {
        if (!$connection->begin_transaction()) throw new RuntimeException('begin');
        achbotPayUxLockDraftOwner($connection,(int)$spec['actor']);
    }
    if (array_key_exists('amount',$spec)) {
        $allowed=achbotCheckoutMethodAllowedLocked($connection,$spec['method'],(int)$spec['actor'],
            achbotPayUxCurrentStatesLocked($connection)??[],$spec['subject'],(int)$spec['amount']);
    } else {
        $states=$spec['final']?achbotPayUxCurrentStatesLocked($connection):$botState;
        $allowed=is_array($states) && achbotPayUxAudienceAllowedInState($connection,
            $spec['method'],(int)$spec['actor'],$states,(bool)$spec['final'],$spec['subject']);
    }
} catch (Throwable $e) { $allowed=false; }
if ($spec['final']) $connection->rollback();
echo json_encode(['allowed'=>$allowed],JSON_THROW_ON_ERROR);
'''
ADMIN=r'''<?php
error_reporting(E_ALL & ~E_DEPRECATED);
set_error_handler(static function($level,$message){
    if ($level===E_DEPRECATED) return true;
    throw new ErrorException($message,0,$level);
});
$_SERVER['SCRIPT_FILENAME']=__FILE__;
$_SERVER['REQUEST_METHOD']='POST';
$_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN']='SafeSyntheticGatewayToken_2026';
$telegramWebhookSecret='SafeSyntheticGatewayToken_2026';
$root=$argv[1];$spec=json_decode($argv[4],true,512,JSON_THROW_ON_ERROR);
require_once $root.'/messages/loader.php';
$connection=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$connection->set_charset('utf8mb4');
$from_id=(int)$spec['actor'];$admin=9001;$chat_id=$from_id;
$message_id=(int)($spec['message_id']??75);
$data=(string)($spec['data']??'');$text=(string)($spec['text']??'');
$botState=$spec['snapshot']??[];
$buttonValues=['cancel'=>achbotMessage('legacy_buttons.cancel')];$cancelKey='{}';
$removeKeyboard='{"remove_keyboard":true}';
$mainValues=['change_bot_settings_message'=>'Fixture settings'];
$callbackId='fixture-callback';
$stmt=$connection->prepare('SELECT * FROM users WHERE userid=? LIMIT 1');
$stmt->bind_param('i',$from_id);$stmt->execute();
$userInfo=$stmt->get_result()->fetch_assoc();$stmt->close();
if (!$userInfo) throw new RuntimeException('fixture_actor_missing');
$source=['id'=>$from_id,'is_bot'=>false];
$chat=['id'=>$from_id,'type'=>'private'];
if (!empty($spec['invalid']) && $spec['invalid']==='group') $chat['type']='group';
if (!empty($spec['invalid']) && $spec['invalid']==='token')
    unset($_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN']);
if (!empty($spec['invalid']) && $spec['invalid']==='chat') $chat['id']++;
if (!empty($spec['invalid']) && $spec['invalid']==='sender') $source['id']++;
if (!empty($spec['invalid']) && $spec['invalid']==='other_message')
    $message_id++;
$update=(object)['update_id'=>(int)$spec['update_id']];
if (!empty($spec['message'])) {
    $update->message=(object)[
        'message_id'=>$message_id,'from'=>(object)$source,
        'chat'=>(object)$chat,'text'=>$text];
} else {
    $update->callback_query=(object)[
        'id'=>'callback-'.$spec['update_id'],'from'=>(object)$source,
        'message'=>(object)['message_id'=>$message_id,'chat'=>(object)$chat],
        'data'=>$data];
}
$GLOBALS['events']=[];
function editText(...$a){$GLOBALS['events'][]=['edit',$a[1]??'',$a[2]??''];}
function sendMessage(...$a){$GLOBALS['events'][]=['send',$a[0]??'',$a[1]??''];}
function answerCallbackQuery(...$a){$GLOBALS['events'][]=['deny',$a[1]??''];}
function getGateWaysKeys(){return '{}';}
function achbotGatewayAudienceKeyboard(){return '{}';}
require $root.'/src/Finance/PaymentLifecycle.php';
require $root.'/src/Finance/GatewayRuleAdmin.php';
require $root.'/src/Subscription/DirectGift.php';
require $argv[7]; // extracted real ingress-auth function
require $argv[5]; // extracted real source settings writer
require $argv[6]; // extracted real bot.php callbacks, including wizard
echo json_encode(['events'=>$GLOBALS['events']],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
'''

def sql(w,e,q):return sql_command(w,e,q,DB).strip()
def quoted(s):return "'" + s.replace("'", "''") + "'"

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--run-disposable',action='store_true',required=True)
    parser.add_argument('--report',type=Path)
    parser.add_argument('--section',choices=('all','policy','admin'),default='all')
    a=parser.parse_args()
    cases=[]
    now=int(time.time())
    with owned.owned_database(databases=(DB,)) as (w,e):
        initial={'walletState':'on','nowPaymentOther':'on','nowPaymentWallet':'on',
                 'zarinpal':'on','nextpay':'on','cartToCartState':'on',
                 'giftCardState':'on','manualUsdtState':'on','gatewayAudience':{}}
        def state():return json.loads(sql(w,e,"SELECT value FROM setting WHERE type='BOT_STATES' LIMIT 1"))
        def store(data):
            sql(w,e,"DELETE FROM setting WHERE type IN ('BOT_STATES','ACHBOT_ADMIN_GATEWAY_SOURCE')")
            sql(w,e,"INSERT INTO setting(type,value) VALUES ('BOT_STATES',"+
                quoted(json.dumps(data,ensure_ascii=False,separators=(',',':')))+")")
        store(initial)
        # Delegated gateway editing requires an explicit Manager tier.
        # Existing revocation/source/concurrency negatives remain unchanged.
        sql(w,e,"INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','manager')")

        # Native schema fixture has user1001 (non-agent), 9001 primary, 9002 delegate.
        sql(w,e,f"UPDATE users SET date='{now-140*86400}',is_agent=0 WHERE userid=1001")
        sql(w,e,f"INSERT INTO users (userid,name,username,refcode,wallet,date,is_agent) "
            f"VALUES (1002,'Agent','agent','0',0,'{now-160*86400}',1)")
        kinds=['BUY_SUB','RENEW_ACCOUNT','RENEW_SCONFIG',
            'INCREASE_VOLUME_20','INCREASE_DAY_10','INCREASE_WALLET']
        for i,kind in enumerate(kinds):
            for j in range(2):
                when=now-((110 if j==0 else 9)*86400)-50
                sql(w,e,f"INSERT INTO pays(hash_id,user_id,type,plan_id,server_id,"
                    f"volume,day,price,request_date,state) "
                    f"VALUES ('rules-{i}-{j}',1001,'{kind}',7,2,0,0,100,{when},"
                    f"'{['paid','approved','auto_cart_approved','paid_with_wallet'][i%4]}')")
        sql(w,e,f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state)"
            f" VALUES('rules-pending',1001,'BUY_SUB',100,{now-120*86400},'pending'),"
            f"('rules-future',1001,'BUY_SUB',100,{now+100},'paid')")
        # An exactly equal cutoff satisfies both directions (inclusive).
        clock=now
        boundary=clock-90*86400
        sql(w,e,f"INSERT INTO users(userid,name,username,refcode,wallet,date) "
            f"VALUES(1200,'Boundary','boundary','0',0,'{clock-150*86400}')")
        sql(w,e,f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state)"
            f" VALUES('rules-exact-cutoff',1200,'BUY_SUB',100,{boundary},'paid')")
        # B1 original historical classification must include terminal BUY_SUB
        # with malformed/zero/future REQUEST dates when no window is asked for.
        for user,date in [(1400,0),(1401,now+60*86400)]:
            sql(w,e,f"INSERT INTO users(userid,name,username,refcode,wallet,date,is_agent) "
                f"VALUES ({user},'Legacy buyer','legacy_buyer_{user}','0',1000000,'{now-200*86400}',0)")
            sql(w,e,f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) "
                f"VALUES ('legacy-zero-future-{user}',{user},'BUY_SUB',100,{date},'paid')")
            # A properly dated pending record never qualifies as purchased.
            sql(w,e,f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) "
                f"VALUES ('legacy-pending-{user}',{user},'BUY_SUB',100,{now-3*86400},'pending')")
        baseSnap=sql(w,e,'SELECT id,user_id,type,state,request_date FROM pays ORDER BY id')
        def php(src,spec):
            command=['php','-n','-d','extension=mysqlnd','-d','extension=mysqli',
                '-d','log_errors=1','-d',f'error_log={w}/rules-php.log',
                '-d','display_errors=0','-d','allow_url_fopen=0',
                '-d','disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail',
                str(src),str(ROOT),str(w/'mysql.sock'),DB,
                json.dumps(spec,ensure_ascii=False)]
            if src.name=='rules-admin.php':
                command += [str(w/'rules-config.php'),str(w/'rules-route.php'),
                            str(w/'rules-ingress.php')]
            proc=subprocess.run(command,cwd=w,env=e,capture_output=True,timeout=25)
            assert proc.returncode==0 and proc.stdout and not proc.stderr,(
                proc.returncode,proc.stdout[-500:],proc.stderr[-1500:])
            return json.loads(proc.stdout)
        eva=w/'rules-eval.php'
        if a.section!='admin': eva.write_text(EVAL)
        admin=w/'rules-admin.php'
        if a.section!='policy':
            admin.write_text(ADMIN)
            bot=(ROOT/'bot.php').read_bytes(); cfg=(ROOT/'config.php').read_bytes()
            extracted=gateway_source.extraction(cfg,bot,bot)
            for name,source in zip(['config','route','ingress'],extracted):
                (w/('rules-'+name+'.php')).write_bytes(source)
        def blank(cat):return {'category':cat,'enabled':True,'registration_age_days':0,
            'metrics':{name:{'count':0,'days':0,'direction':'older'}
              for name in ['buy','renew','volume','time','topup']}}
        if a.section!='admin':
            # Unconfigured legacy behavior across all methods.
            for method in ['wallet','nowpayments','zarinpal','nextpay','bank_transfer',
                           'gift_card','manual_usdt','manual_trx']:
                for final in (False,True):
                    r=php(eva,{'snapshot':initial,'method':method,'actor':1001,
                               'subject':'BUY_SUB','final':final})
                    assert r['allowed'],(method,final,r)
                cases.append('legacy_'+method)
            for legacy in ['agents','non_agents','buyers','non_buyers',
                           'has_active_order','no_active_order','off','all']:
                s={**initial,'gatewayAudience':{'wallet':legacy}}
                store(s)
                allowed=php(eva,{'snapshot':s,'method':'wallet','actor':1001,
                                 'subject':'BUY_SUB','final':True})['allowed']
                assert allowed == (legacy in ['non_agents','buyers','no_active_order','all']),legacy
                cases.append('legacy_category_'+legacy)
            def policy(method,rules,**extras):
                return {**initial,**extras,'gatewayRules':{'version':1,
                    'methods':{method:rules}}}
            def allowed(s,method='wallet',who=1001,final=True,subject='BUY_SUB',
                        isolation=None,snapshot=None):
                store(s)
                return php(eva,{'snapshot':snapshot if snapshot is not None else s,
                    'method':method,'actor':who,'final':final,'subject':subject,
                    'isolation':isolation})['allowed']
            # Preserve completed-service eligibility after the receipt/service
            # split. These are shape-valid local history fixtures, not Native
            # execution claims. Existing terminal unbound rows remain history.
            sql(w,e,"INSERT INTO users(userid,name,username,refcode,wallet,date,is_agent) "
                f"VALUES(1450,'Current history','history_fixture','0',0,'{now-200*86400}',0)")
            sql(w,e,f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) "
                f"VALUES('history-funding-only',1450,'BUY_SUB',0,{now-5*86400},'paid'),"
                f"('history-complete',1450,'BUY_SUB',0,{now-5*86400},'paid_with_wallet')")
            def operation(ref,kind,stage,command='checkout',order=0,age=5):
                payload=quoted(json.dumps({'request':{'order_id':order,'server_id':2}},separators=(',',':')))
                sql(w,e,"INSERT INTO service_operations(command_kind,command_ref,user_row_id,userid,kind,"
                    "quote_payload,quote_sha256,price_toman,stage,created_at,updated_at) "
                    f"SELECT '{command}','{ref}',id,userid,'{kind}',{payload},SHA2({payload},256),0,"
                    f"'{stage}',FROM_UNIXTIME({now-age*86400}),NOW(6) FROM users WHERE userid=1450")
            for h,stage in [('history-funding-only','funded'),('history-complete','completed')]:
                pay=int(sql(w,e,f"SELECT id FROM pays WHERE hash_id='{h}'"))
                operation(str(pay),'BUY',stage)
                sql(w,e,f"UPDATE pays SET checkout_operation_id=(SELECT id FROM service_operations WHERE "
                    f"command_kind='checkout' AND command_ref='{pay}') WHERE id={pay}")
            operation('cycle-complete','RENEW','completed','automatic_renewal',order=99)
            operation('cycle-funded','RENEW','funded','automatic_renewal',order=99)
            operation('cycle-refusal','RENEW','cancelled','automatic_renewal_refusal',order=99)
            for final in (False,True):
                for metric in ('buy','renew'):
                    rule=blank('all');rule['metrics'][metric]['count']=1
                    assert allowed(policy('wallet',[rule]),who=1450,final=final)
                    rule['metrics'][metric]['count']=2
                    assert not allowed(policy('wallet',[rule]),who=1450,final=final)
                    rule['metrics'][metric]={'count':1,'days':3,'direction':'recent'}
                    assert not allowed(policy('wallet',[rule]),who=1450,final=final)
                    rule['metrics'][metric]['days']=10
                    assert allowed(policy('wallet',[rule]),who=1450,final=final)
                for mode in ('buyers','non_buyers'):
                    assert allowed({**initial,'gatewayAudience':{'wallet':mode}},
                        who=1450,final=final)==(mode=='buyers')
            sql(w,e,"UPDATE service_operations SET stage='cancelled' WHERE command_ref="
                "(SELECT CAST(id AS CHAR) FROM pays WHERE hash_id='history-complete') AND command_kind='checkout'")
            for final in (False,True):
                assert not allowed(policy('wallet',[blank('buyers')]),who=1450,final=final)
                assert allowed({**initial,'gatewayAudience':{'wallet':'non_buyers'}},who=1450,final=final)
            sql(w,e,"DELETE FROM pays WHERE user_id=1450")
            sql(w,e,"DELETE FROM service_operations WHERE userid=1450")
            sql(w,e,"DELETE FROM users WHERE userid=1450")
            cases.append('current_service_history_funding_only_excluded_auto_renew_counted_once')
            # B1: all-history means local success, not request_date validity.
            for iso in ('READ-COMMITTED','REPEATABLE-READ'):
                for user,label in ((1400,'zero'),(1401,'future')):
                    assert allowed(policy('wallet',[blank('buyers')]),who=user,isolation=iso)
                    assert not allowed(policy('wallet',[blank('non_buyers')]),who=user,isolation=iso)
                    rule=blank('all')
                    rule['metrics']['buy']['count']=1
                    assert allowed(policy('wallet',[rule]),who=user,isolation=iso)
                    rule['metrics']['buy']['count']=2
                    assert not allowed(policy('wallet',[rule]),who=user,isolation=iso)
                    rule['metrics']['buy']['days']=10
                    rule['metrics']['buy']['count']=0
                    for direction in ('older','recent'):
                        rule['metrics']['buy']['direction']=direction
                        assert not allowed(policy('wallet',[rule]),who=user,isolation=iso)
                    cases.append('b1_'+iso.replace('-','_').lower()+'_'+label+
                                 '_success_unrestricted_buyer_not_nonbuyer_dated_denied')
            # The category always matches; OR changes only active age/history filters.
            combined=blank('buyers')
            combined['registration_age_days']=145
            combined['metrics']['buy']['count']=2
            assert not allowed(policy('wallet',[combined]))
            combined['match_all']=False
            assert allowed(policy('wallet',[combined]))
            combined['metrics']['buy']['count']=8
            assert not allowed(policy('wallet',[combined]))
            combined['registration_age_days']=120
            assert allowed(policy('wallet',[combined]))
            combined['match_all']=True
            assert not allowed(policy('wallet',[combined]))
            combined['match_all']=False
            assert not allowed(policy('wallet',[combined]),who=1002)
            no_filters=blank('buyers');no_filters['match_all']=False
            assert allowed(policy('wallet',[no_filters]))
            cases.append('per_category_and_or_default_and_category_guard')
            invalid=blank('all');invalid['match_all']='off'
            assert not allowed(policy('wallet',[invalid]))
            cases.append('malformed_or_toggle_denies')
            agent=blank('agents');regular=blank('non_agents')
            regular['registration_age_days']=90
            regular['metrics']['buy']['count']=2
            for isolation in ['READ-COMMITTED','REPEATABLE-READ']:
                agent['enabled']=True
                s=policy('wallet',[agent,regular])
                assert allowed(s,who=1001,isolation=isolation)
                assert allowed(s,who=1002,isolation=isolation)
                s['gatewayRules']['methods']['wallet'][0]['enabled']=False
                assert not allowed(s,who=1002,isolation=isolation)
                cases.append('or_and_categories_'+isolation)
            for category,expected in [
                    ('all',True),('agents',False),('non_agents',True),
                    ('buyers',True),('non_buyers',False),
                    ('has_active_order',False),('no_active_order',True)]:
                assert allowed(policy('wallet',[blank(category)])) is expected,category
                cases.append('new_category_'+category)
            sql(w,e,("INSERT INTO orders_list "
                "(userid,token,transid,fileid,server_id,remark,uuid,"
                "expire_date,link,amount,status,date) "
                "VALUES(1001,'synthetic','',7,2,'rules-active-order',"
                "'rules-active-uuid',2000000000,'[]',100,1,'synthetic')"))
            assert allowed(policy('wallet',[blank('has_active_order')]))
            assert not allowed(policy('wallet',[blank('no_active_order')]))
            for shape,expiry,status,expected in [('unlimited',0,1,True),('disabled_unlimited',0,0,False),
                    ('expired',now-60,1,False),('negative',-1,1,False)]:
                sql(w,e,f"UPDATE orders_list SET expire_date={expiry},status={status} WHERE remark='rules-active-order'")
                for style in ['legacy','dynamic']:
                    for final in [False,True]:
                        for category,wanted in [('has_active_order',expected),('no_active_order',not expected)]:
                            configured=({**initial,'gatewayAudience':{'wallet':category}} if style=='legacy'
                                else policy('wallet',[blank(category)]))
                            assert allowed(configured,final=final) is wanted,(shape,style,final,category)
                cases.append('unlimited_local_order_category_'+shape+'_preview_and_locked_final')
            sql(w,e,"DELETE FROM orders_list WHERE remark='rules-active-order'")
            cases.append('new_active_order_positive_and_inverse')
            for metric in ['buy','renew','volume','time','topup']:
                rule=blank('all');rule['metrics'][metric]['count']=2
                assert allowed(policy('wallet',[rule])),metric
                rule['metrics'][metric]['count']=5 if metric=='renew' else (4 if metric=='buy' else 3)
                assert not allowed(policy('wallet',[rule])),metric
                rule['metrics'][metric]['count']=2
                rule['metrics'][metric]['days']=30
                rule['metrics'][metric]['count']=3
                rule['metrics'][metric]['direction']='recent'
                assert not allowed(policy('wallet',[rule])),metric
                rule['metrics'][metric]['count']=1
                assert allowed(policy('wallet',[rule])),metric
                rule['metrics'][metric]['direction']='older'
                assert allowed(policy('wallet',[rule])),metric
                rule['metrics'][metric]['count']=0
                assert allowed(policy('wallet',[rule])),metric
                rule['metrics'][metric]['days']=0
                assert allowed(policy('wallet',[rule])),metric
                cases.append('metric_dynamic_'+metric)
            age=blank('all');age['registration_age_days']=140
            assert allowed(policy('wallet',[age]))
            age['registration_age_days']=141
            assert not allowed(policy('wallet',[age]))
            age['registration_age_days']=0
            assert allowed(policy('wallet',[age]))
            cases.append('registration_age_rolling_days')
            s=policy('wallet',[])
            assert not allowed(s)
            cases.append('empty_rules_deny')
            s=policy('wallet',[blank('all')],walletState='off')
            assert not allowed(s)
            cases.append('off_gateway_deny')
            for method in ['nowpayments','zarinpal','nextpay','bank_transfer',
                           'gift_card','manual_usdt','manual_trx','wallet']:
                assert allowed(policy(method,[blank('all')]),method)
                assert not allowed(policy(method,[blank('agents')]),method)
                cases.append('rule_independent_method_'+method)
            assert not allowed(policy('nowpayments',[blank('all')]),
                               'nowpayments',subject=None)
            assert allowed(policy('nowpayments',[blank('all')]),
                           'nowpayments',subject='INCREASE_WALLET')
            cases.append('nowpayments_subject_split')
            for malformed_id,malformed in enumerate([
                    {'version':2,'methods':{}},
                    {'version':1,'methods':{'wallet':'all'}},
                    {'version':1,'methods':{'wallet':[{'category':'all'}]}},
                    {'version':1,'methods':{'wallet':[blank('all'),blank('all')]}},
                    {'version':1,'methods':{'retired':[blank('all')]}},
            ]):
                s={**initial,'gatewayRules':malformed}
                assert not allowed(s),malformed
                cases.append('explicit_invalid_document_denies_'+str(malformed_id))
            s=policy('wallet',[blank('all')])
            s['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['days']=-1
            assert not allowed(s)
            cases.append('negative_days_denied')
            for label,wrong in [('garbled','nope'),('future',str(now+100)),
                                ('negative','-1'),('zero','0')]:
                s=policy('wallet',[blank('all')])
                s['gatewayRules']['methods']['wallet'][0]['registration_age_days']=1
                sql(w,e,'UPDATE users SET date='+quoted(wrong)+' WHERE userid=1001')
                assert not allowed(s),wrong
                cases.append('bad_registration_'+label)
            invalid_age=blank('all');invalid_age['registration_age_days']=1
            invalid_age['metrics']['buy']['count']=1
            invalid_age['match_all']=False
            sql(w,e,"UPDATE users SET date='nope' WHERE userid=1001")
            assert allowed(policy('wallet',[invalid_age]))
            invalid_age['match_all']=True
            assert not allowed(policy('wallet',[invalid_age]))
            cases.append('or_valid_history_with_invalid_age_and_default_and_fail')
            sql(w,e,f"UPDATE users SET date='{now-140*86400}' WHERE userid=1001")
            s=policy('wallet',[blank('all')])
            # The current schema prohibits duplicate IDs. Deliberately degrade
            # only this isolated index for the corrupt-schema denial regression.
            sql(w,e,"ALTER TABLE users DROP INDEX idx_users_userid_v1, ADD INDEX idx_users_userid_v1(userid)")
            sql(w,e,"INSERT INTO users(userid,name,username,refcode,wallet,date) "
                "VALUES (1001,'Duplicate','duplicate','0',0,'1700000000')")
            assert not allowed(s)
            sql(w,e,"DELETE FROM users WHERE username='duplicate'")
            sql(w,e,"ALTER TABLE users DROP INDEX idx_users_userid_v1, ADD UNIQUE INDEX idx_users_userid_v1(userid)")
            cases.append('duplicate_customer_rejected')
            # Exact cutoff inclusive on both sides; +/- one second matters.
            for offset,older,recent in [(0,1,1),(-1,1,0),(1,0,1)]:
                sql(w,e,f"UPDATE pays SET request_date={boundary+offset} "
                    "WHERE hash_id='rules-exact-cutoff'")
                for direction,wanted in [('older',older),('recent',recent)]:
                    got=php(eva,{'history_boundary':True,'actor':1200,'clock':clock,
                                 'direction':direction})['count']
                    assert got==wanted,(offset,direction,got,wanted)
            sql(w,e,f"UPDATE pays SET request_date={boundary} WHERE hash_id='rules-exact-cutoff'")
            cases.append('inclusive_exact_cutoff_plus_minus_one_second')
            # Dated windows never count future successes, nor pending records.
            r=blank('all');r['metrics']['buy']['count']=2
            r['metrics']['buy']['days']=5;r['metrics']['buy']['direction']='recent'
            assert not allowed(policy('wallet',[r]))
            cases.append('future_timestamp_not_recent_success')
            # All-history and dated windows are request-time based; the 50-second
            # fixture offset makes transitions stable across test startup seconds.
            r=blank('all');r['metrics']['buy']['count']=0
            r['metrics']['buy']['days']=110;r['metrics']['buy']['direction']='older'
            assert allowed(policy('wallet',[r]))
            r['metrics']['buy']['days']=111
            assert not allowed(policy('wallet',[r]))
            r['metrics']['buy']['days']=10;r['metrics']['buy']['direction']='recent'
            assert allowed(policy('wallet',[r]))
            r['metrics']['buy']['days']=9
            assert not allowed(policy('wallet',[r]))
            cases.append('rolling_window_9_10_110_111_date_only_boundaries')
            s=policy('wallet',[blank('all')])
            s['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['count']=2
            assert allowed(s)
            s['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['days']=0
            assert allowed(s)
            s['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['count']=0
            assert allowed(s)
            cases.append('all_history_count_vs_disabled_zero_zero')
            # A rule on another method must not alter a legacy-off wallet policy.
            s=policy('zarinpal',[blank('all')],gatewayAudience={'wallet':'off'})
            assert not allowed(s,method='wallet')
            cases.append('method_omission_retains_legacy_explicit_off')
            s=policy('wallet',[blank('non_agents')],gatewayAudience={'wallet':'off'})
            assert allowed(s)
            cases.append('intentional_explicit_new_rule_overrides_legacy_off')
            s=policy('nowpayments',[blank('all')],nowPaymentWallet='off')
            assert not allowed(s,'nowpayments',subject='INCREASE_WALLET')
            assert allowed(s,'nowpayments',subject='BUY_SUB')
            cases.append('nowpayments_topup_flag_independent')
            excluded=policy('wallet',[blank('agents')],
                            gatewayRuleExemptUsers={'wallet':[1001]})
            assert allowed(excluded)
            excluded['gatewayRules']['methods']['bank_transfer']=[blank('agents')]
            assert not allowed(excluded,who=1001,method='bank_transfer')
            assert not allowed(policy('wallet',[],gatewayRuleExemptUsers={
                'bank_transfer':[1001]}))
            assert not allowed(policy('wallet',[],walletState='off',
                                     gatewayRuleExemptUsers={'wallet':[1001]}))
            assert not allowed(policy('wallet',[],gatewayRuleExemptUsers={
                'wallet':[999999]}),who=999999)
            assert allowed({**initial,'gatewayAudience':{'wallet':'off'},
                            'gatewayRuleExemptUsers':{'wallet':[1001]}})
            cases.append('per_method_exemption_live_flag_and_legacy_off')
            # Optional field may be absent, but explicit JSON null is malformed.
            assert allowed(policy('wallet',[blank('all')]))
            cases.append('missing_exemption_field_preserves_legacy')
            explicit_null=policy('wallet',[blank('all')],gatewayRuleExemptUsers=None)
            assert not allowed(explicit_null,final=True)
            assert not allowed(explicit_null,final=False)
            cases.append('explicit_null_exemption_denied_final_and_preview')
            for bad in ({'wallet':[0]},{'wallet':['1001']},
                        {'wallet':[1001,1001]},{'retired':[1001]},
                        {'wallet':'1001'}):
                assert not allowed(policy('wallet',[blank('all')],
                                         gatewayRuleExemptUsers=bad)),bad
            cases.append('malformed_exemption_fails_closed')
            # Invalid individual values do not affect other methods.
            def amount_allowed(s,amount,method='wallet',subject='BUY_SUB',who=1001):
                store(s)
                return php(eva,{'snapshot':initial,'method':method,'actor':who,
                    'final':True,'subject':subject,'amount':amount})['allowed']
            for method in ('nowpayments','zarinpal','nextpay','bank_transfer','gift_card','manual_usdt','manual_trx','wallet'):
                for raw in (None,0,'0','000',100,'100',' 0100 '):
                    s={**initial,'gatewayMaxAmountToman':{method:raw}}
                    assert amount_allowed(s,100,method)
                    assert amount_allowed(s,101,method)==(raw in (None,0,'0','000'))
                for raw in (-1,True,1.5,'-1','1e3',{},[]):
                    s={**initial,'gatewayMaxAmountToman':{method:raw}}
                    assert not amount_allowed(s,1,method),raw
                    other='bank_transfer' if method=='wallet' else 'wallet'
                    assert amount_allowed(s,1,other),raw
            for malformed in ('invalid',123,[100]):
                assert not amount_allowed({**initial,'gatewayMaxAmountToman':malformed},1)
            s=policy('wallet',[],gatewayRuleExemptUsers={'wallet':[1001]},gatewayMaxAmountToman={'wallet':100})
            assert amount_allowed(s,100) and not amount_allowed(s,101)
            assert not amount_allowed({**s,'walletState':'off'},100)
            assert amount_allowed({**initial,'gatewayMaxAmountToman':{'nowpayments':100}},100,'nowpayments','INCREASE_WALLET')
            assert not amount_allowed({**initial,'gatewayMaxAmountToman':{'nowpayments':100}},101,'nowpayments','INCREASE_WALLET')
            cases.append('amount_caps_all_methods_inclusive_exemption_independent_and_bad_value_isolation')
            # Amount alternative is explicit and per method: the same amount
            # that denies an ordinary cap grants a separate OR path in fallback.
            for method in ('nowpayments','zarinpal','nextpay','bank_transfer','gift_card',
                           'manual_usdt','manual_trx','wallet'):
                s=policy(method,[blank('buyers')],gatewayMaxAmountToman={method:500000},
                         gatewayAmountMode={method:'fallback'})
                for subject in (('BUY_SUB','INCREASE_WALLET') if method=='nowpayments' else ('BUY_SUB',)):
                    for amount in (1,499999,500000,500001):
                        assert amount_allowed(s,amount,method,subject,who=1001)
                        assert amount_allowed(s,amount,method,subject,who=1002)==(amount<=500000)
                cap={**s,'gatewayAmountMode':{method:'cap'}}
                assert amount_allowed(cap,500000,method)
                assert not amount_allowed(cap,500001,method)
                assert not amount_allowed(cap,500000,method,who=1002)
            s=policy('bank_transfer',[],gatewayAmountMode={'bank_transfer':'fallback'},
                     gatewayMaxAmountToman={'bank_transfer':500000})
            assert amount_allowed(s,500000,'bank_transfer',who=1002)
            assert not amount_allowed(s,500001,'bank_transfer',who=1002)
            assert not amount_allowed(s,0,'bank_transfer',who=1002)
            assert not amount_allowed({**s,'cartToCartState':'off'},1,'bank_transfer')
            assert not amount_allowed(s,1,'bank_transfer',who=999999)
            # Exemption remains an independent audience authorization, not a cap.
            ex={**s,'gatewayRuleExemptUsers':{'bank_transfer':[1002]}}
            assert amount_allowed(ex,500001,'bank_transfer',who=1002)
            for raw in (None,0,'0','000'):
                z={**s,'gatewayMaxAmountToman':{'bank_transfer':raw}}
                assert not amount_allowed(z,1,'bank_transfer',who=1002)
                assert amount_allowed({**z,'gatewayRuleExemptUsers':{'bank_transfer':[1002]}},
                                      500001,'bank_transfer',who=1002)
            for bad in (None,True,'unknown',1,[],{}):
                z={**s,'gatewayAmountMode':{'bank_transfer':bad}}
                assert not amount_allowed(z,1,'bank_transfer')
                assert amount_allowed(z,1,'wallet')
            for bad in (None,True,'fallback',[1]):
                assert not amount_allowed({**s,'gatewayAmountMode':bad},1,'bank_transfer')
            for bad in (-1,True,1.5,'-1','1e3',{},[]):
                assert not amount_allowed({**s,'gatewayMaxAmountToman':{'bank_transfer':bad}},1,'bank_transfer')
            assert not amount_allowed({**s,'gatewayRules':{'version':2,'methods':{}}},1,'bank_transfer')
            assert not amount_allowed({**s,'gatewayRuleExemptUsers':None},1,'bank_transfer')
            legacy={k:v for k,v in s.items() if k!='gatewayRules'}
            for mode in ('off','buyers'):
                z={**legacy,'gatewayAudience':{'bank_transfer':mode}}
                assert amount_allowed(z,500000,'bank_transfer',who=1002)
                assert not amount_allowed(z,500001,'bank_transfer',who=1002)
            assert not amount_allowed({**legacy,'gatewayAudience':{'bank_transfer':'invalid'}},1,'bank_transfer')
            assert not amount_allowed({**legacy,'gatewayAudience':None},1,'bank_transfer')
            # Deliberately degrade the isolated unique index, as in the
            # existing corrupt-schema identity regression above.
            sql(w,e,"ALTER TABLE users DROP INDEX idx_users_userid_v1, ADD INDEX idx_users_userid_v1(userid)")
            sql(w,e,f"INSERT INTO users(userid,name,username,refcode,wallet,date,is_agent) "
                f"VALUES(1002,'Duplicate','duplicate_gateway_fixture','0',0,'{now}',1)")
            assert not amount_allowed(s,1,'bank_transfer',who=1002)
            sql(w,e,"DELETE FROM users WHERE username='duplicate_gateway_fixture'")
            sql(w,e,"ALTER TABLE users DROP INDEX idx_users_userid_v1, ADD UNIQUE INDEX idx_users_userid_v1(userid)")
            cases.append('amount_fallback_all_methods_inclusive_disabled_zero_identity_policy_and_exemptions')
            # A structurally malformed active legacy map must not fall through
            # to the omitted-method all default, the OR threshold or exemption.
            # Numeric object keys are also invalid, not only contiguous lists.
            method='bank_transfer'
            for bad in (['off'], ['off','all'], {'0':'off','gift_card':'off'},
                        {'2':'off',method:'all'}):
                malformed={**initial,'gatewayAudience':bad}
                for mode in ('cap','fallback'):
                    for price in (99,100,101):
                        s={**malformed,'gatewayAmountMode':{method:mode},
                           'gatewayMaxAmountToman':{method:100}}
                        for exempt in ([],[1001]):
                            assert not amount_allowed({**s,'gatewayRuleExemptUsers':{method:exempt}},
                                                      price,method), (bad,mode,price,exempt)
                for amount in ({method:0},{}):
                    s={**malformed,'gatewayAmountMode':{method:'fallback'},
                       'gatewayMaxAmountToman':amount}
                    assert not amount_allowed(s,101,method)
                for final in (False,True):
                    assert not allowed(malformed,method,final=final)
                    assert not allowed({**malformed,'gatewayRuleExemptUsers':{method:[1001]}},
                                       method,final=final)
            # Keep valid defaults and unrelated method value isolation. Modern
            # explicit method rules supersede the inactive legacy document.
            absent={k:v for k,v in initial.items() if k!='gatewayAudience'}
            for base in (absent,{**initial,'gatewayAudience':{}},
                         {**initial,'gatewayAudience':[]},
                         {**initial,'gatewayAudience':{'wallet':'off'}},
                         {**initial,'gatewayAudience':{'wallet':None}}):
                assert amount_allowed({**base,'gatewayMaxAmountToman':{method:100}},100,method)
                assert not amount_allowed({**base,'gatewayMaxAmountToman':{method:100}},101,method)
                assert amount_allowed({**base,'gatewayAmountMode':{method:'fallback'},
                                       'gatewayMaxAmountToman':{method:100}},101,method)
            for bad in (['off'],{'0':'off','wallet':'all'}):
                modern=policy(method,[blank('all')],gatewayAudience=bad)
                assert amount_allowed(modern,100,method)
                assert not amount_allowed(modern,100,'wallet')
                deny=policy(method,[],gatewayAudience=bad)
                assert not amount_allowed(deny,100,method)
                fallback={**deny,'gatewayAmountMode':{method:'fallback'},
                          'gatewayMaxAmountToman':{method:100}}
                assert amount_allowed(fallback,100,method)
                assert not amount_allowed(fallback,101,method)
                assert amount_allowed({**fallback,'gatewayRuleExemptUsers':{method:[1001]}},
                                      101,method)
            cases.append('malformed_active_legacy_map_denied_cap_fallback_exemption_and_modern_precedence')
            assert sql(w,e,'SELECT id,user_id,type,state,request_date FROM pays ORDER BY id')==baseSnap
            if a.section=='policy':
                cases.append('no_financial_side_effects')
        if a.section!='policy':
            # Rest of operator suite uses original source route and writer.
            store(initial)
            sequence=[1000]
            def act(data='',text='',who=9001,message=False,invalid=None,
                    seq=None,snapshot=None):
                if seq is None:sequence[0]+=1;seq=sequence[0]
                else:sequence[0]=max(sequence[0],seq)
                spec={'actor':who,'data':data,'text':text,'message':message,
                      'update_id':seq,'snapshot':snapshot if snapshot is not None else state(),
                      'invalid':invalid}
                return php(admin,spec)['events'],seq
            def button(prefix,who=9001):
                # Read the exact server-rendered callback before the operation.
                parts=prefix.split('|')
                assert parts[0]=='gr' and parts[1] in ('t','h','v','c','n','p'),prefix
                method,category=parts[2],parts[3]
                metric=parts[4] if len(parts)>4 else 'age'
                route=('gr|f|' + method+'|'+category+'|'+metric
                       if parts[1] in ('v','c','p') or
                          (parts[1]=='n' and metric!='age')
                       else 'gr|r|'+method+'|'+category)
                events,_=act(route,who=who)
                for event in events:
                    if event[0]!='edit':continue
                    for row in json.loads(event[2])['inline_keyboard']:
                        for item in row:
                            cb=item.get('callback_data','')
                            if cb.startswith(prefix+'|'):
                                assert len(cb.encode())<=64,(prefix,cb)
                                return cb
                raise AssertionError(('actual_rule_button_missing',prefix,events))
            # Telegram validates callback_data as <=64 UTF-8 bytes. Exercise
            # the longest supported method/category/metric combinations from
            # the ACTUAL Persian editor, not merely hand-built token strings.
            methods=('nowpayments','zarinpal','nextpay','bank_transfer',
                     'gift_card','manual_usdt','manual_trx','wallet')
            expanded={method:[blank('has_active_order')] for method in methods}
            store({**initial,'gatewayRules':{'version':1,'methods':expanded}})
            for method in methods:
                for screen in ('gr|m|'+method,'gr|r|'+method+'|has_active_order',
                               'gr|f|'+method+'|has_active_order|volume'):
                    shown,_=act(screen)
                    assert len(shown)==1 and shown[0][0]=='edit',shown
                    for row in json.loads(shown[0][2])['inline_keyboard']:
                        for item in row:
                            cb=item.get('callback_data','')
                            assert cb and len(cb.encode('utf8'))<=64,(screen,cb)
            store(initial)
            cases.append('operator_all_methods_longest_category_callbacks_under_64_bytes')
            def cap_button(method,action='k',who=9001):
                events,_=act('gr|m|'+method,who=who)
                for event in events:
                    if event[0]!='edit':continue
                    for row in json.loads(event[2])['inline_keyboard']:
                        for b in row:
                            if b['callback_data'].startswith('gr|'+action+'|'+method+'|'):
                                assert len(b['callback_data'].encode())<=64
                                return b
                raise AssertionError(('missing_cap_button',events))
            cb=cap_button('bank_transfer')
            assert 'بدون محدودیت' in cb['text'],cb
            events,_=act(cb['callback_data'])
            assert any(e[0]=='send' and 'تومان' in e[1] for e in events),events
            before=state()
            for bad in ('-1','1.5','1,00','abc','99999999999999999999999999999'):
                act(text=bad,message=True)
                assert state()==before
            def propose_cap(value,who=9001):
                prior=state()
                events,nonce=act(text=value,who=who,message=True)
                assert state()==prior,(events,state(),prior)
                assert sql(w,e,f'SELECT step FROM users WHERE userid={who}').startswith('gr|capconfirm|'),events
                keys=[item['callback_data'] for event in events if event[0]=='send' and event[2]
                      for row in json.loads(event[2]).get('inline_keyboard',[]) for item in row]
                assert keys==['gr|s|'+str(nonce),'gr|x|'+str(nonce)],events
                return nonce,events
            nonce,events=propose_cap('۵۰۰٬۰۰۰')
            assert '500,000' in events[-1][1],events
            assert 'gatewayMaxAmountToman' not in state()
            for who,invalid in ((9002,None),(1001,None),(9001,'token'),(9001,'group')):
                act('gr|s|'+str(nonce),who=who,invalid=invalid)
                assert 'gatewayMaxAmountToman' not in state()
            events,_=act('gr|s|'+str(nonce))
            assert state()['gatewayMaxAmountToman']=={'bank_transfer':500000}
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            assert any(e[0]=='edit' and '500,000' in e[2] for e in events),events
            act('gr|s|'+str(nonce))
            assert state()['gatewayMaxAmountToman']=={'bank_transfer':500000}
            act(cap_button('bank_transfer')['callback_data'])
            cancel_nonce,_=propose_cap('600000')
            act('gr|x|'+str(cancel_nonce))
            assert state()['gatewayMaxAmountToman']=={'bank_transfer':500000}
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            wallet_button=cap_button('wallet',who=9001);gift_button=cap_button('gift_card',who=9002)
            act(wallet_button['callback_data'],who=9001);act(gift_button['callback_data'],who=9002)
            wallet_nonce,_=propose_cap('100',who=9001)
            gift_nonce,_=propose_cap('200',who=9002)
            act('gr|s|'+str(gift_nonce),who=9002)
            act('gr|s|'+str(wallet_nonce),who=9001)
            assert state()['gatewayMaxAmountToman']=={'bank_transfer':500000,'wallet':100,'gift_card':200}
            wallet_button=cap_button('wallet')
            act(wallet_button['callback_data'])
            stale_nonce,_=propose_cap('400')
            sql(w,e,"UPDATE setting SET value=JSON_SET(value,'$.gatewayMaxAmountToman.wallet',300) WHERE type='BOT_STATES'")
            act('gr|s|'+str(stale_nonce))
            assert state()['gatewayMaxAmountToman']['wallet']==300
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001').startswith('gr|capconfirm|')
            act('gr|x|'+str(stale_nonce))
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            # Typed cancel remains available before and after confirmation, and
            # arbitrary text cannot silently modify a staged proposal.
            act(cap_button('wallet')['callback_data'])
            cancel_nonce,_=propose_cap('450')
            act(text='999',message=True)
            assert state()['gatewayMaxAmountToman']['wallet']==300
            act(text=catalog_message('legacy_buttons.cancel'),message=True)
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            act('gr|s|'+str(cancel_nonce))
            assert state()['gatewayMaxAmountToman']['wallet']==300
            clear=cap_button('wallet','u')
            act(clear['callback_data'])
            assert 'wallet' not in state()['gatewayMaxAmountToman']
            act(clear['callback_data'])
            assert 'wallet' not in state()['gatewayMaxAmountToman']
            act(cap_button('gift_card')['callback_data'])
            clear_nonce,_=propose_cap('0')
            assert state()['gatewayMaxAmountToman']['gift_card']==200
            act('gr|s|'+str(clear_nonce))
            assert state()['gatewayMaxAmountToman']=={'bank_transfer':500000}
            for who,invalid in ((1001,None),(9001,'token'),(9001,'group')):
                before=state()
                act(cap_button('bank_transfer')['callback_data'],who=who,invalid=invalid)
                assert state()==before
                assert sql(w,e,f'SELECT step FROM users WHERE userid={who}')=='none'
            store(initial)
            cases.append('operator_amount_cap_create_clear_direct_edit_cas_independent_methods_and_authorization')
            cases.append('operator_amount_cap_staged_save_cancel_and_replay')
            # Actual private operator route: amount-mode controls appear together,
            # preserve the numeric amount, and never modify other methods.
            store({**initial,'gatewayMaxAmountToman':{'bank_transfer':500000,'wallet':100}})
            old_cap=cap_button('bank_transfer')
            old_clear=cap_button('bank_transfer','u')
            toggle=cap_button('bank_transfer','b')
            assert toggle['text']=='🔀 حالت مبلغ — سقف برای همه',toggle
            assert toggle['callback_data'].split('|')[-1]==old_cap['callback_data'].split('|')[-1]
            events,_=act('gr|m|bank_transfer')
            rows=json.loads(events[0][2])['inline_keyboard']
            i=next(i for i,row in enumerate(rows) if row[0]['callback_data']==old_cap['callback_data'])
            assert rows[i+1]==[toggle],rows
            assert catalog_message('payment_settings.gateway_rule_admin.mode_cap_summary').strip() in events[0][1],events
            before=state()
            for who,invalid in ((1001,None),(9001,'token'),(9001,'group'),(9001,'chat')):
                act(toggle['callback_data'],who=who,invalid=invalid)
                assert state()==before
            events,_=act(toggle['callback_data'])
            assert state()['gatewayAmountMode']=={'bank_transfer':'fallback'}
            assert state()['gatewayMaxAmountToman']==before['gatewayMaxAmountToman']
            assert any(e[0]=='edit' and catalog_message('payment_settings.gateway_rule_admin.mode_fallback_summary').strip() in e[1] for e in events)
            assert cap_button('bank_transfer')['text']=='💰 دسترسی جایگزین تا — 500,000 تومان'
            assert cap_button('bank_transfer','b')['text']=='🔀 حالت مبلغ — دسترسی جایگزین'
            assert cap_button('bank_transfer','u')['text']==catalog_message('payment_settings.gateway_rule_admin.fallback_clear')
            before=state()
            for stale in (toggle,old_cap,old_clear):
                events,_=act(stale['callback_data'])
                assert state()==before and any(e[0]=='deny' for e in events),events
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            # Save/Cancel and the displayed copy use the same fallback context.
            events,_=act(cap_button('bank_transfer')['callback_data'])
            assert any(e[0]=='send' and 'کاربران فاقد شرایط' in e[1] and '0 را ارسال کنید' in e[1] for e in events)
            nonce,_=propose_cap('۶۰۰٬۰۰۰')
            act('gr|x|'+str(nonce))
            assert state()==before
            act(cap_button('bank_transfer')['callback_data'])
            nonce,_=propose_cap('۶۰۰٬۰۰۰')
            events,_=act('gr|s|'+str(nonce))
            assert state()['gatewayMaxAmountToman']['bank_transfer']==600000
            assert state()['gatewayAmountMode']=={'bank_transfer':'fallback'}
            assert any(e[0]=='edit' and catalog_message('payment_settings.gateway_rule_admin.fallback_saved').strip() in e[1] for e in events)
            cases.append('operator_amount_mode_toggle_actual_copy_preserves_amount_and_stale_buttons')
            # Cross-mode edits are one CAS field; another method is independent.
            act(cap_button('bank_transfer')['callback_data'],who=9001)
            nonce,_=propose_cap('700000',who=9001)
            other=cap_button('wallet','b',who=9002)
            act(other['callback_data'],who=9002)
            act('gr|s|'+str(nonce),who=9001)
            assert state()['gatewayMaxAmountToman']=={'bank_transfer':700000,'wallet':100}
            assert state()['gatewayAmountMode']=={'bank_transfer':'fallback','wallet':'fallback'}
            act(cap_button('bank_transfer')['callback_data'],who=9001)
            nonce,_=propose_cap('800000',who=9001)
            act(cap_button('bank_transfer','b',who=9002)['callback_data'],who=9002)
            before=state()
            events,_=act('gr|s|'+str(nonce),who=9001)
            assert state()==before and any(e[0]=='deny' for e in events),events
            act('gr|x|'+str(nonce),who=9001)
            assert state()['gatewayAmountMode']=={'wallet':'fallback'}
            assert state()['gatewayMaxAmountToman']['bank_transfer']==700000
            # A direct amount edit also invalidates a previously rendered toggle.
            toggle=cap_button('bank_transfer','b')
            sql(w,e,"UPDATE setting SET value=JSON_SET(value,'$.gatewayMaxAmountToman.bank_transfer',750000) WHERE type='BOT_STATES'")
            before=state()
            events,_=act(toggle['callback_data'])
            assert state()==before and any(e[0]=='deny' for e in events),events
            act(cap_button('bank_transfer','b')['callback_data'])
            assert state()['gatewayAmountMode']['bank_transfer']=='fallback'
            act(cap_button('bank_transfer','u')['callback_data'])
            assert state()['gatewayAmountMode']['bank_transfer']=='fallback'
            assert 'bank_transfer' not in state()['gatewayMaxAmountToman']
            assert cap_button('bank_transfer')['text']=='💰 دسترسی جایگزین تا — غیرفعال'
            act(cap_button('bank_transfer')['callback_data'])
            nonce,_=propose_cap('10')
            act('gr|s|'+str(nonce))
            act(cap_button('bank_transfer')['callback_data'])
            nonce,_=propose_cap('0')
            act('gr|s|'+str(nonce))
            assert 'bank_transfer' not in state()['gatewayMaxAmountToman']
            assert state()['gatewayAmountMode']['bank_transfer']=='fallback'
            cases.append('operator_amount_mode_cross_mode_cas_independent_methods_and_zero_clear')
            # A malformed individual field is explicitly repairable, preserving
            # other methods; a malformed entire map must not be overwritten.
            store({**initial,'gatewayAmountMode':{'bank_transfer':'bad','wallet':'fallback'},
                   'gatewayMaxAmountToman':{'bank_transfer':500000}})
            toggle=cap_button('bank_transfer','b')
            assert 'نامعتبر' in toggle['text']
            act(toggle['callback_data'])
            assert state()['gatewayAmountMode']=={'wallet':'fallback'}
            assert state()['gatewayMaxAmountToman']=={'bank_transfer':500000}
            for malformed in (None,'bad',[1]):
                store({**initial,'gatewayAmountMode':malformed})
                before=state()
                events,_=act(cap_button('bank_transfer','b')['callback_data'])
                assert state()==before and any(e[0]=='deny' for e in events),events
            store(initial)
            cases.append('operator_amount_mode_invalid_field_repair_preserves_other_policies')
            events,_=act('gr|l')
            assert any(x[0]=='edit' and 'روش‌های پرداخت' in x[1] for x in events)
            events,_=act('gr|r|wallet|non_agents')
            assert any(x[0]=='edit' and 'ذخیره' in str(x) for x in events)
            assert 'gatewayRules' not in state()
            cases.append('operator_preview_does_not_persist')
            events,_=act('gr|a|wallet|non_agents')
            assert state()['gatewayRules']['methods']['wallet'][0]['category']=='non_agents'
            cases.append('operator_explicit_add')
            # A malformed persisted exemption must fail in the read-only page,
            # and in the authenticated writer WITHOUT advancing its global
            # source watermark or consuming the administrator's private wizard.
            events,_=act('gr|e|wallet')
            step_before=sql(w,e,'SELECT step FROM users WHERE userid=9001')
            assert step_before=='gr|exempt|wallet'
            source_before=sql(w,e,
                "SELECT value FROM setting WHERE type='ACHBOT_ADMIN_GATEWAY_SOURCE'")
            assert source_before
            clean=state()
            corrupt={**clean,'gatewayRuleExemptUsers':None}
            sql(w,e,"UPDATE setting SET value="+quoted(
                json.dumps(corrupt,ensure_ascii=False,separators=(',',':')))+
                " WHERE type='BOT_STATES'")
            events,_=act('gr|l')
            assert any(x[0]=='edit' and 'روش‌های پرداخت' not in x[1]
                       for x in events),events
            for request in ('callback','number'):
                if request=='callback':
                    events,_=act('gr|e|wallet')
                else:
                    events,_=act(text='1001 1002',message=True)
                assert state()==corrupt,(request,state())
                assert sql(w,e,'SELECT step FROM users WHERE userid=9001')==step_before
                assert sql(w,e,"SELECT value FROM setting WHERE type='ACHBOT_ADMIN_GATEWAY_SOURCE'")==source_before
                assert any(x[0]=='deny' or
                           (x[0]=='send' and 'معتبر' in x[1])
                           for x in events),events
            # Restore the synthetic fixture, never a live installation.
            sql(w,e,"UPDATE setting SET value="+quoted(
                json.dumps(clean,ensure_ascii=False,separators=(',',':')))+
                " WHERE type='BOT_STATES'")
            events,_=act(text=catalog_message('legacy_buttons.cancel'),message=True)
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            assert len(events)==2 and events[0][0]=='send' and events[0][1]==catalog_message('bot.bot.gateway_audience_settings.message.74d707fe02'),events
            assert json.loads(events[0][2])=={'remove_keyboard':True},events
            assert events[1][0]=='send' and 'inline_keyboard' in json.loads(events[1][2]),events
            assert any(button['callback_data']=='gr|e|wallet'
                       for row in json.loads(events[1][2])['inline_keyboard'] for button in row),events
            cases.append('explicit_null_admin_page_and_writer_atomic_denials')
            events,_=act('gr|m|bank_transfer')
            keyboard=json.loads([e for e in events if e[0]=='edit'][-1][2])['inline_keyboard']
            assert keyboard[-3][0]['callback_data']=='gr|e|bank_transfer'
            assert keyboard[-2][0]['callback_data']=='gr|ph|bank_transfer'
            assert keyboard[-1][0]['callback_data']=='gr|l'
            events,_=act('gr|e|wallet')
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='gr|exempt|wallet'
            assert any(e[0]=='send' and 'شناسه' in e[1] for e in events)
            events,_=act(text='1001, 1002\n1200 1001'+' '*2+'   1001'+' '*65,message=True)
            assert state()['gatewayRuleExemptUsers']=={'wallet':[1001,1002,1200]}
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            assert len(events)==2 and catalog_message('payment_settings.gateway_rule_admin.exempt_saved').strip() in events[0][1],events
            assert json.loads(events[0][2])=={'remove_keyboard':True}
            assert events[1][0]=='send' and any(
                button['callback_data']=='gr|e|wallet'
                for row in json.loads(events[1][2])['inline_keyboard'] for button in row)
            events,_=act('gr|e|bank_transfer')
            events,_=act(text='1400',message=True)
            assert state()['gatewayRuleExemptUsers']=={
                'wallet':[1001,1002,1200],'bank_transfer':[1400]}
            events,_=act('gr|e|wallet')
            before_exempt=json.dumps(state(),sort_keys=True)
            events,_=act(text='1001 bad-id',message=True)
            assert json.dumps(state(),sort_keys=True)==before_exempt
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='gr|exempt|wallet'
            events,_=act(text='-1002 -1200 1401',message=True)
            assert state()['gatewayRuleExemptUsers']=={
                'wallet':[1001,1401],'bank_transfer':[1400]}
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            cancelled=json.dumps(state(),sort_keys=True)
            events,_=act('gr|e|wallet')
            events,_=act(text=catalog_message('legacy_buttons.cancel'),message=True)
            assert json.dumps(state(),sort_keys=True)==cancelled
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            assert not any(e[0]=='send' and catalog_message('payment_settings.gateway_rule_admin.exempt_saved').strip() in e[1] for e in events)
            assert len(events)==2 and json.loads(events[0][2])=={'remove_keyboard':True}
            assert events[0][1]==catalog_message('bot.bot.gateway_audience_settings.message.74d707fe02')
            assert any(button['callback_data']=='gr|e|wallet'
                       for row in json.loads(events[1][2])['inline_keyboard'] for button in row)
            cases.append('operator_real_private_multi_id_add_remove_atomic')
            # Preserve insertion order, not numeric order. Render only the latest
            # ten while the full exemption list remains stored and effective.
            additions=[5500,3100,5400,5001,4500,3900,4800,4200,5300,3200,4700,6100]
            events,_=act('gr|e|wallet')
            events,_=act(text=' '.join(map(str,additions)),message=True)
            assert state()['gatewayRuleExemptUsers']['wallet']==[1001,1401]+additions
            assert len(events)==2 and json.loads(events[0][2])=={'remove_keyboard':True}
            events,_=act('gr|e|wallet')
            prompts=[event[1] for event in events
                     if event[0]=='send' and 'شناسه‌های فعلی:' in event[1]]
            assert len(prompts)==1,prompts
            assert 'تعداد شناسه‌های معاف: 14' in prompts[0]
            assert '<code>'+', '.join(map(str,additions[-10:]))+'</code>' in prompts[0],prompts
            events,_=act(text=catalog_message('legacy_buttons.cancel'),message=True)
            assert state()['gatewayRuleExemptUsers']['wallet']==[1001,1401]+additions
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            cases.append('exempt_recent_ten_insertion_order_and_cancel_from_full_list')
            sql(w,e,"UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_9002'")
            events,_=act('gr|m|wallet',who=9002)
            assert any(e[0]=='edit' for e in events)
            events,_=act('gr|e|wallet',who=9002)
            assert sql(w,e,'SELECT step FROM users WHERE userid=9002')=='gr|exempt|wallet'
            events,_=act(text='1400',who=9002,message=True)
            assert 1400 in state()['gatewayRuleExemptUsers']['wallet']
            sql(w,e,"UPDATE setting SET value='support' WHERE type='ADMIN_ROLE_9002'")
            before_exempt=json.dumps(state(),sort_keys=True)
            events,_=act('gr|e|wallet',who=9002)
            assert json.dumps(state(),sort_keys=True)==before_exempt
            assert any(e[0]=='deny' for e in events)
            sql(w,e,"UPDATE setting SET value='manager' WHERE type='ADMIN_ROLE_9002'")
            cases.append('operator_allowed_support_denied_signed_exemption')
            events,_=act('gr|r|wallet|non_agents')
            keyboard=json.loads([e for e in events if e[0]=='edit'][-1][2])['inline_keyboard']
            assert keyboard[-4][0]['callback_data'].startswith('gr|h|wallet|non_agents|')
            assert catalog_message('payment_settings.gateway_rule_admin.combine_label').strip() in keyboard[-4][1]['text']
            assert keyboard[-4][1]['callback_data']==keyboard[-4][0]['callback_data']
            old_toggle=button('gr|h|wallet|non_agents')
            events,_=act(old_toggle)
            assert state()['gatewayRules']['methods']['wallet'][0]['match_all'] is False
            events,_=act(old_toggle)
            assert state()['gatewayRules']['methods']['wallet'][0]['match_all'] is False
            events,_=act(button('gr|h|wallet|non_agents'))
            assert state()['gatewayRules']['methods']['wallet'][0]['match_all'] is True
            cases.append('signed_combine_toggle_stale_replay_and_row_location')
            events,_=act(button('gr|n|wallet|non_agents|buy|count'))
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001').startswith('gr|edit|')
            assert any(x[0]=='send' for x in events)
            events,nonce=act(text='13',message=True)
            assert '|13|'+str(nonce)+'|0' in sql(w,e,'SELECT step FROM users WHERE userid=9001')
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['count']==0
            events,_=act('gr|s|'+str(nonce))
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['count']==13
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            cases.append('operator_private_integer_confirm_commit')
            # The new editor stays on the selected metric after Save. One-click
            # presets update only that metric; stale callbacks remain CAS-denied.
            assert any(e[0]=='edit' and 'تنظیم شرط' in e[1] and
                       'gr|f|wallet|non_agents|buy' not in e[1] for e in events),events
            events,_=act('gr|f|wallet|non_agents|buy')
            assert any(e[0]=='edit' and 'تنظیم شرط' in e[1] and
                       'تمام سابقه' in e[1] for e in events),events
            quick=button('gr|p|wallet|non_agents|buy|w30')
            events,_=act(quick)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']=={
                'count':1,'days':30,'direction':'recent'}
            assert any(e[0]=='edit' and '۳۰ روز' not in e[1] and
                       '30 روز اخیر' in e[1] for e in events),events
            before=json.dumps(state(),sort_keys=True)
            events,_=act(quick)
            assert json.dumps(state(),sort_keys=True)==before
            events,_=act(button('gr|c|wallet|non_agents|buy'))
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['count']==0
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['days']==0
            # A cleared recent preset retains direction; restore older before
            # exercising the prior toggle expectation and two-admin CAS.
            events,_=act(button('gr|v|wallet|non_agents|buy'))
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['direction']=='older'
            cases.append('operator_quick_preset_stale_cas_and_stay_on_metric')
            events,_=act(button('gr|n|wallet|non_agents|renew|days'))
            events,_=act(text='bad',message=True)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['renew']['days']==0
            assert any(x[0]=='send' and 'معتبر' in x[1] for x in events)
            events,_=act(text='250',message=True)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['renew']['days']==0
            token=int(sql(w,e,'SELECT step FROM users WHERE userid=9001').split('|')[-2])
            events,_=act('gr|x|'+str(token))
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['renew']['days']==0
            cases.append('operator_invalid_and_cancel')
            events,_=act('gr|a|wallet|agents',who=9002)
            assert len(state()['gatewayRules']['methods']['wallet'])==2
            events,_=act(button('gr|v|wallet|non_agents|buy',who=9001),who=9001)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['direction']=='recent'
            events,_=act(button('gr|t|wallet|agents',who=9002),who=9002)
            assert not state()['gatewayRules']['methods']['wallet'][1]['enabled']
            cases.append('two_admins_independent_fields')
            current=json.dumps(state(),sort_keys=True)
            events,_=act(button('gr|c|wallet|non_agents|buy'),invalid='token')
            assert json.dumps(state(),sort_keys=True)==current
            events,_=act('gr|d|wallet|agents',who=9002,invalid='group')
            assert json.dumps(state(),sort_keys=True)==current
            events,_=act(button('gr|t|wallet|agents',who=9002),who=9002,invalid='sender')
            assert json.dumps(state(),sort_keys=True)==current
            cases.append('unauthenticated_group_sender_rejected')
            # Stale callback retries and revoked admins do not mutate.
            old_callback=button('gr|t|wallet|agents',who=9002)
            old_source=int(json.loads(sql(w,e,"SELECT value FROM setting WHERE type='ACHBOT_ADMIN_GATEWAY_SOURCE'"))['last_update_id'])
            events,_=act(old_callback,who=9002,seq=old_source)
            assert json.dumps(state(),sort_keys=True)==current
            sql(w,e,"UPDATE users SET isAdmin=0 WHERE userid=9002")
            events,_=act('gr|d|wallet|agents',who=9002)
            assert json.dumps(state(),sort_keys=True)==current
            cases.append('stale_or_revoked_admin_rejected')
            # Numeric editor rejects arbitrary overflow and invalid negative.
            events,_=act(button('gr|n|wallet|non_agents|time|days'))
            events,_=act(text='9223372036854775808',message=True)
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001').startswith('gr|edit|')
            assert any(x[0]=='send' and 'معتبر' in x[1] for x in events)
            events,_=act(text='-2',message=True)
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001').startswith('gr|edit|')
            events,nonce=act(text='17',message=True)
            events,_=act('gr|s|'+str(nonce))
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['time']['days']==17
            cases.append('operator_arbitrary_17_and_overflow_rejected')
            events,_=act(button('gr|n|wallet|non_agents|topup|count'))
            events,nonce=act(text='2147483648',message=True)
            events,_=act('gr|s|'+str(nonce))
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['topup']['count']==2147483648
            cases.append('operator_64_bit_integer_not_32_bit_preset')
            sql(w,e,"UPDATE users SET isAdmin=1 WHERE userid=9002")
            events,_=act(button('gr|n|wallet|non_agents|buy|count',who=9001),who=9001)
            events,first_nonce=act(text='23',message=True,who=9001)
            events,_=act(button('gr|n|wallet|non_agents|buy|count',who=9002),who=9002)
            events,second_nonce=act(text='33',message=True,who=9002)
            events,_=act('gr|s|'+str(second_nonce),who=9002)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['count']==33
            events,_=act('gr|s|'+str(first_nonce),who=9001)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['count']==33
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001').startswith('gr|confirm|')
            events,_=act('gr|x|'+str(first_nonce),who=9001)
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            cases.append('two_admin_same_field_stale_editor_cas_rejected')
            events,_=act(button('gr|n|wallet|non_agents|volume|count',who=9001),who=9001)
            events,first_nonce=act(text='12',message=True,who=9001)
            events,_=act(button('gr|n|wallet|non_agents|topup|days',who=9002),who=9002)
            events,second_nonce=act(text='20',message=True,who=9002)
            events,_=act('gr|s|'+str(second_nonce),who=9002)
            events,_=act('gr|s|'+str(first_nonce),who=9001)
            metrics=state()['gatewayRules']['methods']['wallet'][0]['metrics']
            assert metrics['volume']['count']==12 and metrics['topup']['days']==20
            cases.append('two_admin_distinct_field_interleaving_both_persist')
            # B2: use an actual previously rendered admin button, then have a
            # second REAL signed administrator session save a change. The old
            # button arrives afterward with a higher Telegram update_id.
            def stale_refused(callback,old_state,who=9001):
                source_before=json.loads(sql(w,e,
                    "SELECT value FROM setting WHERE type='ACHBOT_ADMIN_GATEWAY_SOURCE'"))
                events,received=act(callback,who=who)
                assert received==sequence[0] and received>source_before['last_update_id']
                assert json.dumps(state(),sort_keys=True)==old_state,events
                source_after=json.loads(sql(w,e,
                    "SELECT value FROM setting WHERE type='ACHBOT_ADMIN_GATEWAY_SOURCE'"))
                assert source_before==source_after,'rejected stale edit advanced source marker'
                assert any(x[0]=='deny' and catalog_message('bot.bot.gateway_audience_settings.alert.ce46e4b2e2').strip() in x[1] for x in events),events
                refreshed=[x for x in events if x[0]=='edit']
                assert refreshed and catalog_message('bot.bot.gateway_audience_settings.message.553d718ccf').strip() in refreshed[-1][1],events
                assert refreshed[-1][2] and 'inline_keyboard' in refreshed[-1][2]
            clear_old=button('gr|c|wallet|non_agents|buy',who=9001)
            events,_=act(button('gr|n|wallet|non_agents|buy|count',who=9002),who=9002)
            events,nonce=act(text='55',message=True,who=9002)
            events,_=act('gr|s|'+str(nonce),who=9002)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['count']==55
            expected=json.dumps(state(),sort_keys=True)
            stale_refused(clear_old,expected)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['count']==55
            cases.append('b2_old_clear_new_count_higher_update_id_denied')
            clear_old=button('gr|c|wallet|non_agents|buy',who=9001)
            events,_=act(button('gr|n|wallet|non_agents|buy|days',who=9002),who=9002)
            events,nonce=act(text='31',message=True,who=9002)
            events,_=act('gr|s|'+str(nonce),who=9002)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['days']==31
            expected=json.dumps(state(),sort_keys=True)
            stale_refused(clear_old,expected)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['buy']['days']==31
            cases.append('b2_old_clear_new_days_higher_update_id_denied')
            toggle_old=button('gr|t|wallet|agents',who=9001)
            events,_=act(button('gr|t|wallet|agents',who=9002),who=9002)
            current_enabled=state()['gatewayRules']['methods']['wallet'][1]['enabled']
            expected=json.dumps(state(),sort_keys=True)
            stale_refused(toggle_old,expected)
            assert state()['gatewayRules']['methods']['wallet'][1]['enabled'] is current_enabled
            cases.append('b2_old_toggle_new_toggle_higher_update_id_denied')
            direction_old=button('gr|v|wallet|non_agents|time',who=9001)
            events,_=act(button('gr|v|wallet|non_agents|time',who=9002),who=9002)
            direction=state()['gatewayRules']['methods']['wallet'][0]['metrics']['time']['direction']
            expected=json.dumps(state(),sort_keys=True)
            stale_refused(direction_old,expected)
            assert state()['gatewayRules']['methods']['wallet'][0]['metrics']['time']['direction']==direction
            cases.append('b2_old_direction_new_direction_higher_update_id_denied')
            edit_old=button('gr|n|wallet|non_agents|volume|count',who=9001)
            events,_=act(button('gr|n|wallet|non_agents|volume|count',who=9002),who=9002)
            events,nonce=act(text='77',message=True,who=9002)
            events,_=act('gr|s|'+str(nonce),who=9002)
            expected=json.dumps(state(),sort_keys=True)
            stale_refused(edit_old,expected)
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            cases.append('b2_old_numeric_edit_after_new_commit_does_not_open_wizard')
            # All legacy pre-token mutable buttons must fail closed, not silently
            # toggle previously displayed controls in a newer implementation.
            expected=json.dumps(state(),sort_keys=True)
            events,_=act('gr|c|wallet|non_agents|buy')
            assert json.dumps(state(),sort_keys=True)==expected
            cases.append('b2_legacy_unversioned_clear_callback_denied')
            # Delete requires an authenticated nonce-bearing two-step confirmation.
            snapshot=json.dumps(state(),sort_keys=True)
            events,_=act('gr|d|wallet|agents|123')
            assert json.dumps(state(),sort_keys=True)==snapshot
            events,nonce=act('gr|q|wallet|agents')
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001').startswith('gr|delete|wallet|agents|'+str(nonce)+'|')
            assert any(x[0]=='edit' and ('gr|d|wallet|agents|'+str(nonce)) in x[2] for x in events)
            assert json.dumps(state(),sort_keys=True)==snapshot
            events,_=act('gr|x|'+str(nonce))
            assert json.dumps(state(),sort_keys=True)==snapshot
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            cases.append('operator_delete_requires_confirmation_cancel_safe')
            events,nonce=act('gr|q|wallet|agents')
            events,_=act(button('gr|t|wallet|agents',who=9002),who=9002)
            before_delete=json.dumps(state(),sort_keys=True)
            events,_=act('gr|d|wallet|agents|'+str(nonce))
            assert json.dumps(state(),sort_keys=True)==before_delete
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001').startswith('gr|delete|')
            events,_=act('gr|x|'+str(nonce))
            events,_=act(button('gr|t|wallet|agents',who=9002),who=9002)
            cases.append('delete_fingerprint_conflict_with_other_admin')
            events,nonce=act('gr|q|wallet|agents')
            events,_=act('gr|d|wallet|agents|'+str(nonce))
            assert not any(x['category']=='agents'
                           for x in state()['gatewayRules']['methods']['wallet'])
            assert sql(w,e,'SELECT step FROM users WHERE userid=9001')=='none'
            events,_=act('gr|d|wallet|agents|'+str(nonce))
            assert not any(x['category']=='agents'
                           for x in state()['gatewayRules']['methods']['wallet'])
            cases.append('operator_confirmed_delete_single_use')
            assert sql(w,e,'SELECT id,user_id,type,state,request_date FROM pays ORDER BY id')==baseSnap
            cases.append('no_financial_side_effects')
    result={'complete':True,'section':a.section,'cases':len(cases),'scenarios':cases,
            'source_real':True,'owned_original_mariadb':True,
            'php_runtime':True,'payment_effects':0,'telegram_calls':0,
            'provider_effects':0}
    if a.report:a.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
