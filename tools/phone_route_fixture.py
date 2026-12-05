"""Source-real phone assurance regression using the existing owned checkout fixture."""
import json
import time
import subprocess
from concurrent.futures import ThreadPoolExecutor
from customer_route_fixture import seed
from catalog_fixture import message

def check_phone_routes(sql,run,w,env,db):
    seed(sql)
    cases=[]
    state=json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
    def policy(mode='iran_mobile',ids=None,condition=None):
        return dict(mode=mode,exempt_users=ids or [],exemption=condition)
    def settings(methods,**extra):
        value=dict(state,**extra)
        value['gatewayPhoneAssurance']=dict(version=1,methods=methods)
        sql("UPDATE setting SET value=CONVERT(UNHEX('"+json.dumps(value).encode().hex()+"') USING utf8mb4) WHERE type='BOT_STATES'")
    def identity(actor=2001):
        return sql(f"SELECT CONCAT_WS('|',COALESCE(phone,''),COALESCE(phone_verification_source,''),COALESCE(phone_verified_at,'')) FROM users WHERE userid={actor}")
    def buttons(r):
        return [b for e in r['events'] if e[0] in ('send','edit') and len(e)>2 and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row]
    def callbacks(r):
        return [b['callback_data'] for b in buttons(r) if 'callback_data' in b]
    def mid(pid):
        return int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='selector' AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))
    def draft(actor=2001):
        r=run('standard',actor=actor,callback='selectPlan7_1_none')
        pid,h=sql(f"SELECT id,hash_id FROM pays WHERE user_id={actor} ORDER BY id DESC LIMIT 1").split('\t')
        return int(pid),h,r
    def contact(number='+989123456789',actor=2001,owner=2001,**kw):
        return run('phone',actor=actor,contact=dict(user_id=owner,phone_number=number),**kw)
    def admission():
        return tuple(sql(f"SELECT COUNT(*) FROM {t}") for t in ('payment_attempts','service_operations','wallet_entries'))
    def open_step(pid,h,tag):
        r=run('phone',callback=f'pv_{tag}_{h}',message_id=mid(pid))
        assert r['user']['step']=='phoneCheckout',r
        assert any(e[0]=='send' and json.loads(e[2])['keyboard'][0][0].get('request_contact') is True for e in r['events'] if len(e)>2 and e[2]),r
        return r
    methods={m:policy() for m in ('bank_transfer','zarinpal','wallet')}
    settings(methods)
    pid,h,r=draft()
    assert {'pv_B_'+h,'pv_Z_'+h,'pv_W_'+h}<=set(callbacks(r)),r
    assert not any('url' in b and 'zarinpal' in b['url'] for b in buttons(r)),r
    before=admission()
    assert run('discount_issue_fixture',pay=pid,hash=h)['events'][0]==['denied','checkout_phone_required']
    assert run('wallet',hash=h,expect_denied=True)['events'][0]==['denied','checkout_phone_required']
    assert not any(e[0]=='merchant' for e in run('browser_issue',pay=pid,hash=h)['events'])
    assert admission()==before
    cases.append('phone_first_admission_locked_manual_wallet_hosted')
    open_step(pid,h,'B')
    old=identity()
    for number,owner,kw in [('+12025550123',2001,{}),('+989123456789',2002,{}),('junk',2001,{}),('+989123456789',2001,{'chat_type':'group'})]:
        r=contact(number,owner=owner,**kw)
        assert identity()==old and admission()==before,(r,identity())
        assert r['user']['step']=='phoneCheckout',r
    r=contact('0098 912 345 6789')
    assert r['user']['step']=='none' and identity().startswith('+989123456789|telegram_contact|'),r
    assert 'pm_b_'+h in callbacks(r) and 'pv_back_'+h in callbacks(r),r
    assert admission()==before
    saved=identity()
    contact('+989123456780')
    assert identity()==saved and admission()==before
    assert run('discount_issue_fixture',pay=pid,hash=h)['events'][0]==['issue','issued']
    sql("UPDATE users SET phone=NULL,phone_verification_source=NULL,phone_verified_at=NULL WHERE userid=2001")
    again=run('discount_issue_fixture',pay=pid,hash=h)
    assert again['events'][0][0]=='issue',again
    cases.append('phone_contact_provenance_resume_and_original_receipt')
    pid,h,r=draft()
    open_step(pid,h,'W')
    settings(dict(methods,wallet=policy('mobile')))
    old=identity()
    r=contact()
    assert r['user']['step']=='none' and identity()==old and 'pv_W_'+h in callbacks(r),r
    open_step(pid,h,'W')
    r=run('phone',text=message('phone_assurance.back_methods'))
    assert r['user']['step']=='none' and 'pv_W_'+h in callbacks(r),r
    assert identity()==old
    cases.append('phone_policy_change_and_cancel_refresh_original')
    settings(dict(methods,wallet=policy(ids=[2001])))
    pid,h,r=draft()
    assert 'pw_'+h in callbacks(r) and 'pv_B_'+h in callbacks(r),r
    settings(dict(methods,wallet=policy()),gatewayRuleExemptUsers={'wallet':[2001]})
    pid,h,r=draft()
    assert 'pv_W_'+h in callbacks(r),r
    cases.append('phone_exemption_independent_of_gateway_access')
    # Actual authenticated operator writer: mode, ID editor, then save.
    r=run('phone_admin',actor=9001,callback='gr|ph|bank_transfer')
    mode=next(c for c in callbacks(r) if c.startswith('gr|pm|bank_transfer|mobile|'))
    r=run('phone_admin',actor=9001,callback=mode)
    doc=json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
    assert doc['gatewayPhoneAssurance']['methods']['bank_transfer']['mode']=='mobile',r
    edit=next(c for c in callbacks(r) if c.startswith('gr|pi|bank_transfer|'))
    r=run('phone_admin',actor=9001,callback=edit)
    assert r['user']['step']=='phoneRuleEdit',r
    r=run('phone_admin',actor=9001,text='2001 987654')
    save=next(c for c in callbacks(r) if c.startswith('gr|ps|'))
    assert '#2001' in str(r['events']) and '#987654' in str(r['events']),r
    r=run('phone_admin',actor=9001,callback=save)
    doc=json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
    assert doc['gatewayPhoneAssurance']['methods']['bank_transfer']['exempt_users']==[2001,987654],r
    assert doc['gatewayRuleExemptUsers']=={'wallet':[2001]},doc
    cases.append('phone_admin_atomic_mode_and_id_editor')
    r=run('phone_admin',actor=9001,callback='gr|ph|bank_transfer')
    edit=next(c for c in callbacks(r) if c.startswith('gr|pe|bank_transfer|'))
    r=run('phone_admin',actor=9001,callback=edit)
    advanced=next(c for c in callbacks(r) if c.endswith('_advanced_definition'))
    r=run('phone_admin',actor=9001,callback=advanced)
    assert any(isinstance(e[1],dict) and e[1].get('is_rtl') for e in r['events'] if e[0] in ('send','edit')),r
    expression='ALL\nage >= 30\nANY\nusers 2001,2002,987654\nsubscription valid servers=2,3 plans=7,8,9 categories=1,2\nEND\nEND'
    r=run('phone_admin',actor=9001,text=expression)
    done=next(c for c in callbacks(r) if c.endswith('_return'))
    r=run('phone_admin',actor=9001,callback=done)
    save=next(c for c in callbacks(r) if c.startswith('gr|ps|'))
    assert all('#'+str(i) in str(r['events']) for i in [2001,2002,987654,2,3,7,8,9,1]),r
    assert any(isinstance(e[1],dict) and e[1].get('is_rtl') for e in r['events'] if e[0] in ('send','edit')),r
    r=run('phone_admin',actor=9001,callback=save)
    doc=json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
    tree=doc['gatewayPhoneAssurance']['methods']['bank_transfer']['exemption']
    assert tree['kind']=='all' and tree['conditions'][1]['kind']=='any',tree
    assert tree['conditions'][1]['conditions'][1]['scope']=={'servers':[2,3],'plans':[7,8,9],'categories':[1,2]},tree
    assert doc['gatewayPhoneAssurance']['methods']['bank_transfer']['exempt_users']==[2001,987654]
    cases.append('phone_admin_nested_expression_and_full_rich_preview')
    r=run('phone',callback='phone_profile')
    assert r['user']['step']=='phoneProfile',r
    r=contact('+12025550123')
    assert r['user']['step']=='none' and identity().startswith('+12025550123|telegram_contact|'),r
    r=run('profile',callback='myInfo')
    assert '+12025550123' not in str(r['events']) and '0123' in str(r['events']),r
    cases.append('phone_profile_correction_and_masked_readback')
    # Top-up uses the same assurance admission, without Wallet self-payment.
    sql("UPDATE users SET phone=NULL,phone_verification_source=NULL,phone_verified_at=NULL WHERE userid=2001")
    settings(methods)
    sql(f"UPDATE users SET step='achbotWalletTopup:amount:100000:81:{int(time.time())}' WHERE userid=2001")
    r=run('topup',update_id=200001)
    assert ['topup','created'] in r['events'],r
    pid,h=sql("SELECT id,hash_id FROM pays WHERE user_id=2001 ORDER BY id DESC LIMIT 1").split('\t')
    pid=int(pid)
    assert 'pv_B_'+h in callbacks(r) and 'pv_W_'+h not in callbacks(r),r
    # Top-up uses a fresh, later sequence than the prior synthetic amount.
    r=run('phone',callback='pv_B_'+h,message_id=mid(pid),update_id=200002)
    assert r['user']['step']=='phoneCheckout',r
    before=admission()
    r=contact(update_id=200003)
    assert 'pm_b_'+h in callbacks(r) and admission()==before,r
    assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
    cases.append('phone_topup_exact_resume_and_admission')
    # Current settings win while an already-rendered ordinary Wallet
    # callback waits at the real first-admission settings lock.
    settings({})
    pid,h,r=draft(actor=2002)
    assert 'pw_'+h in callbacks(r),r
    before=admission()
    balance=sql("SELECT wallet FROM users WHERE userid=2002")
    changed=dict(state,gatewayPhoneAssurance=dict(version=1,methods={'wallet':policy()}))
    update="UPDATE setting SET value=CONVERT(UNHEX('"+json.dumps(changed).encode().hex()+"') USING utf8mb4) WHERE type='BOT_STATES'"
    client=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--batch','--skip-column-names','--unbuffered',db]
    holder=subprocess.Popen(client,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        holder.stdin.write("START TRANSACTION; "+update+"; SELECT 'locked';\n");holder.stdin.flush()
        assert holder.stdout.readline().strip()=='locked'
        with ThreadPoolExecutor(max_workers=1) as pool:
            waiting=pool.submit(run,'wallet',actor=2002,hash=h,expect_denied=True,expect_conflict=True)
            try:
                end=time.monotonic()+5
                while time.monotonic()<end:
                    processes=sql("SHOW FULL PROCESSLIST")
                    if 'LOCK IN SHARE MODE' in processes and 'FROM setting' in processes:break
                    assert not waiting.done(),waiting.result()
                    time.sleep(.05)
                else:raise AssertionError(('phone_policy_admission_did_not_wait',processes))
            finally:
                holder.stdin.write("COMMIT;\n");holder.stdin.flush()
            r=waiting.result(timeout=15)
            assert r['events'][0] in (['denied','checkout_phone_required'],['snapshot_conflict',1020]),r
        assert run('wallet',actor=2002,hash=h,expect_denied=True)['events'][0]==['denied','checkout_phone_required']
        assert admission()==before and sql("SELECT wallet FROM users WHERE userid=2002")==balance
    finally:
        holder.stdin.close()
        holder.wait(timeout=5)
    cases.append('phone_current_policy_wins_over_waiting_wallet_admission')
    return cases
