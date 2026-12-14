#!/usr/bin/env python3
"""Current consumer regression for content ownership, catalogue and checkout UI.

All actual route source is used against disposable MariaDB. The Telegram
transport is an in-process recording double; no external network or secrets.
"""
from rich_presentation_fixture import promotion_section_group
from catalog_fixture import message as catalog_message
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import time

import database_fixture as owned
from database_fixture import sql_command

from customer_route_driver import ROOT, DB, write_route_driver
from payment_policy_fixture import canonical_states, canonical_override, sql_value


def check_custom_rate_settings(sql, run):
    prefix='plans.administration.edit_custom_plan.'
    unset=catalog_message('instance_content.unset')
    toman=catalog_message('labels.currency_toman_suffix')
    before=sql("SELECT value FROM setting WHERE type='BOT_STATES'")
    for state,volume,days,status in [
        (dict(plandelkhahState='on',gbPrice=None,dayPrice=20),unset,'20'+toman,'incomplete'),
        (dict(plandelkhahState='on',gbPrice=0,dayPrice=0),'0'+toman,'0'+toman,'configured'),
        (dict(plandelkhahState='on',gbPrice=-1,dayPrice='bad'),unset,unset,'incomplete'),
        (dict(plandelkhahState='off',gbPrice=10,dayPrice=20),'10'+toman,'20'+toman,'disabled'),
    ]:
        r=run('plan_admin',actor=9001,callback='editCustomPlan',stale_state=state)
        assert len(r['events'])==1,r
        event=r['events'][0]
        assert event[:2]==['edit',catalog_message(prefix+'summary',volume=volume,days=days,
            status=catalog_message(prefix+status))],r
        assert [[b['callback_data'] for b in row] for row in json.loads(event[2])['inline_keyboard']]==[
            ['editCustomgbPrice','editCustomdayPrice'],['backplan']],r
        assert sql("SELECT value FROM setting WHERE type='BOT_STATES'")==before
    return ['custom_rate_settings_explain_unset_zero_invalid_and_disabled']


def check_plan_metadata_editors(sql, run):
    """Actual plan routes: exact wire, existing numeric conversion and state."""
    prefix='plans.administration.edit_custom_plan.'
    saved=catalog_message(prefix+'message.43afd491f6')
    details=catalog_message(prefix+'message.06d5c646c1')
    invalid=catalog_message(prefix+'message.923b819fc4')
    cancel=catalog_message('legacy_buttons.cancel')
    saved_wire=['send',saved,'{"remove_keyboard":true}','HTML']
    def assert_success(r, actor, plan):
        assert len(r['events'])==2 and r['events'][0]==saved_wire and r['user']['step']=='none',r
        event=r['events'][1]
        assert event[:2]==['send',details] and event[3]=='HTML',r
        # Compare the complete emitted keyboard with the actual ordinary
        # detail route, not a second implementation or an empty fixture card.
        ordinary=run('plan_admin',actor=actor,callback=f'planDetails{plan}')
        assert ordinary['events']==[['edit',details,event[2],'HTML',81]],ordinary
        rows=json.loads(event[2])['inline_keyboard']
        assert rows[0][0]=={'text':sql(f'SELECT title FROM server_plans WHERE id={plan}'),
                           'callback_data':f'wizwizplanname{plan}'},r
        price=int(sql(f'SELECT price FROM server_plans WHERE id={plan}'))
        assert rows[1][0]=={'text':f'{price:,}'+catalog_message('labels.currency_toman_suffix'),
                           'callback_data':f'wizwizplanrial{plan}'},r
        assert any(b['callback_data']==f'wizwizplaneditdes{plan}' for row in rows for b in row),r
    baseline=sql('SELECT * FROM server_plans ORDER BY id')
    unrelated=sql('SELECT * FROM server_plans WHERE id<>7 AND id<>8 ORDER BY id')
    # Actual callback opens the original historical identifier. The existing
    # prefix matching (including leading zeros and suffix) must remain valid.
    for selector,prompt,text,column,value in (
        ('wizwizplanname007_legacy','message.0253b1982e','Fixture changed plan','title','Fixture changed plan'),
        ('wizwizplaneditdes7','message.090fe8ddfd','Description <&> fixture','descr','Description <&> fixture'),
        ('wizwizplanrial7','message.031fdf541a','-12.75','price','-12'),
    ):
        sql("UPDATE users SET step='none',temp=NULL WHERE userid=9001")
        r=run('plan_admin',actor=9001,callback=selector)
        assert r['user']['step']==selector and len(r['events'])==1,r
        event=r['events'][0]
        assert event[0:2]==['send',catalog_message(prefix+prompt)] and event[3]=='HTML',r
        assert json.loads(event[2])=={'keyboard':[[cancel]],'resize_keyboard':True},r
        r=run('plan_admin',actor=9001,text=text)
        assert_success(r,9001,7)
        assert sql(f'SELECT {column} FROM server_plans WHERE id=7')==value,r
    # Invalid price is retryable; same-value save is still a normal completion.
    sql("UPDATE users SET step='wizwizplanrial7',temp=NULL WHERE userid=9001")
    before=sql('SELECT * FROM server_plans ORDER BY id')
    r=run('plan_admin',actor=9001,text='invalid price')
    assert r['events']==[['send',invalid,None,'HTML']] and r['user']['step']=='wizwizplanrial7',r
    assert sql('SELECT * FROM server_plans ORDER BY id')==before
    r=run('plan_admin',actor=9001,callback='wizwizch',text='123')
    assert not r['events'] and r['user']['step']=='wizwizplanrial7',r
    r=run('plan_admin',actor=9001,text=cancel)
    assert not r['events'] and r['user']['step']=='wizwizplanrial7',r
    r=run('plan_admin',actor=9001,text='-12')
    assert_success(r,9001,7)
    assert sql('SELECT * FROM server_plans ORDER BY id')==before
    sql("UPDATE users SET step='wizwizplanrial7',temp=NULL WHERE userid=9001")
    r=run('plan_admin',actor=9001,text='1e2')
    assert_success(r,9001,7)
    assert sql('SELECT price FROM server_plans WHERE id=7')=='100'
    before=sql('SELECT * FROM server_plans ORDER BY id')
    # Missing plan must not consume the actor editor or emit success.
    for selector in ('wizwizplanname999999','wizwizplaneditdes999999','wizwizplanrial999999'):
        sql(f"UPDATE users SET step='{selector}',temp=NULL WHERE userid=9001")
        r=run('plan_admin',actor=9001,text='123')
        assert not r['events'] and r['user']['step']==selector,r
        assert sql('SELECT * FROM server_plans ORDER BY id')==before
    sql("UPDATE users SET step='none',temp=NULL WHERE userid=9001")
    # A committed local metadata change can have no renderable provider
    # detail. Preserve the success/alert ordering and already committed write.
    server=sql('SELECT server_id FROM server_plans WHERE id=7')
    sql("UPDATE server_plans SET server_id=999999 WHERE id=7; UPDATE users SET step='wizwizplanname7',temp=NULL WHERE userid=9001")
    r=run('plan_admin',actor=9001,text='Saved without detail')
    assert r['events']==[saved_wire,['alert',catalog_message(prefix+'alert.756c3005d3')]] and r['user']['step']=='none',r
    assert sql('SELECT title FROM server_plans WHERE id=7')=='Saved without detail'
    sql(f'UPDATE server_plans SET server_id={int(server)} WHERE id=7')
    # Current manager can edit an inactive plan; role loss denies all fields.
    sql("UPDATE setting SET value='manager' WHERE type='ADMIN_ROLE_2003'; UPDATE users SET step='wizwizplaneditdes8',temp=NULL WHERE userid=2003")
    r=run('plan_admin',actor=2003,text='Inactive plan description')
    assert_success(r,2003,8)
    assert sql("SELECT CONCAT(active,':',descr) FROM server_plans WHERE id=8")=='0:Inactive plan description'
    sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_2003'")
    before=sql('SELECT * FROM server_plans ORDER BY id')
    for selector in ('wizwizplanname7','wizwizplaneditdes7','wizwizplanrial7'):
        sql(f"UPDATE users SET step='{selector}',temp=NULL WHERE userid=2003")
        r=run('plan_admin',actor=2003,text='123')
        assert r['user']['step']==selector and not any(e[:2]==['send',saved] for e in r['events']),r
        assert sql('SELECT * FROM server_plans ORDER BY id')==before
    sql("UPDATE users SET step='none',temp=NULL WHERE userid=2003; UPDATE server_plans SET title='Plan 7',price=100,descr='description' WHERE id=7; UPDATE server_plans SET descr='description' WHERE id=8")
    assert sql('SELECT * FROM server_plans WHERE id<>7 AND id<>8 ORDER BY id')==unrelated
    assert sql('SELECT * FROM server_plans ORDER BY id')==baseline
    # Back is a single edit, with the original catalog and navigation.
    r=run('plan_admin',actor=9001,callback='backplan')
    assert len(r['events'])==1,r
    event=r['events'][0]
    assert event[0:2]==['edit',catalog_message('plans.administration.backplan.msg.20bb3eca34')] and event[3:]==[None,81],r
    keys=json.loads(event[2])['inline_keyboard']
    callbacks=[b['callback_data'] for row in keys for b in row]
    assert callbacks[-6:]==['wizwizch','addManagedPlan','volumePlanSettings','dayPlanSettings','editCustomPlan','managePanel'],r
    assert sql('SELECT * FROM server_plans ORDER BY id')==baseline
    return ['plan_metadata_exact_prompt_and_completion_wire',
            'plan_metadata_numeric_and_retry_parity',
            'plan_metadata_missing_target_preserves_editor',
            'plan_metadata_committed_save_with_unavailable_details',
            'plan_metadata_manager_inactive_and_revoked_role',
            'plan_back_single_edit_and_no_plan_mutation']


def check_shared_commerce_operations(sql, run):
    """Exact source-real wire and persistence for the four consolidated operations."""
    from customer_route_fixture import seed, STATE
    seed(sql)
    sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','manager')")
    report={}
    fixture_started=int(time.time())
    cancel=catalog_message('legacy_buttons.cancel')
    def wire(rows):
        return json.dumps(rows,ensure_ascii=True,separators=(',',':')).replace('/','\\/')
    cancel_keys=wire({'keyboard':[[cancel]],'resize_keyboard':True})
    def state(**kw):
        sql("UPDATE setting SET value='"+json.dumps(dict(STATE,**kw))+"' WHERE type='BOT_STATES'")
    def editor(actor,step,temp=None):
        sql("UPDATE users SET step='"+step+"',temp="+("NULL" if temp is None else "'"+json.dumps(temp,separators=(',',':'))+"'")+f" WHERE userid={actor}")
    def capture(name,r,actor):
        current=sql(f'SELECT step FROM users WHERE userid={actor}')
        assert r['user']['step']==current,(name,r,current)
        stored=sql(f'SELECT temp FROM users WHERE userid={actor}')
        temp=None if stored=='NULL' else json.loads(stored)
        if isinstance(temp,dict) and 'opened_at' in temp:
            assert type(temp['opened_at']) is int and fixture_started<=temp['opened_at']<=int(time.time()),(name,temp)
            temp=dict(temp,opened_at='verified_fixture_time')
        report[name]={'result':r,'temp':temp}
    def commercial():
        return [sql(q) for q in ('SELECT * FROM pays ORDER BY id','SELECT * FROM service_operations ORDER BY id',
            'SELECT * FROM wallet_entries ORDER BY id','SELECT * FROM server_plans ORDER BY id',
            'SELECT userid,wallet,is_agent,discount_percent FROM users ORDER BY userid')]
    original= commercial()
    start='selectCustomePlan7_1_none'
    gb='selectCustomPlanGB7_1_none'
    day='selectCustomPlanDay7_1_2_none'
    name='enterCustomPlanName7_1_2_3_none'
    for mode,actor in [('none',2001),('one',2002)]:
        editor(actor,'none')
        callback=f'selectCustomePlan7_1_{mode}'
        r=run('catalogue',actor=actor,callback=callback,record_delete=True)
        expected=catalog_message('legacy_messages.customer_custome_plan_volume').replace('VOLUME-PRICE','10')
        assert r['events']==[['send',expected,cancel_keys,'HTML'],['delete']] and r['user']['step']==f'selectCustomPlanGB7_1_{mode}',r
        capture('custom_open_'+mode,r,actor)
        editor(actor,'none')
        r=run('catalogue',actor=actor,callback=callback,record_delete=True,send_result=None)
        assert r['events']==[['send',expected,cancel_keys,'HTML']] and r['user']['step']==f'selectCustomPlanGB7_1_{mode}',r
        capture('custom_unacknowledged_'+mode,r,actor)
    editor(2001,'none')
    for label,callback in [('missing','selectCustomePlan999_1_none'),('category','selectCustomePlan7_999_none'),
                           ('nonagent','selectCustomePlan7_1_one')]:
        r=run('catalogue',callback=callback)
        assert r['events']==[['alert',catalog_message('purchase.catalogue.alert.67fda139df'),True]] and r['user']['step']=='none',r
        capture('custom_open_'+label,r,2001)
    state(sellState='off')
    r=run('catalogue',callback=start);assert not r['events'] and r['user']['step']=='none',r
    capture('custom_sale_closed',r,2001)
    state()
    for step,kind in [(gb,'gb'),(day,'day')]:
        prefix='purchase.catalogue.message.'
        for label,value,message in [('nonnumeric','abc','ef774be0a5'),('zero','0','05308dd049'),
            ('negative','-2','05308dd049'),('decimal','1.0','bf8ff96ef3' if kind=='gb' else '3fbe481726'),
            ('leading_zero','02','b989e71b4f'),('exponent','2e1',None),('space',' 2',None),('plus','+2',None),
            ('overflow','99999999999999999999999999999',None),('cancel',cancel,None)]:
            editor(2001,step)
            r=run('catalogue',text=value)
            assert r['events']==([['send',catalog_message(prefix+message),None,'HTML']] if message else []) and r['user']['step']==step,(kind,label,r)
            capture('custom_'+kind+'_'+label,r,2001)
        r=run('catalogue',callback='wizwizch',text='2')
        assert not r['events'] and r['user']['step']==step,r
        capture('custom_'+kind+'_callback_text',r,2001)
        r=run('catalogue',text='2',chat_type='group')
        assert not r['events'] and r['user']['step']==step,r
        capture('custom_'+kind+'_group',r,2001)
        sql('UPDATE server_plans SET active=0 WHERE id=7')
        r=run('catalogue',text='2')
        assert not r['events'] and r['user']['step']==step,r
        capture('custom_'+kind+'_inactive',r,2001)
        sql('UPDATE server_plans SET active=1 WHERE id=7')
        state(plandelkhahState='off')
        r=run('catalogue',text='2')
        assert not r['events'] and r['user']['step']==step,r
        capture('custom_'+kind+'_disabled',r,2001)
        state()
    editor(2001,gb)
    r=run('catalogue',text='2')
    assert r['events']==[['send',catalog_message('legacy_messages.customer_custome_plan_day').replace('DAY-PRICE','20'),cancel_keys,'HTML']] and r['user']['step']==day,r
    capture('custom_volume_success',r,2001)
    r=run('catalogue',text='3')
    assert r['events']==[['send',catalog_message('legacy_messages.customer_custome_plan_name'),cancel_keys,'HTML']] and r['user']['step']==name,r
    capture('custom_days_success',r,2001)
    r=run('catalogue',text='invalid')
    assert r['events']==[['send',catalog_message('legacy_messages.incorrect_config_name'),None,'HTML']] and r['user']['step']==name,r
    capture('custom_invalid_name',r,2001)
    editor(2001,'enterCustomPlanName7_999_2_3_none')
    r=run('catalogue',text='valid123')
    assert r['events']==[['alert',catalog_message('purchase.catalogue.alert.10fd7f4fa9'),True]] and r['user']['step']=='enterCustomPlanName7_999_2_3_none',r
    capture('custom_name_wrong_category',r,2001)
    assert commercial()==original,'custom route changed commercial state before name admission'
    editor(2001,'none')
    original_discounts=sql('SELECT * FROM discounts ORDER BY id')
    for actor in (9001,9002):
        editor(actor,'none')
        r=run('promotion_admin',actor=actor,callback='promoEdit_coupon_0',update_id=201)
        assert r['user']['step']=='promoEdit',r
        r=run('promotion_admin',actor=actor,text='fixture_new_'+str(actor),update_id=202)
        def buttons(result):
            return [b['callback_data'] for e in result['events'] if e[0] in ('send','edit') and e[2]
                    for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        r=run('promotion_admin',actor=actor,callback=next(c for c in buttons(r) if c.endswith('_group_conditions')),update_id=203)
        open_eligibility=next(c for c in buttons(r) if c.endswith('_section_eligibility'))
        r=run('promotion_admin',actor=actor,callback=open_eligibility,update_id=204)
        assert any(c.endswith('_confirm_selection') for c in buttons(r)),r
        assert not any('field_audience' in c or 'legacy' in c for c in buttons(r))
        stale=run('promotion_admin',actor=actor,callback=open_eligibility,update_id=205)
        assert not buttons(stale),stale
        r=run('promotion_admin',actor=actor,callback=next(c for c in buttons(r) if c.endswith('_return')),update_id=206)
        capture(f'coupon_{actor}_group_only',r,actor)
        editor(actor,'none')
    assert sql('SELECT * FROM discounts ORDER BY id')==original_discounts
    assert commercial()==original
    # Exact original price buttons, admission, typed save, stale revision
    # and the independent day/volume SQL destinations.
    for i,(kind,table,menu) in enumerate([('Day','increase_day','dayPlanSettings'),('Volume','increase_plan','volumePlanSettings')]):
        actor=9001 if i==0 else 9002
        other='increase_plan' if i==0 else 'increase_day'
        sql(f"INSERT INTO {table}(id,volume,price,server_id,group_ids) VALUES(51,5,30000,NULL,NULL)")
        unaffected=sql(f'SELECT * FROM {other} ORDER BY id')
        editor(actor,'none')
        r=run('addon_admin',actor=actor,callback=menu,update_id=301)
        k=next(b['callback_data'] for e in r['events'] if e[0] in ('send','edit') and e[2]
               for row in json.loads(e[2])['inline_keyboard'] for b in row if b['callback_data'].startswith('change'+kind+'PlanPrice51_'))
        r=run('addon_admin',actor=actor,callback=k,update_id=302,record_delete=True)
        assert r['user']['step']==k and r['events']==[['delete'],['send',catalog_message('plans.intervals.add_new_day_plan.message.b9989bb7c2'),cancel_keys,'HTML']],r
        capture('interval_'+kind+'_open',r,actor)
        for j,value in enumerate(['invalid','1.5','2147483648']):
            r=run('addon_admin',actor=actor,text=value,update_id=303+j)
            assert r['user']['step']==k and r['events']==[['send',catalog_message('admin_settings.management.interval_price'),cancel_keys,'HTML']],r
            assert sql(f'SELECT price FROM {table} WHERE id=51')=='30000'
            capture('interval_'+kind+'_invalid_'+str(j),r,actor)
        r=run('addon_admin',actor=actor,text='30000',update_id=306)
        assert r['user']['step']=='none' and r['events'][0]==['send',catalog_message('plans.intervals.add_new_day_plan.message.d03501095b'),'{"remove_keyboard":true}','HTML'],r
        assert sql(f'SELECT price FROM {table} WHERE id=51')=='30000'
        capture('interval_'+kind+'_same_value',r,actor)
        r=run('addon_admin',actor=actor,callback=k,update_id=307,record_delete=True)
        assert r['user']['step']==k,r
        r=run('addon_admin',actor=actor,text='45000',update_id=308)
        assert r['user']['step']=='none' and r['events'][0]==['send',catalog_message('plans.intervals.add_new_day_plan.message.d03501095b'),'{"remove_keyboard":true}','HTML'],r
        assert sql(f'SELECT price FROM {table} WHERE id=51')=='45000'
        capture('interval_'+kind+'_changed_price',r,actor)
        r=run('addon_admin',actor=actor,callback=k,update_id=309,record_delete=True)
        assert r['user']['step']=='none' and r['events']==[['send',catalog_message('admin_settings.management.management_stale'),cancel_keys,'HTML']],r
        capture('interval_'+kind+'_stale_button',r,actor)
        assert sql(f'SELECT * FROM {other} ORDER BY id')==unaffected
        report['interval_'+kind+'_price_rows']=sql(f'SELECT * FROM {table} ORDER BY id')
    # Capacity is a global rule fact, not a filter-specific sum of eligible
    # report rows. Deliberately malformed sealed rows prove that unknown
    # evidence remains unknown and still occupies its original held quota.
    for rid,mode in [(701,'coupon'),(702,'gift'),(703,'topup')]:
        config=json.dumps(dict(routes=['standard','custom','renew'],stack=False) if mode=='coupon' else {})
        sql(f"INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,can_use,rule_mode,rule_config) VALUES({rid},'fixture{rid}','percent',10,0,5,2,'{mode}','{config}')")
    owner=int(sql('SELECT id FROM users WHERE userid=2001'))
    quote='{"request":{"order_id":0,"server_id":2}}'
    for oid in (801,802,803):
        sql(f"INSERT INTO service_operations(id,command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,created_at,updated_at) VALUES({oid},'fixture','capacity-{oid}',{owner},2001,'BUY','{quote}',REPEAT('0',64),100,'2026-01-01','2026-01-01')")
        status='held' if oid!=803 else 'released'
        suffix="" if status=='held' else ",'2026-01-01','fixture_release'"
        extra="" if status=='held' else ",released_at,terminal_reason"
        sql(f"INSERT INTO discount_redemptions(discount_id,service_operation_id,userid,state,held_at{extra}) VALUES(701,{oid},2001,'{status}','2026-01-01'{suffix})")
    for j in range(2):
        sql(f"INSERT INTO discount_redemptions(discount_id,userid,state,held_at,gift_message_id,wallet_owner_row_id,wallet_facts) VALUES(702,2001,'held','2026-01-01',{100+j},{owner},'{{}}')")
        pid=900+j
        sql(f"INSERT INTO pays(id,hash_id,user_id,type,price,request_date,state) VALUES({pid},'fixturecapacity{pid}',2001,'INCREASE_WALLET',100,1700000000,'pending')")
        sql(f"INSERT INTO discount_redemptions(discount_id,userid,state,held_at,wallet_pay_id,wallet_owner_row_id,wallet_facts) VALUES(703,2001,'held','2026-01-01',{pid},{owner},'{{}}')")
    def report_state():
        return [sql(q) for q in ('SELECT * FROM discounts ORDER BY id','SELECT * FROM discount_redemptions ORDER BY id',
            'SELECT * FROM service_operations ORDER BY id','SELECT * FROM pays ORDER BY id','SELECT * FROM wallet_entries ORDER BY id')]
    for rid,mode in [(701,'coupon'),(702,'gift'),(703,'topup')]:
        for remaining,available in [(5,3),(1,0),(0,0),(-1,-1)]:
            sql(f'UPDATE discounts SET expire_count={remaining} WHERE id={rid}')
            before=report_state()
            for label,f in [('unfiltered',{}),('time_filtered',{'since':1790000000})]:
                r=run('promotion_report',rule=rid,filter=f)
                p=r['events'][0][1]
                assert (p['remaining'],p['user_limit'],p['available'])==(remaining,2,available),r
                assert p['unknown']==(3 if rid==701 and not f else 2 if not f else 0),r
                assert p['unique']==0 and report_state()==before,r
                report[f'capacity_{mode}_{remaining}_{label}']=p
    return report


def check_change_plan(sql,run,callbacks,state,recorded):
    details=run('recorded_detail',order=recorded)['events'][0][2]
    # Change Plan uses actual renewal subjects rather than the BUY-only
    # category/capacity filter, and the exact source's original role view.
    original_plans=sql('SELECT * FROM server_plans ORDER BY id')
    original_state=sql("SELECT value FROM setting WHERE type='BOT_STATES'")
    original_user=sql("SELECT CONCAT(is_agent,':',discount_percent) FROM users WHERE userid=2001")
    original_plan_title=sql('SELECT title FROM server_plans WHERE id=7')
    sql("INSERT INTO server_categories(id,title,parent,active) VALUES (301,'Three months',0,1),(302,'Empty category',0,1)")
    sql("UPDATE server_plans SET title='300 GB' WHERE id=7")
    sql("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) VALUES "
        "(301,301,2,'300 GB',7776000,322122547200,200000,'',1,'fixture','[1]'),"
        "(302,301,2,'Unlimited one',7776000,0,300000,'',1,'fixture','[1]'),"
        "(303,1,2,'Unlimited two',2592000,0,150000,'',1,'fixture','[1]'),"
        "(304,2,2,'Inactive category renewal',2592000,1073741824,1000,'',1,'fixture','[1]'),"
        "(305,999,2,'Missing category renewal',2592000,1073741824,1000,'',1,'fixture','[1]'),"
        "(306,302,2,'Inactive plan',2592000,1073741824,1000,'',0,'fixture','[1]'),"
        "(307,302,2,'Trial price',2592000,1073741824,0,'',1,'fixture','[1]'),"
        "(308,302,2,'Invalid units',0,1073741824,1000,'',1,'fixture','[1]'),"
        "(309,302,2,'Invalid groups',2592000,1073741824,1000,'',1,'fixture','[]'),"
        "(310,302,4,'Wrong server',2592000,1073741824,1000,'',1,'fixture','[1]')")
    state(renewAutoState='on',agencyPlanDiscount='on')
    sql("UPDATE users SET is_agent=1,discount_percent='"+json.dumps({'normal':20,'plans':{'301':25,'302':100}})+"' WHERE userid=2001")
    def snap_change_plan():
        return sql('CHECKSUM TABLE orders_list,users,pays,service_operations,wallet_entries,service_plan_changes,service_effects,server_plans')
    before=snap_change_plan()
    def open_plan(actor=2001,admin_view=False,**kw):
        source=run('recorded_detail',order=recorded,actor=actor,admin_view=admin_view)
        assert source['events'] and f'changePlan_{recorded}' in callbacks(source),source
        return run('extensions',actor=actor,callback=f'changePlan_{recorded}',callback_markup=source['events'][0][2],**kw)
    r=open_plan();assert len(r['events'])==1 and r['events'][0][0]=='edit' and r['events'][0][4]==81,r
    selector=r['events'][0][2]
    rows=json.loads(selector)['inline_keyboard'];flat=[b for row in rows for b in row]
    money=catalog_message('labels.currency_toman_suffix')
    assert [b['callback_data'] for b in flat]==[
        'wizwizch',f'confirmChangePlan_{recorded}_7',f'confirmChangePlan_{recorded}_303',
        'wizwizch',f'confirmChangePlan_{recorded}_304',
        'wizwizch',f'confirmChangePlan_{recorded}_301',f'confirmChangePlan_{recorded}_302',
        'wizwizch',f'confirmChangePlan_{recorded}_305',f'changePlanBack_{recorded}_c'],flat
    assert [b['text'] for b in flat[:-1]]==[
        'Category','300 GB - 80'+money,'Unlimited two - 120,000'+money,
        'Inactive category','Inactive category renewal - 800'+money,
        'Three months','300 GB - 150,000'+money,'Unlimited one - '+catalog_message('labels.free_price'),
        catalog_message('purchase.catalogue.context_unknown')+' (#999)','Missing category renewal - 800'+money],flat
    assert r['events'][0][1]==catalog_message('renewal.extensions.message.143c7f81f1')
    # An administrator inspecting a customer's order sees the owner's
    # renewal price, not the administrator's own purchase/free pricing.
    r=open_plan(9001,True)
    arows=json.loads(r['events'][0][2])['inline_keyboard']
    assert arows[:-1]==rows[:-1] and arows[-1][0]['callback_data']==f'changePlanBack_{recorded}_a',r
    admin_selector=r['events'][0][2]
    for actor,context,keys,last in [(2001,'c',selector,'changeAgentOrder1'),(9001,'a',admin_selector,'managePanel')]:
        r=run('extensions',actor=actor,callback=f'changePlanBack_{recorded}_{context}',callback_markup=keys)
        assert len(r['events'])==1 and r['events'][0][0]=='edit' and r['events'][0][4]==81,r
        assert callbacks(r)[-1]==last,r
        # Current detail can report unavailable Native data without
        # converting Back into a financial or Native mutation.
        assert str(sql(f"SELECT remark FROM orders_list WHERE id={recorded}")) in r['events'][0][1],r
    # Current role, own order and actual bot source proof.
    for actor,callback,keys,extra in [
        (2002,f'changePlanBack_{recorded}_c',selector,{}),
        (2001,f'changePlanBack_{recorded}_a',admin_selector,{}),
        (2001,f'changePlanBack_{recorded}_c',selector,{'unproven_button':True}),
        (2001,f'changePlanBack_{recorded}_c',selector,{'source_bot_id':12345}),
        (2001,f'changePlanBack_{recorded}_c',selector,{'chat_type':'group'}),
        (2001,f'changePlanBack_{recorded}_a',selector,{}),
        (2001,f'confirmChangePlan_{recorded}_307',selector,{})]:
        r=run('extensions',actor=actor,callback=callback,callback_markup=keys,**extra)
        assert not any(e[0] in ('edit','send','delete') for e in r['events']),r
    # Uncertain edit is not retried as a new message. Definitively
    # unavailable target permits one exact replacement and retirement.
    r=open_plan(edit_result=None,record_delete=True)
    assert [e[0] for e in r['events']]==['edit'],r
    reject={'ok':False,'error_code':400,'description':'Bad Request: message to edit not found'}
    r=open_plan(edit_result=reject,record_delete=True,sent_id=101)
    assert [e[0] for e in r['events']]==['edit','send','delete'] and r['events'][-1]==['delete',81,2001],r
    r=open_plan(edit_result=reject,record_delete=True,send_result=None)
    assert [e[0] for e in r['events']]==['edit','send'],r
    # The shared renderer retires a disposable multipart selector only
    # after every part is acknowledged; all parts remain read-only.
    text='A'*3800+'\n\n'+'B'*1500
    r=run('owned_detail_presentation',body=text,keys=selector,record_delete=True,sent_ids=[101,102])
    assert [e[0] for e in r['events']]==['send','send','delete','result'] and r['events'][-1]==['result',True],r
    assert json.loads(r['events'][0][2])['inline_keyboard']==[] and r['events'][1][2]==selector,r
    r=run('owned_detail_presentation',body=text,keys=selector,record_delete=True,sent_ids=[101,102],send_results=[{'ok':True,'result':{'message_id':101,'chat':{'id':2001}}},None])
    assert [e[0] for e in r['events']]==['send','send','result'] and r['events'][-1]==['result',False],r
    assert snap_change_plan()==before,'navigation mutated protected state'
    # Back remains available after a configuration change. Empty
    # eligible groups do not create phantom headings or send Home.
    state(renewAutoState='on',changePlanState='off')
    r=run('extensions',callback=f'changePlanBack_{recorded}_c',callback_markup=selector)
    assert [e[0] for e in r['events']]==['edit'],r
    state(renewAutoState='on')
    sql('UPDATE server_plans SET active=0 WHERE id IN (7,301,302,303,304,305)')
    # Opening from a previously displayed valid detail is still a
    # read-only catalogue with a usable contextual Back.
    r=run('extensions',callback=f'changePlan_{recorded}',callback_markup=details)
    assert r['events'][0][0]=='edit' and callbacks(r)==[f'changePlanBack_{recorded}_c'],r
    sql("DELETE FROM server_plans WHERE id BETWEEN 301 AND 310; DELETE FROM server_categories WHERE id IN (301,302); UPDATE server_plans SET active=1 WHERE id=7")
    sql("UPDATE server_plans SET title='"+original_plan_title+"' WHERE id=7")
    agent,discount=original_user.split(':',1)
    sql("UPDATE users SET is_agent="+agent+",discount_percent='"+discount+"' WHERE userid=2001")
    sql("UPDATE setting SET value='"+original_state+"' WHERE type='BOT_STATES'")
    assert sql('SELECT * FROM server_plans ORDER BY id')==original_plans


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--run-disposable',required=True,action='store_true')
    p.add_argument('--report',type=Path)
    p.add_argument('--focused-commerce-report',action='store_true')
    p.add_argument('--section',choices=('all','checkout','content','catalogue-admin','shared-commerce','change-plan','phone'),default='all')
    args=p.parse_args();cases=[]
    if args.focused_commerce_report and args.section!='all':
        p.error('Use the focused commerce report or an explicit section')
    def finish():
        result={'status':'PASS','complete':True,'section':args.section,'cases':len(cases),
                'scenarios':cases,'external_requests':0,'production_mutations':0}
        if args.report:args.report.write_text(json.dumps(result))
        print(json.dumps(result))
    focused_db=owned.NAMES[0]
    databases=((focused_db,) if args.focused_commerce_report or args.section=='shared-commerce'
               else (DB,focused_db) if args.section=='all' else (DB,))
    with owned.owned_database(databases=databases) as (w,env):
        def sql(q,db_name=DB):return sql_command(w,env,q,db_name).strip()
        driver=w/'customer-routes.php';write_route_driver(driver)
        event_sequence=iter(range(100001,200001))
        def run(op,db_name=DB,**kw):
            if op in ('discount','discount_admin','promotion_admin','phone','method_policy_admin') and 'update_id' not in kw: kw['update_id']=next(event_sequence)
            if 'stale_state' in kw: kw['stale_state']=canonical_override(kw['stale_state'])
            # Discount callbacks must target the actual current selector
            # recorded by the prior acknowledged send, not a reused fake ID.
            if op=='discount' and kw.get('callback','').startswith(('dsc_','dsr_')) and 'message_id' not in kw:
                ref=kw['callback'][4:]
                assert all(c in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in ref)
                mid=sql(f"SELECT r.message_id FROM payment_message_refs r JOIN pays p ON p.id=r.pay_row_id WHERE p.hash_id='{ref}' AND p.user_id={int(kw.get('actor',2001))} AND r.purpose IN ('selector','replace_wait') AND r.retired_reason IS NULL ORDER BY r.id DESC LIMIT 1")
                if mid:kw['message_id']=int(mid)

            # Match the existing hosted fixture: never load the real SOAP
            # extension in the process that supplies the merchant double.
            # Other route tests retain their normal PHP configuration.
            php=['php']
            hosted_wire=op=='browser_issue' and kw.get('hosted_method') in ('nowpayments','nextpay')
            if op=='browser_issue':
                extensions=('mysqlnd','mysqli','mbstring','ctype','iconv','tokenizer')+ (('curl',) if hosted_wire else ())
                php+=['-n']+[arg for extension in extensions for arg in ('-d','extension='+extension)]
            disabled='fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open'
            # The driver validates the exact synthetic loopback endpoint,
            # local panel rows and permitted read-only Native route before
            # enabling the existing provider transport in this child.
            if not (op=='extensions' and kw.get('fixture_native_http_enabled') and kw.get('fixture_native_loopback')):
                disabled='curl_exec,'+disabled
            if hosted_wire: disabled+=',curl_setopt_array,curl_errno,curl_getinfo'
            args=php+['-d','allow_url_fopen=0','-d','disable_functions='+disabled,str(driver),str(ROOT),str(w/'mysql.sock'),db_name,json.dumps(dict(op=op,**kw))]
            r=subprocess.run(args,env=env,capture_output=True,text=True,timeout=20)
            assert r.returncode==0,(op,kw,r.returncode,r.stdout[-1200:],r.stderr[-1600:])
            for line in r.stderr.splitlines():
                if op=='exemption' and kw.get('update_id')==499 and 'admin_channel_exemption_source_or_commit_unconfirmed' in line:
                    continue
                if op=='owned_detail_presentation' and line.startswith('achbot_subscription_view_unconfirmed part='):
                    continue
                assert line.startswith('[AChBot] '),(op,line)
                diagnostic=json.loads(line[len('[AChBot] '):])
                assert (op in ('discount_admin','promotion_admin') and diagnostic['event']=='achbot.finance.discount_history_invalid'
                    and diagnostic.get('discount_id')==990 and diagnostic.get('reason')=='discount_history_invalid') or (op=='addon_admin' and diagnostic['event']=='achbot.addon.admin_scope_deferred') or (op=='addon_admin' and kw.get('expected_addon_conflict') and diagnostic['event']=='achbot.addon.admin_write_deferred' and diagnostic['reason']=='addon_admin_duplicate_scope') or (
                    op=='extensions' and diagnostic['event']=='achbot.addon.route_deferred' and
                    diagnostic.get('action') in ('day_list','day_quote','volume_list','volume_quote') and
                    isinstance(diagnostic.get('order_id'),int) and isinstance(diagnostic.get('server_id'),int)) or (op in ('manual_claim','manual_checkout') and diagnostic['event']=='achbot.finance.checkout_manual_admission_deferred') or (
                    op=='discount' and 'delete_result' in kw and
                    diagnostic['event']=='achbot.finance.checkout_selector_cleanup_deferred' and
                    diagnostic['reason']=='checkout_selector_cleanup_unconfirmed') or (
                    op=='discount' and 'typed_publication_fault' in kw and
                    diagnostic['event']=='achbot.finance.checkout_selector_deferred' and
                    diagnostic['reason']=='checkout_selector_unconfirmed') or (
                    op=='shortcut' and diagnostic['event']=='achbot.delivery.followup_result' and
                    diagnostic.get('operational_ref','').startswith('welcome:') and diagnostic.get('result')=='acknowledged'),(op,diagnostic)
            return json.loads(r.stdout)
        if args.section=='phone':
            from phone_route_fixture import check_phone_routes
            cases.extend(check_phone_routes(sql,run,w,env,DB))
            return finish()
        if args.focused_commerce_report or args.section in ('all','shared-commerce'):
            focused=check_shared_commerce_operations(lambda q:sql(q,focused_db),
                lambda op,**kw:run(op,db_name=focused_db,**kw))
            if args.focused_commerce_report:
                print(json.dumps({'complete':True,'focused':focused,'external_requests':0,'production_effects':0},
                    ensure_ascii=False,separators=(',',':')))
                return
            cases.append('shared_commerce_routes_exact_wire_and_global_capacity')
            if args.section=='shared-commerce': return finish()
        def callbacks(r):
            out=[]
            for e in r['events']:
                if e[0] in ('send','edit') and len(e)>2 and e[2]:
                    out.extend(b.get('callback_data','') for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row)
                if e[0]=='menu':
                    out.extend(b.get('callback_data','') for row in json.loads(e[1])['inline_keyboard'] for b in row)
            return out
        def state(_raw_policy=False,**kw):
            s=dict(sellState='on',walletState='on',remark='digits',agencyState='on',agencyPlanDiscount='off',plandelkhahState='on',gbPrice=10,dayPrice=20,individualExistence='on',renewAccountState='on',increaseTimeState='on',increaseVolumeState='on')
            s.update(kw);sql("UPDATE setting SET value="+sql_value(s if _raw_policy else canonical_override(s))+" WHERE type='BOT_STATES'")
        sql("INSERT INTO setting(id,type,value) VALUES (1,'BOT_STATES','{}'),(2,'PAYMENT_KEYS','{\"bankAccount\":\"fixture-bank\",\"holderName\":\"fixture-holder\",\"private\":\"PRIVATE_SYNTHETIC\"}'),(3,'MAIN_BUTTONSVisible','Public answer'),(4,'XMAIN_BUTTONSBad','PRIVATE_SYNTHETIC'),(5,'MAINXBUTTONSBad','PRIVATE_SYNTHETIC'),(6,'main_buttonsBad','PRIVATE_SYNTHETIC'),(7,'TICKETS_CATEGORY','Ticket'),(8,'tickets_category','PRIVATE_SYNTHETIC'),(9,'MAIN_BUTTONSDelete','Public second'),(10,'TICKETS_CATEGORY','Ticket second')")
        state()
        for uid,admin,agent in [(2001,0,0),(2002,0,1),(2003,1,0),(2004,1,0)]:
            sql(f"INSERT INTO users(userid,name,username,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES ({uid},'Fixture','fixture',1000000,'1700000000',{admin},{agent},'{{\"normal\":0}}','sent')")
        sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_2003','operator'),('ADMIN_ROLE_2004','support')")
        if args.section in ('all', 'content'):
            # The historical links remain stored; the list/count paths
            # must not need to transfer them. Preserve the original scopes:
            # profile counts all orders, agency counts its purchased subset,
            # subscription lists show only active owned references.
            original_orders=sql('CHECKSUM TABLE orders_list')
            counter=int(sql("SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='orders_list'"))
            assert sql('SELECT COUNT(*) FROM orders_list WHERE userid=2002')=='0'
            assert '<b>0</b>' in run('profile',actor=2002,callback='myInfo')['events'][0][1]
            assert json.loads(run('agent_info',actor=2002)['events'][0][1])['inline_keyboard'][0][0]['text']==0
            sql("""INSERT INTO orders_list(id,userid,token,fileid,server_id,remark,expire_date,link,amount,status,date,agent_bought)
                SELECT 920000+seq,2002,CONCAT('fixture-',seq),9200,9200,CONCAT('fixture-order-',seq),
                    1900000000,CONCAT('historical-fixture-',REPEAT('a',7500)),100,IF(seq=53,0,1),'1700000000',MOD(seq,2)
                FROM seq_1_to_53;
                INSERT INTO orders_list(id,userid,token,fileid,server_id,remark,expire_date,link,amount,status,date,agent_bought)
                VALUES(920054,2001,'fixture-other',9201,9200,'fixture-foreign',1900000000,'fixture-historical-foreign',100,1,'1700000000',1)""")
            order_before=sql('CHECKSUM TABLE orders_list')
            profile=run('profile',actor=2002,callback='myInfo')
            assert '<b>53</b>' in profile['events'][0][1],profile
            assert json.loads(run('agent_info',actor=2002)['events'][0][1])['inline_keyboard'][0][0]['text']==27
            for first,second in (('mySubscriptions','changeOrdersPage2'),('agentConfigsList','changeAgentOrder2')):
                a=run('subscription_list',actor=2002,callback=first)
                b=run('subscription_list',actor=2002,callback=second)
                assert a['events'][0][0]=='send' and b['events'][0][0]=='edit',(a,b)
                def buttons(result):
                    return [button for row in json.loads(result['events'][0][2])['inline_keyboard'] for button in row]
                for result,expected in ((a,range(52,2,-1)),(b,range(2,0,-1))):
                    actual=[(x['text'],x['callback_data']) for x in buttons(result) if x['callback_data'].startswith('orderDetails')]
                    assert actual==[(f'fixture-order-{n}',f'orderDetails{920000+n}') for n in expected],result
                assert second in [x['callback_data'] for x in buttons(a)],a
            server_counters={t:int(sql("SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='"+t+"'")) for t in ('server_info','server_config')}
            sql("INSERT INTO server_config(id,panel_url,type,username,password) VALUES(9200,'https://fixture.invalid','pasarguard','fixture','fixture-only'); INSERT INTO server_info(id,title,ucount,remark,flag,active) VALUES(9200,'fixture','10','fixture','',1)")
            staff=run('plan_admin',actor=9001,callback='wizwizplanacclist9201')
            assert len(staff['events'])==1 and staff['events'][0][0]=='send' and 'fixture-foreign' in staff['events'][0][1],staff
            assert 'fixture-historical-foreign' not in staff['events'][0][1],staff
            denied=run('plan_admin',actor=2002,callback='wizwizplanacclist9201')
            assert not any(e[0]=='send' for e in denied['events']),denied
            assert sql('CHECKSUM TABLE orders_list')==order_before
            sql("DELETE FROM orders_list WHERE id BETWEEN 920001 AND 920054; ALTER TABLE orders_list AUTO_INCREMENT="+str(counter))
            for table,value in server_counters.items():
                sql("DELETE FROM "+table+" WHERE id=9200; ALTER TABLE "+table+" AUTO_INCREMENT="+str(value))
            assert sql('CHECKSUM TABLE orders_list')==original_orders
            cases.append('order_counts_and_list_scopes_preserve_historical_links')
            for id in (2,4,5,6,7,8,999):
                r=run('public',callback=f'showMainButtonAns{id}')
                assert not r['events'],r
            assert run('public',callback='showMainButtonAns3')['events'][0][1]=='Public answer'
            assert 'showMainButtonAns3' in callbacks(run('menu'))
            assert not any(f'showMainButtonAns{i}' in callbacks(run('menu')) for i in (2,4,5,6,7,8))
            cases.append('actual_public_content_namespace_exact_and_no_private_values')
            for actor in (2001,2003,2004):
                for id in (1,2,4,5,6,7,8,10):
                    run('delete_main',actor=actor,callback=f'delMainButton{id}')
                    assert sql(f'SELECT COUNT(*) FROM setting WHERE id={id}')=='1'
                for id in (1,2,3,4,5,6,8,9):
                    run('ticket',actor=actor,callback=f'delTicketCat_{id}')
                    assert sql(f'SELECT COUNT(*) FROM setting WHERE id={id}')=='1'
            for actor in (2001,2004):
                run('delete_main',actor=actor,callback='delMainButton9')
                run('ticket',actor=actor,callback='delTicketCat_10')
                assert sql('SELECT COUNT(*) FROM setting WHERE id IN (9,10)')=='2'
            run('delete_main',actor=2003,callback='delMainButton9')
            run('ticket',actor=2003,callback='delTicketCat_10')
            assert sql('SELECT COUNT(*) FROM setting WHERE id IN (9,10)')=='0'
            cases.append('actual_content_deletion_scope_and_staff_capability')
        if args.section in ('all', 'catalogue-admin'):
            # An actual invalid manually edited scope must remain repairable in
            # the ordinary admin list, with working creation and same-value save.
            for kind,table,menu,add,prefix in [
                ('Volume','increase_plan','volumePlanSettings','addNewVolumePlan','changeVolumePlanPrice'),
                ('Day','increase_day','dayPlanSettings','addNewDayPlan','changeDayPlanPrice')]:
                sql(f"INSERT INTO {table}(id,volume,price,server_id,group_ids) VALUES(51,5,30000,NULL,NULL),(52,50,250000,18,'bad-json')")
                r=run('addon_admin',actor=9001,callback=menu,update_id=201)
                c=callbacks(r)
                assert add in c and any(k.startswith(prefix+'51_') for k in c),r
                repair=next(k for k in c if k.startswith('addonEditScope'+kind+'52_'))
                r=run('addon_admin',actor=9001,callback=repair,update_id=202)
                assert r['user']['step']=='addon:scope',r
                select=next(k for k in callbacks(r) if k.startswith('addonScopeGlobal_'))
                r=run('addon_admin',actor=9001,callback=select,update_id=203)
                assert r['user']['step']=='none' and sql(f"SELECT CONCAT(server_id IS NULL,':',group_ids IS NULL,':',scope_hash=SHA2('G',256)) FROM {table} WHERE id=52")=='1:1:1',r
                sql(f"UPDATE {table} SET volume=51,price=260000 WHERE id=52")
                r=run('addon_admin',actor=9001,callback=menu,update_id=204)
                price=next(k for k in callbacks(r) if k.startswith(prefix+'52_'))
                r=run('addon_admin',actor=9001,callback=price,update_id=205)
                assert r['user']['step']==price,r
                r=run('addon_admin',actor=9001,text='260000',update_id=206)
                assert r['user']['step']=='none' and sql(f'SELECT price FROM {table} WHERE id=52')=='260000',r
                r=run('addon_admin',actor=9001,callback=add,update_id=207)
                r=run('addon_admin',actor=9001,callback=next(k for k in callbacks(r) if k.startswith('addonScopeGlobal_')),update_id=208)
                r=run('addon_admin',actor=9001,text='20-90000',update_id=209)
                assert r['user']['step']=='none' and sql(f"SELECT COUNT(*) FROM {table} WHERE volume=20 AND price=90000")=='1',r
                sql(f"INSERT INTO {table}(id,volume,price,server_id,group_ids) VALUES(81,30,700000,3,NULL),(82,20,480000,3,NULL),(83,20,90000,11,NULL)")
                unit_prefix='change'+kind+'Plan'+kind
                r=run('addon_admin',actor=9001,callback=menu,update_id=210)
                unit=next(k for k in callbacks(r) if k.startswith(unit_prefix+'81_'))
                r=run('addon_admin',actor=9001,callback=unit,update_id=211)
                assert r['user']['step']==unit,r
                r=run('addon_admin',actor=9001,text='20',update_id=212,expected_addon_conflict=True)
                assert r['user']['step']==unit and sql(f"SELECT volume FROM {table} WHERE id=81")=='30',r
                duplicate_notice=subprocess.check_output(['php','-r','require "messages/loader.php"; echo achbotMessage("addon_scopes.duplicate_scope");'],cwd=ROOT,text=True)
                assert r['events'][0][0]=='send' and r['events'][0][1]==duplicate_notice,r
                assert json.loads(r['events'][0][2]).get('keyboard'),r
                r=run('addon_admin',actor=9001,text='30',update_id=213)
                assert r['user']['step']=='none' and sql(f"SELECT volume FROM {table} WHERE id=81")=='30',r
                r=run('addon_admin',actor=9001,callback=menu,update_id=214)
                unit=next(k for k in callbacks(r) if k.startswith(unit_prefix+'83_'))
                run('addon_admin',actor=9001,callback=unit,update_id=215)
                r=run('addon_admin',actor=9001,text='30',update_id=216)
                assert r['user']['step']=='none' and sql(f"SELECT volume FROM {table} WHERE id=83")=='30',r
                sql(f'DELETE FROM {table}')
            cases.append('actual_addon_admin_repair_direct_edit_noop_and_create')
            cases.append('actual_addon_admin_day_volume_edit_exact_scope_conflict_and_distinct_scope')
            # Two administrators may open category creation independently. Neither
            # draft creates or deletes shared catalogue rows; typed submission
            # consumes only its own locked step, exactly once.
            sql("UPDATE setting SET value='manager' WHERE type='ADMIN_ROLE_2003'")
            sql("INSERT INTO server_categories(id,title,parent,active) VALUES (100,'Preserved inactive',0,0)")
            for actor in (9001,2003):
                r=run('plan_category',actor=actor,callback='addNewCategory')
                assert r['user']['step']=='addNewCategory',r
            assert sql("SELECT COUNT(*) FROM server_categories")=='1'
            for invalid in ('','x'*51):
                r=run('plan_category',actor=9001,text=invalid)
                assert r['user']['step']=='addNewCategory' and r['events'][0][0]=='send',r
                assert sql("SELECT COUNT(*) FROM server_categories")=='1'
            run('plan_category',actor=9001,callback='wizwizch',text='not typed')
            assert sql("SELECT COUNT(*) FROM server_categories")=='1'
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures=[pool.submit(run,'plan_category',actor=actor,text=title) for actor,title in ((9001,'First category'),(2003,'Second category'))]
                for f in futures:
                    r=f.result();assert r['user']['step']=='none',r
            assert sql("SELECT COUNT(*) FROM server_categories WHERE active=1 AND title IN ('First category','Second category')")=='2'
            assert sql("SELECT COUNT(*) FROM server_categories WHERE id=100 AND active=0")=='1'
            run('plan_category',actor=9001,text='First category')
            assert sql("SELECT COUNT(*) FROM server_categories WHERE title='First category'")=='1'
            run('plan_category',actor=2003,callback='addNewCategory')
            sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_2003'")
            run('plan_category',actor=2003,text='Revoked category')
            assert sql("SELECT COUNT(*) FROM server_categories WHERE title='Revoked category'")=='0'
            sql("UPDATE users SET step='none' WHERE userid=2003")
            cid=int(sql("SELECT id FROM server_categories WHERE title='First category'"))
            run('plan_category',actor=9001,callback=f'wizwizcategoryedit{cid}_0x')
            assert sql("SELECT step FROM users WHERE userid=9001")=='none'
            run('plan_category',actor=9001,callback=f'wizwizcategoryedit{cid}_0')
            run('plan_category',actor=9001,text='Invalid group',chat_type='group')
            assert sql(f"SELECT title FROM server_categories WHERE id={cid}")=='First category'
            run('plan_category',actor=9001,text='Renamed category')
            assert sql(f"SELECT title FROM server_categories WHERE id={cid}")=='Renamed category'
            assert sql("SELECT step FROM users WHERE userid=9001")=='none'
            sql("DELETE FROM server_categories WHERE id>=100")
            cases.append('actual_category_actor_owned_drafts_concurrent_submit_and_revocation')
        def promo_actions(result):
            return {b.split('_',2)[2]:b for b in callbacks(result) if b.startswith('promoSC_')}
        def coupon_tap(result,action,actor=9001,**kw):
            actions=promo_actions(result)
            group=promotion_section_group(action)
            if action not in actions and group in actions:
                result=run('promotion_admin',actor=actor,callback=actions[group]);actions=promo_actions(result)
            assert action in actions,(action,actions,result)
            return run('promotion_admin',actor=actor,callback=actions[action],**kw)
        def coupon_amount_open(rule,actor=9001,**kw):
            r=run('promotion_admin',actor=actor,callback=f'promoEdit_coupon_{rule}',**kw)
            r=coupon_tap(r,'section_benefits',actor)
            r=coupon_tap(r,'field_money',actor)
            return coupon_tap(r,'choose_percent',actor)
        def coupon_quota_preview(rule,value,actor=9001,**kw):
            r=run('promotion_admin',actor=actor,callback=f'promoEdit_coupon_{rule}',**kw)
            for a in ('section_limits','field_remaining','choose_number'):
                r=coupon_tap(r,a,actor)
            r=run('promotion_admin',actor=actor,text=str(value))
            r=coupon_tap(r,'home',actor)
            return coupon_tap(r,'preview',actor)
        if args.section in ('all', 'checkout'):
            sql("""INSERT INTO discounts(rule_config,id,hash_id,type,amount,expire_date,expire_count,can_use,is_active)
                VALUES ('{"routes":["standard","custom","renew"],"stack":false}',990,'audit_discount','percent',10,0,20,1,1)""")
            r=coupon_amount_open(990)
            assert r['user']['step']=='promoEdit',r
            for kwargs in (dict(callback='wizwizch',text='25'),dict(text='25',chat_type='group'),dict(text='invalid')):
                run('promotion_admin',actor=9001,**kwargs)
                assert sql('SELECT amount FROM discounts WHERE id=990')=='10'
            r=run('promotion_admin',actor=9001,text='25')
            r=coupon_tap(r,'home');r=coupon_tap(r,'preview')
            assert sql('SELECT amount FROM discounts WHERE id=990')=='10'
            confirmation=promo_actions(r)['confirm']
            r=coupon_tap(r,'confirm')
            assert sql('SELECT amount FROM discounts WHERE id=990')=='25',r
            run('promotion_admin',actor=9001,callback=confirmation)
            assert sql('SELECT amount FROM discounts WHERE id=990')=='25'
            malformed=json.dumps({'0':2001},separators=(',',':'))
            sql("UPDATE discounts SET used_by='"+malformed+"' WHERE id=990")
            r=run('promotion_admin',actor=9001,callback='promoView_coupon_990')
            assert 'promoEdit_coupon_990' in callbacks(r),r
            assert sql("SELECT used_by FROM discounts WHERE id=990")==malformed
            cases.append('discount_malformed_historical_admin_view_preserves_evidence')
            # Two independent actors preview the same uncreated code. The
            # canonical code lease and final validation admit exactly one.
            def ready(actor):
                r=run('promotion_admin',actor=actor,callback='promoEdit_coupon_0')
                r=run('promotion_admin',actor=actor,text='audit_concurrent')
                for a in ('section_benefits','field_money','choose_percent'):
                    r=coupon_tap(r,a,actor)
                r=run('promotion_admin',actor=actor,text='10')
                r=coupon_tap(r,'home',actor)
                return promo_actions(coupon_tap(r,'preview',actor))['confirm']
            left,right=ready(9001),ready(2003)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=[pool.submit(run,'promotion_admin',actor=actor,callback=cb) for actor,cb in ((9001,left),(2003,right))]
                [f.result() for f in results]
            assert sql("SELECT COUNT(*) FROM discounts WHERE hash_id='audit_concurrent'")=='1'
            sql("DELETE FROM discounts WHERE id=990 OR hash_id='audit_concurrent'; UPDATE users SET step='none',temp=NULL WHERE userid IN (9001,2003)")
            cases.append('discount_admin_current_editor_atomic_commit_and_single_code')
        if args.section in ('all', 'content'):
            # Classified transient Home is an edit, retained Home is a new menu.
            r=run('shortcut',actor=2001,callback='navHome')
            assert any(e[0]=='edit' for e in r['events']) and not any(e[0]=='send' for e in r['events']),r
            r=run('shortcut',actor=2001,callback='mainMenu')
            assert any(e[0]=='send' for e in r['events']) and not any(e[0]=='edit' for e in r['events']),r
            r=run('shortcut',actor=2001,callback='navHome',unproven_button=True)
            assert any(e[0]=='send' for e in r['events']) and not any(e[0]=='edit' for e in r['events']),r
            cases.append('disposable_home_reuses_screen_retained_home_preserves_record')
            r=run('exemption',actor=9001,callback='addExemptUser',update_id=500,message_id=50)
            assert r['user']['step'].startswith('achbotExempt:500:50:'),r
            assert any(e[0]=='send' and e[2] and json.loads(e[2]).get('keyboard') for e in r['events']),r
            cancel=subprocess.check_output(['php','-r','require "messages/loader.php";echo achbotMessage("legacy_buttons.cancel");'],cwd=ROOT,text=True)
            before=sql("SELECT value FROM setting WHERE type='EXEMPTED_USERS'")
            old=run('exemption',actor=9001,text=cancel,update_id=499,message_id=49)
            assert old['user']['step']==r['user']['step'] and not old['events'],old
            done=run('exemption',actor=9001,text=cancel,update_id=501,message_id=51)
            assert done['user']['step']=='none' and len(done['events'])==2,done
            assert sql("SELECT value FROM setting WHERE type='EXEMPTED_USERS'")==before
            assert any(e[0]=='send' and e[2] and json.loads(e[2]).get('remove_keyboard') for e in done['events']),done
            cases.append('exemption_cancel_consumes_current_nonce_without_policy_change')
        if args.section=='content': return finish()
        # Real supported Native catalogue and intentionally non-saleable controls.
        sql("INSERT INTO server_categories(id,title,parent,active) VALUES (1,'Category',0,1),(2,'Inactive category',0,0)")
        for sid,active,server_state,capacity in [(2,1,1,100),(3,0,1,10),(4,1,2,10),(5,1,1,0),(6,1,1,10)]:
            sql(f"INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES ({sid},'Server {sid}','{capacity}','fixture','',{active},{server_state}); INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled) VALUES ({sid},'https://fixture.invalid','pasarguard','fixture','fixture',{sid},REPEAT('a',32),'5.5.1',1)")
        for pid,sid,cat,active,groups in [(7,2,1,1,'[1]'),(8,2,1,0,'[1]'),(9,3,1,1,'[1]'),(10,4,1,1,'[1]'),(11,5,1,1,'[1]'),(12,6,1,1,'[]'),(13,6,2,1,'[1]')]:
            sql(f"INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) VALUES ({pid},{cat},{sid},'Plan {pid}',2592000,2147483648,100,'description',{active},'fixture','{groups}')")
        if args.section=='change-plan':
            state(renewAutoState='on')
            recorded=run('seed_order',recorded=True)['events'][0][1]
            original_pay=int(sql(f"SELECT pay_row_id FROM service_effects WHERE order_id={recorded}"))
            sql(f"UPDATE pays SET agent_count=3,price=1,volume=5,day=30,state='paid_with_wallet' WHERE id={original_pay}; UPDATE service_effects SET ordinal=3 WHERE order_id={recorded}; UPDATE orders_list SET fileid=8,amount=0,agent_bought=1 WHERE id={recorded}")
            check_change_plan(sql,run,callbacks,state,recorded)
            cases.append('change_plan_grouped_current_owner_prices_contextual_back_and_safe_replacement')
            return finish()
        if args.section in ('all', 'checkout'):
            r=run('capacity',callback='availableServers2')
            body=json.dumps(r,ensure_ascii=False)
            assert 'Plan 7' in body and all(f'Plan {i}' not in body for i in range(8,14)),r
            assert [c for c in callbacks(run('entry',callback='buySubscription')) if c.startswith('selectServer')]==['selectServer2_none']
            assert [c for c in callbacks(run('catalogue',callback='selectCategory1_2_none')) if c.startswith(('selectPlan','catalogueDetail'))]==['catalogueDetail7_1_none_standard_0']
            assert 'availableServers' not in callbacks(run('menu'))
            cases.append('actual_capacity_entry_catalogue_share_current_native_saleability')
            # Direct destination is navigation only. No quote/reservation
            # before the ordinary customer selection callback; agency modes,
            # join gate and current catalogue checks remain effective.
            protected=['pays','service_operations','wallet_entries','service_effects','discount_redemptions']
            before=tuple(sql('SELECT COUNT(*) FROM '+table) for table in protected)
            for link in ('buy_plan_7_1','buy_ad_'+'a'*32+'_7_1'):
                r=run('shortcut',text='/start '+link)
                assert 'selectPlan7_1_none' in callbacks(r) and 'selectServer2_none' not in callbacks(r),r
            assert 'haveJoined/start buy_plan_7_1' in callbacks(run('shortcut',text='/start buy_ad_'+'a'*32+'_7_1',forced='@fixture',member=False))
            assert 'selectPlan7_1_none' in callbacks(run('shortcut',callback='haveJoined/start buy_plan_7_1',forced='@fixture',member=True))
            r=run('shortcut',actor=2002,text='/start buy_plan_7_1')
            assert set(('catalogueDetail7_1_one_standard_0','catalogueDetail7_1_much_standard_0')).issubset(callbacks(r)),r
            for link in ('buy_plan_8_1','buy_plan_7_2','buy_plan_999_1'):
                r=run('shortcut',text='/start '+link)
                assert 'shortcutBuy' in callbacks(r) and not any(c.startswith('selectPlan') for c in callbacks(r)),r
            state(sellState='off')
            assert 'selectPlan7_1_none' not in callbacks(run('shortcut',text='/start buy_plan_7_1'))
            state()
            assert tuple(sql('SELECT COUNT(*) FROM '+table) for table in protected)==before
            cases.append('registered_direct_plan_shortcut_current_catalogue_agent_join_gate_and_no_quote')

            # Use precisely the same prompt in single purchase and staff bulk routes.
            for staff,customer,expected in [
                ('createAccServer2','selectServer2_none','createAccCategory1_2'),
                ('createAccCategory1_2','selectCategory1_2_none','createAccPlan7')]:
                staff_result=run('entry',actor=9001,callback=staff)
                customer_result=run('catalogue',callback=customer)
                assert expected in callbacks(staff_result),staff_result
                assert [e[1] for e in staff_result['events'] if e[0]=='edit']==[e[1] for e in customer_result['events'] if e[0]=='edit'],(staff_result,customer_result)
            cases.append('staff_bulk_and_customer_single_catalogue_prompts_identical')
        if args.section in ('all', 'catalogue-admin'):
            # All references, even inactive plans, prevent category deletion.
            sql("INSERT INTO server_categories(id,title,parent,active) VALUES (90,'Referenced',0,1),(91,'Empty',0,1)")
            sql("UPDATE server_plans SET catid=90 WHERE id=8")
            r=run('plan_category',actor=9001,callback='wizwizcategorydelete90_0')
            assert r['events'][0][0]=='send' and catalog_message('admin_settings.management.category_referenced').strip() in r['events'][0][1],r
            assert sql("SELECT COUNT(*) FROM server_categories WHERE id=90")=='1'
            run('plan_category',actor=9001,callback='wizwizcategorydelete91_0')
            assert sql("SELECT COUNT(*) FROM server_categories WHERE id=91")=='0'
            sql("UPDATE server_plans SET catid=1 WHERE id=8")
            run('plan_category',actor=9001,callback='wizwizcategorydelete90_0')
            assert sql("SELECT COUNT(*) FROM server_categories WHERE id=90")=='0'
            cases.append('actual_category_delete_preserves_inactive_plan_references')

        if args.section=='catalogue-admin':
            cases.extend(check_plan_metadata_editors(sql,run))
            cases.extend(check_custom_rate_settings(sql,run))
            return finish()
        # The original card is created by the actual SelectPlan/custom routes;
        # the emitted discount button is then consumed by the real route.
        def latest(uid):
            return sql(f'SELECT id,hash_id,price,agent_count FROM pays WHERE user_id={uid} ORDER BY id DESC LIMIT 1').split('\t')
        def redeem(uid,r,code,mode,back,amount,quantity=1,zero=False,expect_stale=False,**configuration):
            pid,h,oldprice,count=latest(uid)
            assert 'dsc_'+h in callbacks(r),r
            r=run('discount',actor=uid,callback='dsc_'+h)
            assert r['user']['step']=='discountCheckout_'+pid,r
            sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','{code}','percent',{100 if zero else 20},0,2,-1)")
            old_mid=int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='selector' AND retired_reason IS NULL"))
            r=run('discount',actor=uid,text=code,record_delete=True,**configuration)
            assert [e[0] for e in r['events']]==['send','send','delete'],r
            assert json.loads(r['events'][0][2]).get('remove_keyboard') is True
            assert r['events'][-1][1:]==[old_mid,uid] and json.loads(r['events'][1][2]).get('inline_keyboard'),r
            assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={old_mid}")=='quote_replaced'
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='selector' AND retired_reason IS NULL AND message_id<>{old_mid}")=='1'
            old_hash=h
            h=latest(uid)[1]
            assert h!=old_hash
            cb=callbacks(r)
            assert 'pw_'+h in cb and (('dc_'+h if back=='mainMenu' else back) in cb),r
            assert int(latest(uid)[2])==amount and max(1,int(count))==quantity,(r,latest(uid))
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
            # An old selector cannot reopen or authorize the changed quote.
            rr=run('discount',actor=uid,callback='dsc_'+old_hash)
            assert rr['user']['step']=='none' and sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2',rr
            if expect_stale:
                wallet=sql(f'SELECT wallet FROM users WHERE userid={uid}')
                before=tuple(sql(f'SELECT COUNT(*) FROM {table}') for table in ('service_operations','wallet_entries','payment_attempts','discount_redemptions','service_effects'))
                assert run('wallet',actor=uid,hash=h,expect_denied=True)['events'][0]==['denied','discount_quote_changed']
                assert tuple(sql(f'SELECT COUNT(*) FROM {table}') for table in ('service_operations','wallet_entries','payment_attempts','discount_redemptions','service_effects'))==before
                assert sql(f'SELECT wallet FROM users WHERE userid={uid}')==wallet
                assert latest(uid)[1:3]==[h,str(amount)]
                return r
            funded=run('wallet',actor=uid,hash=h)['events'][0][1]
            assert funded['status']=='funded',funded
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='1'
            assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={funded['operation']}")=='consumed'
            before=sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{funded['operation']}'")
            progress=run('projection',actor=uid,pay=int(pid))
            assert any(e[0]=='edit' and catalog_message('payment.payment_lifecycle.progress_pending').strip() in e[1] for e in progress['events']),progress
            assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{funded['operation']}'")==before
            quote=json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={funded['operation']}"))['request']
            assert quote['price']==amount and quote['plan_id']==7 and quote['quantity']==quantity,quote
            if mode=='custom': assert quote['days']==3 and quote['volume']==2 and quote['remark']=='custom12345',quote
            return r
        original=run('standard',callback='selectPlan7_1_none')
        original_id=latest(2001)[0]
        sql('UPDATE server_plans SET price=250 WHERE id=7')
        redeem(2001,original,'standard','standard','selectCategory1_2_none',80,expect_stale=True)
        original_context=json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={original_id}"))
        assert (original_context['days'],original_context['volume'])==(30,2),original_context
        sql('UPDATE server_plans SET duration_seconds=2678400,volume_bytes=3221225472 WHERE id=7')
        fresh=run('standard',callback='selectPlan7_1_none')
        fresh_id,_,price,_=latest(2001)
        fresh_context=json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={fresh_id}"))
        assert fresh_id!=original_id and int(price)==250 and (fresh_context['days'],fresh_context['volume'])==(31,3),(fresh,fresh_context)
        sql('UPDATE server_plans SET price=100,duration_seconds=2592000,volume_bytes=2147483648 WHERE id=7')
        cases.append('direct_standard_plan_edits_apply_to_fresh_quotes_preserve_original')
        redeem(2002,run('standard',actor=2002,callback='selectPlan7_1_one'),'agentone','standard','selectCategory1_2_one',80)
        before_bulk=sql('SELECT COUNT(*) FROM pays')
        run('standard',actor=2002,callback='selectPlan7_1_much')
        run('standard',actor=2002,text='2147483648')
        assert sql('SELECT COUNT(*) FROM pays')==before_bulk
        run('standard',actor=2002,callback='selectPlan7_1_much')
        run('standard',actor=2002,text='2147483647')
        assert sql('SELECT COUNT(*) FROM pays')==before_bulk
        cases.append('actual_bulk_quantity_and_amount_fit_storage_without_coercion')
        r=run('standard',actor=2002,callback='selectPlan7_1_much')
        assert r['user']['step']=='selectPlan7_1_much',r
        r=redeem(2002,run('standard',actor=2002,text='3'),'agentbulk','standard','selectCategory1_2_much',240,3)
        assert '3' in json.dumps(r,ensure_ascii=False),r
        cases.append('actual_standard_agent_single_and_bulk_discount_to_wallet_admission')
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_none' WHERE userid=2001")
        redeem(2001,run('catalogue',text='custom12345'),'custom','custom','mainMenu',64)
        cases.append('actual_custom_discount_uses_original_plan_units_and_name')
        redeem(2001,run('standard',callback='selectPlan7_1_none'),'zero','standard','selectCategory1_2_none',0,zero=True)
        cases.append('actual_full_discount_zero_price_wallet_admission_and_no_replay')
        r=run('standard',callback='selectPlan7_1_none');pid,h,_,_=latest(2001)
        run('discount',callback='dsc_'+h)
        r=run('discount',text='missing-code')
        assert 'pw_'+h in callbacks(r) and latest(2001)[2]=='100',r
        r=run('standard',callback='selectPlan7_1_none');pid,h,_,_=latest(2001)
        run('discount',callback='dsc_'+h)
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','stale','percent',20,0,2,-1)")
        sql('UPDATE server_info SET state=0 WHERE id=2')
        r=run('discount',text='stale')
        assert not callbacks(r) and latest(2001)[2]=='100' and sql("SELECT expire_count FROM discounts WHERE hash_id='stale'")=='2',r
        sql('UPDATE server_info SET state=1 WHERE id=2')
        cases.append('actual_invalid_discount_preserves_card_and_stale_target_consumes_nothing')
        # No external transport: actual manual issuance, terminal expiry,
        # admitted receipt and settlement against the original operation.
        state(cartToCartState='on')
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','lifecycle','percent',20,0,1,1)")
        def applied(uid,code):
            run('standard',actor=uid,callback='selectPlan7_1_none')
            pid,old,_,_=latest(uid)
            run('discount',actor=uid,callback='dsc_'+old)
            r=run('discount',actor=uid,text=code)
            h=latest(uid)[1]
            assert h!=old and 'pw_'+h in callbacks(r),r
            return int(pid),old,h
        a,old,ha=applied(2001,'lifecycle')
        b,_,hb=applied(2002,'lifecycle')
        def issue(pid,uid,h,**kw):
            return run('discount_issue_fixture',actor=uid,pay=pid,hash=h,**kw)['events'][0]
        assert issue(a,2001,old)==['denied','discount_quote_changed']
        assert sql("SELECT COUNT(*) FROM discount_redemptions r JOIN discounts d ON d.id=r.discount_id WHERE d.hash_id='lifecycle'")=='0'
        assert issue(a,2001,ha)==['issue','issued']
        ruleid=int(sql("SELECT id FROM discounts WHERE hash_id='lifecycle'"))
        sql(f"UPDATE discounts SET is_active=0,amount=99 WHERE id={ruleid}")
        assert issue(a,2001,ha)==['issue','issued']
        sql(f"UPDATE discounts SET is_active=1,amount=20 WHERE id={ruleid}")
        rr=coupon_quota_preview(ruleid,0)
        assert 'confirm' not in promo_actions(rr),rr
        assert sql(f"SELECT expire_count FROM discounts WHERE id={ruleid}")=='1',rr
        assert sql(f"SELECT COUNT(*) FROM discount_allowance_adjustments WHERE discount_id={ruleid}")=='0'
        sql("UPDATE users SET step='none',temp=NULL WHERE userid=9001")
        rr=coupon_tap(coupon_quota_preview(ruleid,2),'confirm')
        assert sql(f"SELECT expire_count FROM discounts WHERE id={ruleid}")=='2',rr
        assert sql(f"SELECT CONCAT(kind,':',amount,':',previous_remaining) FROM discount_allowance_adjustments WHERE discount_id={ruleid}")=='remaining_edit:2:1'
        coupon_tap(coupon_quota_preview(ruleid,1),'confirm')
        assert issue(b,2002,hb)==['denied','discount_quote_changed']
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='lifecycle'")=='1'
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={a})")=='held'
        clock=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={a}"))+3600
        assert run('discount_expire_fixture',pay=a,clock=clock)['events'][0]==['expire',True]
        assert run('discount_expire_fixture',pay=a,clock=clock)['events'][0]==['expire',False]
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={a})")=='released'
        assert issue(b,2002,hb)==['issue','issued']
        assert run('discount_evidence_fixture',actor=2002,pay=b)['events'][0]==['admit',True]
        rr=run('settle_fixture',actor=2002,pay=b)['events'][0][1]
        assert rr['funding']=='funded',rr
        assert run('settle_fixture',actor=2002,pay=b)['events'][0][1]['credit']['replayed']
        op=rr['operation']
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op}")=='consumed'
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='lifecycle'")=='0'
        # No Native execution occurred; original terminal full refund is
        # sufficient positive no-delivery evidence, not merely a timeout.
        r=run('discount_admin',actor=9001,callback=f'delDiscountConfirm{ruleid}')
        confirm=next(c for c in callbacks(r) if c.startswith(f'delDiscount{ruleid}_'))
        run('discount_admin',actor=9001,callback=confirm)
        assert sql(f"SELECT archived_at IS NOT NULL AND is_active=0 FROM discounts WHERE id={ruleid}")=='1'
        rr=run('discount_refund_fixture',operation=op)['events'][0][1]
        assert rr['status']=='refunded' and rr['retained']==0,rr
        assert run('settle_fixture',actor=2002,pay=b)['events'][0][1]['credit']['replayed']
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op}")=='restored'
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='lifecycle'")=='1'
        cases.append('discount_actual_hold_expiry_settlement_replay_and_full_unfulfilled_restore')
        # Invalid replacement retains the exact previous quote; removing the
        # applied code recovers the original base and invalidates old buttons.
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','lifecycle','percent',20,0,1,1)")
        a,old,ha=applied(2001,'lifecycle')
        run('discount',actor=2001,callback='dsc_'+ha)
        rr=run('discount',actor=2001,text='missing-replacement')
        assert latest(2001)[1]==ha and latest(2001)[2]=='80',rr
        rr=run('discount',actor=2001,callback='dsr_'+ha)
        current=latest(2001)[1]
        assert current!=ha and latest(2001)[2]=='100' and 'pw_'+current in callbacks(rr),rr
        assert run('wallet',hash=ha,expect_denied=True)['events'][0][0]=='denied'
        cases.append('discount_invalid_replacement_remove_and_old_quote_denial')
        # Archived navigation, including empty vs populated and pagination,
        # has exactly one parent Back. Active list retains archive + panel.
        # Use actual archived rows (the lifecycle test already archived one).
        def archive_navigation():
            result=run('discount_admin',actor=9001,callback='discount_codes_archived')
            c=callbacks(result)
            assert c.count('discount_codes')==1 and 'managePanel' not in c and 'discount_codes_archived' not in c,result
            active=callbacks(run('discount_admin',actor=9001,callback='discount_codes'))
            assert active.count('promoHome')==1 and active.count('discount_codes_archived')==1,active
            return c
        assert any(c.startswith('promoO_coupon_') for c in archive_navigation())
        # Temporarily restore the fixture's archived rows in the transaction
        # state only; preserve original fixture history for later cases.
        archived=sql("SELECT id FROM discounts WHERE archived_at IS NOT NULL ORDER BY id").splitlines()
        assert archived
        sql("UPDATE discounts SET archived_at=NULL WHERE archived_at IS NOT NULL")
        assert not any(c.startswith('promoO_coupon_') for c in archive_navigation())
        sql("UPDATE discounts SET archived_at=NOW() WHERE id IN ("+','.join(archived)+")")
        for i in range(21):
            sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use,archived_at) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','navfixture{i}','percent',20,0,1,1,NOW())")
        c=archive_navigation();assert 'discount_codes_archived_2' in c,c
        c=callbacks(run('discount_admin',actor=9001,callback='discount_codes_archived_2'))
        assert c.count('discount_codes')==1 and 'managePanel' not in c and 'discount_codes_archived_1' in c,c
        sql("DELETE FROM discounts WHERE hash_id LIKE 'navfixture%'")
        cases.append('discount_archive_single_parent_back_empty_populated_and_paginated')
        # Actual replacement, exact source ownership, and error outcomes.
        def selector(uid,pid):
            return int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND chat_id={uid} AND purpose IN ('selector','replace_wait') AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','selector-fixture','percent',20,0,-1,-1)")
        pid,_,h=applied(2001,'selector-fixture')
        mid=selector(2001,pid)
        # A different actor or an unregistered, unproven callback is inert.
        for spec in ({'actor':2002,'message_id':mid},{'actor':2001,'message_id':99999,'unproven_button':True}):
            r=run('discount',callback='dsr_'+h,**spec)
            assert latest(2001)[1]==h and all(e[0]=='alert' for e in r['events']),r
        # Two exact old selector refs simulate cards created by v0.12.6.
        duplicate=mid+10000
        sql(f"INSERT INTO payment_message_refs(pay_row_id,chat_id,message_id,purpose) VALUES ({pid},2001,{duplicate},'selector')")
        r=run('discount',actor=2001,callback='dsr_'+h,message_id=mid,record_delete=True)
        current=latest(2001)[1]
        assert current!=h and latest(2001)[2]=='100'
        assert [e[0] for e in r['events']]==['edit','delete'] and r['events'][0][-1]==mid and r['events'][1][1:]==[duplicate,2001],r
        assert 'pw_'+current in callbacks(r) and 'dsr_'+h not in callbacks(r)
        assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE chat_id=2001 AND message_id={duplicate}")=='quote_replaced'
        assert selector(2001,pid)==mid
        # Replay of the stale hash can refresh the same card, never change
        # its current hash/price or open an editor / send another selector.
        r=run('discount',actor=2001,callback='dsr_'+h,message_id=mid,record_delete=True)
        assert latest(2001)[1]==current and [e[0] for e in r['events']]==['alert','edit'],r
        assert run('wallet',hash=h,expect_denied=True)['events'][0][0]=='denied'
        cases.append('discount_remove_edits_same_owned_selector_and_retires_duplicates')
        def rejected(description,code=400):
            return dict(ok=False,error_code=code,description=description)
        for label,outcome,delete,expect in [
            ('missing',rejected('Bad Request: message to edit not found'),None,['edit','send']),
            ('uneditable',rejected("Bad Request: message can't be edited"),dict(ok=True,result=True),['edit','delete','send']),
            ('delete_unknown',rejected("Bad Request: message can't be edited"),{'ok':False},['edit','delete','alert']),
            ('rate_limit',rejected('Too Many Requests: retry after 30',429),None,['edit','alert']),
            ('ambiguous',{'ok':True},None,['edit','alert']),
        ]:
            pid,_,h=applied(2001,'selector-fixture')
            mid=selector(2001,pid)
            opts={'edit_result':outcome,'record_delete':True}
            if delete is not None:opts['delete_result']=delete
            r=run('discount',callback='dsr_'+h,message_id=mid,**opts)
            assert [e[0] for e in r['events']]==expect,(label,r)
            current=latest(2001)[1]
            assert current!=h and latest(2001)[2]=='100'
            if 'send' in expect:
                assert selector(2001,pid)!=mid and 'pw_'+current in callbacks(r),r
                assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='1'
            else:
                assert selector(2001,pid)==mid
                # A later explicit retry recovers the committed presentation
                # without executing the old coupon removal again.
                r=run('discount',callback='dsr_'+h,message_id=mid)
                assert [e[0] for e in r['events']]==['alert','edit'] and latest(2001)[1]==current,r
        cases.append('discount_remove_replacement_requires_definite_old_target_loss')
        # Opening a code editor must retain the still-valid original
        # selector. Invalid typed input reuses it and does not send another card.
        pid,_,h=applied(2001,'selector-fixture')
        mid=selector(2001,pid)
        r=run('discount',callback='dsc_'+h,message_id=mid,record_delete=True)
        assert [e[0] for e in r['events']]==['send'] and selector(2001,pid)==mid,r
        r=run('discount',text='missing-replacement')
        assert [e[0] for e in r['events']]==['send','edit'] and r['events'][-1][-1]==mid,r
        assert latest(2001)[1]==h and latest(2001)[2]=='80'
        cases.append('discount_change_preserves_live_selector_until_result')

        def duplicate_selector(pid,mid):
            duplicate=int(sql('SELECT MAX(message_id)+10000 FROM payment_message_refs WHERE chat_id=2001'))
            sql(f"INSERT INTO payment_message_refs(pay_row_id,chat_id,message_id,purpose) VALUES ({pid},2001,{duplicate},'selector')")
            return duplicate
        # Preferred target lost: a second registered target is tried before
        # any new send, even when the preferred card required deletion.
        for failure in ('missing','uneditable'):
            pid,_,h=applied(2001,'selector-fixture')
            mid=selector(2001,pid);other=duplicate_selector(pid,mid)
            first=rejected('Bad Request: message to edit not found' if failure=='missing' else "Bad Request: message can't be edited")
            r=run('discount',callback='dsr_'+h,message_id=mid,record_delete=True,edit_results=[first])
            assert [e[0] for e in r['events']]==(['edit','edit'] if failure=='missing' else ['edit','delete','edit']),r
            assert r['events'][-1][-1]==other and selector(2001,pid)==other,r
            assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid}")==('message_missing' if failure=='missing' else 'quote_replaced')
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='1'
            assert 'pw_'+latest(2001)[1] in callbacks(r) and latest(2001)[1]!=h
        # A failed redundant delete must not switch the canonical current
        # card to the stale duplicate on a later click.
        pid,_,h=applied(2001,'selector-fixture')
        mid=selector(2001,pid);other=duplicate_selector(pid,mid)
        r=run('discount',callback='dsr_'+h,message_id=mid,record_delete=True,delete_result={'ok':False})
        current=latest(2001)[1]
        assert [e[0] for e in r['events']]==['edit','delete'] and r['events'][0][-1]==mid,r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='2'
        r=run('discount',callback='dsr_'+h,message_id=other,record_delete=True)
        assert [e[0] for e in r['events']]==['alert','edit','delete'] and r['events'][1][-1]==mid,r
        assert r['events'][2][1]==other and latest(2001)[1]==current and selector(2001,pid)==mid
        # Unknown or rate limited preferred edit must not walk to the
        # second known target or send a replacement.
        for outcome in ({'ok':True},rejected('Too Many Requests',429)):
            pid,_,h=applied(2001,'selector-fixture')
            mid=selector(2001,pid);other=duplicate_selector(pid,mid)
            r=run('discount',callback='dsr_'+h,message_id=mid,edit_results=[outcome],record_delete=True)
            assert [e[0] for e in r['events']]==['edit','alert'],r
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='2'
            current=latest(2001)[1]
            r=run('discount',callback='dsr_'+h,message_id=other,record_delete=True)
            assert [e[0] for e in r['events']]==['alert','edit','delete'] and r['events'][1][-1]==mid,r
            assert r['events'][2][1]==other and selector(2001,pid)==mid and latest(2001)[1]==current
        cases.append('discount_reuses_all_registered_targets_and_preserves_canonical_after_cleanup_failure')

        # All old targets definitely lost. An unknown replacement send
        # pins a dispatch marker on the real tombstone, not a fake message.
        pid,_,h=applied(2001,'selector-fixture')
        mid=selector(2001,pid);other=duplicate_selector(pid,mid)
        missing=rejected('Bad Request: message to edit not found')
        r=run('discount',callback='dsr_'+h,message_id=mid,edit_results=[missing,missing],send_result={'ok':True})
        current=latest(2001)[1]
        assert [e[0] for e in r['events']]==['edit','edit','send','alert'],r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait' AND retired_reason='message_missing'")=='1'
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='0'
        for stale in (mid,other):
            r=run('discount',callback='dsr_'+h,message_id=stale,record_delete=True)
            assert [e[0] for e in r['events']]==['alert'],r
        assert run('selector_recover',pay=int(pid))['events']==[['recover',False]]
        delivered=int(sql('SELECT MAX(message_id)+10000 FROM payment_message_refs WHERE chat_id=2001'))
        assert not callbacks(run('discount',callback='dsc_'+current,message_id=delivered,unproven_button=True))
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='1'
        r=run('discount',callback='dsc_'+current,message_id=delivered)
        assert r['user']['step']=='discountCheckout_'+str(pid) and [e[0] for e in r['events']]==['send'],r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='0'
        r=run('discount',text='missing-replacement')
        assert [e[0] for e in r['events']]==['send','edit'] and r['events'][-1][-1]==delivered,r
        assert latest(2001)[1]==current and selector(2001,pid)==delivered
        cases.append('discount_unknown_replacement_send_restart_fence_and_exact_callback_recovery')

        # A successful typed result must be the last actionable message.
        # Reuse the exact original lease and durable replacement marker
        # instead of sending a second active selector beside a stale card.
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','selector-change','percent',50,0,-1,-1)")
        pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
        other=duplicate_selector(pid,mid)
        run('discount',callback='dsc_'+h,message_id=mid)
        r=run('discount',text='selector-change',record_delete=True)
        current=latest(2001)[1]
        assert [e[0] for e in r['events']]==['send','send','delete','delete'],r
        assert set(e[1] for e in r['events'] if e[0]=='delete')=={mid,other}
        assert json.loads(r['events'][0][2]).get('remove_keyboard') is True and 'pw_'+current in callbacks(r)
        assert current!=h and latest(2001)[2]=='50'
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='1'
        assert selector(2001,pid) not in (mid,other)
        old=selector(2001,pid)
        run('discount',callback='dsc_'+current,message_id=old)
        r=run('discount',text='selector-change',record_delete=True)
        assert [e[0] for e in r['events']]==['send','send','delete'] and r['events'][-1][1:]==[old,2001],r
        assert selector(2001,pid)!=old and latest(2001)[1]==current and latest(2001)[2]=='50'
        # No new usage or admission is caused by presentation.
        assert sql(f"SELECT COUNT(*) FROM service_operations WHERE command_kind='checkout' AND command_ref='{pid}'")=='0'
        cases.append('discount_typed_success_appends_new_card_retires_all_old_selectors')

        # New card ACK precedes all cleanup; unknown/rejected deletion
        # cannot initiate a duplicate send. A stale old click refreshes
        # the canonical NEW card and can reconcile the exact old target.
        for failure in ({'ok':True},rejected('Too Many Requests',429),rejected("Bad Request: message can't be deleted")):
            pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
            run('discount',callback='dsc_'+h,message_id=mid)
            r=run('discount',text='selector-change',record_delete=True,delete_result=failure,typed_publication_fault=True)
            current=latest(2001)[1];new=selector(2001,pid)
            assert current!=h and latest(2001)[2]=='50'
            assert [e[0] for e in r['events']]==['send','send','delete'] and new!=mid,r
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='2'
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='0'
            r=run('discount',callback='dsc_'+h,message_id=mid,record_delete=True)
            assert [e[0] for e in r['events']]==['alert','edit','delete'] and r['events'][1][-1]==new and 'pw_'+current in callbacks(r),r
            assert latest(2001)[1]==current and selector(2001,pid)==new
        cases.append('discount_typed_delete_unknown_or_rejected_retains_exact_recovery_target')

        # Changed code AND valid no-op: a rejected replacement must retain
        # the exact old card; edit it in place (no additional message).
        # A rejected edit still leaves the production discount button as
        # a real customer recovery path for the same pay/hash/amount.
        for code in ('selector-change','selector-fixture'):
            for edit_fails in (False,True):
                pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
                run('discount',callback='dsc_'+h,message_id=mid)
                amount='50' if code=='selector-change' else '80'
                opts={'edit_result':{'ok':True}} if edit_fails else {}
                r=run('discount',text=code,record_delete=True,
                    send_results=[{'ok':True,'result':{'chat':{'id':2001},'message_id':mid+1}},rejected('Forbidden',403)],
                    typed_publication_fault=True,**opts)
                current=latest(2001)[1]
                assert (current!=h)==(code=='selector-change') and latest(2001)[2]==amount
                assert [e[0] for e in r['events']]==['send','send','edit'],r
                assert selector(2001,pid)==mid and sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='0'
                if edit_fails:
                    # A same-hash no-op already has the correct original
                    # payment actions. A changed hash refreshes from the
                    # actual old discount callback, not a test-only helper.
                    if current!=h:
                        r=run('discount',callback='dsc_'+h,message_id=mid,record_delete=True)
                        assert [e[0] for e in r['events']]==['alert','edit'] and 'pw_'+current in callbacks(r),r
                    else:
                        r=run('discount',callback='dsc_'+current,message_id=mid)
                        assert r['user']['step']=='discountCheckout_'+str(pid),r
                        r=run('discount',text='missing-replacement')
                        assert [e[0] for e in r['events']]==['send','edit'] and 'pw_'+current in callbacks(r),r
                else:assert 'pw_'+current in callbacks(r),r
                assert latest(2001)[1:3]==[current,amount] and selector(2001,pid)==mid
                assert sql(f"SELECT COUNT(*) FROM service_operations WHERE command_kind='checkout' AND command_ref='{pid}'")=='0'
        cases.append('discount_typed_definite_send_rejection_retains_actual_same_draft_recovery')
        pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
        run('discount',callback='dsc_'+h,message_id=mid)
        r=run('discount',text='selector-change',record_delete=True,
            send_results=[{'ok':True,'result':{'chat':{'id':2001},'message_id':mid+1}},rejected('Too Many Requests',429)],
            typed_publication_fault=True)
        current=latest(2001)[1]
        assert [e[0] for e in r['events']]==['send','send'] and selector(2001,pid)==mid,r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='0'
        r=run('discount',callback='dsc_'+h,message_id=mid)
        assert [e[0] for e in r['events']]==['alert','edit'] and 'pw_'+current in callbacks(r),r
        assert latest(2001)[1:3]==[current,'50'] and selector(2001,pid)==mid
        cases.append('discount_typed_rate_limit_preserves_actual_selector_without_immediate_transport')

        # Unknown ACK: old card remains usable, but old clicks including a
        # same-hash no-op never clear the replacement claim. The actual
        # delivered current-hash callback is the proof of a newer card.
        for code in ('selector-change','selector-fixture'):
            pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
            run('discount',callback='dsc_'+h,message_id=mid)
            r=run('discount',text=code,record_delete=True,
                send_results=[{'ok':True,'result':{'chat':{'id':2001},'message_id':mid+1}},{'ok':True}],typed_publication_fault=True)
            current=latest(2001)[1];amount=latest(2001)[2]
            assert [e[0] for e in r['events']]==['send','send'] and selector(2001,pid)==mid,r
            assert (current!=h)==(code=='selector-change')
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait' AND retired_reason IS NULL")=='1'
            r=run('discount',callback='dsc_'+h,message_id=mid,record_delete=True)
            if h!=current:
                assert [e[0] for e in r['events']]==['alert','edit'] and 'pw_'+current in callbacks(r),r
                r=run('discount',callback='dsc_'+current,message_id=mid)
            assert r['user']['step']=='discountCheckout_'+str(pid),r
            r=run('discount',text=code,record_delete=True)
            assert [e[0] for e in r['events']]==['send','edit'] and selector(2001,pid)==mid,r
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='1'
            delivered=int(sql('SELECT MAX(message_id)+10000 FROM payment_message_refs WHERE chat_id=2001'))
            run('discount',callback='dsc_'+current,message_id=delivered,unproven_button=True)
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='1'
            r=run('discount',callback='dsc_'+current,message_id=delivered,record_delete=True)
            assert r['user']['step']=='discountCheckout_'+str(pid) and selector(2001,pid)==delivered,r
            assert [e[0] for e in r['events']]==['delete','send'] and r['events'][0][1:]==[mid,2001],r
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='0'
            assert latest(2001)[1:3]==[current,amount]
            run('discount',text='missing-replacement')
        cases.append('discount_typed_send_uncertainty_uses_existing_durable_replacement_fence')

        # Actual browser controller interleaved with actual discount route
        # using separate PHP/SQL sessions. The merchant double is local.
        before_keys=sql("SELECT value FROM setting WHERE type='PAYMENT_KEYS'")
        browser_keys=json.loads(before_keys)|{'zarinpal':'fixture-merchant'}
        sql("UPDATE setting SET value='"+json.dumps(browser_keys)+"' WHERE type='PAYMENT_KEYS'")
        state(cartToCartState='on',zarinpal='on')
        def browser(pid,h,**opts):
            return run('browser_issue',pay=int(pid),hash=h,**opts)
        def facts(pid):
            return sql(f"SELECT p.hash_id,p.price,COALESCE(p.checkout_operation_id,0),COALESCE(a.id,0),COALESCE(a.stage,''),CASE WHEN a.id IS NULL THEN 0 ELSE p.price END FROM pays p LEFT JOIN payment_attempts a ON a.pay_row_id=p.id WHERE p.id={pid}").split('\t')
        def wait_gate(key,job):
            path=w/('gate_'+key+'.ready')
            until=time.monotonic()+10
            while not path.exists() and time.monotonic()<until:
                if job.done():raise AssertionError(('gate did not reach transport',key,job.result()))
                time.sleep(.02)
            assert path.exists(),key
        def release_gate(key):
            (w/('gate_'+key+'.go')).write_text('go')
        def assert_browser_projection(pid,mid,h,price,result):
            assert result['http']==302 and ['merchant',price] in result['events'],result
            f=facts(pid)
            assert f[:2]==[h,str(price)] and int(f[2])>0 and int(f[3])>0 and f[4:] == ['pending',str(price)],f
            assert sql(f"SELECT purpose,COALESCE(retired_reason,'active') FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid}")=='status\tactive'
            assert any(e[0]=='edit' and e[-1]==mid for e in result['events']),result
            assert sql(f"SELECT COUNT(*) FROM service_operations WHERE command_kind='checkout' AND command_ref='{pid}'")=='1'
            return f
        # Admission wins while merchant HTTP is still outstanding. A coupon
        # callback must not open/delete/overwrite the admitted selector.
        pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
        with ThreadPoolExecutor(max_workers=2) as pool:
            job=pool.submit(browser,pid,h,transport_gate='merchant',gate_id='admission_first',gate_pay=int(pid))
            try:
                wait_gate('admission_first',job)
                f=facts(pid);assert f[4]=='creating' and f[1]=='80' and int(f[2])>0
                r=run('discount',callback='dsc_'+h,message_id=mid,record_delete=True)
                assert not any(e[0] in ('send','delete') for e in r['events']) and r['user']['step']=='none',r
                assert facts(pid)==f
            finally:release_gate('admission_first')
            result=job.result()
        f=assert_browser_projection(pid,mid,h,80,result)
        again=browser(pid,h)
        assert again['http']==302 and not any(e[0]=='merchant' for e in again['events']) and facts(pid)==f,again
        cases.append('discount_browser_admission_first_original_receipt_and_projection')

        # Prompt opening keeps the original payment selector. Browser
        # admission overlapping the prompt transport must defer, then
        # reopen the original link and promote that exact selector.
        pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
        with ThreadPoolExecutor(max_workers=2) as pool:
            job=pool.submit(run,'discount',callback='dsc_'+h,message_id=mid,record_delete=True,
                transport_gate='send',gate_id='prompt_first',gate_pay=int(pid),update_id=next(event_sequence))
            try:
                wait_gate('prompt_first',job)
                busy=browser(pid,h)
                assert busy['http']!=302 and not busy['events'] and facts(pid)[2:]==['0','0','','0'],busy
            finally:release_gate('prompt_first')
            r=job.result()
        assert [e[0] for e in r['events']]==['send'] and selector(2001,pid)==mid,r
        f=assert_browser_projection(pid,mid,h,80,browser(pid,h))
        r=run('discount',text='missing-replacement')
        assert facts(pid)==f and not callbacks(r),r
        cases.append('discount_browser_prompt_first_preserves_exact_projection')

        # Edit, replacement send and redundant deletion each overlap first
        # browser admission of the newly committed hash. A busy browser may
        # retry only the same quote; no reservation or HTTP occurs early.
        for stage in ('edit','send','delete'):
            pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
            opts={}
            if stage=='send':opts['edit_results']=[missing]
            if stage=='delete':other=duplicate_selector(pid,mid)
            key='selector_'+stage
            with ThreadPoolExecutor(max_workers=2) as pool:
                job=pool.submit(run,'discount',callback='dsr_'+h,message_id=mid,record_delete=True,
                    transport_gate=stage,gate_id=key,gate_pay=int(pid),update_id=next(event_sequence),**opts)
                try:
                    wait_gate(key,job)
                    current=facts(pid)[0]
                    assert current!=h and facts(pid)[1:]==['100','0','0','','0']
                    busy=browser(pid,current)
                    assert busy['http']!=302 and not busy['events'] and facts(pid)[2:]==['0','0','','0'],busy
                    assert browser(pid,h)['http']!=302
                finally:release_gate(key)
                rr=job.result()
            active=selector(2001,pid)
            assert active==mid if stage!='send' else active!=mid
            if stage=='delete':
                assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={other}")=='quote_replaced'
            f=assert_browser_projection(pid,active,current,100,browser(pid,current))
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='1'
            assert facts(pid)==f
        cases.append('discount_browser_admission_overlaps_edit_send_and_redundant_cleanup')
        for stage in ('delete','send'):
            pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
            run('discount',callback='dsc_'+h,message_id=mid)
            key='typed_selector_'+stage
            with ThreadPoolExecutor(max_workers=2) as pool:
                job=pool.submit(run,'discount',text='selector-change',record_delete=True,
                    transport_gate=stage,gate_send_ordinal=1,gate_id=key,gate_pay=pid,update_id=next(event_sequence))
                try:
                    wait_gate(key,job)
                    current=facts(pid)[0]
                    assert current!=h and facts(pid)[1:]==['50','0','0','','0']
                    busy=browser(pid,current)
                    assert busy['http']!=302 and not busy['events'] and facts(pid)[2:]==['0','0','','0'],busy
                    assert browser(pid,h)['http']!=302
                finally:release_gate(key)
                rr=job.result()
            active=selector(2001,pid)
            assert [e[0] for e in rr['events']]==['send','send','delete'] and active!=mid,rr
            assert_browser_projection(pid,active,current,50,browser(pid,current))
        cases.append('discount_browser_admission_overlaps_typed_selector_replacement')
        # Browser can admit the new quote even if Telegram's replacement ACK
        # was lost. The known original card must become its real status;
        # a subsequently delivered replacement callback projects that same
        # original admission and cannot reopen or delete it.
        for code in ('selector-change','selector-fixture'):
            pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
            run('discount',callback='dsc_'+h,message_id=mid)
            r=run('discount',text=code,record_delete=True,
                send_results=[{'ok':True,'result':{'chat':{'id':2001},'message_id':mid+1}},{'ok':True}],typed_publication_fault=True)
            current=latest(2001)[1];price=int(latest(2001)[2])
            assert [e[0] for e in r['events']]==['send','send'] and selector(2001,pid)==mid,r
            assert sql(f"SELECT purpose FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid}")=='replace_wait'
            f=assert_browser_projection(pid,mid,current,price,browser(pid,current))
            delivered=int(sql('SELECT MAX(message_id)+10000 FROM payment_message_refs WHERE chat_id=2001'))
            r=run('discount',callback='dsc_'+current,message_id=delivered,record_delete=True)
            assert r['user']['step']=='none' and not any(e[0] in ('send','delete') for e in r['events']),r
            assert sql(f"SELECT purpose,COALESCE(retired_reason,'active') FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={delivered}")=='status\tactive'
            assert facts(pid)==f and sql(f"SELECT COUNT(*) FROM service_operations WHERE command_kind='checkout' AND command_ref='{pid}'")=='1'
        cases.append('discount_browser_admission_after_typed_unknown_ack_preserves_original_projection')
        sql("UPDATE setting SET value='"+before_keys+"' WHERE type='PAYMENT_KEYS'")
        state(cartToCartState='on')

        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','presentation-only','percent',20,0,1,1)")
        pa,_,ha=applied(2001,'presentation-only')
        mid=int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pa} AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))
        r=run('manual_checkout',callback='pm_b_'+ha,message_id=mid,update_id=next(event_sequence))
        assert 'rs_'+ha in callbacks(r),r
        r=run('manual_checkout',callback='rs_'+ha,message_id=mid,sent_id=mid+1,update_id=next(event_sequence))
        prompt=r['user']['step'].split(':')
        assert len(prompt)>=3,prompt
        cancel='rcg_'+prompt[2]
        # The fixture assigns the actual acknowledged prompt ID.
        r=run('manual_checkout',callback=cancel,message_id=int(prompt[-1]),update_id=next(event_sequence))
        assert r['user']['step']=='none',r
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={pa})")=='held'
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='presentation-only'")=='1'
        cases.append('discount_presentation_cancel_does_not_release_hold')


        # Both customers can quote the last slot, but only one original invoice may hold it.
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','lastslot','percent',20,0,1,1)")
        pa,_,ha=applied(2001,'lastslot')
        pb,_,hb=applied(2002,'lastslot')
        with ThreadPoolExecutor(max_workers=2) as pool:
            left=pool.submit(issue,pa,2001,ha)
            right=pool.submit(issue,pb,2002,hb)
            results=[left.result(),right.result()]
        assert results.count(['issue','issued'])==1,results
        for i,(pid,uid,h) in enumerate([(pa,2001,ha),(pb,2002,hb)]):
            if results[i]!=['issue','issued']:
                assert results[i][0] in ('denied','contention'),results
                assert issue(pid,uid,h)==['denied','discount_quote_changed']
        assert sql("SELECT COUNT(*) FROM discount_redemptions r JOIN discounts d ON d.id=r.discount_id WHERE d.hash_id='lastslot' AND r.state='held'")=='1'
        cases.append('discount_concurrent_last_slot_one_original_hold')
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','admin-overlap','percent',20,0,3,1)")
        overlap=int(sql("SELECT id FROM discounts WHERE hash_id='admin-overlap'"))
        pa,_,ha=applied(2001,'admin-overlap')
        pb,_,hb=applied(2002,'admin-overlap')
        assert issue(pa,2001,ha)==['issue','issued']
        approval=promo_actions(coupon_quota_preview(overlap,2))['confirm']
        with ThreadPoolExecutor(max_workers=2) as pool:
            hjob=pool.submit(issue,pb,2002,hb)
            ejob=pool.submit(run,'promotion_admin',actor=9001,callback=approval)
            held=hjob.result();ejob.result()
        if held[0]=='contention':held=issue(pb,2002,hb)
        assert held==['issue','issued'],held
        assert sql(f"SELECT expire_count FROM discounts WHERE id={overlap}")=='2'
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={overlap} AND state='held'")=='2'
        assert run('discount_evidence_fixture',actor=2002,pay=pb)['events'][0]==['admit',True]
        clock=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={pa}"))+3600
        with ThreadPoolExecutor(max_workers=2) as pool:
            x=pool.submit(run,'discount_expire_fixture',pay=pa,clock=clock)
            y=pool.submit(run,'settle_fixture',actor=2002,pay=pb)
            assert x.result()['events'][0]==['expire',True]
            assert y.result()['events'][0][1]['funding']=='funded'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={overlap}")=='1'
        assert sql(f"SELECT GROUP_CONCAT(state ORDER BY state) FROM discount_redemptions WHERE discount_id={overlap}")=='consumed,released'
        cases.append('discount_admin_edit_overlaps_hold_then_concurrent_consume_release')


        # Historical entries remain intact. A duplicate Telegram delivery cannot
        # grant the same additional allowance twice; zero is not unlimited.
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use,used_by) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','historicgrant','percent',20,0,4,1,'[2001]')")
        rid=int(sql("SELECT id FROM discounts WHERE hash_id='historicgrant'"))
        run('standard',callback='selectPlan7_1_none')
        pid,h,_,_=latest(2001)
        run('discount',callback='dsc_'+h)
        run('discount',text='historicgrant')
        assert latest(2001)[1]==h and latest(2001)[2]=='100'
        opening=next(event_sequence);event=next(event_sequence)
        op=dict(actor=9001,callback=f'editDGrantUser{rid}',update_id=opening,callback_id='grant-opening-one')
        typed=dict(actor=9001,text='2001 1',update_id=event,message_id=event)
        run('discount_admin',**op)
        # Deliberately discard the successful response (commit ACK loss
        # at the caller); the database is the only authoritative outcome.
        run('discount_admin',**typed)
        assert sql("SELECT step FROM users WHERE userid=9001")=='none'
        run('discount_admin',**typed)
        # Replay in independent later processes; no wall-clock value is
        # part of the journal source. Simulate a later processing timestamp
        # on a still-active editor in a separate case below.
        rr=run('discount_admin',**op)
        assert rr['user']['step']=='none',rr
        run('discount_admin',**typed)
        assert sql(f"SELECT COUNT(*) FROM discount_allowance_adjustments WHERE discount_id={rid} AND kind='user_grant'")=='1'
        assert sql(f"SELECT used_by FROM discounts WHERE id={rid}")=='[2001]'
        pid,old,h=applied(2001,'historicgrant')
        before=sql("SELECT wallet FROM users WHERE userid=2001")
        sql("UPDATE users SET wallet=0 WHERE userid=2001")
        r=run('wallet',hash=h)['events'][0][1]
        assert r['status']=='insufficient_funds',r
        assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={rid}")=='0'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='4'
        sql(f"UPDATE users SET wallet={before} WHERE userid=2001")
        cases.append('discount_historical_allowance_grant_replay_and_insufficient_wallet_rollback')
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use,used_by) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','admin-replay','percent',20,0,4,1,'[2001]')")
        rid2=int(sql("SELECT id FROM discounts WHERE hash_id='admin-replay'"))
        def adjustments():
            return sql(f"SELECT kind,amount,COALESCE(previous_remaining,-2),source_ref,input_ref FROM discount_allowance_adjustments WHERE discount_id={rid2} ORDER BY id").splitlines()
        def open_admin(field,**kw):
            assert field=='grant'
            return run('discount_admin',actor=kw.pop('actor',9001),callback=f'editDGrantUser{rid2}',**kw)
        opening2=next(event_sequence);input2=next(event_sequence)
        assert open_admin('grant',update_id=opening2,callback_id='distinct-grant-1')['user']['step']==f'grantDiscountUser{rid2}'
        # Change local processing time of the editor without changing the
        # original event identity (simulates processing in a later process).
        sql("UPDATE users SET temp=JSON_SET(temp,'$.opened_at',UNIX_TIMESTAMP()-10) WHERE userid=9001")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:run('discount_admin',actor=9001,text='2001 2',update_id=input2,message_id=input2),range(2)))
        assert len(adjustments())==1 and adjustments()[0].split('\t')[:3]==['user_grant','2','-2'],results
        original=adjustments()
        assert open_admin('grant',update_id=opening2,callback_id='distinct-grant-1')['user']['step']=='none'
        run('discount_admin',actor=9001,text='2001 2',update_id=input2,message_id=input2)
        assert adjustments()==original
        # New callback generation after an update-ID reset; an earlier
        # consumed input has a higher ID but cannot belong to this editor.
        assert open_admin('grant',update_id=5,callback_id='distinct-grant-2')['user']['step']==f'grantDiscountUser{rid2}'
        r=run('discount_admin',actor=9001,text='2001 2',update_id=input2,message_id=input2)
        assert adjustments()==original and r['user']['step']==f'grantDiscountUser{rid2}',r
        r=run('discount_admin',actor=9001,text='2001 3',update_id=6,message_id=input2+1000000)
        assert r['user']['step']=='none' and len(adjustments())==2 and adjustments()[1].split('\t')[:3]==['user_grant','3','-2']
        assert sql(f"SELECT used_by FROM discounts WHERE id={rid2}")=='[2001]'
        # Consumed opening must not displace an unrelated newer editor.
        r=coupon_amount_open(rid2,callback_id='other-editor')
        before_editor=sql("SELECT step,temp FROM users WHERE userid=9001")
        r=open_admin('grant',update_id=next(event_sequence),callback_id='distinct-grant-1')
        assert sql("SELECT step,temp FROM users WHERE userid=9001")==before_editor
        sql("UPDATE users SET step='none',temp=NULL WHERE userid=9001")
        # A delegated editor loses authority before a write.
        open_admin('grant',actor=2003)
        sql("UPDATE setting SET value='support' WHERE type='ADMIN_ROLE_2003'")
        run('discount_admin',actor=2003,text='2001 1')
        assert len(adjustments())==2
        sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_2003'; UPDATE users SET step='none',temp=NULL WHERE userid=2003")
        cases.append('discount_admin_exact_open_and_input_replay_concurrency_rollover_and_revocation')
        # Replay an old count edit after a distinct committed edit and after
        # actual consumption. It must not overwrite the current remaining.
        old_preview=coupon_quota_preview(rid2,6)
        old_confirmation=promo_actions(old_preview)['confirm']
        coupon_tap(old_preview,'confirm')
        coupon_tap(coupon_quota_preview(rid2,5),'confirm')
        cp,_,ch=applied(2001,'admin-replay')
        assert run('wallet',hash=ch)['events'][0][1]['status']=='funded'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid2}")=='4'
        before=adjustments()
        run('promotion_admin',actor=9001,callback=old_confirmation)
        assert adjustments()==before and sql(f"SELECT expire_count FROM discounts WHERE id={rid2}")=='4'
        cases.append('discount_admin_remaining_edit_replay_after_intervening_consumption')
        # A committed old grant input must not become a new staged policy.
        other=int(sql("SELECT id FROM discounts WHERE hash_id='historicgrant'"))
        r=coupon_amount_open(other)
        r=run('promotion_admin',actor=9001,text='2001 2',message_id=input2)
        assert sql(f"SELECT CONCAT(type,':',amount) FROM discounts WHERE id={other}")=='percent:20'
        assert json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft']['amount']==20
        sql("UPDATE users SET step='none',temp=NULL WHERE userid=9001")
        cases.append('discount_admin_consumed_input_cannot_modify_other_rule')

        # Actual rendered toggle token is single-use even after ABA;
        # archive confirmation is owned by the precise warning generation.
        def toggle():
            rr=run('discount_admin',actor=9001,callback='discount_codes')
            return next(c for c in callbacks(rr) if c.startswith(f'toggleDiscount{rid2}_'))
        first=toggle()
        run('discount_admin',actor=9001,callback=first)
        second=toggle()
        assert first!=second and sql(f"SELECT is_active FROM discounts WHERE id={rid2}")=='0'
        run('discount_admin',actor=9001,callback=second)
        run('discount_admin',actor=9001,callback=first)
        assert sql(f"SELECT is_active FROM discounts WHERE id={rid2}")=='1'
        def archive():
            rr=run('discount_admin',actor=9001,callback=f'delDiscountConfirm{rid2}')
            return next(c for c in callbacks(rr) if c.startswith(f'delDiscount{rid2}_'))
        stale=archive()
        run('discount_admin',actor=9001,callback='discount_codes')
        run('discount_admin',actor=9001,callback=stale)
        assert sql(f"SELECT archived_at IS NULL FROM discounts WHERE id={rid2}")=='1'
        current=archive()
        assert current!=stale
        run('discount_admin',actor=9001,callback=stale)
        assert sql(f"SELECT archived_at IS NULL FROM discounts WHERE id={rid2}")=='1'
        run('discount_admin',actor=9001,callback=current)
        assert sql(f"SELECT archived_at IS NOT NULL AND is_active=0 FROM discounts WHERE id={rid2}")=='1'
        cases.append('discount_admin_toggle_aba_and_archive_confirmation_ownership')

        state()

        for method in ('walletState','zarinpal','cartToCartState'):
            state(walletState='off',**{method:'on'}) if method!='walletState' else state()
            assert 'selectServer2_none' in callbacks(run('shortcut',text='/buy')),method
            assert 'selectServer2_none' in callbacks(run('entry',callback='buySubscription')),method
        state(gatewayAudience={'wallet':'agents'})
        assert 'selectServer2_none' in callbacks(run('shortcut',text='/buy'))
        assert 'selectServer2_none' in callbacks(run('entry',callback='buySubscription'))
        assert 'agentOneBuy' in callbacks(run('shortcut',actor=2002,text='/buy'))
        state(gatewayPhoneAssurance={'version':1,'methods':{'wallet':{'mode':'iran_mobile','exemption':None,'exempt_users':[]}}})
        r=run('shortcut',text='/buy')
        assert 'selectServer2_none' in callbacks(r) and 'request_contact' not in json.dumps(r),r
        state()
        assert run('shortcut',text='/mysubs')['events'], 'owner scoped empty subscriptions'
        oid=run('seed_order')['events'][0][1]
        assert f'orderDetails{oid}' in callbacks(run('shortcut',text='/mysubs'))
        assert f'orderDetails{oid}' not in callbacks(run('shortcut',actor=2002,text='/mysubs'))
        r=run('renew',callback=f'renewAccount{oid}')
        redeem(2001,r,'renew','renew','mainMenu',80)
        cases.append('actual_owned_renewal_discount_and_subscription_shortcut')
        # Same owner can prepare unrelated purchase and renewal quotes, but
        # the serialized per-user allowance must reject the second hold.
        state(cartToCartState='on')
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','sameuser-slot','percent',20,0,3,1)")
        pa,_,ha=applied(2001,'sameuser-slot')
        run('renew',callback=f'renewAccount{oid}')
        pb,old,_,_=latest(2001);pb=int(pb)
        run('discount',callback='dsc_'+old)
        rr=run('discount',text='sameuser-slot')
        hb=latest(2001)[1];assert hb!=old and 'pw_'+hb in callbacks(rr),rr
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(issue,pa,2001,ha),pool.submit(issue,pb,2001,hb,mode='renew')]
            results=[j.result() for j in jobs]
        assert results.count(['issue','issued'])==1,results
        for i,(pid,h,mode) in enumerate([(pa,ha,'standard'),(pb,hb,'renew')]):
            if results[i]!=['issue','issued']:
                assert results[i][0] in ('denied','contention'),results
                assert issue(pid,2001,h,mode=mode)==['denied','discount_quote_changed']
        assert sql("SELECT COUNT(*) FROM discount_redemptions r JOIN discounts d ON d.id=r.discount_id WHERE d.hash_id='sameuser-slot' AND r.state='held'")=='1'
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='sameuser-slot'")=='3'
        for pid in (pa,pb):
            if sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='1':
                clock=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={pid}"))+3600
                assert run('discount_expire_fixture',pay=pid,clock=clock)['events'][0]==['expire',True]
        cases.append('discount_concurrent_same_user_allowance_across_distinct_families')
        state()

        # Deny new commands for an actual trial even if its template or
        # historical amount/agent flag changes. No provider call is permitted.
        sql("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) SELECT 14,catid,server_id,'Trial fixture',duration_seconds,volume_bytes,0,descr,active,date,provider_group_ids FROM server_plans WHERE id=7")
        trial=run('seed_order',trial=True)['events'][0][1]
        before=sql("SELECT COUNT(*) FROM pays")
        for phase in (0,1):
            if phase:
                sql(f"UPDATE orders_list SET amount=100,agent_bought=1 WHERE id={trial}; UPDATE server_plans SET price=100 WHERE id=14")
            for route,callback in [('renew',f'renewAccountAsk{trial}'),('renew',f'renewAccount{trial}'),('extensions',f'increaseADay{trial}'),('extensions',f'increaseAVolume{trial}')]:
                r=run(route,callback=callback)
                assert not callbacks(r),r
                assert sql("SELECT COUNT(*) FROM pays")==before
        sql(f"UPDATE orders_list SET amount=0,agent_bought=0 WHERE id={trial}; UPDATE server_plans SET price=0,active=0 WHERE id=14")
        for flag,route,callback in [('renewAccountState','renew',f'renewAccount{oid}'),('increaseTimeState','extensions',f'increaseADay{oid}'),('increaseVolumeState','extensions',f'increaseAVolume{oid}'),('sellState','renew',f'renewAccount{oid}')]:
            state(**{flag:'off'})
            r=run(route,callback=callback)
            assert not callbacks(r) and sql("SELECT COUNT(*) FROM pays")==before,(flag,r)
        state()
        r=run('renew',callback=f'renewAccount{oid}')
        pid,h,*_=latest(2001)
        assert 'pw_'+h in callbacks(r),r
        state(renewAccountState='off')
        before_wallet=sql("SELECT wallet FROM users WHERE userid=2001")
        before_ops=sql("SELECT COUNT(*) FROM service_operations")
        r=run('wallet',hash=h,expect_denied=True)
        assert any(e[0]=='denied' for e in r['events']),r
        assert sql("SELECT wallet FROM users WHERE userid=2001")==before_wallet and sql("SELECT COUNT(*) FROM service_operations")==before_ops
        state()
        cases.append('managed_trial_policy_and_revoked_draft_denied_before_effect')


        assert 'selectServer2_none' not in callbacks(run('shortcut',text='/buy',forced='@fixture',member=False))
        assert 'haveJoined/start buy' in callbacks(run('shortcut',text='/buy',forced='@fixture',member=False))
        assert 'selectServer2_none' in callbacks(run('shortcut',callback='haveJoined/start buy',forced='@fixture',member=True))
        for callback,expected in [('shortcutBuy','selectServer2_none'),('shortcutMySubs',f'orderDetails{oid}')]:
            r=run('shortcut',callback=callback,record_delete=True)
            assert expected in callbacks(r) and not any(e[0] in ('edit','delete') for e in r['events']),r
        assert 'haveJoined/start buy' in callbacks(run('shortcut',callback='shortcutBuy',forced='@fixture',member=False))
        assert 'agentOneBuy' in callbacks(run('shortcut',actor=2002,callback='shortcutBuy'))
        state(sellState='off')
        assert 'selectServer2_none' not in callbacks(run('shortcut',callback='shortcutBuy'))
        state()
        cases.append('wallet_credit_shortcuts_preserve_evidence_and_current_entry_guards')
        state(botState='off')
        assert 'selectServer2_none' not in callbacks(run('shortcut',text='/buy'))
        state()
        sql("UPDATE users SET step='banned' WHERE userid=2001")
        assert 'selectServer2_none' not in callbacks(run('shortcut',text='/buy'))
        sql("UPDATE users SET step='none' WHERE userid=2001")
        r=run('shortcut',actor=2019,text='/start buy')
        assert r['user'] and 'selectServer2_none' in callbacks(r),r
        def removed(r):
            return any(e[0]=='send' and e[2] and json.loads(e[2]).get('remove_keyboard') is True for e in r['events'])
        sql("UPDATE users SET step='none' WHERE userid=2001")
        cancel=subprocess.check_output(['php','-r',"require 'messages/loader.php';echo achbotMessage('legacy_buttons.cancel');"],cwd=ROOT,text=True)
        r=run('cancel_idle',actor=2001,text=cancel)
        assert removed(r) and r['user']['step']=='none',r
        canceled=subprocess.check_output(['php','-r',"require 'messages/loader.php';echo achbotMessage('legacy_messages.operation_canceled');"],cwd=ROOT,text=True)
        assert not any(canceled in str(e[1]) for e in r['events'] if e[0]=='send'),r
        if args.section=='all':
            cases.extend(check_plan_metadata_editors(sql,run))
            cases.extend(check_custom_rate_settings(sql,run))
        cases.append('terminal_reply_keyboard_removed_and_idle_cancel_not_false_success')
        cases.append('actual_shortcuts_and_callback_share_purchase_methods_and_entry_gates')
        # Trial-only category and server, with an explicit custom purpose.
        sql("INSERT INTO server_categories(id,title,parent,active) VALUES (3,'Trial category',0,1)")
        sql("INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (8,'Trial server','10','fixture','',1,1); INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled) VALUES (8,'https://fixture.invalid','pasarguard','fixture','fixture',8,REPEAT('b',32),'5.5.1',1)")
        sql("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) VALUES (80,3,8,'Trial only',86400,1073741824,0,'description',1,'fixture','[1]'),(81,1,2,'Mixed trial',86400,1073741824,0,'description',1,'fixture','[1]'),(82,3,2,'Only trial category',86400,1073741824,0,'description',1,'fixture','[1]')")
        state(plandelkhahState='off',testAccount='on')
        assert 'selectServer8_none' not in callbacks(run('entry',callback='buySubscription'))
        assert 'selectCategory3_2_none' not in callbacks(run('catalogue',callback='selectServer2_none'))
        assert not {'selectPlan81_1_none','catalogueDetail81_1_none_standard_0'}.intersection(callbacks(run('catalogue',callback='selectCategory1_2_none')))
        assert 'freeTrial80_normal' in callbacks(run('trial_catalogue',callback='getTestAccount'))
        assert 'freeTrial81_normal' in callbacks(run('trial_catalogue',callback='getTestAccount'))
        assert 'freeTrial7_normal' not in callbacks(run('trial_catalogue',callback='getTestAccount'))
        assert 'Trial only' not in json.dumps(run('capacity',callback='availableServers2'))
        before=sql('SELECT COUNT(*) FROM pays')
        run('standard',callback='selectPlan80_3_none')
        assert sql('SELECT COUNT(*) FROM pays')==before
        state(plandelkhahState='on')
        assert 'selectServer8_none' not in callbacks(run('entry',callback='buySubscription'))
        assert 'selectCategory3_2_none' not in callbacks(run('catalogue',callback='selectServer2_none'))
        assert 'selectCustomPlan3_8_none' not in callbacks(run('catalogue',callback='selectCategory3_8_none'))
        assert 'selectCustomePlan80_3_none' not in callbacks(run('catalogue',callback='selectCustomPlan3_8_none'))
        mixed=callbacks(run('catalogue',callback='selectCustomPlan1_2_none'))
        assert 'catalogueDetail7_1_none_custom_0' in mixed and not {'selectCustomePlan81_1_none','catalogueDetail81_1_none_custom_0'}.intersection(mixed),mixed
        assert 'selectServer8_much' not in callbacks(run('entry',actor=2002,callback='agentMuchBuy'))
        stock=run('capacity',callback='availableServers2')
        assert stock['events'][0][1]==catalog_message('bot.bot.process_callback_query.message.e8f25aae49'),stock
        rows=json.loads(stock['events'][0][2])['inline_keyboard']
        assert len(rows[0])==3 and rows[1][1]['text']=='Plan 7' and rows[1][2]['text']=='Server 2',rows
        assert 'Trial only' not in json.dumps(stock) and 'Mixed trial' not in json.dumps(stock),stock
        def menu_buttons(actor):
            menu=run('menu',actor=actor)
            return [b for row in json.loads(menu['events'][0][1])['inline_keyboard'] for b in row]
        assert not any(b.get('callback_data') in ('availableServers','availableServers2') for b in menu_buttons(2001))
        for actor in (2002,9001):
            buttons=menu_buttons(actor)
            assert any(b['text']==catalog_message('legacy_buttons.individual_existence') and b.get('callback_data')=='availableServers2' for b in buttons),buttons
        # Hiding a redundant ordinary-customer Home button is not a new
        # authorization restriction on the existing read-only stock route.
        assert run('capacity',actor=2001,callback='availableServers2')['events']
        state(agencyState='off')
        assert not any(b.get('callback_data')=='availableServers2' for b in menu_buttons(2002))
        state(individualExistence='off')
        for actor in (2001,2002,9001):
            assert not any(b.get('callback_data')=='availableServers2' for b in menu_buttons(actor))
        assert not run('capacity',callback='availableServers2')['events']
        state(remark='manual')
        sql("UPDATE users SET step='none' WHERE userid IN (2001,2002)")
        assert run('standard',callback='selectPlan80_3_none')['user']['step']=='none'
        assert run('standard',actor=2002,callback='selectPlan81_1_much')['user']['step']=='none'
        assert run('catalogue',callback='selectCustomePlan81_1_none')['user']['step']=='none'
        sql("UPDATE users SET step='enterCustomPlanName81_1_2_3_none' WHERE userid=2001")
        run('catalogue',text='custom12345')
        assert sql('SELECT COUNT(*) FROM pays')==before
        state()
        sql("UPDATE users SET step='none' WHERE userid=2001")
        cases.append('actual_trial_only_and_mixed_catalogue_purpose_and_custom_gate')
        # A previously displayed commercial quote must not buy a plan which
        # has since become a dedicated trial. Neither path may reserve funds.
        for mode in ('standard','custom'):
            if mode=='custom':
                sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_none' WHERE userid=2001")
                r=run('catalogue',text='custom12345')
            else:
                r=run('standard',callback='selectPlan7_1_none')
            _,h,_,_=latest(2001)
            assert 'pw_'+h in callbacks(r),r
            queries=['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM service_effects','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet,freetrial FROM users WHERE userid=2001','SELECT COUNT(*) FROM orders_list']
            snapshot=tuple(sql(q) for q in queries)
            sql('UPDATE server_plans SET price=0 WHERE id=7')
            denied=run('wallet',hash=h,expect_denied=True)
            assert denied['events'][0]==['denied','service_plan_unavailable'],denied
            assert tuple(sql(q) for q in queries)==snapshot
            sql('UPDATE server_plans SET price=100 WHERE id=7')
        cases.append('actual_trial_conversion_refuses_existing_unfunded_standard_and_custom_drafts')

        # Configured zero-price agent and primary owner use exact service
        # command, not trial entitlement or a fabricated monetary debit.
        state(walletState='off')
        sql("UPDATE users SET discount_percent='{\"normal\":100}' WHERE userid=2002")
        # No monetary method is enabled. Authorized zero standard and
        # custom offers remain selectable throughout the catalogue.
        assert 'selectServer2_none' in callbacks(run('entry',callback='buySubscription'))
        assert 'selectServer2_one' in callbacks(run('entry',actor=2002,callback='agentOneBuy'))
        assert 'selectServer2_much' in callbacks(run('entry',actor=2002,callback='agentMuchBuy'))
        assert 'selectServer2_none' in callbacks(run('entry',actor=9001,callback='buySubscription'))
        assert 'selectCategory1_2_one' in callbacks(run('catalogue',actor=2002,callback='selectServer2_one'))
        cb=callbacks(run('catalogue',actor=2002,callback='selectCategory1_2_one'))
        assert 'catalogueDetail7_1_one_standard_0' in cb and 'selectCustomPlan1_2_one' in cb,cb
        assert 'catalogueDetail7_1_none_standard_0' in callbacks(run('catalogue',callback='selectCategory1_2_none'))
        cases.append('zero_commercial_catalogue_without_any_monetary_method')
        def free_checkout(uid,r,count):
            pid,h,price,qty=latest(uid)
            assert int(price)==0 and max(1,int(qty))==count,r
            assert 'pw_'+h in callbacks(r),r
            assert not any(x.startswith('freeTrial') for x in callbacks(r)),r
            before=sql(f'SELECT wallet,freetrial FROM users WHERE userid={uid}')
            debit_count=sql('SELECT COUNT(*) FROM wallet_entries')
            funded=run('wallet',actor=uid,hash=h)['events'][0][1]
            assert funded['status']=='funded',funded
            quote=json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={funded['operation']}"))['request']
            assert quote['price']==0 and quote['quantity']==count and quote['plan_id']==7,quote
            assert sql(f'SELECT debit_entry_id IS NULL FROM service_operations WHERE id={funded["operation"]}')=='1'
            assert sql('SELECT COUNT(*) FROM wallet_entries')==debit_count
            assert sql(f'SELECT wallet,freetrial FROM users WHERE userid={uid}')==before
            assert run('wallet',actor=uid,hash=h)['events'][0][1]['status']=='already_funded'
        free_checkout(2002,run('standard',actor=2002,callback='selectPlan7_1_one'),1)
        free_checkout(2002,run('standard',actor=2002,callback='selectPlan7_1_none'),1)
        run('standard',actor=2002,callback='selectPlan7_1_much')
        free_checkout(2002,run('standard',actor=2002,text='3'),3)
        free_checkout(9001,run('standard',actor=9001,callback='selectPlan7_1_none'),1)
        cases.append('actual_zero_agent_single_bulk_and_primary_commercial_no_money_or_trial')
        # An originally authorized zero commercial draft is not a grant after
        # its configured agency entitlement changes before reservation.
        r=run('standard',actor=2002,callback='selectPlan7_1_one')
        _,h,price,_=latest(2002)
        assert int(price)==0 and 'pw_'+h in callbacks(r),r
        before=tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM service_effects','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet,freetrial FROM users WHERE userid=2002'])
        for value in [50,"100junk"]:
            sql("UPDATE users SET discount_percent='"+json.dumps({'normal':value})+"' WHERE userid=2002")
            denied=run('wallet',actor=2002,hash=h,expect_denied=True)
            assert denied['events'][0]==['denied','checkout_zero_commercial_changed'],denied
            assert before==tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM service_effects','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet,freetrial FROM users WHERE userid=2002'])
        cases.append('zero_commercial_current_agency_authorization_rechecked_before_reservation')
        # A committed revocation wins before the actual reservation even
        # when the original draft is valid and the callback is already waiting.
        # Hold the real affected row, prove lock contention, then COMMIT.
        changes=[
            ("UPDATE users SET is_agent=0 WHERE userid=2002",
             "UPDATE users SET is_agent=1 WHERE userid=2002"),
            ("UPDATE server_plans SET price=0 WHERE id=7",
             "UPDATE server_plans SET price=100 WHERE id=7"),
            ("UPDATE setting SET value=JSON_SET(value,'$.agencyState','off') WHERE type='BOT_STATES'",
             "UPDATE setting SET value=JSON_SET(value,'$.agencyState','on') WHERE type='BOT_STATES'"),
        ]
        sql("""UPDATE users SET discount_percent='{"normal":100}' WHERE userid=2002""")
        client=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--batch','--skip-column-names','--unbuffered',DB]
        for index,(revoke,restore) in enumerate(changes):
            holder=subprocess.Popen(client,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                holder.stdin.write("START TRANSACTION; "+revoke+"; SELECT 'locked';\n");holder.stdin.flush()
                assert holder.stdout.readline().strip()=='locked'
                with ThreadPoolExecutor(max_workers=1) as pool:
                    waiting=pool.submit(run,'wallet',actor=2002,hash=h,expect_denied=True,expect_conflict=True)
                    try:
                        end=time.monotonic()+5
                        while time.monotonic()<end:
                            processes=sql("SHOW FULL PROCESSLIST")
                            expected=('idx_users_userid_v1','category_active','LOCK IN SHARE MODE')[index]
                            if any(expected in line and ('FOR UPDATE' in line or 'LOCK IN SHARE MODE' in line)
                                   for line in processes.splitlines()):break
                            assert not waiting.done(),waiting.result()
                            time.sleep(.05)
                        else:raise AssertionError(('reservation_did_not_reach_locked_query',index,processes))
                    finally:
                        holder.stdin.write("COMMIT;\n");holder.stdin.flush()
                    denied=waiting.result(timeout=15)
                    assert denied['events'][0] in (['denied','checkout_zero_commercial_changed'],['snapshot_conflict',1020]),denied
                    assert before==tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM service_effects','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet,freetrial FROM users WHERE userid=2002'])
                    fresh=run('wallet',actor=2002,hash=h,expect_denied=True)
                    assert fresh['events'][0]==['denied','checkout_zero_commercial_changed'],fresh
                assert before==tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM service_effects','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet,freetrial FROM users WHERE userid=2002'])
            finally:
                holder.stdin.close()
                holder.wait(timeout=5)
                sql(restore)
        cases.append('zero_commercial_synchronized_role_plan_policy_revocation_before_reservation')
        # The custom wizard shares the price calculator and the original
        # monetary method gate. Raw zero must be proven from configured
        # rates or the current agency entitlement; redeemed discounts are
        # separately authorized before consumption.
        state()
        sql("""UPDATE users SET discount_percent='{"normal":100}' WHERE userid=2002""")
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_one' WHERE userid=2002")
        r=run('catalogue',actor=2002,text='agencyzero12345')
        pid,h,price,_=latest(2002)
        assert int(price)==0 and 'pw_'+h in callbacks(r),r
        assert json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={pid}"))['zero_custom']=='agency'
        state(agencyState='off')
        denied=run('wallet',actor=2002,hash=h,expect_denied=True)
        assert denied['events'][0]==['denied','checkout_zero_custom_changed'],denied
        state()
        sql("""UPDATE users SET discount_percent='{"normal":50}' WHERE userid=2002""")
        denied=run('wallet',actor=2002,hash=h,expect_denied=True)
        assert denied['events'][0]==['denied','checkout_zero_custom_changed'],denied
        sql("""UPDATE users SET discount_percent='{"normal":100}' WHERE userid=2002""")
        before=sql("SELECT wallet,freetrial FROM users WHERE userid=2002")
        ledger=sql("SELECT COUNT(*) FROM wallet_entries")
        funded=run('wallet',actor=2002,hash=h)['events'][0][1]
        assert funded['status']=='funded',funded
        assert sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={funded['operation']}")=='1'
        assert sql("SELECT wallet,freetrial FROM users WHERE userid=2002")==before
        assert sql("SELECT COUNT(*) FROM wallet_entries")==ledger
        state(gbPrice=0,dayPrice=0)
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_none' WHERE userid=2001")
        r=run('catalogue',text='configzero12345')
        pid,h,price,_=latest(2001)
        assert int(price)==0 and 'pw_'+h in callbacks(r),r
        assert json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={pid}"))['zero_custom']=='configured_rates'
        state(gbPrice=1,dayPrice=0)
        denied=run('wallet',hash=h,expect_denied=True)
        assert denied['events'][0]==['denied','checkout_zero_custom_changed'],denied
        state(gbPrice=0,dayPrice=0,walletState='off')
        assert 'selectServer2_none' in callbacks(run('entry',callback='buySubscription'))
        assert 'selectCustomPlan1_2_none' in callbacks(run('catalogue',callback='selectCategory1_2_none'))
        assert 'catalogueDetail7_1_none_standard_0' in callbacks(run('catalogue',callback='selectCategory1_2_none'))
        funded=run('wallet',hash=h)['events'][0][1]
        assert funded['status']=='funded',funded
        assert sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={funded['operation']}")=='1'
        assert run('wallet',hash=h)['events'][0][1]['status']=='already_funded'
        state()
        sql("UPDATE users SET step='selectCustomPlanGB7_1_none' WHERE userid=2001")
        assert run('catalogue',text='1e2')['user']['step']=='selectCustomPlanGB7_1_none'
        assert run('catalogue',text='2')['user']['step']=='selectCustomPlanDay7_1_2_none'
        assert run('catalogue',text='3')['user']['step']=='enterCustomPlanName7_1_2_3_none'
        cases.append('zero_custom_configured_rates_and_agency_without_monetary_methods')
        state(testAccount='on',renewAutoState='on')
        r=run('standard',callback='selectPlan7_1_none')
        pid,h,price,_=latest(2001)
        assert int(price)>0 and 'pw_'+h in callbacks(r),r
        before=tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet FROM users WHERE userid=2001'])
        sql('UPDATE server_plans SET active=1,price=0 WHERE id=14')
        state(sellState='off',testAccount='on',renewAutoState='on')
        denied=run('wallet',hash=h,expect_denied=True)
        assert denied['events'][0]==['denied','checkout_sales_disabled'],denied
        assert tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet FROM users WHERE userid=2001'])==before
        assert 'buySubscription' not in callbacks(run('menu'))
        assert 'getTestAccount' in callbacks(run('menu'))
        assert 'freeTrial14_normal' in callbacks(run('trial_catalogue',callback='getTestAccount'))
        state(sellState='off',testAccount='off',renewAutoState='on')
        assert 'getTestAccount' not in callbacks(run('menu'))
        assert 'buySubscription' in callbacks(run('menu',actor=9001))
        for actor in (2001,2002,2003,2004):
            assert not set(callbacks(run('menu',actor=actor))) & {'buySubscription','agentOneBuy','agentMuchBuy'}
            assert 'increaseMyWallet' in callbacks(run('menu',actor=actor))
            assert not any(x.startswith('selectServer') for x in callbacks(run('entry',actor=actor,callback='buySubscription')))
            assert not any(x.startswith('selectServer') for x in callbacks(run('shortcut',actor=actor,text='/buy')))
            assert not callbacks(run('catalogue',actor=actor,callback='selectCategory1_2_none'))
        assert 'selectServer2_none' in callbacks(run('entry',actor=9001,callback='buySubscription'))
        cases.append('sales_closure_denies_unissued_positive_quote_preserves_independent_trial_switch')
        # The original valid code is consumed atomically even when all
        # monetary methods are disabled after the positive draft was issued.
        state()
        run('standard',callback='selectPlan7_1_none')
        pid,h,price,_=latest(2001)
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','nomoneyfull','percent',100,0,1,-1)")
        state(walletState='off')
        mid=selector(2001,pid)
        run('discount',callback='dsc_'+h)
        r=run('discount',text='nomoneyfull',record_delete=True)
        h=latest(2001)[1]
        assert 'pw_'+h in callbacks(r),r
        assert [e[0] for e in r['events']]==['send','send','delete'] and r['events'][-1][1:]==[mid,2001] and selector(2001,pid)!=mid,r
        assert any(b.get('text')==catalog_message('purchase.select_plan.button.8719396e1e') for e in r['events'] if e[0]=='send' and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row),r
        assert sql(f"SELECT price FROM pays WHERE id={pid}")=='0'
        before=sql("SELECT COUNT(*) FROM wallet_entries")
        op=run('wallet',hash=h)['events'][0][1]
        assert op['status']=='funded' and sql("SELECT COUNT(*) FROM wallet_entries")==before
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
        cases.append('full_discount_zero_confirmation_without_wallet_or_gateway')
        # Fresh discount discovery works for each existing commercial route
        # with all monetary methods off, or an ineligible method audience.
        no_method_notice='⚠️ هیچ روش پرداختی برای مبلغ فعلی در دسترس نیست. کد تخفیف در صورتی قابل استفاده است که مبلغ نهایی صفر شود یا یکی از روش\u200cهای پرداخت برای مبلغ جدید در دسترس باشد.'
        def buttons(r):
            return [b for e in r['events'] if e[0] in ('send','edit') and len(e)>2 and e[2]
                for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row]
        def no_money_card(r,pid):
            cb=callbacks(r)
            assert 'dsc_'+sql(f'SELECT hash_id FROM pays WHERE id={pid}') in cb,r
            assert not any(b.get('url') or b.get('callback_data','').startswith(('payBuyWith','payCustomWith','payRenewWith','pm_','mcm_')) for b in buttons(r)),r
            assert sum(no_method_notice in e[1] for e in r['events'] if e[0] in ('send','edit'))==1,r
        def reject_partial(uid,r,tag,discount_type='percent',amount=20,maximum=None,stale_state=None,stale_keys=None,**configuration):
            pid,h,price,_=latest(uid)
            no_money_card(r,pid)
            run('discount',actor=uid,callback='dsc_'+h)
            max_value='NULL' if maximum is None else str(maximum)
            sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use,max_discount) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','{tag}','{discount_type}',{amount},0,2,-1,{max_value})")
            queries=[f"SELECT * FROM pays WHERE id={pid}",f"SELECT * FROM discounts WHERE hash_id='{tag}'",
                'SELECT COUNT(*) FROM wallet_entries','SELECT COUNT(*) FROM service_operations',
                'SELECT COUNT(*) FROM payment_attempts','SELECT id,ucount FROM server_info ORDER BY id']
            # Message tracking may change after rendering; compare actual
            # immutable draft/discount and financial fields instead.
            queries[0]=f"SELECT price,checkout_draft_context,state,checkout_operation_id FROM pays WHERE id={pid}"
            snapshot=tuple(sql(q) for q in queries)
            extra=dict(configuration)
            if stale_state is not None:extra['stale_state']=stale_state
            if stale_keys is not None:extra['stale_keys']=stale_keys
            rr=run('discount',actor=uid,text=tag,**extra)
            no_money_card(rr,pid)
            assert not any(e[0]=='notice' for e in rr['events']),rr
            assert tuple(sql(q) for q in queries)==snapshot,(tag,rr)
            assert rr['user']['step']=='none',rr
            return rr
        state(walletState='off')
        sql("UPDATE users SET discount_percent='{\"normal\":0}' WHERE userid=2002")
        for uid,mode,back,quantity,tag in [(2001,'standard','selectCategory1_2_none',1,'freshordinary'),
                (2002,'standard','selectCategory1_2_one',1,'freshagent'),
                (2002,'standard','selectCategory1_2_much',3,'freshbulk'),
                (2001,'custom','mainMenu',1,'freshcustom'),
                (2002,'custom','mainMenu',1,'freshagentcustom')]:
            if mode=='custom':
                role='one' if uid==2002 else 'none'
                assert 'selectCustomPlan1_2_'+role in callbacks(run('catalogue',actor=uid,callback='selectCategory1_2_'+role))
                run('catalogue',actor=uid,callback='selectCustomePlan7_1_'+role)
                run('catalogue',actor=uid,text='2')
                run('catalogue',actor=uid,text='3')
                r=run('catalogue',actor=uid,text='custom12345')
            elif quantity>1:
                run('standard',actor=uid,callback='selectPlan7_1_much')
                r=run('standard',actor=uid,text=str(quantity))
            else:
                r=run('standard',actor=uid,callback='selectPlan7_1_'+('one' if uid==2002 else 'none'))
            pid,h,price,_=latest(uid)
            assert int(price)>0,(tag,r)
            before=sql(f"SELECT wallet,freetrial FROM users WHERE userid={uid}")
            ledger=sql("SELECT COUNT(*) FROM wallet_entries")
            r=reject_partial(uid,r,tag+'partial','amount',1)
            r=reject_partial(uid,r,tag+'capped','percent',100,1)
            r=redeem(uid,r,tag+'full',mode,back,0,quantity,True)
            assert sql(f"SELECT wallet,freetrial FROM users WHERE userid={uid}")==before
            assert sql("SELECT COUNT(*) FROM wallet_entries")==ledger
            assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
            assert run('wallet',actor=uid,hash=latest(uid)[1])['events'][0][1]['status']=='already_funded'
        cases.append('fresh_ordinary_agent_bulk_custom_discount_only_routes_atomic_partial_refusal')
        # A configured but audience-denied method is not available.
        state(gatewayAudience={'wallet':'agents'})
        r=run('standard',callback='selectPlan7_1_none')
        r=reject_partial(2001,r,'audiencedeniedpartial',stale_state={'gatewayAudience':{'wallet':'all'}})
        redeem(2001,r,'audiencedeniedfull','standard','selectCategory1_2_none',0,zero=True)
        # A stale request's enabled gateway flag cannot consume a positive
        # discount after the current policy was switched off.
        state(walletState='off')
        r=run('standard',callback='selectPlan7_1_none')
        r=reject_partial(2001,r,'staleflagpartial',stale_state={'walletState':'on'})
        redeem(2001,r,'staleflagfull','standard','selectCategory1_2_none',0,zero=True)
        # A configured flag without its actual credential does not count.
        state(walletState='off',zarinpal='on')
        r=run('standard',callback='selectPlan7_1_none')
        r=reject_partial(2001,r,'missingmerchantpartial',stale_keys={'zarinpal':'fixture-removed'})
        redeem(2001,r,'missingmerchantfull','standard','selectCategory1_2_none',0,zero=True)
        cases.append('current_audience_flag_and_credential_not_stale_request_snapshot')
        state(walletState='off')
        # Existing service renewal also supports discount-only checkout.
        r=run('renew',callback=f'renewAccount{oid}')
        pid,h,price,_=latest(2001)
        assert int(price)>0 and 'dsc_'+h in callbacks(r),r
        assert 'pw_'+h not in callbacks(r),r
        r=reject_partial(2001,r,'nomoneyrenewpartial')
        before=sql("SELECT COUNT(*) FROM wallet_entries")
        before_wallet=sql("SELECT wallet FROM users WHERE userid=2001")
        mid=selector(2001,pid)
        r=redeem(2001,r,'nomoneyrenew','renew','mainMenu',0,zero=True)
        assert [e[0] for e in r['events']]==['send','send','delete'] and r['events'][-1][1:]==[mid,2001],r
        assert any(b.get('text')==catalog_message('renewal.free_confirmation.renew') for e in r['events'] if e[0]=='send' and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row),r
        assert sql("SELECT COUNT(*) FROM wallet_entries")==before
        assert sql("SELECT wallet FROM users WHERE userid=2001")==before_wallet
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
        h=latest(2001)[1]
        op=run('wallet',hash=h)['events'][0][1]
        assert op['status']=='already_funded' and sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={op['operation']}")=='1'
        cases.append('fresh_renewal_full_discount_without_monetary_methods')
        state()

        # Active representative pricing must not depend on route or historical
        # classification. Assert the actual persisted user checkout drafts.
        sql("UPDATE users SET step='none',discount_percent='{\"normal\":25,\"plans\":{\"7\":40},\"servers\":{\"2\":30}}' WHERE userid=2002")
        for plan_scope,percent in [('off',30),('on',40)]:
            state(agencyPlanDiscount=plan_scope)
            for route in ('none','one'):
                r=run('standard',actor=2002,callback=f'selectPlan7_1_{route}')
                assert int(latest(2002)[2])==100-percent,(route,r,latest(2002))
                sql(f"UPDATE users SET step='enterCustomPlanName7_1_2_3_{route}' WHERE userid=2002")
                r=run('catalogue',actor=2002,text='uniform12345')
                assert int(latest(2002)[2])==2*(10-10*percent//100)+3*(20-20*percent//100),(route,r)
            run('standard',actor=2002,callback='selectPlan7_1_much')
            run('standard',actor=2002,text='3')
            assert int(latest(2002)[2])==300-3*percent
        state(agencyState='off')
        run('standard',actor=2002,callback='selectPlan7_1_none')
        assert int(latest(2002)[2])==100
        before=sql("SELECT COUNT(*) FROM pays")
        run('standard',actor=2002,callback='selectPlan7_1_one')
        assert sql("SELECT COUNT(*) FROM pays")==before
        state()
        sql("UPDATE users SET is_agent=1,discount_percent='{\"normal\":25}' WHERE userid=2001")
        for old_flag in (0,1):
            sql(f"UPDATE orders_list SET agent_bought={old_flag} WHERE id={oid}")
            r=run('renew',callback=f'renewAccount{oid}')
            assert int(latest(2001)[2])==75,r
        sql("UPDATE users SET is_agent=0 WHERE userid=2001")
        r=run('renew',callback=f'renewAccount{oid}')
        assert int(latest(2001)[2])==100,r
        cases.append('actual_current_agency_discount_standard_bulk_custom_and_renewal')
        base_keys={'bankAccount':'fixture-bank','holderName':'fixture-holder','private':'PRIVATE_SYNTHETIC'}
        methods=[
            ('walletState','wallet',{},'pw_'),
            ('cartToCartState','bank_transfer',{},'pm_b_'),
            ('giftCardState','gift_card',{'giftCardUrl':'https://fixture.invalid/gift'},'pm_g_'),
            ('manualUsdtState','manual_usdt',{'manualUsdtWalletBEP20':'0x'+'a'*40,'manualUsdtRateToman':'1000'},'mcm_'),
            ('manualUsdtState','manual_trx',{'manualTrxWallet':'T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb','manualTrxRateToman':'1000'},'mcm_'),
            ('zarinpal','zarinpal',{'zarinpal':'fixture-merchant'},'zarinpal'),
            ('nextpay','nextpay',{'nextpay':'fixture-merchant'},'nextpay'),
            ('nowPaymentOther','nowpayments',{'nowpayment':'fixture-merchant','manualUsdtRateToman':'1000'},'nowpayment'),
        ]
        for flag,method,keys,_ in methods[1:5]:
            code='manual-discount-'+method
            sql("UPDATE setting SET value='"+json.dumps(base_keys|keys)+"' WHERE type='PAYMENT_KEYS'")
            state(**{flag:'on'})
            sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','{code}','percent',20,0,1,1)")
            pid,_,h=applied(2001,code)
            network={'manual_usdt':'BEP20','manual_trx':'TRON'}.get(method)
            assert issue(pid,2001,h,method=method,network=network)==['issue','issued']
            assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={pid})")=='held'
            assert run('discount_evidence_fixture',pay=pid,method=method)['events'][0]==['admit',True]
            assert run('settle_fixture',pay=pid)['events'][0][1]['funding']=='funded'
            assert run('settle_fixture',pay=pid)['events'][0][1]['credit']['replayed']
            assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={pid})")=='consumed'
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='0'
            cases.append('discount_manual_'+method+'_shared_journal')
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state()
        for index,(flag,method,keys,prefix) in enumerate(methods):
            sql("UPDATE setting SET value='"+json.dumps(base_keys|keys)+"' WHERE type='PAYMENT_KEYS'")
            state(**({'walletState':'off',flag:'on'} if flag!='walletState' else {'walletState':'on'}))
            r=run('standard',callback='selectPlan7_1_none')
            pid,h,price,_=latest(2001)
            def method_visible(r):
                if method in ('zarinpal','nextpay','nowpayments'):
                    return any('?'+prefix+'&hash_id='+h in b.get('url','') for b in buttons(r))
                return prefix+h in callbacks(r)
            assert method_visible(r), (method,r)
            state(**({'walletState':'off',flag:'on'} if flag!='walletState' else {'walletState':'on'}),
                gatewayMaxAmountToman={method:80})
            r=run('standard',callback='selectPlan7_1_none')
            pid,h,price,_=latest(2001)
            assert int(price)==100 and not method_visible(r),(method,r)
            no_money_card(r,pid)
            code='methodpositive'+str(index)
            sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','{code}','percent',20,0,2,-1)")
            run('discount',callback='dsc_'+h)
            rr=run('discount',text=code)
            h=latest(2001)[1]
            assert method_visible(rr) and latest(2001)[2]=='80',(method,rr)
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
            assert not any(no_method_notice in e[1] for e in rr['events'] if e[0] in ('send','edit')),rr
        # TRX-only configuration must not become usable via the USDT audience.
        state(walletState='off',manualUsdtState='on',gatewayAudience={'manual_trx':'off','manual_usdt':'all'})
        sql("UPDATE setting SET value='"+json.dumps(base_keys|methods[4][2])+"' WHERE type='PAYMENT_KEYS'")
        r=run('standard',callback='selectPlan7_1_none')
        r=reject_partial(2001,r,'trxaudiencepartial')
        redeem(2001,r,'trxaudiencefull','standard','selectCategory1_2_none',0,zero=True)
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state()
        cases.append('all_eight_configured_methods_positive_discount_and_crypto_audience_exactness')
        cases.append('all_eight_method_caps_and_final_discount_inclusive_boundary')
        state(gatewayMaxAmountToman={'wallet':100})
        run('standard',actor=2002,callback='selectPlan7_1_much')
        r=run('standard',actor=2002,text='3')
        pid,h,price,_=latest(2002)
        assert int(price)>100 and 'pw_'+h not in callbacks(r),r
        state(gatewayMaxAmountToman={'wallet':100})
        r=run('standard',callback='selectPlan7_1_none');pid,h,price,_=latest(2001)
        assert 'pw_'+h in callbacks(r) and int(price)==100,r
        state(gatewayMaxAmountToman={'wallet':99},gatewayAudience={'wallet':'off'},
            gatewayRuleExemptUsers={'wallet':[2001]})
        before=tuple(sql(q) for q in ('SELECT COUNT(*) FROM service_operations',
            'SELECT COUNT(*) FROM wallet_entries','SELECT wallet FROM users WHERE userid=2001'))
        rr=run('wallet',hash=h,expect_denied=True,stale_state={'gatewayMaxAmountToman':{'wallet':0}})
        assert rr['events']==[['denied','checkout_method_unavailable']],rr
        assert tuple(sql(q) for q in ('SELECT COUNT(*) FROM service_operations',
            'SELECT COUNT(*) FROM wallet_entries','SELECT wallet FROM users WHERE userid=2001'))==before
        assert sql(f'SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}')=='1'
        state(gatewayMaxAmountToman={'wallet':100},gatewayAudience={'wallet':'off'},
            gatewayRuleExemptUsers={'wallet':[2001]})
        assert run('wallet',hash=h)['events'][0][1]['status']=='funded'
        state()
        cases.append('bulk_total_and_locked_wallet_cap_with_exemption_and_stale_request')
        # A nonqualifying audience gets an independent monetary alternative
        # after discounts, not an arbitrary grant from the cached keyboard.
        fallback={'gatewayAmountMode':{'wallet':'fallback'},
                  'gatewayMaxAmountToman':{'wallet':80},'gatewayAudience':{'wallet':'off'}}
        state(**fallback)
        r=run('standard',callback='selectPlan7_1_none')
        pid,h,price,_=latest(2001)
        assert int(price)==100 and 'pw_'+h not in callbacks(r),r
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','fallbackroute20','percent',20,0,2,-1)")
        run('discount',callback='dsc_'+h)
        rr=run('discount',text='fallbackroute20')
        h=latest(2001)[1]
        assert latest(2001)[2]=='80' and 'pw_'+h in callbacks(rr),rr
        state(**{**fallback,'gatewayMaxAmountToman':{'wallet':79}})
        before=tuple(sql(q) for q in ('SELECT COUNT(*) FROM service_operations',
            'SELECT COUNT(*) FROM wallet_entries','SELECT wallet FROM users WHERE userid=2001'))
        rr=run('wallet',hash=h,expect_denied=True,stale_state=fallback)
        assert rr['events']==[['denied','checkout_method_unavailable']],rr
        assert tuple(sql(q) for q in ('SELECT COUNT(*) FROM service_operations',
            'SELECT COUNT(*) FROM wallet_entries','SELECT wallet FROM users WHERE userid=2001'))==before
        state(**fallback)
        assert run('wallet',hash=h)['events'][0][1]['status']=='funded'
        # An eligible audience has no amount ceiling in fallback mode.
        state(**{**fallback,'gatewayAudience':{'wallet':'all'}})
        r=run('standard',callback='selectPlan7_1_none')
        pid,h,price,_=latest(2001)
        assert int(price)==100 and 'pw_'+h in callbacks(r),r
        # The entire bulk total, not each item, must pass the alternative.
        state(**{**fallback,'gatewayMaxAmountToman':{'wallet':100}})
        run('standard',actor=2002,callback='selectPlan7_1_much')
        r=run('standard',actor=2002,text='3')
        pid,h,price,_=latest(2002)
        assert int(price)>100 and 'pw_'+h not in callbacks(r),r
        state()
        cases.append('fallback_actual_discount_bulk_total_and_locked_wallet_admission')
        # Invalid destination types are unavailable, never an implicit
        # string conversion into a bank recipient or crypto destination.
        state(walletState='off',cartToCartState='on',giftCardState='on',manualUsdtState='on')
        invalid_keys=base_keys|{'bankAccount':['invalid'],'holderName':['invalid'],
            'giftCardUrl':['invalid'],'manualUsdtWalletBEP20':['invalid'],
            'manualTrxWallet':['invalid'],'manualUsdtRateToman':'1000','manualTrxRateToman':'1000'}
        sql("UPDATE setting SET value='"+json.dumps(invalid_keys)+"' WHERE type='PAYMENT_KEYS'")
        r=run('standard',callback='selectPlan7_1_none')
        r=reject_partial(2001,r,'malformedmethodpartial')
        redeem(2001,r,'malformedmethodfull','standard','selectCategory1_2_none',0,zero=True)
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state()
        cases.append('malformed_payment_destinations_do_not_block_free_or_consume_partial_discount')
        # Wallet recharge uses the same local admission checks, but its own
        # NOWPayments flag and no Wallet self-payment.
        def assert_topup_methods(expected,**configuration):
            before=int(sql("SELECT COUNT(*) FROM pays"))
            sql(f"UPDATE users SET step='achbotWalletTopup:amount:100000:81:{int(time.time())}' WHERE userid=2001")
            rr=run('topup',**configuration)
            assert ['topup','created'] in rr['events'],rr
            assert int(sql("SELECT COUNT(*) FROM pays"))==before+1,rr
            pid,h,price,_=latest(2001)
            assert price=='100000',rr
            sends=[e for e in rr['events'] if e[0]=='send']
            assert len(sends)==1 and sends[0][3]=='HTML' and '100,000' in sends[0][1],rr
            actual=set()
            for b in buttons(rr):
                cb=b.get('callback_data','');url=b.get('url','')
                if cb=='dc_'+h:continue
                elif cb=='pm_b_'+h:actual.add('bank_transfer')
                elif cb=='pm_g_'+h:actual.add('gift_card')
                elif cb=='mcm_'+h:actual.add('crypto')
                else:
                    urls={f'https://fixture.invalid/pay/checkout.php?{flag}&hash_id={h}':m
                        for flag,m in [('nowpayment','nowpayments'),('zarinpal','zarinpal'),('nextpay','nextpay')]}
                    assert url in urls,(b,rr)
                    actual.add(urls[url])
            assert actual==expected and 'dc_'+h in callbacks(rr),(expected,actual,rr)
            if not expected:
                assert any('هیچ روش پرداختی' in e[1] for e in rr['events'] if e[0]=='send'),rr
            assert not any(x.startswith('dsc_') for x in callbacks(rr)),rr
        for flag,method,keys,_ in methods:
            sql("UPDATE setting SET value='"+json.dumps(base_keys|keys)+"' WHERE type='PAYMENT_KEYS'")
            state(walletState='off',**{flag:'on'}) if flag!='walletState' else state()
            expected={'crypto' if method in ('manual_usdt','manual_trx') else method}
            if method=='nowpayments':
                assert_topup_methods(set())
                state(walletState='off',nowPaymentWallet='on')
                assert_topup_methods(expected)
            else:
                assert_topup_methods(set() if method=='wallet' else expected)
        cases.append('configured_methods_shared_by_independent_topup_no_wallet_self_payment')
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state(walletState='off',cartToCartState='on',gatewayMaxAmountToman={'bank_transfer':99999})
        assert_topup_methods(set())
        state(walletState='off',cartToCartState='on',gatewayMaxAmountToman={'bank_transfer':'100000'})
        assert_topup_methods({'bank_transfer'})
        pid,h,_,_=latest(2001)
        # The random transfer amount is not the cap input.
        state(walletState='off',cartToCartState='on',gatewayMaxAmountToman={'bank_transfer':99999})
        before=sql('SELECT COUNT(*) FROM payment_attempts')
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup',
            stale_state={'gatewayMaxAmountToman':{'bank_transfer':0}})
        assert ['claim',False] in rr['events'] and sql('SELECT COUNT(*) FROM payment_attempts')==before,rr
        state(walletState='off',cartToCartState='on',gatewayMaxAmountToman={'bank_transfer':100000})
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup')
        assert ['claim',True] in rr['events'],rr
        issued=sql(f'SELECT quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}')
        state(walletState='off',cartToCartState='on',gatewayMaxAmountToman={'bank_transfer':1})
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup')
        assert ['claim',True] in rr['events'] and sql(f'SELECT quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}')==issued,rr
        cases.append('topup_manual_cap_uses_invoice_amount_and_preserves_admitted_receipt')
        alternative={'walletState':'off','cartToCartState':'on',
                     'gatewayAudience':{'bank_transfer':'off'},
                     'gatewayAmountMode':{'bank_transfer':'fallback'},
                     'gatewayMaxAmountToman':{'bank_transfer':100000}}
        state(**alternative)
        assert_topup_methods({'bank_transfer'})
        pid,h,_,_=latest(2001)
        state(**{**alternative,'gatewayMaxAmountToman':{'bank_transfer':99999}})
        before=sql('SELECT COUNT(*) FROM payment_attempts')
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup',stale_state=alternative)
        assert ['claim',False] in rr['events'] and sql('SELECT COUNT(*) FROM payment_attempts')==before,rr
        state(**alternative)
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup')
        assert ['claim',True] in rr['events'],rr
        issued=sql(f'SELECT quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}')
        state(**{**alternative,'gatewayMaxAmountToman':{'bank_transfer':1}})
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup')
        assert ['claim',True] in rr['events'] and sql(f'SELECT quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}')==issued,rr
        assert_topup_methods(set())
        cases.append('fallback_actual_topup_manual_admission_and_original_receipt')
        # A malformed list must hide bank transfer and deny definitive
        # admission even when a valid keyboard/request snapshot offers it.
        # Assert no new financial commitment, including at the OR boundary.
        for mode in ('cap','fallback'):
            for limit in (99999,100000,100001):
                valid={**alternative,'gatewayAudience':{'bank_transfer':'all'},
                       'gatewayAmountMode':{'bank_transfer':mode},
                       'gatewayMaxAmountToman':{'bank_transfer':limit}}
                # Produce a fresh original draft with a genuinely offered method.
                state(**{**valid,'gatewayMaxAmountToman':{'bank_transfer':100001}})
                assert_topup_methods({'bank_transfer'})
                pid,h,_,_=latest(2001)
                corrupt={**valid,'gatewayAudience':['off'],
                         'gatewayRuleExemptUsers':{'bank_transfer':[2001]}}
                state(_raw_policy=True,**corrupt)
                def financial_snapshot():
                    return tuple(sql(q) for q in (
                        'SELECT COUNT(*) FROM payment_attempts',
                        'SELECT COUNT(*) FROM service_operations',
                        'SELECT COUNT(*) FROM wallet_entries',
                        'SELECT wallet FROM users WHERE userid=2001',
                        f'SELECT state,checkout_operation_id IS NULL FROM pays WHERE id={pid}'))
                before=financial_snapshot()
                rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup',
                       stale_state=valid)
                assert ['claim',False] in rr['events'] and financial_snapshot()==before,rr
                assert sql(f'SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}')=='1'
                assert_topup_methods(set(),stale_state=valid)
        cases.append('malformed_active_legacy_map_actual_topup_display_and_admission_no_commitment')
        state(walletState='off',zarinpal='on',nextpay='on',nowPaymentOther='on',nowPaymentWallet='on')
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        assert_topup_methods(set(),stale_keys={'zarinpal':'stale','nextpay':'stale','nowpayment':'stale','manualUsdtRateToman':'1000'})
        state(walletState='off',nowPaymentOther='on',nowPaymentWallet='on')
        sql("UPDATE setting SET value='"+json.dumps(base_keys|methods[-1][2])+"' WHERE type='PAYMENT_KEYS'")
        assert_topup_methods(set(),ipn_secret='')
        assert_topup_methods(set(),settlement_policy={'outcome_currency':'usdttrc20','minimum_outcome_per_usd':'0'})
        assert_topup_methods({'nowpayments'},settlement_policy={'outcome_currency':'usdttrc20','minimum_outcome_per_usd':'0.8'})
        sql("UPDATE setting SET value='"+json.dumps(base_keys|{'nowpayment':'fixture-merchant','manualUsdtRateToman':'1000000000'})+"' WHERE type='PAYMENT_KEYS'")
        assert_topup_methods(set())
        for index,denied,allowed in [(4,'manual_trx','manual_usdt'),(3,'manual_usdt','manual_trx')]:
            sql("UPDATE setting SET value='"+json.dumps(base_keys|methods[index][2])+"' WHERE type='PAYMENT_KEYS'")
            state(walletState='off',manualUsdtState='on',gatewayAudience={denied:'off',allowed:'all'})
            assert_topup_methods(set())
        cases.append('topup_invalid_config_audience_and_quote_unavailable')

        # Explicit null, malformed nested types, invalid asset/rate and zero
        # rate must all behave exactly like the existing hosted quote validator.
        # No partial code consumption or financial state change on rejection.
        state(walletState='off',nowPaymentOther='on')
        sql("UPDATE setting SET value='"+json.dumps(base_keys|methods[-1][2])+"' WHERE type='PAYMENT_KEYS'")
        policies=[None,{}, {'outcome_currency':['usdttrc20'],'minimum_outcome_per_usd':'0.8'},
            {'outcome_currency':'usdttrc20','minimum_outcome_per_usd':['0.8']},
            {'outcome_currency':'!','minimum_outcome_per_usd':'0.8'},
            {'outcome_currency':'usdttrc20','minimum_outcome_per_usd':'0'}]
        for i,policy in enumerate(policies):
            r=run('standard',callback='selectPlan7_1_none',settlement_policy=policy)
            r=reject_partial(2001,r,'npinvalid'+str(i),settlement_policy=policy)
            if i==0:
                redeem(2001,r,'npinvalidfull','standard','selectCategory1_2_none',0,zero=True,settlement_policy=policy)
        for i,config in enumerate([{}, {'settlement_policy':{'outcome_currency':'USDTTRC20','minimum_outcome_per_usd':'0.8'}}]):
            r=run('standard',callback='selectPlan7_1_none',**config)
            pid,h,_,_=latest(2001)
            assert any('?nowpayment&hash_id='+h in b.get('url','') for b in buttons(r)),r
            code='npvalid'+str(i)
            sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','{code}','percent',20,0,2,-1)")
            run('discount',callback='dsc_'+h)
            rr=run('discount',text=code,**config)
            h=latest(2001)[1]
            assert latest(2001)[2]=='80' and any('?nowpayment&hash_id='+h in b.get('url','') for b in buttons(rr)),rr
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
        # Valid initial configuration may become invalid before redemption.
        # Re-evaluate the residual quote at consumption, not only at preview.
        r=run('standard',callback='selectPlan7_1_none')
        pid,h,_,_=latest(2001)
        run('discount',callback='dsc_'+h)
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','npchanged','percent',20,0,2,-1)")
        before=sql(f"SELECT price,checkout_draft_context FROM pays WHERE id={pid}")
        rr=run('discount',text='npchanged',settlement_policy=None)
        no_money_card(rr,pid)
        assert sql(f"SELECT price,checkout_draft_context FROM pays WHERE id={pid}")==before
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='npchanged'")=='2'
        cases.append('nowpayments_local_policy_quote_validation_atomic_discount_and_zero')
        # Compare all method rows against established callback order and
        # exact mode-specific labels, including positive volume price.
        # Current crypto submenus and real issuance must ignore stale
        # request snapshots. An original receipt must keep its destination.
        state(walletState='off',manualUsdtState='on',cartToCartState='on')
        crypto_keys=base_keys|{'manualUsdtWalletBEP20':'0x'+'a'*40,
            'manualUsdtWalletERC20':'0x'+'b'*40,'manualUsdtRateToman':'1000',
            'manualTrxWallet':'T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb','manualTrxRateToman':'1000'}
        sql("UPDATE setting SET value='"+json.dumps(crypto_keys)+"' WHERE type='PAYMENT_KEYS'")
        r=run('standard',callback='selectPlan7_1_none');pid,h,_,_=latest(2001)
        state(walletState='off',manualUsdtState='on',gatewayAudience={'manual_trx':'off'})
        mid=int(sql(f'SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL ORDER BY id DESC LIMIT 1'))
        rr=run('manual_checkout',callback='mcm_'+h,message_id=mid,stale_state={'manualUsdtState':'off'},stale_keys={'manualUsdtWalletBEP20':'invalid','manualUsdtWalletERC20':'invalid'})
        assert callbacks(rr)==['mc_b_'+h,'mc_e_'+h,'dc_'+h],rr
        before=sql("SELECT COUNT(*) FROM payment_attempts")
        rr=run('manual_claim',pay=int(pid),method='manual_trx',network='TRON')
        assert ['claim',False] in rr['events'] and sql("SELECT COUNT(*) FROM payment_attempts")==before,rr
        rr=run('manual_claim',pay=int(pid),method='manual_usdt',network='BEP20',
            stale_keys={'manualUsdtWalletBEP20':'0x'+'c'*40,'manualUsdtRateToman':'10000'})
        assert ['claim',True] in rr['events'],rr
        issued=sql(f"SELECT checkout_url,quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}").split('\t')
        assert json.loads(issued[0])['wallet']=='0x'+'a'*40 and float(issued[1])==0.1 and len(issued[2])==64,issued
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state(walletState='off',manualUsdtState='off')
        rr=run('manual_checkout',callback='mcm_'+h,message_id=mid)
        assert 'rs_'+h in callbacks(rr) and not any(cb.startswith('mc_') for cb in callbacks(rr)),rr
        assert sql(f"SELECT purpose FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid}")=='invoice'
        assert not any(e[0]=='send' for e in rr['events']),rr
        rr=run('manual_checkout',callback='mc_e_'+h,message_id=mid)
        assert not any(e[0] in ('send','edit','delete') for e in rr['events']),rr
        rr=run('manual_claim',pay=int(pid),method='manual_usdt',network='BEP20')
        assert ['claim',True] in rr['events'],rr
        assert sql(f"SELECT checkout_url,quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}").split('\t')==issued
        # Newly configured method can disappear between menu and claim.
        state(walletState='off',cartToCartState='on')
        r=run('standard',callback='selectPlan7_1_none');pid,h,_,_=latest(2001)
        sql("UPDATE setting SET value='{}' WHERE type='PAYMENT_KEYS'")
        before=sql("SELECT COUNT(*) FROM payment_attempts")
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',stale_keys=base_keys)
        assert ['claim',False] in rr['events'],rr
        assert sql("SELECT COUNT(*) FROM payment_attempts")==before
        assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
        cases.append('actual_crypto_submenu_and_manual_issuance_current_config_original_receipt')
        # A previously displayed renewal link must use current local
        # credentials; stale request policy cannot open a new merchant.
        state(walletState='off',nextpay='on')
        sql("UPDATE setting SET value='"+json.dumps(base_keys|{'nextpay':'fixture-merchant'})+"' WHERE type='PAYMENT_KEYS'")
        r=run('renew',callback=f'renewAccount{oid}');pid,h,_,_=latest(2001)
        assert any('?nextpay&hash_id='+h in b.get('url','') for b in buttons(r)),r
        assert not any(cb.startswith('renewPay_') for cb in callbacks(r)),r
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        rr=run('renew',callback=f'renewAccount{oid}',stale_keys={'nextpay':'stale'})
        assert not any('?nextpay&hash_id=' in b.get('url','') for b in buttons(rr)),rr
        pid,h,_,_=latest(2001)
        cases.append('actual_renewal_hosted_navigation_current_method_configuration')
        # Actual current-schema checkout draft, without any issuance/claim.
        sql(f"UPDATE pays SET draft_expires_at=UNIX_TIMESTAMP()-1 WHERE id={pid}")
        before=sql(f"SELECT state,COALESCE(checkout_operation_id,0),COALESCE(payid,'') FROM pays WHERE id={pid}")
        mid=int(sql(f'SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL ORDER BY id DESC LIMIT 1'))
        r=run('payment_status',callback='ps_'+h,message_id=mid)
        edits=[e for e in r['events'] if e[0]=='edit']
        assert len(edits)==1 and catalog_message('payment.payment_lifecycle.draft_closed').strip() in edits[0][1],r
        assert callbacks(r)==['mainMenu'],r
        assert sql(f"SELECT state,COALESCE(checkout_operation_id,0),COALESCE(payid,'') FROM pays WHERE id={pid}")==before
        r=run('payment_status',actor=2002,callback='ps_'+h)
        assert not any(e[0]=='edit' for e in r['events']),r
        # A contradictory original provider locator must retain recovery.
        sql(f"UPDATE pays SET payid='fixture-unknown-provider' WHERE id={pid}")
        r=run('payment_status',callback='ps_'+h,message_id=mid)
        assert 'ps_'+h in callbacks(r),r
        assert not any(catalog_message('payment.payment_lifecycle.draft_closed').strip() in e[1] for e in r['events'] if e[0]=='edit'),r
        cases.append('expired_unadmitted_current_draft_only_home_and_uncertain_retains_recovery')
        # Same numeric identity in two distinct namespaces must not cross-mutate.
        sql("INSERT INTO orders_list(id,userid,token,fileid,server_id,remark,expire_date,link,amount,status,date,agent_bought) VALUES(2001,2002,'fixture',7,2,'collision-fixture',2000000000,'fixture',100,1,'fixture',0)")
        role=sql("SELECT is_agent FROM users WHERE userid=2001")
        for actor,cb in ((2001,'toggleOrderAgent_2001_1'),(2004,'toggleOrderAgent_2001_1'),(9001,'toggleAgent_2001')):
            run('order_agent',actor=actor,callback=cb)
            assert sql("SELECT agent_bought FROM orders_list WHERE id=2001")=='0'
        for _ in range(2):
            r=run('order_agent',actor=9001,callback='toggleOrderAgent_2001_1')
            assert ['order_flag',2001,1] in r['events'],r
        assert sql("SELECT agent_bought FROM orders_list WHERE id=2001")=='1'
        assert sql("SELECT is_agent FROM users WHERE userid=2001")==role
        cases.append('order_agent_callback_namespace_and_idempotent_desired_state')
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state(cartToCartState='on')
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use,used_by) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','legacy-issued','percent',20,0,2,1,'[2001]')")
        run('standard',callback='selectPlan7_1_none')
        pid,h,_,_=latest(2001);pid=int(pid)
        assert run('legacy_discount_receipt_fixture',pay=pid)['events'][0]==['legacy_issue','issued']
        assert sql(f"SELECT JSON_TYPE(JSON_EXTRACT(checkout_draft_context,'$.discount_applied')) FROM pays WHERE id={pid}")=='BOOLEAN'
        assert issue(pid,2001,h)==['issue','issued']
        assert run('discount_evidence_fixture',pay=pid)['events'][0]==['admit',True]
        r=run('settle_fixture',pay=pid)['events'][0][1]
        assert r['funding']=='funded',r
        assert run('settle_fixture',pay=pid)['events'][0][1]['credit']['replayed']
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE service_operation_id={r['operation']}")=='0'
        assert sql("SELECT CONCAT(expire_count,':',used_by) FROM discounts WHERE hash_id='legacy-issued'")=='2:[2001]'
        cases.append('discount_legacy_issued_receipt_without_facts_no_duplicate_accounting')



        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state()








        # The old writer's completed payment-bound CREATE is still an
        # active commercial subscription, not an executable old payment.
        state(renewAutoState='on')
        recorded=run('seed_order',recorded=True)['events'][0][1]
        effect,original_pay=map(int,sql(f"SELECT id,pay_row_id FROM service_effects WHERE order_id={recorded}").split('\t'))
        def eligible():
            return run('recorded_eligibility',order=recorded)['events'][0]
        yes=['eligibility',True,True,True,[True,True,True,True]]
        no=['eligibility',False,False,False,[False,False,False,False]]
        for terminal in ('approved','paid','auto_cart_approved','paid_with_wallet'):
            sql(f"UPDATE pays SET state='{terminal}' WHERE id={original_pay}")
            assert eligible()==yes,terminal
        buttons=callbacks(run('recorded_detail',order=recorded))
        assert all(f'{prefix}{recorded}' in buttons for prefix in
            ('renewAccountAsk','toggleAutoRenew','increaseADay','increaseAVolume','changePlan_')),buttons
        assert not callbacks(run('recorded_detail',order=recorded,actor=2002))
        # An original bulk line with zero allocated amount and a changed
        # current plan/agent mode remains a valid commercial origin.
        sql(f"UPDATE pays SET agent_count=3,price=1,volume=5,day=30 WHERE id={original_pay}; UPDATE service_effects SET ordinal=3 WHERE id={effect}; UPDATE orders_list SET fileid=8,amount=0,agent_bought=1 WHERE id={recorded}")
        assert eligible()==yes
        for table,ident,field,bad,good in (
            ('pays',original_pay,'state',"'pending'","'paid_with_wallet'"),
            ('pays',original_pay,'state',"'declined'","'paid_with_wallet'"),
            ('pays',original_pay,'user_id','2002','2001'),
            ('pays',original_pay,'type',"'INCREASE_WALLET'","'BUY_SUB'"),
            ('pays',original_pay,'plan_id','8','7'),
            ('pays',original_pay,'server_id','4','2'),
            ('pays',original_pay,'agent_count','2','3'),
            ('service_effects',effect,'source_ref',"'unexpected'","NULL"),
            ('service_effects',effect,'actor_userid','2001','NULL'),
            ('service_effects',effect,'effect_kind',"'replacement'","'create'"),
            ('service_effects',effect,'state',"'verified'","'local_recorded'"),
            ('service_effects',effect,'provider_operation_marker',"'achbot:v1:"+'e'*32+"'","'achbot:v1:"+'d'*32+"'"),
            ('service_effects',effect,'pay_row_id','NULL',str(original_pay)),
        ):
            sql(f"UPDATE {table} SET {field}={bad} WHERE id={ident}")
            assert eligible()==no,(table,field,bad,eligible())
            before=sql("SELECT COUNT(*) FROM pays")
            assert not callbacks(run('renew',callback=f'renewAccountAsk{recorded}'))
            assert sql("SELECT COUNT(*) FROM pays")==before
            sql(f"UPDATE {table} SET {field}={good} WHERE id={ident}")
            assert eligible()==yes,(table,field)
        # Trial origin cannot be reclassified from a nonzero amount.
        sql(f"UPDATE service_effects SET source_kind='free_trial',source_ref='fixture-trial-old',actor_userid=2001,pay_row_id=NULL WHERE id={effect}")
        assert eligible()==no
        sql(f"UPDATE service_effects SET source_kind=NULL,source_ref=NULL,actor_userid=NULL,pay_row_id={original_pay} WHERE id={effect}")
        assert eligible()==yes
        state(renewAutoState='on',sellState='off')
        assert eligible()==['eligibility',True,True,True,[False,False,False,True]]
        state(renewAutoState='on')
        assert not callbacks(run('renew',actor=2002,callback=f'renewAccountAsk{recorded}'))
        details=run('recorded_detail',order=recorded)['events'][0][2]
        assert f'confirmChangePlan_{recorded}_7' in callbacks(run('extensions',callback=f'changePlan_{recorded}',callback_markup=details))
        cases.append('recorded_paid_create_exact_origin_all_terminal_states_and_negative_controls')
        check_change_plan(sql,run,callbacks,state,recorded)
        cases.append('change_plan_grouped_current_owner_prices_contextual_back_and_safe_replacement')
        # Existing unlimited volume is supported by the common renewal
        # engine. Manual/auto/consent must not disagree about its plan.
        sql("UPDATE server_plans SET volume_bytes=0,duration_seconds=2592000,price=125,active=0 WHERE id=8")
        assert eligible()==yes
        buttons=callbacks(run('recorded_detail',order=recorded,quota=0))
        assert f'renewAccountAsk{recorded}' in buttons and f'toggleAutoRenew{recorded}' in buttons
        assert f'increaseADay{recorded}' in buttons and f'increaseAVolume{recorded}' not in buttons,buttons
        # Real renewal confirmation, draft, wallet admission, and replay.
        before=sql(f"SELECT * FROM pays WHERE id={original_pay}")
        original_effect=sql(f"SELECT * FROM service_effects WHERE id={effect}")
        assert f'renewAccount{recorded}' in callbacks(run('renew',callback=f'renewAccountAsk{recorded}'))
        r=run('renew',callback=f'renewAccount{recorded}')
        pid,h,price,_=latest(2001)
        assert price=='125' and 'pw_'+h in callbacks(r),r
        assert sql(f"SELECT JSON_VALUE(checkout_draft_context,'$.volume') FROM pays WHERE id={pid}")=='0'
        balance=int(sql("SELECT wallet FROM users WHERE userid=2001"))
        funded=run('wallet',hash=h)['events'][0][1]
        assert funded['status']=='funded',funded
        op=funded['operation']
        assert sql(f"SELECT kind,subject_order_id,JSON_VALUE(quote_payload,'$.request.volume') FROM service_operations WHERE id={op}")==f'RENEW\t{recorded}\t0'
        assert int(sql("SELECT wallet FROM users WHERE userid=2001"))==balance-125
        assert run('wallet',hash=h)['events'][0][1]['status']=='already_funded'
        assert int(sql("SELECT wallet FROM users WHERE userid=2001"))==balance-125
        assert sql(f"SELECT * FROM pays WHERE id={original_pay}")==before
        assert sql(f"SELECT * FROM service_effects WHERE id={effect}")==original_effect
        cases.append('recorded_paid_create_actual_detail_unlimited_renewal_and_single_wallet_funding')

        if args.section in ('all','checkout'):
            from phone_route_fixture import check_phone_routes
            owned.restore_empty_fixture(w,env,DB)
            cases.extend(check_phone_routes(sql,run,w,env,DB))
    finish()
if __name__=='__main__':main()
