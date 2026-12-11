#!/usr/bin/env python3
"""Actual wallet promotion routes and financial settlement, isolated MariaDB."""
from catalog_fixture import message as catalog_message
from rich_presentation_fixture import visible_body
import argparse, json, subprocess, time
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from customer_route_fixture import seed, ROOT, DB, DRIVER, owned, write_route_driver

def exercise():
    with owned.owned_database(databases=(DB,)) as (w, env):
        def sql(q):
            return owned.sql_command(w,env,q,DB).strip()
        seed(sql)
        driver=w/'wallet-promotion.php';write_route_driver(driver, DRIVER)
        seq=100000
        cases=[]
        def run(op,expected_dispatch=None,**kw):
            nonlocal seq
            seq+=1
            spec=dict(op=op,update_id=seq,message_id=seq,sent_id=seq+1,fixture_mt_seed=seq)
            spec.update(kw)
            cmd=['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(spec)]
            p=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=20)
            diagnostics=[]
            for line in p.stderr.splitlines():
                if not line.startswith('[AChBot] '):
                    raise RuntimeError(f'{op}: unexpected diagnostic {line}')
                event=json.loads(line[9:])
                if event.get('level')!='info':
                    assert op=='dispatch_fixture' and expected_dispatch is not None and event.get('event')=='achbot.delivery.followup_result' and event.get('followup_id')==spec['intent'] and (event.get('state'),event.get('result'),event.get('telegram_error_code'))==expected_dispatch,event
                    diagnostics.append(event)
            if p.returncode:
                raise RuntimeError(f'{op}: {p.returncode} {p.stderr[-2500:]} {p.stdout[-1000:]}')
            assert len(diagnostics)==(1 if expected_dispatch else 0),(op,diagnostics)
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
        def current_message(pid):
            return int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))
        def body(r):
            return '\n'.join(visible_body(e[1]) for e in r['events'] if e[0] in ('edit','send'))
        def status(pid,h,uid=2001):
            return body(run('payment_status',actor=uid,callback='ps_'+h,message_id=current_message(pid)))
        def customer_credit(pid):
            return int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit' AND role='customer' AND kind='send'"))
        def age_notice(iid):
            sql(f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY,dispatched_at=dispatched_at-INTERVAL 100 DAY,acknowledged_at=acknowledged_at-INTERVAL 100 DAY WHERE id={iid}; UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 100 DAY,finished_at=finished_at-INTERVAL 100 DAY WHERE intent_id={iid}")
        def retain():
            r=run('retention_fixture',actor=9001)['events']
            assert len(r)==1 and r[0][0]=='retention',r
            return r[0][1:]
        def recovery_notices(pid):
            return int(sql(f"SELECT COUNT(*) FROM payment_followup_intents f JOIN discount_redemptions r ON r.wallet_entry_id=f.wallet_entry_id WHERE r.wallet_pay_id={pid} AND f.role='customer'"))
        abandoned,_,_=draft()
        identity="id,hash_id,user_id,type,price,request_date,draft_expires_at"
        original=sql(f"SELECT {identity} FROM pays WHERE id={abandoned}")
        payload="COALESCE(OCTET_LENGTH(description),0)+COALESCE(OCTET_LENGTH(provider_snapshot),0)+COALESCE(OCTET_LENGTH(addon_scope_snapshot),0)+COALESCE(OCTET_LENGTH(checkout_draft_context),0)"
        original_bytes=int(sql(f"SELECT {payload} FROM pays WHERE id={abandoned}"))
        facts=run('historical_checkout_retention',pay=abandoned)['events']
        assert len(facts)==1 and facts[0][0]=='historical_checkout_retention',facts
        _,preview,actual,repeat=facts[0]
        after_bytes=int(sql(f"SELECT {payload} FROM pays WHERE id={abandoned}"))
        assert preview['eligible'] and actual['compacted'] and not repeat['eligible'],facts
        assert original_bytes-after_bytes==preview['payload_bytes']==actual['payload_bytes']>0
        assert sql(f"SELECT {identity} FROM pays WHERE id={abandoned}")==original
        assert sql(f"SELECT state FROM pays WHERE id={abandoned}")=='expired'
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={abandoned}")=='0'
        cases.append('original abandoned topup promotion payload compaction and preserved identity')
        pid,h,r=draft()
        assert run('historical_checkout',pay=pid)['events']==[['historical_checkout',True]]
        assert '120,000' in str(r),r
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={t}")=='0'
        r=run('manual_checkout',callback='pm_b_'+h,message_id=current_message(pid))
        invoice=body(r)
        payable=int(float(sql(f'SELECT quote_amount FROM payment_attempts WHERE pay_row_id={pid}')))
        assert payable>100000 and f'<code>{payable:,}</code>' in invoice and '120,000' in invoice, r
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
        shown=status(pid,h)
        assert all(v in shown for v in ('100,000','20,000','120,000',f'{a+120000:,}')),shown
        # Confirmed notice and delayed receipt-admission notice must agree
        # with the verified status, and must not claim a second credit.
        notice=body(run('dispatch_fixture',intent=customer_credit(pid)))
        assert '120,000' in notice and '20,000' in notice,notice
        assert recovery_notices(pid)==0
        cases.append('top-up preview, exact admission, original receipt, principal+bonus and replay')
        def report(id):
            return run('promotion_report',rule=id)['events'][0][1]
        rep=report(g)
        assert (rep['bonus'],rep['principal'],rep['unique'],rep['unknown'])==(50000,0,1,0),rep
        rep=report(t)
        assert (rep['bonus'],rep['principal'],rep['paid_count'],rep['unknown'])==(20000,100000,1,0),rep
        cases.append('separate paid and promotional reporting')
        iid=customer_credit(pid);age_notice(iid)
        before=sql("CHECKSUM TABLE pays,payment_attempts,payment_transactions,wallet_entries,discount_redemptions,payment_followup_attempts,payment_message_refs")
        before_report=report(t)
        original_status=run('retention_status_fixture',pay=pid)['events']
        p,d=retain()
        assert p['preview_eligible']==d['processed_count']==1 and sql(f"SELECT LEFT(sealed_payload,7) FROM payment_followup_intents WHERE id={iid}")=='achfr1:',d
        assert sql("CHECKSUM TABLE pays,payment_attempts,payment_transactions,wallet_entries,discount_redemptions,payment_followup_attempts,payment_message_refs")==before
        assert report(t)==before_report,(before_report,report(t))
        assert run('retention_status_fixture',pay=pid)['events']==original_status
        assert run('dispatch_fixture',intent=iid)['events']==[['dispatch','acknowledged']]
        cases.append('terminal promotion credit retention preserves exact report and receipt')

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
        shown=status(pid,h)
        assert '100,000' in shown and '30,000' not in shown,shown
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
        shown=status(pid,h,2003)
        assert '100,000' in shown and '30,000' in shown and '130,000' not in shown,shown
        assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',0]]
        run('wallet_transfer',actor=2003,callback='transferMyWallet')
        run('wallet_transfer',actor=2003,text='2002')
        run('wallet_transfer',actor=2003,text='50000')
        assert balance(2003)==2147423647
        assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',1]]
        assert balance(2003)==2147453647
        assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',0]]
        assert report(t2)['pending']==0 and report(t2)['bonus']==30000
        shown=status(pid,h,2003)
        assert '130,000' in shown and '30,000' in shown and '2,147,453,647' in shown,shown
        # Recovery before the original pending notice is delivered: one
        # current complete credit notice, not a stale pending + extra notice.
        assert recovery_notices(pid)==0
        notice=body(run('dispatch_fixture',actor=2003,intent=customer_credit(pid)))
        assert '130,000' in notice and '2,147,453,647' in notice,notice
        cases.append('principal survives overflow, fungible transfer, exact pending recovery')
        # Recovery AFTER the original pending notice was acknowledged must
        # produce one separate bonus notice through the same outbox.
        sql("INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES (2004,'Pending','fixture','0',2147373647,'1700000000',0,0,'{}','sent')")
        pid,h,_=draft(2004)
        assert run('discount_issue_fixture',actor=2004,pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
        assert run('discount_evidence_fixture',actor=2004,pay=pid,mode='topup')['events'][0]==['admit',True]
        run('settle_fixture',actor=2004,pay=pid)
        notice=body(run('dispatch_fixture',actor=2004,intent=customer_credit(pid)))
        assert '30,000' in notice and '130,000' not in notice,notice
        pending_id=customer_credit(pid);age_notice(pending_id)
        pending_body=sql(f"SELECT sealed_payload FROM payment_followup_intents WHERE id={pending_id}")
        p,d=retain()
        assert p['preview_eligible']==d['processed_count']==0 and sql(f"SELECT sealed_payload FROM payment_followup_intents WHERE id={pending_id}")==pending_body,d
        run('wallet_transfer',actor=2004,callback='transferMyWallet')
        run('wallet_transfer',actor=2004,text='2002')
        run('wallet_transfer',actor=2004,text='50000')
        assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',1]]
        assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',0]]
        assert recovery_notices(pid)==1
        intent=int(sql(f"SELECT f.id FROM payment_followup_intents f JOIN discount_redemptions r ON r.wallet_entry_id=f.wallet_entry_id WHERE r.wallet_pay_id={pid} AND f.role='customer'"))
        notice=body(run('dispatch_fixture',actor=2004,intent=intent))
        assert '30,000' in notice and '2,147,453,647' in notice,notice
        cases.append('pending and recovered reward status, one truthful credit notice before or after recovery')
        before_report=report(t2)
        p,d=retain()
        assert p['preview_eligible']==d['processed_count']==0 and sql(f"SELECT sealed_payload FROM payment_followup_intents WHERE id={pending_id}")==pending_body,d
        assert report(t2)==before_report
        cases.append('original held and later recovered promotion notice is not compacted')

        # A proven 429 may retry the original notice, now with recovered
        # facts. An ambiguous send must never be automatically replayed.
        for uid,result,expected in [
            (2005,{'ok':False,'error_code':429,'description':'Too Many Requests','parameters':{'retry_after':30}},('pending','rejected',429)),
            (2006,{},('unknown','unknown',None)),
        ]:
            sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES ({uid},'Pending','fixture','0',2147373647,'1700000000',0,0,'{{}}','sent')")
            pid,h,_=draft(uid)
            assert run('discount_issue_fixture',actor=uid,pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
            assert run('discount_evidence_fixture',actor=uid,pay=pid,mode='topup')['events'][0]==['admit',True]
            run('settle_fixture',actor=uid,pay=pid)
            original=customer_credit(pid)
            rr=run('dispatch_fixture',actor=uid,intent=original,send_result=result,expected_dispatch=expected)
            assert ['dispatch',expected[0]] in rr['events'],rr
            assert '30,000' in body(rr) and '130,000' not in body(rr),rr
            assert sql(f"SELECT CONCAT(state,':',attempt_count) FROM payment_followup_intents WHERE id={original}")==expected[0]+':1'
            run('wallet_transfer',actor=uid,callback='transferMyWallet')
            run('wallet_transfer',actor=uid,text='2002')
            run('wallet_transfer',actor=uid,text='50000')
            assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',1]]
            assert run('wallet_bonus_recovery_fixture')['events']==[['recovered',0]]
            assert balance(uid)==2147453647
            if expected[0]=='pending':
                assert recovery_notices(pid)==0
                # Explicit fixture clock advance for a proven retryable 429.
                sql(f"UPDATE payment_followup_intents SET next_attempt_at=DATE_SUB(NOW(6),INTERVAL 1 SECOND) WHERE id={original}")
                rr=run('dispatch_fixture',actor=uid,intent=original)
                assert ['dispatch','acknowledged'] in rr['events'] and '130,000' in body(rr),rr
                assert sql(f"SELECT CONCAT(state,':',attempt_count) FROM payment_followup_intents WHERE id={original}")=='acknowledged:2'
            else:
                assert recovery_notices(pid)==1
                rr=run('dispatch_fixture',actor=uid,intent=original)
                assert rr['events']==[['dispatch','unknown']],rr
                assert sql(f"SELECT CONCAT(state,':',attempt_count) FROM payment_followup_intents WHERE id={original}")=='unknown:1'
                iid=int(sql(f"SELECT f.id FROM payment_followup_intents f JOIN discount_redemptions r ON r.wallet_entry_id=f.wallet_entry_id WHERE r.wallet_pay_id={pid} AND f.role='customer'"))
                rr=run('dispatch_fixture',actor=uid,intent=iid)
                assert ['dispatch','acknowledged'] in rr['events'] and '30,000' in body(rr),rr
            assert '130,000' in status(pid,h,uid)
        cases.append('rate limited reward notice refreshes, unknown original never replays, recovery is separate')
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
        def wallet_preview(r):
            payload=next(e[1] for e in reversed(r['events']) if e[0] in ('edit','send'))
            assert isinstance(payload,dict) and payload['is_rtl'] and payload['skip_entity_detection'],r
            assert not any(b.startswith('promoP_') for b in buttons(r)),r
            # Native previews contain ordered paragraph facts under each
            # heading. Compare complete section content, not legacy chunks.
            sections={}
            heading=None
            for block in payload['blocks']:
                if block['type']=='heading':
                    assert heading is None or sections[heading],payload
                    heading=block['text']
                    assert heading not in sections,payload
                    sections[heading]=[]
                else:
                    assert block['type']=='paragraph' and heading is not None,block
                    sections[heading].append(block['text'])
            assert sections and sections[heading],payload
            return {key:'\n'.join(lines) for key,lines in sections.items()}
        msg=lambda key,**kw:catalog_message('payment.promotions.'+key,**kw)
        def value(key,text):return msg(key)+': '+str(text)
        def schedule(d):
            date=lambda stamp:datetime.fromtimestamp(stamp,ZoneInfo('Asia/Tehran')).strftime('%Y-%m-%d %H:%M')
            duration=d.get('relative_duration')
            end=msg('guide_no_expiry') if d['end'] is None else date(d['end'])
            if duration is not None:
                unit=86400 if duration%86400==0 else 3600
                end=msg('duration_from_start_days' if unit==86400 else 'duration_from_start_hours',duration=f'{duration//unit:,}')
            return value('start',msg('start_on_activation') if d['start']==0 and d.get('id') is None else msg('guide_now') if d['start']==0 else date(d['start']))+'\n'+value('end',end)
        r=admin(callback='promoHome')
        assert {'promoList_gift_0','promoList_topup_0'}<=set(buttons(r))
        r=admin(callback='promoEdit_gift_0')
        assert catalog_message('payment.promotions.wallet_benefits').strip() in body(r) and catalog_message('payment.promotions.guide_benefits').strip() not in body(r),r
        r=click(r,'section_benefit');r=click(r,'field_money')
        assert 'تنظیم نشده' in body(r) and not any(b.endswith('_choose_percent') for b in buttons(r)),r
        r=click(r,'return');r=click(r,'home')
        r=click(r,'section_identity');r=click(r,'field_code')
        assert catalog_message('payment.promotions.guide_gift_code_input') in body(r),r
        assert catalog_message('payment.promotions.guide_code_input') not in body(r),r
        r=click(admin(text='ADMIN_GIFT'),'home')
        r=field(r,'identity','title','Wallet Gift')
        r=field(r,'benefit','money','2500','fixed')
        r=field(r,'limits','remaining','2','number')
        r=click(r,'save')
        cb=next(b for b in buttons(r) if b.startswith('promoResume_'))
        key=cb.removeprefix('promoResume_')
        gift_draft=json.loads(sql(f"SELECT payload FROM promotion_admin_drafts WHERE draft_key='{key}'"))
        count=sql("SELECT COUNT(*) FROM users")
        before=sql("CHECKSUM TABLE discounts,promotion_admin_drafts,discount_redemptions,wallet_entries")
        r=admin(callback=cb);r=click(r,'preview')
        gift_view=wallet_preview(r)
        assert gift_view=={
            msg('preview'):msg('guide_draft_status'),
            msg('guide_identity'):value('title','Wallet Gift')+'\n'+value('guide_gift_code','ADMIN_GIFT'),
            msg('wallet_benefits'):value('wallet_gift_amount','2,500'+catalog_message('labels.currency_toman_suffix')),
            msg('guide_scope'):msg('audience')+':\n'+msg('guide_everyone'),
            msg('guide_schedule'):schedule(gift_draft),
            msg('wallet_limits'):value('remaining',2)+'\n'+value('limit',1),
            msg('preview_estimate_title'):msg('wallet_estimate',count=f'{int(count):,}')+'\n'+msg('wallet_gift_sample',bonus='2,500')
        },gift_view
        assert sql("CHECKSUM TABLE discounts,promotion_admin_drafts,discount_redemptions,wallet_entries")==before
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoA_')))
        gid=int(sql("SELECT id FROM discounts WHERE hash_id='ADMIN_GIFT'"))
        assert sql(f'SELECT CONCAT(rule_mode,":",amount,":",can_use,":",is_active) FROM discounts WHERE id={gid}')=='gift:2500:1:1',r
        r=admin(callback='promoEdit_gift_'+str(gid));r=click(r,'save')
        resume=next(b for b in buttons(r) if b.startswith('promoResume_'))
        a=balance()
        gift('ADMIN_GIFT')
        assert balance()==a+2500
        r=admin(callback=resume)
        assert 'سهمیه باقی‌مانده فعلی: 1' in body(r) and 'وضعیت فعلی: فعال' in body(r),r
        assert (catalog_message('payment.promotions.remaining')+': 2') in body(r),r
        assert sql(f'SELECT expire_count FROM discounts WHERE id={gid}')=='1'
        r=click(r,'discard')
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoD_')))
        key=resume.removeprefix('promoResume_')
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0'
        assert sql(f'SELECT expire_count FROM discounts WHERE id={gid}')=='1'
        r=admin(callback='promoView_gift_'+str(gid))
        assert 'کد هدیه کیف پول: Wallet Gift' in body(r) and 'کمپین:' not in body(r),r
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_pause_')))
        assert sql(f'SELECT is_active FROM discounts WHERE id={gid}')=='0'
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_enable_')))
        assert sql(f'SELECT is_active FROM discounts WHERE id={gid}')=='1'
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_gift_end_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_end_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_gift_archive_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_archive_')))
        assert sql(f'SELECT archived_at IS NOT NULL FROM discounts WHERE id={gid}')=='1'
        assert 'سهمیه باقی‌مانده: 1' in body(r) and 'بایگانی‌شده' in body(r),r
        assert report(gid)['bonus']==2500
        r=admin(callback='promoReport_'+str(gid))
        assert 'گزارش کد هدیه کیف پول' in body(r) and '2,500' in body(r) and 'اصل پرداخت' not in body(r) and catalog_message('payment.promotions.wallet_report_reset') in body(r),r
        r=click(r,'filters')
        assert not any(b.endswith(('_field_route','_field_server','_field_plan','_advanced')) for b in buttons(r)),r
        r=click(r,'field_time');r=click(r,'days_7');r=click(r,'result')
        assert '2,500' in body(r) and catalog_message('payment.promotions.wallet_report_reset') not in body(r),r
        r=click(r,'reset');assert catalog_message('payment.promotions.wallet_report_reset') in body(r),r
        cases.append('gift guided draft, save/resume, preview, activate, pause, resume, end, archive')
        r=admin(callback='promoEdit_topup_0')
        assert 'بدون حداقل' in body(r) and 'بدون سقف' in body(r),r
        r=field(r,'identity','title','Wallet Topup')
        r=click(r,'section_benefit');r=click(r,'field_money')
        assert 'تنظیم نشده' in body(r) and catalog_message('payment.promotions.guide_no_discount') not in body(r),r
        r=click(r,'choose_percent')
        assert catalog_message('payment.promotions.wallet_percent') in body(r),r
        r=click(admin(text='25'),'home')
        r=field(r,'benefit','min','50000','number')
        r=field(r,'benefit','cap','15000','number')
        r=field(r,'limits','priority','10')
        r=field(r,'limits','remaining','2','number')
        r=field(r,'limits','limit','1','number')
        r=field(r,'schedule','end','24','hours')
        r=click(r,'section_scope')
        assert not any(b.endswith(('_field_routes','_field_servers','_field_categories','_field_plans','_field_stack')) for b in buttons(r)),r
        for action in ('field_audience','metric_replace','metric_category_identity','pick_users','browse_users','toggle_2001','leafdone'):
            r=click(r,action)
        def audience_tree():
            draft_key=json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft_key']
            return json.loads(sql(f"SELECT payload FROM promotion_admin_drafts WHERE draft_key='{draft_key}'"))['config']['audience']
        def combination_label(result):
            return next(b['text'] for e in result['events'] if e[0] in ('send','edit') and e[2]
                for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row
                if b.get('callback_data','').endswith('_combination'))
        initial_tree=audience_tree()
        assert initial_tree=={'kind':'users','ids':[2001]},initial_tree
        assert all(any(b.endswith('_group_'+kind) for b in buttons(r)) for kind in ('all','any'))
        r=click(r,'group_any')
        original_tree=audience_tree()
        assert original_tree=={'kind':'any','conditions':[initial_tree]},original_tree
        assert combination_label(r)==catalog_message('payment.customer_groups.group_any')
        assert not any(b.endswith(('_group_all','_group_any')) for b in buttons(r))
        r=click(r,'combination')
        assert audience_tree()==dict(original_tree,kind='all')
        assert combination_label(r)==catalog_message('payment.customer_groups.group_all')
        r=click(r,'combination')
        assert audience_tree()==original_tree
        r=click(r,'combination')
        # A newly added subgroup retains both initial choices.
        r=click(r,'subgroup')
        assert all(any(b.endswith('_newgroup_'+kind) for b in buttons(r)) for kind in ('all','any'))
        r=click(r,'newgroup_any')
        assert audience_tree()['conditions'][1]=={'kind':'any','conditions':[]}
        r=click(r,'remove')
        assert audience_tree()==dict(original_tree,kind='all')
        r=click(r,'return');r=click(r,'home')
        r=click(r,'save')
        cb=next(b for b in buttons(r) if b.startswith('promoResume_'))
        key=cb.removeprefix('promoResume_')
        topup_draft=json.loads(sql(f"SELECT payload FROM promotion_admin_drafts WHERE draft_key='{key}'"))
        before=sql("CHECKSUM TABLE discounts,promotion_admin_drafts,discount_redemptions,wallet_entries")
        r=admin(callback=cb);r=click(r,'preview')
        topup_view=wallet_preview(r)
        assert topup_view=={
            msg('preview'):msg('guide_draft_status'),msg('guide_identity'):value('title','Wallet Topup'),
            msg('wallet_benefits'):'\n'.join([value('wallet_bonus_amount','25%'),value('wallet_min',50000),value('wallet_cap',15000)]),
            msg('guide_scope'):'\n'.join([msg('audience')+':',msg('guide_all_conditions')+' (1) — '+msg('group_all_help'),'\u20661\u2069 — '+msg('guide_all_conditions')+' (1) — '+msg('group_all_help'),'\u2002\u20661.1\u2069 — '+msg('guide_users'),catalog_message('admin_rich.selected_count')+': 1\n'+catalog_message('admin_rich.last_ids')+':\n2001']),
            msg('guide_schedule'):schedule(topup_draft),
            msg('wallet_topup_limits'):'\n'.join([value('remaining',2),value('limit',1),value('priority',10)]),
            msg('preview_estimate_title'):'\n'.join([msg('wallet_estimate',count='1'),msg('wallet_topup_sample',principal='100,000',bonus='15,000',total='115,000'),msg('wallet_priority_note')])
        },topup_view
        assert sql("CHECKSUM TABLE discounts,promotion_admin_drafts,discount_redemptions,wallet_entries")==before
        assert catalog_message('payment.promotions.wallet_priority_note').strip() in body(r) and '15,000' in body(r) and '115,000' in body(r),r
        assert 'تعداد دریافت قطعی هدیه' in body(r),r
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoA_')))
        tid=int(sql("SELECT id FROM discounts WHERE title='Wallet Topup'"))
        assert sql(f'SELECT CONCAT(rule_mode,":",type,":",amount,":",is_active,":",min_price,":",max_discount,":",priority,":",expire_count,":",can_use) FROM discounts WHERE id={tid}')=='topup:percent:25:1:50000:15000:10:2:1',r
        cases.append('top-up guided preview and activation')
        cases.append('rich_wallet_gift_and_topup_mode_specific_terms_and_samples')
        fallback=rule('topup','topup:fallback',5000,quota=-1,limit=-1)
        # Real customer drafts must choose exactly one eligible reward.
        pid,h,r=draft(2002)
        assert '105,000' in body(r) and '115,000' not in body(r),r
        pid,h,r=draft()
        assert '115,000' in body(r) and '125,000' not in body(r),r
        assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
        assert sql(f'SELECT discount_id FROM discount_redemptions WHERE wallet_pay_id={pid}')==str(tid)
        r=admin(callback='promoView_topup_'+str(tid))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_pause_')))
        assert sql(f'SELECT is_active FROM discounts WHERE id={tid}')=='0'
        assert run('discount_evidence_fixture',pay=pid,mode='topup')['events'][0]==['admit',True]
        a=balance()
        run('settle_fixture',pay=pid)
        assert balance()==a+115000
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_enable_')))
        assert sql(f'SELECT is_active FROM discounts WHERE id={tid}')=='1'
        _,_,quote=draft()
        assert '105,000' in body(quote) and '115,000' not in body(quote),quote
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_topup_end_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_end_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_topup_archive_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_archive_')))
        assert sql(f'SELECT archived_at IS NOT NULL FROM discounts WHERE id={tid}')=='1'
        rep=report(tid)
        assert (rep['bonus'],rep['principal'],rep['paid_count'])==(15000,100000,1),rep
        r=admin(callback='promoReport_'+str(tid))
        assert 'اصل پرداخت: 100,000' in body(r) and 'اعتبار هدیه ثبت‌شده: 15,000' in body(r),r
        # A typed individual-user condition belongs to the inline
        # attribution, not the legacy classification called user.
        r=click(r,'filters');r=click(r,'field_audience');r=click(r,'pick_user');r=click(r,'result')
        assert 'اعتبار هدیه ثبت‌شده: 0' in body(r),r
        r=click(r,'filters');r=click(r,'field_audience');r=click(r,'pick_inline');r=click(r,'result')
        assert 'اعتبار هدیه ثبت‌شده: 15,000' in body(r),r
        r=click(r,'reset');assert catalog_message('payment.promotions.wallet_report_reset') in body(r),r
        cases.append('guided audience cap priority and limits, pause preserves held invoice, archive preserves report')
        # A discarded draft cannot create a rule or erase its already-used target.
        original=sql(f"SELECT * FROM discounts WHERE id={gid}")
        before=sql("SELECT COUNT(*) FROM discounts")
        discarded_before=int(sql("SELECT COUNT(*) FROM promotion_admin_drafts WHERE mode='gift' AND state='discarded' AND payload IS NULL"))
        r=admin(callback='promoEdit_gift_0')
        r=field(r,'identity','code','DISCARD_ME')
        r=field(r,'benefit','money','1000','fixed')
        discarded_key=json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft_key']
        r=click(r,'discard')
        cb=next(b for b in buttons(r) if b.startswith('promoD_'))
        r=admin(callback=cb)
        assert sql("SELECT COUNT(*) FROM discounts")==before
        assert sql(f"SELECT * FROM discounts WHERE id={gid}")==original and report(gid)['bonus']==2500
        assert int(sql("SELECT COUNT(*) FROM promotion_admin_drafts WHERE mode='gift' AND state='discarded' AND payload IS NULL"))==discarded_before
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{discarded_key}'")=='0'
        # Replay the confirmed discard button; no effect beyond the original discard.
        admin(callback=cb)
        assert sql("SELECT COUNT(*) FROM discounts")==before
        cases.append('wallet specific report filters, truthful labels and safe unused draft discard')
        # Invalid input leaves a usable prompt; a service coupon cannot
        # masquerade as a wallet gift and overflow never spends allowance.
        coupon=rule('coupon','SERVICE_ONLY',1000)
        retry=rule('gift','RETRY_GIFT',1000)
        overflow=rule('gift','OVERFLOW_GIFT',50000)
        a=balance()
        run('wallet_gift',callback='walletGift')
        for code in ('NO_SUCH_CODE','SERVICE_ONLY'):
            rr=run('wallet_gift',text=code)
            assert rr['user']['step'].startswith('achbotWalletGift:'),rr
            assert balance()==a
        rr=run('wallet_gift',text='RETRY_GIFT')
        assert balance()==a+1000 and rr['user']['step']=='none',rr
        assert sql(f'SELECT expire_count FROM discounts WHERE id={coupon}')=='1'
        a=balance(2004)
        rr=gift('OVERFLOW_GIFT',2004)
        assert balance(2004)==a and rr['user']['step'].startswith('achbotWalletGift:'),rr
        assert sql(f'SELECT expire_count FROM discounts WHERE id={overflow}')=='1'
        assert sql(f'SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={overflow}')=='0'
        rr=run('wallet_gift',actor=2004,callback='myInfo')
        assert rr['user']['step']=='none',rr
        run('wallet_gift',actor=2004,text='OVERFLOW_GIFT')
        assert balance(2004)==a
        cases.append('invalid gift retry, coupon separation, overflow preserves allowance and back cancels')
        return cases
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run-disposable',action='store_true',required=True);p.add_argument('--report',type=Path);args=p.parse_args()
    cases=exercise()
    result={'complete':True,'status':'PASS','cases':len(cases),'scenarios':cases,'external_requests':0}
    if args.report:args.report.write_text(json.dumps(result))
    print(json.dumps(result))
