#!/usr/bin/env python3
"""Campaign stages share the native draft, automation and recipient owners.
All DB effects are on private socket-only synthetic fixtures; no transport."""
from rich_presentation_fixture import promotion_section_group
from catalog_fixture import message
import argparse
import json
import subprocess
import tempfile
from pathlib import Path
import database_fixture as owned

ROOT=owned.ROOT
DB=owned.NAMES[1]
DRIVER=r'''<?php
declare(strict_types=1);
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');$db->query("SET time_zone='+00:00'");
require_once $root.'/src/Broadcast/CampaignStages.php';
require_once $root.'/messages/loader.php';
require_once $root.'/src/Broadcast/HistoryCleanup.php';
require_once $root.'/src/Storage/Maintenance.php';
$s=json_decode($argv[4],true,512,JSON_THROW_ON_ERROR);
if (($s['zone']??null)==='non_utc') $db->query("SET time_zone='+05:30'");
$now=$s['now']??1700000000;$actor=$s['actor']??9001;$id=$s['id']??null;
function tx(mysqli $db,callable $f): mixed {
    $db->begin_transaction();
    try {$r=$f();$db->commit();return $r;} catch(Throwable $e) {$db->rollback();throw $e;}
}
try {
    $out=match($s['op']) {
        'migration'=>(function() use($db,$root,$s) {
            $m=require $root.'/update/migration.php';$before=$m['inspect']($db);
            if (!empty($s['apply'])) {$m['apply']($db);return [$before,$m['inspect']($db),$m['rollbackCompatible']($db)];}
            return $before;
        })(),
        'new'=>achbotPromotionAdminDraft(null,'campaign',$now),
        'stage'=>achbotCampaignStageNew($s['reminder']??false,$s['previous']??null),
        'edit'=>(function() use($db,$id,$now) {
            $d=achbotPromotionAdminDraft(achbotPromotionAdminRule($db,$id,'campaign'),'campaign',$now,true);
            $d['stages']=achbotCampaignStageDrafts($db,$id);return $d;
        })(),
        'copy'=>achbotCampaignCopyDraft($db,achbotPromotionAdminRule($db,$id,'campaign'),$now),
        'copy_selected'=>achbotCampaignStageCopy(achbotCampaignStageDrafts($db,$id),$s['selected']),
        'save'=>tx($db,function() use($db,$actor,$s) {
            achbotPromotionDraftWriteLocked($db,$actor,9001,$s['key'],$s['expected']??null,$s['revision'],$s['draft']);return true;
        }),
        'preview'=>achbotPromotionDraftPreview($db,$actor,9001,$s['key'],$s['action'],$now),
        'apply'=>tx($db,fn()=>achbotPromotionDraftApplyLocked($db,$actor,9001,$s['key'],$s['action'],$s['token'],$now)),
        'slice'=>achbotAutomationSlice($db,9001,$now),
        'probe'=>tx($db,fn()=>achbotAudienceRichFactRead($db,$s['node'],$now,$s['uids'],$s['locked']??true)),
        'cleanup_dependencies'=>achbotCampaignStageCleanupDependencies($db,$s['jobs']),
        'group_dependencies'=>achbotPromotionSegmentDependencies($db,$id,$now),
        'cleanup_preview'=>achbotBroadcastCleanupPreview($db,$actor,9001,$s['mode'],'j'.$id),
        'cleanup_confirm'=>achbotBroadcastCleanupConfirm($db,$actor,9001,$s['mode'],'j'.$id,$s['token']),
        'cleanup_slice'=>achbotBroadcastCleanupSlice($db,9001,100),
        'storage_begin'=>achbotStorageBeginPreview($db,$actor,9001,'advertising'),
        'storage_slice'=>achbotStorageSlice($db,9001,100),
        'storage_request'=>achbotStorageRequest($db,$s['token']),
        'storage_dependencies'=>achbotStorageAdvertisingCleanupDependencies($db,achbotStorageRequest($db,$s['token'])),
        'storage_confirm'=>achbotStorageControl($db,$actor,9001,$s['token'],$s['version'],'confirm'),
        'cancel'=>tx($db,fn()=>achbotBroadcastCancelLocked($db,$actor,9001,$id)),
        'resolve_ack'=>(function() use($db,$id,$s) {
            $r=achbotProviderRow($db,'SELECT user_row_id FROM broadcast_recipients WHERE broadcast_id=? AND userid=?','ii',[$id,$s['uid']]);
            achbotBroadcastResolveRecipient($db,$id,(int)$r['user_row_id'],$s['uid'],'acknowledged',null,987654,0,$s['ad_token']??null,$s['ack_at']??null);return true;
        })(),
        'review'=>achbotAutomationReviewFacts($db,$actor,9001,$id,$now,false),
        'reapprove'=>tx($db,function() use($db,$actor,$id,$now,$s) {
            achbotAutomationReapproveLocked($db,$actor,9001,$id,$s['token'],$now);return true;
        }),
        'stage_state'=>tx($db,function() use($db,$actor,$id,$now,$s) {
            $r=achbotProviderRow($db,'SELECT revision FROM broadcast_automations WHERE id=?','i',[$id]);
            achbotAutomationStateLocked($db,$actor,9001,$id,$r['revision'],$s['action'],$now);return true;
        }),
        'state'=>tx($db,function() use($db,$actor,$id,$now,$s) {
            $r=achbotPromotionAdminRule($db,$id,'campaign');
            $token=$s['action']==='enable'?achbotPromotionAdminPreview($db,$r,$now)['token']:substr(achbotPromotionRuleRevision($r),0,24);
            achbotPromotionAdminStateLocked($db,$actor,9001,$id,$s['action'],$token,$now);return true;
        }),
        default=>throw new InvalidArgumentException('fixture_op'),
    };
} catch(Throwable $e) {$out=['error'=>$e->getMessage(),'class'=>get_class($e)];}
echo json_encode($out,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
'''

def verify_campaign_stages():
    cases=[];t=1700000000;sequence=0
    def fixture(w,env):
        driver=w/'campaign-stage.php';driver.write_text(DRIVER)
        def call(op,**kw):
            r=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**kw))],env=env,text=True,capture_output=True,timeout=35)
            assert r.returncode==0 and not r.stderr.strip(),(op,r.stdout,r.stderr)
            return json.loads(r.stdout)
        return call
    # Actual release predecessor, with a populated unrelated automation.
    with tempfile.TemporaryDirectory(prefix='campaign-stage-schema-') as tmp:
        old=Path(tmp)/'prior.sql'
        old.write_bytes(subprocess.check_output(['git','show','v0.18.3:database/current-schema.sql'],cwd=ROOT))
        with owned.owned_database(old,databases=(DB,),seed_sql=owned.seed_at_revision('v0.18.3')) as (w,env):
            sql=lambda q:owned.sql_command(w,env,"SET time_zone='+00:00';"+q,DB).strip()
            call=fixture(w,env)
            actor=sql('SELECT id FROM users WHERE userid=9001')
            sql(f"""INSERT INTO send_list(type,state,title,text,text_html) VALUES ('text',5,'Unrelated fixture','fixture','fixture');
                INSERT INTO broadcast_automations(template_job_id,actor,actor_row_id,revision,approval_token,mode,start_at,period_seconds,grace_seconds,cooldown_seconds,next_due)
                VALUES (1,9001,{actor},REPEAT('a',32),REPEAT('b',24),'schedule',{t},0,300,0,{t})""")
            before=sql('CHECKSUM TABLE send_list,discounts,users,wallet_entries,service_operations')
            pay_columns=owned.surviving_table_columns(w,env,DB,'pays',set())
            old_pays=owned.table_value_projection(w,env,DB,'pays',pay_columns)
            original=sql('SELECT * FROM broadcast_automations')
            assert call('migration')=='before'
            assert call('migration',apply=True)==['before','after',False]
            assert sql('SELECT * FROM broadcast_automations')==original+'\tNULL\tNULL\tNULL'
            assert sql('CHECKSUM TABLE send_list,discounts,users,wallet_entries,service_operations')==before
            assert owned.table_value_projection(w,env,DB,'pays',pay_columns)==old_pays
            migrated=owned.normalized_create_table(sql('SHOW CREATE TABLE broadcast_automations').split('\t',1)[1])
    cases.append('campaign_stage_adjacent_migration_preserves_independent_originals')
    with owned.owned_database(databases=(DB,)) as (w,env):
        sql=lambda q:owned.sql_command(w,env,"SET time_zone='+00:00';"+q,DB).strip()
        call=fixture(w,env)
        assert call('migration')=='after'
        assert owned.normalized_create_table(sql('SHOW CREATE TABLE broadcast_automations').split('\t',1)[1])==migrated
        sql("UPDATE users SET marketing_consent=0,marketing_revision=1,marketing_changed_at=UTC_TIMESTAMP(6),step='none'")
        sql("UPDATE users SET marketing_consent=1 WHERE userid=1001")
        sql("INSERT INTO users(userid,name,username,wallet,date,first_start,step,marketing_consent,marketing_revision,marketing_changed_at) VALUES "+','.join(f"({u},'Fixture','fixture',0,'1700000000','sent','none',{1 if u!=1007 else 0},1,UTC_TIMESTAMP(6))" for u in range(1002,1008)))
        def stage(title,anchor='start',value=0,grace=300,previous=None):
            s=call('stage',reminder=previous is not None,previous=previous)
            assert 'error' not in s,s
            s['message'].update(title=title,content=dict(type='text',text=title,text_html=title,chat_id=None,message_id=None,file_id=None,copy_origin=None))
            s['timing']=dict(anchor=anchor,value=value,grace_seconds=grace)
            return s
        def save(d):
            nonlocal sequence
            sequence+=1;key=f'{sequence:032x}';rev=f'{sequence+1000:032x}'
            assert call('save',draft=d,key=key,revision=rev) is True
            return key
        def preview(key,action='activate',now=t):
            return call('preview',key=key,action=action,now=now)
        def apply(key,f,action='activate',now=t):
            assert f.get('token'),f
            return call('apply',key=key,token=f['token'],action=action,now=now)
        def rule(c,s):
            return int(sql(f"SELECT id FROM broadcast_automations WHERE campaign_id={c} AND campaign_stage_key='{s['key']}'"))
        def occurrence(r):
            raw=sql(f'SELECT id FROM send_list WHERE automation_id={r}')
            return int(raw) if raw else None
        def recipients(j):
            return sql(f'SELECT userid FROM broadcast_recipients WHERE broadcast_id={j} ORDER BY userid').splitlines()
        def state(r):
            return sql(f"SELECT CONCAT_WS(':',state,COALESCE(reason,'-'),COALESCE(next_due,0),skipped_occurrences) FROM broadcast_automations WHERE id={r}")
        def campaign(stages,title='Campaign fixture',start=t+60,end=t+240):
            d=call('new');d.update(title=title,type='percent',amount=10,start=start,end=end,remaining=8,stages=stages)
            return d
        first=stage('Initial')
        reminder=stage('Reminder',value=120,previous=first['key'])
        after=stage('After expiry',anchor='end',value=60)
        d=campaign([first,reminder,after])
        before=sql('CHECKSUM TABLE discounts,send_list,broadcast_automations,broadcast_recipients')
        key=save(d)
        f=preview(key)
        assert f.get('token') and len(f['stage_plan']['items'])==3 and f['stage_plan']['items'][first['key']]['count']==6,f
        assert f['stage_plan']['items'][reminder['key']]['count'] is None
        assert sql('CHECKSUM TABLE discounts,send_list,broadcast_automations,broadcast_recipients')==before
        assert 'error' in call('apply',key=key,action='activate',token=f['token'],actor=1001,now=t)
        # A failed stage insertion must roll back the entire campaign and its templates.
        sql("CREATE TRIGGER fixture_stage_failure BEFORE INSERT ON broadcast_automations FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture rollback'")
        try:
            assert 'error' in apply(key,f)
            assert sql('CHECKSUM TABLE discounts,send_list,broadcast_automations,broadcast_recipients')==before
        finally:sql('DROP TRIGGER fixture_stage_failure')
        c=apply(key,f)
        assert isinstance(c,int),c
        assert apply(key,f)==c
        a,b,z=[rule(c,s) for s in (first,reminder,after)]
        assert sql('SELECT COUNT(*) FROM send_list WHERE state=5')=='3'
        assert sql('SELECT COUNT(*) FROM broadcast_recipients')=='0'
        assert call('slice',now=t+59) is False
        assert call('slice',now=t+60) is True
        j=occurrence(a);assert recipients(j)==[str(u) for u in range(1001,1007)]
        assert call('slice',now=t+60) is False
        cases.append('campaign_stage_atomic_draft_confirm_replay_and_native_queue')
        assert call('slice',now=t+180) is True
        assert occurrence(b) is None and state(b)==f'active:stage_waiting_prerequisite:{t+240}:0'
        # Real journal shapes: held is not use; restored is still historical consumption.
        sql(f"""UPDATE broadcast_recipients SET delivery_state='acknowledged',attempted_at=FROM_UNIXTIME({t+80}),resolved_at=FROM_UNIXTIME({t+80}) WHERE broadcast_id={j} AND userid IN (1001,1002,1005,1006);
            UPDATE broadcast_recipients SET delivery_state='unknown',attempted_at=FROM_UNIXTIME({t+80}),resolved_at=FROM_UNIXTIME({t+80}) WHERE broadcast_id={j} AND userid=1003;
            UPDATE broadcast_recipients SET delivery_state='rejected',attempted_at=FROM_UNIXTIME({t+80}),resolved_at=FROM_UNIXTIME({t+80}),error_code=403 WHERE broadcast_id={j} AND userid=1004;
            UPDATE send_list SET state=3 WHERE id={j}""")
        payload='{"request":{"order_id":0,"server_id":2,"plan_id":11,"quantity":1,"kind":"BUY","price":0},"target":{"provider":"fixture","physical":"original-buy"}}'
        sql(f"""INSERT INTO service_operations(command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,stage,reserved_count,created_at,updated_at,successful_at_us)
            SELECT 'checkout',CONCAT('fixture-',userid),id,userid,'BUY','{payload}',SHA2('{payload}',256),0,
                IF(userid=1006,'funded','completed'),1,FROM_UNIXTIME({t+80}),FROM_UNIXTIME({t+100}),IF(userid=1006,NULL,{(t+100)*1000000})
            FROM users WHERE userid IN (1002,1005,1006);
            INSERT INTO discount_redemptions(discount_id,service_operation_id,userid,state,held_at,consumed_at,restored_at,terminal_reason)
            SELECT {c},id,userid,CASE userid WHEN 1002 THEN 'consumed' WHEN 1005 THEN 'restored' ELSE 'held' END,
                created_at,IF(userid=1006,NULL,created_at),IF(userid=1005,updated_at,NULL),IF(userid=1005,'fixture',NULL)
            FROM service_operations WHERE command_ref LIKE 'fixture-%'""")
        deps=call('cleanup_dependencies',jobs=[j]);assert len(deps)==1 and deps[0]['occurrences']==[j],deps
        assert call('slice',now=t+240) is True
        k=occurrence(b);assert recipients(k)==['1001','1006']
        snap=json.loads(sql(f'SELECT audience_snapshot FROM send_list WHERE id={k}'))
        assert snap['resolved_occurrences']=={first['key']:j}
        assert snap['observations']==dict(matched=2,excluded=3,unknown=1),snap
        assert sql(f'SELECT occurrence_at FROM send_list WHERE id={k}')==str(t+180)
        assert call('slice',now=t+241) is False
        assert call('cleanup_dependencies',jobs=[j])==[]
        assert call('state',id=c,action='pause',now=t+250) is True
        assert call('slice',now=t+300) is False
        assert call('state',id=c,action='enable',now=t+300) is True
        assert call('stage_state',id=z,action='pause',now=t+300) is True
        assert call('slice',now=t+300) is False
        assert call('stage_state',id=z,action='resume',now=t+300) is True
        assert call('slice',now=t+300) is True and occurrence(z)
        cases.append('campaign_stage_actual_ack_nonredemption_hold_restore_unknown_grace_post_end')
        # Copy remaps stage references even when the originals were admitted.
        copied=call('copy',id=c,now=t+301)
        assert copied['id'] is None and len(copied['stages'])==3
        new_first,new_reminder=copied['stages'][:2]
        assert new_first['key']!=first['key'] and new_reminder['revision'] is None
        assert new_reminder['conditions']['conditions'][0]['stage']==new_first['key']
        selected=call('copy_selected',id=c,selected=[reminder['key']])
        incomplete=campaign(selected,title='Unresolved copy')
        p=preview(save(incomplete))
        assert p.get('error')=='campaign_stage_dependency_unresolved',p
        cases.append('campaign_stage_copy_remaps_and_omitted_dependency_unresolved')
        # Explicit manual pause blocks only future admissions, and an
        # unresolved prerequisite never replays after its approved grace.
        t2=t+1000
        start=stage('Waiting initial',anchor='absolute',value=t2)
        late=stage('Expired reminder',anchor='absolute',value=t2+10,grace=20,previous=start['key'])
        future=stage('Future',anchor='end',value=30)
        d=campaign([start,late,future],title='Lifecycle fixture',start=t2,end=t2+100)
        key=save(d);c2=apply(key,preview(key,now=t2-60),now=t2-60)
        assert isinstance(c2,int),c2
        ar,br,zr=[rule(c2,s) for s in (start,late,future)]
        assert call('state',id=c2,action='pause',now=t2-10) is True
        assert call('slice',now=t2) is False
        assert call('state',id=c2,action='enable',now=t2) is True
        assert call('slice',now=t2) is True
        assert call('slice',now=t2+10) is True and occurrence(br) is None
        assert call('slice',now=t2+30) is True and state(br)=='finished:stage_prerequisite_unavailable:0:1'
        oj=occurrence(ar)
        sql(f"UPDATE send_list SET state=4 WHERE id={oj}")
        assert call('slice',now=t2+31) is False and occurrence(br) is None
        assert call('state',id=c2,action='end',now=t2+40) is True
        assert state(zr)=='ended:campaign_ended:0:0'
        assert call('slice',now=t2+130) is False
        cases.append('campaign_stage_parent_pause_resume_end_and_no_late_replay')
        # Save unresolved anchor, with no guessed date and no template.
        missing=stage('Missing end',anchor='end',value=0)
        d=campaign([missing],title='No end',start=t2+200,end=None)
        assert preview(save(d),now=t2).get('error')=='campaign_stage_anchor_missing'
        cases.append('campaign_stage_missing_end_is_draft_only')
        # The event anchor is actual ACK, not the first scheduled slot,
        # request time, payment time or latest date of a copied stage.
        t3=t2+1000
        # Extra isolated users are only opted into this fixture's cohort.
        extra=list(range(1010,1024))
        sql("INSERT INTO users(userid,name,username,wallet,date,first_start,step,marketing_consent,marketing_revision,marketing_changed_at) VALUES "+
            ','.join(f"({u},'Completion fixture','fixture',0,'1700000000','sent','none',1,1,UTC_TIMESTAMP(6))" for u in extra))
        initial=stage('Completion initial')
        follow=stage('Completion condition',value=60)
        follow['conditions']={'kind':'all','conditions':[
            {'kind':'stage_ack','stage':initial['key']},
            {'kind':'stage_no_success','stage':initial['key'],'metrics':['renew','buy']},
            {'kind':'campaign_eligible'}]}
        follow['message']['group']='all'
        d=campaign([initial,follow],title='Completion fixture',start=t3,end=t3+600)
        d['limit']=1
        key=save(d);c3=apply(key,preview(key,now=t3-30),now=t3-30)
        assert isinstance(c3,int),c3
        ir,fr=[rule(c3,s) for s in (initial,follow)]
        assert call('slice',now=t3) is True
        j3=occurrence(ir)
        sql(f"""UPDATE broadcast_recipients SET delivery_state='acknowledged',attempted_at=FROM_UNIXTIME({t3+10}),resolved_at=FROM_UNIXTIME({t3+10}) WHERE broadcast_id={j3} AND userid<>1003;
            UPDATE broadcast_recipients SET delivery_state='unknown',attempted_at=FROM_UNIXTIME({t3+10}),resolved_at=FROM_UNIXTIME({t3+10}) WHERE broadcast_id={j3} AND userid=1003;
            UPDATE send_list SET state=3 WHERE id={j3}""")
        ack=t3+10
        def original(uid,*,kind='RENEW',command='checkout',stage='completed',created=None,updated=None,
                     success=None,price=0,quantity=1,resolution=None,cancelled=0,invalid=False):
            created=ack-40 if created is None else created
            updated=ack+20 if updated is None else updated
            request=dict(order_id=0 if kind=='BUY' else 1,server_id=2,plan_id=11,quantity=quantity,kind=kind,price=price)
            payload=json.dumps(dict(request=request,target=dict(provider='fixture',physical=f'original-{uid}-{kind}')),separators=(',',':'))
            digest="REPEAT('0',64)" if invalid else f"SHA2('{payload}',256)"
            if command=='checkout':
                ptype={'BUY':'BUY_SUB','RENEW':'RENEW_ACCOUNT','ADD_VOLUME':'INCREASE_VOLUME_7','ADD_TIME':'INCREASE_DAY_7'}[kind]
                ref=int(sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('completion-{uid}-{kind}',{uid},'{ptype}',{price},{created},'paid_with_wallet'); SELECT LAST_INSERT_ID()"))
            else:ref=f'completion-auto-{uid}'
            oid=int(sql(f"""INSERT INTO service_operations(command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at)
                SELECT '{command}','{ref}',id,userid,'{kind}','{payload}',{digest},{price},'awaiting_funds',FROM_UNIXTIME({created}),FROM_UNIXTIME({updated})
                FROM users WHERE userid={uid}; SELECT LAST_INSERT_ID()"""))
            funded=stage not in ('awaiting_funds','cancelled') or resolution is not None
            debit='NULL';refund='NULL'
            if price and funded:
                debit=sql(f"""INSERT INTO wallet_entries(source_kind,source_ref,leg,user_row_id,userid,delta_toman,balance_before,balance_after,actor_userid,created_at)
                    SELECT 'service_debit','{oid}',0,id,userid,-{price},{price},0,userid,FROM_UNIXTIME({created}) FROM users WHERE userid={uid}; SELECT LAST_INSERT_ID()""")
            if resolution=='refunded' and price:
                amount=price if kind!='BUY' else price-price//quantity*(quantity-cancelled)-min(quantity-cancelled,price%quantity)
                refund=sql(f"""INSERT INTO wallet_entries(source_kind,source_ref,leg,user_row_id,userid,delta_toman,balance_before,balance_after,actor_userid,created_at)
                    SELECT 'service_refund','{oid}',0,id,userid,{amount},0,{amount},9001,FROM_UNIXTIME({updated}) FROM users WHERE userid={uid}; SELECT LAST_INSERT_ID()""")
            terminal=(f",resolution_kind='{resolution}',resolved_by=9001,resolved_at=FROM_UNIXTIME({updated}),cancelled_count={cancelled},refund_entry_id={refund}" if resolution else '')
            sql(f"UPDATE service_operations SET stage='{stage}',reserved_count={quantity if funded and kind=='BUY' else 0},debit_entry_id={debit},successful_at_us={success if success is not None else 'NULL'}{terminal} WHERE id={oid}")
            if command=='checkout':
                paystate='expired' if stage=='cancelled' else ('pending' if stage=='awaiting_funds' else 'paid_with_wallet')
                sql(f"UPDATE pays SET checkout_operation_id={oid},state='{paystate}' WHERE id={ref}")
            return oid
        # Verified exact completion overrides mutable last-write time.
        original(1001,success=(ack-1)*1000000+900000,updated=ack+30)
        original(1002,command='automatic_renewal',success=(ack+1)*1000000)
        original(1004,stage='dispatching')
        original(1005,success=ack*1000000+999999)
        sql(f"INSERT INTO discount_redemptions(discount_id,service_operation_id,userid,state,held_at) SELECT {c3},id,userid,'held',FROM_UNIXTIME({t3+15}) FROM service_operations WHERE command_ref='fixture-1006'")
        # Verified historical originals: only strict temporal bounds,
        # never infer exact success from the mutable updated_at.
        original(1010,created=ack+1,updated=ack+20)
        original(1011,created=ack-40,updated=ack-1)
        original(1012,created=ack-40,updated=ack+20)
        sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state,updated_at) VALUES ('completion-legacy-unbound',1013,'RENEW_ACCOUNT',100,{ack+1},'paid_with_wallet',FROM_UNIXTIME({ack+20}))")
        original(1014,kind='BUY',price=100,quantity=2,resolution='refunded',cancelled=1,created=ack+1)
        original(1015,price=100,stage='cancelled',resolution='refunded',cancelled=1,created=ack+1)
        original(1016,stage='cancelled',created=ack+1)
        original(1017,stage='awaiting_funds',created=ack+1)
        original(1018,success=(ack+1)*1000000,invalid=True)
        paid_original=original(1019,success=(ack+1)*1000000,price=100)
        original(1020,kind='ADD_VOLUME',success=(ack+1)*1000000)
        original(1021,success=(ack+1000)*1000000)
        original(1022,stage='cancelled',resolution='closed',price=100,created=ack+1)
        # A proved post-ACK success defeats an unknown competing original.
        original(1023,success=(ack+2)*1000000)
        sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('completion-legacy-unknown-also',1023,'RENEW_ACCOUNT',100,{ack+1},'paid')")
        uids=list(range(1001,1007))+extra
        expected={'1001':True,'1002':False,'1003':None,'1004':None,'1005':None,'1006':None,
                  '1010':False,'1011':True,'1012':None,'1013':None,'1014':True,'1015':True,
                  '1016':True,'1017':True,'1018':None,'1019':False,'1020':True,'1021':None,
                  '1022':True,'1023':False}
        node={'kind':'campaign_no_success_after_ack','broadcast':j3,'metrics':['renew','buy']}
        deps=call('cleanup_dependencies',jobs=[j3]);assert len(deps)==1 and deps[0]['id']==fr and deps[0]['occurrences']==[j3],deps
        before=sql('CHECKSUM TABLE service_operations,pays,wallet_entries,discount_redemptions')
        assert call('probe',node=node,uids=uids,now=t3+60)==expected
        assert call('probe',node=node,uids=uids,now=t3+60,locked=False)==expected
        assert call('probe',node=dict(node,metrics=['volume']),uids=[1020,1014],now=t3+60)=={'1020':False,'1014':True}
        assert sql('CHECKSUM TABLE service_operations,pays,wallet_entries,discount_redemptions')==before
        # Invalid journal binding and owner identity are also unknown,
        # never a verified success even with a valid quote and exact clock.
        sql(f"UPDATE wallet_entries SET source_kind='fixture_invalid_debit' WHERE source_kind='service_debit' AND source_ref='{paid_original}'")
        assert call('probe',node=node,uids=[1019],now=t3+60)=={'1019':None}
        sql(f"UPDATE wallet_entries SET source_kind='service_debit' WHERE source_kind='fixture_invalid_debit' AND source_ref='{paid_original}'")
        owner=sql("SELECT id FROM users WHERE userid=1019")
        other=sql("SELECT id FROM users WHERE userid=1010")
        sql(f"UPDATE service_operations SET user_row_id={other} WHERE id={paid_original}")
        assert call('probe',node=node,uids=[1019],now=t3+60)=={'1019':None}
        sql(f"UPDATE service_operations SET user_row_id={owner} WHERE id={paid_original}")
        # Even an old paid-looking invoice whose request and update precede
        # the ACK has no verified full-success instant or terminal bound.
        sql(f"UPDATE pays SET request_date={ack-40},updated_at=FROM_UNIXTIME({ack-1}) WHERE hash_id='completion-legacy-unbound'")
        assert call('probe',node=node,uids=[1013],now=t3+60)=={'1013':None}
        sql(f"UPDATE pays SET request_date={ack+1},updated_at=FROM_UNIXTIME({ack+20}) WHERE hash_id='completion-legacy-unbound'")
        assert sql('CHECKSUM TABLE service_operations,pays,wallet_entries,discount_redemptions')==before
        assert call('slice',now=t3+60) is True
        j4=occurrence(fr)
        assert j4 and recipients(j4)==[u for u,f in expected.items() if f is True],recipients(j4) if j4 else state(fr)
        observed=json.loads(sql(f'SELECT audience_snapshot FROM send_list WHERE id={j4}'))
        # The 1006 unresolved BUY is also capacity-excluded; known false
        # dominates the unknown condition. Unknown ACK stays unknown.
        assert observed['observations']==dict(matched=8,excluded=5,unknown=7),observed
        assert observed['resolved_occurrences']=={initial['key']:j3}
        assert sql(f'SELECT occurrence_at FROM send_list WHERE id={j4}')==str(t3+60)
        assert call('slice',now=t3+61) is False
        # DATETIME operation admission/last-write fields follow the DB
        # session clock; ACK and successful_at_us remain original UTC.
        sql("UPDATE service_operations SET created_at=DATE_ADD(created_at,INTERVAL 330 MINUTE),updated_at=DATE_ADD(updated_at,INTERVAL 330 MINUTE)")
        assert call('probe',node=node,uids=uids,now=t3+60,zone='non_utc')==expected
        assert call('probe',node=node,uids=uids,now=t3+60,zone='non_utc',locked=False)==expected
        sql("UPDATE service_operations SET created_at=DATE_SUB(created_at,INTERVAL 330 MINUTE),updated_at=DATE_SUB(updated_at,INTERVAL 330 MINUTE)")
        sql("UPDATE users SET marketing_consent=0 WHERE userid BETWEEN 1010 AND 1023")
        cases.append('campaign_stage_verified_original_success_ack_bounds_and_unknown_recipient_counts')
        copied=call('copy',id=c3,now=t3+61)
        assert copied['stages'][1]['conditions']['conditions'][1]['stage']==copied['stages'][0]['key']
        cases.append('campaign_stage_completion_since_actual_ack_and_current_capacity')
        # Cancellation does not settle an in-flight recipient. Use the native
        # cancellation and resolution owners; only the actual ACK can qualify.
        t4=t3+1000
        initial=stage('Cancelled in flight')
        follow=stage('Wait for actual result',value=10,previous=initial['key'])
        removed=stage('Removed future stage',value=300)
        d=campaign([initial,follow,removed],title='Cancellation and removal fixture',start=t4,end=t4+600)
        key=save(d);c4=apply(key,preview(key,now=t4-30),now=t4-30)
        assert isinstance(c4,int),c4
        ir,fr,rr=[rule(c4,x) for x in (initial,follow,removed)]
        assert call('stage_state',id=ir,action='pause',now=t4-20) is True
        review=call('review',id=ir,now=t4-19)
        assert len(review['campaign_stages'])==3,review
        assert call('stage_state',id=fr,action='pause',now=t4-18) is True
        assert call('reapprove',id=ir,token=review['token'],now=t4-17).get('error')=='automation_preview_stale'
        review=call('review',id=ir,now=t4-16)
        assert call('reapprove',id=ir,token=review['token'],now=t4-15) is True
        assert call('stage_state',id=fr,action='resume',now=t4-14) is True
        edited=call('edit',id=c4,now=t4-13)
        edited['stages']=[x for x in edited['stages'] if x['key']!=removed['key']]
        key=save(edited);assert apply(key,preview(key,'apply',t4-12),'apply',t4-12)==c4
        assert state(rr)=='ended:stage_removed:0:0',state(rr)
        assert call('stage_state',id=rr,action='archive',now=t4-11) is True
        assert state(rr)=='archived:stage_removed:0:0',state(rr)
        assert len(call('copy',id=c4,now=t4-10)['stages'])==2
        assert call('slice',now=t4) is True
        j=occurrence(ir)
        sql(f"UPDATE broadcast_recipients SET delivery_state='sending',attempted_at=FROM_UNIXTIME({t4}) WHERE broadcast_id={j} AND userid=1001")
        assert call('cancel',id=j,now=t4+1) is True
        assert call('slice',now=t4+10) is True
        assert occurrence(fr) is None and state(fr)==f'active:stage_waiting_prerequisite:{t4+70}:0'
        assert call('resolve_ack',id=j,uid=1001) is True
        assert call('slice',now=t4+70) is True
        assert recipients(occurrence(fr))==['1001']
        cases.append('campaign_stage_cancel_in_flight_actual_ack_review_and_archived_removal')
        # A supported cleanup can remove evidence; stage admission must use
        # what is retained, not fabricate delivery or silently retain history.
        t5=t4+1000
        initial=stage('History source')
        smart=stage('Smart retained evidence',value=60,previous=initial['key'])
        deep=stage('Deep unknown evidence',value=120,previous=initial['key'])
        d=campaign([initial,smart,deep],title='Retention fixture',start=t5,end=t5+600)
        key=save(d);c5=apply(key,preview(key,now=t5-30),now=t5-30)
        assert isinstance(c5,int),c5
        ir,sr,dr=[rule(c5,x) for x in (initial,smart,deep)]
        assert call('slice',now=t5) is True
        j=occurrence(ir)
        sql(f"""UPDATE broadcast_recipients SET delivery_state='skipped',attempted_at=FROM_UNIXTIME({t5}),resolved_at=FROM_UNIXTIME({t5}) WHERE broadcast_id={j} AND userid<>1001;
            UPDATE broadcast_recipients SET delivery_state='sending',attempted_at=FROM_UNIXTIME({t5}) WHERE broadcast_id={j} AND userid=1001;
            UPDATE send_list SET state=2 WHERE id={j}""")
        assert call('resolve_ack',id=j,uid=1001) is True
        sql(f"UPDATE send_list SET state=3 WHERE id={j}")
        deps=call('cleanup_dependencies',jobs=[j]);assert {x['id'] for x in deps}=={sr,dr},deps
        for mode,due,target,expected in [(1,t5+60,sr,['1001']),(2,t5+120,dr,[])]:
            p=call('cleanup_preview',id=j,mode=mode)
            assert p and p['jobs'],p
            assert call('cleanup_confirm',id=j,mode=mode,token=p['token'])['status']=='queued'
            for i in range(10):
                if not call('cleanup_slice'):break
            assert sql(f"SELECT state FROM broadcast_history_cleanup WHERE broadcast_id={j} ORDER BY id DESC LIMIT 1")=='done'
            assert call('slice',now=due) is True
            occ=occurrence(target);assert recipients(occ)==expected
            snap=json.loads(sql(f'SELECT audience_snapshot FROM send_list WHERE id={occ}'))
            assert snap['observations']['unknown']==(5 if mode==1 else 6),snap
        # Advertising retention is a second authorized way to remove the
        # last positive identity after Deep cleanup. The manual preview
        # must expose the affected future stage, without a new deletion gate.
        t6=t5+1000
        initial=stage('Tracked history source')
        initial['message'].update(tracking=60,attribution=60,buttons=[[{'kind':'buy','text':'Buy'}]])
        follow=stage('Tracked retained then unknown',value=300,previous=initial['key'])
        key=save(campaign([initial,follow],title='Advertising retention fixture',start=t6,end=t6+600))
        c6=apply(key,preview(key,now=t6-30),now=t6-30)
        ir,fr=[rule(c6,x) for x in (initial,follow)]
        assert call('slice',now=t6) is True
        j=occurrence(ir)
        sql(f"UPDATE broadcast_recipients SET delivery_state='skipped',attempted_at=FROM_UNIXTIME({t6}),resolved_at=FROM_UNIXTIME({t6}) WHERE broadcast_id={j} AND userid<>1001; UPDATE broadcast_recipients SET delivery_state='sending',attempted_at=FROM_UNIXTIME({t6}) WHERE broadcast_id={j} AND userid=1001; UPDATE send_list SET state=2 WHERE id={j}")
        assert call('resolve_ack',id=j,uid=1001,ad_token='a'*32,ack_at=t6) is True
        sql(f"UPDATE send_list SET state=3 WHERE id={j}")
        p=call('cleanup_preview',id=j,mode=2)
        assert p and p['jobs'],p
        assert call('cleanup_confirm',id=j,mode=2,token=p['token'])['status']=='queued'
        for i in range(10):
            if not call('cleanup_slice'):break
        assert sql(f"SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id={j}")=='0'
        assert sql(f"SELECT COUNT(*) FROM bc_messages WHERE broadcast_id={j}")=='0'
        node={'kind':'broadcast_delivery','broadcasts':[j],'operator':'at_least','value':1}
        assert call('probe',node=node,uids=[1001],now=t6+100)=={'1001':True}
        r=call('storage_begin')['request'];token=r['token']
        assert call('storage_dependencies',token=token)==[]
        for i in range(100):
            r=call('storage_request',token=token)
            if r['state']=='ready':break
            result=call('storage_slice');assert 'error' not in result,result
        assert r['state']=='ready',r
        assert call('storage_dependencies',token=token)==[{'id':fr,'title':'Tracked retained then unknown','occurrences':[j]}]
        assert call('storage_confirm',token=token,version=int(r['control_version']))['status']=='queued'
        for i in range(100):
            r=call('storage_request',token=token)
            if r['state']=='done':break
            result=call('storage_slice');assert 'error' not in result,result
        assert r['state']=='done' and r['processed_count']==1,r
        assert sql(f"SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id={j}")=='0'
        assert call('probe',node=node,uids=[1001],now=t6+200)=={'1001':None}
        assert call('slice',now=t6+300) is True
        assert recipients(occurrence(fr))==[]
        cases.append('campaign_stage_smart_deep_cleanup_retained_ack_and_unknown')

        # Reviewed edits of an unadmitted waiting stage must reconcile
        # the poll coordinate without altering the one-shot slot.
        for index,(original_grace,new_grace,change_condition,pause,expire) in enumerate([
                (300,20,False,False,False),(20,300,False,True,False),
                (300,300,True,False,False),(300,5,False,False,True)]):
            base=t6+1000+index*1000
            initial=stage('Grace source')
            follow=stage('Edited wait',value=10,grace=original_grace,previous=initial['key'])
            key=save(campaign([initial,follow],title='Grace edit fixture',start=base,end=base+600))
            cid=apply(key,preview(key,now=base-30),now=base-30)
            ir,fr=[rule(cid,x) for x in (initial,follow)]
            assert call('slice',now=base) is True
            j=occurrence(ir)
            assert call('slice',now=base+10) is True
            old_next=min(base+10+original_grace,base+70)
            assert state(fr)==f'active:stage_waiting_prerequisite:{old_next}:0'
            if pause: assert call('stage_state',id=fr,action='pause',now=base+11) is True
            edited=call('edit',id=cid,now=base+16)
            edited['stages'][1]['timing']['grace_seconds']=new_grace
            if change_condition: edited['stages'][1]['conditions']=None
            key=save(edited);assert apply(key,preview(key,'apply',base+16),'apply',base+16)==cid
            next_due=min(base+16,base+10+new_grace)
            assert state(fr)==f"{'paused' if pause else 'active'}:-:{next_due}:0",state(fr)
            if pause:
                assert call('slice',now=base+16) is False
                assert call('stage_state',id=fr,action='resume',now=base+17) is True
            if expire:
                assert call('slice',now=base+16) is True
                assert state(fr)=='finished:stage_grace_expired:0:1' and occurrence(fr) is None
            elif change_condition:
                assert call('slice',now=base+16) is True and occurrence(fr)
                assert recipients(occurrence(fr))==[str(u) for u in range(1001,1007)]
            else:
                now=base+17 if pause else base+16
                assert call('slice',now=now) is True and occurrence(fr) is None
                expected=min(base+10+new_grace,now+60)
                assert state(fr)==f'active:stage_waiting_prerequisite:{expected}:0',state(fr)
                sql(f"UPDATE broadcast_recipients SET delivery_state='acknowledged',attempted_at=FROM_UNIXTIME({now}),resolved_at=FROM_UNIXTIME({now}) WHERE broadcast_id={j}; UPDATE send_list SET state=3 WHERE id={j}")
                assert call('slice',now=expected) is True and occurrence(fr)
            if not expire:
                assert sql(f'SELECT occurrence_at FROM send_list WHERE automation_id={fr}')==str(base+10)
            assert call('slice',now=base+400) is False
            assert sql(f'SELECT COUNT(*) FROM send_list WHERE automation_id={fr}')==('0' if expire else '1')
        cases.append('campaign_stage_waiting_edit_reconciles_grace_conditions_and_pause')

        # One named graph can be referenced via the parent audience,
        # explicit stage audience, stage conditions and eligibility.
        base=t6+6000
        leaf=int(sql("INSERT INTO customer_segments(title,definition,revision) VALUES ('Leaf fixture','{\"kind\":\"everyone\"}',REPEAT('a',32)); SELECT LAST_INSERT_ID()"))
        ref={'kind':'segment_ref','segments':[leaf]}
        encoded=json.dumps(ref,separators=(',',':'))
        root=int(sql(f"INSERT INTO customer_segments(title,definition,revision) VALUES ('Root fixture','{encoded}',REPEAT('b',32)); SELECT LAST_INSERT_ID()"))
        initial=stage('Historical inherited')
        inherited=stage('Future inherited',anchor='end',value=50)
        named=stage('Future named',anchor='end',value=60);named['message']['group']=f'seg_{root}'
        conditional=stage('Future conditional',anchor='end',value=70);conditional['message']['group']='all';conditional['conditions']=ref
        eligibility=stage('Future eligible',anchor='end',value=80);eligibility['message']['group']='all';eligibility['conditions']={'kind':'campaign_eligible'}
        unrelated=stage('Unrelated',anchor='end',value=90);unrelated['message']['group']='all'
        d=campaign([initial,inherited,named,conditional,eligibility,unrelated],title='Group graph fixture',start=base,end=base+100)
        d['config']['segments']=[root]
        key=save(d);cid=apply(key,preview(key,now=base-30),now=base-30)
        assert isinstance(cid,int),cid
        ir,hr,nr,cr,er,ur=[rule(cid,x) for x in (initial,inherited,named,conditional,eligibility,unrelated)]
        assert call('slice',now=base) is True
        j=occurrence(ir)
        assert j
        # Private draft with repeated nested references is counted once;
        # none of its actor/title/content is exposed.
        pstage=stage('Private stage title');pstage['message']['group']=f'seg_{root}';pstage['conditions']=ref
        saved=campaign([pstage],title='Private draft title',start=base+200,end=base+500)
        before_private=call('group_dependencies',id=leaf,now=base+101)['private_drafts']
        save(saved)
        history=sql(f'SELECT audience_snapshot FROM send_list WHERE id={j}')
        deps=call('group_dependencies',id=leaf,now=base+101)
        assert deps['private_drafts']==before_private+1,deps
        assert 'Private stage title' not in json.dumps(deps) and 'Private draft title' not in json.dumps(deps)
        linked={x['id']:x for x in deps['references'] if x.get('campaign_id')==cid}
        assert set(linked)=={ir,hr,nr,cr,er},linked
        assert not linked[ir]['future'] and all(linked[x]['future'] for x in (hr,nr,cr,er))
        assert len([x for x in deps['references'] if x['kind']=='segment' and x['id']==root])==1
        direct=call('group_dependencies',id=root,now=base+101)
        assert {x['id'] for x in direct['references'] if x.get('campaign_id')==cid}=={ir,hr,nr,er}
        # Change the current transitive edge; the approved snapshot still
        # identifies captured leaf dependencies and remains immutable.
        sql(f"UPDATE customer_segments SET definition='{{\"kind\":\"everyone\"}}',revision=REPEAT('c',32) WHERE id={root}")
        after=call('group_dependencies',id=leaf,now=base+101)
        assert {x['id'] for x in after['references'] if x.get('campaign_id')==cid}==set(linked),after
        assert sql(f'SELECT audience_snapshot FROM send_list WHERE id={j}')==history

        # Existing route and dependency-origin return. No live transport.
        import itertools
        from customer_route_driver import write_route_driver
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}'),('PAYMENT_KEYS','{}') ON DUPLICATE KEY UPDATE value=VALUES(value)")
        route_driver=w/'stage-regression-routes.php';write_route_driver(route_driver)
        route_updates=itertools.count(990000)
        def route(callback):
            r=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(route_driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op='broadcast',actor=9001,update_id=next(route_updates),callback=callback))],env=env,text=True,capture_output=True,timeout=25)
            assert r.returncode==0,(callback,r.stdout,r.stderr)
            return json.loads(r.stdout)
        def buttons(r):
            return [b['callback_data'] for ev in r['events'] if ev[0] in ('send','edit') and ev[2]
                for row in json.loads(ev[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        r=route(f'promoDep_{leaf}_0')
        target=f'promoDO_{leaf}_0_automation_{nr}'
        assert target in buttons(r),r
        r=route(target)
        back=next(b for b in buttons(r) if b.startswith('promoDepReturn_'))
        assert target in buttons(route(back))
        assert sql(f'SELECT audience_snapshot FROM send_list WHERE id={j}')==history
        cases.append('campaign_stage_group_dependencies_transitive_private_history_and_native_navigation')

        # Actual admitted occurrence and native outcome projection through
        # timeline route; synthetic recipient transitions are fixture-only.
        def timeline():
            r=route(f'promoStageTimeline_{cid}_0')
            return json.dumps(r,ensure_ascii=False)
        assert 'پذیرش انجام شد؛ در صف ارسال' in timeline()
        sql(f'UPDATE send_list SET state=2 WHERE id={j}')
        assert 'تحویل در حال انجام' in timeline()
        sql(f"UPDATE broadcast_recipients SET delivery_state='acknowledged',attempted_at=UTC_TIMESTAMP(6),resolved_at=UTC_TIMESTAMP(6) WHERE broadcast_id={j}; UPDATE send_list SET state=3 WHERE id={j}")
        assert 'تحویل کامل (تأیید تلگرام)' in timeline()
        sql(f"UPDATE broadcast_recipients SET delivery_state='unknown' WHERE broadcast_id={j} AND userid=1001; UPDATE broadcast_recipients SET delivery_state='rejected',error_code=403 WHERE broadcast_id={j} AND userid=1002")
        rendered=timeline();assert 'تحویل ناقص' in rendered and 'نتیجه تحویل نامعلوم' in rendered,rendered
        sql(f"UPDATE broadcast_recipients SET delivery_state='unknown',error_code=NULL WHERE broadcast_id={j}")
        rendered=timeline();assert 'نتیجه تحویل نامعلوم' in rendered and 'تحویل کامل' not in rendered
        sql(f"UPDATE broadcast_recipients SET delivery_state='skipped' WHERE broadcast_id={j}")
        assert 'بدون تحویل تأییدشده' in timeline()
        sql(f"UPDATE broadcast_recipients SET delivery_state='sending',resolved_at=NULL WHERE broadcast_id={j} AND userid=1001; UPDATE send_list SET state=2 WHERE id={j}")
        assert call('cancel',id=j,now=base+10) is True
        rendered=timeline();assert 'تحویل در حال انجام' in rendered,rendered
        assert call('resolve_ack',id=j,uid=1001) is True
        sql(f'UPDATE send_list SET state=3 WHERE id={j}')
        rendered=timeline();assert 'تحویل ناقص' in rendered,rendered
        p=call('cleanup_preview',id=j,mode=2)
        assert p and p['jobs'],p
        assert call('cleanup_confirm',id=j,mode=2,token=p['token'])['status']=='queued'
        for i in range(10):
            if not call('cleanup_slice'):break
        assert sql(f'SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id={j}')=='0'
        assert 'تحویل ناقص' in timeline()
        cases.append('campaign_stage_timeline_native_delivery_outcomes_and_compacted_history')

    cases.extend(verify_campaign_stage_routes())
    return cases

def verify_campaign_stage_routes():
    import itertools
    from customer_route_driver import write_route_driver
    with owned.owned_database(databases=(DB,)) as (w,env):
        def sql(q): return owned.sql_command(w,env,q,DB).strip()
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}'),('PAYMENT_KEYS','{}') ON DUPLICATE KEY UPDATE value=VALUES(value)")
        driver=w/'campaign-stage-routes.php'
        write_route_driver(driver)
        updates=itertools.count(980000)
        def run(**kw):
            p=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op='broadcast',actor=9001,update_id=next(updates),**kw))],env=env,capture_output=True,text=True,timeout=25)
            assert p.returncode==0,(kw,p.stdout[-3000:],p.stderr[-3000:])
            return json.loads(p.stdout)
        def actions(r):
            return {b['callback_data'].split('_',2)[2]:b['callback_data'] for ev in r['events'] if ev[0] in ('send','edit') and ev[2]
                for row in json.loads(ev[2]).get('inline_keyboard',[]) for b in row if b.get('callback_data','').startswith(('promoSC_','promoSG_','broadcastW_'))}
        def tap(r,*aa):
            for a in aa:
                group=promotion_section_group(a)
                if a not in actions(r) and group in actions(r):
                    r=run(callback=actions(r)[group])
                assert a in actions(r),(a,actions(r),r)
                r=run(callback=actions(r)[a])
            return r
        def state(): return json.loads(sql('SELECT temp FROM users WHERE userid=9001'))
        def business(): return sql('CHECKSUM TABLE discounts,send_list,broadcast_automations,broadcast_recipients,customer_segments,promotion_admin_drafts')
        original=business()
        r=run(callback='promoEdit_campaign_0');r=run(text='Route campaign fixture')
        r=tap(r,'section_benefits','field_money','choose_percent');r=run(text='10');r=tap(r,'home')
        r=tap(r,'section_schedule','field_end','choose_hours');r=run(text='72');r=tap(r,'home')
        r=tap(r,'section_stages','stage_add','title');r=run(text='Initial fixture')
        r=tap(r,'content','content_input');r=run(text='Initial message');r=tap(r,'back','save')
        assert len(state()['draft'].get('stages',[]))==1,(state(),r)
        r=tap(r,'stage_reminder','stage_reminder_0','title');r=run(text='Reminder fixture')
        r=tap(r,'content','content_input');r=run(text='Reminder message')
        r=tap(r,'back','stage_schedule','stage_anchor_start','stage_offset_after','stage_unit_hour')
        r=run(text='24');r=tap(r,'stage_grace','stage_unit_hour');r=run(text='2')
        window=message('payment.campaigns.stage_admission_window')+': '+message('payment.promotions.duration_hours',value=2)
        assert window in json.dumps(r,ensure_ascii=False),r
        r=tap(r,'back','stage_conditions','conditions','add','stage_no_success','stage_ack_0','stage_metric_buy','stage_metrics_confirm','add','campaign_eligible','back','stage_conditions_apply')
        assert state()['campaign_stage']['timing']['value']==86400,state()
        r=tap(r,'save','stage_open_0')
        assert 'تأثیر تغییر محتوا' in json.dumps(r,ensure_ascii=False),r
        r=tap(r,'stage_edit')
        assert 'تأثیر تغییر محتوا' in json.dumps(r,ensure_ascii=False),r
        r=tap(r,'back','stage_back','stage_back')
        assert business()==original
        stages=state()['draft']['stages'];assert len(stages)==2 and stages[1]['conditions']['conditions'][0]['stage']==stages[0]['key']
        assert stages[1]['conditions']['conditions'][2]['metrics']==['renew','volume','time']
        assert stages[1]['conditions']['conditions'][3]=={'kind':'campaign_eligible'}
        preview=actions(r)['preview']
        failed=run(callback=preview,content_result={'ok':False})
        assert 'confirm' not in actions(failed) and business()==original,failed
        r=run(callback=preview)
        assert window in json.dumps(r,ensure_ascii=False),r
        assert len([ev for ev in r['events'] if ev[0]=='transport'])==2,r
        assert 'confirm' in actions(r),r
        assert business()==original
        r=tap(r,'confirm')
        assert sql("SELECT COUNT(*) FROM discounts WHERE title='Route campaign fixture'")=='1',r
        assert sql('SELECT COUNT(*) FROM broadcast_automations WHERE campaign_id IS NOT NULL')=='2'
        assert sql('SELECT COUNT(*) FROM send_list WHERE state=5')=='2'
        assert sql('SELECT COUNT(*) FROM broadcast_recipients')=='0'
        assert sql('SELECT COUNT(*) FROM customer_segments')=='0'
        c=int(sql("SELECT id FROM discounts WHERE title='Route campaign fixture'"))
        before=business()
        r=run(callback=f'promoStageTimeline_{c}_0')
        assert sum(1 for ev in r['events'] if ev[0] in ('send','edit') and ev[2]
            for row in json.loads(ev[2]).get('inline_keyboard',[]) for b in row
            if b.get('callback_data','').startswith('broadcastAutoRule_'))==2,r
        assert business()==before
        # Enter the existing stage editor from the actual rule detail after
        # natural commercial expiry. The direct stage edit must not reopen,
        # mutate or reactivate the financial offer.
        sql(f'UPDATE discounts SET starts_at=UNIX_TIMESTAMP()-172800,ends_at=UNIX_TIMESTAMP()-86400 WHERE id={c}')
        r=run(callback=f'promoStageTimeline_{c}_0')
        rule_id=int(sql(f'SELECT id FROM broadcast_automations WHERE campaign_id={c} AND campaign_stage_position=1'))
        r=run(callback=f'broadcastAutoRule_{rule_id}')
        edit=next(b['callback_data'] for ev in r['events'] if ev[0] in ('send','edit') and ev[2]
            for row in json.loads(ev[2]).get('inline_keyboard',[]) for b in row
            if b.get('callback_data','').startswith('promoStageEdit_'))
        offer=sql('CHECKSUM TABLE discounts')
        r=run(callback=edit)
        assert state()['draft']['stage_only'] is True,state()
        r=tap(r,'stage_edit','stage_schedule','stage_anchor_end','stage_offset_after','stage_unit_day')
        r=run(text='2');r=tap(r,'back','save','stage_back')
        assert 'section_benefits' not in actions(r),r
        r=tap(r,'preview')
        assert 'confirm' in actions(r),r
        r=tap(r,'confirm')
        assert sql('CHECKSUM TABLE discounts')==offer
        assert sql(f'SELECT start_at FROM broadcast_automations WHERE id={rule_id}')==sql(f'SELECT ends_at+172800 FROM discounts WHERE id={c}')
        assert sql('SELECT COUNT(*) FROM broadcast_recipients')=='0'
        before=business()
        r=run(callback=f'promoView_campaign_{c}')
        def copy_callback(r):
            return next(b['callback_data'] for ev in r['events'] if ev[0] in ('send','edit') and ev[2]
                for row in json.loads(ev[2]).get('inline_keyboard',[]) for b in row
                if b.get('callback_data','').startswith('promoCopy_campaign_'))
        stale=copy_callback(r)
        # A revised stage invalidates the source's old copy button even if
        # the commercial rule's revision itself has not changed.
        sql(f"UPDATE broadcast_automations SET revision=REPEAT('a',32) WHERE campaign_id={c} AND campaign_stage_position=0")
        before=business()
        rejected=run(callback=stale)
        assert 'stage_copy_confirm' not in actions(rejected),rejected
        r=run(callback=f'promoView_campaign_{c}')
        r=run(callback=copy_callback(r))
        copy=state()['draft']['stages']
        assert len(copy)==2 and copy[0]['key']!=stages[0]['key'] and copy[1]['key']!=stages[1]['key']
        assert copy[1]['conditions']['conditions'][0]['stage']==copy[0]['key']
        assert state()['guide']['selected']==[s['key'] for s in copy]
        r=tap(r,'stage_copy_toggle_0','stage_copy_confirm')
        d=state()['draft'];assert d['copy_stage_selection']=={'included':1,'omitted':1}
        assert d['stages']==[copy[1]]
        rejected=tap(r,'preview')
        assert 'confirm' not in actions(rejected),rejected
        assert business()==before
    return ['campaign_stage_native_composer_condition_tree_private_preview_and_atomic_confirm','campaign_stage_copy_selection_review_and_stale_source']

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run-disposable',action='store_true',required=True);p.parse_args()
    cases=verify_campaign_stages();print(json.dumps(dict(status='PASS',complete=True,cases=len(cases),scenarios=cases)))
