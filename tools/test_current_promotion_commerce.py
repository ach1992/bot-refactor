#!/usr/bin/env python3
"""Real current Telegram admin/checkout routes, DB and financial journal.
No production data, network, or legacy checkout engine."""
import argparse
import itertools
import json
from pathlib import Path
import subprocess
from concurrent.futures import ThreadPoolExecutor
import database_fixture as owned
from test_current_customer_routes import DRIVER

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--run-disposable',required=True,action='store_true')
    ap.add_argument('--report',type=Path)
    args=ap.parse_args();cases=[]
    with owned.owned_database(ROOT/'database/current-schema.sql') as (w,env):
        def sql(q):return owned.sql_command(w,env,q,DB).strip()
        driver=w/'promotion-routes.php';driver.write_text(DRIVER)
        events=itertools.count(900000)
        def run(op,**kw):
            kw.setdefault('update_id',next(events))
            if op=='discount' and kw.get('callback','').startswith(('dsc_','dsr_')) and 'message_id' not in kw:
                h=kw['callback'][4:]
                assert all(c in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in h)
                mid=sql(f"SELECT r.message_id FROM payment_message_refs r JOIN pays p ON p.id=r.pay_row_id WHERE p.hash_id='{h}' AND p.user_id={int(kw.get('actor',2001))} AND r.purpose='selector' AND r.retired_reason IS NULL ORDER BY r.id DESC LIMIT 1")
                if mid:kw['message_id']=int(mid)
            result=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**kw))],env=env,text=True,capture_output=True,timeout=25)
            assert result.returncode==0,(op,kw,result.stdout[-3000:],result.stderr[-3000:])
            return json.loads(result.stdout)
        def buttons(r):
            return [b['callback_data'] for e in r['events'] if e[0] in ('send','edit') and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        def admin(**kw):return run('promotion_admin',actor=kw.pop('actor',9001),**kw)
        def next_button(r,suffix):return next(x for x in buttons(r) if x.endswith('_'+suffix))
        def field(r,name,value):
            prompt=admin(callback=next_button(r,name))
            assert prompt['user']['step']=='promoEdit',prompt
            r=admin(text=value)
            assert any(b.startswith('promoE_') for b in buttons(r)),(name,value,r)
            return r
        def open_edit(mode,id=0):return admin(callback=f'promoEdit_{mode}_{id}')
        def save(r):return admin(callback=next_button(r,'save'))
        def enable(r):return admin(callback=next(b for b in buttons(r) if b.startswith('promoState_enable_')))
        def latest(uid=2001):
            pid,h,price=sql(f"SELECT id,hash_id,price FROM pays WHERE user_id={uid} ORDER BY id DESC LIMIT 1").split('\t')
            return int(pid),h,int(price)
        def draft(uid=2001,callback='selectPlan7_1_none'):
            r=run('standard',actor=uid,callback=callback)
            pid,h,p=latest(uid)
            assert 'pw_'+h in buttons(r),(r,pid)
            return r,pid,h,p
        def policy(pid):
            return json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={pid}"))
        def fund(h,uid=2001,**kw):return run('wallet',actor=uid,hash=h,**kw)['events'][0]
        def q(op):return json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={op}"))['request']
        def rule_config(routes,stack=False,**kw):return json.dumps(dict(routes=routes,stack=stack,**kw),separators=(',',':'))
        def campaign(name,config,amount=0,kind='amount',priority=0,remaining=-1,limit=-1,start='0',end='NULL',active=1):
            sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,is_active,starts_at,ends_at,priority) VALUES ('{name}','campaign','{name}','{config}','{kind}',{amount},0,{remaining},{limit},{active},{start},{end},{priority})")
            return int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
        state=dict(sellState='on',walletState='on',remark='digits',agencyState='on',agencyPlanDiscount='off',plandelkhahState='on',gbPrice=10,dayPrice=20,individualExistence='on',renewAccountState='on',increaseTimeState='on',increaseVolumeState='on',cartToCartState='on')
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','"+json.dumps(state)+"'),('PAYMENT_KEYS','{\"bankAccount\":\"fixture-bank\",\"holderName\":\"fixture-holder\"}') ON DUPLICATE KEY UPDATE value=VALUES(value)")
        for uid,agent,staff in [(2001,0,0),(2002,1,0),(2003,0,1)]:
            sql(f"""INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000',{staff},{agent},'{{"normal":0}}','sent')""")
        sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_2003','support')")
        sql("""INSERT INTO server_categories(id,title,parent,active) VALUES (1,'Category',0,1);
            INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (2,'Server','100','fixture','',1,1);
            INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled)
            VALUES (2,'https://fixture.invalid','pasarguard','fixture','fixture',2,REPEAT('a',32),'5.5.1',1);
            INSERT INTO server_plans(id,catid,server_id,title,days,volume,price,descr,active,date,provider_group_ids)
            VALUES (7,1,2,'Plan',30,2,100,'description',1,'fixture','[1]');""")
        home=admin(callback='promoHome')
        assert set(buttons(home))=={'discount_codes','promoList_campaign_0','promoList_segment_0','promoList_report_0','managePanel'},home
        assert not any(b.startswith('promoE_') for b in buttons(admin(actor=2003,callback='promoEdit_campaign_0')))
        r=open_edit('segment')
        r=field(r,'title','Target customers')
        r=field(r,'definition','ANY\nusers 2001,2002\nwallet >= 2000000\nEND')
        r=admin(callback=next_button(r,'preview'))
        assert '2' in r['events'][-1][1],r
        r=save(r)
        sid=int(sql("SELECT id FROM customer_segments WHERE title='Target customers'"))
        assert sid>0 and r['user']['step']=='none',r
        cases.append('actual_admin_group_builder_nested_conditions_and_permissions')
        r=open_edit('campaign')
        old=next_button(r,'title')
        r=field(r,'title','Winter gift')
        original_editor=sql("SELECT temp FROM users WHERE userid=9001")
        stale=admin(callback=old)
        assert sql("SELECT temp FROM users WHERE userid=9001")==original_editor,stale
        r=field(r,'money','20%')
        r=field(r,'volume','2x')
        r=field(r,'days','+5')
        r=field(r,'segments',str(sid))
        r=field(r,'plans','7')
        r=field(r,'remaining','2')
        r=field(r,'stack','yes')
        r=field(r,'end','3d')
        r=admin(callback=next_button(r,'preview'))
        r=save(r)
        rid=int(sql("SELECT id FROM discounts WHERE title='Winter gift'"))
        assert rid>0 and sql(f"SELECT is_active,enabled_at IS NULL FROM discounts WHERE id={rid}")=='0\t1',r
        assert any(b.startswith('promoState_enable_') for b in buttons(r)),r
        r=enable(r);assert sql(f"SELECT is_active,enabled_at IS NOT NULL FROM discounts WHERE id={rid}")=='1\t1',r
        cases.append('actual_admin_campaign_draft_preview_explicit_enable_and_stale_editor')
        r,pid,h,price=draft()
        assert price==80 and policy(pid)['campaign']['id']==rid and policy(pid)['campaign']['volume']==4 and policy(pid)['campaign']['days']==35,(r,policy(pid))
        assert 'Winter gift' in r['events'][-1][1] and '35' in r['events'][-1][1],r
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('stack-code','amount',10,0,3,-1)")
        cid=int(sql("SELECT id FROM discounts WHERE hash_id='stack-code'"))
        run('discount',callback='dsc_'+h)
        denied=run('discount',text='stack-code')
        assert latest()[2]==80 and policy(pid).get('discounts') is None,denied
        # Configure the same coupon using its actual advanced editor.
        r=open_edit('coupon',cid);r=field(r,'stack','yes');r=save(r)
        assert json.loads(sql(f"SELECT rule_config FROM discounts WHERE id={cid}"))['stack'] is True,r
        run('discount',callback='dsc_'+h)
        applied=run('discount',text='stack-code')
        _,h,price=latest()
        assert price==70 and 'pw_'+h in buttons(applied),applied
        assert sql("SELECT COUNT(*) FROM discount_redemptions")=='0'
        result=fund(h)[1];assert result['status']=='funded',result;op=result['operation']
        assert (q(op)['price'],q(op)['days'],q(op)['volume'])==(70,35,4),q(op)
        assert sql(f"SELECT GROUP_CONCAT(state ORDER BY discount_id) FROM discount_redemptions WHERE service_operation_id={op}")=='consumed,consumed'
        assert fund(h)[1]['status']=='already_funded'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='1'
        rep=run('promotion_report',rule=rid)['events'][0][1]
        assert (rep['funded'],rep['paid'],rep['saving'],rep['recorded'],rep['unknown'])==(1,70,20,0,0),rep
        assert rep['volume']==2 and rep['days']==5
        cases.append('actual_checkout_stacked_coupon_campaign_one_funding_and_report')
        rv=admin(callback=f'promoReport_{rid}')
        assert any(b==f'promoReportFilter_{rid}' for b in buttons(rv)),rv
        admin(callback=f'promoReportFilter_{rid}')
        rv=admin(text='route=standard server=2 plan=7 last=7')
        assert rv['user']['step']=='none' and any(b==f'promoReportFilter_{rid}' for b in buttons(rv)),rv
        cases.append('campaign_actual_report_filters')
        # Original no-effect resolution restores both rule allocations once.
        rr=run('discount_refund_fixture',operation=op)['events'][0][1]
        assert rr['status']=='refunded' and rr['retained']==0,rr
        assert sql(f"SELECT GROUP_CONCAT(state ORDER BY discount_id) FROM discount_redemptions WHERE service_operation_id={op}")=='restored,restored'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='2'
        rep=run('promotion_report',rule=rid)['events'][0][1]
        assert (rep['restored'],rep['refunded'],rep['net'],rep['unknown'])==(1,70,0,0),rep
        # Set the remaining count through the actual CAS editor so the last
        # slot test below still has precisely one reservation available.
        r=open_edit('campaign',rid);r=field(r,'remaining','1');r=save(r)
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='1',r
        assert sql(f"SELECT CONCAT(kind,':',amount,':',previous_remaining) FROM discount_allowance_adjustments WHERE discount_id={rid}")=='remaining_edit:1:2'
        cases.append('campaign_full_refund_restores_both_rules_and_remaining_edit')

        # Last slot: two actors see the quote but only one original holds it.
        a=draft(2001);b=draft(2002,'selectPlan7_1_one')
        assert a[3]==b[3]==80,(a,b)
        def issue(item,uid):
            return run('discount_issue_fixture',actor=uid,pay=item[1],hash=item[2])['events'][0]
        with ThreadPoolExecutor(2) as pool:
            results=[f.result() for f in [pool.submit(issue,a,2001),pool.submit(issue,b,2002)]]
        assert sum(x==['issue','issued'] for x in results)==1,results
        winner=a if results[0]==['issue','issued'] else b;uid=2001 if winner is a else 2002
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={rid} AND state='held'")=='1'
        pause=admin(callback=f'promoView_campaign_{rid}')
        admin(callback=next(x for x in buttons(pause) if x.startswith('promoState_pause_')))
        assert sql(f"SELECT is_active FROM discounts WHERE id={rid}")=='0'
        assert issue(winner,uid)==['issue','issued']
        cases.append('campaign_last_slot_concurrent_hold_and_pause_preserves_issued')
        # Changing the group revision invalidates an old enable button,
        # even if the new definition happens to admit the same people.
        preview=admin(callback=f'promoView_campaign_{rid}')
        enable_cb=next(x for x in buttons(preview) if x.startswith('promoState_enable_'))
        r=open_edit('segment',sid);r=field(r,'title','Updated customers');save(r)
        admin(callback=enable_cb)
        assert sql(f"SELECT is_active FROM discounts WHERE id={rid}")=='0'
        r=admin(callback=f'promoView_campaign_{rid}');enable(r)
        assert sql(f"SELECT is_active FROM discounts WHERE id={rid}")=='1'
        r=admin(callback=f'promoView_campaign_{rid}')
        r=admin(callback=next(x for x in buttons(r) if x.startswith('promoAsk_campaign_end_')))
        r=admin(callback=next(x for x in buttons(r) if x.startswith('promoState_end_')))
        assert sql(f"SELECT ended_at IS NOT NULL AND is_active=0 FROM discounts WHERE id={rid}")=='1'
        r=admin(callback=next(x for x in buttons(r) if x.startswith('promoAsk_campaign_archive_')))
        r=admin(callback=next(x for x in buttons(r) if x.startswith('promoState_archive_')))
        assert sql(f"SELECT archived_at IS NOT NULL FROM discounts WHERE id={rid}")=='1'
        # Archiving never destroys an already issued reservation.
        assert issue(winner,uid)==['issue','issued']
        clock=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={winner[1]}"))+3600
        assert run('discount_expire_fixture',pay=winner[1],clock=clock)['events'][0]==['expire',True]
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={winner[1]}) AND discount_id={rid}")=='released'
        cases.append('campaign_segment_revision_resume_end_archive_and_original_expiry')

        # Expired, future, exhausted and higher-priority ineligible candidates
        # cannot suppress the next eligible one. Stable equal priority ID tie.
        config=rule_config(['standard'],volume={'kind':'fixed','value':1})
        campaign('future',config,priority=100,start='UNIX_TIMESTAMP()+3600')
        campaign('expired',config,priority=99,start='1',end='UNIX_TIMESTAMP()-1')
        campaign('exhausted',config,priority=98,remaining=0)
        campaign('other-target',rule_config(['standard'],scope={'plans':[999]},volume={'kind':'fixed','value':1}),priority=97)
        low=campaign('tie-first',config,priority=10)
        campaign('tie-second',rule_config(['standard'],volume={'kind':'fixed','value':2}),priority=10)
        r,pid,h,price=draft()
        assert policy(pid)['campaign']['id']==low and price==100 and policy(pid)['campaign']['volume']==3
        sql(f"UPDATE discounts SET is_active=0 WHERE id={low}")
        assert fund(h,expect_denied=True)==['denied','discount_quote_changed']
        cases.append('campaign_priority_schedule_capacity_scope_and_no_silent_reprice')
        sql("UPDATE discounts SET is_active=0 WHERE rule_mode='campaign'")
        z=campaign('free-campaign',rule_config(['standard']),amount=100,remaining=1)
        r,pid,h,price=draft()
        assert price==0 and 'pw_'+h in buttons(r),r
        op=fund(h)[1]['operation']
        assert q(op)['price']==0 and sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={op}")=='1'
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={z}")=='consumed'
        cases.append('campaign_full_saving_zero_money_commercial_order')
        sql("UPDATE discounts SET is_active=0 WHERE rule_mode='campaign'")
        custom=campaign('custom-only',rule_config(['custom'],days={'kind':'fixed','value':2},volume={'kind':'fixed','value':3}),amount=20,kind='percent')
        sql("""UPDATE users SET discount_percent='{"normal":25}' WHERE userid=2002""")
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_one' WHERE userid=2002")
        r=run('catalogue',actor=2002,text='campaign12345')
        pid,h,price=latest(2002);assert price==49,(price,r)
        assert policy(pid)['campaign']['base']==61 and policy(pid)['campaign']['id']==custom
        op=fund(h,2002)[1]['operation']
        assert (q(op)['price'],q(op)['volume'],q(op)['days'],q(op)['variant'])==(49,5,5,'custom')
        assert draft()[3]==100
        cases.append('campaign_custom_agent_price_stage_and_route_exclusion')
        r=admin(callback='promoSearch_campaign')
        assert r['user']['step']=='promoEdit'
        r=admin(text='custom-only')
        found=[b for b in buttons(r) if b.startswith('promoView_campaign_')]
        assert found==[f'promoView_campaign_{custom}'],found
        admin(callback='promoSearch_campaign')
        r=admin(text='%')
        assert not any(b.startswith('promoView_campaign_') for b in buttons(r)),r
        r=admin(callback='promoList_campaign_0')
        assert r['user']['step']=='none'
        cases.append('campaign_search_literal_term_and_current_editor')


    result=dict(status='PASS',complete=True,cases=len(cases),scenarios=cases,external_requests=0,production_mutations=0)
    if args.report:args.report.write_text(json.dumps(result))
    print(json.dumps(result))

if __name__=='__main__':main()
