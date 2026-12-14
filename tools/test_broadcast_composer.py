#!/usr/bin/env python3
"""Actual composer routes with disposable database and existing recording transport."""
import argparse
import json
import subprocess
from pathlib import Path
import database_fixture as owned
from customer_route_driver import ROOT, DB, write_route_driver


def verify_cutover(w,env,db,restore):
    from broadcast_252_schema_plan import statements
    sql=lambda q,db=db:owned.sql_command(w,env,q,db).strip()
    user=int(sql('SELECT id FROM users WHERE userid=1001'))
    actor=int(sql('SELECT id FROM users WHERE userid=9001'))
    sql("""INSERT INTO send_list(id,type,state,title,draft_revision,discarded_not_after) VALUES
        (101,'text',0,'Old incomplete',NULL,NULL),(102,'draft',4,NULL,REPEAT('a',32),UTC_TIMESTAMP(6)),
        (103,'text',4,'Historical unknown',NULL,NULL),(104,'text',1,'Admitted',NULL,NULL),
        (105,'text',5,'Rule template',REPEAT('b',32),NULL)""")
    # Pin a real previously approved maintenance request before the cutover.
    # Its discarded-draft target will cease to exist; its source must remain
    # recognized and its original horizon must not be reinterpreted.
    sql("UPDATE send_list SET created_at='2020-01-01 00:00:00',discarded_not_after='2020-02-01 00:00:00',text='Legacy payload' WHERE id=102")
    def maintenance(name,action):
        code=r'''
        mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
        require $argv[1].'/src/Storage/Maintenance.php';
        $db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
        $db->set_charset('utf8mb4');
        if ($argv[4]==='approve') {
            $r=achbotStorageBeginPreview($db,9001,9001,'delivery');
            if ($r['status']!=='previewing') throw new RuntimeException('fixture_preview');
            $token=$r['request']['token'];
            for ($i=0;$i<100;$i++) {
                $r=achbotStorageSlice($db,9001,1);
                if ($r['status']==='ready') break;
                if ($r['status']!=='progress') throw new RuntimeException('fixture_preview:'.$r['status']);
            }
            $row=achbotStorageRequest($db,$token);
            if ($row['state']!=='ready' || (int)$row['preview_eligible']!==1)
                throw new RuntimeException('fixture_ready:'.json_encode($row));
            $r=achbotStorageControl($db,9001,9001,$token,(int)$row['control_version'],'confirm');
            if ($r['status']!=='queued') throw new RuntimeException('fixture_confirm');
            echo json_encode($r['request']);
        } else {
            $token=$argv[4];
            for ($i=0;$i<100;$i++) {
                $r=achbotStorageSlice($db,9001,1);
                if ($r['status']==='done') break;
                if ($r['status']!=='progress') throw new RuntimeException('fixture_continue:'.$r['status']);
            }
            echo json_encode(achbotStorageRequest($db,$token));
        }
        '''
        r=subprocess.run(['php','-r',code,str(ROOT),str(w/'mysql.sock'),name,action],
            env=env,text=True,capture_output=True,timeout=30)
        assert r.returncode==0 and not r.stderr.strip(),(r.stdout,r.stderr)
        return json.loads(r.stdout)
    pinned=maintenance(db,'approve')
    assert {'source':'discarded-broadcast-draft-v1','ceiling':105} in json.loads(pinned['source_plan'])
    sql(f"""INSERT INTO broadcast_automations(id,template_job_id,actor,actor_row_id,revision,approval_token,mode,
        start_at,period_seconds,grace_seconds,cooldown_seconds,next_due)
        VALUES (9,105,9001,{actor},REPEAT('c',32),REPEAT('d',24),'schedule',1700000000,86400,300,0,1700086400);
        INSERT INTO send_list(id,type,state,title,draft_revision,edit_automation_id) VALUES
        (106,'text',0,'Staged future edit',REPEAT('e',32),9);
        INSERT INTO send_list(id,type,state,title,text,text_html,automation_id,occurrence_at,automation_actor_row_id,
        delivery_purpose,audience_frozen_at,audience_snapshot,confirmed_by,tracking_seconds,attribution_seconds)
        VALUES (107,'text',3,'Historic occurrence','fixture','fixture',9,1700000000,{actor},
        'marketing',UTC_TIMESTAMP(6),'{{}}',9001,604800,604800);
        INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid,delivery_state,attempted_at,resolved_at)
        VALUES (107,{user},1001,'acknowledged',UTC_TIMESTAMP(6),UTC_TIMESTAMP(6));
        INSERT INTO bc_messages(broadcast_id,userid,message_id,pinned) VALUES (107,1001,123,1);
        INSERT INTO bc_jobs(broadcast_id,action,state) VALUES (107,'pin',3);
        INSERT INTO broadcast_ad_entries(broadcast_id,user_row_id,userid,token_sha256,ack_at,track_until,last_touch_at,last_message_id,touch_until)
        VALUES (107,{user},1001,REPEAT('f',64),1700000000,1700604800,1700000001,123,1700604801);
        INSERT INTO service_operations(id,command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,created_at,updated_at)
        VALUES (99,'migration','fixture',{user},1001,'BUY','{{"request":{{"order_id":0,"server_id":1}}}}',REPEAT('a',64),1000,UTC_TIMESTAMP(6),UTC_TIMESTAMP(6));
        INSERT INTO broadcast_ad_attributions(service_operation_id,broadcast_id,user_row_id,touch_at,touch_message_id,admitted_at)
        VALUES (99,107,{user},1700000001,123,1700000002);
        INSERT INTO broadcast_history_cleanup(broadcast_id,mode,actor,state,planned_recipients,planned_messages) VALUES (107,1,9001,'queued',1,0);
        INSERT INTO promotion_admin_drafts(draft_key,revision,actor,actor_row_id,mode,payload)
        VALUES (REPEAT('1',32),REPEAT('2',32),9001,{actor},'segment','{{"mode":"segment","id":null,"revision":null,"title":"Preserved"}}');
        UPDATE users SET step='s2a_title_all',temp='old' WHERE userid=9001""")
    tables='broadcast_automations,broadcast_automation_members,broadcast_recipients,bc_messages,bc_jobs,broadcast_ad_entries,broadcast_ad_attributions,service_operations,broadcast_history_cleanup,promotion_admin_drafts,storage_maintenance'
    def snapshot(name):
        # CHECKSUM TABLE includes the table name; compare only values.
        return ([x.split('\t')[-1] for x in sql('CHECKSUM TABLE '+tables,name).splitlines()],
            sql('SELECT * FROM send_list WHERE id IN (103,104,105,107) ORDER BY id',name))
    before=snapshot(db)
    client=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--batch']
    def migrate(name):
        return subprocess.run(client+[name],input="\n".join(statements()),env=env,text=True,capture_output=True,timeout=30)
    sql("UPDATE send_list SET `offset`=1 WHERE id=101")
    rows=sql('SELECT * FROM send_list ORDER BY id')
    result=migrate(db)
    assert result.returncode!=0 and 'broadcast_252_conflicting_draft_evidence' in result.stderr,result.stderr
    assert sql('SELECT * FROM send_list ORDER BY id')==rows and snapshot(db)==before
    sql("UPDATE send_list SET `offset`=0 WHERE id=101")
    # A non-FK logical reference is also sufficient to block the cutover.
    sql("INSERT INTO bc_messages(broadcast_id,userid,message_id) VALUES (101,1001,999)")
    result=migrate(db);assert result.returncode!=0 and 'broadcast_252_conflicting_draft_evidence' in result.stderr,result.stderr
    sql("DELETE FROM bc_messages WHERE broadcast_id=101")
    # Before either DDL or deletion, rehearse backup and restoration.
    dump=subprocess.run(['mariadb-dump','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--single-transaction',db],env=env,capture_output=True,timeout=30)
    assert dump.returncode==0,dump.stderr
    loaded=subprocess.run(client+[restore],input=dump.stdout,env=env,capture_output=True,timeout=30)
    assert loaded.returncode==0,loaded.stderr
    assert snapshot(restore)==snapshot(db)
    assert sql('SELECT * FROM send_list ORDER BY id',restore)==sql('SELECT * FROM send_list ORDER BY id')
    for name in (db,restore):
        result=migrate(name);assert result.returncode==0,result.stderr
        assert sql('SELECT GROUP_CONCAT(id ORDER BY id) FROM send_list',name)=='103,104,105,107'
        assert snapshot(name)==before
        assert sql("SELECT step FROM users WHERE userid=9001",name)=='none'
        assert "broadcast" in sql("SHOW CREATE TABLE promotion_admin_drafts",name)
        assert "'service'" in sql("SHOW CREATE TABLE send_list",name)
    # The actual pre-upgrade maintenance request runs unchanged after its
    # obsolete target was physically removed; no newer evidence is touched.
    before_run=snapshot(restore)
    done=maintenance(restore,pinned['token'])
    assert done['state']=='done' and int(done['processed_count'])==0 and int(done['error_count'])==0,done
    assert done['source_plan']==pinned['source_plan'] and done['cutoff']==pinned['cutoff']
    after_run=snapshot(restore)
    assert before_run[0][:-1]==after_run[0][:-1] and before_run[1]==after_run[1]
    # A service occurrence now satisfies the actual installed constraint.
    sql("UPDATE send_list SET delivery_purpose='service',tracking_seconds=NULL,attribution_seconds=NULL WHERE id=107",restore)
    assert sql("SELECT delivery_purpose FROM send_list WHERE id=107",restore)=='service'


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-disposable',action='store_true',required=True)
    ap.add_argument('--report',type=Path)
    args=ap.parse_args()
    cases=[]
    import hashlib
    import tempfile
    from broadcast_252_schema_plan import PRE_CUTOVER_SCHEMA_REVISION,pre_cutover_schema
    previous=pre_cutover_schema()
    assert hashlib.sha256(previous.encode()).hexdigest()=='fbd234a29b130e7d55a7351be4e51cf037cf68a104c27ebc6b835bfd6762df82'
    with tempfile.TemporaryDirectory(prefix='achbot-p4-exact-schema-') as tmp:
        path=Path(tmp)/'previous.sql';path.write_text(previous)
        with owned.owned_database(path,databases=(DB,owned.NAMES[0]),
                seed_sql=owned.seed_at_revision(PRE_CUTOVER_SCHEMA_REVISION)) as (w,env):
            verify_cutover(w,env,DB,owned.NAMES[0])
    cases.append('migration_rejects_conflict_and_preserves_admitted_unknown_history')
    cases.append('exact_pre_p4_populated_schema_backup_restore_stage_and_financial_preservation')
    cases.append('pre_cutover_pinned_maintenance_continues_without_reinterpreting_removed_target')
    with owned.owned_database(databases=(DB,)) as (w,env):
        sql=lambda q: owned.sql_command(w,env,q,DB).strip()
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}'),('PAYMENT_KEYS','{}')")
        sql("UPDATE users SET step='none',marketing_consent=1,marketing_revision=1,marketing_changed_at=UTC_TIMESTAMP(6)")
        driver=w/'composer.php';write_route_driver(driver)
        seq=100000
        def call(expected_error=None,**kw):
            nonlocal seq
            seq+=1
            spec=dict(op='broadcast',actor=9001,update_id=seq,sent_id=502)|kw
            p=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(spec)],
                env=env,text=True,capture_output=True,timeout=30)
            assert p.returncode==0,(spec,p.stdout,p.stderr)
            if expected_error is None:
                assert not p.stderr.strip(),(spec,p.stderr,p.stdout)
            else:
                assert expected_error in p.stderr,(spec,p.stderr,p.stdout)
                assert all(expected_error in line for line in p.stderr.splitlines()),p.stderr
            return json.loads(p.stdout)
        def buttons(r):
            return [b['callback_data'] for e in r['events'] if e[0] in ('send','edit') and isinstance(e[2],str)
                for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        def state():
            return json.loads(sql("SELECT temp FROM users WHERE userid=9001"))
        def tap(action,**kw):
            return call(callback='broadcastW_'+state()['token']+'_'+action,**kw)
        def empty():
            assert sql('SELECT COUNT(*) FROM send_list')=='0'
            assert sql("SELECT COUNT(*) FROM promotion_admin_drafts WHERE mode='broadcast'")=='0'
        r=call(callback='broadcastStart')
        assert state()['screen']=='home',r
        empty()
        tap('title');call(text='Fixture service notice')
        tap('content');tap('content_input');call(text='Fixture content')
        assert state()['screen']=='content'
        tap('back');tap('audience');tap('pick_all');tap('audience_confirm')
        tap('purpose');tap('pick_service');tap('purpose_confirm')
        empty()
        cases.append('working_editor_does_not_create_draft_or_job')
        r=tap('preview',content_result={'ok':False,'error_code':403})
        assert state()['screen']=='home' and not any(e[0]=='send' for e in r['events']),r
        empty()
        r=tap('preview')
        assert state()['screen']=='preview' and state()['preview_message']==502,r
        assert ['reply_to',501] in r['events'],r
        empty()
        cases.append('private_preview_requires_ack_and_preserves_database')
        tap('confirm',message_id=502)
        assert sql('SELECT COUNT(*) FROM send_list WHERE state=1 AND delivery_purpose="service"')=='1'
        assert sql('SELECT COUNT(*) FROM send_list WHERE state=0')=='0'
        assert sql("SELECT COUNT(*) FROM promotion_admin_drafts WHERE mode='broadcast' AND state='applied' AND payload IS NULL")=='1'
        cases.append('approved_immediate_service_admitted_atomically')
        def group_tap(action):
            return call(callback='promoSG_'+state()['token']+'_'+action)
        call(callback='broadcastStart');tap('title');call(text='Saved incomplete')
        tap('back')
        assert state()['exit_confirm'] is True
        tap('back')
        assert sql("SELECT COUNT(*) FROM promotion_admin_drafts WHERE state='open'")=='0'
        cases.append('dirty_exit_does_not_autosave')
        call(callback='broadcastStart');tap('title');call(text='Saved incomplete');tap('save')
        key=sql("SELECT draft_key FROM promotion_admin_drafts WHERE state='open'")
        assert len(key)==32
        assert sql('SELECT COUNT(*) FROM send_list')=='1'
        call(callback='broadcastAutoDrafts_0');group_tap('draft_'+key);group_tap('resume')
        assert state()['draft']['title']=='Saved incomplete'
        tap('title');call(text='Unsaved edit');tap('back');tap('back')
        assert state()['screen']=='draft_list'
        group_tap('draft_'+key);group_tap('delete');group_tap('delete_confirm')
        assert sql("SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='"+key+"'")=='0'
        cases.append('explicit_save_resume_discard_and_physical_delete')
        group_tap('back');call(callback='broadcastStart')
        tap('title');call(text='Condition service');tap('content');tap('content_input');call(text='Scheduled content');tap('back')
        tap('audience');tap('pick_all');tap('audience_confirm')
        tap('schedule');tap('mode');tap('pick_condition');tap('mode_confirm');tap('back')
        tap('purpose');tap('pick_service');tap('purpose_confirm')
        assert state()['draft']['schedule']['mode']=='condition'
        assert sql('SELECT COUNT(*) FROM broadcast_automations')=='0'
        tap('preview');tap('confirm',message_id=502)
        assert sql("SELECT COUNT(*) FROM broadcast_automations WHERE mode='condition' AND state='active'")=='1'
        assert sql('SELECT COUNT(*) FROM send_list WHERE state=5 AND delivery_purpose="service"')=='1'
        assert sql('SELECT COUNT(*) FROM send_list WHERE state=0')=='0'
        cases.append('service_condition_rule_admission_without_draft_leak')
        rule=sql('SELECT id FROM broadcast_automations')
        rev=sql('SELECT revision FROM broadcast_automations')
        call(callback='broadcastAutoEdit_'+rule+'_'+rev)
        tap('title');call(text='Updated service');tap('preview');tap('confirm',message_id=502)
        assert sql("SELECT COUNT(*) FROM broadcast_automations")=='1'
        assert sql("SELECT title FROM send_list WHERE state=5")=='Updated service'
        assert sql("SELECT COUNT(*) FROM send_list WHERE state=0")=='0'
        cases.append('rule_edit_replaces_template_without_duplicate_rule')
        sql("UPDATE users SET marketing_consent=0,marketing_reenabled_by=NULL,marketing_revision=marketing_revision+1 WHERE userid=1001")
        r=call(callback='broadcastMarketing')
        assert 'broadcastMarketingList_stats_0' in buttons(r),r
        assert 'broadcastMarketingList_restore_0' in buttons(r),r
        r=call(callback='broadcastMarketingList_stats_0')
        assert 'broadcastMarketingStat_0' in buttons(r),r
        r=call(callback='broadcastMarketingStat_0')
        assert not any(b.startswith('broadcastMarketingGo_') for b in buttons(r)),r
        assert sql("SELECT marketing_consent FROM users WHERE userid=1001")=='0'
        r=call(callback='broadcastMarketingList_restore_0')
        assert 'broadcastMarketingPreview_0' in buttons(r),r
        r=call(callback='broadcastMarketingPreview_0')
        confirm=next(b for b in buttons(r) if b.startswith('broadcastMarketingGo_'))
        assert sql("SELECT marketing_reenabled_by IS NULL FROM users WHERE userid=1001")=='1'
        call(callback=confirm)
        assert sql("SELECT CONCAT(marketing_consent,':',marketing_reenabled_by) FROM users WHERE userid=1001")=='0:9001'
        assert sql('SELECT COUNT(*) FROM send_list')=='2'
        cases.append('preference_stats_readonly_and_explicit_restore')

        # All purpose/mode pairs go through the actual private composer.
        from datetime import datetime
        from zoneinfo import ZoneInfo
        date='۲۰۳۰-۰۱-۰۱ ۱۸:۳۰'
        start=int(datetime(2030,1,1,18,30,tzinfo=ZoneInfo('Asia/Tehran')).timestamp())
        def new_draft(title,group='all'):
            call(callback='broadcastStart')
            tap('title');call(text=title)
            tap('content');tap('content_input');call(text='Fixture <content>');tap('back')
            tap('audience');tap('pick_'+group);tap('audience_confirm')
        def configure_mode(mode):
            tap('schedule');tap('mode');tap('pick_'+mode);tap('mode_confirm')
            if mode in ('once','repeat'):
                tap('date');call(text='2026-02-30 19:00')
                assert state()['screen']=='date'
                call(text=date)
                assert state()['draft']['schedule']['start_at']==start
            if mode=='repeat':
                assert state()['draft']['schedule']['period_seconds']==86400
                tap('duration_period');tap('unit_hour');call(text='۱۲')
                assert state()['draft']['schedule']['period_seconds']==43200
            if mode in ('once','repeat'):
                assert state()['draft']['schedule']['grace_seconds']==300
                tap('duration_grace');tap('unit_minute');call(text='۱۰')
                assert state()['draft']['schedule']['grace_seconds']==600
            if mode=='condition':
                tap('duration_cooldown');tap('unit_day');call(text='۲')
                assert state()['draft']['schedule']['cooldown_seconds']==172800
            tap('back')
        for purpose in ('marketing','service'):
            for mode in ('now','once','repeat','condition'):
                title=f'Actual pair {purpose} {mode}'
                new_draft(title);configure_mode(mode)
                tap('tracking');tap('toggle_tracking')
                assert state()['draft']['tracking']==state()['draft']['attribution']==604800
                tap('duration_track');tap('unit_hour');call(text='۲')
                tap('duration_attribute');tap('unit_day');call(text='۳')
                tap('back')
                if purpose=='service':
                    old=state()['draft']['schedule']
                    tap('purpose');r=tap('pick_service')
                    assert state()['draft']['purpose']=='marketing'
                    tap('purpose_confirm')
                    assert state()['draft']['schedule']==old
                    assert state()['draft']['tracking'] is None and state()['draft']['attribution'] is None
                before=sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries,promotion_admin_drafts')
                r=tap('preview')
                assert ['reply_to',501] in r['events']
                assert any(e[0]=='send' and isinstance(e[1],dict) and e[1]['is_rtl'] and e[1]['skip_entity_detection'] for e in r['events']),r
                old='broadcastW_'+state()['token']+'_confirm'
                # Unknown summary ACK must not publish/retire an approval.
                r=tap('preview',message_id=502,send_result=None)
                assert state()['token']==old.split('_')[1]
                assert not any(e[0]=='markup' for e in r['events'])
                r=tap('preview',message_id=502,sent_id=503)
                assert ['reply_to',501] in r['events']
                assert state()['preview_message']==503
                assert [e[1] for e in r['events'] if e[0]=='markup']==[502],r
                assert not any(e[0]=='delete' for e in r['events']),r
                call(callback=old,message_id=502)
                assert sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries,promotion_admin_drafts')==before
                tap('confirm',message_id=502)
                assert sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries,promotion_admin_drafts')==before
                final='broadcastW_'+state()['token']+'_confirm'
                tap('confirm',message_id=503);call(callback=final,message_id=503)
                assert sql(f"SELECT COUNT(*) FROM send_list WHERE title='{title}' AND delivery_purpose='{purpose}' AND state={1 if mode=='now' else 5}")=='1'
                assert sql('SELECT COUNT(*) FROM send_list WHERE state=0')=='0'
                if purpose=='marketing':
                    assert sql(f"SELECT CONCAT(tracking_seconds,':',attribution_seconds) FROM send_list WHERE title='{title}'")=='7200:259200'
                else:
                    assert sql(f"SELECT tracking_seconds IS NULL AND attribution_seconds IS NULL FROM send_list WHERE title='{title}'")=='1'
                if mode!='now':
                    a=sql(f"SELECT CONCAT(a.mode,':',a.period_seconds,':',a.grace_seconds,':',a.cooldown_seconds) FROM broadcast_automations a JOIN send_list s ON s.id=a.template_job_id WHERE s.title='{title}'")
                    assert a=={'once':'schedule:0:600:0','repeat':'schedule:43200:600:0','condition':'condition:0:0:172800'}[mode],a
        cases.append('actual_all_eight_purpose_mode_pairs_exact_private_approval_and_stale_replay')
        cases.append('actual_preview_retires_only_exact_old_controls_after_verified_new_approval')
        # Exercise the registered destinations and their persisted order, not just
        # a fabricated keyboard. The actual customer checkout is covered by the
        # current_customer_routes suite.
        sql("INSERT INTO server_categories(id,title,parent,active) VALUES (21,'Fixture catalogue',0,1)")
        sql("INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (22,'Fixture server','100','fixture','',1,1); INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled) VALUES (22,'https://fixture.invalid','pasarguard','fixture','fixture',22,REPEAT('a',32),'5.5.1',1)")
        sql("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) VALUES (23,21,22,'Fixture plan',2592000,2147483648,100,'fixture',1,'fixture','[1]')")
        new_draft('CTA proof')
        tap('content');tap('buttons');tap('button_none')
        for kind in ('buy','subs','wallet','referral','url','plan'):
            tap('button_add');tap('kind_'+kind)
            if kind=='url':
                old=state()
                call(text='javascript:invalid')
                assert state()==old
                call(text='https://example.invalid/path')
            if kind=='plan':
                tap('button_plan_search');call(text='Fixture plan')
                old=state()
                tap('plan_999999')
                assert state()==old
                tap('plan_23')
            call(text='Same label' if kind in ('buy','subs') else kind)
        tap('button_0');tap('button_down')
        tap('button_1');tap('button_edit_label');call(text='Buy changed')
        tap('button_add');tap('kind_url');call(text='https://example.invalid/second');call(text='Second page')
        assert state()['button_page']==1
        tap('button_6');tap('button_remove')
        tap('button_page_0');tap('button_4');tap('button_edit_url');call(text='https://example.invalid/changed')
        assert [b['kind'] for row in state()['draft']['buttons'] for b in row]==['subs','buy','wallet','referral','url','plan']
        tap('back');tap('back')
        before=sql('CHECKSUM TABLE send_list,broadcast_ad_entries')
        r=tap('preview')
        wire=next(e[2] for e in r['events'] if e[0]=='transport' and e[1]=='sendMessage')
        flat=[b for row in json.loads(wire['reply_markup'])['inline_keyboard'] for b in row]
        assert flat[1]['text']=='Buy changed' and flat[4]['url']=='https://example.invalid/changed'
        assert flat[5]['url'].endswith('?start=buy_plan_23_21')
        assert not any('buy_ad_' in b.get('url','') for b in flat)
        assert sql('CHECKSUM TABLE send_list,broadcast_ad_entries')==before
        tap('confirm',message_id=502)
        cases.append('registered_cta_editor_duplicate_labels_order_pages_exact_plan_preview')
        # Exact native content shapes and wrong-recipient/unknown ACKs.
        for field,typ,method in [('photo','photo','sendPhoto'),('video','video','sendVideo'),('audio','music','sendAudio'),('voice','voice','sendVoice'),('document','document','sendDocument')]:
            new_draft('Media '+field)
            tap('content');tap('content_input')
            value=[dict(file_id='fixture-file')] if field=='photo' else dict(file_id='fixture-file')
            call(broadcast_message={field:value,'caption':'Caption'})
            assert state()['draft']['content']['type']==typ
            tap('back')
            r=tap('preview',content_result={'ok':True,'result':{'message_id':501,'chat':{'id':1001}}})
            assert not any(e[0]=='send' for e in r['events']) and state()['screen']=='home'
            r=tap('preview',content_result=None)
            assert not any(e[0]=='send' for e in r['events'])
            r=tap('preview')
            assert any(e[0]=='transport' and e[1]==method and e[2]['chat_id']==9001 for e in r['events'])
            tap('back',message_id=502);tap('back');tap('back')
        new_draft('Native forward')
        tap('content');tap('content_input')
        call(text='Forward fixture',broadcast_message={'forward_origin':{'type':'hidden_user','sender_user_name':'Fixture','date':1700000000},'has_protected_content':True})
        assert state()['draft']['content']['type']=='forwardall'
        assert state()['draft']['content']['copy_origin'] is None
        tap('back');r=tap('preview')
        assert any(e[0]=='transport' and e[1]=='forwardMessage' for e in r['events'])
        tap('back',message_id=502);tap('content');tap('content_input')
        call(text='Copy fixture',broadcast_message={'forward_origin':{'type':'hidden_user','sender_user_name':'Fixture','date':1700000000}})
        tap('copy');assert state()['draft']['content']['type']=='text'
        tap('back');r=tap('preview')
        assert any(e[0]=='transport' and e[1]=='copyMessage' for e in r['events'])
        tap('back',message_id=502);tap('back');tap('back')
        cases.append('actual_media_forward_explicit_copy_and_exact_preview_ack')
        # Named groups are shared business identities, not duplicated audiences.
        for i in range(101,124):
            sql(f"""INSERT INTO customer_segments(id,title,definition,revision) VALUES
                ({i},'Shared fixture','{{"kind":"users","ids":[1001]}}',REPEAT('a',32))""")
        r=call(callback='broadcastRootMarketing')
        assert 'promoHome' in buttons(r),r
        call(callback='broadcastStart');tap('title');call(text='Named audience rule')
        tap('content');tap('content_input');call(text='Rule content');tap('back')
        tap('audience');tap('audience_search');r=call(text='Shared fixture')
        assert any(b.endswith('_pick_seg_101') for b in buttons(r))
        next_page=next(b for b in buttons(r) if '_page_' in b and not b.endswith('_previous_page'))
        r=call(callback=next_page)
        assert any(b.endswith('_pick_seg_123') for b in buttons(r)),r
        assert not any(b.endswith('_pick_seg_101') for b in buttons(r)),r
        tap('pick_seg_123')
        assert state()['choice']=='seg_123' and state()['draft']['group'] is None
        tap('audience_confirm');configure_mode('condition')
        tap('save')
        key=sql("SELECT draft_key FROM promotion_admin_drafts WHERE state='open' AND mode='broadcast'")
        call(callback='broadcastAutoDrafts_0');group_tap('search');call(text='Named audience')
        group_tap('draft_'+key);group_tap('resume')
        assert state()['draft']['group']=='seg_123'
        tap('preview');r=tap('confirm',message_id=502)
        rule=sql("SELECT a.id FROM broadcast_automations a JOIN send_list s ON s.id=a.template_job_id WHERE s.title='Named audience rule'")
        back=next(b for b in buttons(r) if b.startswith('broadcastDraftReturn_'))
        call(callback=back)
        assert state()['screen']=='draft_list' and state()['query']=='Named audience'
        assert sql("SELECT state FROM promotion_admin_drafts WHERE draft_key='"+key+"'")=='applied'
        group_tap('back')
        cases.append('named_group_identity_search_page_and_consumed_scoped_draft_return')

        # Rule lifecycle and private reapproval of a changed shared group.
        rev=sql('SELECT revision FROM broadcast_automations WHERE id='+rule)
        call(callback='broadcastAutoPause_'+rule+'_'+rev)
        assert sql('SELECT state FROM broadcast_automations WHERE id='+rule)=='paused'
        before=sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients')
        r=call(callback='broadcastAutoReview_'+rule,content_result={'ok':False,'error_code':403})
        assert not any(b.startswith('broadcastAutoResume_') for b in buttons(r))
        assert sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients')==before
        r=call(callback='broadcastAutoReview_'+rule)
        assert ['reply_to',501] in r['events']
        resume=next(b for b in buttons(r) if b.startswith('broadcastAutoResume_'))
        sql("UPDATE customer_segments SET revision=REPEAT('b',32) WHERE id=123")
        call(callback=resume,message_id=502)
        assert sql('SELECT state FROM broadcast_automations WHERE id='+rule)=='paused'
        r=call(callback='broadcastAutoReview_'+rule)
        new_resume=next(b for b in buttons(r) if b.startswith('broadcastAutoResume_'))
        assert new_resume!=resume
        call(callback=new_resume,message_id=502)
        assert sql('SELECT state FROM broadcast_automations WHERE id='+rule)=='active'

        # Drive only the original queue admission function with an isolated
        # clock and one selected rule. No worker delivery or external sends.
        sql("UPDATE broadcast_automations SET state='paused' WHERE id<>"+rule+" AND state='active'")
        due=int(sql('SELECT next_due FROM broadcast_automations WHERE id='+rule))
        cooldown=int(sql('SELECT cooldown_seconds FROM broadcast_automations WHERE id='+rule))
        code=r'''
        mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
        require $argv[1].'/src/Broadcast/Automation.php';
        $db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
        $db->set_charset('utf8mb4');
        $now=(int)$argv[4];$cooldown=(int)$argv[5];
        for ($i=0;$i<12;$i++) {
            if (!achbotAutomationSlice($db,9001,$now+$i*$cooldown))
                throw new RuntimeException('fixture_occurrence');
        }
        '''
        admitted=subprocess.run(['php','-r',code,str(ROOT),str(w/'mysql.sock'),DB,str(due),str(cooldown)],
            env=env,text=True,capture_output=True,timeout=30)
        assert admitted.returncode==0 and not admitted.stderr,(admitted.stdout,admitted.stderr)
        assert sql('SELECT COUNT(*) FROM send_list WHERE automation_id='+rule)=='12'
        assert sql('SELECT COUNT(*) FROM broadcast_recipients r JOIN send_list s ON s.id=r.broadcast_id WHERE s.automation_id='+rule+' AND r.userid=1001')=='12'
        r=call(callback='broadcastAutoList_0')
        call(callback='broadcastListSearch_rule');call(text='Named audience')
        r=call(callback='broadcastAutoRule_'+rule)
        older=next(b for b in buttons(r) if b.startswith('broadcastAutoRule_'+rule+'_') and not b.endswith('_0'))
        r=call(callback=older)
        occurrences=[b for b in buttons(r) if b.startswith('broadcastDispatch_')]
        assert len(occurrences)==2
        content=next(b for b in buttons(r) if b.startswith('broadcastRuleContent_'+rule+'_'))
        evidence=sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries')
        failed=call(callback=content,message_id=700,content_result={'ok':False,'error_code':400,'description':'fixture rejected'})
        assert not any(e[0]=='markup' for e in failed['events']),failed
        failed=call(callback=content,message_id=700,send_result={'ok':False,'error_code':400,'description':'fixture rejected'},
                    expected_error='achbot_broadcast_approval_unconfirmed')
        assert not any(e[0]=='markup' for e in failed['events']),failed
        r=call(callback=content,message_id=700,sent_id=701)
        assert older in buttons(r) and ['reply_to',501] in r['events'],r
        assert [e[1] for e in r['events'] if e[0]=='markup']==[700],r
        nav=state()
        stale=call(callback=older,update_id=nav['update']-1)
        assert not any(e[0] in ('edit','send','transport','markup') for e in stale['events']),stale
        assert state()==nav
        assert sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries')==evidence
        r=call(callback=older,message_id=701)
        assert [b for b in buttons(r) if b.startswith('broadcastDispatch_')]==occurrences
        rev=sql('SELECT revision FROM broadcast_automations WHERE id='+rule)
        call(callback='broadcastAutoEdit_'+rule+'_'+rev)
        r=tap('back')
        assert older in buttons(r) and [b for b in buttons(r) if b.startswith('broadcastDispatch_')]==occurrences,r
        call(callback='broadcastAutoEdit_'+rule+'_'+rev)
        tap('title');call(text='Discarded future title');tap('back');r=tap('back')
        assert older in buttons(r) and [b for b in buttons(r) if b.startswith('broadcastDispatch_')]==occurrences,r
        assert sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries')==evidence
        cases.append('rule_management_preserves_occurrence_cursor_and_exact_control_retirement')
        selected=occurrences[-1]
        occurrence=selected.split('_')[1]
        r=call(callback=selected)
        assert older in buttons(r),r
        before=sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries')
        r=call(callback='broadcastViewContent_'+occurrence)
        assert any(e[0]=='transport' and e[1]=='sendMessage' and e[2]['chat_id']==9001 for e in r['events'])
        assert sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries')==before
        r=call(callback='broadcastDispatch_'+occurrence)
        assert older in buttons(r),r
        r=call(callback='broadcastAutoStopAsk_'+occurrence)
        assert sql('SELECT state FROM send_list WHERE id='+occurrence)=='1'
        r=call(callback=next(b for b in buttons(r) if b.startswith('broadcastAutoStop_')))
        assert sql('SELECT state FROM send_list WHERE id='+occurrence)=='4'
        assert sql('SELECT state FROM broadcast_automations WHERE id='+rule)=='active'
        assert older in buttons(r),r
        call(callback=older)
        history=sql('SELECT * FROM send_list WHERE automation_id='+rule+' ORDER BY id')
        rev=sql('SELECT revision FROM broadcast_automations WHERE id='+rule)
        call(callback='broadcastAutoEdit_'+rule+'_'+rev)
        tap('content');tap('content_input');call(text='Future content');tap('back')
        tap('preview');r=tap('confirm',message_id=502)
        assert older in buttons(r) and [b for b in buttons(r) if b.startswith('broadcastDispatch_')]==occurrences,r
        assert sql('SELECT * FROM send_list WHERE automation_id='+rule+' ORDER BY id')==history
        assert sql('SELECT s.text FROM send_list s JOIN broadcast_automations a ON a.template_job_id=s.id WHERE a.id='+rule)=='Future content'
        assert sql('SELECT state FROM broadcast_automations WHERE id='+rule)=='active'
        cases.append('actual_occurrence_history_pagination_private_content_stop_and_future_edit')
        r=call(callback='promoView_segment_123')
        r=call(callback='promoDO_123_0_automation_'+rule)
        back=next(b for b in buttons(r) if b.startswith('promoDepReturn_'))
        r=call(callback=back)
        assert any(b.startswith('promoDO_123_') for b in buttons(r)),r
        call(callback='broadcastRootMarketing')
        call(callback='broadcastAutoList_0')
        call(callback='broadcastListSearch_rule');call(text='Named audience')
        call(callback='broadcastAutoRule_'+rule);call(callback=older)
        origin=state()['broadcast_origin']['list']
        rev=sql('SELECT revision FROM broadcast_automations WHERE id='+rule)
        r=call(callback='broadcastAutoA_e_'+rule+'_'+rev)
        assert older in buttons(r),r
        assert sql('SELECT state FROM broadcast_automations WHERE id='+rule)=='active'
        call(callback=next(b for b in buttons(r) if b.startswith('broadcastAutoD_e_')))
        assert sql('SELECT state FROM broadcast_automations WHERE id='+rule)=='ended'
        rev=sql('SELECT revision FROM broadcast_automations WHERE id='+rule)
        r=call(callback='broadcastAutoA_a_'+rule+'_'+rev)
        r=call(callback=next(b for b in buttons(r) if b.startswith('broadcastAutoD_a_')))
        assert sql('SELECT state FROM broadcast_automations WHERE id='+rule)=='archived'
        assert not any(b.startswith(('broadcastAutoEdit_','broadcastAutoPause_','broadcastAutoReview_')) for b in buttons(r))
        assert older in buttons(r) and 'broadcastAutoList_0' in buttons(r),r
        r=call(callback='broadcastAutoList_0')
        assert state()['broadcast_origin']['list']==origin
        assert 'broadcastAutoRule_'+rule not in buttons(r)
        assert 'broadcastRootMarketing' in buttons(r),r
        call(callback='message2All')
        call(callback='broadcastAutoArchived_0')
        r=call(callback='broadcastAutoRule_'+rule)
        assert 'broadcastAutoArchived_0' in buttons(r),r
        r=call(callback='broadcastAutoArchived_0')
        r=call(callback='broadcastAutoList_0')
        assert 'message2All' in buttons(r),r
        # Archived automation and historical occurrence copy into the same
        # actor-private composer, without registering new jobs or rules.
        r=call(callback='broadcastAutoRule_'+rule)
        copy_cb=next(b for b in buttons(r) if b.startswith('broadcastAutoCopy_'))
        before=sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries,broadcast_ad_attributions,promotion_admin_drafts')
        r=call(callback=copy_cb)
        d=state()['draft'];key=state()['working_key']
        assert d['id'] is None and d['revision'] is None and d['copy_new']
        assert d['content']['text']=='Future content' and d['schedule']['mode']=='condition' and d['schedule']['cooldown_seconds']==172800,d
        assert d['schedule']['start_at']==0,d
        assert sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries,broadcast_ad_attributions,promotion_admin_drafts')==before
        # Copy is unsaved even if no fields were edited.
        tap('back')
        assert state()['exit_confirm']
        r=tap('back')
        assert copy_cb in buttons(r),r
        r=call(callback='broadcastDispatch_'+occurrence)
        copy_cb=next(b for b in buttons(r) if b.startswith('broadcastCopyDispatch_'))
        r=call(callback=copy_cb)
        d=state()['draft'];assert d['id'] is None and d['revision'] is None and d['copy_new']
        assert d['content']['text']!='Future content' # source occurrence, not later template
        assert d['schedule']['start_at']==0,d
        assert not {'history_summary','confirmed_by','occurrence_at','automation_id','sample_userid'} & d.keys()
        assert sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries,broadcast_ad_attributions,promotion_admin_drafts')==before
        tap('back');tap('back')
        assert sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_recipients,broadcast_ad_entries,broadcast_ad_attributions,promotion_admin_drafts')==before
        cases.append('archived_automation_and_historical_occurrence_copy_only_authored_definition')
        # Legacy copy uses the explicit supported predicate, never the
        # historic delivery fallback for missing/unsupported data.
        for group in ('has','none','agents','all',None,'invalid'):
            stored='NULL' if group is None else "'"+group+"'"
            jid=sql(f"INSERT INTO send_list(type,state,title,text,text_html,target_group) VALUES ('text',3,'Legacy copy fixture','Legacy text','Legacy text',{stored}); SELECT LAST_INSERT_ID()")
            original=sql(f'SELECT * FROM send_list WHERE id={jid}')
            r=call(callback='broadcastDispatch_'+jid)
            legacy_cb=next(b for b in buttons(r) if b.startswith('broadcastCopyDispatch_'))
            r=call(callback=legacy_cb)
            d=state()['draft']
            assert d['group']==(group if group in ('has','none','agents','all') else None),d
            assert d['purpose'] is None and d['copy_schedule_unknown'] is True,d
            assert d['content']['text']=='Legacy text' and d['id'] is None
            tap('back');tap('back')
            assert sql(f'SELECT * FROM send_list WHERE id={jid}')==original
            assert sql(f'SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id={jid}')=='0'
            if group=='has':
                sql(f"UPDATE send_list SET target_group='none' WHERE id={jid}")
                changed=sql(f'SELECT * FROM send_list WHERE id={jid}')
                r=call(callback=legacy_cb)
                assert not any(b.startswith('broadcastW_') for b in buttons(r)),r
                assert sql(f'SELECT * FROM send_list WHERE id={jid}')==changed
        cases.append('legacy_dispatch_copy_preserves_only_explicit_supported_audience')
        cases.append('rule_archive_retains_origin_search_list_after_state_change')
        cases.append('rule_pause_private_reapproval_changed_group_dependency_end_archive')

        # Preference group statistics retain the actual searched page.
        call(callback='broadcastMarketingList_stats_0')
        call(callback='broadcastListSearch_preference_stats');r=call(text='Shared fixture')
        page=next(b for b in buttons(r) if b.startswith('broadcastMarketingList_stats_') and not b.endswith('_0'))
        r=call(callback=page)
        assert 'broadcastMarketingStat_123' in buttons(r)
        r=call(callback='broadcastMarketingStat_123')
        assert page in buttons(r),r
        r=call(callback=page)
        assert 'broadcastMarketingStat_123' in buttons(r)
        cases.append('preference_search_and_exact_page_return')

        # General promotion draft list: a second page may disappear when a
        # broadcast draft is deleted or consumed. Preserve its sort cursor.
        new_draft('General page target');tap('save')
        target=sql("SELECT draft_key FROM promotion_admin_drafts WHERE state='open' AND mode='broadcast'")
        sql(f"UPDATE promotion_admin_drafts SET updated_at='2020-01-01 00:00:00' WHERE draft_key='{target}'")
        actor_id=sql('SELECT id FROM users WHERE userid=9001')
        for i in range(1,21):
            other=f'{i:032x}'
            sql(f"""INSERT INTO promotion_admin_drafts(draft_key,revision,actor,actor_row_id,mode,payload,updated_at)
                VALUES ('{other}',REPEAT('a',32),9001,{actor_id},'segment',
                '{{"mode":"segment","id":null,"revision":null,"title":"General fixture {i}"}}','2021-01-01 00:00:00')""")
        r=call(callback='promoDrafts_0')
        page=next(b for b in buttons(r) if b.startswith('promoDrafts_') and b!='promoDrafts_0')
        r=call(callback=page)
        assert 'promoResume_'+target in buttons(r)
        cursor=state()['general_draft_page']['after']
        call(callback='promoResume_'+target);r=group_tap('back')
        assert state()['general_draft_page']['after']==cursor and 'promoResume_'+target in buttons(r)
        call(callback='promoResume_'+target);group_tap('resume');tap('back')
        assert state()['general_draft_page']['after']==cursor
        call(callback='promoResume_'+target);group_tap('resume');tap('preview');r=tap('confirm',message_id=502)
        r=call(callback=next(b for b in buttons(r) if b.startswith('broadcastDraftReturn_')))
        assert state()['general_draft_page']['after'] is None and 'promoResume_'+target not in buttons(r)
        assert sql("SELECT state FROM promotion_admin_drafts WHERE draft_key='"+target+"'")=='applied'
        new_draft('General delete target');tap('save')
        target=sql("SELECT draft_key FROM promotion_admin_drafts WHERE state='open' AND mode='broadcast'")
        sql(f"UPDATE promotion_admin_drafts SET updated_at='2020-01-01 00:00:00' WHERE draft_key='{target}'")
        r=call(callback='promoDrafts_0');r=call(callback=next(b for b in buttons(r) if b.startswith('promoDrafts_') and b!='promoDrafts_0'))
        call(callback='promoResume_'+target);group_tap('delete');r=group_tap('delete_confirm')
        assert state()['general_draft_page']['after'] is None
        assert sql("SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='"+target+"'")=='0'
        cases.append('mixed_general_draft_cursor_exit_apply_and_physical_delete')
        # The existing operations role and actor-private draft owner are
        # reused. A different actor cannot use a saved draft or preview.
        new_draft('Private draft permission proof');tap('save')
        private=sql("SELECT draft_key FROM promotion_admin_drafts WHERE state='open' AND mode='broadcast'")
        call(callback='broadcastAutoDrafts_0');group_tap('draft_'+private);group_tap('resume');tap('preview')
        confirm='broadcastW_'+state()['token']+'_confirm'
        before=sql('CHECKSUM TABLE send_list,promotion_admin_drafts,broadcast_automations')
        for actor in (1001,9002):
            call(actor=actor,callback=confirm,message_id=502)
            call(actor=actor,callback='promoResume_'+private)
        sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','support')")
        r=call(actor=9002,callback='broadcastStart')
        assert not any(b.startswith('broadcastW_') for b in buttons(r))
        assert sql('CHECKSUM TABLE send_list,promotion_admin_drafts,broadcast_automations')==before
        assert state()['screen']=='preview'
        tap('back',message_id=502);tap('back')
        group_tap('draft_'+private);group_tap('delete');group_tap('delete_confirm')
        assert sql("SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='"+private+"'")=='0'
        cases.append('composer_role_and_actor_private_draft_approval_isolation')
        # Current working-editor generations and final admission must be
        # atomic even if the user's conversation write fails after admission.
        call(callback='broadcastStart');tap('title')
        opened=state()
        before=sql('CHECKSUM TABLE users,send_list,promotion_admin_drafts,broadcast_automations,broadcast_recipients')
        call(text='Stale title',update_id=opened['update']-1)
        assert sql('CHECKSUM TABLE users,send_list,promotion_admin_drafts,broadcast_automations,broadcast_recipients')==before
        sql("CREATE TRIGGER fixture_broadcast_editor_fail BEFORE UPDATE ON users FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture editor rollback'")
        try:
            call(text='Uncommitted title',expected_error='achbot_conversation_transition_unconfirmed actor=9001')
            assert sql('CHECKSUM TABLE users,send_list,promotion_admin_drafts,broadcast_automations,broadcast_recipients')==before
        finally:sql('DROP TRIGGER fixture_broadcast_editor_fail')
        call(text='Atomic working editor')
        tap('content');tap('content_input')
        before=sql('CHECKSUM TABLE users,send_list,promotion_admin_drafts')
        sql("CREATE TRIGGER fixture_broadcast_editor_fail BEFORE UPDATE ON users FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture editor rollback'")
        try:
            call(text='Uncommitted content',expected_error='achbot_conversation_transition_unconfirmed actor=9001')
            assert sql('CHECKSUM TABLE users,send_list,promotion_admin_drafts')==before
        finally:sql('DROP TRIGGER fixture_broadcast_editor_fail')
        call(text='Fixture & edited')
        assert state()['draft']['content']['text_html']=='Fixture &amp; edited'
        tap('back');tap('audience');tap('pick_all');tap('audience_confirm')
        tap('preview')
        before=sql('CHECKSUM TABLE users,send_list,promotion_admin_drafts,broadcast_automations,broadcast_recipients')
        sql("CREATE TRIGGER fixture_broadcast_editor_fail BEFORE UPDATE ON users FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture final rollback'")
        try:
            tap('confirm',message_id=502,expected_error='achbot_conversation_transition_unconfirmed actor=9001')
            assert sql('CHECKSUM TABLE users,send_list,promotion_admin_drafts,broadcast_automations,broadcast_recipients')==before
        finally:sql('DROP TRIGGER fixture_broadcast_editor_fail')
        cb='broadcastW_'+state()['token']+'_confirm'
        tap('confirm',message_id=502)
        assert sql("SELECT COUNT(*) FROM send_list WHERE title='Atomic working editor' AND state=1")=='1'
        after=sql('CHECKSUM TABLE send_list,promotion_admin_drafts,broadcast_automations,broadcast_recipients')
        call(callback=cb,message_id=502)
        assert sql('CHECKSUM TABLE send_list,promotion_admin_drafts,broadcast_automations,broadcast_recipients')==after
        cases.append('current_composer_generation_editor_and_final_admission_atomic_rollback')
        # The old write-capable draft adapters are no longer reachable.
        before=sql('CHECKSUM TABLE send_list,promotion_admin_drafts,broadcast_automations')
        for old in ('chooseSendGroup_all','broadcastAutoDraft_1','broadcastDraftTitle_1_aaaa','broadcastCtaOpen_1','broadcastPreview_1','yesSend2All1','broadcastAutoSchedule_1'):
            call(callback=old)
        assert sql('CHECKSUM TABLE send_list,promotion_admin_drafts,broadcast_automations')==before
        cases.append('obsolete_broadcast_authoring_callbacks_cannot_write')



    result=dict(status='PASS',complete=True,cases=len(cases),scenarios=cases,external_requests=0,production_mutations=0)
    if args.report: args.report.write_text(json.dumps(result))
    print(json.dumps(result))

if __name__=='__main__':main()
