#!/usr/bin/env python3
"""Exercise canonical policy via real checkout, Contact and admin routes."""
import json
from rich_presentation_fixture import visible_body
from catalog_fixture import message as catalog_message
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
        expected_ambiguity=kw.pop('expected_ambiguity',False)
        kw.setdefault('update_id',next(sequence))
        p=subprocess.run(['php','-d','allow_url_fopen=0','-d',
            'disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',
            str(driver),str(ROOT),str(w/'mysql.sock'),db,json.dumps(dict(op=op,**kw))],
            env=env,capture_output=True,text=True,timeout=30)
        diagnostics=p.stderr.strip().splitlines()
        if expected_ambiguity:
            assert diagnostics and all('payment_policy_duplicate_json_key' in line and
                ('achbot.finance.payment_policy_settings_ambiguous' in line or
                 'achbot_bot_states_update_deferred' in line) for line in diagnostics),diagnostics
        else:
            assert not diagnostics,(op,kw,p.returncode,p.stdout[-1000:],p.stderr[-2000:])
        assert p.returncode==0,(op,kw,p.returncode,p.stdout[-1000:],p.stderr[-2000:])
        return json.loads(p.stdout)
    def leaf(kind,**args):return dict(kind=kind,args=args or [])
    def path(id,expression,enabled=True):return dict(id=id,name='',enabled=enabled,expression=expression)
    def policy(*access):return dict(mandatory=[],access=list(access))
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
    original_pay,original_hash=int(pid),h
    def admin(actor=9001,**kw):
        if 'callback' in kw and 'message_id' not in kw:
            raw=sql(f"SELECT temp FROM users WHERE userid={actor} AND step='paymentPolicyEdit'")
            if raw and raw!='NULL':
                kw['message_id']=json.loads(raw).get('prompt',81)
        return run('method_policy_admin',actor=actor,**kw)
    def action(r,tail,actor=9001):
        cb='gr|p|'+editor(actor)['token']+'_'+tail
        assert cb in callbacks(r),(tail,callbacks(r),r)
        return admin(actor,callback=cb)
    def editor(actor=9001):return json.loads(sql(f"SELECT temp FROM users WHERE userid={actor}"))
    def open_editor(method,actor=9001):
        r=admin(actor,callback='gr|p|open_'+method)
        assert r['user']['step']!='paymentPolicyEdit' and 'gr|p|edit_'+method in callbacks(r),r
        return admin(actor,callback='gr|p|edit_'+method)
    def begin_rule(r,section,kind,name):
        r=action(r,'section_'+section)
        r=action(r,'add')
        assert editor()['screen']=='new_name'
        r=admin(text=name)
        r=action(r,'add_leaf')
        return action(r,'type_'+kind)
    def cap_form(r):
        return begin_rule(r,'mandatory','amount','Fixture cap')
    def pending_condition():
        return editor()['pending_rule']['expression']['conditions'][0]
    def finish_rule(r,enable=True):
        if enable:r=action(r,'toggle')
        r=action(r,'confirm_tree')
        return action(r,'back')
    def discard_editor(r):
        r=action(r,'discard')
        assert editor()['screen']=='discard_confirm'
        return action(r,'discard_confirm')
    def leave_test(r):
        for _ in range(3):r=action(r,'back')
        return r
    def choose_access(r,kind,actor=9001):
        # Replace only the explicitly selected rule, never the whole list.
        for tail in ('section_access','entry_0','replace_leaf','type_'+kind,'back','back'):
            r=action(r,tail,actor)
        return r
    r=open_editor('bank_transfer')
    assert r['user']['step']=='paymentPolicyEdit' and callbacks(r),r
    assert not any(c.endswith(('_everyone','_nobody')) for c in callbacks(r)),r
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
    # New path/constraint construction is name-first, then a transient
    # empty tree. No placeholder, hidden paused entry or abandoned subgroup.
    old=document()
    for section in ('access','mandatory'):
        r=open_editor('bank_transfer')
        assert any(c.endswith('_back') for c in callbacks(r)) and not any(c.endswith('_discard') for c in callbacks(r))
        baseline=editor()['draft']
        r=action(r,'section_'+section)
        r=action(r,'add')
        assert editor()['screen']=='new_name' and editor()['draft']==baseline
        prior=editor();error=admin(text='   ')
        assert editor()==prior and not callbacks(error)
        r=action(r,'back')
        assert editor()['screen']=='section' and editor()['draft']==baseline
        r=action(r,'add');r=admin(text='مسیر آزمایشی')
        assert editor()['pending_rule']['expression']==dict(kind='all',conditions=[])
        assert editor()['draft']==baseline
        assert not any(c.endswith(('_replace_leaf','_group_all','_group_any','_confirm_tree','_remove')) for c in callbacks(r))
        r=action(r,'add_leaf');r=action(r,'type_amount')
        r=action(r,'back')
        assert editor()['screen']=='types'
        r=action(r,'back')
        assert editor()['pending_rule']['expression']==dict(kind='all',conditions=[])
        r=action(r,'add_leaf');r=action(r,'type_route');r=action(r,'choice_buy')
        node=editor()['pending_rule']['expression']
        r=action(r,'combination')
        assert editor()['pending_rule']['expression']==dict(node,kind='any') and editor()['screen']=='tree'
        r=action(r,'subgroup');r=action(r,'newgroup_all')
        assert editor()['pending_rule']['expression']==dict(node,kind='any') and len(editor()['stages'])==1
        assert not any(c.endswith('_confirm_tree') for c in callbacks(r))
        r=action(r,'add_leaf');r=action(r,'type_phone');r=action(r,'choice_mobile')
        r=action(r,'subgroup');r=action(r,'newgroup_any')
        r=action(r,'add_leaf');r=action(r,'type_route');r=action(r,'choice_topup')
        r=action(r,'confirm_tree')
        assert len(editor()['stages'])==1 and editor()['pending_rule']['expression']==dict(node,kind='any')
        r=action(r,'back')
        assert editor()['pending_rule']['expression']==dict(node,kind='any') and not editor()['stages']
        r=action(r,'back')
        assert editor()['screen']=='section' and editor()['draft']==baseline and 'pending_rule' not in editor()
        r=action(r,'add');r=admin(text='مسیر تأییدشده')
        r=action(r,'add_leaf');r=action(r,'type_phone');r=action(r,'choice_iran_mobile')
        assert editor()['draft']==baseline
        r=action(r,'confirm_tree')
        assert editor()['screen']=='section' and len(editor()['draft'][section])==len(baseline[section])+1
        created=editor()['draft'][section][-1]
        assert created['name']=='مسیر تأییدشده' and not created['enabled'] and created['expression']==leaf('phone',mode='iran_mobile')
        r=action(r,'back')
        assert any(c.endswith('_discard') for c in callbacks(r)) and not any(c.endswith('_back') for c in callbacks(r))
        r=action(r,'discard')
        assert editor()['screen']=='discard_confirm'
        r=action(r,'back')
        assert editor()['screen']=='home' and editor()['draft'][section][-1]==created
        r=discard_editor(r)
        assert r['user']['step']=='none' and document()==old and effects()==admitted
    # Cancel both the name-first construction and a nested stage from a
    # non-first list/tree page; neither return may silently reset the cursor.
    fixture=document()
    fixture['gatewayPaymentPolicies']['methods']['bank_transfer']['access']=[
        path('page_'+str(i),leaf('everyone')) for i in range(11)
    ]+[path('many',dict(kind='all',conditions=[leaf('everyone') for _ in range(12)]))]
    store(fixture)
    r=open_editor('bank_transfer');r=action(r,'section_access');r=action(r,'page_1')
    r=action(r,'add');r=admin(text='صفحه دوم');r=action(r,'back')
    assert editor()['screen']=='section' and editor()['page']==1
    r=action(r,'entry_11');r=action(r,'page_1')
    r=action(r,'subgroup');r=action(r,'newgroup_any');r=action(r,'back')
    assert editor()['screen']=='tree' and editor()['page']==1 and editor()['path']==[]
    r=action(r,'back');assert editor()['page']==1
    r=action(r,'back');r=action(r,'back')
    assert r['user']['step']=='none' and document()==fixture and effects()==admitted
    store(old)
    cases.append('canonical_admin_named_staged_rule_create_cancel_confirm_dirty_exit')
    # Re-open, preview and save after an independent section changed.
    r=open_editor('bank_transfer')
    assert not any(c.endswith(('_cap','_alternative','_phone_path')) for c in callbacks(r)),r
    r=cap_form(r);r=action(r,'choice_at_most');r=admin(text='120')
    r=finish_rule(r)
    r=action(r,'preview')
    other=document()
    other['gatewayPaymentPolicies']['methods']['bank_transfer']['access'].append(path('proof',leaf('phone',mode='mobile')))
    store(other)
    r=action(r,'save')
    assert document()==other and editor()['screen']=='home' and not editor()['ready'],r
    r=action(r,'preview')
    r=action(r,'save')
    assert r['user']['step']=='none',r
    saved=document()['gatewayPaymentPolicies']['methods']['bank_transfer']
    assert saved['mandatory'][0]['expression']==leaf('amount',operator='at_most',amount=120) and saved['mandatory'][0]['enabled'] and saved['access'][-1]==path('proof',leaf('phone',mode='mobile'))
    cases.append('canonical_admin_rebase_requires_new_preview')
    sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','support')")
    old=document()
    r=admin(9002,callback='gr|p|edit_bank_transfer')
    assert r['user']['step']!='paymentPolicyEdit' and document()==old and effects()==admitted,r
    cases.append('canonical_admin_support_cannot_edit_no_money_effect')
    # Compose a real nested alternative using the shared audience picker.
    r=open_editor('gift_card')
    r=action(r,'section_access')
    r=action(r,'entry_0')
    r=action(r,'replace_leaf')
    r=action(r,'type_amount')
    r=action(r,'choice_at_most')
    r=admin(text='100')
    initial=editor()['draft']['access'][0]['expression']
    assert all(any(c.endswith('_group_'+kind) for c in callbacks(r)) for kind in ('all','any')),r
    r=action(r,'group_all')
    before_toggle=editor()['draft']['access'][0]['expression']
    assert before_toggle==dict(kind='all',conditions=[initial])
    assert not any(c.endswith(('_group_all','_group_any')) for c in callbacks(r)),r
    r=action(r,'combination')
    assert editor()['draft']['access'][0]['expression']==dict(before_toggle,kind='any')
    r=action(r,'child_0')
    assert all(any(c.endswith('_group_'+kind) for c in callbacks(r)) for kind in ('all','any')),r
    r=action(r,'group_any')
    nested=editor()['draft']['access'][0]['expression']['conditions'][0]
    assert nested==dict(kind='any',conditions=[initial])
    r=action(r,'combination')
    assert editor()['draft']['access'][0]['expression']['conditions'][0]==dict(nested,kind='all')
    r=action(r,'replace_leaf');r=action(r,'type_amount');r=action(r,'choice_at_most');r=admin(text='100')
    r=action(r,'back')
    assert editor()['draft']['access'][0]['expression']==dict(before_toggle,kind='any')
    r=action(r,'subgroup')
    assert all(any(c.endswith('_newgroup_'+kind) for c in callbacks(r)) for kind in ('all','any')),r
    r=action(r,'newgroup_all')
    r=action(r,'add_leaf')
    r=action(r,'type_customer')
    r=action(r,'aud_metric_add');r=action(r,'aud_metric_category_identity')
    r=action(r,'aud_pick_agents')
    r=action(r,'aud_return')
    r=action(r,'add_leaf')
    r=action(r,'type_phone')
    r=action(r,'choice_iran_mobile')
    r=action(r,'confirm_tree')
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
    old=document()
    r=open_editor('gift_card');r=action(r,'section_access');r=action(r,'entry_0')
    before=editor()['draft']
    r=action(r,'add_leaf');r=action(r,'type_customer')
    r=action(r,'aud_metric_add');r=action(r,'aud_metric_category_identity');r=action(r,'aud_pick_agents')
    audience=editor()['audience']['draft']['definition']
    r=action(r,'aud_subgroup');r=action(r,'aud_newgroup_any')
    assert editor()['audience']['draft']['definition']==audience
    assert not any(c.endswith(('_aud_return','_aud_confirm_group')) for c in callbacks(r))
    r=action(r,'aud_metric_add');r=action(r,'aud_metric_category_identity');r=action(r,'aud_pick_nonagents')
    assert editor()['audience']['draft']['definition']==audience
    r=action(r,'aud_cancel_group')
    assert editor()['audience']['draft']['definition']==audience and not editor()['audience']['guide']['stages']
    r=action(r,'aud_subgroup');r=action(r,'aud_newgroup_all')
    r=action(r,'aud_metric_add');r=action(r,'aud_metric_category_membership');r=action(r,'aud_pick_age')
    r=action(r,'aud_pick_at_least');r=admin(text='30')
    r=action(r,'aud_metric_add');r=action(r,'aud_metric_category_identity');r=action(r,'aud_pick_everyone')
    r=action(r,'aud_child_1');r=action(r,'aud_group_any')
    # Explicit everyone is a real authored leaf, not an empty placeholder.
    r=action(r,'aud_parent')
    r=action(r,'aud_confirm_group')
    assert editor()['audience']['draft']['definition']==dict(kind='all',conditions=[
        {'kind':'agent','value':True},dict(kind='all',conditions=[
            {'kind':'registered','operator':'at_least','days':30},
            dict(kind='any',conditions=[{'kind':'everyone'}])])])
    r=action(r,'aud_return')
    assert editor()['draft']!=before
    r=action(r,'back');r=action(r,'back');r=discard_editor(r)
    assert document()==old and effects()==admitted
    cases.append('canonical_admin_customer_subgroup_staged_confirm_cancel')
    # An overlapping edit must not overwrite the changed section.
    r=open_editor('gift_card')
    r=choose_access(r,'everyone')
    r=action(r,'preview')
    latest=document()
    latest['gatewayPaymentPolicies']['methods']['gift_card']['access']=[path('newer',leaf('nobody'))]
    store(latest)
    failed=action(r,'save')
    assert document()==latest and editor()['screen']=='preview' and not callbacks(failed),failed
    r=discard_editor(r)
    assert r['user']['step']=='none' and document()==latest and effects()==admitted,r
    cases.append('canonical_admin_overlap_denied_and_explicit_discard')
    # All methods actually render source-registered controls, and all
    # callback payloads remain within Telegram's transport limit.
    for method in keys:
        r=open_editor(method)
        assert r['user']['step']=='paymentPolicyEdit' and all(len(c.encode())<=64 for c in callbacks(r)),r
        r=action(r,'back')
        assert r['user']['step']=='none'
    cases.append('canonical_admin_all_method_controls')
    # The ordinary typed rule editor exposes registered mobile choices;
    # a new path remains paused until the operator enables and saves it.
    old=document()
    r=open_editor('bank_transfer')
    r=begin_rule(r,'access','phone','Fixture verified phone')
    assert any(c.endswith('_choice_mobile') for c in callbacks(r))
    assert any(c.endswith('_choice_iran_mobile') for c in callbacks(r))
    r=action(r,'choice_mobile')
    assert pending_condition()==leaf('phone',mode='mobile')
    assert editor()['pending_rule']['enabled'] is False
    r=finish_rule(r);r=action(r,'preview')
    r=action(r,'back');r=discard_editor(r)
    assert document()==old and effects()==admitted
    cases.append('canonical_admin_typed_verification_path_explicit_mode_and_activation')
    # Role revocation, forged callback source, wrong target, valid retry.
    sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_9002'")
    r=open_editor('wallet',9002)
    r=choose_access(r,'nobody',9002);r=action(r,'preview',9002)
    save=next(c for c in callbacks(r) if c.endswith('_save'))
    old=document();pending=editor(9002)
    for extra in ({'unproven_button':True},{'source_bot_id':12345},{'chat_type':'group'},{'message_id':pending['prompt']+100}):
        admin(9002,callback=save,**extra)
        assert document()==old and editor(9002)==pending
    sql("UPDATE setting SET value='support' WHERE type='ADMIN_ROLE_9002'")
    admin(9002,callback=save)
    assert document()==old and editor(9002)==pending
    sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_9002'")
    r=admin(9002,callback=save)
    assert r['user']['step']=='none' and document()['gatewayPaymentPolicies']['methods']['wallet']['access'][0]['expression']==leaf('nobody')
    cases.append('canonical_admin_authentic_source_current_role_and_target')
    # Exact native transport ACK/CAS ownership (fixture uses the actual
    # presentation owner; only the network response is synthetic).
    reject={'ok':False,'error_code':400,'description':"Bad Request: message can't be edited"}
    malformed={'ok':False,'error_code':400,'description':'Bad Request: invalid reply markup'}
    def ack(mid,actor=9001):
        return {'ok':True,'result':{'message_id':mid,'chat':{'id':actor}}}
    old=document()
    for outcome,wire,expected_sends in [
        (None,{},0),(malformed,{},0),(reject,{'send_result':None},1),
        (reject,{'send_result':ack(951,2002)},1),
        (reject,{'send_result':ack(952),'fixture_phone_cas_drift':['send',0]},1),
        (ack(81),{'fixture_phone_cas_drift':['edit',0]},0),
    ]:
        r=open_editor('gift_card');prior=editor()
        cb=next(c for c in callbacks(r) if c.endswith('_section_access'))
        r=admin(callback=cb,edit_result=outcome,record_delete=True,**wire)
        current=editor()
        assert current['prompt']==prior['prompt'] and current['prompt_token']==prior['token'],(current,prior,r)
        assert current['token']!=prior['token'] and document()==old
        assert len([e for e in r['events'] if e[0]=='send'])==expected_sends,r
        assert not any(e[0] in ('delete','markup') for e in r['events']),r
        # Genuine Home clears only the owned card; cannot save a draft.
        r=run('shortcut',actor=9001,callback='mainMenu',message_id=700,record_delete=True)
        assert r['user']['step']=='none' and document()==old,r
        assert any(e[0]=='markup' and e[1]==prior['prompt'] for e in r['events']),r
    r=open_editor('gift_card');prior=editor()
    cb=next(c for c in callbacks(r) if c.endswith('_section_access'))
    r=admin(callback=cb,edit_result=reject,send_result=ack(953),record_delete=True)
    assert editor()['prompt']==953 and editor()['prompt_token']==editor()['token'],r
    assert ['delete',prior['prompt'],9001] in r['events'],r
    r=action(r,'back');r=action(r,'back')
    assert r['user']['step']=='none' and document()==old
    cases.append('canonical_admin_transport_ack_replacement_cas_home')
    # Rejected, uncertain and CAS-drifted forms must not consume text
    # intended for the last confirmed screen. Refresh is edit-only.
    for outcome,wire in [(None,{}),(malformed,{}),(ack(81),{'fixture_phone_cas_drift':['edit',0]})]:
        old=document();r=cap_form(open_editor('gift_card'));prior=editor()
        cap=next(c for c in callbacks(r) if c.endswith('_choice_at_most'))
        r=admin(callback=cap,edit_result=outcome,**wire)
        current=editor()
        assert current['screen']=='form' and current['prompt_token']!=current['token'],current
        draft=current['draft']
        r=admin(text='750000',edit_result=reject,record_delete=True)
        assert editor()==current and document()==old and effects()==admitted,r
        assert len([e for e in r['events'] if e[0]=='edit'])==1,r
        assert not any(e[0] in ('delete','markup') or (e[0]=='send' and e[2]) for e in r['events']),r
        # A fresh request may acknowledge the known target but must not
        # consume the same text that initiated the recovery.
        r=admin(text='750000')
        recovered=editor()
        assert recovered['screen']=='form' and recovered['draft']==draft and recovered['prompt_token']==recovered['token'],r
        assert recovered['update']>current['update'],recovered
        r=admin(text='750000',update_id=recovered['update']-1)
        assert editor()==recovered and document()==old and effects()==admitted,r
        r=admin(text='750000')
        assert pending_condition()==leaf('amount',operator='at_most',amount=750000),r
        assert editor()['draft']==old['gatewayPaymentPolicies']['methods']['gift_card']
        r=action(r,'back');r=action(r,'back');r=action(r,'back')
        assert r['user']['step']=='none' and document()==old and effects()==admitted,r
    cases.append('canonical_admin_unconfirmed_form_refresh_never_consumes_input')
    # Exact current preview token from an authenticated keyboard is a
    # positive delivery readback. Without it the locked writer must refuse,
    # even when called directly with otherwise valid role/source/preview.
    for outcome,wire,readback_id in [(None,{},81),(reject,{'send_result':None},954)]:
        old=document();r=open_editor('gift_card')
        previous=editor()
        preset='nobody' if previous['draft']['access'][0]['expression']==leaf('everyone') else 'everyone'
        r=choose_access(r,preset)
        preview=next(c for c in callbacks(r) if c.endswith('_preview'))
        r=admin(callback=preview,edit_result=outcome,record_delete=True,**wire)
        unbound=editor()
        assert unbound['ready'] and unbound['screen']=='preview' and unbound['prompt_token']!=unbound['token'],r
        save=next(c for c in callbacks(r) if c.endswith('_save'))
        markup=next(e[2] for e in reversed(r['events']) if e[0] in ('edit','send') and e[2] and save in e[2])
        source_before=sql("SELECT value FROM setting WHERE type='ACHBOT_ADMIN_GATEWAY_SOURCE'")
        r=admin(callback=save,callback_markup=markup,fixture_direct_policy_save=True)
        assert r['events']==[['save_denied','payment_policy_editor_stale']] and editor()==unbound,r
        r=admin(callback=save,unproven_button=True,message_id=readback_id)
        assert editor()==unbound and document()==old,r
        assert sql("SELECT value FROM setting WHERE type='ACHBOT_ADMIN_GATEWAY_SOURCE'")==source_before
        r=admin(callback=save,callback_markup=markup,message_id=readback_id,record_delete=True)
        assert r['user']['step']=='none' and document()['gatewayPaymentPolicies']['methods']['gift_card']['access'][0]['expression']==leaf(preset),r
        assert not any(e[0] in ('delete','send') for e in r['events']),r
        assert effects()==admitted,r
    # Stale controls can refresh an unconfirmed screen without applying
    # their old action. Explicit cancel remains possible after recovery.
    old=document();r=cap_form(open_editor('gift_card'))
    cap=next(c for c in callbacks(r) if c.endswith('_choice_at_most'))
    r=admin(callback=cap,edit_result=None)
    unbound=editor()
    r=admin(callback=cap)
    assert editor()['screen']=='form' and editor()['draft']==unbound['draft'] and editor()['prompt_token']==editor()['token'],r
    cancel=subprocess.check_output(['php','-r',"require 'messages/loader.php'; echo achbotMessage('legacy_buttons.cancel');"],cwd=ROOT,text=True)
    r=admin(text=cancel)
    assert r['user']['step']=='none' and document()==old and effects()==admitted,r
    cases.append('canonical_admin_unbound_preview_requires_positive_readback_and_cancel')
    # Native literal admin input and positive saved notice preserve the
    # same original source-bound publication contract.
    old=document();r=open_editor('gift_card')
    r=action(r,'section_access');r=action(r,'entry_0');r=action(r,'name')
    name='Fixture <b>name</b> & "literal"'
    r=admin(text=name)
    assert editor()['draft']['access'][0]['name']==name,r
    r=action(r,'back');r=action(r,'back');r=action(r,'preview')
    notices=[e[1] for e in r['events'] if e[0] in ('send','edit') and e[3]=='HTML']
    assert any(isinstance(body,dict) and name in visible_body(body) and '&lt;b&gt;' not in visible_body(body) for body in notices),r
    r=action(r,'save')
    assert r['user']['step']=='none' and any(e[0] in ('send','edit') and isinstance(e[1],dict) and catalog_message('method_policy.saved') in visible_body(e[1]) for e in r['events']),r
    assert document()['gatewayPaymentPolicies']['methods']['gift_card']['access'][0]['name']==name and effects()==admitted
    cases.append('canonical_admin_literal_preview_and_saved_notice_html')

    # The compact projection is display-only and preserves selection order.
    samples=[[],[8001],list(range(8001,8011)),list(range(8001,8012)),list(range(8001,8015)),list(range(8001,8122)),
             [8013,8002,8013,8001,8010,8007,8004,8005,8003,8006,8008,8009]]
    projection=subprocess.run(['php','-r',
        'require "src/Finance/PromotionGuidedEditor.php";'
        'echo json_encode(array_map("achbotPaymentSelectedUserSummary",json_decode($argv[1],true)),JSON_THROW_ON_ERROR);',
        json.dumps(samples)],cwd=ROOT,env=env,capture_output=True,text=True,check=True)
    for ids,summary in zip(samples,json.loads(projection.stdout),strict=True):
        distinct=list(dict.fromkeys(ids))
        expected=catalog_message('admin_rich.selected_count')+': '+str(len(distinct))
        if distinct:
            expected+='\n'+catalog_message('admin_rich.last_ids')+':\n'+'\n'.join(map(str,distinct[-10:]))
        assert summary==expected,(ids,summary,expected)
    # Add/remove IDs in the actual shared condition picker, retaining absent
    # customer IDs and the original condition until an explicit Save.
    old=document()
    r=open_editor('gift_card')
    r=action(r,'section_access');r=action(r,'entry_0');r=action(r,'replace_leaf')
    r=action(r,'type_customer');r=action(r,'aud_metric_add');r=action(r,'aud_metric_category_identity');r=action(r,'aud_pick_users');r=action(r,'aud_browse_users')
    r=action(r,'aud_numeric_ids')
    ids=[2001]+list(range(870000001,870000121))
    r=admin(text=' '.join(map(str,ids)))
    assert editor()['audience']['guide']['leaf_ids']==ids,r
    r=action(r,'aud_numeric_ids');before_edit=editor()
    r=admin(text='-2001 bad')
    assert editor()==before_edit and document()==old
    r=admin(text='-2001, +870000121 870000002')
    ids=ids[1:]+[870000121]
    assert editor()['audience']['guide']['leaf_ids']==ids,r
    r=action(r,'aud_leafdone')
    r=action(r,'aud_return')
    expr={'kind':'customer','args':{'kind':'users','ids':ids}}
    assert editor()['draft']['access'][0]['expression']==expr
    r=action(r,'back');r=action(r,'back');r=action(r,'preview')
    pages=[]
    while True:
        pages.extend(visible_body(e[1]) for e in r['events'] if e[0] in ('send','edit'))
        page=editor()['page']
        if not any(c.endswith('_page_'+str(page+1)) for c in callbacks(r)):break
        r=action(r,'page_'+str(page+1))
    rendered='\n'.join(pages)
    assert catalog_message('admin_rich.selected_count')+': '+str(len(ids)) in rendered,rendered
    assert catalog_message('admin_rich.last_ids')+':\n'+'\n'.join(map(str,ids[-10:])) in rendered,rendered
    assert catalog_message('payment.promotions.full_user_ids') in rendered
    assert all(str(i) in rendered for i in ids),rendered
    assert all(str(i) not in pages[0] for i in ids[:-10]),pages[0]
    assert 'Fixture | fixture' not in rendered
    assert document()==old
    r=action(r,'save')
    assert r['user']['step']=='none' and document()['gatewayPaymentPolicies']['methods']['gift_card']['access'][0]['expression']==expr
    # Editing an existing ID leaf must not discard its earlier IDs.
    r=open_editor('gift_card')
    r=action(r,'section_access');r=action(r,'entry_0');r=action(r,'replace_leaf')
    r=action(r,'type_customer');r=action(r,'aud_metric_replace');r=action(r,'aud_metric_category_identity');r=action(r,'aud_pick_users')
    assert editor()['audience']['guide']['leaf_ids']==ids
    r=action(r,'aud_numeric_remove');r=admin(text='870000002')
    r=action(r,'aud_leafdone');r=action(r,'aud_return')
    r=action(r,'back');r=action(r,'back');r=action(r,'preview')
    r=action(r,'save')
    assert r['user']['step']=='none'
    assert document()['gatewayPaymentPolicies']['methods']['gift_card']['access'][0]['expression']['args']['ids']==[i for i in ids if i!=870000002]
    cases.append('canonical_admin_numeric_ids_atomic_edit_and_full_preview')
    # Read-only policy test and typed history predicate through the actual
    # editor. A multi-condition requirement remains separate from access.
    old=document()
    r=open_editor('gift_card')
    r=begin_rule(r,'mandatory','history_count','Fixture history')
    r=action(r,'choice_buy');r=action(r,'choice_at_least');r=admin(text='17');r=admin(text='30');r=action(r,'choice_recent')
    assert pending_condition()==leaf('history_count',metric='buy',operator='at_least',count=17,days=30,direction='recent')
    r=finish_rule(r);r=action(r,'test')
    r=admin(text='2001 750000');r=action(r,'route_buy')
    assert editor()['screen']=='test_result' and document()==old and effects()==admitted
    result=next(e[1] for e in reversed(r['events']) if e[0] in ('send','edit'))
    assert isinstance(result,dict),r
    shown=visible_body(result)
    assert all(catalog_message('method_policy.'+key) in shown for key in ('test_current','test_draft','test_individual','history_count','test_deny')),r
    r=leave_test(r);r=discard_editor(r)
    assert document()==old and r['user']['step']=='none'
    cases.append('canonical_admin_history_and_read_only_test')
    assert effects()==admitted

    # The read-only test must cover the actual nonnegative evaluator domain,
    # including a zero cap, without admitting any real payment or changing
    # the active policy. Use an otherwise allowed method to isolate the cap.
    original=document()
    fixture=document()
    fixture['giftCardState']='on'
    fixture['gatewayPaymentPolicies']['methods']['gift_card']=policy(path('ordinary_access',leaf('everyone')))
    store(fixture);old=document()
    r=open_editor('gift_card')
    r=cap_form(r);r=action(r,'choice_at_most');r=admin(text='۰')
    assert pending_condition()==leaf('amount',operator='at_most',amount=0)
    r=finish_rule(r);r=action(r,'test')
    draft=editor()['draft']
    r=admin(text='2001 -1')
    assert editor()['screen']=='test_input' and editor()['draft']==draft and document()==old and effects()==admitted
    r=admin(text='2001 ۰');assert editor()['screen']=='test_route' and editor()['test']['amount']==0
    r=action(r,'route_buy')
    result=visible_body(next(e[1] for e in reversed(r['events']) if e[0] in ('send','edit')))
    assert editor()['screen']=='test_result' and catalog_message('method_policy.test_allow') in result and catalog_message('method_policy.test_deny') not in result,result
    r=action(r,'back');r=action(r,'back');r=admin(text='2001 1');r=action(r,'route_buy')
    result=visible_body(next(e[1] for e in reversed(r['events']) if e[0] in ('send','edit')))
    assert editor()['test']['amount']==1 and catalog_message('method_policy.test_allow') in result and catalog_message('method_policy.test_deny') in result,result
    r=leave_test(r);r=discard_editor(r)
    assert document()==old and effects()==admitted and r['user']['step']=='none'
    store(original)
    cases.append('canonical_read_only_zero_amount_cap_boundary')

    # Saved detail never opens a draft; testing it is read-only and shows
    # only the saved decision. Quick exemption is an ordinary access path.
    original=document()
    fixture=document();fixture['giftCardState']='on'
    compound=path('compound',dict(kind='all',conditions=[{'kind':'customer','args':{'kind':'users','ids':[2002]}},leaf('nobody')]))
    fixture['gatewayPaymentPolicies']['methods']['gift_card']=dict(
        mandatory=[path('cap',leaf('amount',operator='at_most',amount=100)),path('phone',leaf('phone',mode='mobile'))],
        access=[path('ordinary',leaf('nobody')),compound])
    store(fixture);old=document()
    r=admin(callback='gr|p|open_gift_card')
    assert r['user']['step']=='none' and {'gr|p|edit_gift_card','gr|p|test_gift_card','gr|p|exempt_gift_card','gr|p|users_gift_card'}<=set(callbacks(r)),r
    assert isinstance(next(e[1] for e in r['events'] if e[0] in ('send','edit')),dict)
    r=admin(callback='gr|p|test_gift_card')
    assert editor()['mode']=='saved_test' and 'draft' not in editor()
    r=admin(text='2001 101');r=action(r,'route_buy')
    shown=visible_body(next(e[1] for e in reversed(r['events']) if e[0] in ('send','edit')))
    assert catalog_message('method_policy.test_current') in shown and catalog_message('method_policy.test_draft') not in shown
    assert catalog_message('method_policy.test_deny') in shown and document()==old
    r=leave_test(r);assert r['user']['step']=='none'
    r=admin(callback='gr|p|exempt_gift_card');assert editor()['screen']=='exempt_add_input'
    pending=editor()
    r=admin(text='2001 invalid');assert editor()==pending and document()==old
    r=admin(text='۲۰۰۱، 99999999 2001')
    assert editor()['screen']=='preview' and editor()['ready'] and document()==old
    expected=old['gatewayPaymentPolicies']['methods']['gift_card']
    added=editor()['draft']['access'][-1]
    assert added==path('access_exempt_users',{'kind':'customer','args':{'kind':'users','ids':[2001,99999999]}})
    assert editor()['draft']==dict(mandatory=expected['mandatory'],access=expected['access']+[added])
    r=action(r,'save');assert r['user']['step']=='none' and 'gr|p|users_gift_card' in callbacks(r)
    saved=document()
    r=admin(callback='gr|p|exempt_gift_card');r=admin(text='2001 99999999')
    assert not editor()['ready'] and not any(c.endswith('_save') for c in callbacks(r)) and document()==saved
    r=action(r,'back')
    r=admin(callback='gr|p|users_gift_card');assert editor()['screen']=='exempt_list'
    r=action(r,'exempt_search');r=admin(text='99999999')
    shown=visible_body(next(e[1] for e in reversed(r['events']) if e[0] in ('send','edit')))
    assert '99999999' in shown and '2001' not in shown
    r=action(r,'exempt_remove_input');r=admin(text='2001 99999999')
    assert editor()['draft']==expected and document()==saved
    r=action(r,'save');assert r['user']['step']=='none' and document()==old and effects()==admitted
    cases.append('canonical_saved_detail_test_and_quick_exemption_add_search_remove_no_money')
    # Paused and multiple independent paths are never merged implicitly.
    fixture=document()
    rules=fixture['gatewayPaymentPolicies']['methods']['gift_card']['access']
    selected={'kind':'customer','args':{'kind':'users','ids':[99999999]}}
    rules.extend([path('paused',selected,False),path('active',{'kind':'customer','args':{'kind':'users','ids':[2002]}})])
    store(fixture);old=document()
    r=admin(callback='gr|p|exempt_gift_card');assert editor()['screen']=='exempt_select'
    r=action(r,'exempt_path_2');assert editor()['screen']=='exempt_paused'
    r=action(r,'exempt_new');r=admin(text='2001')
    assert editor()['draft']['access'][2]==rules[2] and editor()['draft']['access'][3]==rules[3]
    r=action(r,'discard');assert document()==old
    r=admin(callback='gr|p|exempt_gift_card');r=action(r,'exempt_path_2');r=action(r,'exempt_enable');r=admin(text='2001')
    assert editor()['draft']['access'][2]['enabled'] and editor()['draft']['access'][2]['expression']['args']['ids']==[99999999,2001]
    changed=document();changed['gatewayPaymentPolicies']['methods']['gift_card']['mandatory'].append(path('extra',leaf('everyone')))
    store(changed);r=action(r,'save')
    assert document()==changed and editor()['screen']=='preview' and editor()['ready']
    r=action(r,'save');assert r['user']['step']=='none' and document()['gatewayPaymentPolicies']['methods']['gift_card']['access'][2]['enabled']
    assert document()['gatewayPaymentPolicies']['methods']['gift_card']['mandatory']==changed['gatewayPaymentPolicies']['methods']['gift_card']['mandatory']
    assert effects()==admitted
    store(original)
    cases.append('canonical_quick_exemption_explicit_paused_multiple_and_rebase')

    # A paused activation belongs only to the confirmed add form. Back
    # must cancel that choice; removing IDs may never activate a path.
    fixture=document()
    original_fixture=fixture
    def users_rule(key,ids,enabled=True,name=''):
        return dict(path(key,{'kind':'customer','args':{'kind':'users','ids':ids}},enabled),name=name)
    def gift_policy(value):return value['gatewayPaymentPolicies']['methods']['gift_card']
    def body(r):
        return visible_body(next(e[1] for e in reversed(r['events']) if e[0] in ('send','edit')))
    def delta_head(key,n):
        return catalog_message('method_policy.'+key)+': '+str(n)
    base_rules=[path('ordinary',leaf('nobody')),compound,users_rule('access_exempt_users',[1001,1002],False,'Paused path')]
    fixture=json.loads(json.dumps(original_fixture))
    gift_policy(fixture)['access']=base_rules
    store(fixture);old=document()
    r=admin(callback='gr|p|users_gift_card')
    r=action(r,'exempt_add_input');r=action(r,'exempt_enable')
    assert editor()['exemption']['add']=={'id':'access_exempt_users','activate':True}
    r=action(r,'back')
    assert editor()['screen']=='exempt_list' and 'add' not in editor()['exemption']
    # Abandon choosing a separate active path as well; the old list is
    # still selected, not silently switched to a prospective new path.
    r=action(r,'exempt_add_input');r=action(r,'exempt_new');r=action(r,'back')
    assert editor()['exemption']['id']=='access_exempt_users' and 'add' not in editor()['exemption']
    r=action(r,'exempt_remove_input');r=admin(text='1001')
    assert editor()['draft']['access'][2]==users_rule('access_exempt_users',[1002],False,'Paused path')
    assert delta_head('exempt_removed',1) in body(r) and '1001' in body(r)
    paused=catalog_message('method_policy.paused')
    assert paused+' ← '+paused in body(r) and document()==old
    r=action(r,'save')
    assert gift_policy(document())['access'][2]==users_rule('access_exempt_users',[1002],False,'Paused path')
    saved=document()
    # Removing the last ID terminates this paused identity. Adding after
    # Back creates an active path with a fresh identity, not the old status.
    r=admin(callback='gr|p|users_gift_card')
    r=action(r,'exempt_remove_input');r=admin(text='1002')
    assert editor()['draft']['access']==base_rules[:2] and editor()['exemption']['id'] is None
    r=action(r,'back');r=action(r,'exempt_add_input');r=admin(text='1005')
    added=editor()['draft']['access'][-1]
    assert added['id']!='access_exempt_users' and added==users_rule(added['id'],[1005])
    assert editor()['draft']['access']==base_rules[:2]+[added] and document()==saved
    shown=body(r)
    assert delta_head('exempt_removed',1) in shown and delta_head('exempt_added',1) in shown and '1002' in shown and '1005' in shown
    assert catalog_message('method_policy.no_items')+' ← '+catalog_message('method_policy.enabled') in shown
    r=action(r,'discard');assert document()==saved
    # Repeat to commit and verify exact path status and unaffected paths.
    r=admin(callback='gr|p|users_gift_card');r=action(r,'exempt_remove_input');r=admin(text='1002')
    r=action(r,'back');r=action(r,'exempt_add_input');r=admin(text='1005')
    expected=editor()['draft'];r=action(r,'save')
    assert gift_policy(document())==expected and expected['access'][-1]['enabled'] and effects()==admitted
    cases.append('canonical_quick_exemption_abandoned_activation_and_deleted_path_recreation')

    # Cross-path preview covers the complete saved baseline, not just
    # the last selected origin. Rebase and discard retain exact semantics.
    fixture=json.loads(json.dumps(original_fixture));gift_policy(fixture)['access']=base_rules
    store(fixture);old=document()
    def two_changes():
        r=admin(callback='gr|p|users_gift_card')
        r=action(r,'exempt_remove_input');r=admin(text='1001')
        r=action(r,'back');r=action(r,'exempt_add_input');r=action(r,'exempt_new');r=admin(text='1003')
        return r
    def check_two_changes(r):
        shown=body(r);draft=editor()['draft']
        assert draft['access'][2]==users_rule('access_exempt_users',[1002],False,'Paused path')
        assert draft['access'][-1]==users_rule(draft['access'][-1]['id'],[1003])
        assert delta_head('exempt_removed',1) in shown and delta_head('exempt_added',1) in shown
        assert '1001' in shown and '1003' in shown and paused+' ← '+paused in shown,shown
        assert shown.count(catalog_message('method_policy.exempt_change'))==2,shown
        return draft
    r=two_changes();check_two_changes(r)
    r=action(r,'discard');assert document()==old
    r=two_changes();expected=check_two_changes(r)
    # A non-overlapping mandatory edit requires a fresh preview of the
    # combined policy while retaining every access delta.
    changed=document();gift_policy(changed)['mandatory'].append(path('extra_delta',leaf('everyone')))
    store(changed);r=action(r,'save')
    assert document()==changed and editor()['screen']=='preview' and editor()['ready']
    rebased=check_two_changes(r)
    assert rebased['mandatory']==gift_policy(changed)['mandatory']
    r=action(r,'save');assert gift_policy(document())==rebased and effects()==admitted
    # A concurrent identical edit has no remaining delta to save.
    fixture=json.loads(json.dumps(original_fixture));gift_policy(fixture)['access']=base_rules
    store(fixture)
    r=two_changes();expected=check_two_changes(r)
    convergent=document();convergent['gatewayPaymentPolicies']['methods']['gift_card']=expected
    store(convergent);r=action(r,'save')
    assert document()==convergent and not editor()['ready'] and not any(c.endswith('_save') for c in callbacks(r))
    assert any(e[0]=='ack' and catalog_message('payment.promotions.no_changes') in e for e in r['events']),r
    assert editor()['exemption']['baseline_paths']=={'2':expected['access'][2],'3':expected['access'][3]},editor()
    r=action(r,'back');assert editor()['screen']=='exempt_select'
    r=action(r,'back');assert r['user']['step']=='none' and document()==convergent
    cases.append('canonical_quick_exemption_full_delta_across_paths_and_rebase')

    # Same names, equal counts and different memberships remain
    # distinguishable on every page, including paused and unnamed paths.
    fixture=json.loads(json.dumps(original_fixture))
    members=[users_rule('select_'+str(i),[31000+i,32000+i],i%3!=0,'Same name' if i<6 else '') for i in range(12)]
    gift_policy(fixture)['access']=base_rules[:2]+members
    store(fixture);old=document()
    def selection_buttons(r):
        return [b for e in r['events'] if e[0] in ('send','edit') and e[2]
            for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row
            if 'exempt_path_' in b.get('callback_data','')]
    r=admin(callback='gr|p|users_gift_card')
    keys=selection_buttons(r);assert len(keys)==10 and len(set(b['text'] for b in keys))==10
    assert all(b['text'].startswith(str(i+3)+' — ') for i,b in enumerate(keys))
    shown=body(r)
    assert all(str(31000+i) in shown and str(32000+i) in shown for i in range(10))
    assert '31010' not in shown and '31011' not in shown
    r=action(r,'page_1');keys=selection_buttons(r)
    assert len(keys)==2 and len(set(b['text'] for b in keys))==2
    assert keys[0]['text'].startswith('13 — ') and keys[1]['text'].startswith('14 — ')
    shown=body(r);assert all(str(31000+i) in shown and str(32000+i) in shown for i in (10,11))
    r=action(r,'exempt_path_12');assert editor()['exemption']['id']=='select_10'
    r=action(r,'back');assert editor()['screen']=='exempt_select' and editor()['page']==1
    r=action(r,'exempt_path_13');assert editor()['exemption']['id']=='select_11'
    r=action(r,'exempt_remove_input');r=admin(text='31011')
    target=users_rule('select_11',[32011],True)
    assert editor()['draft']['access']==base_rules[:2]+members[:-1]+[target]
    r=action(r,'save')
    assert gift_policy(document())['access']==base_rules[:2]+members[:-1]+[target] and effects()==admitted
    store(original_fixture)
    cases.append('canonical_quick_exemption_distinct_paginated_selection_exact_target')

    # Raw settings are real stored bytes in the isolated DB. Distinguish
    # invalid policy from unrelated duplicate-bearing historical fields.
    def raw_store(raw):
        sql("UPDATE setting SET value=CONVERT(UNHEX('"+raw.encode().hex()+"') USING utf8mb4) WHERE type='BOT_STATES'")
    def raw_current():
        return sql("SELECT value FROM setting WHERE type='BOT_STATES'")
    dump=lambda value:json.dumps(value,separators=(',',':'))
    valid=document()
    valid['cartToCartState']='on';valid['walletState']='on'
    valid['gatewayPaymentPolicies']['methods']['bank_transfer']=policy(path('ordinary',leaf('everyone')))
    valid['gatewayPaymentPolicies']['methods']['wallet']=policy(path('ordinary',leaf('everyone')))
    raw=dump(valid);raw_store(raw)
    allowed=run('method_policy_admin',actor=9001,fixture_policy_read=True)
    assert allowed['events']==[['policy_read','ALLOW',True,True,None],['admin_read',True]],allowed
    r=run('standard',actor=2002,callback='selectPlan7_1_none')
    fresh_id,fresh_hash=sql("SELECT id,hash_id FROM pays WHERE user_id=2002 ORDER BY id DESC LIMIT 1").split('\t')
    bank=dump(valid['gatewayPaymentPolicies']['methods']['bank_transfer'])
    denied=dump(policy(path('off',leaf('nobody'))))
    member='"bank_transfer":'+bank
    assert raw.count(member)==1
    deny_raw=raw.replace(member,'"bank_transfer":'+denied,1)
    raw_store(deny_raw)
    assert run('method_policy_admin',actor=9001,fixture_policy_read=True)['events'][0][1:4]==['DENY',False,True]
    assert run('discount_issue_fixture',actor=2002,pay=int(fresh_id),hash=fresh_hash)['events'][0]==['denied','checkout_method_unavailable']
    # Both orderings and escaped equivalent spellings of member names are
    # ambiguous, regardless of which definition PHP would otherwise retain.
    duplicate_members=[
        '"bank_transfer":'+denied+','+member,
        member+',"bank_transfer":'+denied,
        '"bank_transfer":'+denied+',"\\u0062ank_transfer":'+bank,
    ]
    before_effects=effects()
    duplicates=[raw.replace(member,pair,1) for pair in duplicate_members]
    doc_member='"gatewayPaymentPolicies":'+dump(valid['gatewayPaymentPolicies'])
    assert raw.count(doc_member)==1
    duplicates.append(raw.replace(doc_member,'"gatewayPaymentPolicies":null,'+doc_member,1))
    # A duplicate inside an inactive branch is still part of the same
    # invalid canonical document; the last definition must not win.
    inactive=valid.copy();inactive['gatewayPaymentPolicies']=json.loads(dump(valid['gatewayPaymentPolicies']))
    inactive['gatewayPaymentPolicies']['methods']['bank_transfer']['access'].append(path('inactive',leaf('nobody'),False))
    inactive_raw=dump(inactive)
    target='"id":"inactive","name":"","enabled":false,"expression":{"kind":"nobody","args":[]}'
    assert inactive_raw.count(target)==1
    duplicates.append(inactive_raw.replace(target,target.replace('"kind":"nobody"','"kind":"everyone","kind":"nobody"'),1))
    for ambiguous in duplicates:
        raw_store(ambiguous)
        r=run('method_policy_admin',actor=9001,fixture_policy_read=True,expected_ambiguity=True)
        assert r['events']==[['policy_read','DEFERRED',False,False,None],['admin_read',False,'payment_policy_methods']],r
        assert run('discount_issue_fixture',actor=2002,pay=int(fresh_id),hash=fresh_hash,
                   expected_ambiguity=True)['events'][0]==['denied','checkout_method_unavailable']
        assert run('discount_issue_fixture',pay=original_pay,hash=original_hash)['events'][0]==['issue','issued']
        assert raw_current()==ambiguous and effects()==before_effects
    cases.append('canonical_duplicate_policy_raw_selector_first_admission_original_continuation')

    # A valid acknowledged preview can become ambiguous before locked Save.
    # The authoritative writer must reject even a no-change Save; it cannot
    # resolve raw data by collapsing duplicates and consuming the editor.
    raw_store(raw)
    r=open_editor('bank_transfer');r=action(r,'preview')
    save=next(c for c in callbacks(r) if c.endswith('_save'))
    prompt=editor()['prompt'];draft_before=editor()
    marker_before=sql("SELECT HEX(value) FROM setting WHERE type='ACHBOT_ADMIN_GATEWAY_SOURCE'")
    ambiguous=raw.replace(member,duplicate_members[2],1);raw_store(ambiguous)
    r=admin(callback=save,message_id=prompt,fixture_locked_policy_save=True,expected_ambiguity=True)
    assert r['events']==[['locked_save',False]] and editor()==draft_before,r
    assert raw_current()==ambiguous and sql("SELECT HEX(value) FROM setting WHERE type='ACHBOT_ADMIN_GATEWAY_SOURCE'")==marker_before
    r=admin(fixture_settings_update='fixture_unrelated_edit')
    assert r['events']==[['settings_write',True]],r
    saved=raw_current()
    assert duplicate_members[2] in saved and json.loads(saved)['fixture_unrelated_edit']=='updated'
    assert editor()==draft_before and effects()==before_effects
    raw_store(raw)
    r=admin(callback=save,message_id=prompt)
    assert r['user']['step']=='none',r
    # An already-open draft must still be discardable during ambiguity.
    r=open_editor('bank_transfer');back=next(c for c in callbacks(r) if c.endswith('_back'))
    raw_store(ambiguous)
    r=admin(callback=back)
    assert r['user']['step']=='none' and raw_current()==ambiguous,r
    cases.append('canonical_duplicate_policy_locked_save_rejected_unrelated_write_preserves_raw')

    # An ambiguity in just one availability flag is not a global deny.
    # Unrelated duplicate-bearing settings retain their previous semantics
    # and exact raw members through a normal, authorized policy save.
    unrelated='"fixture_unrelated_duplicate":{"same":1,"\\u0073ame":2}'
    flags=raw[:-1]+','+unrelated+',"cartToCartState":"off","\\u0063artToCartState":"on"}'
    raw_store(flags)
    r=run('method_policy_admin',actor=9001,fixture_policy_read=True,expected_ambiguity=True)
    assert r['events']==[['policy_read','DENY',False,True,None],['admin_read',True]],r
    r=admin(fixture_settings_update='cartToCartState',expected_ambiguity=True)
    assert r['events']==[['settings_write',False]] and raw_current()==flags,r
    r=open_editor('bank_transfer');r=action(r,'preview')
    r=action(r,'save')
    assert r['user']['step']=='none',r
    saved=raw_current()
    assert unrelated in saved and '"\\u0063artToCartState":"on"' in saved and '"cartToCartState":"off"' in saved
    # A valid manual repair immediately restores the normal policy, with
    # no persistent quarantine, new flag, limit or recovery workflow.
    raw_store(raw[:-1]+','+unrelated+'}')
    r=run('method_policy_admin',actor=9001,fixture_policy_read=True)
    assert r['events']==[['policy_read','ALLOW',True,True,None],['admin_read',True]],r
    r=open_editor('bank_transfer');r=action(r,'preview');r=action(r,'save')
    assert r['user']['step']=='none' and unrelated in raw_current()
    assert effects()==before_effects
    cases.append('canonical_duplicate_flag_isolated_and_unrelated_duplicate_members_preserved')
    return cases

if __name__=='__main__':
    with owned.owned_database(databases=(DB,)) as (w,env):
        cases=check_routes(w,env)
    print(json.dumps({'status':'PASS','cases':cases,'external_requests':0,'production_mutations':0}))
