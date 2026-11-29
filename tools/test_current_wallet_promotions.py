#!/usr/bin/env python3
"""Actual wallet promotion routes and financial settlement, isolated MariaDB."""
import argparse, hashlib, json, subprocess, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from test_customer_release_parity import seed, ROOT, DB, DRIVER, owned

def exercise():
    with owned.owned_database(ROOT/'database/current-schema.sql') as (w, env):
        def sql(q):
            return owned.sql_command(w,env,q,DB).strip()
        seed(sql)
        driver=w/'wallet-promotion.php';driver.write_text(DRIVER)
        seq=100000
        cases=[]
        def run(op,**kw):
            nonlocal seq
            seq+=1
            spec=dict(op=op,update_id=seq,message_id=seq,sent_id=seq+1,fixture_mt_seed=seq)
            spec.update(kw)
            cmd=['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(spec)]
            p=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=20)
            if p.returncode or any(not (line.startswith("[AChBot] ") and json.loads(line[9:]).get("level")=="info") for line in p.stderr.splitlines()):
                raise RuntimeError(f'{op}: {p.returncode} {p.stderr[-2500:]} {p.stdout[-1000:]}')
            return json.loads(p.stdout)
        def rule(mode,code,amount,typ='amount',quota=1,limit=1,priority=0):
            sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,is_active,starts_at,priority) VALUES ('{code}','{mode}','{code}','{{}}','{typ}',{amount},0,{quota},{limit},1,0,{priority})")
            return int(sql("SELECT MAX(id) FROM discounts"))
        def balance(uid=2001):return int(sql(f'SELECT wallet FROM users WHERE userid={uid}'))
        def gift(code,uid=2001):
            run('wallet_gift',actor=uid,callback='walletGift')
            return run('wallet_gift',actor=uid,text=code)
        g=rule('gift','WALLET50',50000)
        a=balance()
        r=gift('WALLET50')
        assert balance()==a+50000,r
        assert sql(f"SELECT state FROM discount_redemptions WHERE discount_id={g}")=='consumed'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={g}")=='0'
        assert sql("SELECT COUNT(*) FROM pays")=='0'
        assert sql("SELECT COUNT(*) FROM service_operations")=='0'
        assert sql("SELECT COUNT(*) FROM wallet_entries WHERE source_kind='wallet_gift'")=='1'
        assert sql("SELECT COUNT(*) FROM payment_followup_intents WHERE wallet_entry_id IS NOT NULL AND role='customer'")=='1'
        gift('WALLET50');gift('WALLET50',2002)
        assert balance()==a+50000 and balance(2002)==1000000
        cases.append('direct gift, no fictitious payment/service, replay allowance and outbox')
        t=rule('topup','topup:fixture',20,'percent',3,2)
        def draft(uid=2001):
            sql(f"UPDATE users SET step='achbotWalletTopup:amount:100000:81:{int(time.time())}' WHERE userid={uid}")
            r=run('topup',actor=uid,message_id=81)
            assert ['topup','created'] in r['events'],r
            pid,h=sql(f'SELECT id,hash_id FROM pays WHERE user_id={uid} ORDER BY id DESC LIMIT 1').split('\t')
            return int(pid),h,r
        pid,h,r=draft()
        assert '120,000' in str(r),r
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={t}")=='0'
        r=run('discount_issue_fixture',pay=pid,hash=h,mode='topup')
        assert r['events'][0]==['issue','issued'],r
        assert sql(f"SELECT state FROM discount_redemptions WHERE wallet_pay_id={pid}")=='held'
        r=run('discount_evidence_fixture',pay=pid,mode='topup')
        assert r['events'][0]==['admit',True],r
        a=balance()
        r=run('settle_fixture',pay=pid)
        assert balance()==a+120000,r
        assert sql(f"SELECT state FROM discount_redemptions WHERE wallet_pay_id={pid}")=='consumed'
        r=run('settle_fixture',pay=pid)
        assert balance()==a+120000 and r['events'][0][1]['credit']['replayed'],r
        assert sql("SELECT COUNT(*) FROM wallet_entries WHERE source_kind='wallet_topup_bonus'")=='1'
        cases.append('top-up preview, exact admission, original receipt, principal+bonus and replay')
        def report(id):
            return run('promotion_report',rule=id)['events'][0][1]
        rep=report(g)
        assert (rep['bonus'],rep['principal'],rep['unique'],rep['unknown'])==(50000,0,1,0),rep
        rep=report(t)
        assert (rep['bonus'],rep['principal'],rep['paid_count'],rep['unknown'])==(20000,100000,1,0),rep
        cases.append('separate paid and promotional reporting')
        def reversal(pid,reference,amount,uid=2001,**extra):
            proof=dict(pay=pid,actor=uid,reference=reference,amount=amount,
                       sha256=hashlib.sha256(f'fixture:{pid}:{reference}:{amount}'.encode()).hexdigest(),**extra)
            preview=run('wallet_reversal_preview_fixture',**proof)['events'][0]
            return proof,preview
        def apply(proof,preview,**override):
            args={**proof,'token':preview['token'],'debt':preview['debt_required'],**override}
            return run('wallet_reversal_apply_fixture',**args)['events'][0]
        initial=balance()
        for ref,amount,expected in [('part-a',3,0),('part-b',3,1),('part-c',99994,19999)]:
            proof,(kind,plan)=reversal(pid,ref,amount)
            assert kind=='reversal' and plan['bonus_debit']==expected and not plan['debt_required'],plan
            assert apply(proof,plan)[1]['status']=='applied'
            assert apply(proof,plan)[1]['status']=='already_applied'
            assert run('wallet_reversal_preview_fixture',**{**proof,'reference':ref+'-alias'})['events'][0]==['denied','wallet_reversal_evidence_conflict']
        assert balance()==initial-120000
        assert reversal(pid,'excess',1)[1]==['denied','wallet_reversal_exceeds_principal']
        rep=report(t)
        assert (rep['principal'],rep['bonus'],rep['reversed_principal'],rep['reversed_bonus'],rep['withheld_bonus'])==(100000,20000,100000,20000,0),rep
        assert run('settle_fixture',pay=pid)['events'][0][1]['credit']['replayed'] and balance()==initial-120000
        cases.append('partial cumulative-floor reversal, exact replay, artifact alias and original settlement replay')
        proof,denied=reversal(pid,'unauthorized',1,operator=2002)
        assert denied==['denied','wallet_reversal_actor_denied'],denied

        # Stale terms require a new quote, not an invoice for a different bonus.
        pid,h,_=draft()
        sql(f"UPDATE discounts SET amount=30 WHERE id={t}")
        r=run('discount_issue_fixture',pay=pid,hash=h,mode='topup')
        assert r['events'][0]==['denied','discount_wallet_topup_quote_changed'],r
        assert sql(f'SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}')=='0'
        assert sql(f'SELECT COUNT(*) FROM discount_redemptions WHERE wallet_pay_id={pid}')=='0'
        pid,h,r=draft()
        assert '130,000' in str(r),r
        assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
        sql(f"UPDATE discounts SET amount=40,is_active=0 WHERE id={t}")
        assert run('discount_evidence_fixture',pay=pid,mode='topup')['events'][0]==['admit',True]
        a=balance()
        run('settle_fixture',pay=pid)
        assert balance()==a+130000
        cases.append('stale quote denial and admitted policy immutability')
        t2=rule('topup','topup:late',30000,quota=5,limit=-1)
        pid,h,_=draft()
        assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
        deadline=int(sql(f'SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={pid}'))
        assert run('discount_expire_fixture',pay=pid,clock=deadline+100)['events'][0]==['expire',True]
        assert sql(f"SELECT state FROM discount_redemptions WHERE wallet_pay_id={pid}")=='released'
        assert run('discount_evidence_fixture',pay=pid,mode='topup')['events'][0]==['admit',True]
        a=balance()
        run('settle_fixture',pay=pid)
        assert balance()==a+100000
        assert sql(f"SELECT expire_count FROM discounts WHERE id={t2}")=='5'
        cases.append('expired invoice releases allowance, late verified principal only')
        # New fixture owner starts near the real signed INT balance limit.
        sql("INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES (2003,'Overflow','fixture','0',2147373647,'1700000000',0,0,'{}','sent')")
        pid,h,_=draft(2003)
        assert run('discount_issue_fixture',actor=2003,pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
        assert run('discount_evidence_fixture',actor=2003,pay=pid,mode='topup')['events'][0]==['admit',True]
        run('settle_fixture',actor=2003,pay=pid)
        assert balance(2003)==2147473647
        assert sql(f"SELECT state FROM discount_redemptions WHERE wallet_pay_id={pid}")=='held'
        assert report(t2)['pending']==30000
        assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',0]]
        run('wallet_transfer',actor=2003,callback='transferMyWallet')
        run('wallet_transfer',actor=2003,text='2002')
        run('wallet_transfer',actor=2003,text='50000')
        assert balance(2003)==2147423647
        assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',1]]
        assert balance(2003)==2147453647
        assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',0]]
        assert report(t2)['pending']==0 and report(t2)['bonus']==30000
        cases.append('principal survives overflow, fungible transfer, exact pending recovery')
        sql("INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES (2004,'Pending','fixture','0',2147373647,'1700000000',0,0,'{}','sent')")
        pid,h,_=draft(2004)
        assert run('discount_issue_fixture',actor=2004,pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
        assert run('discount_evidence_fixture',actor=2004,pay=pid,mode='topup')['events'][0]==['admit',True]
        run('settle_fixture',actor=2004,pay=pid)
        assert sql(f"SELECT state FROM discount_redemptions WHERE wallet_pay_id={pid}")=='held'
        proof,(kind,plan)=reversal(pid,'pending-part',50000,uid=2004)
        assert kind=='reversal' and plan['bonus_withheld']==15000 and plan['bonus_debit']==0,plan
        assert apply(proof,plan)[1]['status']=='applied'
        assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',1]]
        assert sql(f"SELECT w.delta_toman FROM discount_redemptions r JOIN wallet_entries w ON w.id=r.wallet_entry_id WHERE r.wallet_pay_id={pid}")=='15000'
        proof,(kind,plan)=reversal(pid,'pending-rest',50000,uid=2004)
        assert plan['bonus_debit']==15000 and plan['bonus_withheld']==0,plan
        assert apply(proof,plan)[1]['status']=='applied'
        assert balance(2004)==2147373647
        cases.append('pending bonus withheld proportionally, remaining award recovered then corrected')
        # Signed debt needs an exact separately confirmed plan; stale balance
        # and ordinary debit confirmation cannot create or deepen debt.
        sql("INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES (2005,'Debt','fixture','0',0,'1700000000',0,0,'{}','sent')")
        pid,h,_=draft(2005)
        assert run('discount_issue_fixture',actor=2005,pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
        assert run('discount_evidence_fixture',actor=2005,pay=pid,mode='topup')['events'][0]==['admit',True]
        run('settle_fixture',actor=2005,pay=pid)
        run('wallet_transfer',actor=2005,callback='transferMyWallet')
        run('wallet_transfer',actor=2005,text='2002')
        run('wallet_transfer',actor=2005,text='130000')
        assert balance(2005)==0
        proof,(kind,plan)=reversal(pid,'debt-full',100000,uid=2005)
        assert kind=='reversal' and plan['debt_required'] and plan['after']==-130000,plan
        assert apply(proof,plan,debt=False)==['denied','wallet_reversal_confirmation_changed']
        assert balance(2005)==0
        assert apply(proof,plan)[1]['balance']==-130000
        assert balance(2005)==-130000
        assert apply(proof,plan)[1]['status']=='already_applied'
        cases.append('explicit signed-debt confirmation for original payer only')
        # A fully reversed, not-yet-awarded claim releases its allowance,
        # and an intervening wallet movement invalidates the old preview.
        sql("INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES (2006,'PendingFull','fixture','0',2147373647,'1700000000',0,0,'{}','sent')")
        pid,h,_=draft(2006)
        assert run('discount_issue_fixture',actor=2006,pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
        assert run('discount_evidence_fixture',actor=2006,pay=pid,mode='topup')['events'][0]==['admit',True]
        run('settle_fixture',actor=2006,pay=pid)
        assert sql(f"SELECT state FROM discount_redemptions WHERE wallet_pay_id={pid}")=='held'
        proof,(kind,plan)=reversal(pid,'pending-full',100000,uid=2006)
        assert kind=='reversal' and plan['release'] and plan['bonus_withheld']==30000,plan
        run('wallet_transfer',actor=2006,callback='transferMyWallet')
        run('wallet_transfer',actor=2006,text='2002')
        run('wallet_transfer',actor=2006,text='1000')
        before=balance(2006);remaining=sql(f"SELECT expire_count FROM discounts WHERE id={t2}")
        assert apply(proof,plan)==['denied','wallet_reversal_confirmation_changed']
        assert balance(2006)==before and sql(f'SELECT COUNT(*) FROM wallet_payment_reversals WHERE pay_row_id={pid}')=='0'
        proof,(kind,plan)=reversal(pid,'pending-full',100000,uid=2006)
        assert kind=='reversal' and apply(proof,plan)[1]['status']=='applied'
        assert balance(2006)==before-100000
        assert sql(f"SELECT CONCAT(state,':',terminal_reason) FROM discount_redemptions WHERE wallet_pay_id={pid}")=='released:principal_reversed'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={t2}")==remaining
        assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',0]]
        cases.append('full unawarded reversal releases capacity, stale balance confirmation denied')

        # A deliberate fixture-only corruption must not appear as valid net
        # proceeds or authorize another adjustment; restoring it restores facts.
        rid=int(sql("SELECT id FROM wallet_payment_reversals WHERE evidence_ref='part-a'"))
        original=int(sql(f'SELECT actor_userid FROM wallet_payment_reversals WHERE id={rid}'))
        payid=int(sql(f'SELECT pay_row_id FROM wallet_payment_reversals WHERE id={rid}'))
        old=report(t)
        sql(f"UPDATE wallet_payment_reversals SET actor_userid=9002 WHERE id={rid}")
        assert report(t)['unknown']==old['unknown']+1
        proof,out=reversal(payid,'bad-prior',1,expected_conflict='wallet_reversal_prior_evidence_conflict')
        assert out==['conflict','wallet_reversal_prior_evidence_conflict'],out
        sql(f"UPDATE wallet_payment_reversals SET actor_userid={original} WHERE id={rid}")
        assert report(t)==old
        cases.append('contradictory prior reversal evidence excluded and mutation denied')


        # Every registered manual method uses the original admitted nominal
        # amount, not the displayed bank suffix or converted asset.
        sql(f"UPDATE discounts SET is_active=0 WHERE id={t2}")
        manual=rule('topup','topup:manual-all',10,'percent',-1,-1)
        sql("UPDATE setting SET value=JSON_SET(value,'$.manualTrxWallet','TJRabPrwbZy45sbavfcjinPJC18kjpRTv8','$.manualTrxRateToman',1000) WHERE type='PAYMENT_KEYS'")
        for method,network in [('gift_card',None),('manual_usdt','BEP20'),('manual_trx','TRON')]:
            pid,h,_=draft()
            r=run('discount_issue_fixture',pay=pid,hash=h,mode='topup',method=method,network=network)
            assert r['events'][0]==['issue','issued'],(method,r)
            assert sql(f"SELECT state FROM discount_redemptions WHERE wallet_pay_id={pid}")=='held'
            assert run('discount_evidence_fixture',pay=pid,mode='topup',method=method)['events'][0]==['admit',True]
            a=balance()
            assert run('settle_fixture',pay=pid)['events'][0][1]['funding']=='wallet_only'
            assert balance()==a+110000
            assert run('settle_fixture',pay=pid)['events'][0][1]['credit']['replayed'] and balance()==a+110000
            assert sql(f"SELECT CONCAT(r.state,':',w.delta_toman) FROM discount_redemptions r JOIN wallet_entries w ON w.id=r.wallet_entry_id WHERE r.wallet_pay_id={pid}")=='consumed:10000'
        sql(f"UPDATE discounts SET is_active=0 WHERE id={manual}")
        cases.append('all registered manual methods preserve nominal reward and original replay')
        # Unknown prompt delivery cannot arm a typed gift redemption.
        g2=rule('gift','NEXTGIFT',1500,quota=1,limit=-1)
        run('wallet_gift',callback='walletGift',edit_result={})
        a=balance()
        run('wallet_gift',text='NEXTGIFT')
        assert balance()==a
        cases.append('unknown prompt does not arm redemption')
        # Two genuine private input sessions compete for the same last allowance.
        run('wallet_gift',actor=2001,callback='walletGift')
        run('wallet_gift',actor=2002,callback='walletGift')
        a,b=balance(),balance(2002)
        seq+=2
        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks=[pool.submit(run,'wallet_gift',actor=uid,text='NEXTGIFT',update_id=seq+idx+10,message_id=seq+idx+10) for idx,uid in enumerate((2001,2002))]
            results=[f.result() for f in tasks]
        assert (balance()-a)+(balance(2002)-b)==1500,results
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={g2} AND state='consumed'")=='1'
        cases.append('concurrent final gift allowance')
        # Exercise the existing durable editor, not a second admin writer.
        def buttons(r):
            return [b['callback_data'] for e in r['events'] if e[0] in ('send','edit') and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        def admin(**kw):return run('promotion_admin',actor=9001,**kw)
        def click(r,tail):
            cb=next((b for b in buttons(r) if b.endswith('_'+tail)),None)
            assert cb,(tail,r)
            return admin(callback=cb)
        def field(r,section,name,value,choice=None):
            if any(b.endswith('_home') for b in buttons(r)):r=click(r,'home')
            r=click(r,'section_'+section);r=click(r,'field_'+name)
            if choice:r=click(r,'choose_'+choice)
            return click(admin(text=value),'home')
        r=admin(callback='promoHome')
        assert {'promoList_gift_0','promoList_topup_0'}<=set(buttons(r))
        r=admin(callback='promoEdit_gift_0')
        r=field(r,'identity','code','ADMIN_GIFT')
        r=field(r,'identity','title','Wallet Gift')
        r=field(r,'benefit','money','2500','fixed')
        r=click(r,'save')
        cb=next(b for b in buttons(r) if b.startswith('promoResume_'))
        r=admin(callback=cb);r=click(r,'preview')
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoA_')))
        gid=int(sql("SELECT id FROM discounts WHERE hash_id='ADMIN_GIFT'"))
        assert sql(f'SELECT CONCAT(rule_mode,":",amount,":",can_use,":",is_active) FROM discounts WHERE id={gid}')=='gift:2500:1:1',r
        a=balance()
        gift('ADMIN_GIFT')
        assert balance()==a+2500
        r=admin(callback='promoView_gift_'+str(gid))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_pause_')))
        assert sql(f'SELECT is_active FROM discounts WHERE id={gid}')=='0'
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_enable_')))
        assert sql(f'SELECT is_active FROM discounts WHERE id={gid}')=='1'
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_gift_end_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_end_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_gift_archive_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_archive_')))
        assert sql(f'SELECT archived_at IS NOT NULL FROM discounts WHERE id={gid}')=='1'
        assert report(gid)['bonus']==2500
        cases.append('gift guided draft, save/resume, preview, activate, pause, resume, end, archive')
        r=admin(callback='promoEdit_topup_0')
        r=field(r,'identity','title','Wallet Topup')
        r=field(r,'benefit','money','25','percent')
        r=click(r,'preview')
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoA_')))
        tid=int(sql("SELECT id FROM discounts WHERE title='Wallet Topup'"))
        assert sql(f'SELECT CONCAT(rule_mode,":",type,":",amount,":",is_active) FROM discounts WHERE id={tid}')=='topup:percent:25:1',r
        cases.append('top-up guided preview and activation')
        return cases
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run-disposable',action='store_true',required=True);p.add_argument('--report',type=Path);args=p.parse_args()
    cases=exercise()
    result={'complete':True,'status':'PASS','cases':len(cases),'scenarios':cases,'external_requests':0}
    if args.report:args.report.write_text(json.dumps(result))
    print(json.dumps(result))
