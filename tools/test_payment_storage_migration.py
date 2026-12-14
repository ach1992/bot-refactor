#!/usr/bin/env python3
"""Actual prior receipt writer, private MariaDB and loopback evidence migration.

Merchant responses use the shared owned loopback peer. No production data,
provider account, Telegram, or installed runtime is used.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import hashlib
import hmac
import test_wallet_first_hosted as hosted_fixture
from pathlib import Path
import subprocess
import tarfile
import tempfile
import threading
import time

import database_fixture as owned
import payment_evidence_fixture as evidence
from test_wallet_first_credit import PHP as CREDIT_DRIVER
from test_message_storage_migration import application_backup, dump_database, restore_database
from payment_281_schema_plan import statements

ROOT=Path(__file__).resolve().parents[1]
BASE='fcd9cc355ad6ed368c25ec04d6a044ac6c0ed450'
KEY='fixture-webhook-secret-32-bytes-123456'
DB,RESTORED=owned.NAMES
DRIVER=CREDIT_DRIVER.replace("case 'ready':",r"""
case 'settle':
 require_once dirname($argv[1]).'/FundingCheckout.php';
 $GLOBALS['admin']=9001;
 $result=achbotCheckoutSettleReceipt($db,$id,1001,$spec['basis'],
    $spec['basis']==='api'?(achbotPaymentEvidenceGetProof($db,$id)??[]):[],
    (int)($spec['actor']??0),9001);
 break;
case 'reserve_legacy_precision':
 $n=achbotPaymentEvidenceSmsNormalize($spec['row'],$profile);
 unset($n['time_precision_seconds']);
 $result=achbotPaymentEvidenceReserve($db,$id,$n);
 break;
case 'benchmark_reads':
 $result=['proof_ms'=>[],'gift_code_ms'=>[],'hosted_invoice_ms'=>[]];
 $locator="SELECT a.pay_row_id,p.user_id FROM payment_attempts a JOIN pays p ON p.id=a.pay_row_id WHERE a.provider='nowpayments' AND ".
    (function_exists('achbotPaymentEvidenceDecodeOperation')?'p.hash_id':'a.order_hash').'=?';
 for ($i=0;$i<100;$i++) {
    $start=hrtime(true);
    if (!achbotProviderRow($db,$locator,'s',['hosted-np'])) throw new RuntimeException('fixture_bench_hosted_locator');
    $result['hosted_invoice_ms'][]=(hrtime(true)-$start)/1000000;
 }
 foreach ($spec['ids'] as $pid) {
    $start=hrtime(true);
    if (!achbotPaymentEvidenceGetProof($db,(int)$pid)) throw new RuntimeException('fixture_bench_proof');
    $result['proof_ms'][]=(hrtime(true)-$start)/1000000;
 }
 foreach ($spec['gifts'] as $pid) {
    $start=hrtime(true);
    if (!achbotPaymentEvidenceReadGiftCode($db,(int)$pid)) throw new RuntimeException('fixture_bench_code');
    $result['gift_code_ms'][]=(hrtime(true)-$start)/1000000;
 }
 break;
case 'snapshot_all':
 require_once dirname($argv[1]).'/HostedReceipt.php';
 $result=['attempts'=>[],'transactions'=>[],'pays'=>[],'wallet_entries'=>[]];
 foreach ($db->query('SELECT * FROM payment_attempts ORDER BY id')->fetch_all(MYSQLI_ASSOC) as $row) {
    $pay=$db->query('SELECT * FROM pays WHERE id='.(int)$row['pay_row_id'])->fetch_assoc();
    if (achbotCreditMethodHas($row['provider'],'hosted')) {
        $profile=achbotHostedMerchantSnapshot($pay,$row);
        if (array_key_exists('wallet_merchant_profile',$row)) $row['evidence_profile']=$row['wallet_merchant_profile'];
    } else $profile=function_exists('achbotPaymentEvidenceDecodeOperation')?achbotPaymentEvidenceSnapshot($pay,$row):achbotPaymentEvidenceSnapshot($row);
    if (!$profile && $row['evidence_profile']!==null) throw new RuntimeException('fixture_snapshot_profile');
    // Recompute invoice identity using the actual matching runtime. For the
    // old runtime preserve its original two separate columns during the call.
    $original=$db->query('SELECT * FROM payment_attempts WHERE id='.(int)$row['id'])->fetch_assoc();
    $pin=achbotCurrentReceiptPin($original)?achbotCreditInvoiceFingerprint($pay,$original):null;
    if ($pin!==null && $pin!==$original['wallet_invoice_sha256'])
        throw new RuntimeException('fixture_invoice_fingerprint');
    // Compare the predecessor's surviving fields; the adjacent migration
    // separately verifies every newly introduced clock and its backup.
    unset($row['wallet_merchant_profile'],$row['order_hash'],$row['local_amount_toman'],
        $row['issued_at_us'],$row['local_verified_at_us']);
    $result['attempts'][]=hash('sha256',json_encode([$row,$profile,$pin],JSON_THROW_ON_ERROR));
 }
 foreach ($db->query('SELECT * FROM payment_transactions ORDER BY id')->fetch_all(MYSQLI_ASSOC) as $row) {
    $a=$db->query('SELECT * FROM payment_attempts WHERE id='.(int)$row['attempt_id'])->fetch_assoc();
    $pay=$db->query('SELECT * FROM pays WHERE id='.(int)$a['pay_row_id'])->fetch_assoc();
    $decoded=null;$proof=null;
    if ($row['evidence_payload']!==null) {
        $decoded=function_exists('achbotPaymentEvidenceDecodeOperation')?
            achbotPaymentEvidenceDecodeOperation($pay,$a,$row):
            ['payload'=>achbotPaymentEvidenceUnprotect('operation:'.$row['evidence_operation'],$row['evidence_payload']),
             'sha256'=>hash('sha256',$row['evidence_payload'])];
        if (!$decoded || !$decoded['payload']) throw new RuntimeException('fixture_decode_operation');
        $proof=achbotPaymentEvidenceGetProof($db,(int)$pay['id']);
        if ($row['evidence_state']==='proven' && !$proof) throw new RuntimeException('fixture_missing_proof');
        if ($proof && $proof['mode']==='settle') {
            $db->begin_transaction();
            if (!achbotPaymentEvidenceValidateProofLocked($db,$pay,$proof)) throw new RuntimeException('fixture_invalid_proof');
            $db->rollback();
        }
    }
    unset($row['evidence_payload']);
    $result['transactions'][]=hash('sha256',json_encode([$row,$decoded,$proof],JSON_THROW_ON_ERROR));
 }
 foreach (['pays','wallet_entries'] as $table) {
    $rows=$db->query('SELECT * FROM '.$table.' ORDER BY id')->fetch_all(MYSQLI_ASSOC);
    if ($table==='pays') foreach ($rows as &$row)
        unset($row['local_transition_known'],$row['local_expired_at_us'],$row['local_declined_at_us'],$row['local_declined_by']);
    unset($row);
    $result[$table]=hash('sha256',json_encode($rows,JSON_THROW_ON_ERROR));
 }
 break;
case 'unknown_original':
 $t=$db->query('SELECT * FROM payment_transactions WHERE attempt_id='.(int)$a['id'])->fetch_assoc();
 $body=achbotPaymentEvidenceUnprotect('operation:'.$t['evidence_operation'],$t['evidence_payload']);
 if (!$body) throw new RuntimeException('fixture_original_missing');
 $body['unknown_fixture_fact']='must_not_discard';
 $sealed=achbotPaymentEvidenceProtect('operation:'.$t['evidence_operation'],$body);
 $s=$db->prepare('UPDATE payment_transactions SET evidence_payload=? WHERE id=?');
 $s->bind_param('si',$sealed,$t['id']);$s->execute();$s->close();$result=true;break;
case 'ready':""")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-disposable',required=True,action='store_true')
    parser.add_argument('--report',type=Path)
    parser.add_argument('--benchmark-attempts',type=int,default=60,
        help='Total synthetic attempts (minimum includes the historical functional cases)')
    args=parser.parse_args()
    if args.benchmark_attempts<60:parser.error('benchmark requires at least 60 attempts')
    checks=[]
    with tempfile.TemporaryDirectory(prefix='achbot-payment-original-') as td:
        prior=Path(td)
        with subprocess.Popen(['git','archive',BASE],cwd=ROOT,stdout=subprocess.PIPE) as archive:
            with tarfile.open(fileobj=archive.stdout,mode='r|') as t:
                t.extractall(prior,filter='data')
            assert archive.wait()==0
        with owned.owned_database(prior/'database/current-schema.sql',
            seed_sql=owned.historical_seed((prior/'tools/database_fixture.py').read_text())) as (w,env):
            def sql(query,db=DB):
                return owned.sql_command(w,env,"SET time_zone='+00:00';"+query,db).strip()
            resources={}
            measured=owned.owned_resource_measurement(w,env,DB,resources)
            def ddl(db=DB,fail=False,measure=None):
                cmd=['mariadb','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',db]
                script='\n'.join(statements())
                if measure:
                    with tempfile.TemporaryFile(mode='w+') as inp:
                        inp.write(script);inp.seek(0)
                        p=measured(cmd,env,measure,stdin=inp)
                else:p=subprocess.run(cmd,input=script,env=env,text=True,capture_output=True,timeout=30)
                assert (p.returncode!=0)==bool(fail),(p.returncode,p.stderr)
                if fail: assert fail in p.stderr,p.stderr
            def migrate(mode,*extra,db=DB,key=KEY,fail=None,measure=None):
                child={**env,'ACHBOT_MIGRATION_DB_NAME':db,'ACHBOT_MIGRATION_DB_USER':'root',
                    'ACHBOT_MIGRATION_DB_PASSWORD':'','ACHBOT_MIGRATION_DB_SOCKET':str(w/'mysql.sock'),
                    'ACHBOT_MIGRATION_WEBHOOK_SECRET':key}
                cmd=['php',str(ROOT/'tools/payment_storage_migrate.php'),mode,*extra]
                p=measured(cmd,child,measure) if measure else subprocess.run(cmd,
                    env=child,capture_output=True,text=True,timeout=60)
                assert not p.stderr,p.stderr
                r=json.loads(p.stdout)
                if fail: assert p.returncode==2 and r['reason']==fail,r
                else: assert p.returncode==0 and r['status']=='PASS',r
                return r
            sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{\"cartToCartAutoAcceptState\":\"on\",\"cartToCartAutoAcceptTime\":5,\"cartToCartAutoAcceptType\":2}')")
            active_db=[DB]
            server=evidence.Server(lambda:sql('SET innodb_lock_wait_timeout=1; UPDATE payment_attempts SET last_checked_at=NOW()',active_db[0]))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            driver=w/'payment-migration-fixture.php';driver.write_text(DRIVER)
            old_driver=w/'payment-migration-original.php';old_driver.write_text(DRIVER.replace('achbotPaymentEvidenceSnapshot($pay,$a)','achbotPaymentEvidenceSnapshot($a)'))
            base='http://127.0.0.1:'+str(server.server_port)
            merchant,mthread,mbase,mcalls,mresponses,merrors=hosted_fixture.start_merchant_peer(
                lambda:sql('SET innodb_lock_wait_timeout=1; UPDATE pays SET updated_at=NOW()',active_db[0]))
            hosted_fixture.redirect_hosted_endpoints(prior,mbase)
            hosted_current=w/'hosted-current'
            hosted_fixture.copy_hosted_source(ROOT,hosted_current)
            hosted_fixture.redirect_hosted_endpoints(hosted_current,mbase)
            merchant_driver=w/'hosted-driver.php';merchant_driver.write_text(hosted_fixture.PHP)
            def hosted(op,pid=0,root=prior,db=DB,**spec):
                r=hosted_fixture.run_hosted(w,env,merchant_driver,root,db,mbase,'strict',op,id=pid,webhook=KEY,**spec)
                assert r['ok'],r
                return r['result']
            def sign(payload,secret=b'fixture-ipn'):
                raw=json.dumps(payload,sort_keys=True,separators=(',',':'))
                return dict(raw=raw,sig=hmac.new(secret,raw.encode(),hashlib.sha512).hexdigest())
            def php_command(op,pid=0,root=prior,db=DB,**spec):
                return ['php','-n','-d','extension=mysqlnd','-d','extension=mysqli',
                    '-d','extension=curl','-d','display_errors=stderr','-d','allow_url_fopen=0',
                    '-d','disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail',
                    str(old_driver if root==prior else driver),str(root/'src/Finance/PaymentEvidence.php'),str(w/'mysql.sock'),db,
                    json.dumps(dict(op=op,pay_id=pid,base=base,webhook=KEY,**spec)),'strict']
            def php(op,pid=0,root=prior,db=DB,**spec):
                p=subprocess.run(php_command(op,pid,root,db,**spec),
                    env=env,capture_output=True,text=True,timeout=30)
                assert p.returncode==0,(op,p.stderr,p.stdout[-1000:])
                assert all(x.startswith('[AChBot] ') for x in p.stderr.splitlines()),p.stderr
                return json.loads(p.stdout)['result']
            def pay(name,db=DB):
                sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('{name}',1001,'INCREASE_WALLET',100001,UNIX_TIMESTAMP()-600,'pending')",db)
                return int(sql(f"SELECT id FROM pays WHERE hash_id='{name}'",db))
            def seed_api(method,name,admit=True,root=prior,db=DB):
                pid=pay(name,db)
                intent=dict(v=1,method=method)
                if method=='bank_transfer':intent.update(account='synthetic',holder='fixture')
                else:intent['seller_url']='https://fixture.invalid'
                payload=json.dumps(intent,separators=(',',':'))
                columns='pay_row_id,provider,quote_amount,quote_currency,checkout_url,created_at,wallet_invoice_sha256'
                values=f"{pid},'{method}',100001,'toman','{payload}',UTC_TIMESTAMP()-INTERVAL 10 MINUTE,''"
                if root==prior:columns+=',order_hash,local_amount_toman';values+=f",'{name}',100001"
                sql(f"INSERT INTO payment_attempts({columns}) VALUES ({values})",db)
                if admit:
                    assert php('issue',pid,root=root,db=db,method=method,api=True)=={'ok':True}
                else:
                    sql(f'UPDATE payment_attempts SET wallet_invoice_sha256=NULL WHERE pay_row_id={pid}',db)
                if method=='bank_transfer':
                    intent['receipt_file_id']='receipt-'+name
                    payload=json.dumps(intent,separators=(',',':'))
                    sql(f"UPDATE pays SET state='have_sent',message_id=222,chat_id=9001 WHERE id={pid}; UPDATE payment_attempts SET stage='review',checkout_url='{payload}' WHERE pay_row_id={pid}",db)
                return pid
            def bank_row(i):
                now=datetime.now(timezone.utc).replace(microsecond=0)
                return dict(id=i,public_uid='UID'+str(i),provider='BANK_FIXTURE',
                    provider_sms_id='provider'+str(i),sender='BANK',mobile_source='phone',
                    bank_key='fixture',rule_id=7,amount=100001,display_unit='toman',
                    sms_date=now.strftime('%Y-%m-%d'),sms_time=now.strftime('%H:%M:%S'),status='ready')
            def population(db):
                return dict(attempts=sql("SELECT provider,stage,COALESCE(evidence_state,'NULL'),COUNT(*) FROM payment_attempts GROUP BY 1,2,3 ORDER BY 1,2,3",db).splitlines(),
                    transactions=sql("SELECT provider,COALESCE(evidence_state,'NULL'),COUNT(*) FROM payment_transactions GROUP BY 1,2 ORDER BY 1,2",db).splitlines(),
                    pays=sql("SELECT state,COUNT(*) FROM pays GROUP BY state ORDER BY state",db).splitlines(),
                    counts=[int(sql(f'SELECT COUNT(*) FROM {t}',db)) for t in ('pays','payment_attempts','payment_transactions')])
            def plan_queries(root,db):
                # Exact source access forms from HostedReceipt and PaymentEvidence.
                old=root==prior
                invoice="SELECT a.pay_row_id,p.user_id FROM payment_attempts a JOIN pays p ON p.id=a.pay_row_id WHERE a.provider='nowpayments' AND "+("a.order_hash" if old else "p.hash_id")+"='hosted-np'"
                giftq=(f'SELECT * FROM payment_attempts WHERE pay_row_id={gift}' if old else
                    f'SELECT a.*,p.hash_id AS pay_hash,p.price AS pay_price FROM payment_attempts a JOIN pays p ON p.id=a.pay_row_id WHERE a.pay_row_id={gift}')
                proofq=("SELECT t.*,a.pay_row_id,a.evidence_profile"+
                    ("" if old else ",a.evidence_code,a.evidence_code_sha256,p.user_id")+
                    " FROM payment_transactions t JOIN payment_attempts a ON a.id=t.attempt_id"+
                    ("" if old else " JOIN pays p ON p.id=a.pay_row_id")+
                    f" WHERE a.pay_row_id={bank_ids[1]} AND t.evidence_state='proven' ORDER BY t.id LIMIT 2")
                return {name:dict(sql=q,explain=json.loads(sql('EXPLAIN FORMAT=JSON '+q,db)))
                    for name,q in [('hosted_invoice',invoice),('gift_code',giftq),('proof',proofq)]}
            def performance(root,db,proof_ids,gift_ids,settle_ids):
                # Same restored facts, ordered IDs and operations on each side.
                # Read time is in-process; write/settle includes process+SQL client
                # startup, not a pure MariaDB engine microbenchmark.
                reads=php('benchmark_reads',root=root,db=db,ids=(proof_ids*100)[:100],
                    gifts=(gift_ids*100)[:100])
                samples={k:owned.latency_distribution(v) for k,v in reads.items()}
                durations={k:[] for k in ('issue','reserve','settle')}
                journal_before=int(sql('SELECT COUNT(*) FROM wallet_entries',db))
                tx_before=int(sql('SELECT COUNT(*) FROM payment_transactions',db))
                remote_before=len(server.posts)+len(mcalls)
                balance_before=int(sql('SELECT wallet FROM users WHERE userid=1001',db))
                for i in range(30):
                    method='gift_card' if i%3==0 else 'bank_transfer'
                    start=time.perf_counter()
                    pid=seed_api(method,f'benchmark-write-{i}',root=root,db=db)
                    if method=='gift_card':
                        assert php('save',pid,root=root,db=db,method=method,code=evidence.fixture_gift_code(f'benchmark-write-{i}'))['status']=='saved'
                    durations['issue'].append((time.perf_counter()-start)*1000)
                    start=time.perf_counter()
                    if method=='gift_card':
                        assert php('giftreserve',pid,root=root,db=db,method=method,
                            card=dict(recovery_card,card_uuid=f'CARD_BENCH_WRITE_{i}',status='active'))
                    else:
                        assert php('reserve',pid,root=root,db=db,row=bank_row(20000+i))
                    durations['reserve'].append((time.perf_counter()-start)*1000)
                for pid in settle_ids:
                    start=time.perf_counter()
                    assert not php('settle',pid,root=root,db=db,basis='api')['credit']['replayed']
                    durations['settle'].append((time.perf_counter()-start)*1000)
                assert int(sql('SELECT COUNT(*) FROM wallet_entries',db))==journal_before+len(settle_ids)
                assert int(sql('SELECT wallet FROM users WHERE userid=1001',db))==balance_before+100001*len(settle_ids)
                assert int(sql('SELECT COUNT(*) FROM payment_transactions',db))==tx_before+30
                if root!=prior:
                    assert sql("SELECT COUNT(*) FROM pays p JOIN payment_attempts a ON a.pay_row_id=p.id WHERE p.hash_id LIKE 'benchmark-write-%' AND (p.local_transition_known<>1 OR a.issued_at_us IS NULL)",db)=='0'
                    assert sql('SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id IN ('+','.join(map(str,settle_ids))+') AND local_verified_at_us IS NOT NULL',db)==str(len(settle_ids))
                assert len(server.posts)+len(mcalls)==remote_before
                samples.update({k+'_ms':owned.latency_distribution(v) for k,v in durations.items()})
                return dict(latency=samples,
                    business=dict(credit_entries=len(settle_ids),credited_toman=100001*len(settle_ids),new_reservations=30))
            try:
                # API-only historical population: no hosted profile and no
                # transaction can hide a missing authentication check.
                unreserved=seed_api('bank_transfer','api-unreserved')
                inactive=seed_api('gift_card','api-inactive')
                assert php('legacygift',inactive,method='gift_card',code='historical-unexecutable-fixture')['stored']
                sql(f"UPDATE pays SET state='declined' WHERE id={inactive}")
                historical=seed_api('bank_transfer','api-historical',admit=False)
                unfinished=seed_api('gift_card','api-unfinished',admit=False)
                sql(f"UPDATE payment_attempts SET wallet_invoice_sha256='' WHERE pay_row_id={unfinished}")
                assert php('pin',unfinished,method='gift_card')
                superseded=seed_api('bank_transfer','api-superseded')
                sql(f"UPDATE pays SET state='service_superseded' WHERE id={superseded}")
                api_snapshot=php('snapshot_all')
                api_original=dump_database(w,env,DB)
                api_plan=migrate('preview')
                assert api_plan['stats']['profiles']==4 and api_plan['stats']['transactions']==0
                assert api_plan['stats']['pinned']==3 and api_plan['stats']['historical_unpinned']==1
                assert api_plan['stats']['unfinished_admission']==1
                assert api_plan['stats']['protected_codes']==1
                migrate('preview',key='wrong-fixture-webhook-secret',fail='payment_storage_migration_profile_original_invalid')
                migrate('apply',api_plan['plan_sha256'],key='wrong-fixture-webhook-secret',
                        fail='payment_storage_migration_profile_original_invalid')
                assert dump_database(w,env,DB)==api_original
                checks.append('api_only_unreserved_wrong_key_rejected_atomically')
                for mutation,reason in (
                    (f"UPDATE payment_attempts SET evidence_profile=CONCAT(evidence_profile,'x') WHERE pay_row_id={unreserved}",
                        'payment_storage_migration_profile_original_invalid'),
                    (f"UPDATE payment_attempts SET quote_amount=100002 WHERE pay_row_id={unreserved}",
                        'payment_storage_migration_profile_original_invalid'),
                    (f"UPDATE pays SET description='changed original' WHERE id={unreserved}",
                        'payment_storage_migration_profile_original_invalid'),
                    (f"UPDATE payment_attempts SET wallet_invoice_sha256=REPEAT('0',64) WHERE pay_row_id={unreserved}",
                        'payment_storage_migration_invoice_pin_invalid'),
                    (f"UPDATE payment_attempts SET evidence_code_sha256=REPEAT('0',64) WHERE pay_row_id={inactive}",
                        'payment_storage_migration_code_original_invalid'),
                ):
                    restore_database(w,env,RESTORED,api_original)
                    sql(mutation,RESTORED)
                    damaged=dump_database(w,env,RESTORED)
                    migrate('preview',db=RESTORED,fail=reason)
                    migrate('apply','0'*64,db=RESTORED,fail=reason)
                    assert dump_database(w,env,RESTORED)==damaged
                checks.append('api_original_quote_pay_pin_and_gift_code_validation')
                restore_database(w,env,RESTORED,api_original)
                plan=migrate('preview',db=RESTORED)
                migrate('apply',plan['plan_sha256'],db=RESTORED)
                ddl(db=RESTORED)
                assert php('snapshot_all',root=ROOT,db=RESTORED)==api_snapshot
                assert php('giftread',inactive,root=ROOT,db=RESTORED,method='gift_card')=='historical-unexecutable-fixture'
                api_current=dump_database(w,env,RESTORED)
                again=migrate('preview',db=RESTORED)
                migrate('apply',again['plan_sha256'],db=RESTORED)
                assert dump_database(w,env,RESTORED)==api_current
                checks.append('api_only_inactive_and_unpinned_original_identity_preserved')
                issued=pay('hosted-issued'); uncertain=pay('hosted-uncertain')
                mresponses['/next/issue']=(200,dict(code=-1,trans_id='migration-next'))
                assert hosted('issue',issued,method='nextpay')['status']=='issued'
                deadline=int(sql(f'SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={issued}'))
                assert hosted('expire',issued,clock=deadline+1)
                np=pay('hosted-np')
                mresponses['/np/issue']=(200,dict(id='migration-np',invoice_url='https://nowpayments.io/payment/migration-np'))
                assert hosted('issue',np,method='nowpayments',quote={'usd':'2.05'})['status']=='issued'
                child=dict(payment_id='migration-child',invoice_id='migration-np',order_id='hosted-np',
                    price_amount='2.05',price_currency='usd',payment_status='confirmed')
                assert hosted('ipn',**sign(child))==200
                mresponses['/np/issue']=(503,dict(id='migration-uncertain',invoice_url='https://nowpayments.io/payment/migration-uncertain'))
                start=len(mcalls)
                assert hosted('issue',uncertain,method='nowpayments',quote={'usd':'2.05'})['status']=='issuance_uncertain'
                assert hosted('issue',uncertain,method='nowpayments',quote={'usd':'2.05'})['status']=='issuance_uncertain'
                assert len(mcalls)==start+1
                bank_ids=[]
                for i in range(1,13):
                    pid=seed_api('bank_transfer',f'bank-{i}')
                    row=bank_row(i)
                    server.messages[str(i)]=dict(row)
                    if i==10:
                        assert not php('settle',pid,basis='manual',actor=9001)['credit']['replayed']
                        assert php('reserve',pid,row=row,mode='evidence_only'),pid
                    else:
                        assert php('reserve_legacy_precision' if i==9 else 'reserve',pid,row=row),pid
                    if i==11:
                        server.fail_once=True
                        assert php('consume',pid)['status']=='pending'
                        assert server.consumes[str(i)]==1
                        assert sql(f'SELECT evidence_state FROM payment_attempts WHERE pay_row_id={pid}')=='uncertain'
                    elif i not in (10,12): assert php('consume',pid)['status']=='proven'
                    bank_ids.append(pid)
                gift=seed_api('gift_card','gift')
                code=evidence.fixture_gift_code('storage-migration')
                server.card=dict(card_uuid='CARD_MIGRATION',status='active',game_key='fixture',
                    redeem_value_id=42,redeem_amount=100001,display_amount=999999,face_value=10,
                    currency_label='fixture',order_id=1234,order_number='WEB-2026-0042',
                    order_created_at='2026-09-09T07:00:00+00:00',created_at='2026-09-10T08:05:00+00:00')
                assert php('save',gift,method='gift_card',code=code)['status']=='saved'
                assert php('giftverify',gift,method='gift_card')['status']=='active'
                assert php('giftreserve',gift,method='gift_card',card=server.card)
                assert php('consume',gift,method='gift_card')['status']=='proven'
                assert php('credit',bank_ids[0],basis='api',stored_proof=True)['ok']
                gift_dispatched=seed_api('gift_card','gift-dispatched')
                server.card=dict(server.card,card_uuid='CARD_DISPATCHED',status='active')
                assert php('save',gift_dispatched,method='gift_card',code=evidence.fixture_gift_code('dispatched'))['status']=='saved'
                assert php('giftreserve',gift_dispatched,method='gift_card',card=server.card)
                committed=threading.Event();release=threading.Event()
                def pause_after_commit():
                    committed.set()
                    assert release.wait(15)
                server.after_commit=pause_after_commit
                with subprocess.Popen(php_command('consume',gift_dispatched,method='gift_card'),env=env,
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
                    try:
                        assert committed.wait(15),'fixture merchant commit missing'
                        assert sql(f'SELECT evidence_state FROM payment_attempts WHERE pay_row_id={gift_dispatched}')=='dispatched'
                        proc.kill();proc.communicate(timeout=10)
                    finally:
                        server.after_commit=None;release.set()
                assert server.gift_consumes==2
                # 2553 attempts / 1785 transactions / 125515 pays observed
                # across three instances in #281. Only ratios are observed;
                # method/state mix here is intentionally synthetic. Keep the
                # explicit historical recovery scenarios above in every run.
                recovery_card=dict(server.card)
                proof_ids=bank_ids[:9]+[gift];gift_ids=[gift,inactive]
                settle_ids=bank_ids[1:9]
                existing=int(sql('SELECT COUNT(*) FROM payment_attempts'))
                for i in range(args.benchmark_attempts-existing):
                    bucket=i%20
                    method='gift_card' if i%3==0 else 'bank_transfer'
                    if bucket in (8,9):method='bank_transfer'
                    pid=seed_api(method,f'volume-{i}',admit=bucket>=3)
                    if bucket<3:
                        sql(f"UPDATE pays SET state='declined' WHERE id={pid}")
                        continue
                    if bucket<6:continue
                    ident=1000+i
                    if method=='bank_transfer':
                        row=bank_row(ident);server.messages[str(ident)]=dict(row)
                        if bucket==9:
                            assert not php('settle',pid,basis='manual',actor=9001)['credit']['replayed']
                        assert php('reserve',pid,row=row,mode='evidence_only' if bucket==9 else 'settle')
                    else:
                        server.card=dict(recovery_card,card_uuid=f'CARD_VOLUME_{i}',status='active')
                        assert php('save',pid,method=method,code=evidence.fixture_gift_code(f'volume-{i}'))['status']=='saved'
                        assert php('giftreserve',pid,method=method,card=server.card)
                        gift_ids.append(pid)
                    if bucket in (6,7):continue
                    if bucket==8:
                        server.fail_once=True
                        assert php('consume',pid,method=method)['status']=='pending'
                        continue
                    assert php('consume',pid,method=method)['status']=='proven'
                    proof_ids.append(pid)
                    if bucket in (10,11,12):
                        assert not php('settle',pid,basis='api',method=method)['credit']['replayed']
                    elif bucket!=9 and len(settle_ids)<30:settle_ids.append(pid)
                server.card=recovery_card
                old_consumes=sum(server.consumes.values());old_gift_consumes=server.gift_consumes
                # Approximate audited parent/attempt ratio (49.16), including
                # unissued/closed invoices with no artificial attempt rows.
                n=int(sql('SELECT COUNT(*) FROM pays'))
                for start in range(n,round(args.benchmark_attempts*125515/2553),500):
                    stop=min(start+500,round(args.benchmark_attempts*125515/2553))
                    values=','.join(f"('volume-parent-{i}',1001,'INCREASE_WALLET',100001,1700000000,'declined')" for i in range(start,stop))
                    sql('INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES '+values)
                recovery_ids=(bank_ids[-2],bank_ids[-1],bank_ids[9],gift_dispatched)
                def operation_identity(db):
                    return sql("SELECT t.id,t.attempt_id,t.payment_id,t.evidence_operation FROM payment_transactions t JOIN payment_attempts a ON a.id=t.attempt_id WHERE a.pay_row_id IN ("+
                        ','.join(map(str,recovery_ids))+") ORDER BY t.id",db)
                original_operations=operation_identity(DB)
                snapshot=php('snapshot_all')
                original=dump_database(w,env,DB)
                # Backup scheduling writes LAST_BACKUP_TIME after delivery.
                # Run it on the restored fixture, not the migration source.
                restore_database(w,env,RESTORED,original)
                old_zip,old_backup=application_backup(w,env,RESTORED,prior,'payment-original')
                tables=('payment_attempts','payment_transactions','pays')
                before_population=population(RESTORED)
                before_physical=owned.owned_table_inventory(w,env,RESTORED,tables)
                before_queries=plan_queries(prior,RESTORED)
                before_performance=performance(prior,RESTORED,proof_ids,gift_ids,settle_ids)
                preview=migrate('preview',measure='preview')
                assert dump_database(w,env,DB)==original
                checks.append('original_runtime_read_only_preview')
                ddl(fail='payment_storage_unmoved_profile');assert dump_database(w,env,DB)==original
                checks.append('ddl_rejects_unmoved_profile')
                migrate('apply','0'*64,fail='payment_storage_migration_preview_changed')
                assert dump_database(w,env,DB)==original
                checks.append('wrong_preview_atomic_rollback')
                migrate('preview',key='wrong-fixture-webhook-secret',fail='payment_storage_migration_profile_original_invalid')
                assert dump_database(w,env,DB)==original
                checks.append('wrong_key_preserves_original')
                restore_database(w,env,RESTORED,old_backup)
                assert php('snapshot_all',db=RESTORED)==snapshot
                checks.append('original_application_backup_restore')
                # A non-equal old value is evidence, not a removable copy.
                # Exercise both guards on real previous-writer rows.
                for field,value in (('order_hash',"'other-original-hash'"),('local_amount_toman','0')):
                    restore_database(w,env,RESTORED,old_backup)
                    sql(f"UPDATE payment_attempts SET {field}={value} WHERE pay_row_id={bank_ids[0]}",RESTORED)
                    conflict=dump_database(w,env,RESTORED)
                    migrate('preview',db=RESTORED,fail='payment_storage_migration_invoice_original_conflict')
                    ddl(db=RESTORED,fail='payment_storage_invoice_original_conflict')
                    assert dump_database(w,env,RESTORED)==conflict
                checks.append('unequal_original_invoice_facts_never_dropped')
                restore_database(w,env,RESTORED,old_backup)
                php('unknown_original',bank_ids[0],db=RESTORED)
                damaged=dump_database(w,env,RESTORED)
                migrate('preview',db=RESTORED,fail='payment_storage_migration_transaction_unclassified')
                assert dump_database(w,env,RESTORED)==damaged
                checks.append('unknown_authenticated_fact_not_discarded')
                restore_database(w,env,RESTORED,old_backup)
                sql(f"UPDATE payment_transactions t JOIN payment_attempts a ON a.id=t.attempt_id SET t.payment_id='api1:changed-original' WHERE a.pay_row_id={bank_ids[0]}",RESTORED)
                damaged=dump_database(w,env,RESTORED)
                migrate('preview',db=RESTORED,fail='payment_storage_migration_transaction_binding_invalid')
                migrate('apply','0'*64,db=RESTORED,fail='payment_storage_migration_transaction_binding_invalid')
                assert dump_database(w,env,RESTORED)==damaged
                checks.append('original_transaction_external_identity_binding')
                r=migrate('apply',preview['plan_sha256'],measure='apply')
                assert r['stats']==preview['stats']
                assert r['stats']['moved_profiles']==3 and r['stats']['converted_transactions']>=14
                ddl(measure='ddl')
                assert php('snapshot_all',root=ROOT)==snapshot
                checks.append('original_profile_invoice_operation_and_proof_identity')
                assert not {'wallet_merchant_profile','order_hash','local_amount_toman'} & {line.split('\t')[0] for line in sql('SHOW COLUMNS FROM payment_attempts').splitlines()}
                assert int(sql("SELECT COUNT(*) FROM payment_transactions WHERE evidence_payload LIKE 'achpa1:%'"))==r['stats']['converted_transactions']
                assert code not in sql('SELECT evidence_payload FROM payment_transactions')
                checks.append('canonical_invoice_facts_one_profile_no_raw_code_copy')
                # Qualify the actual current writer schema before any
                # new issuance/settlement, after historical DML/DDL proof.
                owned.apply_current_adjacent_migration(w,env,DB)
                migrated_payment=owned.payment_transition_values(w,env,DB)
                assert php('snapshot_all',root=ROOT)==snapshot
                current=dump_database(w,env,DB)
                again=migrate('preview');assert again['stats']['converted_transactions']==0 and again['stats']['moved_profiles']==0
                migrate('apply',again['plan_sha256']);assert dump_database(w,env,DB)==current
                checks.append('repeat_conversion_no_rewrite')
                restore_database(w,env,RESTORED,current)
                new_zip,new_backup=application_backup(w,env,RESTORED,ROOT,'payment-current')
                restore_database(w,env,RESTORED,new_backup)
                assert php('snapshot_all',root=ROOT,db=RESTORED)==snapshot
                assert owned.payment_transition_values(w,env,RESTORED)==migrated_payment
                checks.append('converted_application_backup_restore')
                after_population=population(RESTORED)
                assert after_population==before_population
                after_physical=owned.owned_table_inventory(w,env,RESTORED,tables)
                after_queries=plan_queries(ROOT,RESTORED)
                after_performance=performance(ROOT,RESTORED,proof_ids,gift_ids,settle_ids)
                assert before_performance['business']==after_performance['business']
                checks.append('representative_storage_query_and_matched_business_benchmark')
                gift_proof=php('proof',gift,root=ROOT,db=RESTORED,method='gift_card')
                assert gift_proof is not None
                sql(f"UPDATE payment_attempts SET evidence_code_sha256=REPEAT('0',64) WHERE pay_row_id={gift}",RESTORED)
                assert php('proof',gift,root=ROOT,db=RESTORED,method='gift_card') is None
                restore_database(w,env,RESTORED,new_backup)
                assert php('proof',gift,root=ROOT,db=RESTORED,method='gift_card')==gift_proof
                checks.append('canonical_code_binding_rejects_drift')
                # A changed parent amount/hash still invalidates the original
                # invoice and proof without a second physical attempt copy.
                for field,value in (('hash_id',"'changed-canonical-hash'"),('price','100002')):
                    restore_database(w,env,RESTORED,new_backup)
                    sql(f"UPDATE pays SET {field}={value} WHERE id={bank_ids[1]}",RESTORED)
                    before=sql('SELECT userid,wallet FROM users ORDER BY id',RESTORED)
                    journal=sql('CHECKSUM TABLE wallet_entries',RESTORED)
                    assert php('validate',bank_ids[1],root=ROOT,db=RESTORED) is False
                    assert not php('credit',bank_ids[1],root=ROOT,db=RESTORED,basis='api',stored_proof=True)['ok']
                    assert sql('SELECT userid,wallet FROM users ORDER BY id',RESTORED)==before
                    assert sql('CHECKSUM TABLE wallet_entries',RESTORED)==journal
                checks.append('canonical_parent_drift_cannot_credit')
                restore_database(w,env,RESTORED,new_backup)
                first_id,second_id=[int(sql(f"SELECT id FROM payment_attempts WHERE pay_row_id={pid}",RESTORED)) for pid in bank_ids[:2]]
                # Change one byte of authenticated content, then separately
                # transplant an otherwise authentic body into another row.
                sql(f"UPDATE payment_transactions SET evidence_payload=CONCAT(evidence_payload,'x') WHERE attempt_id={second_id}",RESTORED)
                assert php('proof',bank_ids[1],root=ROOT,db=RESTORED) is None
                restore_database(w,env,RESTORED,new_backup)
                sql(f"UPDATE payment_transactions t JOIN payment_transactions src ON src.attempt_id={first_id} SET t.evidence_payload=src.evidence_payload WHERE t.attempt_id={second_id}",RESTORED)
                assert php('proof',bank_ids[1],root=ROOT,db=RESTORED) is None
                checks.append('transaction_mac_and_context_reject_changed_or_transplanted_body')
                restore_database(w,env,RESTORED,new_backup)
                before=int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))
                replay=php('credit',bank_ids[0],root=ROOT,db=RESTORED,basis='api',stored_proof=True)
                assert replay['ok'] and replay['entry']['replayed']
                assert int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))==before
                first=php('credit',gift,root=ROOT,db=RESTORED,basis='api',stored_proof=True,method='gift_card')
                assert first['ok'] and not first['entry']['replayed']
                assert php('credit',gift,root=ROOT,db=RESTORED,basis='api',stored_proof=True,method='gift_card')['entry']['replayed']
                assert int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))==before+100001
                checks.append('restored_proof_settlement_exactly_once')
                active_db[0]=RESTORED
                assert php('consume',bank_ids[-1],root=ROOT,db=RESTORED)['status']=='proven'
                assert sum(server.consumes.values())==old_consumes+1 and server.gift_consumes==old_gift_consumes
                checks.append('original_pending_operation_resumes_once')
                assert php('consume',bank_ids[-2],root=ROOT,db=RESTORED)['status']=='proven'
                assert php('consume',gift_dispatched,root=ROOT,db=RESTORED,method='gift_card')['status']=='proven'
                assert sum(server.consumes.values())==old_consumes+1 and server.gift_consumes==old_gift_consumes
                checks.append('original_uncertain_bank_and_dispatched_gift_resume_after_restore')
                for pid,method in ((bank_ids[-2],'bank_transfer'),(gift_dispatched,'gift_card')):
                    balance=int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))
                    first=php('settle',pid,root=ROOT,db=RESTORED,method=method,basis='api')
                    assert not first['credit']['replayed']
                    assert php('settle',pid,root=ROOT,db=RESTORED,method=method,basis='api')['credit']['replayed']
                    assert int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))==balance+100001
                checks.append('recovered_operations_settle_exactly_once')
                proof=php('proof',bank_ids[8],root=ROOT,db=RESTORED)
                assert 'time_precision_seconds' not in proof['evidence']
                assert 'time_precision_seconds' in proof['consumption']['remote']
                checks.append('historical_remote_proof_not_only_status_delta')
                assert php('consume',bank_ids[9],root=ROOT,db=RESTORED)['status']=='proven'
                assert sum(server.consumes.values())==old_consumes+2
                proof=php('proof',bank_ids[9],root=ROOT,db=RESTORED)
                assert proof['mode']=='evidence_only' and not php('validate',bank_ids[9],root=ROOT,db=RESTORED)
                balance=int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))
                journal=sql('CHECKSUM TABLE wallet_entries',RESTORED)
                assert php('settle',bank_ids[9],root=ROOT,db=RESTORED,basis='manual',actor=9001)['credit']['replayed']
                assert int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))==balance
                assert sql('CHECKSUM TABLE wallet_entries',RESTORED)==journal
                assert operation_identity(RESTORED)==original_operations
                checks.append('historical_evidence_only_preserves_manual_credit')
                def current_hosted(op,pid=0,**spec):
                    return hosted(op,pid,root=hosted_current,db=RESTORED,
                        stale_keys={'nextpay':'changed-next','nowpayment':'changed-np'},**spec)
                mresponses['/next/verify']=(200,dict(code=0))
                balance=int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))
                assert current_hosted('verify',issued,method='nextpay',ref='migration-next')['status']=='credited'
                assert mcalls[-1][2]['api_key']=='next-original'
                start=len(mcalls)
                assert current_hosted('verify',issued,method='nextpay',ref='migration-next')['credit']['replayed']
                assert len(mcalls)==start and int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))==balance+100001
                checks.append('restored_late_hosted_original_merchant_credit_once')
                balance+=100001
                mresponses['/np/payment/migration-child']=(200,dict(child,payment_status='finished'))
                assert current_hosted('verify',np,method='nowpayments',ref='migration-child')['status']=='credited'
                assert mcalls[-1][3]=='np-original'
                child2=dict(child,payment_id='migration-child-2',payment_status='finished')
                assert current_hosted('ipn',**sign(child2,b'changed-secret'))==401
                assert current_hosted('ipn',**sign(child2))==200
                assert current_hosted('ipn',**sign(child2))==200
                mresponses['/np/payment/migration-child-2']=(200,child2)
                assert current_hosted('verify',np,method='nowpayments',ref='migration-child-2')['credit']['replayed']
                assert int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))==balance+100001
                checks.append('restored_signed_hosted_child_and_duplicate_callbacks')
                balance+=100001;start=len(mcalls)
                assert current_hosted('issue',uncertain,method='nowpayments',quote={'usd':'2.05'},
                    keys={'nowpayment':'changed-np'})['status']=='issuance_uncertain'
                assert len(mcalls)==start
                recovered=dict(payment_id='migration-recovered',invoice_id='migration-uncertain',order_id='hosted-uncertain',
                    price_amount='2.05',price_currency='usd',payment_status='finished')
                assert current_hosted('ipn',**sign(recovered,b'changed-secret'))==401
                assert current_hosted('ipn',**sign(recovered))==200
                assert current_hosted('ipn',**sign(recovered))==200
                mresponses['/np/payment/migration-recovered']=(200,recovered)
                assert current_hosted('verify',uncertain,method='nowpayments',ref='migration-recovered')['status']=='credited'
                assert mcalls[-1][3]=='np-original'
                assert int(sql('SELECT wallet FROM users WHERE userid=1001',RESTORED))==balance+100001
                assert not merrors,merrors
                checks.append('restored_uncertain_hosted_issuance_original_secret_recovery')
                metrics=dict(logical_before=r['stats']['before_bytes'],logical_after=r['stats']['after_bytes'],
                    app_zip_before=old_zip,app_zip_after=new_zip,profiles=r['stats']['profiles'],
                    transactions=r['stats']['transactions'])
                assert 0<metrics['logical_after']<metrics['logical_before'],metrics
                metrics.update(sql_dump_before=len(old_backup),sql_dump_after=len(new_backup))
                benchmark=dict(workload=before_population,physical_before=before_physical,physical_after=after_physical,
                    queries_before=before_queries,queries_after=after_queries,performance_before=before_performance,
                    performance_after=after_performance,migration_resources=resources,
                    environment=dict(mariadb=sql('SELECT VERSION()'),buffer_pool_bytes=int(sql('SELECT @@innodb_buffer_pool_size')),
                        page_size=int(sql('SELECT @@innodb_page_size')),php=subprocess.check_output(['php','-r','echo PHP_VERSION;'],text=True),
                        fixture='private socket MariaDB and loopback; synthetic method/state distribution; restored identical population',
                        workload_write_mix='20 bank, 10 gift; issue includes receipt fixture insertion and pin/admission; 30 reservations; existing proven settlements',
                        latency='nearest-rank p50/p95/p99; reads in-process, writes include process startup; single sequential client',
                        allocation='filesystem st_blocks*512; metadata sampled independently; process and disk peaks sampled at 25ms'))
            finally:
                server.shutdown();server.server_close();thread.join(timeout=5)
                merchant.shutdown();merchant.server_close();mthread.join(timeout=5)
    result=dict(complete=True,cases=len(checks),checks=checks,metrics=metrics,benchmark=benchmark,
        owned_socket_only=True,loopback_evidence=True,prior_commit=BASE,production_effects=0,
        candidate_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        candidate_tree=subprocess.check_output(['git','rev-parse','HEAD^{tree}'],cwd=ROOT,text=True).strip(),
        candidate_clean=not subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip())
    if args.report:args.report.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))

if __name__=='__main__':main()
