#!/usr/bin/env python3
"""Comparative synthetic customer task traces against the published v0.12.7.

One common recording driver, exact source/schema per revision, separate
socket-only databases. This is a focused starting matrix, not full native
Telegram/Native/provider acceptance. No external requests or live data.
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


def exercise(root):
    with owned.owned_database(root/'database/current-schema.sql') as (w, env):
        def sql(q):
            return owned.sql_command(w, env, q, DB).strip()
        seed(sql)
        assert sql("SELECT COUNT(*) FROM discounts") == '0'
        driver = w/'customer-parity.php'
        driver.write_text(DRIVER)
        trace = {}
        raw = {}
        started = int(time.time())
        sequence = 0

        def normalize(value, hashes, receipt, deadlines):
            if isinstance(value, str):
                for opaque, identity in hashes.items():
                    # These are exact real generated payment hashes from
                    # THIS fixture, not a regexp that hides arbitrary changes.
                    value = value.replace(opaque, identity)
                for deadline, duration in deadlines.items():
                    value=value.replace(deadline,f'<invoice-deadline:{duration}s>')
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
                return [normalize(v, hashes, receipt, deadlines) for v in value]
            if isinstance(value, dict):
                return {k:normalize(v, hashes, receipt, deadlines) for k,v in value.items()}
            return value

        def run(label, op, *, expect=None, **kw):
            nonlocal sequence
            sequence += 1
            spec=dict(op=op, update_id=100000+sequence,
                      message_id=200+sequence*10, sent_id=201+sequence*10,
                      record_delete=True, fixture_mt_seed=73021+sequence)
            spec.update(kw)
            cmd=['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',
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
            trace[label]=normalize(raw[label],hashes,receipt,deadlines)
            return data

        def latest(uid=2001):
            ident,h=sql(f'SELECT id,hash_id FROM pays WHERE user_id={uid} ORDER BY id DESC LIMIT 1').split('\t')
            return int(ident),h

        def current_message(pid):
            return int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))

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
        run('subscriptions','shortcut',text='/mysubs',expect=f'orderDetails{oid}')
        run('renew_confirm','renew',callback=f'renewAccountAsk{oid}',expect=f'renewAccount{oid}')
        run('renew_quote','renew',callback=f'renewAccount{oid}')
        # Positive add-on menus need authenticated Native observation.
        # This recording driver deliberately disables external transport.
        # Use the separate authorized isolated Native fixture before claiming
        # positive day/volume task coverage; do not fake a success here.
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

        run('transfer_start','wallet_transfer',callback='transferMyWallet')
        run('transfer_recipient','wallet_transfer',text='2002')
        run('transfer_amount','wallet_transfer',text='300')
        assert sql("SELECT COUNT(*) FROM wallet_entries WHERE source_kind='transfer'")=='2'
        return trace, raw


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
        before,raw_before=exercise(base)
        after,raw_after=exercise(ROOT)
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
    unexpected={k:v for k,v in differences.items() if k not in intended}
    report={'baseline':BASE,'candidate_head':git('rev-parse','HEAD'),
            'candidate_dirty':bool(git('status','--porcelain')),
            'steps':len(before),'equal':len(before)-len(differences),
            'different':list(differences),'differences':differences,
            'intended':intended,'unexpected':list(unexpected),
            'raw_before':raw_before,'raw_after':raw_after,
            'transport':'recorded_synthetic','complete_scope':False,
            'external_requests':0,'production_mutations':0}
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:report[k] for k in ('baseline','candidate_head','candidate_dirty','steps','equal','different','intended','unexpected','complete_scope')}))
    return int(bool(unexpected))


if __name__=='__main__':
    raise SystemExit(main())
