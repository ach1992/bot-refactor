"""Source-real phone assurance regression using the existing owned checkout fixture."""
import json
import time
import subprocess
from concurrent.futures import ThreadPoolExecutor
from customer_route_fixture import seed
from catalog_fixture import message
from payment_policy_fixture import canonical_states, sql_value

def check_phone_routes(sql,run,w,env,db):
    seed(sql)
    cases=[]
    state=json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
    def policy(mode='iran_mobile',ids=None,condition=None):
        return dict(mode=mode,exempt_users=ids or [],exemption=condition)
    def settings(methods,**extra):
        value=dict(state,**extra)
        value['gatewayPhoneAssurance']=dict(version=1,methods=methods)
        sql("UPDATE setting SET value="+sql_value(canonical_states(value))+" WHERE type='BOT_STATES'")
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
    def open_step(pid,h,tag,**kw):
        r=run('phone',callback=f'pv_{tag}_{h}',message_id=mid(pid),**kw)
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
    # Deterministic interleaving at the existing discount owner: the
    # original removal callback was already dispatched when phone opening
    # won its actor transition. No artificial pay-row/fingerprint write.
    pid,h,r=draft()
    sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','phone-requote','percent',20,0,2,-1)")
    r=run('discount',callback='dsc_'+h)
    assert r['user']['step']=='discountCheckout_'+str(pid),r
    r=run('discount',text='phone-requote')
    discounted,amount=sql(f"SELECT hash_id,price FROM pays WHERE id={pid}").split('\t')
    assert discounted!=h and amount=='80' and 'pv_B_'+discounted in callbacks(r),r
    open_step(pid,discounted,'B')
    pending=sql("SELECT temp FROM users WHERE userid=2001")
    before=admission();old=identity()
    balance=sql("SELECT wallet FROM users WHERE userid=2001")
    pays=sql("SELECT COUNT(*) FROM pays")
    r=run('discount',callback='dsr_'+discounted)
    fresh,amount=sql(f"SELECT hash_id,price FROM pays WHERE id={pid}").split('\t')
    assert fresh!=discounted and amount=='100' and 'pv_B_'+fresh in callbacks(r),r
    assert r['user']['step']=='phoneCheckout' and sql("SELECT temp FROM users WHERE userid=2001")==pending,r
    r=contact()
    assert r['user']['step']=='none' and identity()==old and admission()==before,r
    assert sql("SELECT wallet FROM users WHERE userid=2001")==balance and sql("SELECT COUNT(*) FROM pays")==pays
    assert 'pv_B_'+fresh in callbacks(r) and 'pm_b_'+discounted not in callbacks(r),r
    assert any(e[0]=='send' and e[2] and json.loads(e[2]).get('remove_keyboard') is True for e in r['events']),r
    # Stale selector cannot establish a new purpose; current quote can.
    r=run('phone',callback='pv_B_'+discounted,message_id=mid(pid))
    assert r['user']['step']=='none' and identity()==old and admission()==before,r
    open_step(pid,fresh,'B')
    r=contact()
    assert r['user']['step']=='none' and 'pm_b_'+fresh in callbacks(r) and admission()==before,r
    assert run('discount_issue_fixture',pay=pid,hash=fresh)['events'][0]==['issue','issued']
    assert sql(f"SELECT p.price FROM payment_attempts a JOIN pays p ON p.id=a.pay_row_id WHERE a.pay_row_id={pid}")=='100'
    sql("UPDATE users SET phone=NULL,phone_verification_source=NULL,phone_verified_at=NULL WHERE userid=2001")
    cases.append('phone_changed_discount_quote_discards_contact_and_restores_current_selector')
    settings(dict(methods,wallet=policy(ids=[2001])))
    pid,h,r=draft()
    assert 'pw_'+h in callbacks(r) and 'pv_B_'+h in callbacks(r),r
    settings(dict(methods,wallet=policy()),gatewayRuleExemptUsers={'wallet':[2001]})
    pid,h,r=draft()
    assert 'pv_W_'+h in callbacks(r),r
    cases.append('phone_exemption_independent_of_gateway_access')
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
    changed=canonical_states(dict(state,gatewayPhoneAssurance=dict(version=1,methods={'wallet':policy()})))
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
    # All eight independently configured methods, three policy modes,
    # plus real crypto submenu and all first-admission transport families.
    # These are disposable synthetic settings only; no external calls.
    all_methods={'bank_transfer':'B','gift_card':'G','nowpayments':'N','zarinpal':'Z','nextpay':'P','wallet':'W','manual_usdt':'b','manual_trx':'t'}
    keydoc=json.loads(sql("SELECT value FROM setting WHERE type='PAYMENT_KEYS'"))
    keydoc.update(manualTrxWallet='T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb',manualTrxRateToman='1000',
        manualUsdtWalletTRC20='T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb',manualUsdtWalletERC20='0x'+'b'*40)
    sql("UPDATE setting SET value=CONVERT(UNHEX('"+json.dumps(keydoc).encode().hex()+"') USING utf8mb4) WHERE type='PAYMENT_KEYS'")
    def all_buttons(pid,h,r):
        assert 'mcm_'+h in callbacks(r),r
        crypto=run('manual_checkout',callback='mcm_'+h,message_id=mid(pid))
        return buttons(r)+buttons(crypto)
    def ordinary(bs,h):
        c={b.get('callback_data') for b in bs}
        assert {'pm_b_'+h,'pm_g_'+h,'pw_'+h,'mc_b_'+h,'mc_c_'+h,'mc_e_'+h,'mc_t_'+h}<=c,bs
        for query in ('nowpayment','zarinpal','nextpay'):
            assert any('?'+query+'&hash_id='+h in b.get('url','') for b in bs),(query,bs)
        assert not any(str(x).startswith('pv_') for x in c),bs
    def required(bs,h,tags):
        c={b.get('callback_data') for b in bs}
        assert {'pv_'+tag+'_'+h for tag in tags}<=c,(tags,bs)
    sql("UPDATE users SET phone=NULL,phone_verification_source=NULL,phone_verified_at=NULL WHERE userid=2001")
    settings({m:policy('off') for m in all_methods})
    pid,h,r=draft()
    ordinary(all_buttons(pid,h,r),h)
    before=admission();balance=sql("SELECT wallet FROM users WHERE userid=2001")
    for mode in ('mobile','iran_mobile'):
        settings({m:policy(mode) for m in all_methods})
        pid,h,r=draft()
        bs=all_buttons(pid,h,r);required(bs,h,all_methods.values())
        assert not any('url' in b for b in bs if 'pay/checkout.php' in b.get('url','')),bs
        for method,tag in all_methods.items():
            if tag in ('b','t'):
                r=run('manual_checkout',callback='mcm_'+h,message_id=mid(pid))
                assert 'pv_'+tag+'_'+h in callbacks(r),r
            open_step(pid,h,tag)
            r=run('phone',text='+989123456789')
            assert r['user']['step']=='phoneCheckout' and identity()=='||',r
            r=run('phone',text=message('phone_assurance.back_methods'))
            assert r['user']['step']=='none' and 'pv_B_'+h in callbacks(r),r
            if method=='wallet':
                assert run('wallet',hash=h,expect_denied=True)['events'][0]==['denied','checkout_phone_required']
            elif method in ('nowpayments','zarinpal','nextpay'):
                assert run('phone_hosted_denied',pay=pid,hash=h,method=method)['events']==[['denied','checkout_phone_required']]
            else:
                network={'manual_usdt':'BEP20','manual_trx':'TRON'}.get(method)
                assert run('discount_issue_fixture',pay=pid,hash=h,method=method,network=network)['events'][0]==['denied','checkout_phone_required']
            assert admission()==before and sql("SELECT wallet FROM users WHERE userid=2001")==balance
    # A stored number with no provenance is not grandfathered.
    sql("UPDATE users SET phone='+989123456789' WHERE userid=2001")
    pid,h,r=draft();required(all_buttons(pid,h,r),h,all_methods.values())
    assert admission()==before and sql("SELECT wallet FROM users WHERE userid=2001")==balance
    def reset_identity():
        sql("UPDATE users SET phone=NULL,phone_verification_source=NULL,phone_verified_at=NULL WHERE userid=2001")
    def balance_now():
        return int(sql("SELECT wallet FROM users WHERE userid=2001"))
    def counts():
        return tuple(map(int,admission()))
    def quote(pid):
        return sql(f"SELECT id,user_id,hash_id,type,price,server_id,plan_id,volume,day,checkout_draft_context FROM pays WHERE id={pid}")
    def still_unadmitted(pid):
        assert sql(f"SELECT state,COALESCE(payid,''),checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='pending\t\t1'
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
    coordinates=[
        ('bank_transfer','B',None),('gift_card','G',None),
        ('nowpayments','N',None),('zarinpal','Z',None),('nextpay','P',None),
        ('wallet','W',None),('manual_usdt','b','BEP20'),('manual_usdt','c','TRC20'),
        ('manual_usdt','e','ERC20'),('manual_trx','t','TRON'),
    ]
    hosted_queries={'nowpayments':'nowpayment','zarinpal':'zarinpal','nextpay':'nextpay'}
    def normal_action(method,tag,h):
        if method in hosted_queries:
            return ('url','https://fixture.invalid/pay/checkout.php?'+hosted_queries[method]+'&hash_id='+h)
        prefix={'bank_transfer':'pm_b_','gift_card':'pm_g_','wallet':'pw_'}.get(method,'mc_'+tag+'_')
        return ('callback_data',prefix+h)
    def selected_action(r,method,tag,h):
        # Only the last actually emitted inline card represents the
        # continuation; an earlier cleanup message is not a payment action.
        keys=next(json.loads(e[2])['inline_keyboard'] for e in reversed(r['events'])
            if e[0] in ('send','edit') and e[2] and 'inline_keyboard' in json.loads(e[2]))
        key,value=normal_action(method,tag,h)
        assert len(keys)==2 and len(keys[0])==len(keys[1])==1,keys
        assert keys[0][0].get(key)==value and keys[1][0].get('callback_data')=='pv_back_'+h,(method,tag,keys)
        return value
    def admit_positive(pid,h,method,tag,network,action=None):
        # Reuse the actual manual callback route, hosted public controller
        # with recording merchant replies, and the exact Wallet admission/
        # funding owner (do not invoke Native service dispatch).
        original=quote(pid);price=int(sql(f"SELECT price FROM pays WHERE id={pid}"))
        old=counts();money=balance_now()
        expected=normal_action(method,tag,h)[1]
        if action is not None: assert action==expected
        if method=='wallet':
            r=run('wallet',hash=h)['events'][0]
            assert r[0]=='wallet' and r[1]['status']=='funded',r
            op=r[1]['operation']
            assert counts()==(old[0],old[1]+1,old[2]+1) and balance_now()==money-price
            assert sql(f"SELECT p.state,o.stage,w.delta_toman,w.userid,w.balance_before,w.balance_after FROM pays p JOIN service_operations o ON o.id=p.checkout_operation_id JOIN wallet_entries w ON w.id=o.debit_entry_id WHERE p.id={pid} AND o.id={op}")==f'paid_with_wallet\tfunded\t{-price}\t2001\t{money}\t{money-price}'
        else:
            if method in hosted_queries:
                r=run('browser_issue',pay=pid,hash=h,hosted_method=method)
                assert r['http']==302,r
                merchant=[e for e in r['events'] if e[0]=='merchant']
                if method=='zarinpal':
                    assert merchant==[['merchant',price]],r
                elif method=='nextpay':
                    assert merchant==[['merchant',method,price,pid,'IRT','https://fixture.invalid/pay/back.php?nextpay&hash_id='+h]],r
                else:
                    assert merchant==[['merchant',method,round(price/1000,2),'usd',h,'https://fixture.invalid/pay/back.php?nowpayment&hash_id='+h]],r
            else:
                r=run('manual_checkout',callback=expected,message_id=mid(pid))
            assert counts()==(old[0]+1,old[1]+1,old[2]) and balance_now()==money,(method,tag,r)
            facts=sql(f"SELECT a.provider,p.hash_id,p.price,COALESCE(a.settlement_currency,''),a.stage,a.service_operation_id,COALESCE(a.provider_reference,''),a.quote_currency,a.quote_amount FROM payment_attempts a JOIN pays p ON p.id=a.pay_row_id WHERE a.pay_row_id={pid}").split('\t')
            assert facts[:5]==[method,h,str(price),network or '','pending'],(method,tag,facts,r)
            op=int(facts[5]);assert op>0
            if method in hosted_queries:
                assert facts[6]=='fixture-browser-'+str(pid),facts
                assert sql(f"SELECT payid FROM pays WHERE id={pid}")==facts[6]
                assert facts[7]==('usd' if method=='nowpayments' else 'toman')
                assert float(facts[8])==(round(price/1000,2) if method=='nowpayments' else price)
            elif network:
                intent=json.loads(sql(f"SELECT checkout_url FROM payment_attempts WHERE pay_row_id={pid}"))
                field='manualTrxWallet' if method=='manual_trx' else 'manualUsdtWallet'+network
                assert intent['method']==method and intent['network']==network and intent['wallet']==keydoc[field],intent
                assert facts[7]==('TRX' if method=='manual_trx' else 'USDT')
                assert float(facts[8])==price/1000
            elif method=='gift_card':
                assert facts[7]=='toman' and float(facts[8])==price
            else:
                assert facts[7]=='toman' and price+100<=float(facts[8])<=price+999
            assert sql(f"SELECT stage,debit_entry_id IS NULL,reserved_count FROM service_operations WHERE id={op}")=='awaiting_funds\t1\t0'
        assert quote(pid)==original
        assert sql(f"SELECT o.command_kind,CAST(o.command_ref AS CHAR),o.userid,o.price_toman,o.kind FROM service_operations o JOIN pays p ON p.checkout_operation_id=o.id WHERE p.id={pid} AND o.id={op}")==f'checkout\t{pid}\t2001\t{price}\tBUY'
    # Every configured presentation coordinate (including all three USDT
    # networks) must preserve the exact action after a valid own Contact.
    # Explicit subsequent entry is the first point that may admit money/
    # service. Both protected modes use the real locked admission owners.
    for mode,number,normalized in [('mobile','+12025550123','+12025550123'),('iran_mobile','+989123456789','+989123456789')]:
        settings({m:policy(mode) for m in all_methods})
        for method,tag,network in coordinates:
            reset_identity()
            pid,h,r=draft()
            if network:
                r=run('manual_checkout',callback='mcm_'+h,message_id=mid(pid))
            assert 'pv_'+tag+'_'+h in callbacks(r),(mode,method,tag,r)
            original=quote(pid);old=counts();money=balance_now()
            open_step(pid,h,tag)
            assert counts()==old and balance_now()==money and quote(pid)==original
            r=contact(number)
            assert r['user']['step']=='none' and identity().startswith(normalized+'|telegram_contact|'),r
            action=selected_action(r,method,tag,h)
            still_unadmitted(pid)
            assert quote(pid)==original and counts()==old and balance_now()==money,(mode,method,tag,r)
            admit_positive(pid,h,method,tag,network,action)
        pid,h,r=draft();ordinary(all_buttons(pid,h,r),h)
    cases.append('phone_all_eight_methods_three_modes_real_admission_and_provenance')
    # Condition and numeric exemptions are independent, per method, and
    # are decided against CURRENT history/scope at first admission. These
    # explicit historic/order rows are synthetic facts in the fixture DB.
    reset_identity()
    sql("INSERT INTO pays(hash_id,user_id,type,plan_id,server_id,price,request_date,state) VALUES ('phone-history-known',2001,'BUY_SUB',7,2,100,UNIX_TIMESTAMP()-60,'paid')")
    sql("INSERT INTO orders_list(userid,token,transid,fileid,server_id,remark,expire_date,link,amount,status,date) VALUES(2001,'fixture','fixture',7,2,'phone-history-order',UNIX_TIMESTAMP()+86400,'',100,1,'fixture')")
    history=dict(kind='history',metric='buy',operator='at_least',count=1,days=30)
    scope=dict(kind='subscription',status='valid',scope={'servers':[2],'plans':[7],'categories':[1]})
    nested=dict(kind='all',conditions=[history,scope,{'kind':'any','conditions':[{'kind':'users','ids':[2002]},{'kind':'users','ids':[2001]}]}])
    policies={m:policy() for m in all_methods}
    policies['bank_transfer']=policy(condition=nested)
    policies['gift_card']=policy(ids=[2001],condition={'kind':'users','ids':[2002]})
    policies['wallet']=policy(condition={'kind':'users','ids':[2002]})
    def deny(pid,h,method,error):
        old=counts();money=balance_now()
        if method=='wallet':
            r=run('wallet',hash=h,expect_denied=True)
        elif method in hosted_queries:
            r=run('phone_hosted_denied',pay=pid,hash=h,method=method)
        else:
            r=run('discount_issue_fixture',pay=pid,hash=h,method=method)
        assert r['events'][0]==['denied',error],r
        still_unadmitted(pid)
        assert counts()==old and balance_now()==money
    settings(policies,gatewayAudience={'gift_card':'off'},gatewayRuleExemptUsers={'wallet':[2001]})
    pid,h,r=draft()
    assert 'pm_b_'+h in callbacks(r) and 'pv_W_'+h in callbacks(r) and not any(c.endswith(h) and c.startswith(('pm_g_','pv_G_')) for c in callbacks(r)),r
    deny(pid,h,'gift_card','checkout_method_unavailable')
    deny(pid,h,'wallet','checkout_phone_required')
    settings(policies)
    pid,h,r=draft()
    assert 'pm_b_'+h in callbacks(r) and 'pm_g_'+h in callbacks(r) and 'pv_W_'+h in callbacks(r) and 'pv_Z_'+h in callbacks(r),r
    deny(pid,h,'zarinpal','checkout_phone_required')
    admit_positive(pid,h,'bank_transfer','B',None)
    pid,h,r=draft();admit_positive(pid,h,'gift_card','G',None)
    # The selector had admitted the condition, but a current scope change
    # at actual first admission must require verification again.
    pid,h,r=draft()
    assert 'pm_b_'+h in callbacks(r),r
    sql("UPDATE orders_list SET status=0 WHERE remark='phone-history-order'")
    deny(pid,h,'bank_transfer','checkout_phone_required')
    sql("UPDATE orders_list SET status=1 WHERE remark='phone-history-order'")
    # A completed historical fact with unknown date makes a windowed
    # condition unknown, not true or false-by-guess. It cannot grant a
    # phone exemption; the independent explicit ID exemption still works.
    sql("INSERT INTO pays(hash_id,user_id,type,plan_id,server_id,price,request_date,state) VALUES ('phone-history-unknown',2001,'BUY_SUB',7,2,100,0,'paid')")
    settings(dict(policies,gift_card=policy(ids=[2001],condition=nested)))
    pid,h,r=draft()
    assert 'pv_B_'+h in callbacks(r) and 'pm_g_'+h in callbacks(r),r
    deny(pid,h,'bank_transfer','checkout_phone_required')
    admit_positive(pid,h,'gift_card','G',None)
    settings(policies,giftCardState='off')
    pid,h,r=draft()
    assert not any(c.endswith(h) and c.startswith(('pm_g_','pv_G_')) for c in callbacks(r)),r
    deny(pid,h,'gift_card','checkout_method_unavailable')
    cases.append('phone_condition_numeric_exemptions_independent_and_eligibility_first')
    # The shared selector must also preserve distinct service quotes, not
    # merely the standard-buy and wallet-top-up drafts.
    import test_post_v9_pasarguard_client as pg
    settings({'bank_transfer':policy(),'wallet':policy()})
    # The existing synthetic panel is needed only for add-on eligibility.
    # All payment and Contact requests remain offline recording doubles.
    with pg.panel() as (panel,url):
        panel.user.update(id=12345,username='fixture-linked',created_at='2026-01-01T00:00:00Z',
            note='achbot:v1:'+'b'*32,group_ids=[1])
        panel.allowed_group_ids=[1];panel.available_group_ids=[1]
        sql(f"UPDATE server_config SET panel_url='{url}',password='fixture-private-key' WHERE id=2")
        native=dict(fixture_native_loopback=url)
        oid=run('seed_order',**native)['events'][0][1]
        sql("INSERT INTO increase_day(volume,price) VALUES (7,100); INSERT INTO increase_plan(volume,price) VALUES (5,100)")
        day=sql("SELECT id FROM increase_day WHERE volume=7 AND server_id IS NULL")
        volume=sql("SELECT id FROM increase_plan WHERE volume=5 AND server_id IS NULL")
        before=admission();balance=sql("SELECT wallet FROM users WHERE userid=2001")
        for route,callback in [('renew',f'renewAccount{oid}'),('extensions',f'selectPlanDayIncrease{oid}_{day}'),('extensions',f'increaseVolumePlan{oid}_{volume}'),('catalogue',None)]:
            sql("UPDATE users SET phone=NULL,phone_verification_source=NULL,phone_verified_at=NULL WHERE userid=2001")
            if route=='catalogue':
                sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_none' WHERE userid=2001")
                r=run(route,text='phonefixture12345',**native)
            else:
                r=run(route,callback=callback,fixture_native_http_enabled=route=='extensions',**native)
            pid,h=sql("SELECT id,hash_id FROM pays WHERE user_id=2001 ORDER BY id DESC LIMIT 1").split('\t');pid=int(pid)
            quote=f"SELECT hash_id,type,price,COALESCE(order_id,0),volume,day,COALESCE(checkout_operation_id,0) FROM pays WHERE id={pid}"
            original=sql(quote)
            assert 'pv_B_'+h in callbacks(r),(route,callback,r)
            open_step(pid,h,'B',**native)
            r=contact(**native)
            assert 'pm_b_'+h in callbacks(r) and r['user']['step']=='none',(route,callback,r)
            assert sql(quote)==original and admission()==before and sql("SELECT wallet FROM users WHERE userid=2001")==balance
        assert panel.trace and all(request[0]=='GET' for request in panel.trace) and panel.write_count==0,panel.trace
    cases.append('phone_distinct_service_route_exact_quote_resume_without_effect')
    return cases
