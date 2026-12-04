#!/usr/bin/env python3
"""Actual subscription search, navigation, link and state actions on owned SQL/loopback Native."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess

from catalog_fixture import message as catalog_message
import database_fixture as owned
from source_fixture import write_extracted_driver
import provider_storage_fixture as storage
from test_post_v9_pasarguard_client import panel, USER, MARKER

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
PHP=r'''<?php
declare(strict_types=1);
error_reporting(E_ALL);
set_error_handler(static function($n,$s){throw new ErrorException($s,0,$n);});
define('ACHBOT_PG_TEST_LOOPBACK',true);
$root=$argv[1];$connection=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$connection->set_charset('utf8mb4');
$spec=json_decode($argv[4],true,64,JSON_THROW_ON_ERROR);
mysqli_report(($spec['strict']??true)?MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT:MYSQLI_REPORT_OFF);
$admin=9001;$from_id=(int)($spec['actor']??1001);
$update=(object)['update_id'=>(int)($spec['id']??31)];
require $root.'/src/Subscription/Search.php';
require $root.'/src/Subscription/LinkActions.php';
require_once $root.'/src/Telegram/Messages.php';
$u=achbotProviderRow($connection,'SELECT * FROM users WHERE userid=?','i',[$from_id]);
$result=null;$events=[];
function editText(...$args){
    if (is_array($args[1]??null)) return editRichMessage($args[0],$args[1],$args[2],$args[4]);
    if (in_array($GLOBALS['spec']['op'],['toggle','detail'],true)) {
        $GLOBALS['events'][]=['edit',...$args];
        return (object)['ok'=>true,'result'=>(object)['chat'=>(object)['id'=>$GLOBALS['from_id']],'message_id'=>$args[0]]];
    }
    $GLOBALS['events'][]='edit';return json_decode(json_encode($GLOBALS['spec']['edit']));
}
function sendMessage(...$args){
    if (is_array($args[0]??null)) return sendRichMessage($args[0],$args[1],$args[3]);
    $GLOBALS['events'][]=in_array($GLOBALS['spec']['op'],['toggle','detail'],true)?['send',...$args]:'send';
    return (object)['ok'=>true,'result'=>(object)['chat'=>(object)['id'=>$GLOBALS['from_id']],'message_id'=>42]];
}

function editRichMessage($mid,$rich,$keys,$actor){
    return \AchBot\Telegram\Messages\editRichMessage(static function($method,$data){
        $GLOBALS['events'][]=[$method,$data];
        return json_decode(json_encode($GLOBALS['spec']['edit']));
    },$actor,$mid,$rich,$keys);
}
function sendRichMessage($rich,$keys,$actor){
    return \AchBot\Telegram\Messages\sendRichMessage(static function($method,$data){
        $GLOBALS['events'][]=[$method,$data];
        return (object)['ok'=>true,'result'=>(object)['chat'=>(object)['id'=>$GLOBALS['from_id']],'message_id'=>42]];
    },$actor,$rich,$keys);
}
function delMessage(...$args){$GLOBALS['events'][]='delete';throw new RuntimeException('fixture cleanup refused');}
switch($spec['op']){
case 'search':$result=achbotSubscriptionSearch($connection,$from_id,$spec['mode'],$spec['input']);break;
case 'transition':
    if (isset($spec['cached_step'])) $u['step']=$spec['cached_step'];
    if (isset($spec['cached_temp'])) $u['temp']=$spec['cached_temp'];
    $result=\AchBot\Telegram\Conversation\transitionEditor($connection,$from_id,$u,$spec['next']??'none')!==null;
    break;
case 'revoked_cancel':
    require_once $root.'/src/Panel/ProviderAdmin.php';
    $userInfo=$u;$data='';$chat_id=$from_id;$message_id=81;$cancelKey='{}';
    $text=achbotMessage('legacy_buttons.cancel');
    $update=(object)['update_id'=>123,'message'=>(object)['message_id'=>81,'text'=>$text,
        'from'=>(object)['id'=>$from_id],'chat'=>(object)['id'=>$from_id,'type'=>'private']]];
    if (achbotHandleProviderAdmin()) {$result=false;break;}
    $result=\AchBot\Telegram\Conversation\transitionFromUpdate($connection,$from_id,$userInfo,$update)!==null;
    break;
case 'frame':
    $update=json_decode(json_encode($spec['update']));
    $result=\AchBot\Telegram\Conversation\source($update,$from_id,$spec['callback'])!==null;break;
case 'replace':$result=\AchBot\Telegram\Conversation\replaceTransient($from_id,81,$spec['rich']??'fixture','{}');break;
case 'ack':
    $result=\AchBot\Telegram\Messages\answerCallbackQuery(static function($method,$data){return [$method,$data];},'fixture','ok',false);break;
case 'link':
    $result=achbotSubscriptionLinkAction($connection,$from_id,(int)$spec['order'],(bool)$spec['rotate'],
        static function($order,$remote)use(&$events,$spec){
            $events[]=['order'=>(int)$order['id'],'url'=>$remote->subscription_url,'links'=>$remote->links,
                'verified'=>$remote->provider_render_proof,'proxy'=>$remote->proxy_settings];
            return (bool)($spec['present']??true);
        });break;
case 'detail':
case 'toggle':
    // Run the complete current route and its real post-effect renderer.
    // Native requests remain restricted to the owned loopback peer.
    require_once $root.'/src/Purchase/Core.php';
    require_once $root.'/settings/jdf.php';
    require_once $root.'/tools/source_scan.php';
    foreach (['achbotSupportsPanel','buildSubscriptionPresentation','buildConfigMessage',
        'getOrderDetailKeys','getUserOrderDetailKeys'] as $name)
        eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
    $data=$spec['callback']??'';$text=$spec['search_text']??'';$userInfo=$u;$message_id=81;$chat_id=$from_id;
    $callbackId='fixture';$botState=[];$botUrl='https://fixture.invalid/';
    if (isset($spec['search_text'])) {
        $message_id=82;
        $update->message=(object)['message_id'=>$message_id,'text'=>$text,
            'from'=>(object)['id'=>$from_id],'chat'=>(object)['id'=>$from_id,'type'=>'private']];
    } else $update->callback_query=(object)['id'=>$callbackId,'data'=>$data,
        'from'=>(object)['id'=>$from_id],'message'=>(object)['message_id'=>$message_id,
        'chat'=>(object)['id'=>$from_id,'type'=>'private']]];
    function alert(...$args){$GLOBALS['events'][]=['alert',...$args];}
    function answerCallbackQuery(...$args){$GLOBALS['events'][]=['ack',...$args];}
    function bot($method,$args){
        if ($method!=='getChat') throw new RuntimeException('fixture_unexpected_bot_method');
        $GLOBALS['events'][]=['getChat',$args];
        return (object)['ok'=>true,'result'=>(object)['first_name'=>'Fixture']];
    }
    if ($spec['op']==='detail') {
        register_shutdown_function(static function(){
            echo json_encode(['result'=>null,'events'=>$GLOBALS['events']],JSON_THROW_ON_ERROR);
        });
    }
    require $root.'/src/Subscription/CustomerRoutes.php';
    if ($spec['op']==='detail') exit;
    break;
case 'original':
    try {achbotProviderAssertOriginalCredentialsCurrent(achbotProviderRow($connection,'SELECT * FROM service_effects WHERE id=1'));$result=true;}
    catch(RuntimeException $e){$result=$e->getMessage();}
    break;
}
echo json_encode(['result'=>$result,'events'=>$events],JSON_THROW_ON_ERROR);
'''
def seed_subscription_fixture(sql,url):
    sql(f"""INSERT INTO server_categories(id,title,parent,active) VALUES (1,'Fixture',0,1);
        INSERT INTO server_config(id,panel_url,type,username,password) VALUES(2,'{url}','pasarguard','fixture','fixture-private-key');
        INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES(2,'Fixture','100','pg','',1,1);
        INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
        VALUES(7,1,2,'Fixture',2592000,2147483648,100,'description',1,'fixture','[2,5]');
        INSERT INTO orders_list(id,userid,token,transid,fileid,server_id,remark,uuid,expire_date,link,amount,status,date,agent_bought)
        VALUES (91,1001,'original','fixture',7,2,'fixture_user','fixture-uuid',2000000000,'["vless://original"]',100,1,'fixture',0),
        (92,1001,'token','fixture',7,2,'fixture_user_extra','fixture-uuid',2000000000,'[]',100,1,'fixture',1),
        (93,9002,'token','fixture',7,2,'fixture_user','fixture-uuid',2000000000,'[]',100,1,'fixture',0),
        (94,1001,'token','fixture',7,2,'retired','fixture-uuid',2000000000,'[]',100,0,'fixture',0),
        (95,1001,'token','fixture',7,2,'percent%literal','fixture-uuid',2000000000,'[]',100,1,'fixture',0);""")
    sql(storage.connection(2,1,url))
    sql(storage.identity(1,91,1,url,17,'2026-10-26T05:00:00.123456Z','fixture_user',MARKER,dict(group_ids=[2,5],data_limit=2147483648,expire=2000000000,status='active')))
    sql("UPDATE service_effects SET actor_userid=1001,source_kind='free_trial',source_ref='trial:1001' WHERE id=1")

def check_toggle_routes(sql,call,server,check):
    """Preserve route admission, exact Native wire, journal and detail output."""
    prefix='subscription.customer_routes.cancel_search_keyboard.'
    wait=['alert',catalog_message('legacy_messages.please_wait_message')]
    normal_denied=[wait,['alert',catalog_message(prefix+'alert.627f7fad2f'),True]]
    agent_denied=[wait,['send',catalog_message(prefix+'message.f0a1fc755c'),None,'HTML']]
    unavailable=[wait,['alert',catalog_message(prefix+'alert.724ff90245'),True]]
    failed=[wait,['send',catalog_message(prefix+'message.b63b579845'),None,'HTML']]
    sql("DELETE FROM orders_list WHERE id=93; UPDATE orders_list SET date='1700000000'; UPDATE users SET isAdmin=0 WHERE userid=9002")
    server.mode='ok';server.user=copy.deepcopy(USER);server.links_requested=False
    transcript=[]
    def invoke(label,callback,actor=1001,id=500,strict=True):
        # A toggle may only change the existing Native journal/remote status.
        orders=sql('SELECT * FROM orders_list ORDER BY id')
        users=sql('SELECT * FROM users ORDER BY id')
        money=sql('SELECT * FROM pays ORDER BY id')
        trace_start=len(server.trace);writes=server.write_count
        r=call(callback=callback,actor=actor,id=id,strict=strict)
        trace=server.trace[trace_start:];delta=server.write_count-writes
        state,key,snapshot=sql('SELECT provider_state,provider_mutation_key,provider_mutation_snapshot FROM service_effects WHERE id=1').strip().split('\t',2)
        if snapshot!='NULL':
            snapshot=json.loads(snapshot)
            # Both baseline and candidate use the actual durable timestamp
            # fields. Normalize only their run-specific values, not their
            # presence or any identity, intent, phase or result evidence.
            for field in ('requested_at','verified_at'):
                if field in snapshot:
                    from datetime import datetime
                    assert datetime.fromisoformat(snapshot[field]).utcoffset().total_seconds()==0
                    snapshot[field]='<utc-timestamp>'
        journal=[state,key,snapshot]
        check(label+':local_state',orders==sql('SELECT * FROM orders_list ORDER BY id') and
              users==sql('SELECT * FROM users ORDER BY id') and money==sql('SELECT * FROM pays ORDER BY id'))
        transcript.append([label,r['events'],trace,delta,server.user['status'],journal])
        return r['events'],trace,delta
    def reject(label,callback,expected,**kw):
        events,trace,delta=invoke(label,callback,**kw)
        check(label,events==expected and delta==0)
    for strict in (True,False):
        mode='strict' if strict else 'off'
        reject(mode+':missing_customer','changeUserConfigState999',normal_denied,strict=strict)
        reject(mode+':missing_agent','agentChangeUserConfigState999',agent_denied,strict=strict)
        reject(mode+':foreign_customer','changeUserConfigState91',normal_denied,actor=9002,strict=strict)
        reject(mode+':foreign_agent','agentChangeUserConfigState91',agent_denied,actor=9002,strict=strict)
        reject(mode+':nonagent','agentChangeUserConfigState91',agent_denied,strict=strict)
        sql('UPDATE users SET is_agent=1 WHERE userid=1001')
        reject(mode+':nonagent_order','agentChangeUserConfigState91',agent_denied,strict=strict)
        sql('UPDATE orders_list SET agent_bought=1 WHERE id=91')
        for native_status in ('expired','limited','on_hold'):
            server.user['status']=native_status
            for callback in ('changeUserConfigState91','agentChangeUserConfigState91'):
                reject(mode+':'+native_status+':'+callback,callback,unavailable,strict=strict)
        server.user['status']='active';server.mode='foreign_created'
        for callback in ('changeUserConfigState91','agentChangeUserConfigState91'):
            reject(mode+':foreign_native:'+callback,callback,unavailable,strict=strict)
        server.mode='ok'
        sql('UPDATE users SET is_agent=0 WHERE userid=1001; UPDATE orders_list SET agent_bought=0 WHERE id=91')
    def success(label,callback,id,status,actor=1001,admin_view=False,strict=True):
        events,trace,delta=invoke(label,callback,actor=actor,id=id,strict=strict)
        expected=[wait,wait]+([['getChat',{'chat_id':1001}]] if admin_view else [])
        # Preserve the actual detail surface, not just the mutation result.
        check(label,events[:-1]==expected and events[-1][0:2]==['edit',81] and
              events[-1][-2:]==['HTML',actor] and delta==1 and server.user['status']==status)
        buttons=[b for row in json.loads(events[-1][3])['inline_keyboard'] for b in row]
        if admin_view:
            check(label+':detail',any(b['callback_data']=='changeUserConfigState91' for b in buttons) and
                  buttons[-1]['callback_data']=='managePanel')
        else:
            check(label+':detail',buttons[-1]['callback_data'] in ('changeOrdersPage1','changeAgentOrder1'))
        check(label+':native_write',[(method,payload) for method,path,payload in trace if method=='PUT']==[('PUT',{'status':status})])
        check(label+':journal',sql('SELECT provider_mutation_key FROM service_effects WHERE id=1').strip()==f'telegram:{id}:toggle')
    success('customer_historical_prefix','legacy_changeUserConfigState091_suffix',501,'disabled')
    reject('same_update_no_second_write','changeUserConfigState91',failed,id=501)
    sql('UPDATE users SET is_agent=1 WHERE userid=1001; UPDATE orders_list SET agent_bought=1 WHERE id=91')
    success('agent_reenable','agentChangeUserConfigState91',502,'active',strict=False)
    success('owner_admin_detail','changeUserConfigState91',503,'disabled',actor=9001,admin_view=True)
    # The historical agent callback also works for staff, but still opens
    # customer details; preserve that distinct renderer choice.
    success('owner_agent_callback','agentChangeUserConfigState91',504,'active',actor=9001)
    # These historical regexes are deliberately unanchored and were two
    # sequential checks, not mutually exclusive alternatives. A combined
    # payload must keep the original ordering and once-only Native fence.
    events,trace,delta=invoke('compound_historical_callback',
        'agentChangeUserConfigState91_changeUserConfigState91',id=505)
    check('compound_historical_callback',events[:2]==[wait,wait] and
          events[2][0:2]==['edit',81] and events[3:]==failed and
          delta==1 and server.user['status']=='disabled')
    check('compound_native_write',[(method,payload) for method,path,payload in trace if method=='PUT']==[('PUT',{'status':'disabled'})])
    server.mode='modify_lie'
    events,trace,delta=invoke('unverified_native_write','changeUserConfigState91',id=506)
    check('unverified_native_write',events==failed and delta==1 and server.user['status']=='disabled')
    server.mode='ok'
    reject('unverified_write_same_update_fenced','changeUserConfigState91',normal_denied,id=506)
    reject('unverified_write_new_agent_update_fenced','agentChangeUserConfigState91',agent_denied,id=507)
    return hashlib.sha256(json.dumps(transcript,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def main():
    p=argparse.ArgumentParser();p.add_argument('--run-disposable',required=True,action='store_true');p.add_argument('--report',type=Path)
    a=p.parse_args();checks=[]
    with owned.owned_database(ROOT/'database/current-schema.sql') as (w,env), panel() as (server,url):
        script=w/'current_subscription.php';write_extracted_driver(script, PHP, ROOT, {
            'config.php': ['achbotSupportsPanel','buildSubscriptionPresentation','buildConfigMessage',
                           'getOrderDetailKeys','getUserOrderDetailKeys'],
        })
        def sql(q):return owned.sql(w,env,q,DB)
        def call(op,*,database=DB,**spec):
            proc=subprocess.run(['php',str(script),str(ROOT),str(w/'mysql.sock'),database,json.dumps(dict(op=op,**spec))],capture_output=True,text=True,timeout=35)
            assert proc.returncode==0,(proc.stdout,proc.stderr)
            try:return json.loads(proc.stdout)
            except ValueError:raise AssertionError(proc.stdout+'\n'+proc.stderr)
        def check(label,value):
            assert value,label
            checks.append(label)
        seed_subscription_fixture(sql,url)
        # Search scope, literal wildcard, precedence and no arbitrary result.
        for strict in (True,False):
            def search(mode,query,actor=1001):return call('search',mode=mode,input=query,actor=actor,strict=strict)['result']
            prefix='strict' if strict else 'off'
            check(prefix+':exact_owned',search('searchAgentConfig','fixture_user')=={'status':'found','id':91})
            check(prefix+':ambiguous_partial',search('searchAgentConfig','fixture')['status']=='ambiguous')
            check(prefix+':literal_percent',search('searchAgentConfig','%')=={'status':'found','id':95})
            check(prefix+':literal_underscore',search('searchAgentConfig','_')['status']=='ambiguous')
            check(prefix+':my_scope',search('searchMyConfig','extra')['status']=='missing')
            check(prefix+':inactive',search('searchAgentConfig','retired')['status']=='missing')
            check(prefix+':unauthorized_staff',search('searchUsersConfig','fixture')['status']=='denied')
            check(prefix+':staff_duplicate_exact',search('searchUsersConfig','fixture_user',9001)['status']=='ambiguous')
            # Verify the real typed route, not only its lookup helper. Missing
            # and ambiguous names retain the current editor with distinct copy.
            sql("UPDATE users SET step='searchAgentConfig_81',temp='current' WHERE userid=1001")
            before=sql('SELECT * FROM users WHERE userid=1001; SELECT * FROM orders_list ORDER BY id')
            for query,key in [('no_matching_subscription','search_missing'),('fixture','search_ambiguous')]:
                r=call('detail',search_text=query,strict=strict)
                events=r['events']
                assert len(events)==1 and events[0][0:2]==['send',catalog_message('subscription.customer_routes.'+key)],r
                assert json.loads(events[0][2])=={'inline_keyboard':[[{'text':catalog_message('legacy_buttons.cancel'),'callback_data':'cancelSearchConfig_81'}]]},r
                assert events[0][3]=='HTML',r
                check(prefix+':typed_'+key,before==sql('SELECT * FROM users WHERE userid=1001; SELECT * FROM orders_list ORDER BY id'))
            sql("UPDATE users SET step='searchAgentConfig_81',temp='current' WHERE userid=1001")
            check(prefix+':stale_step',not call('transition',cached_step='searchAgentConfig_80',strict=strict)['result'])
            check(prefix+':stale_temp',not call('transition',cached_temp='old',strict=strict)['result'])
            check(prefix+':current_transition',call('transition',strict=strict)['result'])
            sql("UPDATE users SET step='achbotDirectGift-protected' WHERE userid=1001")
            check(prefix+':protected_transition',not call('transition',strict=strict)['result'])
            sql("UPDATE users SET step='none',temp=NULL WHERE userid=1001")
        human=dict(from_={'id':1001},chat={'id':1001,'type':'private'},message_id=82,text='fixture')
        human['from']=human.pop('from_')
        check('private_typed',call('frame',update={'message':human},callback=False)['result'])
        for strict in (True,False):
            sql("UPDATE users SET isAdmin=0,step='pg:groups:plan:7',temp='pending' WHERE userid=9002")
            r=call('revoked_cancel',actor=9002,strict=strict)
            state=sql("SELECT step FROM users WHERE userid=9002").strip()
            check(('strict' if strict else 'off')+':revoked_provider_editor_can_cancel_own_draft',r['result'] and state=='none')
        cb={'callback_query':{'from':{'id':1001},'data':'test','message':human}}
        check('callback_not_typed',not call('frame',update=cb,callback=False)['result'])
        check('foreign_chat',not call('frame',update={'message':dict(human,chat={'id':9002,'type':'private'})},callback=False)['result'])
        check('shared_ack_transport',call('ack')['result']==['answerCallbackQuery',{'callback_query_id':'fixture','text':'ok','show_alert':False}])
        r=call('replace',edit={'ok':True,'result':{'message_id':82,'chat':{'id':1001}}})
        check('wrong_edit_ack_no_replacement',r=={'result':None,'events':['edit']})
        r=call('replace',edit={'ok':False,'error_code':400,'description':'Bad Request: message to edit not found'})
        check('missing_transient_best_effort_cleanup',r=={'result':42,'events':['edit','send','delete']})
        rich={'html':'<h2>آمار</h2><table><tr><td>1</td></tr></table>','is_rtl':True}
        edit_event=['editMessageText',{'chat_id':1001,'message_id':81,'rich_message':rich,'reply_markup':'{}'}]
        send_event=['sendRichMessage',{'chat_id':1001,'rich_message':rich,'reply_markup':'{}'}]
        r=call('replace',rich=rich,edit={'ok':True,'result':{'message_id':81,'chat':{'id':1001}}})
        check('rich_transient_exact_edit',r=={'result':81,'events':[edit_event]})
        for name,reply in [('unknown',None),('rate',{'ok':False,'error_code':429,'description':'Too Many Requests'}),('foreign',{'ok':True,'result':{'message_id':81,'chat':{'id':9002}}})]:
            r=call('replace',rich=rich,edit=reply)
            check('rich_transient_no_replay_'+name,r=={'result':None,'events':[edit_event]})
        r=call('replace',rich=rich,edit={'ok':False,'error_code':400,'description':'Bad Request: message to edit not found'})
        check('rich_transient_replacement_retains_format',r=={'result':42,'events':[edit_event,send_event,'delete']})

        # Same real Native action, including the journal and provider ownership.
        orig=sql("SELECT link,token,uuid FROM orders_list WHERE id=91")
        # Other same-name rows have no Native identity. Remove the synthetic
        # search-only foreign duplicate before testing physical-account proof.
        sql("DELETE FROM orders_list WHERE id=93; UPDATE users SET isAdmin=0 WHERE userid=9002")
        before=sql("SELECT * FROM orders_list ORDER BY id; SELECT * FROM wallet_entries ORDER BY id; SELECT * FROM pays ORDER BY id")
        for strict in (True,False):
            tag='strict' if strict else 'off'
            r=call('detail',callback='orderDetails91_open',strict=strict)
            sends=[e for e in r['events'] if e[0]=='send']
            check(tag+':completion_link_opens_new_owned_detail',len(sends)==1 and
                  'fixture_user' in sends[0][1] and not any(e[0]=='edit' for e in r['events']))
            r=call('detail',callback='orderDetails91',strict=strict)
            check(tag+':normal_detail_still_edits',any(e[0:2]==['edit',81] for e in r['events']))
            for callback,actor in [('orderDetails91_open',9002),('orderDetails999_open',1001)]:
                r=call('detail',callback=callback,actor=actor,strict=strict)
                check(tag+':completion_link_denied:'+str(actor),r['events']==[
                    ['alert',catalog_message('legacy_messages.no_order_found'),True]])
        check('completion_link_read_only',server.write_count==0 and before==sql(
            "SELECT * FROM orders_list ORDER BY id; SELECT * FROM wallet_entries ORDER BY id; SELECT * FROM pays ORDER BY id"))
        check('original_credential_current',call('original')['result'] is True)
        r=call('link',order=91,rotate=False)
        check('refresh_verified_read_only',r['result']=='shown' and server.write_count==0 and r['events'][0]['url']==USER['subscription_url'])
        check('refresh_does_not_rewrite_original',orig==sql("SELECT link,token,uuid FROM orders_list WHERE id=91"))
        check('foreign_owner_denied',call('link',actor=9002,order=91,rotate=True)['result']=='denied' and server.write_count==0)
        server.mode='links_invalid'
        r=call('link',order=91,rotate=False)
        check('unverified_links_not_success',r['result']=='unavailable' and not r['events'])
        server.mode='ok'
        r=call('link',order=91,rotate=True,id=400,present=False)
        check('rotation_commit_independent_of_view',r['result']=='view_unconfirmed' and server.write_count==1)
        check('original_delivery_rejected_after_rotation',call('original')['result']=='service_delivery_credentials_rotated')
        check('rotation_preserves_original_record',orig==sql("SELECT link,token,uuid FROM orders_list WHERE id=91"))
        r=call('link',order=91,rotate=True,id=400)
        check('same_update_get_only_recovery',r['result']=='shown' and server.write_count==1 and r['events'][0]['url'].endswith('/changed'))
        previous_url=server.user['subscription_url']
        server.user['subscription_url']=previous_url+'/external-change'
        for strict in (True,False):
            r=call('link',order=91,rotate=True,id=400,strict=strict)
            check(('strict' if strict else 'off')+':changed_subscription_url_not_original_success',r['result']=='review' and server.write_count==1 and not r['events'])
        server.user['subscription_url']=previous_url
        server.user['proxy_settings']={'vless':{'id':'external-change'}}
        r=call('link',order=91,rotate=True,id=400)
        check('changed_native_identity_not_original_success',r['result']=='review' and server.write_count==1 and not r['events'])
        r=call('link',order=91,rotate=False)
        check('explicit_refresh_current_native',r['result']=='shown' and server.write_count==1)
        server.mode='write_lost'
        r=call('link',order=91,rotate=True,id=401)
        check('unknown_rotation_fenced',r['result']=='review' and server.write_count==2)
        server.mode='ok'
        check('unknown_rotation_no_replay',call('link',order=91,rotate=True,id=401)['result']=='review' and server.write_count==2)
        check('unknown_rotation_new_click_fenced',call('link',order=91,rotate=True,id=402)['result']=='review' and server.write_count==2)
        check('unknown_rotation_read_only_refresh',call('link',order=91,rotate=False)['result']=='shown' and server.write_count==2)
        # The second already-owned database keeps the previous link history
        # intact. Its independent synthetic account uses the same loopback peer.
        toggle_db=owned.NAMES[0]
        toggle_sql=lambda q:owned.sql(w,env,q,toggle_db)
        seed_subscription_fixture(toggle_sql,url)
        toggle_digest=check_toggle_routes(toggle_sql,lambda **spec:call('toggle',database=toggle_db,**spec),server,check)
    report={'complete':True,'cases':len(checks),'checks':checks,'toggle_transcript_sha256':toggle_digest,'production_mutations':0,'external_requests':0}
    if a.report:a.report.write_text(json.dumps(report))
    print(json.dumps(report))
if __name__=='__main__':main()
