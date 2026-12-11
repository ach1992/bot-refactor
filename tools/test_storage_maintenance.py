#!/usr/bin/env python3
"""Source-real storage maintenance requests on disposable MariaDB only."""
from __future__ import annotations
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import time
import database_fixture as owned
import checkout_retention_fixture as checkout

ROOT=Path(__file__).resolve().parents[1]
DB,OTHER=owned.NAMES[::-1]
DRIVER=r'''<?php
declare(strict_types=1);
class FixtureStorageConnection extends mysqli {
    public bool $crash=false;
    public bool $crash_phase=false;
    private bool $phase_write=false;
    public function commit(int $flags=0,?string $name=null): bool {
        // Kill after an actual phase checkpoint but before its commit.
        if ($this->crash_phase && $this->phase_write) exit(77);
        return parent::commit($flags,$name);
    }
    public function prepare(string $query): mysqli_stmt|false {
        // Terminate the isolated worker at the real checkpoint boundary,
        // after domain mutation but before commit. No PHP cleanup handler
        // runs; the disconnected MariaDB transaction must roll back.
        if ($this->crash && str_starts_with($query,'UPDATE storage_maintenance SET processed_count=processed_count+?'))
            exit(76);
        if (str_starts_with($query,'UPDATE storage_maintenance SET source_index='))
            $this->phase_write=true;
        return parent::prepare($query);
    }
}
$root=$argv[1];$db=new FixtureStorageConnection('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');$spec=json_decode($argv[4],true,32,JSON_THROW_ON_ERROR);
$db->crash=$spec['crash']??false;
$db->crash_phase=$spec['crash_phase']??false;
mysqli_report(($spec['off']??false)?MYSQLI_REPORT_OFF:MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
require_once $root.'/src/Storage/Maintenance.php';
require_once $root.'/src/Storage/Routes.php';
require_once $root.'/tools/source_scan.php';
require_once $root.'/src/Broadcast/AdvertisingReports.php';
require_once $root.'/messages/loader.php';
$GLOBALS['admin']=9001;$GLOBALS['telegramWebhookSecret']='FixtureRetentionEvidenceKey2026';
$GLOBALS['botState']=['rewardChannel'=>''];$GLOBALS['fixture_wire']=0;
$actor=$spec['actor']??9001;$primary=9001;
$connection=$db;$from_id=$actor;$botToken='999999:fixture';$GLOBALS['route_events']=[];
function editText($mid,$body,$keys,$format='HTML',$recipient=9001) {
    if ((int)achbotProviderRow($GLOBALS['db'],'SELECT @@in_transaction AS tx')['tx']!==0)
        throw new RuntimeException('fixture_ui_in_transaction');
    $GLOBALS['route_events'][]=['body'=>$body,'keys'=>json_decode($keys,true,512,JSON_THROW_ON_ERROR),'message'=>$mid,'actor'=>$recipient];
    return (object)['ok'=>true,'result'=>(object)['message_id'=>$mid,'chat'=>(object)['id'=>$recipient]]];
}
function bot($method,$payload) {
    if ($method==='editMessageReplyMarkup') return (object)['ok'=>true,'result'=>(object)[
        'message_id'=>$payload['message_id'],'chat'=>(object)['id'=>$payload['chat_id']]]];
    throw new RuntimeException('fixture_unexpected_wire');
}
function fixtureStorageRoute(mysqli $db,array $spec,int $actor,int $primary): array {
    $callback=!isset($spec['input']);$action=$spec['callback']??'st|home';
    $sender=(object)['id'=>$spec['sender']??$actor,'is_bot'=>false];
    $frame=(object)['message_id'=>701,'date'=>time(),'chat'=>(object)['id'=>$spec['chat']??$actor,'type'=>$spec['chat_type']??'private'],
        'from'=>(object)['id'=>999999,'is_bot'=>true],
        'reply_markup'=>(object)['inline_keyboard'=>[[(object)['callback_data'=>$spec['keyboard']??$action]]]]];
    $update=(object)['update_id'=>$spec['update']??1000];
    if ($callback) $update->callback_query=(object)['data'=>$action,'from'=>$sender,'message'=>$frame];
    else $update->message=(object)['message_id'=>702,'date'=>time(),'chat'=>$frame->chat,'from'=>$sender,'text'=>$spec['input']];
    $cached=\AchBot\Telegram\Conversation\guardBroadcastProjection($db,$actor,
        achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$actor])??[],$update);
    return ['handled'=>$cached===null || achbotStorageHandle($db,$actor,$primary,$cached,$update),'events'=>$GLOBALS['route_events']];
}

function sendMessage($text,$keys,$mode,$recipient) {
    if ((int)achbotProviderRow($GLOBALS['db'],'SELECT @@in_transaction AS tx')['tx']!==0)
        throw new RuntimeException('fixture_wire_in_transaction');
    ++$GLOBALS['fixture_wire'];
    $id=(int)$GLOBALS['achbotTelegramDiagnosticContext']['followup_id'];
    if (($GLOBALS['spec']['outcome']??null)==='unknown') return (object)['ok'=>false];
    if (($GLOBALS['spec']['outcome']??null)==='rejected') return (object)['ok'=>false,'error_code'=>400,'description'=>'Bad Request: fixture definite rejection'];
    if (($GLOBALS['spec']['outcome']??null)==='rate') return (object)['ok'=>false,'error_code'=>429,'description'=>'Too Many Requests','parameters'=>(object)['retry_after'=>10]];
    return (object)['ok'=>true,'result'=>(object)['chat'=>(object)['id'=>(int)$recipient],'message_id'=>100000+$id]];
}
function fixtureWalletReport(mysqli $db,string $ref,bool $send): array {
    require_once $GLOBALS['root'].'/src/Wallet/Ledger.php';
    require_once $GLOBALS['root'].'/src/Finance/WalletReports.php';
    $db->begin_transaction();
    try {
        $e=achbotWalletApplyLocked($db,1001,'admin_adjustment',$ref,1,100,9001);
        achbotWalletReportStageLocked($db,$e['id'],9001);
        $r=achbotProviderRow($db,"SELECT id FROM payment_followup_intents WHERE wallet_entry_id=? AND recipient='9001'",'i',[$e['id']]);
        $db->commit();
    } catch (Throwable $error) {$db->rollback();throw $error;}
    $id=(int)$r['id'];
    return ['id'=>$id,'entry'=>$e['id'],'state'=>$send?achbotFollowupDispatchOne($db,$id):'pending',
        'wire'=>$GLOBALS['fixture_wire']];
}
function fixtureDrain(mysqli $db,int $primary,int $batch): array {
    $turns=0;$started=hrtime(true);
    while (true) {
        $r=achbotStorageSlice($db,$primary,$batch);
        ++$turns;
        if ($r['status']==='idle') return ['turns'=>$turns,'seconds'=>(hrtime(true)-$started)/1e9];
        if (!in_array($r['status'],['progress','done','ready','revoked'],true) || $turns>30000)
            throw new RuntimeException('fixture_drain:'.$r['status']);
    }
}
try {
    $out=match($spec['op']) {
        'route'=>fixtureStorageRoute($db,$spec,$actor,$primary),
        'menus'=>(function() use($root,$db,$actor): array {
            foreach (['getAdminKeys','getBotSettingKeys','achbotBotToggleDefinitions','achbotBotToggleValue'] as $name)
                eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
            return ['admin'=>json_decode(getAdminKeys(),true),'settings'=>json_decode(getBotSettingKeys(),true),
                'landing'=>achbotAdminRequestCapability('botSettings'),'toggle'=>achbotAdminRequestCapability('changeBotbotState'),
                'storage'=>achbotAdminRequestCapability('st|home'),
                'gate'=>achbotAdminRequestAllowed('botSettings',null,'none'),
                'stale_storage'=>achbotAdminRequestAllowed('st|home',null,'storageInput_a_-'),
                'escape'=>achbotAdminRequestAllowed('mainMenu',null,'storageInput_a_-')];
        })(),
        'defaults'=>achbotStoragePolicyRead($db),
        'inventory'=>achbotStorageInventory($db,$actor,$primary),
        'begin'=>achbotStorageBeginPreview($db,$actor,$primary,$spec['category']),
        'control'=>achbotStorageControl($db,$actor,$primary,$spec['token'],$spec['version'],$spec['action']),
        'status'=>achbotStorageRequest($db,$spec['token']),
        'history'=>achbotStorageHistory($db,$actor,$primary,$spec['before']??null,$spec['batch']??10),
        'slice'=>achbotStorageSlice($db,$primary,$spec['batch']??1),
        'drain'=>fixtureDrain($db,$primary,$spec['batch']??3),
        'schedule'=>achbotStorageScheduleAutomatic($db,$primary),
        'save'=>achbotStoragePolicySave($db,$actor,$primary,$spec['expected']??null,$spec['days'],$spec['automatic'],$spec['interval']??86400,$spec['history']??null),
        'history_preview'=>achbotBroadcastCleanupPreview($db,$actor,$primary,$spec['mode'],'j'.$spec['id']),
        'history_confirm'=>achbotBroadcastCleanupConfirm($db,$actor,$primary,$spec['mode'],'j'.$spec['id'],$spec['token']),
        'history_slice'=>achbotBroadcastCleanupSlice($db,$primary,$spec['batch']??1),
        'history_outcomes'=>achbotBroadcastOutcomeCounts($db,$spec['id']),
        'report'=>achbotAdReport($db,$spec['id']),
        'wallet_report'=>fixtureWalletReport($db,$spec['ref'],$spec['send']??true),
        'followup_replay'=>(function() use($db,$spec,$actor): array {
            $state=achbotFollowupDispatchOne($db,$spec['id'],$spec['explicit']??0,$spec['confirmation']??null);
            return ['state'=>$state,'wire'=>$GLOBALS['fixture_wire']];
        })(),
        'followup_redrive'=>(function() use($db,$spec): array {
            $r=achbotProviderRow($db,'SELECT * FROM payment_followup_intents WHERE id=?','i',[$spec['id']]);
            return ['state'=>achbotFollowupDispatchOne($db,$spec['id'],9001,achbotFollowupRedriveToken($r,9001)),
                'wire'=>$GLOBALS['fixture_wire']];
        })(),
        'followup_busy'=>(function() use($db,$primary,$argv,$spec): array {
            $other=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
            $row=achbotProviderRow($other,'SELECT * FROM payment_followup_intents WHERE id=?','i',[$spec['id']]);
            $name=achbotFollowupLeaseName($other,$row);
            if ((int)achbotProviderRow($other,'SELECT GET_LOCK(?,0) AS acquired','s',[$name])['acquired']!==1)
                throw new RuntimeException('fixture_followup_lease');
            try {return achbotStorageSlice($db,$primary,1);}
            finally {achbotProviderRow($other,'SELECT RELEASE_LOCK(?)','s',[$name]);$other->close();}
        })(),
        'plan_busy'=>(function() use($db,$primary,$argv,$spec): array {
            $other=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
            $row=achbotProviderRow($other,'SELECT id,lock_key FROM service_plan_changes WHERE id=?','i',[$spec['id']]);
            $name=achbotPlanRetentionLeaseName($other,$row);
            if (!$name || (int)achbotProviderRow($other,'SELECT GET_LOCK(?,0) AS acquired','s',[$name])['acquired']!==1)
                throw new RuntimeException('fixture_plan_lease');
            try {return achbotStorageSlice($db,$primary,1);}
            finally {achbotProviderRow($other,'SELECT RELEASE_LOCK(?)','s',[$name]);$other->close();}
        })(),
        'payment_busy'=>(function() use($db,$primary,$argv,$spec): array {
            $other=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
            $lease=achbotOriginalDispatchLeaseBegin($other,$spec['id']);
            if ($lease!=='owned') throw new RuntimeException('fixture_payment_lease');
            try {return achbotStorageSlice($db,$primary,1);}
            finally {achbotOriginalDispatchLeaseEnd($other,$spec['id'],$lease);$other->close();}
        })(),
        'isolation'=>(function() use($db,$primary,$argv,$spec): array {
            $other=new mysqli('localhost','root','',$spec['other'],0,$argv[2]);
            $name=achbotDatabaseLockName($db,'storage-maintenance');
            if ((int)achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS n','s',[$name])['n']!==1)
                throw new RuntimeException('fixture_storage_lease');
            try {
                $same=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
                return ['same'=>achbotStorageBeginPreview($same,9001,$primary,'advertising'),
                    'other'=>achbotStorageBeginPreview($other,9001,$primary,'advertising')];
            } finally {achbotProviderRow($db,'SELECT RELEASE_LOCK(?)','s',[$name]);}
        })(),
        default=>throw new RuntimeException('fixture_op')
    };
} catch (Throwable $e) {$out=['error'=>$e->getMessage()];}
echo json_encode($out,JSON_THROW_ON_ERROR);
'''

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-disposable',action='store_true',required=True)
    ap.add_argument('--report',type=Path)
    args=ap.parse_args()
    cases=[]
    with owned.owned_database() as (w,env):
        driver=w/'storage_maintenance.php';driver.write_text(DRIVER)
        def sql(q,db=DB):return owned.sql_command(w,env,q,db).strip()
        def call(op,db=DB,**kw):
            p=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),db,json.dumps(dict(op=op,**kw))],
                env=env,capture_output=True,text=True,timeout=45)
            assert p.returncode==0,(p.stdout,p.stderr)
            result=json.loads(p.stdout)
            return result
        def begin(category,actor=9001):
            r=call('begin',category=category,actor=actor)
            assert r['status']=='previewing',r
            return r['request']
        def status(r):return call('status',token=r['token'])
        def control(r,action,actor=None,**kw):
            return call('control',token=r['token'],version=int(r['control_version']),action=action,
                actor=int(r['actor']) if actor is None else actor,**kw)
        def confirm(r):
            r=status(r)
            assert r['state']=='ready',r
            result=control(r,'confirm')
            assert result['status']=='queued',result
            return result['request']
        def drain(**kw):
            r=call('drain',**kw)
            assert 'error' not in r,r
            return r
        def checksum(table):return sql('CHECKSUM TABLE '+table).split('\t')[-1]
        def pay(id,uid=1001,state='expired',age=12,ctx=True,payid=None,deadline=True):
            now=int(time.time());requested=now-(age+1)*86400;closed=now-age*86400
            if id==1:
                sql(checkout.CATALOG_SQL)
                assert checkout.run(w,env,DB,'single',1001,'draft-1',1)=={'id':1}
            elif id in (2,3,5):
                if id==2:
                    sql("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) VALUES (8,1,2,'Exact fixture plan',43200,536870912,100,'description',1,'fixture','[1]')")
                assert checkout.run(w,env,DB,'single',uid,f'draft-{id}',id,8)=={'id':id}
            else:
                sql(f"INSERT INTO pays(id,hash_id,user_id,type,plan_id,server_id,price,day,volume,description,provider_snapshot,checkout_draft_context,request_date,state,draft_expires_at) "
                    f"SELECT {id},'draft-{id}',{uid},type,plan_id,server_id,price,day,volume,description,provider_snapshot,checkout_draft_context,request_date,state,draft_expires_at FROM pays WHERE id=1")
            ident="'"+payid+"'" if payid else 'NULL'
            context='checkout_draft_context' if ctx else 'NULL'
            sql(f"UPDATE pays SET state='{state}',request_date={requested},updated_at=FROM_UNIXTIME({closed}),description=REPEAT('x',4000),checkout_draft_context={context},payid={ident},draft_expires_at={requested+1800 if deadline else 'NULL'} WHERE id={id}")
        def job(id):
            now=int(time.time())
            sql(f"INSERT INTO send_list(id,type,state,title,text,audience_snapshot,audience_frozen_at,confirmed_by,delivery_purpose,tracking_seconds,attribution_seconds) VALUES ({id},'text',3,'Fixture','Fixture','{{}}',UTC_TIMESTAMP(6),9001,'marketing',60,120)")
            for i,uid in enumerate((1001,9001,9002)):
                ack=now-(40 if i<2 else 1)*86400
                tail=f',{ack+1},201,{ack+121}' if i==1 else ',NULL,NULL,NULL'
                sql(f"INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid,delivery_state,attempted_at,resolved_at) SELECT {id},id,userid,'acknowledged',UTC_TIMESTAMP(6),UTC_TIMESTAMP(6) FROM users WHERE userid={uid}")
                sql(f"INSERT INTO bc_messages(broadcast_id,userid,message_id) VALUES ({id},{uid},{uid+100})")
                sql(f"INSERT INTO broadcast_ad_entries(broadcast_id,user_row_id,userid,token_sha256,ack_at,track_until,last_touch_at,last_message_id,touch_until) SELECT {id},id,userid,SHA2(CONCAT('{id}:',userid),256),{ack},{ack+60}{tail} FROM users WHERE userid={uid}")

        sql("INSERT INTO users(userid,name,username,refcode,date,isAdmin,first_start) VALUES (9003,'Support fixture','support','0','1700000000',1,'sent'),(9004,'Manager fixture','manager','0','1700000000',1,'sent')")
        sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9003','support'),('ADMIN_ROLE_9004','manager')")
        defaults=call('defaults')
        assert defaults['days']==dict(abandoned_checkout=7,advertising=30,delivery=90,service=90)
        assert not any(defaults['automatic'].values()) and call('schedule')['status']=='off'
        assert sql("SELECT COUNT(*) FROM setting WHERE type='STORAGE_RETENTION'")=='0'
        assert call('begin',category='advertising',actor=1001)['status']=='denied'
        assert call('history',actor=1001) is None and call('inventory',actor=1001) is None
        assert call('begin',category='advertising',actor=9003)['status']=='denied'
        assert call('history',actor=9003) is None and call('inventory',actor=9003) is None
        assert call('inventory',actor=9004)['estimate'] is True

        assert call('inventory',actor=9004)['physical_bytes'] is None
        assert call('inventory',actor=9002) is None and call('history',actor=9002) is None
        assert call('begin',category='advertising',actor=9002)['status']=='denied'
        assert len(call('inventory')['tables'])==len(owned.current_schema_tables())
        assert call('save',actor=9002,days=defaults['days'],automatic=defaults['automatic'])['status']=='denied'
        cases.append('default_off_metadata_only_inventory_existing_roles')

        # Actual storage route, actual extracted menu builders, and exact
        # private callback source. No fixture-only UI or business writer.
        def callbacks(r):
            return [b['callback_data'] for row in r['inline_keyboard'] for b in row if 'callback_data' in b]
        def route(action=None,actor=9001,**kw):
            r=call('route',actor=actor,**({'callback':action} if action is not None else {}),**kw)
            assert 'error' not in r and r['handled'],r
            assert all(len(b.encode())<=64 for event in r['events'] for b in callbacks(event['keys'])),r
            return r['events']
        def view(action,actor=9001,**kw):
            events=route(action,actor,**kw)
            assert len(events)==1,events
            return events[0]
        for actor in (9001,9004):
            m=call('menus',actor=actor)
            admin_rows=m['admin']['inline_keyboard']
            admin_callbacks=callbacks(m['admin'])
            if actor==9001:
                assert [[b['callback_data'] for b in row] for row in admin_rows[:2]]==[['botReports'],['adminsList']],m
                assert admin_callbacks.count('adminsList')==1 and admin_rows[1][0]['text']=='🔑 لیست ادمین ها',m
            else:
                assert 'adminsList' not in admin_callbacks,m
            assert [b['text'] for row in admin_rows for b in row if b.get('callback_data')=='agentsList']==['🤝 مدیریت همکاران'],m
            assert 'botSettings' in admin_callbacks and 'st|home' in callbacks(m['settings']),m
            assert m['landing']==m['storage']==m['toggle']=='bot_settings'
            assert m['gate'] and m['stale_storage'] and m['escape']
            assert 'changeBotbotState' in callbacks(m['settings']),m
            keys=callbacks(view('st|home',actor)['keys'])
            assert 'st|manual' in keys and 'botSettings' in keys
        def storage_denied(actor):
            m=call('menus',actor=actor)
            admin_callbacks=callbacks(m['admin'])
            assert 'adminsList' not in admin_callbacks,m
            assert [b['text'] for row in m['admin']['inline_keyboard'] for b in row if b.get('callback_data')=='agentsList']==(['🤝 مدیریت همکاران'] if actor==9002 else []),m
            assert 'botSettings' not in admin_callbacks and 'st|home' not in admin_callbacks,m
            assert callbacks(m['settings'])==['managePanel']
            assert not m['gate'] and not m['stale_storage'] and m['escape']
            for action in ('st|home','st|manual','st|policy','st|physical','st|i|0','st|h|0','st|p|v','st|e|a|-','st|t|a|-'):
                assert not route(action,actor), (actor,action)
            assert call('inventory',actor=actor) is None and call('history',actor=actor) is None
            assert call('begin',category='delivery',actor=actor)['status']=='denied'
        for actor in (1001,9002,9003):
            storage_denied(actor)
        sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','operator')")
        storage_denied(9002)
        assert 'message2All' in callbacks(call('menus',actor=9002)['admin'])
        assert not route('st|home',keyboard='forged') and not route('st|home',sender=9002)
        assert not route('st|home',chat=-1001,chat_type='supergroup')
        assert call('defaults')==defaults
        assert 'st|i|1' in callbacks(view('st|i|0')['keys'])
        assert callbacks(view('st|physical')['keys'])==['st|home']
        # One read-only preview, confirmed only by its initiating actor and
        # exact control revision; no data changes when rendering inventory.
        event=view('st|p|v',actor=9004)
        refresh=next(b for b in callbacks(event['keys']) if b.startswith('st|r|'))
        token=refresh.split('|')[2]
        r=call('status',token=token);assert r['state']=='previewing'
        drain();ready=call('status',token=token)
        event=view(refresh,actor=9004)
        confirm_cb=next(b for b in callbacks(event['keys']) if b.endswith('|c'))
        assert not any(b.endswith('|c') for b in callbacks(view(refresh,actor=9001)['keys']))
        view(confirm_cb,actor=9001);assert call('status',token=token)==ready
        assert not route(refresh,actor=9002) and not route(confirm_cb,actor=9002)
        assert control(ready,'confirm',actor=9002)['status']=='denied'
        view(confirm_cb,actor=9004);queued=call('status',token=token);assert queued['state']=='queued'
        view(confirm_cb,actor=9004);assert call('status',token=token)==queued
        event=view(refresh,actor=9004)
        pause_cb=next(b for b in callbacks(event['keys']) if b.endswith('|p'))
        event=view(pause_cb,actor=9004);assert call('status',token=token)['state']=='paused_cleanup'
        resume_cb=next(b for b in callbacks(event['keys']) if b.endswith('|r'))
        view(resume_cb,actor=9004);drain()
        assert call('status',token=token)['state']=='done'
        assert refresh in callbacks(view('st|h|0')['keys'])
        # Actual generation-bound field edit. Old/forged updates do not
        # mutate the policy, and a stale concurrent revision cannot overwrite.
        event=view('st|e|a|-',actor=9001,update=2000)
        assert sql('SELECT step FROM users WHERE userid=9001')=='storageInput_a_-'
        assert not route(actor=9001,input='11',update=1999)
        assert call('defaults')==defaults
        event=route(actor=9001,input='invalid',update=2001)
        assert len(event)==1 and sql('SELECT step FROM users WHERE userid=9001')=='storageInput_a_-'
        event=route(actor=9001,input='۱۲',update=2002)
        assert len(event)==1 and call('defaults')['days']['abandoned_checkout']==12
        assert sql('SELECT step FROM users WHERE userid=9001')=='none'
        p=call('defaults')
        event=view('st|e|s|'+p['revision'],update=2003)
        assert sql('SELECT step FROM users WHERE userid=9001').startswith('storageInput_s_')
        changed=call('save',actor=9004,expected=p['revision'],days=p['days'],automatic=p['automatic'])
        assert changed['status']=='saved'
        route(input='111',update=2004)
        assert call('defaults')==changed['policy'] and sql('SELECT step FROM users WHERE userid=9001')=='none'
        p=call('defaults');view('st|t|v|'+p['revision'])
        auto=call('defaults')
        assert auto['automatic']['delivery'] is True
        view('st|t|v|'+p['revision']);assert call('defaults')==auto
        view('st|t|v|'+auto['revision']);assert not call('defaults')['automatic']['delivery']
        p=call('defaults');view('st|e|i|'+p['revision'],update=2005)
        route(input='3600',update=2006);assert call('defaults')['interval_seconds']==3600
        p=call('defaults');view('st|e|v|'+p['revision'],update=2007)
        route(input='/cancel',update=2008)
        assert call('defaults')==p and sql('SELECT step FROM users WHERE userid=9001')=='none'
        view('st|e|a|'+p['revision'],actor=9004,update=2100)
        sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_9004'")
        assert not route(actor=9004,input='91',update=2101) and call('defaults')==p
        sql("UPDATE setting SET value='manager' WHERE type='ADMIN_ROLE_9004'")
        sql("UPDATE users SET step='none',temp=NULL WHERE userid=9004")
        # Reset disposable policy/empty request history for pre-existing
        # coordinator scenarios; no production or real bot mutations.
        sql("DELETE FROM setting WHERE type='STORAGE_RETENTION'; DELETE FROM storage_maintenance")
        assert call('defaults')==defaults
        cases.append('storage_bot_settings_navigation_policy_generation_and_request_controls')

        pay(1);pay(2);pay(3);pay(4,state='pending');pay(5,payid='issued')
        pay(6,ctx=False);pay(7,age=2);pay(8,uid=7000);pay(9,deadline=False)
        sql("INSERT INTO payment_message_refs(pay_row_id,chat_id,message_id,kind,purpose) VALUES (2,1001,1002,'text','selector'),(3,1001,1003,'media','receipt')")
        assert sql("SELECT CONCAT(JSON_VALUE(checkout_draft_context,'$.days'),':',JSON_VALUE(checkout_draft_context,'$.volume')) FROM pays WHERE id=1")=='30:2'
        assert sql("SELECT CONCAT(JSON_VALUE(checkout_draft_context,'$.days'),':',JSON_VALUE(checkout_draft_context,'$.volume')) FROM pays WHERE id=2")=='s:43200:b:536870912'
        protected_exact=sql("SELECT * FROM pays WHERE id IN (3,5) ORDER BY id")
        job(10)
        original_report=call('report',id=10)
        before={t:checksum(t) for t in ['pays','payment_message_refs','wallet_entries','broadcast_ad_entries','send_list','bc_messages']}
        ad=begin('advertising');draft=begin('abandoned_checkout',actor=9004)
        assert control(ad,'confirm')['status']=='stale'
        paused=control(ad,'pause')['request'];assert paused['state']=='paused_preview'
        assert control(ad,'resume')['status']=='stale'
        assert control(paused,'resume')['status']=='previewing'
        # New backdated records after request admission are out of the
        # pinned ID horizon, even if their historical times are old.
        pay(11);job(12)
        before={t:checksum(t) for t in before}
        assert call('slice',batch=1)['status']=='progress'
        assert call('slice',batch=1)['status']=='progress'
        assert int(status(ad)['preview_eligible'])+int(status(ad)['preview_excluded'])==1
        assert int(status(draft)['preview_eligible'])+int(status(draft)['preview_excluded'])==1
        drain(batch=1)
        a=status(ad);d=status(draft)
        assert a['state']==d['state']=='ready',(a,d)
        assert int(a['preview_eligible'])==2 and int(a['preview_excluded'])==1,a
        assert int(d['preview_eligible'])==2 and int(d['preview_excluded'])==5 and int(d['preview_blocked'])==2,d
        assert int(d['preview_payload_bytes'])>8000,d
        assert {t:checksum(t) for t in before}==before
        assert control(d,'confirm',actor=9001)['status']=='denied'
        cases.append('resumable_read_only_preview_pinned_horizon_actor_revision_and_contradictory_refs')

        d=confirm(draft)
        assert control(status(d),'confirm')['status']=='stale'
        # Busy original payment must not advance the cursor or delete.
        r=call('payment_busy',id=1)
        assert r['status']=='deferred',r
        assert int(status(d)['cursor_id'])==0 and checksum('pays')==before['pays']
        d=control(status(d),'pause')['request']
        a=confirm(ad)
        r=call('slice',batch=1);assert r['status']=='progress' and int(status(a)['processed_count'])==1,r
        # Failure *after* the domain DELETE, before its request checkpoint,
        # must roll back both and retain exact prior progress.
        a=status(a);prior=checksum('broadcast_ad_entries');prior_job=checksum('send_list')
        crashed=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,
            json.dumps(dict(op='slice',batch=1,crash=True))],env=env,capture_output=True,text=True,timeout=30)
        assert crashed.returncode==76,(crashed.returncode,crashed.stdout,crashed.stderr)
        assert status(a)==a and checksum('broadcast_ad_entries')==prior and checksum('send_list')==prior_job
        sql("CREATE TRIGGER fixture_storage_fail BEFORE UPDATE ON storage_maintenance FOR EACH ROW SET NEW.state=IF(NEW.category='advertising' AND NEW.processed_count>OLD.processed_count,'fixture_invalid',NEW.state)")
        r=call('slice',batch=1,off=True)
        assert r['status']=='paused_cleanup',r
        failed=status(a)
        assert int(failed['processed_count'])==int(a['processed_count']) and int(failed['error_count'])==1
        assert checksum('broadcast_ad_entries')==prior and checksum('send_list')==prior_job
        assert call('report',id=10)==original_report
        sql('DROP TRIGGER fixture_storage_fail')
        assert control(failed,'resume')['status']=='queued'
        assert control(d,'resume')['status']=='queued'
        # Two separate workers race on the same real DB. One may see busy;
        # the shared lease and per-domain transactions prevent double count.
        with ThreadPoolExecutor(max_workers=2) as pool:
            parallel=list(pool.map(lambda _:call('slice',batch=1),range(2)))
        assert all(r['status'] in ('progress','busy','done','deferred') for r in parallel),parallel
        drain(batch=1)
        a=status(a);d=status(d)
        assert a['state']==d['state']=='done',(a,d)
        assert int(a['processed_count'])==2 and int(d['processed_count'])==2,(a,d)
        assert int(a['excluded_count'])==1 and int(d['excluded_count'])==5 and int(d['blocked_targets'])==2,(a,d)
        assert int(d['payload_bytes'])==int(d['preview_payload_bytes'])
        assert call('report',id=10)==original_report
        assert sql('SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id=10')=='1'
        assert sql('SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id=12')=='3'
        assert sql("SELECT GROUP_CONCAT(id ORDER BY id) FROM pays WHERE JSON_VALUE(checkout_draft_context,'$.retention')='closed_draft'")=='1,2'
        assert checksum('payment_message_refs')==before['payment_message_refs']
        assert checksum('wallet_entries')==before['wallet_entries']
        assert checksum('bc_messages')==before['bc_messages']
        assert sql("SELECT * FROM pays WHERE id IN (3,5) ORDER BY id")==protected_exact
        cases.append('source_real_whole_and_exact_draft_retention_and_protected_originals')
        cases.append('atomic_checkpoint_rollback_busy_payment_parallel_workers_and_exact_reports')

        # Revocation and cancellation leave already committed counts,
        # never run a subsequent destructive chunk.
        r=begin('abandoned_checkout',actor=9004);drain();r=confirm(r)
        sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_9004'")
        assert control(r,'pause',actor=9004)['status']=='denied'
        assert not route('st|r|'+r['token'],actor=9004)
        assert call('slice')['status']=='revoked'
        assert status(r)['state']=='revoked' and int(status(r)['processed_count'])==0
        assert sql("SELECT JSON_VALUE(checkout_draft_context,'$.retention') FROM pays WHERE id=11")=='NULL'
        sql("UPDATE setting SET value='manager' WHERE type='ADMIN_ROLE_9004'")
        r=begin('advertising',actor=9004);drain();r=confirm(r)
        assert control(r,'cancel',actor=9001)['status']=='cancelled'
        assert call('slice')['status']=='idle'
        assert sql('SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id=12')=='3'
        history=call('history',actor=9004,batch=2)
        assert len(history)==2 and all(int(x['id'])<int(history[-1]['id']) for x in call('history',before=int(history[-1]['id']),batch=2))
        cases.append('current_role_revocation_owner_cancel_and_history_keyset')

        # Automatic policy only after explicit save; schedule one current
        # revision per category, and revoke paused/queued old authority.
        auto=dict(defaults['automatic'],advertising=True,abandoned_checkout=True)
        saved=call('save',actor=9004,days=defaults['days'],automatic=auto)
        assert saved['status']=='saved',saved
        p=saved['policy'];assert call('save',days=defaults['days'],automatic=auto)['status']=='stale'
        first=call('schedule')['request'];second=call('schedule')['request']
        assert {first['category'],second['category']}=={'advertising','abandoned_checkout'}
        assert call('schedule')['status']=='not_due'
        paused=control(first,'pause')['request']
        assert paused['state']=='paused_cleanup'
        saved=call('save',expected=p['revision'],days=p['days'],automatic=defaults['automatic'])
        assert saved['status']=='saved' and call('schedule')['status']=='off'
        assert status(first)['state']==status(second)['state']=='revoked'
        assert control(paused,'resume')['status']=='stale'
        assert call('slice')['status']=='idle'
        # A new explicit revision is allowed to run only its configured
        # category. Preserve the previously pinned scope and history.
        saved=call('save',expected=saved['policy']['revision'],days=defaults['days'],
            automatic=dict(defaults['automatic'],advertising=True),interval=86400)
        assert saved['status']=='saved'
        r=call('schedule')['request'];assert r['category']=='advertising'
        assert r['policy_revision']==saved['policy']['revision']
        assert call('schedule')['status']=='not_due'
        drain(batch=1)
        assert status(r)['state']=='done' and int(status(r)['processed_count'])==2
        assert call('schedule')['status']=='not_due'
        assert sql('SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id=12')=='1'
        assert sql("SELECT JSON_VALUE(checkout_draft_context,'$.retention') FROM pays WHERE id=11")=='NULL'
        cases.append('automatic_explicit_opt_in_revision_disable_and_no_duplicate_schedule')

        # Exact original writer bytes, then change only the indicated fact.
        for i,mutation in [(31,"checkout_draft_context=JSON_OBJECT('version',1,'fixture','unknown')"),
                           (32,"provider_snapshot=JSON_OBJECT('provider','pasarguard')"),
                           (33,"checkout_draft_context=JSON_REMOVE(checkout_draft_context,'$.buyer_was_agent')"),
                           (34,"checkout_draft_context=JSON_SET(checkout_draft_context,'$.days',0)")]:
            sql(f"INSERT INTO pays(id,hash_id,user_id,type,plan_id,server_id,price,day,volume,description,provider_snapshot,checkout_draft_context,request_date,state,draft_expires_at,updated_at) SELECT {i},'bad-{i}',user_id,type,plan_id,server_id,price,day,volume,description,provider_snapshot,checkout_draft_context,request_date,state,draft_expires_at,updated_at FROM pays WHERE id=11")
            sql(f"UPDATE pays SET {mutation} WHERE id={i}")
        bad=sql("SELECT * FROM pays WHERE id BETWEEN 31 AND 34 ORDER BY id")
        r=begin('abandoned_checkout');drain();r=status(r)
        assert int(r['preview_eligible'])==1 and int(r['preview_blocked'])==6,r
        r=confirm(r);drain();r=status(r)
        assert int(r['processed_count'])==1 and int(r['blocked_targets'])==6,r
        assert sql("SELECT * FROM pays WHERE id BETWEEN 31 AND 34 ORDER BY id")==bad
        cases.append('source_real_checkout_shape_and_ambiguous_originals_held')


        # Unknown historical configuration is a blocked target, not a
        # blanket deletion or a global pause of valid unrelated jobs.
        job(14);job(15)
        sql("UPDATE send_list SET button_definition='{' WHERE id=14")
        r=begin('advertising');drain(batch=1);r=status(r)
        assert int(r['preview_blocked'])==3 and int(r['preview_excluded'])>=3 and int(r['preview_eligible'])==2,r
        r=confirm(r);drain(batch=1);r=status(r)
        assert r['state']=='done' and int(r['blocked_targets'])==3 and int(r['excluded_count'])>=3 and int(r['processed_count'])==2,r
        assert sql('SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id=14')=='3'
        assert sql('SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id=15')=='1'
        cases.append('malformed_advertising_evidence_blocks_only_its_own_target')

        # Real Wallet ledger, outbox staging and dispatch use the existing
        # source/attempt owner. Only old proven terminal projections qualify.
        # This oracle intentionally follows one recipient's independent
        # lifecycle. Keep staff permissions while opting out of report copies.
        sql("INSERT INTO setting(type,value) VALUES ('ADMIN_NOTIFY_9002','off'),('ADMIN_NOTIFY_9003','off'),('ADMIN_NOTIFY_9004','off')")
        def report(ref,age=True,send=True,**kw):
            result=call('wallet_report',ref=ref,send=send,**kw)
            assert 'error' not in result,result
            ident=result['id']
            if age:
                # Time-only synthetic history; the authenticated source
                # fingerprint and all original financial facts stay exact.
                sql(f"UPDATE payment_followup_intents SET updated_at=updated_at-INTERVAL 120 DAY,created_at=created_at-INTERVAL 120 DAY,dispatched_at=dispatched_at-INTERVAL 120 DAY,acknowledged_at=acknowledged_at-INTERVAL 120 DAY WHERE id={ident}")
                sql(f"UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 120 DAY,finished_at=finished_at-INTERVAL 120 DAY WHERE intent_id={ident}")
            return ident,result
        old,ack=report('retention-old');assert ack['state']=='acknowledged' and ack['wire']==1,ack
        recent,ack=report('retention-recent',age=False);assert ack['state']=='acknowledged'
        broken,ack=report('retention-corrupt');assert ack['state']=='acknowledged'
        sql(f"UPDATE payment_followup_intents SET sealed_payload='corrupt',updated_at=updated_at WHERE id={broken}")
        mismatch,ack=report('retention-bad-ack');assert ack['state']=='acknowledged'
        sql(f"UPDATE payment_followup_attempts SET ack_chat_id=9002 WHERE intent_id={mismatch}")
        uncertain,ack=report('retention-unknown',outcome='unknown');assert ack['state']=='unknown',ack
        pending,ack=report('retention-pending',send=False);assert ack['state']=='pending'
        recovered,ack=report('retention-prior-unknown',age=False,outcome='unknown');assert ack['state']=='unknown'
        assert call('followup_redrive',id=recovered)=={'state':'acknowledged','wire':1}
        sql(f"UPDATE payment_followup_intents SET updated_at=updated_at-INTERVAL 120 DAY,created_at=created_at-INTERVAL 120 DAY,dispatched_at=dispatched_at-INTERVAL 120 DAY,acknowledged_at=acknowledged_at-INTERVAL 120 DAY WHERE id={recovered}")
        sql(f"UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 120 DAY,finished_at=finished_at-INTERVAL 120 DAY WHERE intent_id={recovered}")
        def originals():
            return {t:checksum(t) for t in ['users','wallet_entries','pays','service_operations','payment_delivery_intents','payment_followup_attempts']}
        def followup(ident):
            return sql(f"SELECT * FROM payment_followup_intents WHERE id={ident}")
        protected=[recent,broken,mismatch,uncertain,pending,recovered]
        prior=originals();saved={i:followup(i) for i in [old,*protected]}
        r=begin('delivery',actor=9004)
        pinned=json.loads(r['source_plan'])
        assert [p['source'] for p in pinned]==['terminal-reports-v1','paid-credit-v1','service-delivery-v1','nonpaid-delivery-v1','completed-message-edit-v1','ended-automation-members-v1','discarded-broadcast-draft-v1','terminal-schedule-members-v1','operational-duplicate-v1','service-report-extras-v1']
        assert pinned[0]['ceiling']==pinned[1]['ceiling']==int(r['ceiling_id']) and pinned[2]['ceiling']==pinned[3]['ceiling']==pinned[4]['ceiling']==pinned[5]['ceiling']==0
        assert call('followup_busy',id=old)['status']=='deferred'
        assert int(status(r)['cursor_id'])==0 and originals()==prior
        time.sleep(1.1);drain(batch=1);r=status(r)
        assert r['state']=='ready' and int(r['preview_eligible'])==1 and int(r['preview_blocked'])==3,r
        assert int(r['source_index'])==0 and int(r['cursor_id'])==0 and json.loads(r['source_plan'])==pinned
        assert originals()==prior and all(followup(i)==v for i,v in saved.items())
        # A later backdated intent is beyond this approved request horizon.
        newer,ack=report('retention-newer');assert ack['state']=='acknowledged'
        prior=originals();saved[newer]=followup(newer)
        r=confirm(r)
        killed=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,
            json.dumps(dict(op='slice',batch=1,crash=True))],env=env,capture_output=True,text=True,timeout=30)
        assert killed.returncode==76,(killed.returncode,killed.stdout,killed.stderr)
        assert status(r)==r and followup(old)==saved[old] and originals()==prior
        drain(batch=1);r=status(r)
        assert r['state']=='done' and int(r['processed_count'])==1 and int(r['blocked_targets'])==3,r
        assert int(r['source_index'])==9 and int(r['ceiling_id'])==pinned[9]['ceiling'] and json.loads(r['source_plan'])==pinned
        assert int(r['payload_bytes'])==int(r['preview_payload_bytes'])>0
        compacted=followup(old)
        assert 'achfr1:' in compacted and originals()==prior
        assert all(followup(i)==saved[i] for i in [*protected,newer])
        assert call('followup_replay',id=old)=={'state':'acknowledged','wire':0}
        assert call('followup_replay',id=old,explicit=9001,confirmation='stale')=={'state':'stale','wire':0}
        assert call('followup_replay',id=uncertain)=={'state':'unknown','wire':0}
        # Auto remains off for delivery until explicit opt-in; re-use
        # the existing policy and independent category journal.
        policy=call('defaults')
        assert not policy['automatic']['delivery']
        saved_policy=call('save',expected=policy['revision'],days=policy['days'],
            automatic=dict(defaults['automatic'],delivery=True))
        assert saved_policy['status']=='saved'
        auto_request=call('schedule')['request'];assert auto_request['category']=='delivery'
        drain(batch=1);auto_request=status(auto_request)
        assert auto_request['state']=='done' and int(auto_request['processed_count'])==1,auto_request
        assert followup(old)==compacted and 'achfr1:' in followup(newer)
        assert originals()==prior and all(followup(i)==saved[i] for i in protected)
        cases.append('terminal_wallet_report_retention_keeps_original_ledger_ack_and_unknown')

        # The next source checkpoint is transactional, including cursor
        # reset. Simulate a process exit precisely after its write.
        r=begin('delivery')
        for _ in range(3):
            assert call('slice')['status']=='progress'
        before_phase=status(r)
        assert int(before_phase['source_index'])==0 and int(before_phase['preview_blocked'])==3
        snapshot=originals()
        killed=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,
            json.dumps(dict(op='slice',crash_phase=True))],env=env,capture_output=True,text=True,timeout=30)
        assert killed.returncode==77,(killed.returncode,killed.stdout,killed.stderr)
        assert status(r)==before_phase and originals()==snapshot
        assert call('slice')['status']=='progress'
        phase=status(r)
        assert int(phase['source_index'])==1 and int(phase['cursor_id'])==0
        assert int(phase['preview_blocked'])==3 and phase['source_plan']==before_phase['source_plan']
        paused=control(phase,'pause')['request']
        assert paused['state']=='paused_preview'
        assert control(paused,'resume')['status']=='previewing'
        drain()
        ready=status(r)
        assert ready['state']=='ready' and int(ready['source_index'])==0 and int(ready['cursor_id'])==0
        assert int(ready['preview_blocked'])==3 and originals()==snapshot
        assert control(ready,'cancel')['status']=='cancelled'
        # An obsolete, unsupported source is never replaced with today's
        # roster. It pauses with an actionable reason and remains cancellable.
        invalid=begin('delivery')
        sql(f"UPDATE storage_maintenance SET source_plan=JSON_SET(source_plan,'$[0].source','unrecognized-v9') WHERE id={invalid['id']}")
        assert call('slice')['status']=='paused_preview'
        invalid=status(invalid)
        assert invalid['last_reason']=='source_plan_invalid' and int(invalid['preview_eligible'])==0
        assert originals()==snapshot and control(invalid,'cancel')['status']=='cancelled'
        cases.append('pinned_source_plan_phase_crash_resume_and_unknown_source_preserved')

        # Real definite rejection -> explicit authorized redrive supplies a
        # valid two-attempt baseline. Only one fact is then corrupted, before
        # compaction, in each independent negative case.
        retry_bad=[]
        mutations=[
            "UPDATE payment_followup_attempts SET actor_userid=9002 WHERE intent_id={id} AND attempt_no=1",
            "UPDATE payment_followup_attempts SET claim_state='pending',actor_userid=0 WHERE intent_id={id} AND attempt_no=2",
            "UPDATE payment_followup_attempts SET wire_recipient='9002' WHERE intent_id={id} AND attempt_no=1",
            "UPDATE payment_followup_attempts SET started_at=started_at+INTERVAL 1 DAY,finished_at=finished_at+INTERVAL 1 DAY WHERE intent_id={id} AND attempt_no=1",
            "UPDATE payment_followup_attempts SET telegram_error_code=429,retry_after_seconds=10 WHERE intent_id={id} AND attempt_no=1",
            "UPDATE payment_followup_intents SET acknowledged_at=acknowledged_at-INTERVAL 1 DAY,updated_at=updated_at WHERE id={id}",
        ]
        for n in range(len(mutations)+1):
            ident,ack=report(f'retention-historical-retry-{n}',age=False,outcome='rejected')
            assert ack['state']=='rejected',ack
            assert call('followup_redrive',id=ident)=={'state':'acknowledged','wire':1}
            sql(f"UPDATE payment_followup_intents SET updated_at=updated_at-INTERVAL 120 DAY,created_at=created_at-INTERVAL 120 DAY,dispatched_at=dispatched_at-INTERVAL 120 DAY,acknowledged_at=acknowledged_at-INTERVAL 120 DAY WHERE id={ident}")
            sql(f"UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 120 DAY,finished_at=finished_at-INTERVAL 120 DAY WHERE intent_id={ident}")
            if n==0: retry_good=ident
            else:
                sql(mutations[n-1].format(id=ident))
                retry_bad.append(ident)
        originals_retry=originals()
        bad_retry={i:followup(i) for i in retry_bad}
        r=begin('delivery');drain();r=status(r)
        assert int(r['preview_eligible'])==1 and int(r['preview_blocked'])==3+len(retry_bad),r
        r=confirm(r);drain();r=status(r)
        assert int(r['processed_count'])==1 and int(r['blocked_targets'])==3+len(retry_bad),r
        assert 'achfr1:' in followup(retry_good)
        assert originals()==originals_retry and {i:followup(i) for i in retry_bad}==bad_retry
        assert call('followup_replay',id=retry_good)=={'state':'acknowledged','wire':0}
        cases.append('historical_retry_lineage_rejects_each_contradiction_before_compaction')
        # Actual automatic claim after a proven elapsed Telegram wait.
        # Preserve the same positive writer history for the negative case,
        # corrupting only the original explicit Retry-After value.
        rate_ids=[]
        for label in ('elapsed','early'):
            ident,ack=report('retention-rate-'+label,age=False,outcome='rate')
            assert ack['state']=='pending',ack
            assert call('followup_replay',id=ident)=={'state':'not_due','wire':0}
            sql(f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 20 SECOND,next_attempt_at=NOW(6),updated_at=updated_at WHERE id={ident}; "
                f"UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 20 SECOND,finished_at=finished_at-INTERVAL 20 SECOND WHERE intent_id={ident}")
            assert call('followup_replay',id=ident)=={'state':'acknowledged','wire':1}
            sql(f"UPDATE payment_followup_intents SET updated_at=updated_at-INTERVAL 120 DAY,created_at=created_at-INTERVAL 120 DAY,dispatched_at=dispatched_at-INTERVAL 120 DAY,acknowledged_at=acknowledged_at-INTERVAL 120 DAY WHERE id={ident}; "
                f"UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 120 DAY,finished_at=finished_at-INTERVAL 120 DAY WHERE intent_id={ident}")
            rate_ids.append(ident)
        sql(f"UPDATE payment_followup_attempts SET retry_after_seconds=3600 WHERE intent_id={rate_ids[1]} AND attempt_no=1")
        preserved=followup(rate_ids[1]);prior=originals()
        r=begin('delivery');drain();r=status(r)
        assert int(r['preview_eligible'])==1 and int(r['preview_blocked'])==4+len(retry_bad),r
        r=confirm(r);drain();r=status(r)
        assert int(r['processed_count'])==1 and int(r['blocked_targets'])==4+len(retry_bad),r
        assert followup(rate_ids[1])==preserved and originals()==prior
        assert 'achfr1:' in followup(rate_ids[0]) and call('followup_replay',id=rate_ids[0])=={'state':'acknowledged','wire':0}
        cases.append('historical_explicit_retry_after_accepts_elapsed_and_blocks_early_automatic_claim')



        # Coordinator-specific synthetic journal matrix, separate from the
        # source-real plan preflight/recovery suite. A real process exit
        # after the payload write must roll back together with progress.
        def plan(id,state='cancelled',age=120,bad=False,correction=False):
            key='achbot-plan-' + ('a' if id%2 else 'b')*40
            payload=dict(version=1,provider='pasarguard',lock_key=key,source_order_id=id,
                selected_server_id=2,new_plan_id=7,plan_sha256='a'*64,physical_target_sha256='b'*64,
                pg_identity_sha256='c'*64,old_rows=[dict(id=id,server_id=2,fileid=8)],
                native_target=dict(groups=[1,2]),created_at='2026-01-01T00:00:00+00:00',physical_target_format=2)
            if bad:payload['native_target']['groups']=['invalid']
            if correction:payload['corrects_journal_id']=id-1
            provider='pasarguard_correction' if correction else 'pasarguard'
            body=json.dumps(payload,separators=(',',':'))
            sql(f"INSERT INTO service_plan_changes(id,lock_key,source_order_id,plan_id,server_id,provider,state,intent_json,created_at,updated_at) VALUES ({id},'{key}',{id},7,2,'{provider}','{state}','{body}',NOW()-INTERVAL {age+1} DAY,NOW()-INTERVAL {age} DAY)")
        plan(101);plan(102,bad=True);plan(103,state='dispatching');plan(104,state='committed')
        plan(105,age=1);plan(106,correction=True)
        def planrow(i):return sql(f"SELECT * FROM service_plan_changes WHERE id={i}")
        originals_plan={i:planrow(i) for i in range(101,107)}
        prior=originals()
        r=begin('service',actor=9004)
        assert [p['source'] for p in json.loads(r['source_plan'])]==['cancelled-plan-preparation-v1','obsolete-import-preview-v1']
        assert call('plan_busy',id=101)['status']=='deferred'
        assert int(status(r)['cursor_id'])==0 and originals()==prior
        time.sleep(1.1);drain(batch=1);r=status(r)
        assert r['state']=='ready' and int(r['preview_eligible'])==1 and int(r['preview_blocked'])==1,r
        assert originals_plan=={i:planrow(i) for i in originals_plan}
        plan(107);originals_plan[107]=planrow(107)
        r=confirm(r)
        killed=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,
            json.dumps(dict(op='slice',batch=1,crash=True))],env=env,capture_output=True,text=True,timeout=30)
        assert killed.returncode==76,(killed.returncode,killed.stdout,killed.stderr)
        assert status(r)==r and originals_plan=={i:planrow(i) for i in originals_plan}
        drain(batch=1);r=status(r)
        assert r['state']=='done' and int(r['processed_count'])==1 and int(r['blocked_targets'])==1,r
        assert int(r['payload_bytes'])==int(r['preview_payload_bytes'])>0
        assert 'cancelled_preparation' in planrow(101)
        assert all(planrow(i)==originals_plan[i] for i in range(102,108))
        assert originals()==prior
        # Current service policy is supported but automatic remains OFF
        # until the settings owner expressly selects that category.
        p=call('defaults')
        assert not p['automatic']['service']
        saved=call('save',expected=p['revision'],days=p['days'],automatic=dict(defaults['automatic'],service=True))
        assert saved['status']=='saved'
        auto=call('schedule')['request'];assert auto['category']=='service'
        drain(batch=1);auto=status(auto)
        assert auto['state']=='done' and int(auto['processed_count'])==1 and int(auto['blocked_targets'])==1,auto
        assert 'cancelled_preparation' in planrow(107) and all(planrow(i)==originals_plan[i] for i in range(102,107))
        assert originals()==prior and call('schedule')['status']=='not_due'
        cases.append('cancelled_plan_preparation_busy_atomic_crash_horizon_and_explicit_automatic')
        for i,mutation in [(108,"JSON_REMOVE(intent_json,'$.physical_target_format')"),(109,"JSON_SET(intent_json,'$.physical_target_format',3)"),
                           (110,"JSON_SET(intent_json,'$.unrecognized_original',1)"),(111,"JSON_SET(intent_json,'$.old_rows[0].server_id',3)")]:
            plan(i)
            sql(f"UPDATE service_plan_changes SET intent_json={mutation},updated_at=updated_at WHERE id={i}")
        bad_plans={i:planrow(i) for i in range(108,112)}
        r=begin('service');drain(batch=3);r=status(r)
        assert int(r['preview_blocked'])==5 and int(r['preview_excluded'])>=5 and int(r['preview_eligible'])==0,r
        r=confirm(r);drain(batch=3);r=status(r)
        assert int(r['blocked_targets'])==5 and int(r['excluded_count'])>=5 and int(r['processed_count'])==0,r
        assert bad_plans=={i:planrow(i) for i in bad_plans}
        cases.append('unrecognized_native_preparation_format_preserves_original_fields')


        # The real worker mutation and checkpoint must commit together for
        # disposable credentials as well as for the prior compact sources.
        sql("INSERT INTO add_link(id,remark,token,added_by,created_at) VALUES (501,'obsolete','fixture-old-cache',1001,NOW()-INTERVAL 120 DAY)")
        sql("UPDATE users SET temp=NULL WHERE userid=1001")
        prior=originals();cache=checksum('add_link')
        r=begin('service',actor=9004);drain(batch=1)
        r=status(r);assert int(r['preview_eligible'])==1,r
        assert checksum('add_link')==cache
        r=confirm(r)
        for _ in range(10):
            r=status(r)
            if int(r['source_index'])==1:break
            call('slice')
        else:raise AssertionError('import cache phase missing')
        killed=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,
            json.dumps(dict(op='slice',batch=1,crash=True))],env=env,capture_output=True,text=True,timeout=30)
        assert killed.returncode==76,(killed.returncode,killed.stdout,killed.stderr)
        assert status(r)==r and checksum('add_link')==cache and originals()==prior
        drain(batch=1);r=status(r)
        assert r['state']=='done' and int(r['processed_count'])==1 and int(r['payload_bytes'])==len('obsoletefixture-old-cache'),r
        assert sql('SELECT COUNT(*) FROM add_link')=='0' and originals()==prior
        cases.append('obsolete_import_preview_cache_atomic_delete_and_checkpoint_crash')


        isolation=call('isolation',other=OTHER)
        assert isolation['same']['status']=='busy' and isolation['other']['status']=='previewing',isolation
        assert sql("SELECT COUNT(*) FROM storage_maintenance",OTHER)=='1'
        assert sql("SELECT COUNT(*) FROM setting WHERE type='STORAGE_RETENTION'",OTHER)=='0'
        assert call('schedule',db=OTHER)['status']=='off'
        assert call('status',db=OTHER,token=a['token']) is None
        cases.append('same_database_lease_cross_database_independence')
        # Use the same production coordinator, callback owners and child
        # journal as all prior manual/automatic requests.
        p=call('defaults')
        p=call('save',expected=p['revision'],days=p['days'],automatic=defaults['automatic'])['policy']
        assert p['history']=={'mode':'off','days':90}
        sql("UPDATE setting SET value=JSON_REMOVE(value,'$.history') WHERE type='STORAGE_RETENTION'")
        assert call('defaults')['history']=={'mode':'off','days':90} and call('schedule')['status']=='off'
        event=view('st|policy')
        assert 'st|m|off|'+p['revision'] in callbacks(event['keys'])
        assert not route('st|m|smart|'+p['revision'],actor=9002)
        prompt=view('st|m|deep|'+p['revision'])
        confirm_deep=next(x for x in callbacks(prompt['keys']) if '|confirmdeep|' in x)
        assert call('defaults')['history']['mode']=='off'
        # An intervening age change invalidates the original confirmation.
        view('st|e|b|'+p['revision'],update=3001)
        route(input='۱۲۰',update=3002)
        p=call('defaults')
        assert p['history']=={'mode':'off','days':120}
        view(confirm_deep);assert call('defaults')==p
        view('st|m|smart|'+p['revision']);p=call('defaults')
        assert p['history']=={'mode':'smart','days':120}
        p=call('save',expected=p['revision'],days=p['days'],automatic=p['automatic'])['policy']
        assert p['history']=={'mode':'smart','days':120}
        assert call('save',expected=p['revision'],days=p['days'],automatic=p['automatic'],history={'mode':'bad','days':90})['error']=='storage_history_policy_values'
        cases.append('history_policy_default_off_legacy_independent_age_deep_confirmation')
        def history_job(id,terminal=3,age=150,observed=None):
            when=f'NOW()-INTERVAL {age} DAY'
            anchor='NULL' if observed is None else f'NOW()-INTERVAL {observed} DAY'
            sql(f"INSERT INTO send_list(id,type,state,title,created_at,updated_at,history_observed_at,audience_snapshot,audience_frozen_at,confirmed_by) VALUES ({id},'text',{terminal},'Retention fixture',NOW()-INTERVAL 200 DAY,{when},{anchor},'{{}}',UTC_TIMESTAMP(6)-INTERVAL 200 DAY,9001)")
            for uid,pin,uncertain in ((1001,0,0),(9001,1,0),(9002,0,1)):
                sql(f"INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid,delivery_state,attempted_at,resolved_at) SELECT {id},id,userid,'acknowledged',UTC_TIMESTAMP(6)-INTERVAL 160 DAY,UTC_TIMESTAMP(6)-INTERVAL 160 DAY FROM users WHERE userid={uid}")
                sql(f"INSERT INTO bc_messages(broadcast_id,userid,message_id,pinned,pin_uncertain,sent_at) VALUES ({id},{uid},{uid+100},{pin},{uncertain},NOW()-INTERVAL 160 DAY)")
        # Keep other already-tested fixtures outside this policy horizon.
        sql("UPDATE send_list SET updated_at=NOW()")
        history_job(1001)
        history_job(1002,age=1)
        history_job(1003)
        sql("INSERT INTO bc_jobs(broadcast_id,action,state,created_at,updated_at) VALUES (1003,'unpin',3,NOW()-INTERVAL 1 DAY,NOW())")
        history_job(1004,terminal=4)
        history_job(1005,terminal=4,observed=1)
        history_job(1006,terminal=4,observed=150)
        history_job(1007)
        sql("UPDATE broadcast_recipients SET resolved_at=UTC_TIMESTAMP(6) WHERE broadcast_id=1007 AND userid=1001")
        history_job(1008)
        manual=call('history_preview',id=1008,mode=1)
        assert call('history_confirm',id=1008,mode=1,token=manual['token'])['status']=='queued'
        report=call('history_outcomes',id=1001)
        a=call('schedule')['request']
        assert a['category']=='broadcast_history' and int(a['retention_days'])==120,a
        assert call('schedule')['status']=='not_due'
        history_job(1009)
        # Disconnection after DELETE but before parent checkpoint rolls
        # back both journal and mutation, including sealed summary.
        old=status(a)
        child_count=sql('SELECT COUNT(*) FROM broadcast_history_cleanup')
        killed=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,
            json.dumps(dict(op='slice',batch=1,crash=True))],env=env,capture_output=True,text=True,timeout=30)
        assert killed.returncode==76,(killed.returncode,killed.stdout,killed.stderr)
        assert status(a)==old and sql('SELECT COUNT(*) FROM broadcast_history_cleanup')==child_count
        assert sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id=1001')=='3'
        assert call('slice')['status']=='progress'
        assert sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id=1001')=='2'
        assert call('history_slice') is True
        assert sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id=1001')=='2'
        a=status(a);assert int(a['processed_count'])==1
        assert control(a,'pause')['status']=='paused_cleanup'
        assert sql("SELECT COUNT(*) FROM broadcast_history_cleanup WHERE broadcast_id=1001 AND state='queued'")=='0'
        assert control(status(a),'resume')['status']=='queued'
        drain(batch=1)
        assert status(a)['state']=='done'
        assert sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id IN (1001,1006)')=='0'
        assert sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id IN (1001,1006)')=='6'
        assert sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id IN (1002,1003,1004,1005,1007,1009)')=='18'
        assert call('history_outcomes',id=1001)==report
        assert sql("SELECT state FROM broadcast_history_cleanup WHERE broadcast_id=1008 AND storage_request_id IS NULL")=='queued'
        cases.append('automatic_smart_terminal_activity_horizon_atomic_checkpoint_pause_resume_manual_independence')
        p=call('defaults')
        prompt=view('st|m|deep|'+p['revision'])
        view(next(x for x in callbacks(prompt['keys']) if '|confirmdeep|' in x))
        p=call('defaults');assert p['history']['mode']=='deep'
        a=call('schedule')['request']
        assert call('slice')['status']=='progress'
        # The explicit OFF change supersedes any queued automatic child,
        # not the independently confirmed manual journal.
        view('st|m|off|'+p['revision'])
        assert status(a)['state']=='revoked'
        assert sql("SELECT COUNT(*) FROM broadcast_history_cleanup WHERE storage_request_id IS NOT NULL AND state='queued'")=='0'
        assert sql("SELECT state FROM broadcast_history_cleanup WHERE broadcast_id=1008 AND storage_request_id IS NULL")=='queued'
        assert call('schedule')['status']=='off'
        p=call('defaults');prompt=view('st|m|deep|'+p['revision'])
        view(next(x for x in callbacks(prompt['keys']) if '|confirmdeep|' in x))
        a=call('schedule')['request'];drain(batch=1)
        assert status(a)['state']=='done'
        assert sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id IN (1001,1006,1009) AND pinned=0 AND pin_uncertain=0')=='0'
        assert sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id IN (1001,1006,1009)')=='6'
        assert call('history_outcomes',id=1001)==report
        assert sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id=1008')=='3'
        cases.append('automatic_deep_explicit_revoke_and_retained_pin_uncertain_reports')


    proof=dict(status='PASS',complete=True,cases=len(cases),scenarios=cases,external_requests=0,production_mutations=0)
    if args.report:args.report.write_text(json.dumps(proof)+'\n')
    print(json.dumps(proof))

if __name__=='__main__':main()
