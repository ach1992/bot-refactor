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
        sql("INSERT INTO users(userid,name,username,refcode,date,first_start) VALUES "+','.join(
            f"({i},'Selected fixture {i}','handle{i}','0','1700000000','sent')" for i in range(1002,1030)))
        sql("INSERT INTO server_info(id,title,ucount,remark,flag,active) VALUES (1,'Fixture server','10','','',1),(2,'Fixture server','10','','',1);"
            "INSERT INTO server_categories(id,title,active) VALUES (1,'Fixture category',1);"
            "INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date) VALUES (1,1,1,'Fixture plan',86400,1073741824,1000,'',1,'fixture')")
        # An exact old session and pre-existing saved draft survive the
        # schema transition byte for byte. No automatic snapshot rewrite.
        sql("ALTER TABLE users MODIFY COLUMN temp TEXT DEFAULT NULL")
        sql("UPDATE users SET temp='legacy-session-value' WHERE userid=9002")
        sql("""INSERT INTO promotion_admin_drafts(draft_key,revision,actor,actor_row_id,mode,payload)
            SELECT REPEAT('a',32),REPEAT('b',32),userid,id,'segment',
            '{"mode":"segment","id":null,"revision":null,"title":"Legacy saved group","definition":{"kind":"everyone"}}'
            FROM users WHERE userid=9001""")
        sql("""INSERT INTO customer_segments(title,definition,revision) VALUES ('Existing group','{"kind":"users","ids":[1001]}',REPEAT('c',32))""")
        old_drafts=sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")
        sql("\n".join(statements()))
        assert sql("SELECT DATA_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='temp'")=='longtext'
        assert sql("SELECT temp FROM users WHERE userid=9002")=='legacy-session-value'
        assert sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")==old_drafts
        # A repeated/unexpected baseline must not run the ALTER.
        guard=subprocess.run(['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--batch',DB],input="\n".join(statements()),env=env,text=True,capture_output=True,timeout=15)
        assert guard.returncode!=0 and 'customer_group_252_temp_baseline' in guard.stderr,guard.stderr
        assert sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")==old_drafts
        cases.append('group_schema_widen_preserves_existing_sessions_drafts_and_definitions')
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
                r=tap(r,'servers','toggle_1','toggle_2','confirm','categories','toggle_1','confirm','plans','toggle_1','confirm')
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
        # A saved prior-format snapshot is still resumable and can be
        # explicitly re-saved; its original key and live data remain intact.
        r=run(callback='promoGroupDrafts');r=tap(r,'draft_'+'a'*32,'resume')
        assert definition()=={'kind':'everyone'}
        assert state()['saved_revision']=='b'*32
        r=tap(r,'name');r=submit('Legacy saved group updated');r=tap(r,'save')
        assert sql("SELECT revision FROM promotion_admin_drafts WHERE draft_key=REPEAT('a',32)")!='b'*32
        assert json.loads(sql("SELECT payload FROM promotion_admin_drafts WHERE draft_key=REPEAT('a',32)"))['title']=='Legacy saved group updated'
        assert sql("SELECT COUNT(*) FROM customer_segments")=='1'
        cases.append('group_existing_draft_migration_resume_explicit_resave')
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
        r=tap(r,'selected','search');r=submit('1234567890')
        assert set(a for a in actions(r) if a.startswith('toggle_'))=={'toggle_1234567890'}
        r=tap(r,'toggle_1234567890');assert not any(a.startswith('toggle_') for a in actions(r))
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
        # Old TEXT capacity must not become an arbitrary membership limit.
        r=tap(open_group('انتخاب بزرگ'),'conditions','add','customer_type','users')
        ids=list(range(8000000000,8000006500))
        for start in range(0,len(ids),300):
            r=tap(r,'numeric_add');r=submit(','.join(map(str,ids[start:start+300])))
        assert int(sql("SELECT OCTET_LENGTH(temp) FROM users WHERE userid=9001"))>65535
        r=tap(r,'confirm','back','save')
        assert json.loads(sql("SELECT payload FROM promotion_admin_drafts WHERE state='open' AND JSON_UNQUOTE(JSON_EXTRACT(payload,'$.title'))='انتخاب بزرگ'"))['definition']['ids']==ids
        cases.append('group_large_working_selection_exceeds_legacy_text_capacity')
    return cases


if __name__=='__main__':
    print(json.dumps({'status':'PASS','scenarios':verify_groups(),'external_requests':0,'production_mutations':0}))
