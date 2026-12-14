#!/usr/bin/env python3
"""Actual wallet promotion routes and financial settlement, isolated MariaDB."""
from catalog_fixture import message as catalog_message
from rich_presentation_fixture import visible_body, promotion_section_group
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
        # Use the installed common audience tree and both real read paths.
        probe=r'''
case 'credited_activity_fixture':
    require_once $root.'/src/Customers/Audience.php';
    $now=(int)$spec['now'];$results=[];
    if (!empty($spec['tz'])) {
        $z=$connection->prepare('SET time_zone=?');$zone=$spec['tz'];
        $z->bind_param('s',$zone);$z->execute();$z->close();
    }
    if (!empty($spec['collation'])) {
        $z=$connection->prepare('SET collation_connection=?');$collation=$spec['collation'];
        $z->bind_param('s',$collation);$z->execute();$z->close();
    }
    foreach ($spec['definitions'] as $definition) {
        $facts=[];
        achbotAudienceVisit($connection,$definition,$now,[],static function(array $page)use(&$facts):bool {
            foreach ($page as $row) $facts[$row['userid']]=$row['matched'];
            return true;
        });
        $connection->begin_transaction();
        try {
            foreach ($spec['users'] as $uid) {
                $owner=achbotWalletLockOwnerLocked($connection,$uid);
                if (achbotAudienceMatchFact($connection,$owner['id'],$definition,$now,true)!==$facts[$uid])
                    throw new RuntimeException('credited_activity_locked_parity');
            }
        } finally {$connection->rollback();}
        $results[]=array_map(static fn($uid)=>$facts[$uid],$spec['users']);
    }
    $events[]=['credited_activity',$results];break;
'''
        driver=w/'wallet-promotion.php';write_route_driver(driver,DRIVER.replace("case 'promotion_report':",probe+"case 'promotion_report':"))
        seq=100000
        cases=[]
        def run(op,expected_dispatch=None,expected_recovery_failure=None,**kw):
            nonlocal seq
            seq+=1
            spec=dict(op=op,update_id=seq,message_id=seq,sent_id=seq+1,fixture_mt_seed=seq)
            spec.update(kw)
            cmd=['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(spec)]
            p=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=20)
            diagnostics=[]
            for line in p.stderr.splitlines():
                if not line.startswith('[AChBot] '):
                    raise RuntimeError(f'{op}: unexpected diagnostic {p.stderr[-5000:]}')
                event=json.loads(line[9:])
                if event.get('level')!='info':
                    if op=='wallet_bonus_recovery_fixture' and expected_recovery_failure is not None:
                        assert event.get('event')=='achbot.finance.wallet_bonus_recovery_deferred' and event.get('pay_id')==expected_recovery_failure,event
                    else:
                        assert op=='dispatch_fixture' and expected_dispatch is not None and event.get('event')=='achbot.delivery.followup_result' and event.get('followup_id')==spec['intent'] and (event.get('state'),event.get('result'),event.get('telegram_error_code'))==expected_dispatch,event
                    diagnostics.append(event)
            if p.returncode:
                raise RuntimeError(f'{op}: {p.returncode} {p.stderr[-2500:]} {p.stdout[-1000:]}')
            assert len(diagnostics)==(1 if expected_dispatch or expected_recovery_failure is not None else 0),(op,diagnostics)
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
        # Current credit proof is based on the original receipt + ledger,
        # not a terminal-looking legacy invoice, bonus, transfer or balance.
        def credited(measure,value,operator='exactly',**extra):
            return dict(kind='activity',metrics=['credited_topup'],measure=measure,operator=operator,value=value,**extra)
        credit_time=int(sql(f"SELECT TIMESTAMPDIFF(SECOND,'1970-01-01 00:00:00',w.created_at) FROM wallet_entries w JOIN payment_attempts a ON a.wallet_credit_entry_id=w.id WHERE a.pay_row_id={pid}"))
        clock=max(int(time.time()),credit_time)
        def facts(definitions,zone=None,collation=None):
            before=sql("CHECKSUM TABLE users,pays,payment_attempts,payment_transactions,wallet_entries,discount_redemptions")
            result=run('credited_activity_fixture',definitions=definitions,users=[2001,2002],now=clock,tz=zone,collation=collation)['events']
            assert len(result)==1 and result[0][0]=='credited_activity',result
            assert sql("CHECKSUM TABLE users,pays,payment_attempts,payment_transactions,wallet_entries,discount_redemptions")==before
            return result[0][1]
        at_credit={'kind':'absolute','from':credit_time,'to':credit_time}
        before_credit={'kind':'absolute','from':credit_time-2,'to':credit_time-1}
        defs=[credited('count',1),credited('sum',100000),credited('sum',120000),
              credited('count',1,period=at_credit),credited('count',0,period=before_credit),
              credited('first_time',credit_time),credited('last_time',credit_time),
              credited('sum',1,'at_least'),credited('count',0)]
        expected=[[True,False],[True,False],[False,False],[True,False],[True,True],
                  [True,None],[True,None],[True,False],[False,True]]
        assert facts(defs)==expected,facts(defs)
        # The ledger writes UTC independent of session timezone.
        assert facts(defs,'+03:30')==expected
        bank={'methods':['bank_transfer']}
        other={'methods':['zarinpal']}
        chain={'networks':['BEP20']}
        def paid(measure,value,operator='exactly',**extra):
            return dict(credited(measure,value,operator,**extra),metrics=['credited_payment'])
        # Method comes from the proven original receipt. A fiat receipt
        # cannot satisfy a blockchain network predicate. Payment credits
        # count once; the gift and the promotional credit do not count.
        assert facts([credited('count',1,payment=bank),credited('sum',100000,payment=bank),
                      credited('count',0,payment=other),credited('count',0,payment=chain),
                      paid('count',1),paid('sum',100000,payment=bank)])==[
                        [True,False],[True,False],[True,True],[True,True],[True,False],[True,False]]

        pin=sql(f"SELECT wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}")
        sql(f"UPDATE payment_attempts SET wallet_invoice_sha256=REPEAT('0',64) WHERE pay_row_id={pid}")
        try:
            assert facts([credited('count',1),credited('sum',1,'at_least'),
                          dict(credited('count',0),negated=True),
                          credited('count',0,payment=other),
                          dict(credited('count',0,payment=bank),negated=True)])==[
                              [None,False],[None,False],[None,False],[None,True],[None,False]]
        finally:
            sql(f"UPDATE payment_attempts SET wallet_invoice_sha256='{pin}' WHERE pay_row_id={pid}")
        sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('legacy-credit-fixture',2001,'INCREASE_WALLET',50000,1700000000,'approved')")
        try:
            assert facts([credited('count',1),credited('count',1,'at_least'),credited('sum',100000,'at_least'),
                          credited('sum',150000),credited('count',0,period=before_credit)])==[
                            [None,False],[True,False],[True,False],[None,False],[None,True]]
        finally:
            sql("DELETE FROM pays WHERE hash_id='legacy-credit-fixture'")
        # Combining different original activity types still uses the shared
        # stream. A verified top-up is not duplicated as a service purchase.
        sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('mixed-credit-buy-fixture',2001,'BUY_SUB',100,1700000000,'approved')")
        try:
            mixed=dict(credited('count',2),metrics=['buy','credited_topup'])
            principal=credited('sum',100000)
            mixed_last=dict(credited('last_time',credit_time),metrics=['buy','credited_topup'])
            for collation in ('utf8mb4_general_ci','utf8mb4_unicode_ci','utf8mb4_bin'):
                assert facts([mixed,principal,mixed_last],collation=collation)==[[True,False],[True,False],[True,None]]
                reverse=dict(mixed,metrics=['credited_topup','buy'])
                assert facts([reverse],collation=collation)==[[True,False]]
        finally:
            sql("DELETE FROM pays WHERE hash_id='mixed-credit-buy-fixture'")
        cases.append('verified recharge activity principal actual UTC instant and unknown original evidence')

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
        sql("INSERT INTO users(userid,name,username,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES (2003,'Overflow','fixture',2147373647,'1700000000',0,0,'{}','sent')")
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
        sql("INSERT INTO users(userid,name,username,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES (2004,'Pending','fixture',2147373647,'1700000000',0,0,'{}','sent')")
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
            sql(f"INSERT INTO users(userid,name,username,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES ({uid},'Pending','fixture',2147373647,'1700000000',0,0,'{{}}','sent')")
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
        fair=rule('topup','topup:fair-recovery',30000,quota=2,limit=1)
        queued=[]
        for uid in (2081,2082):
            sql(f"INSERT INTO users(userid,name,username,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES ({uid},'Fair','fixture',2147373647,'1700000000',0,0,'{{}}','sent')")
            pid,h,_=draft(uid)
            assert run('discount_issue_fixture',actor=uid,pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
            assert run('discount_evidence_fixture',actor=uid,pay=pid,mode='topup')['events'][0]==['admit',True]
            run('settle_fixture',actor=uid,pay=pid)
            assert balance(uid)==2147473647
            claim=int(sql(f"SELECT id FROM discount_redemptions WHERE wallet_pay_id={pid} AND discount_id={fair} AND state='held' AND recovery_order_at IS NOT NULL"))
            queued.append((uid,pid,claim))
            run('wallet_transfer',actor=uid,callback='transferMyWallet')
            run('wallet_transfer',actor=uid,text='2002')
            run('wallet_transfer',actor=uid,text='50000')
            assert balance(uid)==2147423647
        first,second=queued
        assert first[2]<second[2]
        first_order=sql(f"SELECT recovery_order_at FROM discount_redemptions WHERE id={first[2]}")
        sql(f"CREATE TRIGGER fixture_topup_fair_fail BEFORE INSERT ON wallet_entries FOR EACH ROW SET NEW.delta_toman=IF(NEW.source_kind='wallet_topup_bonus' AND NEW.source_ref='{first[2]}',0,NEW.delta_toman)")
        try:
            assert run('wallet_bonus_recovery_fixture',limit=1,expected_recovery_failure=first[1])['events']==[['recovered',0]]
            assert sql(f"SELECT recovery_order_at FROM discount_redemptions WHERE id={first[2]}")>first_order
            assert run('wallet_bonus_recovery_fixture',limit=1)['events']==[['recovered',1]]
            assert balance(first[0])==2147423647 and balance(second[0])==2147453647
            assert sql(f"SELECT state FROM discount_redemptions WHERE id={first[2]}")=='held'
        finally:sql('DROP TRIGGER fixture_topup_fair_fail')
        assert run('wallet_bonus_recovery_fixture',limit=1)['events']==[['recovered',1]]
        assert run('wallet_bonus_recovery_fixture',limit=1)['events']==[['recovered',0]]
        assert all(balance(uid)==2147453647 for uid,_,_ in queued)
        assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='wallet_topup_bonus' AND source_ref IN ('{first[2]}','{second[2]}') AND delta_toman=30000")=='2'
        sql(f"UPDATE discounts SET is_active=0 WHERE id={fair}")
        cases.append('top-up recovery fairness after persistent credit failure')
        manual=rule('topup','topup:manual-all',10,'percent',-1,-1)
        sql("UPDATE setting SET value=JSON_SET(value,'$.manualTrxWallet','TJRabPrwbZy45sbavfcjinPJC18kjpRTv8','$.manualTrxRateToman',1000) WHERE type='PAYMENT_KEYS'")
        def credited_total():
            return int(sql("SELECT COALESCE(SUM(delta_toman),0) FROM wallet_entries WHERE userid=2001 AND source_kind='payment_credit'"))
        manual_events=[]
        for method,network in [('gift_card',None),('manual_usdt','BEP20'),('manual_trx','TRON')]:
            original_total=credited_total()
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
            assert credited_total()==original_total+100000
            assert facts([credited('sum',original_total+100000)])==[[True,False]]
            scope={'methods':[method]}
            tests=[credited('count',1,payment=scope),paid('sum',100000,payment=scope)]
            expected=[[True,False],[True,False]]
            if network:
                tests.extend([credited('count',1,payment=dict(scope,networks=[network])),
                              credited('count',0,payment=dict(scope,networks=['TRC20'])),
                              credited('count',1,payment={'networks':[network]})])
                expected.extend([[True,False],[True,True],[True,False]])
            assert facts(tests)==expected,(method,facts(tests))
            entry=int(sql(f"SELECT wallet_credit_entry_id FROM payment_attempts WHERE pay_row_id={pid}"))
            original_stamp=sql(f"SELECT created_at FROM wallet_entries WHERE id={entry}")
            manual_events.append((entry,original_stamp,pid))
        # Reposition only owned disposable ledger fixtures. UTC midnight and
        # the overnight start-day rule must use credit time, not request time.
        from datetime import datetime,timezone
        clock=max(int(time.time()),int(sql("SELECT MAX(TIMESTAMPDIFF(SECOND,'1970-01-01 00:00:00',created_at)) FROM wallet_entries")))
        monday=int(datetime(2024,1,1,tzinfo=timezone.utc).timestamp())
        times=[monday+23*3600,monday+24*3600+3600,monday+24*3600+2*3600]
        window={'kind':'absolute','from':times[0],'to':times[-1]}
        matching={'methods':['gift_card','manual_trx']}
        calendar={'timezone':'UTC','weekdays':[1],'start':22*3600,'end':3*3600}
        try:
            for (entry,_,_),ts in zip(manual_events,times):
                sql(f"UPDATE wallet_entries SET created_at=DATE_ADD('1970-01-01 00:00:00',INTERVAL {ts} SECOND) WHERE id={entry}")
            tests=[credited('count',2,period=window,payment=matching),
                   credited('streak',1,period=window,payment=matching),
                   credited('streak',2,period=window,payment=matching),
                   credited('count',3,period=window,calendar=calendar),
                   credited('streak',3,period=window,calendar=calendar),
                   credited('streak',2,period=window,max_gap_seconds=3600),
                   credited('streak',1,period=window,max_gap_seconds=3599),
                   credited('count',2,period=window,calendar=dict(calendar,end=2*3600)),
                   credited('streak',0,period=window,calendar=dict(calendar,end=2*3600))]
            expected_first=[True,True,False,True,True,True,True,True,True]
            assert [v[0] for v in facts(tests,'+03:30')]==expected_first,facts(tests)
            # A corrupted original can belong anywhere in the selected
            # history. Even an apparent final success cannot prove a streak.
            last=manual_events[-1][2]
            pin=sql(f"SELECT wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={last}")
            try:
                sql(f"UPDATE payment_attempts SET wallet_invoice_sha256=REPEAT('0',64) WHERE pay_row_id={last}")
                assert facts([credited('streak',1,period=window,payment=matching)])[0][0] is None
            finally:
                sql(f"UPDATE payment_attempts SET wallet_invoice_sha256='{pin}' WHERE pay_row_id={last}")
            # Both instances of a repeated DST wall-clock hour qualify.
            fall=int(datetime(2024,11,3,5,30,tzinfo=timezone.utc).timestamp())
            for (entry,_,_),ts in zip(manual_events,[fall,fall+3600,fall+7200]):
                sql(f"UPDATE wallet_entries SET created_at=DATE_ADD('1970-01-01 00:00:00',INTERVAL {ts} SECOND) WHERE id={entry}")
            dst={'timezone':'America/New_York','weekdays':[7],'start':3600,'end':7200}
            period={'kind':'absolute','from':fall,'to':fall+7200}
            assert [v[0] for v in facts([credited('count',2,period=period,calendar=dst),credited('streak',0,period=period,calendar=dst)])]==[True,True]
        finally:
            for entry,stamp,_ in manual_events:
                sql(f"UPDATE wallet_entries SET created_at='{stamp}' WHERE id={entry}")
        cases.append('verified credit calendar and consecutive success history')
        cases.append('verified payment and recharge history method network and unknown proof')
        sql(f"UPDATE discounts SET is_active=0 WHERE id={manual}")
        cases.append('all registered manual methods preserve nominal reward and original replay')
        # Current method/network conditions pin only the chosen original.
        specific=rule('topup','topup:method-specific',25,'percent',-1,-1,priority=20)
        condition={'kind':'all','conditions':[
            {'kind':'transaction_price','operator':'at_least','value':100000},
            {'kind':'any','conditions':[
                {'kind':'transaction_method','value':['bank_transfer']},
                {'kind':'all','conditions':[
                    {'kind':'transaction_method','value':['manual_usdt']},
                    {'kind':'transaction_network','value':['BEP20']}]}]}]}
        sql(f"UPDATE discounts SET rule_config='{json.dumps({'transaction_conditions':condition})}' WHERE id={specific}")
        def choice_context(pid):
            return json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={pid}"))
        pid,h,r=draft()
        assert '125,000' in body(r) and 'BEP20' in body(r),r
        c=choice_context(pid)
        assert 'wallet_bonus' not in c and set(c['wallet_bonus_choices'])=={'bank_transfer:','manual_usdt:BEP20'},c
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE wallet_pay_id={pid}")=='0'
        sql(f"UPDATE discounts SET amount=30 WHERE id={specific}")
        r=run('discount_issue_fixture',pay=pid,hash=h,mode='topup')
        assert r['events'][0]==['denied','discount_wallet_topup_quote_changed'],r
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE wallet_pay_id={pid}")=='0'
        # An unrelated choice whose actual terms did not change remains valid.
        assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup',method='gift_card')['events'][0]==['issue','issued']
        assert not set(choice_context(pid)) & {'wallet_bonus_choices','wallet_bonus'}
        assert run('discount_evidence_fixture',pay=pid,mode='topup',method='gift_card')['events'][0]==['admit',True]
        a=balance();run('settle_fixture',pay=pid);assert balance()==a+100000
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE wallet_pay_id={pid}")=='0'
        sql(f"UPDATE discounts SET amount=25 WHERE id={specific}")
        for method,network in [('bank_transfer',None),('manual_usdt','BEP20')]:
            pid,h,r=draft()
            if method=='bank_transfer':
                r=run('manual_checkout',callback='pm_b_'+h,message_id=current_message(pid))
                assert '125,000' in body(r),r
            else:
                assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup',method=method,network=network)['events'][0]==['issue','issued']
            c=choice_context(pid)
            assert 'wallet_bonus_choices' not in c and c['wallet_bonus']['payment']=={'method':method,'network':network,'network_known':True},c
            assert sql(f"SELECT state FROM discount_redemptions WHERE wallet_pay_id={pid}")=='held'
            sql(f"UPDATE discounts SET is_active=0,amount=30 WHERE id={specific}")
            assert run('discount_evidence_fixture',pay=pid,mode='topup',method=method)['events'][0]==['admit',True]
            a=balance();run('settle_fixture',pay=pid)
            assert balance()==a+125000
            assert run('settle_fixture',pay=pid)['events'][0][1]['credit']['replayed'] and balance()==a+125000
            assert sql(f"SELECT CONCAT(r.state,':',w.delta_toman) FROM discount_redemptions r JOIN wallet_entries w ON w.id=r.wallet_entry_id WHERE r.wallet_pay_id={pid}")=='consumed:25000'
            sql(f"UPDATE discounts SET is_active=1,amount=25 WHERE id={specific}")
        sql(f"UPDATE discounts SET is_active=0 WHERE id={specific}")
        cases.append('method-specific recharge selection admission settlement and replay')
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
        # P6-P8 reuse the explicit working/draft lifecycle and financial
        # projections; no implicit persistence or alternate audience editor.
        def buttons(r):
            return [b['callback_data'] for e in r['events'] if e[0] in ('send','edit') and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        def button_label(r,tail):
            return next(b['text'] for e in r['events'] if e[0] in ('send','edit') and e[2]
                for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row
                if b.get('callback_data','').endswith('_'+tail))
        def admin(**kw):return run('promotion_admin',actor=kw.pop('actor',9001),**kw)
        def click(r,tail):
            group=promotion_section_group(tail)
            if not any(b.endswith('_'+tail) for b in buttons(r)) and group and any(b.endswith('_'+group) for b in buttons(r)):
                r=click(r,group)
            cb=next((b for b in buttons(r) if b.endswith('_'+tail)),None)
            assert cb,(tail,r)
            assert len(cb.encode())<=64,cb
            return admin(callback=cb)
        def route(r,prefix):
            cb=next((b for b in buttons(r) if b.startswith(prefix)),None)
            assert cb,(prefix,r)
            return admin(callback=cb)
        def working():
            return json.loads(sql("SELECT temp FROM users WHERE userid=9001"))
        def field(r,section,name,value,choice=None):
            if any(b.endswith('_home') for b in buttons(r)):r=click(r,'home')
            r=click(r,'section_'+section)
            if section not in ('name','code'):r=click(r,'field_'+name)
            if choice:r=click(r,'choose_'+choice)
            r=admin(text=value)
            return click(r,'home') if any(b.endswith('_home') for b in buttons(r)) else r
        def preview(r,values):
            before=sql("CHECKSUM TABLE discounts,promotion_admin_drafts,discount_redemptions,wallet_entries")
            r=click(r,'preview')
            payload=next(e[1] for e in reversed(r['events']) if e[0] in ('edit','send'))
            assert isinstance(payload,dict) and payload['is_rtl'] and payload['skip_entity_detection'],r
            text=body(r)
            assert all(v in text for v in values),(values,text,r)
            assert sql("CHECKSUM TABLE discounts,promotion_admin_drafts,discount_redemptions,wallet_entries")==before
            return r
        msg=lambda key,**kw:catalog_message('payment.promotions.'+key,**kw)
        def value(key,text):return msg(key)+': '+str(text)
        def preview_sections(r):
            payload=next(e[1] for e in reversed(r['events']) if e[0] in ('edit','send'))
            sections={};heading=None
            for block in payload['blocks']:
                if block['type']=='heading':
                    assert heading is None or sections[heading],payload
                    heading=block['text']
                    assert heading not in sections,payload
                    sections[heading]=[]
                else:
                    assert heading is not None,block
                    sections[heading].append(visible_body(dict(payload,blocks=[block])))
            assert sections and sections[heading],payload
            return {key:'\n'.join(lines) for key,lines in sections.items()}
        def schedule(d):
            date=lambda stamp:datetime.fromtimestamp(stamp,ZoneInfo('Asia/Tehran')).strftime('%Y-%m-%d %H:%M')
            duration=d.get('relative_duration')
            end=msg('guide_no_expiry') if d['end'] is None else date(d['end'])
            if duration is not None:
                unit=86400 if duration%86400==0 else 3600
                end=msg('duration_from_start_days' if unit==86400 else 'duration_from_start_hours',duration=f'{duration//unit:,}')
            return value('start',msg('start_on_activation') if d['start']==0 else date(d['start']))+'\n'+value('end',end)
        def resume_saved(mode,key):
            r=admin(callback='promo'+('Gift' if mode=='gift' else 'Topup')+'Drafts')
            r=click(r,'draft_'+key)
            return click(r,'resume')
        def save(r):
            key=working()['working_key']
            r=click(r,'save')
            assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}' AND state='open'")=='1',r
            return key,r
        def detail(r,mode,id):
            return route(r,f'promoView_{mode}_{id}')
        r=admin(callback='promoHome')
        assert {'promoList_gift_0','promoList_topup_0'}<=set(buttons(r))
        r=admin(callback='promoEdit_gift_0')
        assert catalog_message('payment.promotions.guide_gift_code_input') in body(r),r
        # A coupon and a gift cannot share a live code.
        rule('coupon','ADMIN_COLLISION',100)
        rr=admin(text='ADMIN_COLLISION')
        assert working()['draft']['code']=='',rr
        r=admin(text='ADMIN_GIFT')
        key=working()['working_key']
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0'
        r=field(r,'name','title','Wallet Gift')
        r=click(r,'section_benefits');r=click(r,'field_money')
        assert msg('guide_unset') in body(r) and not any(b.endswith('_choose_percent') for b in buttons(r)),r
        r=click(r,'choose_fixed');r=admin(text='2500');r=click(r,'home')
        r=click(r,'section_limits')
        assert msg('wallet_gift_quota_help') in body(r) and catalog_message('payment.campaigns.quota_help') not in body(r),r
        r=click(r,'home')
        r=field(r,'limits','remaining','2','number')
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0'
        key,r=save(r)
        r=resume_saved('gift',key)
        gift_draft=working()['draft']
        count=int(sql("SELECT COUNT(*) FROM users"))
        r=preview(r,['ADMIN_GIFT','Wallet Gift','2,500','تعداد دریافت قطعی هدیه'])
        gift_view=preview_sections(r)
        assert gift_view[msg('wallet_benefits')]==value('wallet_gift_amount','2,500'+catalog_message('labels.currency_toman_suffix')),gift_view
        assert gift_view[msg('guide_schedule')]==schedule(gift_draft),gift_view
        assert gift_view[msg('wallet_limits')]==catalog_message('payment.campaigns.quota_total')+': 2\n'+value('limit',1),gift_view
        assert gift_view[msg('preview_estimate_title')]==msg('wallet_estimate',count=f'{count:,}')+'\n'+msg('wallet_gift_sample',bonus='2,500'),gift_view
        assert msg('guide_everyone') in gift_view[catalog_message('payment.campaigns.eligibility')],gift_view
        assert value('guide_gift_code','ADMIN_GIFT') in gift_view[msg('preview')] and value('title','Wallet Gift') in gift_view[msg('preview')],gift_view
        assert msg('wallet_topup_benefits') not in gift_view and msg('wallet_topup_limits') not in gift_view,gift_view
        r=click(r,'confirm')
        gid=int(sql("SELECT id FROM discounts WHERE hash_id='ADMIN_GIFT'"))
        assert sql(f'SELECT CONCAT(rule_mode,":",amount,":",can_use,":",is_active) FROM discounts WHERE id={gid}')=='gift:2500:1:1',r
        r=detail(r,'gift',gid)
        assert 'ADMIN_GIFT' in body(r) and 'Wallet Gift' in body(r),r
        assert 'copyHashId'+str(gid) in buttons(r)
        r=route(r,'promoEdit_gift_')
        assert not any(b.endswith('_section_code') for b in buttons(r)),r
        key,r=save(r)
        a=balance();gift('ADMIN_GIFT');assert balance()==a+2500
        r=resume_saved('gift',key)
        r=click(r,'section_limits')
        assert '1' in body(r) and catalog_message('payment.campaigns.quota_available') in body(r),r
        assert msg('wallet_gift_quota_help') in body(r) and msg('wallet_current_quota') in body(r) and msg('wallet_working_quota') in body(r),r
        for key_name in ('quota_live','quota_working','quota_help'):
            assert catalog_message('payment.campaigns.'+key_name) not in body(r),r
        r=click(r,'home')
        r=click(r,'exit')
        r=click(r,'draft_'+key);r=click(r,'delete');r=click(r,'delete_confirm')
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0'
        assert sql(f'SELECT expire_count FROM discounts WHERE id={gid}')=='1'
        r=click(r,'back');r=route(r,'promoSearch_gift');r=admin(text='ADMIN_GIFT')
        assert any(b.startswith('promoO_gift_'+str(gid)+'_') for b in buttons(r)),r
        assert 'copyHashId'+str(gid) in buttons(r)
        r=route(r,'promoWT_'+str(gid)+'_p_')
        assert sql(f'SELECT is_active FROM discounts WHERE id={gid}')=='0'
        r=route(r,'promoWT_'+str(gid)+'_e_')
        assert sql(f'SELECT is_active FROM discounts WHERE id={gid}')=='0'
        r=click(r,'confirm');assert sql(f'SELECT is_active FROM discounts WHERE id={gid}')=='1'
        r=detail(r,'gift',gid)
        r=route(r,'promoAsk_gift_end_');r=route(r,'promoState_end_')
        r=route(r,'promoAsk_gift_archive_');r=route(r,'promoState_archive_')
        assert sql(f'SELECT archived_at IS NOT NULL FROM discounts WHERE id={gid}')=='1'
        assert report(gid)['bonus']==2500
        r=route(r,'promoReport_')
        assert 'گزارش کد هدیه کیف پول' in body(r) and '2,500' in body(r) and 'اصل پرداخت' not in body(r),r
        r=click(r,'filters')
        assert not any(b.endswith(('_field_route','_field_server','_field_plan','_advanced')) for b in buttons(r)),r
        r=click(r,'field_time');r=click(r,'days_7');r=click(r,'result')
        assert '2,500' in body(r) and msg('wallet_report_reset') not in body(r),r
        r=click(r,'reset');assert catalog_message('payment.promotions.wallet_report_reset') in body(r),r
        cases.append('gift guided draft, save/resume, preview, activate, pause, resume, end, archive')
        # Select a real named customer group; its typed condition is owned by P1.
        sql("""INSERT INTO customer_segments(title,definition,revision) VALUES ('Wallet recipients','{"kind":"users","ids":[2001]}',REPEAT('c',32))""")
        sid=int(sql("SELECT id FROM customer_segments WHERE title='Wallet recipients'"))
        r=admin(callback='promoEdit_topup_0');r=admin(text='Wallet Topup')
        assert msg('guide_no_min') not in body(r) and msg('guide_no_cap') not in body(r),r
        r=click(r,'section_benefits')
        assert msg('guide_no_min') in body(r) and msg('guide_no_cap') in body(r),r
        r=click(r,'home')
        r=click(r,'section_benefits');r=click(r,'field_money')
        assert msg('guide_unset') in body(r) and msg('guide_no_discount') not in body(r),r
        assert any(b.endswith('_choose_fixed') for b in buttons(r)),r
        r=click(r,'choose_percent')
        assert msg('wallet_percent') in body(r),r
        r=click(admin(text='25'),'home')
        r=field(r,'benefits','min','50000','number')
        r=field(r,'benefits','cap','15000','number')
        r=click(r,'section_limits')
        assert msg('wallet_topup_quota_help') in body(r) and msg('wallet_priority_note') in body(r),r
        assert catalog_message('payment.campaigns.quota_help') not in body(r),r
        assert button_label(r,'field_priority')==msg('priority'),r
        r=click(r,'home')
        r=field(r,'limits','priority','10')
        r=field(r,'limits','remaining','2','number')
        r=field(r,'limits','limit','1','number')
        r=field(r,'schedule','end','24','hours')
        r=click(r,'section_eligibility')
        assert not any(b.endswith(('_field_audience','_field_routes','_field_servers','_field_categories','_field_plans','_field_stack')) for b in buttons(r)),r
        r=click(r,'toggle_'+str(sid))
        r=click(r,'edit_group_'+str(sid));r=click(r,'name');r=admin(text='Wallet recipients revised')
        r=click(r,'preview');r=click(r,'confirm')
        assert working()['commercial_session'] and working()['guide']['selection']==[sid],r
        assert sql(f"SELECT title FROM customer_segments WHERE id={sid}")=='Wallet recipients revised'
        assert json.loads(sql(f"SELECT definition FROM customer_segments WHERE id={sid}"))=={'kind':'users','ids':[2001]}
        r=click(r,'create_group');r=admin(text='Wallet additional fixture group')
        r=click(r,'preview');r=click(r,'confirm')
        extra=int(sql("SELECT id FROM customer_segments WHERE title='Wallet additional fixture group'"))
        assert set(working()['guide']['selection'])=={sid,extra},r
        r=click(r,'toggle_'+str(extra));r=click(r,'confirm_selection')
        assert working()['draft']['config']['segments']==[sid]
        assert 'audience' not in working()['draft']['config']
        r=click(r,'section_transaction');r=click(r,'field_transaction')
        r=click(r,'metric_replace');r=click(r,'metric_category_commercial')
        r=click(r,'pick_transaction_method');r=click(r,'commercial_toggle_bank_transfer')
        r=click(r,'commercial_confirm')
        method_condition={'kind':'transaction_method','value':['bank_transfer']}
        assert working()['draft']['config']['transaction_conditions']==method_condition
        r=click(r,'return');r=click(r,'home')
        topup_draft=working()['draft']
        r=preview(r,['Wallet Topup','25%','15,000','115,000','Wallet recipients','تعداد دریافت قطعی هدیه'])
        topup_view=preview_sections(r)
        assert topup_view[msg('wallet_topup_benefits')]=='\n'.join([value('wallet_bonus_amount','25%'),value('wallet_min',50000),value('wallet_cap',15000)]),topup_view
        assert topup_view[msg('guide_schedule')]==schedule(topup_draft),topup_view
        assert topup_view[msg('wallet_topup_limits')]=='\n'.join([catalog_message('payment.campaigns.quota_total')+': 2',value('limit',1),value('priority',10)]),topup_view
        assert topup_view[msg('preview_estimate_title')]=='\n'.join([msg('wallet_estimate',count='1'),msg('commercial_preview_note'),msg('wallet_topup_sample',principal='100,000',bonus='15,000',total='115,000'),msg('wallet_priority_note')]),topup_view
        assert msg('preview_any_named_group') in topup_view[catalog_message('payment.campaigns.eligibility')] and 'Wallet recipients revised' in topup_view[catalog_message('payment.campaigns.eligibility')],topup_view
        assert msg('wallet_benefits') not in topup_view and msg('wallet_limits') not in topup_view,topup_view
        r=click(r,'confirm')
        tid=int(sql("SELECT id FROM discounts WHERE title='Wallet Topup'"))
        assert sql(f'SELECT CONCAT(rule_mode,":",type,":",amount,":",is_active,":",min_price,":",max_discount,":",priority,":",expire_count,":",can_use) FROM discounts WHERE id={tid}')=='topup:percent:25:1:50000:15000:10:2:1',r
        r=admin(callback='promoList_topup_0')
        assert [int(b.split('_')[2]) for b in buttons(r) if b.startswith('promoO_topup_')][:2]==[specific,tid],r
        assert not any(b.startswith('copyHashId') for b in buttons(r)),r
        assert json.loads(sql(f"SELECT rule_config FROM discounts WHERE id={tid}"))['transaction_conditions']==method_condition
        cases.append('method-specific recharge shared editor preview and exact saved terms')
        cases.append('top-up guided preview and activation')
        cases.append('rich_wallet_gift_and_topup_mode_specific_terms_and_samples')
        # Saved recharge quota uses the same mode-aware copy and original facts.
        r=route(r,'promoO_topup_'+str(tid)+'_')
        r=route(r,'promoEdit_topup_');r=click(r,'section_limits')
        assert all(msg(k) in body(r) for k in ('wallet_topup_quota_help','wallet_current_quota','wallet_working_quota','wallet_priority_note')),r
        assert all(catalog_message('payment.campaigns.'+k) not in body(r) for k in ('quota_help','quota_live','quota_working')),r
        assert button_label(r,'field_priority')==msg('priority'),r
        r=click(r,'home');r=click(r,'exit')
        # Service-order copy remains unchanged in the shared renderer.
        for mode,initial in [('campaign','Quota wording fixture'),('coupon','QUOTA_COPY_252')]:
            r=admin(callback='promoEdit_'+mode+'_0');r=admin(text=initial)
            r=click(r,'section_limits')
            assert catalog_message('payment.campaigns.quota_help') in body(r),r
            assert not any(msg(k) in body(r) for k in ('wallet_gift_quota_help','wallet_topup_quota_help')),r
            if mode=='campaign':assert button_label(r,'field_priority')==catalog_message('payment.campaigns.set_priority'),r
            r=click(r,'home')
            cb=next(b for b in buttons(r) if b.endswith('_exit'))
            admin(callback=cb);r=admin(callback=cb)
        cases.append('wallet allowance terminology is mode specific for new and saved rules')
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
        assert sql(f'SELECT is_active FROM discounts WHERE id={tid}')=='0'
        r=click(r,'confirm');r=detail(r,'topup',tid)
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
        # Historical membership remains tied to the admitted named group.
        r=click(r,'filters');r=click(r,'field_audience');r=click(r,'pick_inline');r=click(r,'result')
        assert 'اعتبار هدیه ثبت‌شده: 0' in body(r),r
        r=click(r,'filters');r=click(r,'field_audience');r=click(r,'groups');r=click(r,'pick_'+str(sid));r=click(r,'result')
        assert 'اعتبار هدیه ثبت‌شده: 15,000' in body(r),r
        r=click(r,'reset');assert catalog_message('payment.promotions.wallet_report_reset') in body(r),r
        cases.append('guided audience cap priority and limits, pause preserves held invoice, archive preserves report')
        # P8 historical categories include archived rules and maintain search,
        # page and filter state, without requiring activation.
        r=admin(callback='promoList_report_0')
        assert {'promoList_report_campaign_0','promoList_report_coupon_0','promoList_report_gift_0','promoList_report_topup_0','promoReportAds'}<=set(buttons(r)),r
        r=route(r,'promoList_report_gift_')
        r=route(r,'promoSearch_report_gift');r=admin(text='ADMIN_GIFT')
        r=route(r,'promoReport_'+str(gid)+'_')
        r=click(r,'filters');r=click(r,'field_time');r=click(r,'days_7');r=click(r,'result')
        filters=working()['draft']['filter']
        r=click(r,'list')
        assert working()['draft']['query']=='ADMIN_GIFT' and working()['draft']['report_filter']==filters,r
        r=route(r,'promoReport_'+str(gid)+'_')
        assert working()['draft']['filter']==filters,r
        r=click(r,'reset')
        assert working()['draft']['filter']==[]
        r=click(r,'list');r=route(r,'promoList_report_0')
        r=route(r,'promoReportAds')
        assert 'promoList_report_0' in buttons(r),r
        cases.append('historical category reports, search/back/filter persistence, shared advertising history')
        # Discarding dirty working state does not create a durable draft.
        before=sql("CHECKSUM TABLE discounts,promotion_admin_drafts,discount_redemptions,wallet_entries")
        r=admin(callback='promoEdit_gift_0');r=admin(text='DISCARD_ME')
        r=field(r,'benefits','money','1000','fixed')
        cb=next(b for b in buttons(r) if b.endswith('_exit'))
        admin(callback=cb)
        assert working()['draft']['code']=='DISCARD_ME',r
        r=admin(callback=cb)
        assert sql("CHECKSUM TABLE discounts,promotion_admin_drafts,discount_redemptions,wallet_entries")==before,r
        admin(callback=cb)
        assert sql("CHECKSUM TABLE discounts,promotion_admin_drafts,discount_redemptions,wallet_entries")==before
        assert report(gid)['bonus']==2500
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
        # Legacy conditions remain mandatory when there is no named group;
        # selection and its read-only projection must agree with admission.
        # Exercise both date representations and both explicit end choices.
        def policy(id,mode,uid,clock):
            return run('wallet_promotion_policy_fixture',actor=uid,rule=id,mode=mode,clock=clock)['events']==[['eligible',True]]
        def open_legacy(mode,id):
            r=admin(callback='promoView_'+mode+'_'+str(id))
            return route(r,'promoEdit_'+mode+'_')
        for mode,ending,classification,inline,named in [
            ('gift','exact',True,True,False),
            ('gift','unlimited',False,True,True),
            ('topup','exact',True,False,False),
            ('topup','unlimited',True,True,True),
        ]:
            code='LEGACY_'+mode.upper()+'_'+ending.upper()
            legacy=rule(mode,code,1000,quota=3,limit=2,priority=100)
            expiry=int(time.time())+86400
            later=(expiry+86400)//60*60
            raw_end=later if mode=='topup' else None
            config={}
            if inline:config['audience']={'kind':'users','ids':[2001,2002] if classification else [2001]}
            if named:config['segments']=[extra]
            legacy_type='user' if classification else 'all'
            legacy_user=2001 if classification else 0
            sql(f"UPDATE discounts SET rule_config='{json.dumps(config,separators=(',',':'))}',audience_type='{legacy_type}',audience_user_id={legacy_user if classification else 'NULL'},expire_date={expiry},ends_at={raw_end if raw_end is not None else 'NULL'} WHERE id={legacy}")
            raw=sql(f"SELECT CONCAT_WS(':',audience_type,COALESCE(audience_user_id,0),expire_date,COALESCE(ends_at,'NULL'),expire_count,can_use) FROM discounts WHERE id={legacy}")
            assert raw==f'{legacy_type}:{legacy_user}:{expiry}:{raw_end if raw_end is not None else "NULL"}:3:2'
            assert policy(legacy,mode,2001,expiry-1) and not policy(legacy,mode,2001,expiry)
            assert not policy(legacy,mode,2002,expiry-1)
            r=open_legacy(mode,legacy)
            assert msg('wallet_retained_conditions') in body(r),r
            if not named:assert msg('wallet_no_group_condition') in body(r),r
            r=click(r,'section_eligibility')
            def inspect_selection(r,with_group):
                assert msg('wallet_retained_conditions') in body(r) and '2001' in body(r),r
                assert msg('wallet_named_group_help') in body(r),r
                assert catalog_message('payment.campaigns.all_customers') not in body(r),r
                assert button_label(r,'all')==('⬜ ' if with_group else '✅ ')+msg('wallet_no_group_condition'),r
                if with_group:assert 'Wallet additional fixture group' in body(r),r
                else:assert msg('wallet_no_group_condition') in body(r),r
            inspect_selection(r,named)
            r=click(r,'all' if named else 'toggle_'+str(extra))
            inspect_selection(r,not named)
            # Back discards the pending named-group change, not the predicates.
            r=click(r,'return')
            assert working()['draft']['config']==(config or []),r
            r=field(r,'name','title','Retained legacy '+code)
            r=preview(r,[code,'Retained legacy '+code])
            r=click(r,'confirm')
            assert sql(f"SELECT CONCAT_WS(':',audience_type,COALESCE(audience_user_id,0),expire_date,COALESCE(ends_at,'NULL'),expire_count,can_use) FROM discounts WHERE id={legacy}")==raw,r
            assert json.loads(sql(f"SELECT rule_config FROM discounts WHERE id={legacy}"))==(config or []),r
            # Admit through the real customer flow before the schedule edit.
            if mode=='gift':
                a=balance(2002);gift(code,2002);assert balance(2002)==a
                a=balance();gift(code);assert balance()==a+1000
                original_report=report(legacy)
            else:
                _,_,quote=draft(2002)
                assert '105,000' in body(quote) and '101,000' not in body(quote),quote
                pid,h,quote=draft()
                assert '101,000' in body(quote),quote
                assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
                assert sql(f"SELECT discount_id FROM discount_redemptions WHERE wallet_pay_id={pid}")==str(legacy)
            evidence=sql(f"SELECT id,state,wallet_facts,COALESCE(wallet_entry_id,0) FROM discount_redemptions WHERE discount_id={legacy} ORDER BY id")
            assert evidence
            r=open_legacy(mode,legacy)
            if ending=='exact':
                end_label=datetime.fromtimestamp(later,ZoneInfo('Asia/Tehran')).strftime('%Y-%m-%d %H:%M')
                r=field(r,'schedule','end',end_label,'exact')
            else:
                end_label=msg('guide_no_expiry')
                r=click(r,'section_schedule');r=click(r,'field_end');r=click(r,'choose_unlimited')
                r=click(r,'home')
            r=preview(r,[code,end_label])
            # The confirmed effective date must not be clamped to expire_date.
            assert value('end',end_label) in preview_sections(r)[msg('guide_schedule')],r
            assert sql(f"SELECT expire_date FROM discounts WHERE id={legacy}")==str(expiry)
            r=click(r,'confirm')
            expected_end=str(later) if ending=='exact' else 'NULL'
            assert sql(f"SELECT CONCAT_WS(':',expire_date,COALESCE(ends_at,'NULL')) FROM discounts WHERE id={legacy}")=='0:'+expected_end,r
            assert json.loads(sql(f"SELECT rule_config FROM discounts WHERE id={legacy}"))==(config or []),r
            assert sql(f"SELECT id,state,wallet_facts,COALESCE(wallet_entry_id,0) FROM discount_redemptions WHERE discount_id={legacy} ORDER BY id")==evidence
            r=detail(r,mode,legacy)
            assert value('end',end_label) in body(r),r
            assert policy(legacy,mode,2001,expiry+1)
            assert not policy(legacy,mode,2002,expiry+1)
            assert policy(legacy,mode,2001,later-1)
            assert policy(legacy,mode,2001,later)==(ending=='unlimited')
            if mode=='gift':
                assert report(legacy)==original_report
            else:
                a=balance()
                assert run('discount_evidence_fixture',pay=pid,mode='topup')['events'][0]==['admit',True]
                run('settle_fixture',pay=pid)
                assert balance()==a+101000
                assert run('settle_fixture',pay=pid)['events'][0][1]['credit']['replayed'] and balance()==a+101000
                rep=report(legacy)
                assert (rep['principal'],rep['bonus'],rep['paid_count'])==(100000,1000,1),rep
                sql(f"UPDATE discounts SET is_active=0 WHERE id={legacy}")
        cases.append('legacy inline/classification and raw schedule retained; eligibility not broadened')
        cases.append('explicit legacy wallet expiry replacement agrees with preview, saved policy and admitted evidence')

        # Inline references in Wallet benefits are required conditions,
        # distinct from the optional top-level named-group OR attribution.
        def new_group(title,definition):
            sql(f"INSERT INTO customer_segments(title,definition,revision) VALUES ('{title}','{json.dumps(definition,separators=(',',':'))}',REPEAT('e',32))")
            return int(sql(f"SELECT id FROM customer_segments WHERE title='{title}'"))
        leaf_definition={'kind':'users','ids':[2002]}
        leaf=new_group('Wallet inline leaf',leaf_definition)
        parent_definition={'kind':'segment_ref','segments':[leaf]}
        parent=new_group('Wallet inline parent',parent_definition)
        inline={'kind':'all','conditions':[{'kind':'users','ids':[2001,2002]},dict(parent_definition,segments=[parent],negated=True)]}
        graph={'kind':'segment_frozen','root':inline,'groups':{str(leaf):leaf_definition,str(parent):parent_definition}}
        config={'audience':inline,'segments':[sid]}
        originals=[]
        for mode,code in [('gift','INLINE_GRAPH_GIFT'),('topup','topup:inline-graph')]:
            rid=rule(mode,code,1000,quota=3,limit=2,priority=1000)
            sql(f"UPDATE discounts SET rule_config='{json.dumps(config,separators=(',',':'))}' WHERE id={rid}")
            clock=int(time.time())
            admitted=run('wallet_promotion_policy_fixture',actor=2001,rule=rid,mode=mode,clock=clock,evidence=[leaf,parent])['events']
            assert admitted[0]==['eligible',True] and admitted[1][0]=='fact',admitted
            fact,revisions=admitted[1][1:]
            assert fact['audience']['inline_definition']==graph and fact['audience']['inline_dependencies']==revisions,fact
            assert fact['audience']['inline'] is True and len(fact['segments'])==1 and fact['segments'][0]['id']==sid,fact
            assert fact['audience']['segments']==[{'id':sid,'revision':fact['segments'][0]['revision']}],fact
            assert not policy(rid,mode,2002,clock)
            if mode=='gift':
                a=balance();gift(code);assert balance()==a+1000
                pid=None
            else:
                pid,h,quote=draft()
                assert '101,000' in body(quote),quote
                assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
            raw=sql(f"SELECT wallet_facts FROM discount_redemptions WHERE discount_id={rid}")
            assert json.loads(raw)==fact,(mode,json.loads(raw),fact)
            originals.append((mode,rid,pid,raw))
        # The original claim and held top-up must not follow later group edits.
        sql(f"""UPDATE customer_segments SET definition='{{"kind":"users","ids":[2001]}}' WHERE id={leaf}""")
        assert all(not policy(rid,mode,2001,int(time.time())) for mode,rid,_,_ in originals)
        sql(f"UPDATE customer_segments SET archived_at=UTC_TIMESTAMP(6) WHERE id={leaf}")
        assert all(not policy(rid,mode,2001,int(time.time())) for mode,rid,_,_ in originals)
        for mode,rid,pid,raw in originals:
            if mode=='topup':
                a=balance()
                assert run('discount_evidence_fixture',pay=pid,mode='topup')['events'][0]==['admit',True]
                run('settle_fixture',pay=pid)
                assert balance()==a+101000
                assert run('settle_fixture',pay=pid)['events'][0][1]['credit']['replayed'] and balance()==a+101000
            assert sql(f"SELECT wallet_facts FROM discount_redemptions WHERE discount_id={rid}")==raw
            assert sql(f"SELECT state FROM discount_redemptions WHERE discount_id={rid}")=='consumed'
            sql(f"UPDATE discounts SET is_active=0 WHERE id={rid}")
        cases.append('wallet_inline_reference_graph_revision_original_gift_and_topup')

        # The same tier model credits only the highest qualifying benefit
        # on the verified principal, never the sum of the earlier tiers.
        rid=rule('topup','topup:tier',0,quota=4,limit=-1,priority=30000)
        pattern=dict(kind='tiers',metric='price',maximum=200000,tiers=[
            dict(threshold=50000,effects=dict(money=dict(type='amount',amount=1000))),
            dict(threshold=100000,effects=dict(money=dict(type='percent',amount=20,cap=15000))),
            dict(threshold=150000,effects=dict(money=dict(type='amount',amount=25000)))])
        cfg=dict(benefit_pattern=pattern)
        sql(f"UPDATE discounts SET rule_config='{json.dumps(cfg)}' WHERE id={rid}")
        pid,h,r=draft()
        assert '115,000' in body(r),r
        assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup')['events'][0]==['issue','issued']
        original=json.loads(sql(f"SELECT wallet_facts FROM discount_redemptions WHERE wallet_pay_id={pid}"))
        assert original['pattern']['threshold']==100000 and original['bonus']==15000,original
        sql(f"UPDATE discounts SET is_active=0 WHERE id={rid}")
        assert run('discount_evidence_fixture',pay=pid,mode='topup')['events'][0]==['admit',True]
        before=balance();run('settle_fixture',pay=pid)
        assert balance()==before+115000
        assert run('settle_fixture',pay=pid)['events'][0][1]['credit']['replayed'] and balance()==before+115000
        assert json.loads(sql(f"SELECT wallet_facts FROM discount_redemptions WHERE wallet_pay_id={pid}"))==original
        cases.append('tiered topup highest threshold capped original principal and replay')

        # A fresh customer has exactly zero verified recharge history.
        # The pending principal is not part of its own retained basis.
        uid=29401
        sql(f"INSERT INTO users(userid,name,username,wallet,date,isAdmin,first_start) VALUES ({uid},'History fixture','history_fixture',1000000,'1700000000',0,'sent')")
        rid=rule('topup','topup:history-tier',0,quota=-1,limit=-1,priority=40000)
        cfg=dict(benefit_pattern=dict(kind='tiers',metric='history',
            history=dict(kind='activity',metrics=['credited_topup'],measure='sum'),
            tiers=[dict(threshold=0,effects=dict(money=dict(type='amount',amount=1000))),
                   dict(threshold=100000,effects=dict(money=dict(type='percent',amount=20,cap=15000)))]))
        sql(f"UPDATE discounts SET rule_config='{json.dumps(cfg)}' WHERE id={rid}")
        # Existing fixture settlement owner is 2001, so use an exact
        # original payment belonging to the new customer only through
        # the fixture's actor-bound command path.
        pid,h,r=draft(uid)
        assert '101,000' in body(r),r
        assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup',actor=uid)['events'][0]==['issue','issued']
        original=json.loads(sql(f"SELECT wallet_facts FROM discount_redemptions WHERE wallet_pay_id={pid}"))
        assert original['pattern']['value']==0 and original['bonus']==1000,original
        sql(f"UPDATE discounts SET is_active=0 WHERE id={rid}")
        assert run('discount_evidence_fixture',pay=pid,mode='topup',actor=uid)['events'][0]==['admit',True]
        before=balance(uid);run('settle_fixture',pay=pid,actor=uid)
        assert balance(uid)==before+101000
        assert run('settle_fixture',pay=pid,actor=uid)['events'][0][1]['credit']['replayed'] and balance(uid)==before+101000
        sql(f"UPDATE discounts SET is_active=1 WHERE id={rid}")
        pid2,h2,r=draft(uid)
        assert '115,000' in body(r),r
        assert run('discount_issue_fixture',pay=pid2,hash=h2,mode='topup',actor=uid)['events'][0]==['issue','issued']
        next_fact=json.loads(sql(f"SELECT wallet_facts FROM discount_redemptions WHERE wallet_pay_id={pid2}"))
        assert next_fact['pattern']['value']==100000 and next_fact['bonus']==15000,next_fact
        sql(f"UPDATE discounts SET is_active=0 WHERE id={rid}")
        cases.append('historical topup tier original verified principal only and frozen replay')

        # Explicit one-per-lifetime rule: the original verified principal
        # earns its key only after credit; expiry releases it for a retry.
        uid=29402
        sql(f"INSERT INTO users(userid,name,username,wallet,date,isAdmin,first_start) VALUES ({uid},'Milestone fixture','milestone_fixture',1000000,'1700000000',0,'sent')")
        rid=rule('topup','topup:milestone',0,quota=-1,limit=-1,priority=40001)
        cfg=dict(benefit_pattern=dict(kind='tiers',metric='history',candidate=True,cadence=dict(kind='once'),
            history=dict(kind='activity',metrics=['credited_topup'],measure='count'),
            tiers=[dict(threshold=1,effects=dict(money=dict(type='amount',amount=9000)))]))
        sql(f"UPDATE discounts SET rule_config='{json.dumps(cfg)}' WHERE id={rid}")
        pid,h,r=draft(uid)
        assert '109,000' in body(r),r
        assert run('discount_issue_fixture',pay=pid,hash=h,mode='topup',actor=uid)['events'][0]==['issue','issued']
        key=sql(f"SELECT award_key FROM discount_redemptions WHERE wallet_pay_id={pid}")
        assert len(key)==64 and sql(f"SELECT CONCAT(state,':',award_state,':',award_active_key) FROM discount_redemptions WHERE wallet_pay_id={pid}")=='held:reserved:'+key
        pid2,h2,r=draft(uid)
        assert '109,000' not in body(r),r
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={rid}")=='1'
        deadline=int(sql(f'SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={pid}'))
        assert run('discount_expire_fixture',pay=pid,clock=deadline+100,actor=uid)['events'][0]==['expire',True]
        assert sql(f"SELECT CONCAT(state,':',award_state,':',award_active_key IS NULL) FROM discount_redemptions WHERE wallet_pay_id={pid}")=='released:released:1'
        pid3,h3,r=draft(uid)
        assert '109,000' in body(r),r
        assert run('discount_issue_fixture',pay=pid3,hash=h3,mode='topup',actor=uid)['events'][0]==['issue','issued']
        assert sql(f"SELECT award_key FROM discount_redemptions WHERE wallet_pay_id={pid3}")==key
        original=json.loads(sql(f"SELECT wallet_facts FROM discount_redemptions WHERE wallet_pay_id={pid3}"))
        assert original['pattern']['value']==1 and original['award']['milestone']=='once'
        sql(f"UPDATE discounts SET rule_config=JSON_SET(rule_config,'$.benefit_pattern.tiers[0].effects.money.amount',9900),is_active=0 WHERE id={rid}")
        a=balance(uid)
        assert run('discount_evidence_fixture',pay=pid3,mode='topup',actor=uid)['events'][0]==['admit',True]
        run('settle_fixture',pay=pid3,actor=uid)
        assert balance(uid)==a+109000
        assert run('settle_fixture',pay=pid3,actor=uid)['events'][0][1]['credit']['replayed']
        assert balance(uid)==a+109000
        assert sql(f"SELECT CONCAT(state,':',award_state,':',award_active_key) FROM discount_redemptions WHERE wallet_pay_id={pid3}")=='consumed:earned:'+key
        sql(f"UPDATE discounts SET is_active=1 WHERE id={rid}")
        _,_,r=draft(uid);assert '109,900' not in body(r),r
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={rid} AND award_active_key IS NOT NULL")=='1'
        sql(f"UPDATE discounts SET is_active=0 WHERE id={rid}")
        cases.append('topup_candidate_once_release_retry_earn_and_replay')

        # One more-than-page historical list exercises native paging, archived
        # search by numeric ID, and report Back from the selected list cursor.
        for n in range(23):
            rid=rule('gift',f'HISTORY_{n:02d}',100)
            sql(f"UPDATE discounts SET is_active=0,ended_at=UTC_TIMESTAMP(6),archived_at=UTC_TIMESTAMP(6) WHERE id={rid}")
        r=admin(callback='promoList_report_gift_0')
        assert len([b for b in buttons(r) if b.startswith('promoReport_')])==20,r
        r=route(r,'promoSearchPage_')
        assert working()['draft']['page']==2,r
        item=next(b for b in buttons(r) if b.startswith('promoReport_'))
        r=admin(callback=item);r=click(r,'list')
        assert working()['draft']['page']==2 and item.split('_')[1] in ' '.join(buttons(r)),r
        r=route(r,'promoSearch_report_gift');r=admin(text=str(rid))
        assert len([b for b in buttons(r) if b.startswith('promoReport_')])==1,r
        r=route(r,'promoReport_'+str(rid)+'_')
        assert 'HISTORY_22' in body(r),r
        cases.append('historical pagination, exact numeric search and report return context')
        return cases
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run-disposable',action='store_true',required=True);p.add_argument('--report',type=Path);args=p.parse_args()
    cases=exercise()
    result={'complete':True,'status':'PASS','cases':len(cases),'scenarios':cases,'external_requests':0}
    if args.report:args.report.write_text(json.dumps(result))
    print(json.dumps(result))
