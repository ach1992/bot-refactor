#!/usr/bin/env python3
"""Exercise canonical policy via real checkout, Contact and admin routes."""
import json
import subprocess
from itertools import count
import database_fixture as owned
from customer_route_fixture import seed, write_route_driver, ROOT, DB


def check_routes(w, env, db=DB):
    def sql(q):
        return owned.sql_command(w,env,q,db).strip()
    seed(sql)
    driver=w/'policy-routes.php'
    write_route_driver(driver)
    sequence=count(300001)
    cases=[]
    def run(op, **kw):
        kw.setdefault('update_id',next(sequence))
        p=subprocess.run(['php','-d','allow_url_fopen=0','-d',
            'disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',
            str(driver),str(ROOT),str(w/'mysql.sock'),db,json.dumps(dict(op=op,**kw))],
            env=env,capture_output=True,text=True,timeout=30)
        assert p.returncode==0 and not p.stderr,(op,kw,p.returncode,p.stdout[-1000:],p.stderr[-2000:])
        return json.loads(p.stdout)
    def leaf(kind,**args):return dict(kind=kind,args=args or [])
    def path(id,expression,enabled=True):return dict(id=id,name='',enabled=enabled,expression=expression)
    def policy(*access):return dict(first_admission_constraints=[],access=list(access),global_requirements=[])
    def document():
        return json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
    def store(s):
        sql("UPDATE setting SET value=CONVERT(UNHEX('"+json.dumps(s).encode().hex()+"') USING utf8mb4) WHERE type='BOT_STATES'")
    # Discover the actual source registry instead of baking method count into a fixture.
    p=subprocess.run(['php','-r',"require 'src/Finance/CheckoutPolicy.php'; echo json_encode(array_keys(achbotCheckoutMethodRegistry()));"],
                     cwd=ROOT,env=env,capture_output=True,text=True,check=True)
    keys=json.loads(p.stdout)
    s=document();s['fixture_unrelated_shape']={'empty_object':{},'empty_list':[],'numeric_object':{'0':{},'1':[]}};s['gatewayPaymentPolicies']={'version':1,'methods':{k:policy(path('ordinary_access',leaf('everyone'))) for k in keys}}
    methods=s['gatewayPaymentPolicies']['methods']
    methods['bank_transfer']=policy(path('small',leaf('amount',operator='at_most',amount=99)),
        path('verified',dict(kind='all',conditions=[leaf('amount',operator='at_least',amount=100),leaf('phone',mode='iran_mobile')])))
    methods['gift_card']=policy(path('off',leaf('nobody')))
    store(s)
    def callbacks(r):
        return [b['callback_data'] for e in r['events'] if e[0] in ('send','edit') and len(e)>2 and e[2]
                for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
    def effects():return tuple(sql('SELECT COUNT(*) FROM '+t) for t in ('payment_attempts','service_operations','wallet_entries'))
    r=run('standard',actor=2001,callback='selectPlan7_1_none')
    pid,h=sql("SELECT id,hash_id FROM pays WHERE user_id=2001 ORDER BY id DESC LIMIT 1").split('\t')
    mid=int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='selector' AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))
    assert 'pv_B_'+h in callbacks(r) and 'pw_'+h in callbacks(r) and 'pm_g_'+h not in callbacks(r),r
    before=effects()
    assert run('discount_issue_fixture',pay=int(pid),hash=h)['events'][0]==['denied','checkout_phone_required']
    assert effects()==before
    r=run('phone',callback='pv_B_'+h,message_id=mid)
    assert r['user']['step']=='phoneCheckout',r
    r=run('phone',contact=dict(user_id=2001,phone_number='+989123456789'))
    assert 'pm_b_'+h in callbacks(r) and effects()==before,r
    assert run('discount_issue_fixture',pay=int(pid),hash=h)['events'][0]==['issue','issued']
    admitted=effects()
    s=document();s['cartToCartState']='off';s['gatewayPaymentPolicies']['methods']['bank_transfer']=policy(path('off',leaf('nobody')));store(s)
    assert run('discount_issue_fixture',pay=int(pid),hash=h)['events'][0]==['issue','issued']
    assert effects()==admitted
    cases.append('canonical_amount_or_contact_real_admission_and_original_continuation')
    def admin(actor=9001,**kw):return run('method_policy_admin',actor=actor,**kw)
    def action(r,tail,actor=9001):
        cb=next(c for c in callbacks(r) if c.endswith('_'+tail) and c.startswith('gr|p|'))
        return admin(actor,callback=cb)
    def editor(actor=9001):return json.loads(sql(f"SELECT temp FROM users WHERE userid={actor}"))
    r=admin(callback='gr|p|open_bank_transfer')
    assert r['user']['step']=='paymentPolicyEdit' and callbacks(r),r
    r=action(r,'section_access')
    r=action(r,'entry_0')
    r=action(r,'replace_leaf')
    r=action(r,'type_amount')
    r=action(r,'choice_at_most')
    r=admin(text='100')
    assert editor()['draft']['access'][0]['expression']==leaf('amount',operator='at_most',amount=100)
    r=action(r,'back')
    r=action(r,'back')
    r=action(r,'preview')
    save=next(c for c in callbacks(r) if c.endswith('_save'))
    old=document()
    assert old['gatewayPaymentPolicies']['methods']['bank_transfer']['access'][0]['expression']==leaf('nobody')
    # Stale legacy menu and opening must not discard current draft.
    d=editor()
    admin(callback='gr|p|open_wallet')
    assert editor()==d
    admin(callback='gr|ph|bank_transfer')
    assert editor()==d
    r=admin(callback=save)
    new=document()
    assert r['user']['step']=='none',r
    expected=old;expected['gatewayPaymentPolicies']['methods']['bank_transfer']['access'][0]['expression']=leaf('amount',operator='at_most',amount=100)
    assert new==expected,(new,expected)
    admin(callback=save)
    assert document()==new and effects()==admitted
    cases.append('canonical_admin_actual_editor_preview_save_stale_callbacks')
    # Re-open, preview and save after an independent section changed.
    r=admin(callback='gr|p|open_bank_transfer')
    r=action(r,'cap')
    r=admin(text='120')
    r=action(r,'back')
    r=action(r,'back')
    r=action(r,'preview')
    other=document()
    other['gatewayPaymentPolicies']['methods']['bank_transfer']['global_requirements']=[path('proof',leaf('phone',mode='mobile'))]
    store(other)
    r=action(r,'save')
    assert document()==other and editor()['screen']=='home' and not editor()['ready'],r
    r=action(r,'preview')
    r=action(r,'save')
    assert r['user']['step']=='none',r
    saved=document()['gatewayPaymentPolicies']['methods']['bank_transfer']
    assert saved['first_admission_constraints']==[leaf('amount',operator='at_most',amount=120)] and saved['global_requirements']==[path('proof',leaf('phone',mode='mobile'))]
    cases.append('canonical_admin_rebase_requires_new_preview')
    sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','support')")
    old=document()
    r=admin(9002,callback='gr|p|open_bank_transfer')
    assert r['user']['step']!='paymentPolicyEdit' and document()==old and effects()==admitted,r
    cases.append('canonical_admin_support_cannot_edit_no_money_effect')
    # Compose a real nested alternative using the shared audience picker.
    r=admin(callback='gr|p|open_gift_card')
    r=action(r,'section_access')
    r=action(r,'entry_0')
    r=action(r,'replace_leaf')
    r=action(r,'type_amount')
    r=action(r,'choice_at_most')
    r=admin(text='100')
    r=action(r,'any')
    r=action(r,'subgroup')
    r=action(r,'add_leaf')
    r=action(r,'type_customer')
    r=action(r,'aud_metric_add')
    r=action(r,'aud_pick_agents')
    r=action(r,'aud_return')
    r=action(r,'add_leaf')
    r=action(r,'type_phone')
    r=action(r,'choice_iran_mobile')
    r=action(r,'back')
    expr=editor()['draft']['access'][0]['expression']
    assert expr==dict(kind='any',conditions=[
        leaf('amount',operator='at_most',amount=100),
        dict(kind='all',conditions=[dict(kind='customer',args=dict(kind='agent',value=True)),
            leaf('phone',mode='iran_mobile')])]),expr
    r=action(r,'back')
    r=action(r,'back')
    r=action(r,'preview')
    assert document()==old and editor()['ready'],r
    r=action(r,'save')
    assert r['user']['step']=='none' and document()['gatewayPaymentPolicies']['methods']['gift_card']['access'][0]['expression']==expr,r
    assert effects()==admitted
    cases.append('canonical_admin_nested_group_customer_phone_wizard')
    # An overlapping edit must not overwrite the changed section.
    r=admin(callback='gr|p|open_gift_card')
    r=action(r,'everyone')
    r=action(r,'preview')
    latest=document()
    latest['gatewayPaymentPolicies']['methods']['gift_card']['access']=[path('newer',leaf('nobody'))]
    store(latest)
    r=action(r,'save')
    assert document()==latest and editor()['screen']=='preview',r
    r=admin(callback='gr|p|'+editor()['token']+'_discard')
    assert r['user']['step']=='none' and document()==latest and effects()==admitted,r
    cases.append('canonical_admin_overlap_denied_and_explicit_discard')
    return cases

if __name__=='__main__':
    with owned.owned_database(databases=(DB,)) as (w,env):
        cases=check_routes(w,env)
    print(json.dumps({'status':'PASS','cases':cases,'external_requests':0,'production_mutations':0}))
