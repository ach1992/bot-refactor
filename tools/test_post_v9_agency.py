#!/usr/bin/env python3
"""Current agency routes, original application generations and durable delivery."""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import itertools
import json
from pathlib import Path
import subprocess
import threading

import database_fixture as owned
ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
PHP=r'''<?php
error_reporting(E_ALL);
set_error_handler(static function($n,$m){throw new ErrorException($m,0,$n);});
$root=$argv[1];$connection=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$connection->set_charset('utf8mb4');
$spec=json_decode($argv[4],true,64,JSON_THROW_ON_ERROR);
mysqli_report(($spec['strict']??true)?MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT:MYSQLI_REPORT_OFF);
$from_id=(int)$spec['actor'];$admin=9001;$data=$spec['data']??'';$text=$spec['text']??'';
$telegramWebhookSecret='Synthetic_Agency_Event_2026';$botState=['rewardChannel'=>'@fixture_report','supportID'=>'@support_fixture'];
$message_id=(int)($spec['message']??($data!==''?77:78));$time=time();$username='fixture';$first_name='Fixture';
$cancelKey='{"keyboard":[]}';$removeKeyboard='{"remove_keyboard":true}';$events=[];
$chat=(object)['id'=>(int)($spec['chat']??$from_id),'type'=>$spec['chat_type']??'private'];
$sender=(object)['id'=>$from_id,'first_name'=>'Fixture'];
$update=$data!==''?(object)['update_id'=>$spec['update'],'callback_query'=>(object)['id'=>'fixture',
    'from'=>$sender,'data'=>$data,'message'=>(object)['message_id'=>$message_id,'chat'=>$chat,'text'=>$text]]]:
    (object)['update_id'=>$spec['update'],'message'=>(object)['from'=>$sender,'chat'=>$chat,'message_id'=>$message_id,'text'=>$text]];
$callbackId=$update->callback_query->id??null;
if (!empty($spec['agent_report'])) {
    // Load the actual reporting implementation without bootstrapping the bot.
    require_once $root.'/tools/source_scan.php';
    eval(achbotExtractFunction($root.'/config.php','getAgentDetails'));
    function bot($method,$args) {
        if ($method!=='getChat') throw new RuntimeException('unexpected_report_telegram_method');
        $GLOBALS['events'][]=['getChat',$args];
        return (object)['result'=>(object)['username'=>'fixture','first_name'=>'Fixture','last_name'=>'Agent']];
    }
}
function getAgentKeys(){return '{}';}
if (isset($spec['discount_presentation'])) {
    require_once $root.'/src/Finance/AgentDiscounts.php';
    $botState['agencyPlanDiscount']=$spec['discount_presentation'];
    echo json_encode(['events'=>[['discountKeys',getAgentDiscounts($spec['target'])]]],JSON_THROW_ON_ERROR);
    return;
} else {
    function getAgentDiscounts($id){return '{}';}
}
function getAgentsList(){return '{}';}
function getRejectedAgentList(){return '{}';}
function getUserInfoKeys($id){return ['inline_keyboard'=>[]];}
function delMessage(){throw new RuntimeException('fixture disposable prompt unavailable');}
function getMainKeys(){return '{}';}
function alert($v,...$args){$GLOBALS['events'][]=['alert',$v];}
function answerCallbackQuery(...$args){$GLOBALS['events'][]=['answer',$args];}
function editText(...$args){$GLOBALS['events'][]=['editText',$args];}
function editKeys(...$args){$GLOBALS['events'][]=['editKeys',$args];}
function sendMessage($text,$keys=null,$mode=null,$uid=null){
    $target=$uid??$GLOBALS['from_id'];$GLOBALS['events'][]=['send',$target,$text,$keys,$mode];
    if (($GLOBALS['spec']['cleanup_fail']??false) && (json_decode($keys??'null',true)['remove_keyboard']??false))
        throw new RuntimeException('fixture_cleanup_failure');
    if (($GLOBALS['spec']['fail_recipient']??null)===$target) {
        if (!empty($GLOBALS['spec']['unknown'])) return null;
        return (object)['ok'=>false,'error_code'=>429,'description'=>'Too Many Requests','parameters'=>(object)['retry_after'=>1]];
    }
    return (object)['ok'=>true,'result'=>(object)['message_id'=>80+count($GLOBALS['events']),
        'chat'=>(object)['id'=>is_int($target)?$target:-1001234567,'username'=>is_string($target)?ltrim($target,'@'):null]]];
}
require_once $root.'/src/Telegram/UserEvents.php';
$userInfo=achbotProviderRow($connection,'SELECT * FROM users WHERE userid=?','i',[$from_id])??[];
if (isset($spec['cached_step'])) $userInfo['step']=$spec['cached_step'];
if (isset($spec['retention'])) {
    require_once $root.'/src/Storage/Maintenance.php';
    $start=achbotStorageBeginPreview($connection,9001,9001,'delivery');
    if ($start['status']!=='previewing') throw new RuntimeException('fixture_retention_preview');
    $token=$start['request']['token'];
    $drain=static function() use($connection,$token) {
        do {
            $r=achbotStorageSlice($connection,9001,100);
            if (!in_array($r['status'],['progress','ready','done'],true)) throw new RuntimeException('fixture_retention_slice');
        } while($r['status']==='progress');
        return achbotStorageRequest($connection,$token);
    };
    $preview=$drain();
    $c=achbotStorageControl($connection,9001,9001,$token,(int)$preview['control_version'],'confirm');
    if ($c['status']!=='queued') throw new RuntimeException('fixture_retention_confirm');
    $events[]=['retention',$preview,$drain()];
}
elseif (isset($spec['dispatch'])) achbotOperationalReportDispatch($connection,$spec['dispatch']);
elseif (($spec['route']??'')==='discount') require $root.'/src/Agent/Discounts.php';
elseif (($spec['route']??'')==='rejected') require $root.'/src/Agent/Rejected.php';
else require $root.'/src/Agent/Applications.php';
echo json_encode(['events'=>$events],JSON_THROW_ON_ERROR);
'''
def main():
    p=argparse.ArgumentParser();p.add_argument('--run-disposable',action='store_true',required=True);p.add_argument('--report',type=Path)
    p.add_argument('--focused-discount-report',action='store_true')
    a=p.parse_args();checks=[]
    with owned.owned_database(databases=(DB,)) as (w,env):
        script=w/'agency.php';script.write_text(PHP)
        counter=itertools.count(1000);lock=threading.Lock()
        def sql(q):return owned.sql(w,env,q,DB)
        def run(actor,data='',text='',*,php_timezone=None,**spec):
            with lock:seq=next(counter)
            spec=dict(actor=actor,data=data,text=text,update=seq,**spec)
            if 'fixed_update' in spec:spec['update']=spec.pop('fixed_update')
            php=['php']+(['-d','date.timezone='+php_timezone] if php_timezone else [])
            proc=subprocess.run(php+['-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,stream_socket_server',
                '-d','log_errors=1','-d','error_log='+str(w/'agency-errors.log'),str(script),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(spec)],
                capture_output=True,text=True,timeout=25)
            assert proc.returncode==0,(proc.stdout,proc.stderr,(w/'agency-errors.log').read_text()[-2000:] if (w/'agency-errors.log').exists() else '')
            return json.loads(proc.stdout)['events'],seq
        def check(label,ok):
            assert ok,label
            checks.append(label)
        def field(user,col):
            return sql(f'SELECT {col} FROM users WHERE userid={user}').strip()
        row=int(field(1001,'id'))
        def ref(gen,kind='request'):return f'agency-{kind}:{row}:{gen}'
        def states(reference):return sql("SELECT recipient,state FROM payment_followup_intents WHERE operational_ref='"+reference+"' ORDER BY recipient").splitlines()
        def outgoing(events,target):return sum(e[0]=='send' and e[1]==target for e in events)
        def evidence_home(events,target):
            return any(e[0]=='send' and e[1]==target and
                [b['callback_data'] for row in (json.loads(e[3] or 'null') or {}).get('inline_keyboard',[]) for b in row]==['evidenceHome'] for e in events)
        def removed(events,target):return sum(e[0]=='send' and e[1]==target and bool(json.loads(e[3] or 'null') or {}) and bool(json.loads(e[3]).get('remove_keyboard')) for e in events)
        def start(gen,actor=9001,**kw):return run(actor,f'agencyApprove1001_{gen}',**kw)[0]
        def decline(gen,actor=9001,**kw):return run(actor,f'agencyDecline1001_{gen}',**kw)[0]
        def request(**kw):
            events,gen=run(1001,'requestAgency',**kw);return events,gen
        def due(reference):sql("UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE state='pending' AND operational_ref='"+reference+"'")
        def reset():sql("UPDATE users SET is_agent=0,step='none',temp=NULL WHERE userid=1001;UPDATE users SET step='none',temp=NULL WHERE userid IN (9001,9002)")
        def trigger(ddl):
            code='$c=new mysqli("localhost","root","",$argv[1],0,$argv[2]);$c->query($argv[3]);'
            subprocess.run(['php','-r',code,DB,str(w/'mysql.sock'),ddl],check=True,capture_output=True,timeout=10)
        sql("INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,first_start) VALUES(1003,'Other','other','0',0,'1700000000',0,'sent')")
        # Initial selection and historical pagination callbacks share the same
        # catalog, exclusions, original navigation payloads and read-only state.
        labels=json.loads(subprocess.check_output(['php','-r',
            'require '+json.dumps(str(ROOT/'messages/loader.php'))+';echo json_encode(['
            'achbotMessage("agent.discounts.agents_list.message.3c0d01e71b",["userName"=>"Fixture"]),'
            'achbotMessage("agent.discounts.agents_list.button.a38a46edb9"),'
            'achbotMessage("agent.discounts.agents_list.button.8f9628264c"),'
            'achbotMessage("legacy_buttons.back_button"),'
            'achbotMessage("agent.discounts.agents_list.alert.75b2cb38d6")]);'],text=True))
        body,previous,next_page,back,empty=labels
        sql("INSERT INTO server_categories(id,title,active) VALUES (1,'Category',1);"
            "INSERT INTO server_info(id,title,ucount,remark,flag) VALUES (1,'Server One','0','',''),(2,'Server Two','0','','');"
            "INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date) VALUES "+
            ','.join(f"({i},1,1,'Plan {i}',2592000,2147483648,100,'fixture',{i%2},'fixture')" for i in range(1,46)))
        sql("""UPDATE users SET is_agent=1,discount_percent='{"normal":"12","plans":{"2":"5","4":"6"},"servers":{"1":"8"}}' WHERE userid=1001""")
        def discount_state():
            return sql("SELECT userid,is_agent,step,discount_percent,wallet FROM users ORDER BY userid")
        original=discount_state()
        eligible=[i for i in range(1,46) if i not in (2,4)]
        def key(text,callback):
            return {'text':text,'callback_data':callback}
        def edit(rows):
            # Match the original PHP JSON serialization and Telegram argument bytes.
            keyboard=json.dumps({'inline_keyboard':rows},ensure_ascii=True,separators=(',',':')).replace('/','\\/')
            return [['editText',[77,body,keyboard]]]
        def plan_page(offset,agent='1001'):
            page=eligible[offset:offset+20]
            if not page:return [['alert',empty]]
            rows=[[key(f'Plan {i} Category',f'editAgentDiscountPlan{agent}_{i}')] for i in page]
            nav=[]
            if offset:nav.append(key(previous,f'nextAgentDiscountPlan{agent}_{offset-20}'))
            if len(page)==20:nav.append(key(next_page,f'nextAgentDiscountPlan{agent}_{offset+20}'))
            if nav:rows.append(nav)
            rows.append([key(back,f'agentPercentDetails{agent}')])
            return edit(rows)
        for data,offset,agent in (
            ('addDiscountPlanAgent1001',0,'1001'),
            ('nextAgentDiscountPlan1001_0',0,'1001'),
            ('nextAgentDiscountPlan1001_20',20,'1001'),
            ('nextAgentDiscountPlan1001_40',40,'1001'),
            ('nextAgentDiscountPlan1001_60',60,'1001'),
            ('nextAgentDiscountPlan1001_1',1,'1001'),
            ('nextAgentDiscountPlan01001_020',20,'01001'),
            ('addDiscountPlanAgent01001',0,'01001'),
        ):
            events,_=run(9001,data,route='discount')
            check('discount_selection:'+data,events==plan_page(offset,agent))
        events,_=run(9002,'addDiscountServerAgent1001',route='discount',strict=False)
        check('discount_server_selection',events==edit([[key('Server Two','editAgentDiscountServer1001_2')],
            [key(back,'agentPercentDetails1001')]]))
        for data in ('addDiscountPlanAgent1001','nextAgentDiscountPlan1001_20','addDiscountServerAgent1001'):
            events,_=run(1003,data,route='discount')
            check('discount_selection_denied:'+data,not any(e[0]=='editText' for e in events))
        check('discount_selection_read_only',discount_state()==original)
        # Real discount presentation, distinct from strict financial resolution.
        # Preserve configured/raw values, order, missing-target filtering,
        # the historical missing-category fallback and original callback IDs.
        label_remove,label_normal,label_plan,label_server=json.loads(subprocess.check_output(
            ['php','-r','require '+json.dumps(str(ROOT/'messages/loader.php'))+';echo json_encode(['
             'achbotMessage("payment.agent_discounts.get_agent_discounts.button.2b2966a54e"),'
             'achbotMessage("payment.agent_discounts.get_agent_discounts.button.526e310df4"),'
             'achbotMessage("payment.agent_discounts.get_agent_discounts.button.d15a8dbd6d"),'
             'achbotMessage("payment.agent_discounts.get_agent_discounts.button.82aaebb083")]);'],text=True))
        sql("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date) "
            "VALUES (46,9999,1,'Missing category',2592000,2147483648,100,'fixture',0,'fixture')")
        def discount_row(kind,id,value,title,agent):
            return [key(label_remove,f'removePercentOfAgent{kind}{agent}_{id}'),
                key(value+'%',f'editAgentDiscount{kind}{agent}_{id}'),key(title,'wizwizch')]
        def keyboard(agent,normal,kind,rows):
            return [[key(' ','wizwizch'),key(normal+'%',f'editAgentDiscountNormal{agent}_0'),
                key(label_normal,'wizwizch')],*rows,
                [key(label_plan if kind=='Plan' else label_server,f'addDiscount{kind}Agent{agent}')],
                [key(back,'agentsList')]]
        def presentation_state():
            return [discount_state(),sql('SELECT * FROM server_plans ORDER BY id'),
                    sql('SELECT * FROM server_info ORDER BY id'),sql('SELECT * FROM server_categories ORDER BY id')]
        focused={}
        def wire_rows(rows):
            return json.dumps({'inline_keyboard':rows},ensure_ascii=True,separators=(',',':')).replace('/','\\/')
        def presentation_case(name,mode,target,raw,expected,strict=True):
            sql("UPDATE users SET discount_percent="+
                ("NULL" if raw is None else "'"+raw+"'")+" WHERE userid=1001")
            before=presentation_state()
            result,_=run(9001,route='discount',discount_presentation=mode,target=target,strict=strict)
            check('discount_presentation:'+name,result==[['discountKeys',wire_rows(expected)]] and presentation_state()==before)
            focused[name]={'mode':mode,'target':target,'configured':raw,'wire':result,'read_only':True}
        raw='{"normal":"raw-normal","plans":{"04":"raw","2":-5,"9999":9,"46":null,"1":false,"3":2.5},"servers":{"2":"raw-server","9999":4,"1":0}}'
        presentation_case('plans_with_raw_and_missing_targets','on','01001',raw,keyboard('01001','raw-normal','Plan',[
            discount_row('Plan','04','raw','Plan 4 Category','01001'),
            discount_row('Plan','2','-5','Plan 2 Category','01001'),
            discount_row('Plan','46','','Missing category ','01001'),
            discount_row('Plan','1','','Plan 1 Category','01001'),
            discount_row('Plan','3','2.5','Plan 3 Category','01001')]))
        presentation_case('servers_with_raw_and_missing_targets','off','1001',raw,keyboard('1001','raw-normal','Server',[
            discount_row('Server','2','raw-server','Server Two','1001'),
            discount_row('Server','1','0','Server One','1001')]),strict=False)
        for mode,kind in [('on','Plan'),('off','Server')]:
            for name,configured in [('null',None),('invalid','not-json'),('scalar','false'),('wrong_scope','{"plans":"bad","servers":4}')]:
                presentation_case(kind+'_'+name,mode,'1001',configured,keyboard('1001','0',kind,[]))
            presentation_case(kind+'_nonagent',mode,'1003',raw,[])
            presentation_case(kind+'_absent',mode,'9999',raw,[])
        sql("DELETE FROM server_plans WHERE id=46")
        sql("""UPDATE users SET discount_percent='{"normal":"12","plans":{"2":"5","4":"6"},"servers":{"1":"8"}}' WHERE userid=1001""")
        check('discount_presentation_restored_fixture',discount_state()==original)
        if a.focused_discount_report:
            print(json.dumps({'complete':True,'focused':focused,'external_requests':0,'production_effects':0},
                ensure_ascii=False,separators=(',',':')))
            return

        # The report periods are cumulative, not disjoint buckets. Keep the
        # original date predicates, agent_bought filter, inactive-order behavior,
        # signed amounts, exact catalog labels, Telegram wire and read-only state.
        # Choose an isolated timezone away from midnight so fixture seeding
        # and the actual report cannot straddle a calendar-day rollover.
        report_timezone='UTC' if 6<=datetime.now(timezone.utc).hour<18 else 'Etc/GMT-12'
        periods=json.loads(subprocess.check_output(['php','-d','date.timezone='+report_timezone,'-r',
            'echo json_encode(array_map("strtotime",["today","yesterday","last week","last month","tomorrow"]));'],text=True))
        today,yesterday,week,month,tomorrow=periods
        sales=[(1001,tomorrow+3600,1234,1,1),
            (1001,(today+yesterday)//2,2345,1,0),
            (1001,(yesterday+week)//2,3456,1,1),
            (1001,(week+month)//2,-456,1,1),
            (1001,month-86400,9999,1,1),
            (1001,tomorrow+3600,9999,0,1),
            (1003,tomorrow+3600,9999,1,1)]
        sql("INSERT INTO orders_list(userid,token,transid,fileid,server_id,remark,expire_date,link,amount,status,date,agent_bought) VALUES "+
            ','.join(f"({uid},'fixture','',1,1,'report-{i}',1900000000,'[]',{amount},{status},'{when}',{agent})"
                for i,(uid,when,amount,agent,status) in enumerate(sales)))
        report_labels=json.loads(subprocess.check_output(['php','-r',
            'require '+json.dumps(str(ROOT/'messages/loader.php'))+';echo json_encode(['
            'str_replace("AGENT-NAME","Fixture Agent",achbotMessage("legacy_messages.agent_details")),'
            'achbotMessage("admin_settings.config.get_agent_details.button.5a788e64cb"),'
            'achbotMessage("admin_settings.config.get_agent_details.button.4ad1c24edd"),'
            'achbotMessage("admin_settings.config.get_agent_details.button.b939f33fef"),'
            'achbotMessage("admin_settings.config.get_agent_details.button.12c33cffe7")]);'],text=True))
        report_body,*period_labels=report_labels
        counts_and_totals=[(1,1234),(2,3579),(3,7035),(4,6579)]
        report_keys=[[key(f'({count}) {total:,}','wizwizch'),key(label,'wizwizch')]
            for (count,total),label in zip(counts_and_totals,period_labels)]
        report_keys.append([key(back,'agentsList')])
        report_json=json.dumps({'inline_keyboard':report_keys},ensure_ascii=True,separators=(',',':')).replace('/','\\/')
        before_orders=sql('SELECT * FROM orders_list ORDER BY id')
        before_users=sql('SELECT * FROM users ORDER BY id')
        for actor,strict in ((9001,True),(9002,False)):
            events,_=run(actor,'agentDetails1001',route='discount',agent_report=True,strict=strict,php_timezone=report_timezone)
            check('agent_report_cumulative_periods:'+str(actor),events==[
                ['getChat',{'chat_id':'1001'}],['editText',[77,report_body,report_json]]])
        events,_=run(1003,'agentDetails1001',route='discount',agent_report=True,php_timezone=report_timezone)
        check('agent_report_permission',not any(e[0] in ('editText','getChat') for e in events))
        check('agent_report_read_only',sql('SELECT * FROM orders_list ORDER BY id')==before_orders and
            sql('SELECT * FROM users ORDER BY id')==before_users)
        sql('DELETE FROM orders_list')
        sql("DELETE FROM server_plans;DELETE FROM server_info;DELETE FROM server_categories;"
            "UPDATE users SET is_agent=0,discount_percent=NULL WHERE userid=1001")
        for strict in (True,False):
            tag='strict' if strict else 'off'
            reset()
            events,gen=request(strict=strict,fail_recipient=9001)
            check(tag+':request_commits_before_send',field(1001,'is_agent')=='2' and outgoing(events,9001)==1)
            check(tag+':independent_original_audience',states(ref(gen))==['9001\tpending','@fixture_report\tacknowledged'])
            due(ref(gen))
            events,_=run(9001,dispatch=ref(gen),strict=strict)
            check(tag+':request_known_failure_recovery_only',outgoing(events,9001)==1 and outgoing(events,'@fixture_report')==0)
            events,_=run(9001,dispatch=ref(gen),strict=strict)
            check(tag+':original_request_not_resent',not events)
            events,_=request(strict=strict)
            check(tag+':already_pending_no_new_report',outgoing(events,9001)==0)
            for bad in ('agencyDecline1001','agencyDecline1001_0','agencyDecline1001_999999999999999999999999','agencyDecline1001_'+str(gen)+'x'):
                run(9001,bad,strict=strict)
                check(tag+':malformed_'+bad,field(1001,'is_agent')=='2')
            decline(gen,actor=1003,strict=strict)
            check(tag+':nonadmin_denied',field(1001,'is_agent')=='2')
            decline(gen,chat_type='group',strict=strict)
            check(tag+':foreign_frame_denied',field(1001,'is_agent')=='2')
            start(gen,strict=strict)
            step=field(9001,'step')
            check(tag+':approval_editor_pinned',step==f'agencyApprove1001_{gen}_77')
            run(9001,'unrelated',text='12',strict=strict)
            check(tag+':callback_text_not_typed',field(1001,'is_agent')=='2' and field(9001,'step')==step)
            run(9001,text='101',strict=strict)
            check(tag+':invalid_discount_no_role_change',field(1001,'is_agent')=='2' and field(9001,'step')==step)
            events,_=run(9001,text='۱۲' if strict else '12',strict=strict,fail_recipient=1001)
            check(tag+':decision_committed_with_original_notice',field(1001,'is_agent')=='1' and field(9001,'step')=='none' and
                json.loads(field(1001,'discount_percent'))=={'normal':'12'} and states(ref(gen,'result'))==['1001\tpending'])
            due(ref(gen,'result'))
            events,_=run(9001,dispatch=ref(gen,'result'),strict=strict)
            check(tag+':approval_notice_retry_only',outgoing(events,1001)==1 and states(ref(gen,'result'))==['1001\tacknowledged'] and evidence_home(events,1001))
            decline(gen,strict=strict)
            check(tag+':decided_replay_no_mutation',field(1001,'is_agent')=='1')
            run(9001,'releaseRejectedAgent1001',route='rejected',strict=strict)
            check(tag+':old_rejected_control_cannot_reset_agent',field(1001,'is_agent')=='1')
            run(9001,'editAgentDiscountNormal1001_0',route='discount',strict=strict)
            step=field(9001,'step')
            check(tag+':discount_editor_survives_missing_prompt',step=='editAgentDiscountNormal1001_0_77')
            run(9001,'unrelated',text='50',route='discount',strict=strict)
            check(tag+':discount_callback_not_typed',field(9001,'step')==step and json.loads(field(1001,'discount_percent'))['normal']=='12')
            sql("""UPDATE users SET discount_percent='{"normal":"12","plans":{"7":"5"}}' WHERE userid=1001""")
            run(9001,text='35' if strict else '٣٥',route='discount',strict=strict)
            check(tag+':discount_preserves_other_scope',field(9001,'step')=='none' and json.loads(field(1001,'discount_percent'))['normal']=='35' and json.loads(field(1001,'discount_percent'))['plans']=={'7':'5'})
            run(9001,'removeAgent1001',route='discount',strict=strict)
            check(tag+':remove_only_current_agent',field(1001,'is_agent')=='0')
            reset()
            events,new=request(strict=strict)
            decline(gen,strict=strict)
            check(tag+':old_application_cannot_decide_new',field(1001,'is_agent')=='2')
            run(9001,'removeAgent1001',route='discount',strict=strict)
            run(9001,'releaseRejectedAgent1001',route='rejected',strict=strict)
            check(tag+':old_role_controls_cannot_cancel_pending',field(1001,'is_agent')=='2')
            start(new,strict=strict)
            decline(new,actor=9002,strict=strict,fail_recipient=1001,unknown=True)
            events,_=run(9001,text='not a discount',strict=strict)
            check(tag+':decline_wins_and_consumes_stale_editor',field(1001,'is_agent')=='-1' and field(9001,'step')=='none' and outgoing(events,1001)==0 and removed(events,9001)==1)
            events,_=run(9001,dispatch=ref(new,'result'),strict=strict)
            check(tag+':unknown_not_blindly_resent',not events and states(ref(new,'result'))==['1001\tunknown'])
            reset()
            _,gen=request(strict=strict)
            start(gen,strict=strict)
            events=decline(gen,strict=strict,cleanup_fail=True)
            check(tag+':same_actor_decline_retires_editor_independent_cleanup',field(1001,'is_agent')=='-1' and field(9001,'step')=='none' and removed(events,9001)==1 and states(ref(gen,'result'))==['1001\tacknowledged'] and evidence_home(events,1001))
            events=decline(gen,strict=strict)
            check(tag+':decline_replay_no_second_notice_or_cleanup',not removed(events,9001) and outgoing(events,1001)==0)
            reset()
            _,gen=request(strict=strict)
            start(gen,strict=strict)
            stale=field(9001,'step')
            sql("UPDATE users SET step='unrelated_newer_editor',temp='keep' WHERE userid=9001")
            events=decline(gen,strict=strict)
            check(tag+':decline_preserves_unrelated_editor',field(1001,'is_agent')=='-1' and field(9001,'step')=='unrelated_newer_editor' and removed(events,9001)==0)
            events,_=run(9001,text='12',cached_step=stale,strict=strict)
            check(tag+':stale_approval_preserves_newer_editor',field(9001,'step')=='unrelated_newer_editor' and removed(events,9001)==0)
            reset()
            _,gen=request(strict=strict)
            start(gen,strict=strict);start(gen,actor=9002,strict=strict)
            events,_=run(9002,text='12',strict=strict,cleanup_fail=True)
            check(tag+':approval_cleanup_failure_does_not_block_result',field(1001,'is_agent')=='1' and field(9002,'step')=='none' and removed(events,9002)==1 and states(ref(gen,'result'))==['1001\tacknowledged'])
            events=decline(gen,strict=strict)
            expected=subprocess.check_output(['php','-r','require '+json.dumps(str(ROOT/'messages/loader.php'))+';echo achbotMessage("legacy_messages.config_not_found");'],text=True)
            check(tag+':stale_decline_retires_editor_without_false_rejection',field(1001,'is_agent')=='1' and field(9001,'step')=='none' and removed(events,9001)==1 and any(e[0]=='send' and e[1]==9001 and e[2]==expected for e in events) and outgoing(events,1001)==0)
            reset()
            _,gen=request(strict=strict)
            start(gen,strict=strict);start(gen,actor=9002,strict=strict)
            barrier=threading.Barrier(2)
            def save(actor):barrier.wait(timeout=5);return run(actor,text='15',strict=strict)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(save,[9001,9002]))
            check(tag+':concurrent_exactly_one_decision',field(1001,'is_agent')=='1' and len(states(ref(gen,'result')))==1)
            due(ref(gen,'result'))
            run(9001,dispatch=ref(gen,'result'),strict=strict)
            check(tag+':concurrent_original_notice_ack',states(ref(gen,'result'))==['1001\tacknowledged'])
            reset()
            _,gen=request(strict=strict);start(gen,strict=strict)
            sql('CREATE TABLE fixture_agency_victim(n INT NOT NULL) ENGINE=MyISAM;INSERT INTO fixture_agency_victim VALUES(0)')
            trigger("""CREATE TRIGGER fixture_agency_deadlock BEFORE UPDATE ON users FOR EACH ROW
                BEGIN IF OLD.userid=1001 AND OLD.is_agent=2 AND NEW.is_agent=1 THEN
                UPDATE fixture_agency_victim SET n=n+1;
                IF (SELECT n FROM fixture_agency_victim LIMIT 1)=1 THEN SIGNAL SQLSTATE '40001' SET MYSQL_ERRNO=1213,MESSAGE_TEXT='fixture victim'; END IF;
                END IF; END""")
            try:
                run(9001,text='12',strict=strict)
                check(tag+':definite_deadlock_retried_before_effect',field(1001,'is_agent')=='1' and
                    sql('SELECT n FROM fixture_agency_victim').strip()=='2' and len(states(ref(gen,'result')))==1)
            finally:sql('DROP TRIGGER fixture_agency_deadlock;DROP TABLE fixture_agency_victim')
            reset()
            _,gen=request(strict=strict);start(gen,strict=strict)
            for errno,sqlstate in ((1213,'40001'),(1205,'HY000')):
                trigger(f"""CREATE TRIGGER fixture_agency_fail BEFORE UPDATE ON users FOR EACH ROW
                    BEGIN IF OLD.userid=1001 AND OLD.is_agent=2 AND NEW.is_agent=1 THEN
                    SIGNAL SQLSTATE '{sqlstate}' SET MYSQL_ERRNO={errno},MESSAGE_TEXT='fixture failure'; END IF; END""")
                try:
                    events,_=run(9001,text='12',strict=strict)
                    check(tag+':sql_failure_preserves_original_pending_'+str(errno),
                        field(1001,'is_agent')=='2' and not states(ref(gen,'result')) and outgoing(events,1001)==0 and
                        field(9001,'step')==f'agencyApprove1001_{gen}_77')
                finally:sql('DROP TRIGGER fixture_agency_fail')
            reset()
            # Add an eligible second staff copy of the original request.
            # Latest service_admin row is the actual generation reader.
            sql("DELETE FROM setting WHERE type IN ('ADMIN_NOTIFY_9002','ADMIN_ROLE_9002');INSERT INTO setting(type,value) VALUES ('ADMIN_NOTIFY_9002','on'),('ADMIN_ROLE_9002','manager')")
            _,gen=request(strict=strict)
            reference=ref(gen)
            admin_rows=sql(f"SELECT id,recipient,state FROM payment_followup_intents WHERE operational_ref='{reference}' AND role='service_admin' ORDER BY id").splitlines()
            assert len(admin_rows)==2 and all(x.endswith('\tacknowledged') for x in admin_rows),admin_rows
            original,duplicate=[int(x.split('\t')[0]) for x in admin_rows]
            sql(f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY,dispatched_at=dispatched_at-INTERVAL 100 DAY,acknowledged_at=acknowledged_at-INTERVAL 100 DAY WHERE operational_ref='{reference}';"
                f"UPDATE payment_followup_attempts a JOIN payment_followup_intents r ON r.id=a.intent_id SET a.started_at=a.started_at-INTERVAL 100 DAY,a.finished_at=a.finished_at-INTERVAL 100 DAY WHERE r.operational_ref='{reference}'")
            check(tag+':agency_original_generation_shared_at_creation',
                  sql(f"SELECT body_source_intent_id FROM payment_followup_intents WHERE id={duplicate}").strip()==str(original))
            events,_=run(9001,retention=True,strict=strict)
            check(tag+':agency_original_generation_survives_retention',
                  len(events)==1 and events[0][0]=='retention' and int(events[0][2]['processed_count'])==0 and
                  sql(f"SELECT body_source_intent_id FROM payment_followup_intents WHERE id={duplicate}").strip()==str(original))
            decline(gen,strict=strict)
            check(tag+':agency_decision_uses_compacted_original_generation',
                  field(1001,'is_agent')=='-1' and states(ref(gen,'result'))==['1001\tacknowledged'])
            sql("DELETE FROM setting WHERE type='ADMIN_ROLE_9002';UPDATE setting SET value='off' WHERE type='ADMIN_NOTIFY_9002'")
            reset()
            # Original event and state both roll back if notification storage fails.
            trigger("""CREATE TRIGGER fixture_agency_outbox BEFORE INSERT ON payment_followup_intents FOR EACH ROW
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture outbox failure'""")
            try:
                events,gen=request(strict=strict)
                check(tag+':request_outbox_failure_atomic',field(1001,'is_agent')=='0' and not states(ref(gen)) and outgoing(events,9001)==0)
            finally:sql('DROP TRIGGER fixture_agency_outbox')
        # Explicit re-entry of a real pending historical applicant, no bulk replay.
        sql("UPDATE users SET is_agent=2 WHERE userid=1003")
        events,gen=run(1003,'requestAgency')
        check('historical_pending_explicit_current_application',outgoing(events,9001)==1 and field(1003,'is_agent')=='2')
        tables=set(sql('SHOW TABLES').splitlines())
        assert tables==owned.current_schema_tables()
        report={'complete':True,'cases':len(checks),'checks':checks,'schema_tables':len(tables),'production_mutations':0,'external_requests':0}
    if a.report:a.report.write_text(json.dumps(report))
    print(json.dumps(report))
if __name__=='__main__':main()
