#!/usr/bin/env python3
"""Source-real explicit-save campaign UX, using the existing isolated route fixture."""
import itertools
import json
import subprocess
from pathlib import Path
import database_fixture as owned
from customer_route_driver import write_route_driver
from catalog_fixture import message

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]

def verify_campaigns():
    cases=[]
    with owned.owned_database(databases=(DB,)) as (w,env):
        def sql(q):return owned.sql_command(w,env,q,DB).strip()
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}'),('PAYMENT_KEYS','{}') ON DUPLICATE KEY UPDATE value=VALUES(value)")
        sql("""INSERT INTO customer_segments(title,definition,revision) VALUES ('Group one','{"kind":"users","ids":[1001]}',REPEAT('a',32)),('Group two','{"kind":"everyone"}',REPEAT('b',32))""")
        sql("INSERT INTO server_info(id,title,ucount,remark,flag,active) VALUES (1,'Fixture server','10','','',1),(2,'Second server','10','','',1);"
            "INSERT INTO server_categories(id,title,active) VALUES (1,'Fixture category',1);"
            "INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date) VALUES (1,1,1,'Fixture plan',86400,1073741824,1000,'',1,'fixture')")
        driver=w/'campaign-routes.php';write_route_driver(driver)
        updates=itertools.count(970000)
        def run(**kw):
            kw.setdefault('actor',9001)
            p=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op='promotion_admin',update_id=next(updates),**kw))],env=env,capture_output=True,text=True,timeout=25)
            assert p.returncode==0,(kw,p.stdout[-2500:],p.stderr[-2500:])
            return json.loads(p.stdout)
        def controls(r):
            return [b for ev in r['events'] if ev[0] in ('send','edit') and ev[2]
                for row in json.loads(ev[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        def body(r):
            return json.dumps([ev[1] for ev in r['events'] if ev[0] in ('send','edit')],ensure_ascii=False)
        def actions(r):
            return {b['callback_data'].split('_',2)[2]:b for b in controls(r) if b['callback_data'].startswith(('promoSC_','promoSG_'))}
        def tap(r,*aa):
            for a in aa:
                assert a in actions(r),(a,list(actions(r)),r)
                r=run(callback=actions(r)[a]['callback_data'])
            return r
        def state():return json.loads(sql("SELECT temp FROM users WHERE userid=9001"))
        def business():return sql("CHECKSUM TABLE customer_segments,promotion_admin_drafts,discounts,pays,wallet_entries")
        def open_campaign(title):
            r=run(callback='promoEdit_campaign_0')
            assert list(actions(r))==['return'],r
            return run(text=title)
        before=business()
        r=open_campaign('Campaign one')
        assert list(actions(r))==['section_name','section_copy','section_benefits','section_eligibility','section_scope','section_schedule','section_limits','preview','save','exit'],r
        assert business()==before
        assert state()['draft']['config']=={'routes':['standard','custom','renew'],'stack':False}
        r=tap(r,'section_eligibility','toggle_1')
        assert 'segments' not in state()['draft']['config'] and state()['guide']['selection']==[1]
        r=tap(r,'return')
        assert 'segments' not in state()['draft']['config']
        r=tap(r,'section_eligibility','toggle_1','toggle_2','confirm_selection')
        assert state()['draft']['config']['segments']==[1,2]
        r=tap(r,'section_scope','field_routes','toggle_volume','return','home')
        assert state()['draft']['config']['routes']==['standard','custom','renew']
        r=tap(r,'section_scope','field_servers','toggle_2','confirm_selection','home')
        assert state()['draft']['config']['scope']=={'servers':[2]}
        assert business()==before
        cases.append('campaign_working_only_confirmed_selection_and_rollback')
        r=tap(r,'section_benefits','field_money','choose_percent');r=run(text='۳۵')
        r=tap(r,'field_volume','choose_fixed');r=run(text='۲')
        r=tap(r,'home','section_limits','field_stack','choose_yes','home')
        r=tap(r,'section_copy','field_publictitle','choose_text');r=run(text='عنوان <literal>')
        r=tap(r,'home','section_schedule','field_end','choose_hours');r=run(text='۷۲')
        r=tap(r,'home')
        assert state()['draft']['amount']==35
        assert state()['draft']['config']['stack'] is True
        assert business()==before
        key=state()['working_key']
        r=tap(r,'save')
        original=sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")
        assert original and sql("SELECT COUNT(*) FROM discounts")=='0'
        r=run(callback='promoCampaignDrafts')
        assert message('payment.campaigns.draft_list') in body(r),r
        assert message('payment.customer_groups.draft_list') not in body(r),r
        r=tap(r,'draft_'+key,'resume')
        r=tap(r,'section_name');r=run(text='Changed')
        assert sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")==original
        cb=actions(r)['exit']['callback_data']
        first=run(callback=cb);assert ['alert',message('payment.customer_groups.unsaved_exit'),True] in first['events'],first
        r=run(callback=cb)
        assert sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")==original
        cases.append('campaign_explicit_save_resume_dirty_exit')
        r=tap(r,'draft_'+key,'resume','section_eligibility','create_group')
        r=run(text='Created in campaign');r=tap(r,'preview','confirm')
        assert state()['guide']['selection']==[1,2,3],state()
        assert state()['draft']['config']['segments']==[1,2]
        r=tap(r,'confirm_selection')
        assert state()['draft']['config']['segments']==[1,2,3]
        r=tap(r,'section_scope','field_servers','all','confirm_selection','home')
        saved=sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")
        r=tap(r,'preview')
        assert 'confirm' in actions(r),r
        assert sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")==saved
        cb=actions(r)['confirm']['callback_data']
        sql("UPDATE customer_segments SET title='Changed group',revision=REPEAT('c',32) WHERE id=3")
        assert not controls(run(callback=cb))
        assert sql("SELECT COUNT(*) FROM discounts")=='0'
        r=tap(r,'preview_back','preview','confirm')
        assert sql("SELECT COUNT(*) FROM discounts WHERE rule_mode='campaign' AND is_active=1")=='1',r
        assert sql(f"SELECT state FROM promotion_admin_drafts WHERE draft_key='{key}'")=='applied'
        assert sql("SELECT JSON_EXTRACT(rule_config,'$.segments') FROM discounts WHERE rule_mode='campaign'").replace(' ','')=='[1,2,3]'
        cases.append('campaign_nested_group_stale_preview_and_atomic_activation')
        # Exercise the committed result through actual lifecycle controls.
        def follow(r,prefix):
            b=next(b for b in controls(r) if b['callback_data'].startswith(prefix))
            return run(callback=b['callback_data'])
        r=follow(r,'promoView_campaign_')
        assert 'زمان باقی‌مانده تا پایان' in body(r),r
        ident=sql("SELECT id FROM discounts WHERE rule_mode='campaign'")
        original=sql(f"SELECT starts_at,ends_at,expire_count FROM discounts WHERE id={ident}")
        r=follow(r,'promoState_pause_')
        assert sql(f"SELECT is_active FROM discounts WHERE id={ident}")=='0'
        r=follow(r,'promoState_enable_')
        assert sql(f"SELECT is_active FROM discounts WHERE id={ident}")=='0'
        r=tap(r,'confirm')
        assert sql(f"SELECT is_active FROM discounts WHERE id={ident}")=='1'
        assert sql(f"SELECT starts_at,ends_at,expire_count FROM discounts WHERE id={ident}")==original
        r=follow(r,'promoView_campaign_')
        r=follow(r,'promoAsk_campaign_end_')
        assert sql(f"SELECT is_active FROM discounts WHERE id={ident}")=='1'
        r=follow(r,'promoState_end_')
        assert sql(f"SELECT is_active,ended_at IS NOT NULL FROM discounts WHERE id={ident}")=='0\t1'
        r=follow(r,'promoAsk_campaign_archive_')
        r=follow(r,'promoState_archive_')
        assert sql(f"SELECT archived_at IS NOT NULL FROM discounts WHERE id={ident}")=='1'
        r=follow(r,'promoReport_')
        assert controls(r)
        assert sql(f"SELECT starts_at,ends_at,expire_count FROM discounts WHERE id={ident}")==original
        cases.append('campaign_explicit_resume_end_archive_and_retained_report')
        # Deletion is explicit and never changes the saved campaign.
        r=run(callback='promoCampaignDrafts')
        assert message('payment.campaigns.draft_empty') in body(r),r
        r=tap(r,'back')
        r=follow(r,'promoEdit_campaign_0_');r=run(text='Temporary deletion fixture')
        temporary=state()['working_key'];r=tap(r,'save')
        r=run(callback='promoCampaignDrafts');r=tap(r,'draft_'+temporary,'delete')
        assert message('payment.campaigns.draft_delete_confirm') in body(r),r
        assert sql(f"SELECT state FROM promotion_admin_drafts WHERE draft_key='{temporary}'")=='open'
        rule=sql("CHECKSUM TABLE discounts,pays,wallet_entries")
        r=tap(r,'delete_confirm')
        assert sql("CHECKSUM TABLE discounts,pays,wallet_entries")==rule
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{temporary}' AND state='open'")=='0'
        assert message('payment.campaigns.draft_empty') in body(r),r
        # Inventory is read-only even with both obsolete audience forms.
        sql("""UPDATE discounts SET audience_type='user',audience_user_id=1001,
        rule_config=JSON_SET(rule_config,'$.audience',JSON_OBJECT('kind','everyone'))
        WHERE rule_mode='campaign'""")
        before=business()
        inv=sql((ROOT/'tools/sales_campaign_252_inventory.sql').read_text())
        assert '\t1\t1\t' in inv,inv
        assert business()==before
        cases.append('campaign_upgrade_inventory_readonly_legacy_classification_and_inline')
    return cases

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--run-disposable',action='store_true',required=True);parser.parse_args()
    print(json.dumps({'cases':verify_campaigns()},ensure_ascii=False))
