#!/usr/bin/env python3
"""Actual composer routes with disposable database and existing recording transport."""
import argparse
import json
import subprocess
from pathlib import Path
import database_fixture as owned
from customer_route_driver import ROOT, DB, write_route_driver


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-disposable',action='store_true',required=True)
    ap.add_argument('--report',type=Path)
    args=ap.parse_args()
    cases=[]
    with owned.owned_database(databases=(DB,)) as (w,env):
        sql=lambda q: owned.sql_command(w,env,q,DB).strip()
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}'),('PAYMENT_KEYS','{}')")
        sql("UPDATE users SET step='none',marketing_consent=1,marketing_revision=1,marketing_changed_at=UTC_TIMESTAMP(6)")
        driver=w/'composer.php';write_route_driver(driver)
        seq=100000
        def call(**kw):
            nonlocal seq
            seq+=1
            spec=dict(op='broadcast',actor=9001,update_id=seq,sent_id=502,**kw)
            p=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(spec)],
                env=env,text=True,capture_output=True,timeout=30)
            assert p.returncode==0,(spec,p.stdout,p.stderr)
            assert not p.stderr.strip(),(spec,p.stderr,p.stdout)
            return json.loads(p.stdout)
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

    result={'status':'PASS','cases':cases}
    if args.report: args.report.write_text(json.dumps(result))
    print(json.dumps(result))

if __name__=='__main__':main()
