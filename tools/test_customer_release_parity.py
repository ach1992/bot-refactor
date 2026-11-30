#!/usr/bin/env python3
"""Comparative synthetic customer task traces against the published v0.12.7.

One common recording driver, exact source/schema per revision, separate
socket-only databases and owned loopback Native reads. This is a focused
customer matrix, not full official Telegram or deployed provider acceptance.
No external requests or live data.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime
from zoneinfo import ZoneInfo
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import time

import database_fixture as owned
from test_current_customer_routes import DRIVER, ROOT, DB

# A third distinct historical Native identity permits day admission without
# sharing the outstanding volume/renewal operation. Both revisions use it.
DRIVER=DRIVER.replace("$remote=$recorded?12347:($trial?12346:12345);", "$extra=(bool)($spec['extra_order']??false);if ($extra) $remark='fixture-extra';$remote=$extra?12348:($recorded?12347:($trial?12346:12345));").replace("VALUES ('fixture-recorded-buy',?,'BUY_SUB'", "VALUES ('{$remark}-buy',?,'BUY_SUB'").replace("str_repeat($recorded?'d':($trial?'c':'b'),32)", "str_repeat($extra?'e':($recorded?'d':($trial?'c':'b')),32)")
from test_post_v9_pasarguard_client import panel, USER

BASE = "a29efb2fecf6d5f46ad9b3d79996cab94e0478e1"
BASE_TAG = "v0.12.7"

STATE = dict(sellState='on', walletState='on', remark='digits',
             agencyState='on', agencyPlanDiscount='off',
             plandelkhahState='on', gbPrice=10, dayPrice=20,
             individualExistence='on', renewAccountState='on',
             increaseTimeState='on', increaseVolumeState='on',
             cartToCartState='on', giftCardState='on', manualUsdtState='on',
             zarinpal='on', nextpay='on', nowPaymentOther='on',
             nowPaymentWallet='on')
KEYS = dict(bankAccount='fixture-bank', holderName='fixture-holder',
            giftCardUrl='https://fixture.invalid/gift',
            manualUsdtWalletBEP20='0x'+'a'*40, manualUsdtRateToman='1000',
            zarinpal='fixture-merchant', nextpay='fixture-merchant',
            nowpayment='fixture-merchant')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT).decode().strip()


def seed(sql):
    for ident, kind, value in [(1, 'BOT_STATES', STATE), (2, 'PAYMENT_KEYS', KEYS)]:
        sql(f"INSERT INTO setting(id,type,value) VALUES ({ident},'{kind}','{json.dumps(value)}')")
    for uid, agent in [(2001, 0), (2002, 1)]:
        sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000',0,{agent},'{{\"normal\":0}}','sent')")
    sql("INSERT INTO server_categories(id,title,parent,active) VALUES (1,'Category',0,1)")
    sql("INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (2,'Server 2','100','fixture','',1,1)")
    sql("INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled) VALUES (2,'https://fixture.invalid','pasarguard','fixture','fixture',2,REPEAT('a',32),'5.5.1',1)")
    sql("INSERT INTO server_plans(id,catid,server_id,title,days,volume,price,descr,active,date,provider_group_ids) VALUES (7,1,2,'Plan 7',30,2,100,'description',1,'fixture','[1]')")


def buttons(result):
    out = []
    for e in result['events']:
        if e[0] == 'menu':
            markup = e[1]
        elif e[0] in ('send','edit','photo') and len(e)>2:
            markup = e[2]
        else:
            continue
        if markup:
            out += [b.get('callback_data','') for row in json.loads(markup).get('inline_keyboard',[]) for b in row]
    return out


def exercise(root, journey="commerce"):
    with owned.owned_database(root/'database/current-schema.sql') as (w, env), panel() as (native, url):
        def sql(q):
            return owned.sql_command(w, env, q, DB).strip()
        seed(sql)
        sql(f"UPDATE server_config SET panel_url='{url}',password='fixture-private-key' WHERE id=2")
        sql("UPDATE setting SET value=JSON_SET(value,'$.renewAutoState','on') WHERE type='BOT_STATES'")
        sql("INSERT INTO increase_day(id,volume,price) VALUES (11,7,70); INSERT INTO increase_plan(id,volume,price) VALUES (12,3,90)")
        native.allowed_group_ids=[1];native.available_group_ids=[1]
        def peer(order,recorded=False,extra=False):
            native.user=copy.deepcopy(USER)
            native.user.update(id=12348 if extra else (12347 if recorded else 12345),
                username='fixture-extra' if extra else ('fixture-recorded' if recorded else 'fixture-linked'),
                created_at='2026-01-01T00:00:00Z',
                note='achbot:v1:'+('e' if extra else ('d' if recorded else 'b'))*32,group_ids=[1])
            assert sql(f"SELECT remark FROM orders_list WHERE id={order}")==native.user['username']
        assert sql("SELECT COUNT(*) FROM discounts") == '0'
        driver = w/'customer-parity.php'
        driver.write_text(DRIVER)
        trace = {}
        raw = {}
        started = int(time.time())
        sequence = 0

        def normalize(value, hashes, receipt, deadlines, recovery):
            if isinstance(value, str):
                for opaque, identity in hashes.items():
                    # These are exact real generated payment hashes from
                    # THIS fixture, not a regexp that hides arbitrary changes.
                    value = value.replace(opaque, identity)
                for deadline, duration in deadlines.items():
                    value=value.replace(deadline,f'<invoice-deadline:{duration}s>')
                value=re.sub(r"rv_([0-9]+)(?![0-9])",lambda m: recovery.get(m[1],m[0]),value)
                if receipt:
                    nonce, clock, payment = receipt
                    value=value.replace('rcg_'+nonce, 'rcg_<receipt:'+payment+'>')
                    if value.startswith('receipt:'):
                        value=value.replace(':'+nonce+':', ':<receipt:'+payment+'>:')
                        parts=value.split(':')
                        # The normalized pay/receipt identities contain colons.
                        if parts[-2]==clock:
                            parts[-2]='<fixture-clock>'
                        value=':'.join(parts)
                if value.startswith('achbotWalletTopup:'):
                    pieces=value.split(':')
                    if len(pieces)==5 and pieces[-1].isdigit() and started<=int(pieces[-1])<=int(time.time()):
                        pieces[-1]='<fixture-clock>'
                        value=':'.join(pieces)
                return value
            if isinstance(value, list):
                return [normalize(v, hashes, receipt, deadlines, recovery) for v in value]
            if isinstance(value, dict):
                return {k:normalize(v, hashes, receipt, deadlines, recovery) for k,v in value.items()}
            return value

        def run(label, op, *, expect=None, native_call=False, **kw):
            nonlocal sequence
            sequence += 1
            spec=dict(op=op, update_id=100000+sequence,
                      message_id=200+sequence*10, sent_id=201+sequence*10,
                      record_delete=True, fixture_mt_seed=73021+sequence)
            spec.update(kw)
            disabled='fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open'
            spec['fixture_native_loopback']=url
            if native_call:
                spec['fixture_native_http_enabled']=True
            else:
                disabled='curl_exec,'+disabled
            php=['php'] if op!='browser_issue' else ['php','-n']+[a for ext in ('mysqlnd','mysqli','mbstring','ctype','iconv','tokenizer') for a in ('-d','extension='+ext)]
            cmd=php+['-d','allow_url_fopen=0','-d','disable_functions='+disabled,
                 str(driver),str(root),str(w/'mysql.sock'),DB,json.dumps(spec)]
            result=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=20)
            # The real outbox records a confirmed synthetic transport result.
            # Only that exact informational event is expected here; never
            # hide warnings, failures, or an unconfirmed dispatch.
            logs=[]
            for line in result.stderr.splitlines():
                if not line.startswith('[AChBot] '): break
                event=json.loads(line[9:])
                if (op!='dispatch_fixture' or event.get('event')!='achbot.delivery.followup_result' or
                    event.get('level')!='info' or event.get('state')!='acknowledged' or
                    event.get('result')!='acknowledged' or event.get('followup_id')!=spec['intent']): break
                logs.append(line)
            if result.returncode or len(logs)!=len(result.stderr.splitlines()):
                raise RuntimeError(f'{label}: {result.returncode}: {result.stderr[-1600:]} {result.stdout[-1000:]}')
            data=json.loads(result.stdout)
            if expect is not None:
                assert expect in buttons(data), (label,data)
            # Retain full raw event traces and exact durable projections.
            hashes={h:f'<pay:{ident}>' for ident,h in (r.split('\t') for r in sql('SELECT id,hash_id FROM pays ORDER BY id').splitlines())}
            durable={
                'wallets':sql('SELECT userid,wallet FROM users ORDER BY userid'),
                'pays':sql('SELECT id,user_id,type,plan_id,server_id,order_id,volume,day,price,state,agent_count FROM pays ORDER BY id'),
                'attempts':sql('SELECT pay_row_id,provider,stage,local_amount_toman,quote_amount,quote_currency,service_operation_id,wallet_credit_entry_id,wallet_funding_result,invoice_expires_at-UNIX_TIMESTAMP(created_at) FROM payment_attempts ORDER BY id'),
                'operations':sql('SELECT id,userid,kind,stage,price_toman FROM service_operations ORDER BY id'),
                'orders':sql('SELECT id,userid,fileid,server_id,remark,autoRenew,status FROM orders_list ORDER BY id'),
                'ledger':sql('SELECT source_kind,source_ref,leg,userid,delta_toman,balance_before,balance_after FROM wallet_entries ORDER BY id'),
            }
            receipt=None
            step=data['user']['step']
            if step.startswith('receipt:'):
                m=re.fullmatch(r'receipt:([^:]+):([a-f0-9]{16}):(\d+):(\d+):(\d+)',step)
                assert m and m[1] in hashes and started<=int(m[4])<=int(time.time()),step
                assert int(m[3])==spec['update_id'] and int(m[5])==spec['sent_id'],step
                assert 'rcg_'+m[2] in buttons(data),data
                receipt=(m[2],m[4],hashes[m[1]].removeprefix('<pay:').removesuffix('>'))
            deadlines={}
            for row in sql('SELECT invoice_expires_at,invoice_expires_at-UNIX_TIMESTAMP(created_at) FROM payment_attempts WHERE invoice_expires_at IS NOT NULL').splitlines():
                epoch,duration=map(int,row.split('\t'))
                assert duration==21600,(epoch,duration)
                stamp=datetime.fromtimestamp(epoch,ZoneInfo('Asia/Tehran')).strftime('%Y-%m-%d %H:%M')+' (IR)'
                deadlines[stamp]=duration
            if label=='topup_bank_invoice':
                row=sql("SELECT local_amount_toman,quote_amount FROM payment_attempts WHERE provider='bank_transfer' ORDER BY id DESC LIMIT 1")
                principal,quote=row.split('\t')
                from decimal import Decimal
                payable=int(Decimal(quote))
                assert Decimal(quote)==payable
                assert int(principal)==100000 and 100<=payable-int(principal)<=999 and payable%10!=0,row
                body=data['events'][0][1]
                assert f'<code>{payable:,}</code>' in body and f'<code>{payable*10:,}</code>' in body
                assert any(stamp in body for stamp in deadlines),body
            raw[label]={'response':data,'durable':durable}
            recovery={}
            counts={}
            for ident,pay in (row.split('\t') for row in sql("SELECT id,pay_row_id FROM payment_message_refs WHERE purpose IN ('cancelled','cancel_keys') ORDER BY pay_row_id,id").splitlines()):
                counts[pay]=counts.get(pay,0)+1
                recovery[ident]=f'rv_<receipt-recovery:{pay}:{counts[pay]}>'
            trace[label]=normalize(raw[label],hashes,receipt,deadlines,recovery)
            return data

        def latest(uid=2001):
            ident,h=sql(f'SELECT id,hash_id FROM pays WHERE user_id={uid} ORDER BY id DESC LIMIT 1').split('\t')
            return int(ident),h

        def current_message(pid):
            return int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))

        if journey=='hosted':
            # Use the existing actual browser controller and deterministic
            # merchant seam. No request leaves the isolated fixture.
            r=run('hosted_buy','standard',callback='selectPlan7_1_none')
            pid,h=latest();mid=current_message(pid)
            r=run('hosted_issue','browser_issue',pay=pid,hash=h)
            assert r['http']==302 and ['merchant',100] in r['events'],r
            assert sql(f"SELECT provider,stage FROM payment_attempts WHERE pay_row_id={pid}")=='zarinpal\tpending'
            r=run('hosted_replay','browser_issue',pay=pid,hash=h)
            assert r['http']==302 and not any(e[0]=='merchant' for e in r['events']),r
            run('hosted_status','payment_status',callback='ps_'+h,message_id=mid)
            return trace,raw,{"requests":len(native.trace),"read_only":all(req[0]=="GET" for req in native.trace)}
        if journey=='recovery':
            r=run('recovery_topup_menu','wallet_recharge',callback='increaseMyWallet',expect='increaseWallet_100000')
            run('recovery_topup_amount','wallet_recharge',callback='increaseWallet_100000',message_id=int(r['user']['step'].split(':')[3]))
            pid,h=latest();mid=current_message(pid)
            run('recovery_bank_invoice','manual_checkout',callback='pm_b_'+h,message_id=mid,expect='rs_'+h)
            r=run('recovery_receipt_open','manual_checkout',callback='rs_'+h,message_id=mid)
            step=r['user']['step'].split(':')
            closed=run('recovery_receipt_cancel','manual_checkout',callback='rcg_'+step[2],message_id=int(step[-1]))
            rv=next(b for b in buttons(closed) if b.startswith('rv_'))
            run('recovery_status','payment_status',callback='ps_'+h,message_id=mid)
            recovery_mid=int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND purpose IN ('recovery','recover_edit') AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))
            r=run('recovery_receipt_reopen','manual_checkout',callback=rv,message_id=recovery_mid)
            assert r['user']['step'].startswith('receipt:'),r
            step=r['user']['step'].split(':')
            run('recovery_receipt_recancel','manual_checkout',callback='rcg_'+step[2],message_id=int(step[-1]))
            # Existing support navigation and cancel (no staff notification).
            sql("INSERT INTO setting(id,type,value) VALUES (100,'TICKETS_CATEGORY','Fixture support')")
            run('support_home','ticket',callback='supportSection',expect='usersNewTicket')
            run('support_categories','ticket',callback='usersNewTicket',expect='supportCat100')
            run('support_title_prompt','ticket',callback='supportCat100')
            r=run('support_cancel','ticket',text='❌ لغو عملیات')
            assert r['user']['step']=='none',r
            run('support_open','ticket',callback='usersOpenTickets')
            run('support_all','ticket',callback='userAllTickets')
            return trace, raw, {"requests":len(native.trace),"read_only":all(req[0]=="GET" for req in native.trace)}

        run('home','menu',expect='buySubscription')
        run('agent_home','menu',actor=2002,expect='agentOneBuy')
        run('profile','profile',callback='myInfo',expect='transferMyWallet')
        run('purchase_entry','entry',callback='buySubscription',expect='selectServer2_none')
        run('purchase_server','catalogue',callback='selectServer2_none',expect='selectCategory1_2_none')
        run('purchase_category','catalogue',callback='selectCategory1_2_none',expect='selectPlan7_1_none')
        r=run('purchase_quote','standard',callback='selectPlan7_1_none')
        pid,h=latest()
        assert 'pw_'+h in buttons(r)
        run('purchase_fund','wallet',hash=h)
        assert sql(f'SELECT state FROM pays WHERE id={pid}')=='paid_with_wallet'
        run('purchase_replay','wallet',hash=h)
        run('agent_entry','entry',actor=2002,callback='agentOneBuy',expect='selectServer2_one')
        run('agent_quote','standard',actor=2002,callback='selectPlan7_1_one')
        run('bulk_quantity','standard',actor=2002,callback='selectPlan7_1_much')
        run('bulk_quote','standard',actor=2002,text='3')
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_none' WHERE userid=2001")
        run('custom_quote','catalogue',text='custom12345')
        oid=run('existing_order_fixture','seed_order')['events'][0][1]
        peer(oid)
        run('subscriptions','shortcut',text='/mysubs',expect=f'orderDetails{oid}')
        detail=run('native_subscription_detail','native_detail',order=oid,native_call=True)
        assert {f'{prefix}{oid}' for prefix in ('renewAccountAsk','increaseADay','increaseAVolume','toggleAutoRenew')} <= set(buttons(detail)),detail
        run('native_auto_renew_enable','native_auto_renew',callback=f'toggleAutoRenew{oid}',native_call=True)
        assert sql(f"SELECT autoRenew FROM orders_list WHERE id={oid}")=='on'
        run('native_auto_renew_disable','native_auto_renew',callback=f'toggleAutoRenew{oid}',native_call=True)
        assert sql(f"SELECT autoRenew FROM orders_list WHERE id={oid}")=='off'
        run('renew_confirm','renew',callback=f'renewAccountAsk{oid}',expect=f'renewAccount{oid}')
        run('renew_quote','renew',callback=f'renewAccount{oid}')
        run('day_menu','extensions',callback=f'increaseADay{oid}',expect=f'selectPlanDayIncrease{oid}_11',native_call=True)
        r=run('day_quote','extensions',callback=f'selectPlanDayIncrease{oid}_11',native_call=True)
        pid,h=latest();assert 'pw_'+h in buttons(r) and sql(f'SELECT price FROM pays WHERE id={pid}')=='70',r
        run('volume_menu','extensions',callback=f'increaseAVolume{oid}',expect=f'increaseVolumePlan{oid}_12',native_call=True)
        r=run('volume_quote','extensions',callback=f'increaseVolumePlan{oid}_12',native_call=True)
        pid,h=latest();assert 'pw_'+h in buttons(r) and sql(f'SELECT price FROM pays WHERE id={pid}')=='90',r
        run('volume_wallet_admission','wallet',hash=h,native_call=True)
        assert sql(f"SELECT state FROM pays WHERE id={pid}")=='paid_with_wallet'
        run('volume_wallet_replay','wallet',hash=h,native_call=True)
        # Use a different original subscription so a funded volume operation
        # does not fence the independent renewal acceptance.
        oid2=run('renew_existing_order_fixture','seed_order',recorded=True)['events'][0][1]
        peer(oid2,True)
        run('renew_confirm_second','renew',callback=f'renewAccountAsk{oid2}',expect=f'renewAccount{oid2}')
        r=run('renew_quote_second','renew',callback=f'renewAccount{oid2}')
        pid,h=latest();assert 'pw_'+h in buttons(r),r
        run('renew_wallet_admission','wallet',hash=h,native_call=True)
        assert sql(f"SELECT state FROM pays WHERE id={pid}")=='paid_with_wallet'
        run('renew_wallet_replay','wallet',hash=h,native_call=True)
        assert native.trace and all(req[0]=='GET' for req in native.trace),native.trace
        r=run('topup_menu','wallet_recharge',callback='increaseMyWallet',expect='increaseWallet_100000')
        mid=int(r['user']['step'].split(':')[3])
        # The common driver binds the callback to the actual ACKed prompt.
        run('topup_amount','wallet_recharge',callback='increaseWallet_100000',message_id=mid)
        pid,h=latest()
        assert sql(f"SELECT CONCAT(type,':',price) FROM pays WHERE id={pid}")=='INCREASE_WALLET:100000'
        mid=current_message(pid)
        run('topup_bank_invoice','manual_checkout',callback='pm_b_'+h,message_id=mid,expect='rs_'+h)
        r=run('topup_receipt_prompt','manual_checkout',callback='rs_'+h,message_id=mid)
        step=r['user']['step'].split(':')
        run('topup_receipt_cancel','manual_checkout',callback='rcg_'+step[2],message_id=int(step[-1]))
        run('topup_status','payment_status',callback='ps_'+h,message_id=mid)
        # Compare verified settlement, receipt replay and the actual durable
        # customer success packet, not just the bank invoice's first screen.
        r=run('topup_receipt_admission','discount_evidence_fixture',pay=pid,mode='topup')
        assert r['events'][0]==['admit',True],r
        b=int(sql('SELECT wallet FROM users WHERE userid=2001'))
        r=run('topup_settlement','settle_fixture',pay=pid)
        assert r['events'][0][1]['funding']=='wallet_only',r
        assert int(sql('SELECT wallet FROM users WHERE userid=2001'))==b+100000
        assert run('topup_settlement_replay','settle_fixture',pay=pid)['events'][0][1]['credit']['replayed']
        intent=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND role='customer' AND stage='wallet_credit' AND kind='send'"))
        run('topup_paid_status','payment_status',callback='ps_'+h,message_id=current_message(pid))
        run('topup_success_delivery','dispatch_fixture',intent=intent)
        assert sql(f'SELECT state FROM payment_followup_intents WHERE id={intent}')=='acknowledged'
        # Exercise the actual standard Gift Card method selection with no
        # promotional rule, including verified settlement and replay.
        r=run('gift_topup_menu','wallet_recharge',callback='increaseMyWallet',expect='increaseWallet_100000')
        mid=int(r['user']['step'].split(':')[3])
        run('gift_topup_amount','wallet_recharge',callback='increaseWallet_100000',message_id=mid)
        pid,h=latest();mid=current_message(pid)
        run('gift_topup_invoice','manual_checkout',callback='pm_g_'+h,message_id=mid)
        assert sql(f'SELECT provider FROM payment_attempts WHERE pay_row_id={pid}')=='gift_card'
        assert run('gift_topup_receipt_admission','discount_evidence_fixture',pay=pid,mode='topup',method='gift_card')['events'][0]==['admit',True]
        b=int(sql('SELECT wallet FROM users WHERE userid=2001'))
        assert run('gift_topup_settlement','settle_fixture',pay=pid)['events'][0][1]['funding']=='wallet_only'
        assert run('gift_topup_replay','settle_fixture',pay=pid)['events'][0][1]['credit']['replayed']
        assert int(sql('SELECT wallet FROM users WHERE userid=2001'))==b+100000
        intent=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND role='customer' AND stage='wallet_credit' AND kind='send'"))
        run('gift_topup_paid_status','payment_status',callback='ps_'+h,message_id=current_message(pid))
        run('gift_topup_success_delivery','dispatch_fixture',intent=intent)
        assert sql(f'SELECT state FROM payment_followup_intents WHERE id={intent}')=='acknowledged'

        # Complete ordinary external crypto method selection and settlement
        # against the released source as well, including custom amount input.
        sql("UPDATE setting SET value=JSON_SET(value,'$.manualTrxWallet','T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb','$.manualTrxRateToman',1000) WHERE type='PAYMENT_KEYS'")
        for method,tag in [('manual_usdt','b'),('manual_trx','t')]:
            r=run(method+'_topup_menu','wallet_recharge',callback='increaseMyWallet',expect='increaseWalletCustom')
            mid=int(r['user']['step'].split(':')[3])
            r=run(method+'_custom_prompt','wallet_recharge',callback='increaseWalletCustom',message_id=mid)
            before_count=sql('SELECT COUNT(*) FROM pays')
            bad=run(method+'_custom_amount_invalid','wallet_recharge',text='120000')
            assert sql('SELECT COUNT(*) FROM pays')==before_count and bad['user']['step'].startswith('achbotWalletTopup:amount:'),bad
            run(method+'_custom_amount','wallet_recharge',text='150000')
            pid,h=latest();mid=current_message(pid)
            assert sql(f'SELECT price FROM pays WHERE id={pid}')=='150000'
            run(method+'_method_menu','manual_checkout',callback='mcm_'+h,message_id=mid,expect='mc_'+tag+'_'+h)
            run(method+'_invoice','manual_checkout',callback='mc_'+tag+'_'+h,message_id=mid,expect='rs_'+h)
            assert sql(f'SELECT provider FROM payment_attempts WHERE pay_row_id={pid}')==method
            assert run(method+'_receipt_admission','discount_evidence_fixture',pay=pid,mode='topup',method=method)['events'][0]==['admit',True]
            b=int(sql('SELECT wallet FROM users WHERE userid=2001'))
            assert run(method+'_settlement','settle_fixture',pay=pid)['events'][0][1]['funding']=='wallet_only'
            assert run(method+'_settlement_replay','settle_fixture',pay=pid)['events'][0][1]['credit']['replayed']
            assert int(sql('SELECT wallet FROM users WHERE userid=2001'))==b+150000
            intent=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND role='customer' AND stage='wallet_credit' AND kind='send'"))
            run(method+'_paid_status','payment_status',callback='ps_'+h,message_id=current_message(pid))
            run(method+'_success_delivery','dispatch_fixture',intent=intent)
        run('transfer_start','wallet_transfer',callback='transferMyWallet')
        run('transfer_recipient','wallet_transfer',text='2002')
        run('transfer_amount','wallet_transfer',text='300')
        assert sql("SELECT COUNT(*) FROM wallet_entries WHERE source_kind='transfer'")=='2'
        # Remaining materially missing ordinary day admission and historical
        # entered coupon workflow, including insufficient funds and replay.
        oid3=run('day_existing_order_fixture','seed_order',recorded=True,extra_order=True)['events'][0][1]
        peer(oid3,True,True)
        run('day_admission_menu','extensions',callback=f'increaseADay{oid3}',expect=f'selectPlanDayIncrease{oid3}_11',native_call=True)
        r=run('day_admission_quote','extensions',callback=f'selectPlanDayIncrease{oid3}_11',native_call=True)
        pid,h=latest();assert 'pw_'+h in buttons(r),r
        run('day_wallet_admission','wallet',hash=h,native_call=True)
        assert sql(f"SELECT state FROM pays WHERE id={pid}")=='paid_with_wallet'
        run('day_wallet_replay','wallet',hash=h,native_call=True)
        # Preserve the pre-existing coupon shape rather than a new rule mode.
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('legacy_fixture','percent',20,0,2,-1)")
        r=run('legacy_coupon_quote','standard',callback='selectPlan7_1_none')
        pid,h=latest();mid=current_message(pid)
        run('legacy_coupon_enter','discount',callback='dsc_'+h,message_id=mid)
        r=run('legacy_coupon_applied','discount',text='legacy_fixture')
        pid2,h2=latest();assert pid2==pid and h2!=h and 'pw_'+h2 in buttons(r),r
        assert sql(f'SELECT price FROM pays WHERE id={pid}')=='80'
        b=int(sql('SELECT wallet FROM users WHERE userid=2001'))
        sql('UPDATE users SET wallet=0 WHERE userid=2001')
        r=run('legacy_coupon_insufficient','wallet',hash=h2)
        assert r['events'][0][1]['status']=='insufficient_funds',r
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='legacy_fixture'")=='2'
        sql(f'UPDATE users SET wallet={b} WHERE userid=2001')
        run('legacy_coupon_fund','wallet',hash=h2)
        assert sql(f'SELECT state FROM pays WHERE id={pid}')=='paid_with_wallet'
        run('legacy_coupon_replay','wallet',hash=h2)
        return trace, raw, {"requests":len(native.trace),"read_only":all(req[0]=="GET" for req in native.trace)}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--run-disposable',required=True,action='store_true')
    p.add_argument('--report',required=True,type=Path)
    args=p.parse_args()
    assert git('rev-parse',BASE_TAG+'^{commit}')==BASE
    with tempfile.TemporaryDirectory(prefix='achbot-parity-source-') as d:
        base=Path(d)
        archive=subprocess.check_output(['git','archive','--format=tar',BASE],cwd=ROOT)
        with tarfile.open(fileobj=io.BytesIO(archive),mode='r:') as tar:
            tar.extractall(base,filter='data')
        before,raw_before,native_before=exercise(base)
        after,raw_after,native_after=exercise(ROOT)
        # Recovery is an independent customer journey; do not inherit
        # earlier pending invoices from the broad commerce fixture.
        for root,traces,raws,native_counts in ((base,before,raw_before,native_before),(ROOT,after,raw_after,native_after)):
            for journey in ('recovery','hosted'):
                more,raw_more,native_more=exercise(root,journey=journey)
                assert not traces.keys() & more.keys()
                traces.update(more);raws.update(raw_more)
                native_counts['requests']+=native_more['requests']
                native_counts['read_only'] &= native_more['read_only']
    assert before.keys()==after.keys()
    differences={k:{'before':before[k],'after':after[k]} for k in before if before[k]!=after[k]}
    # Issue #252 explicitly approves the notification-settings row.
    # Allow only that exact insertion before Back, not an entire screen.
    intended={}
    if 'profile' in differences:
        expected=copy.deepcopy(before['profile'])
        markup=json.loads(expected['response']['events'][0][2])
        rows=markup['inline_keyboard']
        assert rows[-1][0]['callback_data']=='mainMenu'
        rows.insert(-1,[{'text':'🎁 دریافت هدیه کیف پول','callback_data':'walletGift'}])
        rows.insert(-1,[{'text':'🔔 تنظیمات اطلاع‌رسانی','callback_data':'mksettings'}])
        expected['response']['events'][0][2]=json.dumps(markup,ensure_ascii=True,separators=(',',':'))
        if expected==after['profile']:
            intended['profile']='Issue #252: exact approved gift and notification-settings rows'
    # The canonical acceptance explicitly adds coupon eligibility for
    # paid day/volume add-ons. Require the precise new button and position;
    # every other event, method, text, and financial effect must match.
    for name in ('day_quote','volume_quote','day_admission_quote'):
        expected=copy.deepcopy(before[name])
        markup=json.loads(expected['response']['events'][0][2])
        rows=markup['inline_keyboard']
        cancel=rows[-1][0]['callback_data']
        assert re.fullmatch(r'dc_<pay:\d+>',cancel),cancel
        pay=cancel.removeprefix('dc_')
        assert all(not b.get('callback_data','').startswith('dsc_') for row in rows for b in row)
        rows.insert(-1,[{'text':' 🎟 افزودن کد تخفیف ','callback_data':'dsc_'+pay}])
        expected['response']['events'][0][2]=json.dumps(markup,ensure_ascii=True,separators=(',',':')).replace('/',r'\/')
        if expected==after[name]:
            intended[name]='Issue #252: exact approved paid add-on coupon button before Cancel'
    if 'legacy_coupon_applied' in differences:
        expected=copy.deepcopy(before['legacy_coupon_applied'])
        events=expected['response']['events']
        assert len(events)==2 and events[1][0]=='edit'
        old=events[1][-1]
        text=('<b>خرید اشتراک</b>\nپلن: Category Plan 7\nحجم هر اشتراک: 2 گیگابایت\n'
              'مدت هر اشتراک: 30 روز\n\nمبلغ اولیه: 100 تومان\nکد تخفیف legacy_fixture | تخفیف: 20 تومان\n'
              '<b>مبلغ قابل پرداخت: 80 تومان</b>\n\n🔖 توضیحات: description\n🔰 لطفا یکی از روش های زیر را انتخاب کنید و روی آن بزنید\n\n'
              '📝 متن این بخش هنوز تنظیم نشده است.\n'
              'مدیر ربات می‌تواند آن را از «تنظیمات ربات ← متن‌های ربات» تنظیم کند.\n🎫 شناسه عددی: 2001')
        events[1]=['send',text,events[1][2],'HTML']
        events.append(['delete',old,2001])
        if expected==after['legacy_coupon_applied']:
            intended['legacy_coupon_applied']='Issue #252 integrated interaction design and #236: exact coherent typed-coupon summary, ACK-first replacement then deletion of old selector; identical keyboard and durable effects'
    unexpected={k:v for k,v in differences.items() if k not in intended}
    missing_intended=sorted({'profile','day_quote','volume_quote','day_admission_quote','legacy_coupon_applied'}-intended.keys())
    report={'baseline':BASE,'candidate_head':git('rev-parse','HEAD'),
            'candidate_dirty':bool(git('status','--porcelain')),
            'steps':len(before),'equal':len(before)-len(differences),
            'different':list(differences),'differences':differences,
            'intended':intended,'unexpected':list(unexpected),'missing_intended':missing_intended,
            'native_http':{'baseline':native_before,'candidate':native_after},
            'raw_before':raw_before,'raw_after':raw_after,
            'transport':'recorded_telegram_and_owned_native_http','complete_scope':False,
            'external_requests':0,'production_mutations':0}
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:report[k] for k in ('baseline','candidate_head','candidate_dirty','steps','equal','different','intended','unexpected','missing_intended','native_http','complete_scope')}))
    return int(bool(unexpected or missing_intended))


if __name__=='__main__':
    raise SystemExit(main())
