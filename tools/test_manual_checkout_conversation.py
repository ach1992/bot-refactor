#!/usr/bin/env python3
from catalog_fixture import message as catalog_message
"""Source-real unified receipt conversation against a fresh disposable schema."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from itertools import count
from pathlib import Path
import subprocess
import time
import database_fixture as owned
from database_fixture import sql_command
from customer_route_driver import DRIVER, write_route_driver

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-disposable',required=True,action='store_true')
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    cases=[]
    with owned.owned_database(ROOT/'database/current-schema.sql') as (w,env):
        def sql(q):return sql_command(w,env,q,DB).strip()
        driver=w/'manual-conversation.php';write_route_driver(driver, DRIVER)
        updates=count(100010)
        def run(op='manual_checkout',**kw):
            kw.setdefault('update_id',next(updates))
            r=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**kw))],env=env,capture_output=True,text=True,timeout=20)
            assert r.returncode==0,(kw,r.returncode,r.stdout[-2000:],r.stderr[-2000:])
            return json.loads(r.stdout)
        def callbacks(r):
            return [b.get('callback_data','') for e in r['events'] if e[0] in ('send','edit','photo') and e[2]
                    for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row]
        sql("""INSERT INTO setting(type,value) VALUES ('BOT_STATES','{"walletState":"on","cartToCartState":"on","sellState":"on"}'),('PAYMENT_KEYS','{"bankAccount":"fixture-bank","holderName":"fixture-holder"}');
        INSERT INTO users(userid,name,username,refcode,wallet,date) VALUES (2001,'Fixture <&','fixture','0',0,'1700000000'),(2002,'Foreign','foreign','0',0,'1700000000');
        """)
        # A committed top-up with an ambiguous/mismatched Telegram send
        # is recoverable via a fresh exact customer action, not a new draft.
        now=int(time.time())
        sql(f"UPDATE users SET step='achbotWalletTopup:choose:90000:80:{now}' WHERE userid=2002")
        r=run('wallet_recharge',actor=2002,callback='increaseWallet_100000',
              message_id=80,update_id=90001,send_result=None,record_delete=True)
        assert not any(e[0]=='delete' for e in r['events']),r
        pending_id,pending_hash=sql("SELECT id,hash_id FROM pays WHERE user_id=2002").split('	')
        assert r['user']['step'].startswith(f'achbotWalletTopup:committed:90001:{pending_id}:'),r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pending_id}")=='0'
        r=run('wallet_recharge',actor=2002,callback='increaseWallet_100000',
              message_id=80,update_id=90001,record_delete=True)
        assert not any(e[0] in ('send','delete') for e in r['events']),r
        r=run('wallet_recharge',actor=2002,callback='increaseWallet_100000',
              message_id=80,update_id=90002,send_result={'ok':True,'result':{'message_id':91,'chat':{'id':2001}}},record_delete=True)
        assert not any(e[0]=='delete' for e in r['events']),r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pending_id}")=='0'
        r=run('wallet_recharge',actor=2002,callback='increaseMyWallet',
              message_id=79,update_id=90003,sent_id=90,record_delete=True)
        assert 'pm_b_'+pending_hash in callbacks(r) and ['delete',80,2002] in r['events'],r
        assert sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pending_id}")=='90'
        assert sql("SELECT COUNT(*) FROM pays WHERE user_id=2002")=='1'
        assert sql("SELECT COUNT(*) FROM wallet_entries")=='0'
        r=run('wallet_recharge',actor=2002,callback='increaseMyWallet',
              message_id=79,update_id=90003,record_delete=True)
        assert not any(e[0]=='send' for e in r['events']),r
        cases.append('committed_topup_selector_recovery_exact_owner_no_second_draft')
        r=run('cancel_idle',actor=2002,text=subprocess.check_output(['php','-r',"require 'messages/loader.php';echo achbotMessage('legacy_buttons.cancel');"],cwd=ROOT,text=True))
        canceled=subprocess.check_output(['php','-r',"require 'messages/loader.php';echo achbotMessage('legacy_messages.operation_canceled');"],cwd=ROOT,text=True)
        assert r['user']['step']=='none' and not any(canceled in str(e[1]) for e in r['events'] if e[0]=='send'),r
        cases.append('completed_topup_is_not_cancelled_editor')
        sql(f"UPDATE users SET step='achbotWalletTopup:amount:100000:81:{int(time.time())}' WHERE userid=2001")
        r=run('topup',sent_id=201)
        assert ['topup','created'] in r['events'],r
        pid,h=sql("SELECT id,hash_id FROM pays WHERE user_id=2001").split('	')
        assert 'pm_b_'+h in callbacks(r) and 'dc_'+h in callbacks(r),r
        for spec in ({'actor':2002},{'chat':-10001,'chat_type':'group'}):
            r=run(callback='pm_b_'+h,**spec)
            assert 'rs_'+h not in callbacks(r),r
            assert sql('SELECT COUNT(*) FROM payment_attempts')=='0'
        # Concurrent method callbacks share the original session lease.
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending=[pool.submit(run,callback='pm_b_'+h,message_id=201) for _ in range(2)]
            replies=[f.result() for f in pending]
        assert sum(e[0]=='edit' for result in replies for e in result['events'])==1,replies
        assert not any(e[0]=='send' for result in replies for e in result['events']),replies
        r=next(result for result in replies if any(e[0]=='edit' for e in result['events']))
        assert 'rs_'+h in callbacks(r) and 'ph_'+h in callbacks(r),r
        assert len([e for e in r['events'] if e[0]=='edit'])==1 and not any(e[0] in ('send','delete') for e in r['events']),r
        assert sql(f"SELECT purpose FROM payment_message_refs WHERE pay_row_id={pid} AND message_id=201")=='invoice'
        r=run(callback='pm_b_'+h,message_id=201)
        assert not any(e[0] in ('send','delete','edit') for e in r['events']),r
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='1'
        assert sql(f"SELECT provider FROM payment_attempts WHERE pay_row_id={pid}")=='bank_transfer'
        cases.append('unified_method_issue_exact_owner_and_retained_invoice')
        r=run(callback='rs_'+h,message_id=201,sent_id=202)
        step=r['user']['step']
        assert step.startswith('receipt:'+h+':') and step.endswith(':202'),r
        cancel_action='rcg_'+step.split(':')[2]
        assert cancel_action in callbacks(r) and not any(e[0]=='delete' for e in r['events']),r
        r=run(callback=cancel_action,message_id=201)
        assert r['user']['step']==step and not any(e[0] in ('send','edit','delete') for e in r['events']),r
        r=run(text='not-a-photo',message_id=203,sent_id=204)
        assert r['user']['step'].endswith(':204') and cancel_action in callbacks(r),r
        assert len([e for e in r['events'] if e[0]=='send'])==1 and not any(e[0]=='edit' for e in r['events']),r
        assert ['delete',202,2001] in r['events'] and ['delete',203,2001] not in r['events'],r
        step=r['user']['step']
        r=run(callback='rs_'+h,message_id=201)
        assert r['user']['step']==step and not any(e[0]=='send' for e in r['events']),r
        for result in (None,{'ok':False,'error_code':429,'description':'Too Many Requests','parameters':{'retry_after':10}},
                       {'ok':False,'error_code':400,'description':"Bad Request: can't parse entities"},
                       {'ok':True,'result':{'message_id':206,'chat':{'id':2002}}}):
            r=run(text='not-a-photo',message_id=205,send_result=result)
            assert r['user']['step']==step and sum(e[0]=='send' for e in r['events'])==1,r
            assert not any(e[0] in ('edit','delete') for e in r['events']),r
        r=run(text='not-a-photo',message_id=207,sent_id=208)
        assert r['user']['step'].endswith(':208') and ['delete',204,2001] in r['events'],r
        step=r['user']['step']
        r=run(callback=cancel_action,message_id=204)
        assert r['user']['step']==step and not any(e[0] in ('send','edit','delete') for e in r['events']),r
        cases.append('chronological_evidence_feedback_exact_ack_retires_only_previous_prompt')
        # The cancelled interaction and every old instruction are fenced.
        sql(f"INSERT INTO payment_message_refs(pay_row_id,chat_id,message_id,purpose) VALUES ({pid},2001,206,'status')")
        original=sql(f"SELECT checkout_url,wallet_invoice_sha256,invoice_expires_at,receipt_started_at FROM payment_attempts WHERE pay_row_id={pid}")
        r=run(callback=cancel_action,message_id=208)
        assert r['user']['step']=='none' and ['delete',201,2001] in r['events'] and ['delete',206,2001] in r['events'],r
        assert sql(f"SELECT state FROM pays WHERE id={pid}")=='pending'
        assert sql(f"SELECT checkout_url,wallet_invoice_sha256,invoice_expires_at,receipt_started_at FROM payment_attempts WHERE pay_row_id={pid}")==original
        recovery=next(cb for cb in callbacks(r) if cb.startswith('rv_'))
        notice=next(e for e in r['events'] if e[0]=='edit' and recovery in (e[2] or ''))
        assert [b['callback_data'] for row in json.loads(notice[2])['inline_keyboard'] for b in row]==[recovery]
        assert any(e[0]=='send' and 'increaseMyWallet' in (e[2] or '') and recovery not in (e[2] or '') for e in r['events']),r

        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='cancelled' AND retired_reason='cancelled'")=='2'
        for mid in (201,206,299):
            stale=run(callback='rs_'+h,message_id=mid,sent_id=209)
            assert stale['user']['step']=='none' and not any(e[0]=='send' for e in stale['events']),stale
        stale=run('payment_status',callback='ps_'+h,message_id=206)
        assert not any(e[0] in ('send','edit') for e in stale['events']),stale
        assert not run('projection',pay=int(pid))['events'][0][1]
        assert run(photo='late-unsubmitted',message_id=209)['user']['step']=='none'
        cases.append('prompt_reuse_and_exact_cancel_no_financial_cancellation')
        cases.append('cancelled_invoice_all_refs_stale_and_unknown_callbacks_fenced')
        r=run(callback=recovery,message_id=208,sent_id=209)
        assert r['user']['step'].endswith(':209'),r
        r=run(photo='fixture-photo',message_id=210,sent_id=215)
        assert r['user']['step']=='none' and any(e[0]=='photo' and e[4]==9001 for e in r['events']),r
        assert ['delete',209,2001] in r['events'] and ['delete',210,2001] not in r['events'],r
        assert sql(f"SELECT state FROM pays WHERE id={pid}")=='have_sent'
        assert sql(f"SELECT stage FROM payment_attempts WHERE pay_row_id={pid}")=='review'
        assert sql('SELECT COUNT(*) FROM wallet_entries')=='0'
        cases.append('original_receipt_routes_to_staff_without_credit_or_human_delete')
        # Actual admitted receipt: normal monitoring preserves staff actions,
        # but a dispatched external operation fences negative decisions.
        def staff_buttons(r):
            return [b for e in r['events'] if e[0]=='markup' and e[2]
                    for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row]
        sql(f"UPDATE payment_attempts SET evidence_state='monitoring' WHERE pay_row_id={pid}")
        staff=run('staff_notice',pay=int(pid))
        bs=staff_buttons(staff)
        assert {'pa_'+h,'declineAction_'+h} <= {b['callback_data'] for b in bs},staff
        assert any(b['callback_data']=='attentionOpenCase_'+pid and catalog_message('manual_payment.api_payment.current_monitoring').strip() in b['text'] for b in bs),staff
        aid=sql(f"SELECT id FROM payment_attempts WHERE pay_row_id={pid}")
        sql(f"INSERT INTO payment_transactions(attempt_id,provider,payment_id,evidence_operation,evidence_state) VALUES ({aid},'bank_transfer','fixture-pending',REPEAT('b',64),'dispatched')")
        sql(f"UPDATE payment_attempts SET evidence_state='uncertain' WHERE pay_row_id={pid}")
        staff=run('staff_notice',pay=int(pid))
        bs=staff_buttons(staff)
        assert bs and 'pa_'+h in [b['callback_data'] for b in bs] and 'declineAction_'+h not in [b['callback_data'] for b in bs],staff
        assert any(b['callback_data']=='attentionOpenCase_'+pid for b in bs),staff
        sql(f"DELETE FROM payment_transactions WHERE attempt_id={aid}")
        sql(f"UPDATE payment_attempts SET evidence_state=NULL WHERE id={aid}")
        cases.append('staff_monitoring_actions_and_original_evidence_negative_fence')

        assert ['delete',208,2001] in r['events'],r
        assert sql(f"SELECT purpose FROM payment_message_refs WHERE pay_row_id={pid} AND message_id=215")=='receipt_view'
        assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={pid} AND message_id=201")=='cancelled'
        assert not any(e[0]=='edit' and e[4]==215 for e in r['events']),r
        current=run('payment_status',callback='ps_'+h,message_id=215,update_id=2000)
        assert not any(e[0] in ('edit','send') for e in current['events']),current
        # The Owner requires one customer waiting view for all ordinary
        # receipt review paths, even if staff see distinct backend states.
        waiting_copy='⏳ رسید در انتظار بررسی است؛ معمولا در کمتر از 3 دقیقه تایید می شود، در ساعات غیر کاری ممکن است تا 30 دقیقه و بیشتر طول بکشد.'
        sql(f"UPDATE payment_message_refs SET synced_digest=NULL WHERE pay_row_id={pid} AND message_id=215")
        baseline=run('projection',pay=int(pid))
        original_edits=[e for e in baseline['events'] if e[0]=='edit']
        assert len(original_edits)==1 and original_edits[0][4]==215 and original_edits[0][1].count(waiting_copy)==1,baseline
        for evidence_state in ('monitoring','unavailable','manual','review','reserved','proven'):
            sql(f"UPDATE payment_attempts SET evidence_state='{evidence_state}' WHERE pay_row_id={pid}")
            r=run('projection',pay=int(pid))
            assert not any(e[0] in ('edit','send') for e in r['events']),(evidence_state,r)
            r=run('payment_status',callback='ps_'+h,message_id=215)
            assert not any(e[0] in ('edit','send') for e in r['events']),(evidence_state,r)
        for evidence_state,expected in (
                ('uncertain','نتیجه بررسی پرداخت هنوز مشخص نیست'),
                ('invalid_code','اعتبار کد گیفت‌کارت تأیید نشد')):
            sql(f"UPDATE payment_attempts SET evidence_state='{evidence_state}' WHERE pay_row_id={pid}")
            r=run('projection',pay=int(pid))
            edits=[e for e in r['events'] if e[0]=='edit']
            assert len(edits)==1 and edits[0][4]==215 and expected in edits[0][1],(evidence_state,r)
            assert waiting_copy not in edits[0][1] and not any(e[0]=='send' for e in r['events']),r
        sql(f"UPDATE payment_attempts SET evidence_state=NULL WHERE pay_row_id={pid}")
        r=run('projection',pay=int(pid))
        assert any(e==original_edits[0] for e in r['events']),r
        cases.append('owner_waiting_copy_survives_receipt_state_projection')
        original=sql(f"SELECT checkout_url,quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}")
        # A genuine credit is independent of the mutable receipt status.
        run('settle_fixture',pay=int(pid))
        assert sql(f"SELECT state FROM pays WHERE id={pid}")=='paid'
        r=run('projection',pay=int(pid))
        edits=[e for e in r['events'] if e[0]=='edit']
        assert len(edits)==1 and edits[0][4]==215 and 'به کیف پول شما اضافه شد' in edits[0][1],r
        assert 'مهلت پرداخت' not in edits[0][1] and 'fixture-bank' not in edits[0][1],r
        assert waiting_copy not in edits[0][1],r
        assert sql(f"SELECT checkout_url,quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}")==original
        intent=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit' AND role='customer'"))
        r=run('dispatch_fixture',intent=intent,sent_id=216)
        assert ['dispatch','acknowledged'] in r['events'] and sum(e[0]=='send' for e in r['events'])==1,r
        assert '100,000' in next(e[1] for e in r['events'] if e[0]=='send'),r
        for event_id in (2001,2002):
            r=run('payment_status',callback='ps_'+h,message_id=215,update_id=event_id)
            assert not any(e[0] in ('edit','send') for e in r['events']),r
        r=run('dispatch_fixture',intent=intent)
        assert ['dispatch','acknowledged'] in r['events'] and not any(e[0]=='send' for e in r['events']),r
        assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{pid}'")=='1'
        cases.append('same_receipt_status_and_separate_actual_credit_notification')
        # A definite lost view can recover on a user click; an ambiguous
        # replacement send cannot be repeated by a replay of that update.
        sql(f"UPDATE payment_message_refs SET synced_digest=NULL WHERE pay_row_id={pid} AND message_id=215")
        missing={'ok':False,'error_code':400,'description':'Bad Request: message to edit not found'}
        r=run('payment_status',callback='ps_'+h,message_id=215,update_id=2003,edit_result=missing,send_result=None)
        assert sum(e[0]=='send' for e in r['events'])==1,r
        r=run('payment_status',callback='ps_'+h,message_id=215,update_id=2003)
        assert not any(e[0]=='send' for e in r['events']),r
        r=run('payment_status',callback='ps_'+h,message_id=215,update_id=2004,sent_id=217)
        assert sum(e[0]=='send' for e in r['events'])==1,r
        assert sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='receipt_view' AND retired_reason IS NULL")=='217'
        r=run('payment_status',callback='ps_'+h,message_id=217,update_id=2005)
        assert not any(e[0]=='send' for e in r['events']),r
        cases.append('definite_receipt_target_loss_explicit_recovery_no_blind_replay')
        # A selector that becomes Home is no longer a financial projection
        # target. Cancelling it never changes the original money state.
        sql(f"UPDATE users SET step='achbotWalletTopup:amount:100001:81:{int(time.time())}' WHERE userid=2001")
        r=run('topup',sent_id=220)
        assert ['topup','created'] in r['events'],r
        pid2,h2=sql("SELECT id,hash_id FROM pays WHERE user_id=2001 ORDER BY id DESC LIMIT 1").split('	')
        r=run(callback='dc_'+h2,message_id=220)
        assert any(e[0]=='edit' for e in r['events']) and not any(e[0]=='send' for e in r['events']),r
        assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={pid2} AND message_id=220")=='cancelled'
        r=run(callback='dc_'+h2,message_id=220)
        assert not any(e[0] in ('send','edit','delete') for e in r['events']),r
        assert sql(f"SELECT state FROM pays WHERE id={pid2}")=='expired'
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid2}")=='0'
        cases.append('explicit_draft_cancel_closes_unissued_draft')
        # Admission can commit just before the request exits. The next
        # common projector promotes the same selector, using its pinned
        # original destination rather than new payment settings.
        def draft(mid):
            sql(f"UPDATE users SET step='achbotWalletTopup:amount:{mid}:81:{int(time.time())}' WHERE userid=2002")
            r=run('topup',actor=2002,sent_id=mid,update_id=mid+1)
            assert ['topup','created'] in r['events'],r
            return sql("SELECT id,hash_id FROM pays WHERE user_id=2002 ORDER BY id DESC LIMIT 1").split('	')
        p3,h3=draft(230)
        assert ['claim',True] in run('manual_claim',actor=2002,pay=int(p3),method='bank_transfer',mode='topup')['events']
        original=sql(f"SELECT checkout_url,quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={p3}")
        sql("UPDATE setting SET value=JSON_OBJECT('bankAccount','new-bank','holderName','new-holder') WHERE type='PAYMENT_KEYS'")
        # A stale cancellation delivered before Cron must recover the
        # admitted invoice instead of retiring its last selector.
        r=run(actor=2002,callback='dc_'+h3,message_id=230)
        assert sql(f"SELECT retired_reason IS NULL FROM payment_message_refs WHERE pay_row_id={p3}")=='1'
        edits=[e for e in r['events'] if e[0]=='edit']
        assert len(edits)==1 and edits[0][4]==230 and 'fixture-bank' in edits[0][1] and 'new-bank' not in edits[0][1],r
        assert sql(f"SELECT purpose FROM payment_message_refs WHERE pay_row_id={p3}")=='invoice'
        assert sql(f"SELECT checkout_url,quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={p3}")==original
        sql(f"UPDATE pays SET state='expired' WHERE id={p3}")
        r=run('projection',actor=2002,pay=int(p3))
        edits=[e for e in r['events'] if e[0]=='edit']
        assert len(edits)==1 and 'fixture-bank' not in edits[0][1] and 'new-bank' not in edits[0][1] and 'مهلت پرداخت' not in edits[0][1],r
        assert sql(f"SELECT checkout_url,quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={p3}")==original
        cases.append('committed_invoice_recovered_in_place_and_original_facts_preserved')

        # A rate limit or unknown edit must never cause a second send,
        # or let an explicit status click bypass the provider wait.
        p4,h4=draft(240)
        limit={'ok':False,'error_code':429,'description':'Too Many Requests','parameters':{'retry_after':90}}
        r=run(actor=2002,callback='pm_b_'+h4,message_id=240,edit_result=limit)
        assert sum(e[0]=='edit' for e in r['events'])==1 and not any(e[0] in ('send','markup') for e in r['events']),r
        assert int(sql(f"SELECT TIMESTAMPDIFF(SECOND,NOW(6),updated_at) FROM payment_message_refs WHERE pay_row_id={p4}"))>=85
        for r in (run('payment_status',actor=2002,callback='ps_'+h4,message_id=240),
                  run(actor=2002,callback='pm_b_'+h4,message_id=240)):
            assert not any(e[0] in ('edit','markup','send') for e in r['events']),r
        sql(f"UPDATE payment_message_refs SET updated_at=NOW(6)-INTERVAL 1 SECOND WHERE pay_row_id={p4}")
        r=run('projection',actor=2002,pay=int(p4))
        assert sum(e[0]=='edit' for e in r['events'])==1 and not any(e[0]=='send' for e in r['events']),r
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={p4}")=='1'
        cases.append('rate_limit_respected_by_cron_and_explicit_status_replay')

        # Once Home owns a selector, even an ambiguous edit cannot make
        # that old reference available to later payment projections.
        p5,h5=draft(250)
        r=run(actor=2002,callback='dc_'+h5,message_id=250,edit_result=None)
        assert sum(e[0]=='edit' for e in r['events'])==1 and not any(e[0]=='send' for e in r['events']),r
        sql(f"UPDATE pays SET draft_expires_at=UNIX_TIMESTAMP()-1 WHERE id={p5}")
        r=run('projection',actor=2002,pay=int(p5))
        assert not any(e[0] in ('edit','markup','send') for e in r['events']),r
        r=run(actor=2002,callback='pm_b_'+h5,message_id=250)
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={p5}")=='0'
        assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={p5}")=='cancelled'
        cases.append('ambiguous_home_edit_cannot_revive_selector_or_admit_stale_payment')

        # Explicit status recovery from a verified retained message:
        # an unknown send result is not an ACK and cannot be replayed.
        stale=run('payment_status',actor=2002,callback='ps_'+h5,message_id=251,update_id=3000,send_result=None)
        assert not any(e[0]=='send' for e in stale['events']),stale
        p5,h5=draft(254)
        sql(f"UPDATE pays SET draft_expires_at=UNIX_TIMESTAMP()-1 WHERE id={p5}")
        r=run('payment_status',actor=2002,callback='ps_'+h5,message_id=251,update_id=3000,send_result=None)
        assert sum(e[0]=='send' for e in r['events'])==1,r
        for event_id in (3000,2999):
            r=run('payment_status',actor=2002,callback='ps_'+h5,message_id=251,update_id=event_id)
            assert not any(e[0]=='send' for e in r['events']),r
        r=run('payment_status',actor=2002,callback='ps_'+h5,message_id=251,update_id=3001,sent_id=252)
        assert sum(e[0]=='send' for e in r['events'])==1,r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={p5} AND purpose='status' AND retired_reason IS NULL")=='1'
        r=run('payment_status',actor=2002,callback='ps_'+h5,message_id=251,update_id=3001)
        assert not any(e[0]=='send' for e in r['events']),r
        cases.append('status_send_unknown_replay_fenced_and_new_click_recovers')
        # An orphaned credit proves financial evidence even without an
        # attempt FK. Neither fresh method selection nor cancellation may
        # discard it. Keep the original journal and a recovery path.
        p6,h6=draft(260)
        sql(f"INSERT INTO wallet_entries(source_kind,source_ref,leg,user_row_id,userid,delta_toman,balance_before,balance_after,actor_userid,created_at) SELECT 'payment_credit','{p6}',0,id,userid,260,0,260,9001,UTC_TIMESTAMP(6) FROM users WHERE userid=2002")
        original=sql(f"SELECT id,delta_toman,balance_after FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{p6}'")
        r=run(actor=2002,callback='pm_b_'+h6,message_id=260)
        assert not any(e[0] in ('send','delete') for e in r['events']),r
        assert any(e[0]=='edit' and 'نیازمند بررسی' in e[1] for e in r['events']),r
        assert 'ps_'+h6 in callbacks(r),r
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={p6}")=='0'
        assert ['claim',False] in run('manual_claim',actor=2002,pay=int(p6),method='bank_transfer',mode='topup')['events']
        r=run(actor=2002,callback='dc_'+h6,message_id=260)
        assert not any(e[0] in ('send','delete') for e in r['events']),r
        assert sql(f"SELECT retired_reason IS NULL FROM payment_message_refs WHERE pay_row_id={p6}")=='1'
        sql(f"UPDATE pays SET draft_expires_at=UNIX_TIMESTAMP()-1 WHERE id={p6}")
        sql(f"UPDATE payment_message_refs SET synced_digest=NULL WHERE pay_row_id={p6}")
        r=run('payment_status',actor=2002,callback='ps_'+h6,message_id=260)
        edits=[e for e in r['events'] if e[0]=='edit']
        assert edits and 'نیازمند بررسی' in edits[-1][1] and 'ps_'+h6 in callbacks(r),r
        assert catalog_message('payment.payment_lifecycle.draft_closed').strip() not in edits[-1][1] and 'اضافه می‌شود' not in edits[-1][1],r
        assert sql(f"SELECT id,delta_toman,balance_after FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{p6}'")==original
        cases.append('contradictory_credit_keeps_original_recovery_and_never_reissues')

        # A browser writer need not hold the Telegram session lease. The
        # original pay row lock must order cancellation after its commit.
        p7,h7=draft(270)
        client=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),
                '-uroot','--batch','--skip-column-names','--unbuffered',DB]
        with subprocess.Popen(client,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,text=True,env=env,bufsize=1) as writer:
            try:
                writer.stdin.write(f"START TRANSACTION; SELECT id FROM pays WHERE id={p7} FOR UPDATE;\n")
                writer.stdin.flush()
                assert writer.stdout.readline().strip()==p7
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pending=pool.submit(run,actor=2002,callback='dc_'+h7,message_id=270)
                    try:
                        # Match the actual prepared locking query. MariaDB
                        # 10.11 does not reliably expose INNODB_LOCK_WAITS
                        # (see the existing physical reservation race).
                        probe=subprocess.run(client,input=f"START TRANSACTION; SELECT id FROM pays WHERE id={p7} FOR UPDATE NOWAIT; ROLLBACK;\n",
                            text=True,env=env,capture_output=True,timeout=3)
                        assert probe.returncode!=0 and 'ERROR 1205' in probe.stderr,probe
                        wait_sql=("SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE DB=DATABASE() "
                            "AND COMMAND='Execute' AND TIME>=1 AND INFO LIKE 'SELECT id FROM pays WHERE id=% AND user_id=% FOR UPDATE'")
                        deadline=time.monotonic()+8
                        while time.monotonic()<deadline and not pending.done():
                            if int(sql(wait_sql)):
                                break
                            time.sleep(.05)
                        else:
                            raise AssertionError(('navigation did not await original pay lock',
                                pending.result() if pending.done() else sql('SHOW FULL PROCESSLIST')))
                        writer.stdin.write(f"UPDATE pays SET payid='browser-reserved-fixture' WHERE id={p7}; COMMIT; SELECT 'committed';\n")
                        writer.stdin.flush()
                        assert writer.stdout.readline().strip()=='committed'
                    finally:
                        writer.stdin.write("ROLLBACK;\n")
                        writer.stdin.flush()
                    r=pending.result(timeout=15)
                assert sql(f"SELECT retired_reason IS NULL FROM payment_message_refs WHERE pay_row_id={p7}")=='1'
                assert sql(f"SELECT payid FROM pays WHERE id={p7}")=='browser-reserved-fixture'
                assert not any(e[0] in ('send','delete') for e in r['events']),r
                assert 'ps_'+h7 in callbacks(r),r
            finally:
                writer.stdin.close()
                writer.wait(timeout=5)
        cases.append('navigation_orders_after_concurrent_browser_admission')


        # Failure modes and races on an actual issued top-up with
        # independent actors; no fixture rewrites of financial state.
        def new_invoice(actor,mid):
            sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,first_start) VALUES ({actor},'Fixture','fixture','0',0,'1700000000',1)")
            sql(f"UPDATE users SET step='achbotWalletTopup:amount:{mid}:81:{int(time.time())}' WHERE userid={actor}")
            r=run('topup',actor=actor,sent_id=mid,update_id=mid+1)
            assert ['topup','created'] in r['events'],r
            pid,h=sql(f"SELECT id,hash_id FROM pays WHERE user_id={actor}").split('	')
            r=run(actor=actor,callback='pm_b_'+h,message_id=mid)
            assert 'rs_'+h in callbacks(r),r
            return pid,h
        pid,h=new_invoice(3001,701)
        r=run('shortcut',actor=3001,callback='ph_'+h,message_id=701,sent_id=702,record_delete=True)
        assert r['user']['step']=='none' and ['delete',701,3001] in r['events'] and any(cb.startswith('rv_') for cb in callbacks(r)),r
        assert not any(e[0]=='send' for e in run(actor=3001,callback='rs_'+h,message_id=701)['events'])
        cases.append('invoice_cancel_before_receipt_entry_fences_old_controls')

        pid,h=new_invoice(3002,711)
        r=run(actor=3002,callback='rs_'+h,message_id=711,sent_id=712)
        limit={'ok':False,'error_code':429,'description':'Too Many Requests','parameters':{'retry_after':90}}
        r=run(actor=3002,callback='rcg_'+r['user']['step'].split(':')[2],message_id=712,delete_result=limit)
        assert r['user']['step']=='none' and ['delete',711,3002] in r['events'],r
        assert sql(f"SELECT CONCAT(purpose,':',retired_reason IS NULL) FROM payment_message_refs WHERE pay_row_id={pid} AND message_id=711")=='cancelled:1'
        assert int(sql(f"SELECT TIMESTAMPDIFF(SECOND,NOW(6),updated_at) FROM payment_message_refs WHERE pay_row_id={pid} AND message_id=711"))>=85
        r=run(actor=3002,callback='rs_'+h,message_id=711)
        assert r['user']['step']=='none' and not any(e[0] in ('send','delete','edit','markup') for e in r['events']),r
        sql(f"UPDATE payment_message_refs SET updated_at=NOW(6)-INTERVAL 1 SECOND WHERE pay_row_id={pid} AND message_id=711")
        r=run('projection',actor=3002,pay=int(pid),delete_result=None,markup_result=None,record_delete=True)
        assert ['delete',711,3002] in r['events'] and ['markup',711,'{"inline_keyboard":[]}'] in r['events'],r
        assert sql(f"SELECT retired_reason IS NULL FROM payment_message_refs WHERE pay_row_id={pid} AND message_id=711")=='1'
        sql(f"UPDATE payment_message_refs SET updated_at=NOW(6)-INTERVAL 1 SECOND WHERE pay_row_id={pid} AND message_id=711")
        r=run('projection',actor=3002,pay=int(pid),delete_result={'ok':False,'error_code':400,'description':"Bad Request: message can't be deleted"},record_delete=True)
        assert any(e[0]=='markup' and e[1]==711 for e in r['events']),r
        assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={pid} AND message_id=711")=='cancelled'
        cases.append('cancel_delete_rate_limit_and_unknown_markup_retry_never_revive')

        pid,h=new_invoice(3003,721)
        opened=run(actor=3003,callback='rs_'+h,message_id=721,sent_id=722)
        r=run(actor=3003,callback='rcg_'+opened['user']['step'].split(':')[2],message_id=722,edit_result=None)
        old_recovery=next(cb for cb in callbacks(r) if cb.startswith('rv_'))
        assert r['user']['step']=='none' and sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='recovery'")=='0'
        assert run(actor=3003,callback=old_recovery,message_id=722,unproven_button=True)['user']['step']=='none'
        r=run(actor=3003,callback=old_recovery,message_id=722,sent_id=723)
        assert r['user']['step'].endswith(':723'),r
        r=run(actor=3003,callback='rcg_'+r['user']['step'].split(':')[2],message_id=723)
        fresh=next(cb for cb in callbacks(r) if cb.startswith('rv_'))
        assert fresh!=old_recovery
        assert run(actor=3003,callback=old_recovery,message_id=722)['user']['step']=='none'
        assert run(actor=3003,callback=old_recovery,message_id=725)['user']['step']=='none'
        sql("UPDATE users SET step='someNewEditor' WHERE userid=3003")
        assert run('shortcut',actor=3003,callback='ph_'+h,message_id=721)['user']['step']=='someNewEditor'
        cases.append('cancel_recovery_unknown_ack_current_generation_and_stale_home_fenced')

        pid,h=new_invoice(3004,731)
        opened=run(actor=3004,callback='rs_'+h,message_id=731,sent_id=732)
        cancel_action='rcg_'+opened['user']['step'].split(':')[2]
        with ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(run,actor=3004,callback=cancel_action,message_id=732,update_id=2000801)
            b=pool.submit(run,actor=3004,photo='race-original-photo',message_id=733,sent_id=734,update_id=2000802)
            raced=[a.result(),b.result()]
        actual=sql(f"SELECT state FROM pays WHERE id={pid}")
        assert actual in ('pending','have_sent'),raced
        marker=sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='cancelled'")
        if actual=='pending':
            assert marker=='1' and sql(f"SELECT stage FROM payment_attempts WHERE pay_row_id={pid}")=='pending'
            assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid}")== '0'
        else:
            assert marker=='0' and sql(f"SELECT stage FROM payment_attempts WHERE pay_row_id={pid}")=='review'
            assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='receipt_admitted'")!='0'
        assert sql("SELECT step FROM users WHERE userid=3004")=='none'
        assert sql("SELECT COUNT(*) FROM wallet_entries WHERE userid=3004")=='0'
        cases.append('cancel_and_original_receipt_admission_race_preserves_committed_winner')
        pid,h=new_invoice(3005,741)
        opened=run(actor=3005,callback='rs_'+h,message_id=741,send_result=None)
        assert opened['user']['step'].endswith(':0'),opened
        action='rcg_'+opened['user']['step'].split(':')[2]
        assert action in callbacks(opened)
        for stale in ('rcg_'+'f'*16,'rc_'+h):
            assert run(actor=3005,callback=stale,message_id=742)['user']['step']==opened['user']['step']
        assert run(actor=3005,callback=action,message_id=742,unproven_button=True)['user']['step']==opened['user']['step']
        closed=run(actor=3005,callback=action,message_id=742)
        assert closed['user']['step']=='none' and ['delete',741,3005] in closed['events'],closed
        assert any(e[0]=='edit' and e[4]==742 for e in closed['events']),closed
        assert run(actor=3005,callback='rs_'+h,message_id=741)['user']['step']=='none'
        cases.append('cancel_current_generation_after_unknown_prompt_ack')

        # R1: the delayed events have earlier Telegram update IDs, but
        # arrive in a NEW process that sees the newer unacknowledged editor.
        actor=3010;pid,h=new_invoice(actor,750)
        opened=run(actor=actor,callback='rs_'+h,message_id=750,sent_id=751,update_id=3100001)
        cancelled=run(actor=actor,callback='rcg_'+opened['user']['step'].split(':')[2],message_id=751,update_id=3100003)
        rv=next(cb for cb in callbacks(cancelled) if cb.startswith('rv_'))
        recovered=run(actor=actor,callback=rv,message_id=751,send_result=None,update_id=3100005)
        step=recovered['user']['step']
        assert step.endswith(':0') and step.split(':')[3]=='3100005',recovered
        facts=sql(f"SELECT state,checkout_operation_id FROM pays WHERE id={pid}")+sql(f"SELECT stage,checkout_url,wallet_invoice_sha256,receipt_started_at FROM payment_attempts WHERE pay_row_id={pid}")
        for op,spec in [
            ('manual_checkout',dict(photo='old-generation-photo',message_id=752,update_id=3100002)),
            ('cancel_idle',dict(text=subprocess.check_output(['php','-r',"require 'messages/loader.php';echo achbotMessage('legacy_buttons.cancel');"],cwd=ROOT,text=True),message_id=753,update_id=3100004)),
            ('shortcut',dict(text='/start',message_id=753,update_id=3100004)),
        ]:
            stale=run(op,actor=actor,**spec)
            assert stale['user']['step']==step and not any(e[0] in ('send','edit','photo','delete') for e in stale['events']),stale
        assert facts==sql(f"SELECT state,checkout_operation_id FROM pays WHERE id={pid}")+sql(f"SELECT stage,checkout_url,wallet_invoice_sha256,receipt_started_at FROM payment_attempts WHERE pay_row_id={pid}")
        assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid}")=='0'
        cases.extend(['delayed_photo_unknown_ack_new_generation_fenced','delayed_typed_cancel_and_home_new_generation_fenced'])
        # Actual generic navigation clears this receipt editor. The older
        # recovery action is no longer allowed to replace another editor.
        sql(f"UPDATE users SET step='someNewEditor',temp='preserve fixture' WHERE userid={actor}")
        for event in (3100005,3100006):
            stale=run(actor=actor,callback=rv,message_id=751,update_id=event)
            assert stale['user']['step']=='someNewEditor' and not any(e[0] in ('send','edit','photo') for e in stale['events']),stale
            assert sql(f"SELECT temp FROM users WHERE userid={actor}")=='preserve fixture'
        # Even an idle row cannot replay the already consumed recovery.
        sql(f"UPDATE users SET step='none',temp=NULL WHERE userid={actor}")
        stale=run(actor=actor,callback=rv,message_id=751,update_id=3100005)
        assert stale['user']['step']=='none' and not any(e[0]=='send' for e in stale['events']),stale
        fresh=run(actor=actor,callback=rv,message_id=751,sent_id=756,update_id=3100007)
        assert fresh['user']['step'].endswith(':756'),fresh
        admitted=run(actor=actor,photo='fresh-generation-photo',message_id=757,sent_id=758,update_id=3100008)
        assert admitted['user']['step']=='none' and sql(f"SELECT stage FROM payment_attempts WHERE pay_row_id={pid}")=='review',admitted
        assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE userid={actor}")=='0'
        cases.extend(['replayed_recovery_cannot_replace_unrelated_editor_or_idle','fresh_recovery_admits_only_new_receipt'])

        actor=3011;pid,h=new_invoice(actor,760)
        # Preserve an actual installed acknowledged prompt representation.
        sql(f"UPDATE users SET step='receipt:{h}:0123456789abcdef:761' WHERE userid={actor}")
        cancelled=run(actor=actor,callback='rc_'+h,message_id=761,update_id=3110001)
        assert cancelled['user']['step']=='none' and any(cb.startswith('rv_') for cb in callbacks(cancelled)),cancelled
        assert sql(f"SELECT state FROM pays WHERE id={pid}")=='pending'
        cases.append('installed_acknowledged_rc_prompt_positive_compatibility')

        # R2: actual exact-target edit failure, no hypothetical delivered
        # recovery button. Separate new processes perform the retry.
        for idx,(label,response) in enumerate((
                ('rate_limit',{'ok':False,'error_code':429,'description':'Too Many Requests','parameters':{'retry_after':90}}),
                ('definite_rejection',{'ok':False,'error_code':400,'description':"Bad Request: can't parse entities"}),
                ('unknown_non_delivery',None))):
            actor=3020+idx;mid=770+10*idx;pid,h=new_invoice(actor,mid)
            opened=run(actor=actor,callback='rs_'+h,message_id=mid,sent_id=mid+1)
            failed=run(actor=actor,callback='rcg_'+opened['user']['step'].split(':')[2],message_id=mid+1,edit_result=response)
            assert failed['user']['step']=='none' and ['delete',mid,actor] in failed['events'],failed
            assert sql(f"SELECT purpose FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid+1}")=='recover_edit'
            assert int(sql(f"SELECT TIMESTAMPDIFF(SECOND,NOW(6),updated_at) FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid+1}"))>=85
            assert not any(e[0]=='send' and any(cb.startswith('rv_') for cb in callbacks({'events':[e]})) for e in failed['events']),failed
            # Fresh Home cannot blindly send next to an outstanding edit.
            home=run('shortcut',actor=actor,callback='mainMenu',message_id=mid+2)
            assert not any(cb.startswith('rv_') for cb in callbacks(home)),home
            sql(f"UPDATE payment_message_refs SET updated_at=NOW(6)-INTERVAL 1 SECOND WHERE pay_row_id={pid} AND purpose='recover_edit'")
            retried=run('projection',actor=actor,pay=int(pid))
            rv=next(cb for cb in callbacks(retried) if cb.startswith('rv_'))
            assert any(e[0]=='edit' and e[4]==mid+1 for e in retried['events']),retried
            assert sql(f"SELECT purpose FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid+1}")=='recovery'
            fresh=run(actor=actor,callback=rv,message_id=mid+1,sent_id=mid+3)
            assert fresh['user']['step'].endswith(':'+str(mid+3)),fresh
            cases.append('recovery_edit_'+label+'_restart_retries_exact_target')

        # Missing original target: definite loss permits a separate send;
        # lost send ACK is not retried automatically, but Home is reachable.
        for idx,(label,edit_first) in enumerate((('before_receipt',False),('missing_prompt',True))):
            actor=3030+idx;mid=810+10*idx;pid,h=new_invoice(actor,mid)
            if edit_first:
                opened=run(actor=actor,callback='rs_'+h,message_id=mid,sent_id=mid+1)
                failure=run(actor=actor,callback='rcg_'+opened['user']['step'].split(':')[2],message_id=mid+1,
                    edit_result={'ok':False,'error_code':400,'description':'Bad Request: message to edit not found'},send_result=None)
            else:
                failure=run('shortcut',actor=actor,callback='ph_'+h,message_id=mid,send_result=None,record_delete=True)
            assert failure['user']['step']=='none' and sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose IN ('recovery','recover_edit') AND retired_reason IS NULL")=='0',failure
            event=3300001+idx*10
            idle=run('projection',actor=actor,pay=int(pid))
            assert not any(e[0]=='send' for e in idle['events']),idle
            failed_again=run('shortcut',actor=actor,callback='mainMenu',message_id=mid+2,send_result=None,update_id=event)
            assert any(cb.startswith('rv_') for cb in callbacks(failed_again)),failed_again
            replay=run('shortcut',actor=actor,callback='mainMenu',message_id=mid+2,update_id=event)
            assert not any(cb.startswith('rv_') for cb in callbacks(replay)),replay
            fresh=run('shortcut',actor=actor,text='/start',message_id=mid+3,sent_ids=[mid+4,mid+5],update_id=event+1)
            rv=next(cb for cb in callbacks(fresh) if cb.startswith('rv_'))
            assert sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='recovery' AND retired_reason IS NULL")==str(mid+5),fresh
            assert run(actor=actor,callback='rs_'+h,message_id=mid)['user']['step']=='none'
            opened=run(actor=actor,callback=rv,message_id=mid+5,sent_id=mid+6,update_id=event+2)
            assert opened['user']['step'].endswith(':'+str(mid+6)),opened
            cases.append('recovery_send_unknown_'+label+'_fresh_home_rediscovery')

        # R3: explicit Cancel closes the one original draft even when
        # the clicked Home edit and duplicate cleanup fail.
        actor=3040;mid=850
        sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,first_start) VALUES ({actor},'Fixture','fixture','0',0,'1700000000',1)")
        sql(f"UPDATE users SET step='achbotWalletTopup:amount:{mid}:81:{int(time.time())}' WHERE userid={actor}")
        created=run('topup',actor=actor,sent_id=mid,update_id=mid+1)
        assert ['topup','created'] in created['events'],created
        pid,h=sql(f"SELECT id,hash_id FROM pays WHERE user_id={actor}").split('	')
        sql(f"INSERT INTO payment_message_refs(pay_row_id,chat_id,message_id,purpose) VALUES ({pid},{actor},{mid+1},'selector')")
        cancelled=run(actor=actor,callback='dc_'+h,message_id=mid,edit_result=None,delete_result=None,markup_result=None)
        assert sql(f"SELECT state FROM pays WHERE id={pid}")=='expired' and ['delete',mid+1,actor] in cancelled['events'],cancelled
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='cancelled'")=='2'
        for message in (mid,mid+1,mid+2):
            for prefix in ('pm_b_','pm_g_','mc_b_','mc_c_','mc_e_','mc_t_','mcm_'):
                stale=run(actor=actor,callback=prefix+h,message_id=message)
                assert not any(cb.startswith('rs_') for cb in callbacks(stale)),stale
        assert ['claim',False] in run('manual_claim',actor=actor,pay=int(pid),method='bank_transfer',mode='topup')['events']
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
        assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid}")=='0'
        # The committed marker cannot re-present this closed draft.
        retried=run('wallet_recharge',actor=actor,callback='increaseMyWallet',message_id=mid+3,sent_id=mid+4)
        assert not any(h in cb for cb in callbacks(retried)),retried
        sql(f"UPDATE users SET step='achbotWalletTopup:amount:{mid+5}:81:{int(time.time())}' WHERE userid={actor}")
        fresh=run('topup',actor=actor,sent_id=mid+6,update_id=mid+7)
        assert ['topup','created'] in fresh['events'] and any(cb.startswith('pm_b_') and h not in cb for cb in callbacks(fresh)),fresh
        assert sql(f"SELECT COUNT(*) FROM pays WHERE user_id={actor}")=='2'
        cases.extend(['explicit_draft_cancel_fences_registered_and_unknown_duplicate_methods','cancelled_committed_topup_never_represented_fresh_checkout_available'])

        actor=3041;mid=870
        sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,first_start) VALUES ({actor},'Fixture','fixture','0',0,'1700000000',1)")
        sql(f"UPDATE users SET step='achbotWalletTopup:amount:{mid}:81:{int(time.time())}' WHERE userid={actor}")
        created=run('topup',actor=actor,sent_id=mid,update_id=mid+1)
        assert ['topup','created'] in created['events'],created
        pid,h=sql(f"SELECT id,hash_id FROM pays WHERE user_id={actor}").split('\t')
        sql(f"INSERT INTO payment_message_refs(pay_row_id,chat_id,message_id,purpose) VALUES ({pid},{actor},{mid+1},'selector')")
        back=run('catalogue_back',actor=actor,callback='selectCategory1_2_none',message_id=mid)
        assert ['catalogue_back',True] in back['events'],back
        assert sql(f"SELECT state FROM pays WHERE id={pid}")=='pending'
        assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid}")=='navigation'
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid+1} AND retired_reason IS NULL")== '1'
        issued=run(actor=actor,callback='pm_b_'+h,message_id=mid+1)
        assert 'rs_'+h in callbacks(issued),issued
        cases.append('ordinary_catalogue_back_preserves_other_selector_and_admission')

        # R1: deterministically ordered overlapping PHP requests. The
        # losing process reads the original editor before the winning one
        # commits, then proceeds through its actual route and SQL boundary.
        for idx,cancel_wins in enumerate((True,False)):
            actor=3050+idx;mid=880+idx*10;pid,h=new_invoice(actor,mid)
            opened=run(actor=actor,callback='rs_'+h,message_id=mid,sent_id=mid+1)
            action='rcg_'+opened['user']['step'].split(':')[2]
            cancel_spec=dict(actor=actor,callback=action,message_id=mid+1,update_id=3500001+idx*10)
            photo_spec=dict(actor=actor,photo='ordered-race-photo',message_id=mid+2,sent_id=mid+3,update_id=3500002+idx*10)
            gate='receipt_order_'+str(actor)
            with subprocess.Popen(client,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env,bufsize=1) as holder:
                try:
                    holder.stdin.write(f"SELECT GET_LOCK('achbot_fixture_{gate}',0);\n");holder.stdin.flush()
                    assert holder.stdout.readline().strip()=='1'
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        loser=pool.submit(run,hold_after_cache=gate,**(photo_spec if cancel_wins else cancel_spec))
                        try:
                            deadline=time.monotonic()+8
                            while time.monotonic()<deadline and not loser.done():
                                if (w/('achbot_fixture_'+gate+'.ready')).is_file():break
                                time.sleep(.05)
                            else:raise AssertionError(('missing overlapping request barrier',loser.done()))
                            winner=run(**(cancel_spec if cancel_wins else photo_spec))
                            expected='pending' if cancel_wins else 'have_sent'
                            assert sql(f"SELECT state FROM pays WHERE id={pid}")==expected,winner
                        finally:
                            holder.stdin.write(f"SELECT RELEASE_LOCK('achbot_fixture_{gate}');\n");holder.stdin.flush()
                            assert holder.stdout.readline().strip()=='1'
                        result_loser=loser.result(timeout=20)
                    assert sql(f"SELECT state FROM pays WHERE id={pid}")==expected,result_loser
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='receipt_admitted'")=='0' if cancel_wins else int(sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='receipt_admitted'"))>0
                    assert sql(f"SELECT step FROM users WHERE userid={actor}")=='none'
                    assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE userid={actor}")=='0'
                finally:
                    holder.stdin.close();holder.wait(timeout=5)
            cases.append('overlapping_receipt_cancel_first' if cancel_wins else 'overlapping_receipt_admission_first')

    result={'complete':True,'status':'PASS','cases':len(cases),'scenarios':cases,'production_mutations':0,'external_requests':0}
    if args.report:args.report.write_text(json.dumps(result))
    print(json.dumps(result))
if __name__=='__main__':main()
