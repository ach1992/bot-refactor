#!/usr/bin/env python3
"""Source-real isolated Telegram group UX and storage-transition acceptance."""
import html
import itertools
import json
import re
import subprocess
from pathlib import Path
import database_fixture as owned
from catalog_fixture import message
from customer_route_driver import write_route_driver
from customer_group_252_schema_plan import statements
from rich_presentation_fixture import visible_body

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
KEY='payment.customer_groups.'


def verify_groups():
    cases=[]
    with owned.owned_database(databases=(DB,)) as (w,env):
        def sql(q):return owned.sql_command(w,env,q,DB).strip()
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}'),('PAYMENT_KEYS','{}') ON DUPLICATE KEY UPDATE value=VALUES(value)")
        sql("INSERT INTO users(userid,name,username,date,first_start) VALUES "+','.join(
            f"({i},'Selected fixture {i}','handle{i}','1700000000','sent')" for i in range(1002,1030)))
        sql("INSERT INTO server_info(id,title,ucount,remark,flag,active) VALUES (1,'Fixture server','10','','',1),(2,'Fixture server','10','','',1);"
            "INSERT INTO server_categories(id,title,active) VALUES (1,'Fixture category',1);"
            "INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date) VALUES (1,1,1,'Fixture plan',86400,1073741824,1000,'',1,'fixture')")
        # Widen the conversation capacity without changing unrelated
        # sessions or live group data. No legacy group-draft adapter.
        sql("ALTER TABLE users MODIFY COLUMN temp TEXT DEFAULT NULL")
        sql("UPDATE users SET temp='legacy-session-value' WHERE userid=9002")
        sql("""INSERT INTO customer_segments(title,definition,revision) VALUES ('Existing group','{"kind":"users","ids":[1001]}',REPEAT('c',32))""")
        old_data=sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")
        sql("\n".join(statements()))
        assert sql("SELECT DATA_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='temp'")=='longtext'
        assert sql("SELECT temp FROM users WHERE userid=9002")=='legacy-session-value'
        assert sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")==old_data
        # A repeated/unexpected baseline must not run the ALTER.
        guard=subprocess.run(['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--batch',DB],input="\n".join(statements()),env=env,text=True,capture_output=True,timeout=15)
        assert guard.returncode!=0 and 'customer_group_252_temp_baseline' in guard.stderr,guard.stderr
        assert sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")==old_data
        cases.append('group_schema_widen_preserves_live_data_and_unrelated_sessions')
        driver=w/'group-routes.php';write_route_driver(driver)
        updates=itertools.count(940000)
        def run(**kw):
            kw.setdefault('actor',9001)
            p=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op='promotion_admin',update_id=next(updates),**kw))],env=env,capture_output=True,text=True,timeout=25)
            assert p.returncode==0,(kw,p.stdout[-2500:],p.stderr[-2500:])
            return json.loads(p.stdout)
        def controls(r):
            return [b for ev in r['events'] if ev[0] in ('send','edit') and ev[2]
                for row in json.loads(ev[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        def click_prefix(r,prefix):
            b=next(b['callback_data'] for b in controls(r) if b['callback_data'].startswith(prefix))
            return run(callback=b)
        def actions(r):
            return {b['callback_data'].split('_',2)[2]:b for b in controls(r) if b['callback_data'].startswith('promoSG_')}
        def body(r):
            v=next(ev[1] for ev in reversed(r['events']) if ev[0] in ('send','edit'))
            return visible_body(v) if isinstance(v,dict) else html.unescape(re.sub(r'<[^>]*>','',v))
        def tap(r,*aa):
            for a in aa:
                aa0=actions(r);assert a in aa0,(a,list(aa0),r)
                r=run(callback=aa0[a]['callback_data'])
            return r
        def submit(text):return run(text=text)
        def state():return json.loads(sql("SELECT temp FROM users WHERE userid=9001"))
        def definition():return state()['draft']['definition']
        def no_writes():return sql("CHECKSUM TABLE customer_segments,promotion_admin_drafts,discounts,pays,wallet_entries,send_list")
        def assert_unchanged(before):assert no_writes()==before
        def exit_editor(r,dirty=True):
            b=actions(r)['back']['callback_data'];first=run(callback=b)
            if not dirty:return first
            assert ['alert',message(KEY+'unsaved_exit'),True] in first['events'],first
            return run(callback=b)
        def open_group(name):
            r=run(callback='promoEdit_segment_0');assert list(actions(r))==['back']
            return submit(name)
        def add_num(r,cat,metric,op,v,window=None):
            r=tap(r,'add',*([cat] if cat else []),metric,op);r=submit(str(v))
            return tap(r,window) if window else r
        before=no_writes()
        # All numeric condition flows exercise the same domain owner.
        r=tap(open_group('همه شرط‌ها'),'conditions')
        r=add_num(r,None,'age','exactly','۳۰')
        r=add_num(r,'finance','wallet','at_most','-۱۲۳')
        r=add_num(r,'finance','net','at_least','۱۰۰۰۰۰۰','days_90')
        r=add_num(r,'finance','topup','exactly','۰','all')
        for metric,win in [('buy','days_7'),('renew','days_30'),('volume','days_180'),('time','days_365')]:
            r=add_num(r,'activity',metric,'at_least','۳',win)
        r=tap(r,'add','customer_type','referred','any_referrer')
        r=tap(r,'add','customer_type','referred','specific_referrer');r=submit('۱۰۰۱')
        r=tap(r,'add','trial')
        r=tap(r,'add','abandoned','custom');r=submit('۴۵')
        for status in ['stored','no_stored','valid','no_valid','expired','expired_without_valid','expiring']:
            r=tap(r,'add','subscription',status)
            if status=='expiring':r=submit('۷')
            if status=='expired_without_valid':
                for field,ids in [('servers',[1,2]),('categories',[1]),('plans',[1])]:
                    r=tap(r,field,*['toggle_'+str(i) for i in ids])
                    assert actions(r)['selected_scope']['text']==message('payment.promotions.show_selected_choices')
                    assert message(KEY+'user_selected') not in [b['text'] for b in controls(r)]
                    r=tap(r,'selected_scope')
                    assert {a for a in actions(r) if a.startswith('toggle_')}=={'toggle_'+str(i) for i in ids}
                    assert actions(r)['selected_scope']['text']==message('payment.promotions.all')
                    r=tap(r,'confirm')
            r=tap(r,'confirm')
        tree=definition()
        leaves=tree['conditions']
        assert len(leaves)==19,leaves
        assert leaves[:4]==[
            {'kind':'registered','operator':'exactly','days':30},
            {'kind':'wallet','operator':'at_most','amount':-123},
            {'kind':'net_spend','operator':'at_least','amount':1000000,'days':90},
            {'kind':'history','metric':'topup','operator':'exactly','count':0}],leaves[:4]
        assert [n['metric'] for n in leaves[4:8]]==['buy','renew','volume','time']
        assert [n['days'] for n in leaves[4:8]]==[7,30,180,365]
        assert leaves[8:12]==[{'kind':'referred'},{'kind':'referred','referrer':1001},{'kind':'trial_received'},{'kind':'abandoned_buy','days':45}]
        assert leaves[-2]['scope']=={'servers':[1,2],'categories':[1],'plans':[1]} and leaves[-1]['days']==7
        assert leaves[-2]['status']=='expired_without_valid'
        assert_unchanged(before)
        r=tap(r,'condition_4','operator','exactly');r=tap(r,'condition_4','value');r=submit('۴')
        r=tap(r,'condition_4','window','custom');r=submit('۴۲')
        assert definition()['conditions'][4]=={'kind':'history','metric':'buy','operator':'exactly','count':4,'days':42}
        r=tap(r,'condition_3','window','back','back')
        assert definition()['conditions'][3]==leaves[3]
        r=tap(r,'back','preview')
        assert state()['preview']['stats']['proposed_count']==0
        assert 'confirm' in actions(r)
        # A stale named-reference projection must not apply.
        cb=actions(r)['confirm']['callback_data']
        sql("UPDATE server_info SET title='Changed fixture' WHERE id=1")
        assert not controls(run(callback=cb))
        assert_unchanged(before)
        sql("UPDATE server_info SET title='Fixture server' WHERE id=1")
        r=tap(r,'back')
        exit_editor(r);assert_unchanged(before)
        cases.append('group_every_condition_contextual_period_scope_edit_zero_and_preview_integrity')
        # Actual before/after sets of the same cardinality, read-only
        # eligible-list search and dynamic re-evaluation of membership.
        r=run(callback='promoEdit_segment_1')
        r=tap(r,'conditions','condition_0','selection','numeric_replace');r=submit('۱۰۰۲')
        r=tap(r,'confirm','back','preview')
        stats=state()['preview']['stats']
        assert (stats['previous_count'],stats['proposed_count'],stats['added'],stats['removed'])==(1,1,1,1),stats
        r=tap(r,'members');assert set(actions(r))=={'member_1002','search','back'},r
        r=tap(r,'search');r=submit('1001');assert message(KEY+'no_customer') in body(r)
        assert not any(a.startswith('member_') for a in actions(r))
        r=tap(r,'search');r=submit('handle1002')
        r=tap(r,'member_1002');assert message(KEY+'check_yes') in body(r) and message(KEY+'check_no') in body(r)
        r=tap(r,'back','back')
        assert state()['preview']['stats']==stats;assert_unchanged(before)
        cb=actions(r)['confirm']['callback_data']
        sql("UPDATE customer_segments SET title='Concurrent edit',revision=REPEAT('d',32) WHERE id=1")
        changed=no_writes()
        assert not controls(run(callback=cb));assert_unchanged(changed)
        r=tap(r,'back');exit_editor(r)
        assert_unchanged(changed)
        cases.append('group_equal_size_true_set_delta_restricted_search_readonly_stale_target')
        # Current explicit save/resume/resave uses a single durable owner;
        # no automatic legacy draft is needed for the acceptance fixture.
        before=no_writes()
        r=open_group('Explicit saved group')
        assert_unchanged(before)
        key=state()['working_key']
        r=tap(r,'save')
        original=sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")
        assert original
        r=run(callback='promoGroupDrafts');r=tap(r,'draft_'+key,'resume')
        assert definition()=={'kind':'everyone'}
        rev=state()['saved_revision']
        assert rev==original.split('\t',1)[0]
        r=tap(r,'name');r=submit('Explicit saved group updated')
        assert sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")==original
        r=tap(r,'save')
        assert sql(f"SELECT revision FROM promotion_admin_drafts WHERE draft_key='{key}'")!=rev
        assert json.loads(sql(f"SELECT payload FROM promotion_admin_drafts WHERE draft_key='{key}'"))['title']=='Explicit saved group updated'
        assert sql("SELECT COUNT(*) FROM customer_segments")=='1'
        cases.append('group_explicit_draft_resume_resave')
        # Search results and selected IDs remain independent; absent IDs
        # are valid selections, not eligible customer records.
        before=no_writes()
        r=tap(open_group('جستجو'),'conditions','add','customer_type','users','search')
        r=submit('Selected fixture')
        assert message(KEY+'result_count',count='28') in body(r)
        page=next(a for a in actions(r) if a.startswith('page_'))
        r=tap(r,page);assert 'previous_page' in actions(r)
        r=tap(r,'toggle_1029','previous_page','toggle_1002','back')
        r=tap(r,'numeric_add');r=submit('۱۰۰۲، ۱۲۳۴۵۶۷۸۹۰')
        assert state()['form']['ids']==[1029,1002,1234567890]
        r=tap(r,'selected','search');r=submit('Selected fixture')
        assert message(KEY+'selected_count',count='3') in body(r)
        assert message(KEY+'result_count',count='2') in body(r)
        assert state()['form']['ids']==[1029,1002,1234567890]
        r=tap(r,'search');r=submit('no such customer')
        assert message(KEY+'selected_count',count='3') in body(r)
        assert message(KEY+'result_count',count='0') in body(r)
        assert not any(a.startswith('toggle_') for a in actions(r))
        assert state()['form']['ids']==[1029,1002,1234567890]
        r=tap(r,'search');r=submit('1234567890')
        assert message(KEY+'selected_count',count='3') in body(r)
        assert message(KEY+'result_count',count='1') in body(r)
        assert set(a for a in actions(r) if a.startswith('toggle_'))=={'toggle_1234567890'}
        r=tap(r,'toggle_1234567890');assert not any(a.startswith('toggle_') for a in actions(r))
        assert message(KEY+'selected_count',count='2') in body(r) and message(KEY+'result_count',count='0') in body(r)
        r=tap(r,'back','numeric_replace');r=submit('۱۰۰۱، ۱۰۰۲، ۱۰۰۱')
        assert state()['form']['ids']==[1001,1002]
        r=tap(r,'confirm','back')
        assert definition()=={'kind':'users','ids':[1001,1002]};assert_unchanged(before)
        back=actions(r)['back']['callback_data']
        assert ['alert',message(KEY+'unsaved_exit'),True] in run(callback=back)['events']
        r=tap(r,'name');r=submit('جستجوی دوم')
        assert not controls(run(callback=back))
        exit_editor(r);assert_unchanged(before)
        cases.append('group_numeric_selection_persian_dedup_paging_selected_only_search_and_exit_reset')
        # Similar is an independent working definition even for an
        # archived source. Source data and archived status stay unchanged.
        sql("UPDATE customer_segments SET archived_at=UTC_TIMESTAMP(6) WHERE id=1")
        source=sql("SELECT title,definition,revision,archived_at FROM customer_segments WHERE id=1")
        r=run(callback='promoView_segment_1');cbs={b['callback_data'] for b in controls(r)}
        assert 'promoGroupSimilar_1' in cbs and 'promoEdit_segment_1' not in cbs
        r=run(callback='promoGroupSimilar_1');r=submit('گروه مشابه')
        assert definition()=={'kind':'users','ids':[1001]}
        r=tap(r,'preview','confirm')
        assert sql("SELECT title,definition,revision,archived_at FROM customer_segments WHERE id=1")==source
        assert sql("SELECT COUNT(*) FROM customer_segments WHERE title='گروه مشابه' AND archived_at IS NULL")=='1'
        cases.append('group_archived_similar_independent_creation')
        # Confirmation displays every named dependency, not just the first
        # campaigns. Long titles exercise the real transport paginator.
        dependency_group=int(sql("SELECT id FROM customer_segments WHERE title='گروه مشابه'"))
        for i in range(150):
            title=f'Campaign reference {i:02d} '+('x'*220)
            active=0 if i==1 else 1
            ended="UTC_TIMESTAMP(6)" if i==2 else "NULL"
            sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,rule_mode,title,rule_config,is_active,enabled_at,ended_at) VALUES ('dependency-{i}','percent',10,0,10,'campaign','{title}','{{\"segments\":[{dependency_group}]}}',{active},UTC_TIMESTAMP(6),{ended})")
        sql(f"""INSERT INTO send_list(type,title,state,audience_snapshot) VALUES ('text','Automated reference 01',1,'{{"kind":"segment","id":{dependency_group}}}'),('text','Automated reference 02',1,'{{"kind":"segment","id":{dependency_group}}}')""")
        for i in [1,2]:
            sql(f"INSERT INTO broadcast_automations(template_job_id,actor,actor_row_id,revision,approval_token,mode,start_at,period_seconds,grace_seconds,cooldown_seconds,next_due,state) SELECT {i},userid,id,REPEAT('a',32),REPEAT('b',24),'schedule',1700000000,86400,60,0,2000000000,'paused' FROM users WHERE userid=9001")
        original=sql(f"SELECT definition FROM customer_segments WHERE id={dependency_group}")
        deps=sql("CHECKSUM TABLE discounts,broadcast_automations,send_list")
        r=run(callback=f'promoView_segment_{dependency_group}')
        r=click_prefix(r,'promoAsk_segment_archive_')
        first=body(r);pages=[first]
        assert message('payment.promotions.archive_group_note') in first
        assert message(KEY+'dependency_pages') in first
        assert message('payment.promotions.campaigns')+': 149' in first
        assert message('broadcast.auto.rules')+': 2' in first
        page=0
        while True:
            prefix=f'promoGA_a_{dependency_group}_{page+1}_x_'
            if not any(b['callback_data'].startswith(prefix) for b in controls(r)):break
            r=click_prefix(r,prefix);pages.append(body(r));page+=1
        assert page>0 and all(f'Campaign reference {i:02d}' in '\n'.join(pages) for i in range(150)),(page,len(''.join(pages)))
        assert all(f'Automated reference {i:02d}' in '\n'.join(pages) for i in [1,2]),pages
        r=click_prefix(r,f'promoGA_a_{dependency_group}_{page-1}_x_')
        assert body(r)==pages[page-1]
        r=click_prefix(r,'promoSegmentArchive_')
        assert sql(f"SELECT archived_at IS NOT NULL FROM customer_segments WHERE id={dependency_group}")=='1'
        assert sql(f"SELECT definition FROM customer_segments WHERE id={dependency_group}")==original
        assert sql("CHECKSUM TABLE discounts,broadcast_automations,send_list")==deps
        r=click_prefix(r,'promoAsk_segment_restore_')
        assert message('payment.promotions.restore_group_note') in body(r)
        r=click_prefix(r,'promoSegmentRestore_')
        assert sql(f"SELECT archived_at IS NULL FROM customer_segments WHERE id={dependency_group}")=='1'
        assert sql(f"SELECT definition FROM customer_segments WHERE id={dependency_group}")==original
        assert sql("CHECKSUM TABLE discounts,broadcast_automations,send_list")==deps
        cases.append('group_archive_complete_paginated_dependencies_restore_no_reactivation')
        # Old TEXT capacity must not become an arbitrary membership limit.
        r=tap(open_group('انتخاب بزرگ'),'conditions','add','customer_type','users')
        ids=list(range(8000000000,8000006500))
        for start in range(0,len(ids),300):
            r=tap(r,'numeric_add');r=submit(','.join(map(str,ids[start:start+300])))
        assert int(sql("SELECT OCTET_LENGTH(temp) FROM users WHERE userid=9001"))>65535
        r=tap(r,'confirm','back','save')
        assert json.loads(sql("SELECT payload FROM promotion_admin_drafts WHERE state='open' AND JSON_UNQUOTE(JSON_EXTRACT(payload,'$.title'))='انتخاب بزرگ'"))['definition']['ids']==ids
        cases.append('group_large_working_selection_exceeds_legacy_text_capacity')
        # 33,000 selected IDs per definition individually fit the prepared
        # statement limit, but the former combined query cannot. Include a
        # second fact page, equal-cardinality replacement and UNKNOWN.
        def sql_input(q):
            p=subprocess.run(['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--batch',DB],input=q,env=env,text=True,capture_output=True,timeout=45)
            assert p.returncode==0,p.stderr
        sql("UPDATE users SET date='0' WHERE userid=1003")
        sql_input("INSERT INTO users(userid,name,username,date,first_start) VALUES "+
            ','.join(f"({i},'Page fixture','','1700000000','sent')" for i in range(200000,204100))+";")
        ids=[1001,1002,1003,204099]+list(range(9100000000,9100032996))
        old={'kind':'all','conditions':[{'kind':'users','ids':ids},{'kind':'registered','operator':'at_least','days':1}]}
        old_json=json.dumps(old,separators=(',',':'))
        sql_input(f"INSERT INTO customer_segments(title,definition,revision) VALUES ('Large existing group','{old_json}',REPEAT('e',32));")
        large_id=int(sql("SELECT id FROM customer_segments WHERE title='Large existing group'"))
        r=run(callback=f'promoEdit_segment_{large_id}')
        r=tap(r,'name');r=submit('Large name only')
        r=tap(r,'preview')
        stats=state()['preview']['stats']
        assert stats=={'previous_count':3,'proposed_count':3,'added':0,'removed':0,'previous_unknown':1,'proposed_unknown':1},stats
        r=tap(r,'confirm')
        assert sql(f"SELECT title FROM customer_segments WHERE id={large_id}")=='Large name only'
        assert json.loads(sql(f"SELECT definition FROM customer_segments WHERE id={large_id}"))==old
        r=run(callback=f'promoEdit_segment_{large_id}')
        r=tap(r,'conditions','condition_0','selection','numeric_remove');r=submit('1002')
        r=tap(r,'numeric_add');r=submit('204098')
        r=tap(r,'confirm','back','preview')
        stats=state()['preview']['stats']
        assert stats=={'previous_count':3,'proposed_count':3,'added':1,'removed':1,'previous_unknown':1,'proposed_unknown':1},stats
        r=tap(r,'confirm')
        expected=[v for v in ids if v!=1002]+[204098]
        assert json.loads(sql(f"SELECT definition FROM customer_segments WHERE id={large_id}"))['conditions'][0]['ids']==expected
        cases.append('group_large_independent_predicates_preview_confirm_equal_delta_unknown')
        # Seed only the synthetic working input of a new group. The actual
        # preview, inspection, confirmation and persisted revision are
        # exercised through the production Telegram route. Numeric entry
        # batching is already covered above.
        r=open_group('Composed oversized fixture')
        a=[1001,1002]+list(range(200000,204100))+list(range(9200000000,9200028898))
        b=[1001,1003,1004]+list(range(9300000000,9300032997))
        assert len(a)==len(b)==33000
        composed={'kind':'any','conditions':[{'kind':'users','ids':a},
            {'kind':'all','conditions':[{'kind':'users','ids':b},{'kind':'registered','operator':'at_least','days':1}]}]}
        e=state();e['draft']['definition']=composed
        sql_input("UPDATE users SET temp='"+json.dumps(e,separators=(',',':'),ensure_ascii=False).replace("'","''")+"' WHERE userid=9001;")
        before=no_writes()
        r=tap(r,'preview')
        stats=state()['preview']['stats']
        assert stats['proposed_count']==4103 and stats['proposed_unknown']==1,stats
        expected=[1001,1002,1004]+list(range(200000,204100))
        def member_ids(r):return [int(k.split('_',1)[1]) for k in actions(r) if k.startswith('member_')]
        r=tap(r,'members')
        assert member_ids(r)==expected[:20],r
        r=tap(r,next(k for k in actions(r) if k.startswith('page_')))
        assert member_ids(r)==expected[20:40],r
        r=tap(r,'search');r=submit('۲۰۴۰۹۹')
        assert member_ids(r)==[204099],r
        r=tap(r,'search');r=submit('handle1004')
        assert member_ids(r)==[1004],r
        r=tap(r,'search');r=submit('1003')
        assert not member_ids(r),r
        r=tap(r,'back');assert 'confirm' in actions(r)
        assert_unchanged(before)
        r=tap(r,'confirm')
        composed_id=int(sql("SELECT id FROM customer_segments WHERE title='Composed oversized fixture'"))
        assert json.loads(sql(f"SELECT definition FROM customer_segments WHERE id={composed_id}"))==composed
        r=run(callback=f'promoGroupMembers_{composed_id}')
        assert member_ids(r)==expected[:20],r
        r=tap(r,'search');r=submit('Page fixture')
        assert member_ids(r)==list(range(200000,200020)),r
        cases.append('group_oversized_composition_preview_confirm_saved_members_search_and_keyset')
        r=tap(r,'back')
        # Real Telegram adapter: new condition stays in working state
        # until confirm, supports multiple operation kinds and NOT, and
        # preserves the unchanged condition on cancel/edit back.
        before=no_writes()
        r=tap(open_group('Advanced native history fixture'),'conditions','add','activity','rich_activity')
        r=tap(r,'rich_measure','rich_pick_count','rich_metrics','rich_pick_buy','rich_pick_renew','rich_done')
        r=tap(r,'rich_operator','rich_pick_between','rich_value');r=submit('۱\n۳')
        r=tap(r,'rich_period','rich_rolling');r=submit('90d')
        r=tap(r,'rich_list_plans','rich_ids');r=submit('1 2')
        r=tap(r,'rich_done','rich_confirm')
        rich={'kind':'activity','measure':'count','metrics':['buy','renew'],'operator':'between',
              'value':1,'upper':3,'period':{'kind':'rolling','seconds':90*86400},'scope':{'plans':[1,2]}}
        assert definition()==rich,definition()
        r=tap(r,'condition_0','negation')
        assert definition()==dict(rich,negated=True),definition()
        r=tap(r,'edit_rich','rich_measure','rich_pick_last_age','rich_back')
        assert definition()==dict(rich,negated=True),definition()
        r=tap(r,'back','back','preview')
        assert 'confirm' in actions(r),r
        assert_unchanged(before)
        r=tap(r,'confirm')
        saved=json.loads(sql("SELECT definition FROM customer_segments WHERE title='Advanced native history fixture'"))
        assert saved==dict(rich,negated=True),saved
        cases.append('group_advanced_native_form_multiselect_range_scope_not_cancel_confirm')
        # Verified recharge is another measure in the same condition
        # editor, with the same private draft and explicit save boundary.
        before=no_writes()
        r=tap(open_group('Verified recharge fixture'),'conditions','add','activity','rich_activity')
        r=tap(r,'rich_measure','rich_pick_sum','rich_metrics')
        assert actions(r)['rich_pick_credited_topup']['text']==message('payment.promotions.rich_metric_credited_topup')
        r=tap(r,'rich_pick_credited_topup','rich_done')
        assert not any(k.startswith('rich_list_') for k in actions(r)),r
        r=tap(r,'rich_payment_methods','rich_payment_toggle_manual_usdt','rich_payment_toggle_nowpayments','rich_done')
        r=tap(r,'rich_payment_networks','rich_payment_toggle_bep20','rich_done')
        r=tap(r,'rich_operator','rich_pick_at_least','rich_value');r=submit('۱۰۰۰۰۰')
        r=tap(r,'rich_period','rich_rolling');r=submit('30d')
        r=tap(r,'rich_confirm')
        verified={'kind':'activity','measure':'sum','metrics':['credited_topup'],'operator':'at_least',
                  'value':100000,'period':{'kind':'rolling','seconds':2592000},
                  'payment':{'methods':['manual_usdt','nowpayments'],'networks':['BEP20']}}
        assert definition()==verified,definition()
        r=tap(r,'back','preview')
        assert 'confirm' in actions(r) and state()['preview']['stats']['proposed_count']==0,r
        assert_unchanged(before)
        r=tap(r,'confirm')
        assert json.loads(sql("SELECT definition FROM customer_segments WHERE title='Verified recharge fixture'"))==verified
        cases.append('group_verified_recharge_shared_editor_preview_confirm')
        before=no_writes()
        r=tap(open_group('Full successful renewal fixture'),'conditions','add','activity','rich_activity')
        r=tap(r,'rich_measure','rich_pick_streak','rich_metrics')
        for metric in ('success_buy','success_manual_renew','success_auto_renew','success_volume','success_time'):
            assert actions(r)['rich_pick_'+metric]['text']==message('payment.promotions.rich_metric_'+metric)
        r=tap(r,'rich_pick_success_manual_renew','rich_pick_success_auto_renew','rich_done')
        r=tap(r,'rich_operator','rich_pick_at_least','rich_value');r=submit('۳')
        r=tap(r,'rich_period','rich_rolling');r=submit('90d')
        r=tap(r,'rich_payment_methods','rich_payment_toggle_wallet','rich_done')
        r=tap(r,'rich_payment_origins','rich_payment_toggle_wallet','rich_payment_toggle_automatic','rich_done')
        r=tap(r,'rich_gap');r=submit('7d')
        r=tap(r,'rich_calendar','rich_calendar_tz');r=submit('Asia/Tehran')
        r=tap(r,'rich_calendar_day_1','rich_calendar_day_7','rich_calendar_hours');r=submit('22:00-06:00')
        r=tap(r,'rich_calendar_done')
        # The calendar editor is a private working form; going back discards edits.
        r=tap(r,'rich_calendar','rich_calendar_day_3','rich_back')
        r=tap(r,'rich_confirm')
        full={'kind':'activity','measure':'streak','metrics':['success_manual_renew','success_auto_renew'],
              'operator':'at_least','value':3,'period':{'kind':'rolling','seconds':90*86400},
              'payment':{'methods':['wallet'],'origins':['wallet','automatic']},'max_gap_seconds':604800,
              'calendar':{'timezone':'Asia/Tehran','weekdays':[1,7],'start':79200,'end':21600}}
        assert definition()==full
        r=tap(r,'back','preview')
        assert 'confirm' in actions(r) and state()['preview']['stats']['proposed_count']==0,r
        assert_unchanged(before)
        r=tap(r,'confirm')
        assert json.loads(sql("SELECT definition FROM customer_segments WHERE title='Full successful renewal fixture'"))==full
        cases.append('group_full_success_shared_editor_preview_confirm')

        # Earlier lifecycle cases renamed/archived the original fixture.
        # Use an independent, currently active source group here.
        sql("""INSERT INTO customer_segments(title,definition,revision)
            VALUES ('Reference leaf fixture','{"kind":"users","ids":[1001]}',REPEAT('a',32))""")
        existing=int(sql("SELECT id FROM customer_segments WHERE title='Reference leaf fixture'"))
        before=no_writes()
        r=tap(open_group('Nested group fixture'),'conditions','add','segment_ref','rich_list_segments','rich_ids')
        r=submit(str(existing));r=tap(r,'rich_done','rich_confirm')
        assert definition()=={'kind':'segment_ref','segments':[existing]},definition()
        r=tap(r,'back','preview')
        assert state()['preview']['stats']['proposed_count']==1
        assert_unchanged(before)
        r=tap(r,'confirm')
        assert json.loads(sql("SELECT definition FROM customer_segments WHERE title='Nested group fixture'"))=={'kind':'segment_ref','segments':[existing]}
        cases.append('group_reference_real_editor_preview_confirm')



    return cases


if __name__=='__main__':
    print(json.dumps({'status':'PASS','scenarios':verify_groups(),'external_requests':0,'production_mutations':0}))
