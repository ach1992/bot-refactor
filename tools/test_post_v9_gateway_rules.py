#!/usr/bin/env python3
"""Source-real per-method/category dynamic eligibility and Telegram editor.

Own disposable socket-only MariaDB, real PHP + consolidated current schema,
actual config.php writer and bot.php route extraction, no provider/Telegram calls.
"""
from __future__ import annotations
import argparse
import json
import subprocess
import time
from pathlib import Path
import database_fixture as owned
from database_fixture import sql_command
from test_payment_policy_routes import check_routes, DB as ROUTE_DB

ROOT=Path(__file__).resolve().parents[1]
DB=owned.SIDE[1]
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
require_once $argv[1].'/tools/payment_policy_migration.php';
if (!empty($spec['history_boundary'])) {
    $result=achbotCustomerHistoryCount(
       $connection,(int)$spec['actor'],'buy',90,
       (string)$spec['direction'],false,(int)$spec['clock']);
    echo json_encode(['count'=>$result],JSON_THROW_ON_ERROR);
    exit;
}
if (!empty($spec['isolation']) && $spec['isolation']==='READ-COMMITTED')
    $connection->query('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED');
$allowed=false;$canonical=null;$states=null;$migrationBlocked=false;
try {
    if ($spec['final']) {
        if (!$connection->begin_transaction()) throw new RuntimeException('begin');
        achbotPayUxLockDraftOwner($connection,(int)$spec['actor']);
    }
    $states=$spec['final']?achbotPayUxCurrentStatesLocked($connection):$botState;
    if (array_key_exists('amount',$spec)) {
        $allowed=achbotCheckoutMethodAllowedLocked($connection,$spec['method'],(int)$spec['actor'],
            $states??[],$spec['subject'],(int)$spec['amount']);
    } else {
        $states=$spec['final']?achbotPayUxCurrentStatesLocked($connection):$botState;
        $allowed=is_array($states) && achbotPayUxAudienceAllowedInState($connection,
            $spec['method'],(int)$spec['actor'],$states,(bool)$spec['final'],$spec['subject']);
    }
} catch (Throwable $e) { $allowed=false; }
// Compare only the accepted positive current first-admission contract.
// Malformed legacy states are intentionally not activated.
if ($spec['final'] && is_array($states) && is_string($spec['subject']??null) &&
    achbotMethodPolicyRoute($spec['subject'])!==null && ($spec['amount']??1)>0 &&
    !($spec['method']==='wallet' && $spec['subject']==='INCREASE_WALLET')) {
    try {
        $converted=achbotMethodPolicyMigratedStates($states,array_keys(achbotCheckoutMethodRegistry()),time());
    } catch (InvalidArgumentException $e) {$migrationBlocked=true;}
    if (!$migrationBlocked) {
        $canonical=achbotCheckoutPolicyDecisionLocked($connection,(int)$spec['actor'],$spec['subject'],
            (int)($spec['amount']??1),$converted,$spec['method'],time())['status']==='ALLOW';
    }
}
if ($spec['final']) $connection->rollback();
echo json_encode(['allowed'=>$allowed,'canonical'=>$canonical,'migration_blocked'=>$migrationBlocked],JSON_THROW_ON_ERROR);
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
    parity=0;blocked=0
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
            nonlocal parity,blocked
            command=['php','-n','-d','extension=mysqlnd','-d','extension=mysqli',
                '-d','log_errors=1','-d',f'error_log={w}/rules-php.log',
                '-d','display_errors=0','-d','allow_url_fopen=0',
                '-d','disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail',
                str(src),str(ROOT),str(w/'mysql.sock'),DB,
                json.dumps(spec,ensure_ascii=False)]
            proc=subprocess.run(command,cwd=w,env=e,capture_output=True,timeout=25)
            assert proc.returncode==0 and proc.stdout and not proc.stderr,(
                proc.returncode,proc.stdout[-500:],proc.stderr[-1500:])
            result=json.loads(proc.stdout)
            if result.get('canonical') is not None:
                assert result['canonical']==result['allowed'],(spec,result)
                parity+=1
            if result.get('migration_blocked'):blocked+=1
            return result
        eva=w/'rules-eval.php'
        if a.section!='admin': eva.write_text(EVAL)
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
        with owned.owned_database(databases=(ROUTE_DB,)) as (w,e):
            cases.extend(check_routes(w,e,ROUTE_DB))
        cases.append('canonical_admin_no_financial_side_effects')
    if a.section!='admin':
        assert parity>0 and blocked>0,(parity,blocked)
    result={'complete':True,'source_real_candidate_parity':parity,'malformed_conversion_blocked':blocked,'section':a.section,'cases':len(cases),'scenarios':cases,
            'source_real':True,'owned_original_mariadb':True,
            'php_runtime':True,'payment_effects':0,'telegram_calls':0,
            'provider_effects':0}
    if a.report:a.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
