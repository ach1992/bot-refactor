#!/usr/bin/env python3
"""Actual prior receipt writer, private MariaDB and loopback evidence migration.

Merchant create responses are synthetic adapter fixtures. No production data,
provider account, Telegram, or installed runtime is used.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import threading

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
case 'hosted':
 require_once dirname($argv[1]).'/HostedReceipt.php';
 $db->begin_transaction();
 $r=achbotHostedReceiptReserveLocked($db,$id,1001,'nextpay',null,[],'fixture-merchant-credential');
 if ($r['status']!=='reserved') throw new RuntimeException('fixture_hosted_reserve');
 $db->commit();
 if ($spec['bind']) {
    $db->begin_transaction();
    $ref='fixture-merchant-'.$id;
    $result=achbotHostedReceiptBindLocked($db,$id,1001,$r,
        ['reference'=>$ref,'url'=>'https://nextpay.org/nx/gateway/payment/'.$ref]);
    $db->commit();
 } else $result=['status'=>'reserved'];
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
    if (!$profile) throw new RuntimeException('fixture_snapshot_profile');
    // Recompute invoice identity using the actual matching runtime. For the
    // old runtime preserve its original two separate columns during the call.
    $original=$db->query('SELECT * FROM payment_attempts WHERE id='.(int)$row['id'])->fetch_assoc();
    $pin=achbotCurrentReceiptPin($original)?achbotCreditInvoiceFingerprint($pay,$original):null;
    if ($pin!==null && $pin!==$original['wallet_invoice_sha256'])
        throw new RuntimeException('fixture_invoice_fingerprint');
    unset($row['wallet_merchant_profile'],$row['order_hash'],$row['local_amount_toman']);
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
 foreach (['pays','wallet_entries'] as $table)
    $result[$table]=hash('sha256',json_encode($db->query('SELECT * FROM '.$table.' ORDER BY id')->fetch_all(MYSQLI_ASSOC),JSON_THROW_ON_ERROR));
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
    args=parser.parse_args()
    checks=[]
    with tempfile.TemporaryDirectory(prefix='achbot-payment-original-') as td:
        prior=Path(td)
        with subprocess.Popen(['git','archive',BASE],cwd=ROOT,stdout=subprocess.PIPE) as archive:
            with tarfile.open(fileobj=archive.stdout,mode='r|') as t:
                t.extractall(prior,filter='data')
            assert archive.wait()==0
        with owned.owned_database(prior/'database/current-schema.sql') as (w,env):
            def sql(query,db=DB):
                return owned.sql_command(w,env,"SET time_zone='+00:00';"+query,db).strip()
            def ddl(db=DB,fail=False):
                p=subprocess.run(['mariadb','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',db],
                    input='\n'.join(statements()),env=env,text=True,capture_output=True,timeout=30)
                assert (p.returncode!=0)==bool(fail),(p.returncode,p.stderr)
                if fail: assert fail in p.stderr,p.stderr
            def migrate(mode,*extra,db=DB,key=KEY,fail=None):
                child={**env,'ACHBOT_MIGRATION_DB_NAME':db,'ACHBOT_MIGRATION_DB_USER':'root',
                    'ACHBOT_MIGRATION_DB_PASSWORD':'','ACHBOT_MIGRATION_DB_SOCKET':str(w/'mysql.sock'),
                    'ACHBOT_MIGRATION_WEBHOOK_SECRET':key}
                p=subprocess.run(['php',str(ROOT/'tools/payment_storage_migrate.php'),mode,*extra],
                    env=child,capture_output=True,text=True,timeout=60)
                assert not p.stderr,p.stderr
                r=json.loads(p.stdout)
                if fail: assert p.returncode==2 and r['reason']==fail,r
                else: assert p.returncode==0 and r['status']=='PASS',r
                return r
            sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{\"cartToCartAutoAcceptState\":\"on\",\"cartToCartAutoAcceptTime\":5,\"cartToCartAutoAcceptType\":2}')")
            server=evidence.Server(lambda:sql('SET innodb_lock_wait_timeout=1; UPDATE payment_attempts SET last_checked_at=NOW()'))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            driver=w/'payment-migration-fixture.php';driver.write_text(DRIVER)
            old_driver=w/'payment-migration-original.php';old_driver.write_text(DRIVER.replace('achbotPaymentEvidenceSnapshot($pay,$a)','achbotPaymentEvidenceSnapshot($a)'))
            base='http://127.0.0.1:'+str(server.server_port)
            def php(op,pid=0,root=prior,db=DB,**spec):
                p=subprocess.run(['php','-n','-d','extension=mysqlnd','-d','extension=mysqli',
                    '-d','extension=curl','-d','display_errors=stderr','-d','allow_url_fopen=0',
                    '-d','disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail',
                    str(old_driver if root==prior else driver),str(root/'src/Finance/PaymentEvidence.php'),str(w/'mysql.sock'),db,
                    json.dumps(dict(op=op,pay_id=pid,base=base,webhook=KEY,**spec)),'strict'],
                    env=env,capture_output=True,text=True,timeout=30)
                assert p.returncode==0,(op,p.stderr,p.stdout[-1000:])
                assert all(x.startswith('[AChBot] ') for x in p.stderr.splitlines()),p.stderr
                return json.loads(p.stdout)['result']
            def pay(name):
                sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('{name}',1001,'INCREASE_WALLET',100001,UNIX_TIMESTAMP()-600,'pending')")
                return int(sql(f"SELECT id FROM pays WHERE hash_id='{name}'"))
            def seed_api(method,name):
                pid=pay(name)
                intent=dict(v=1,method=method)
                if method=='bank_transfer':intent.update(account='synthetic',holder='fixture')
                else:intent['seller_url']='https://fixture.invalid'
                payload=json.dumps(intent,separators=(',',':'))
                sql(f"INSERT INTO payment_attempts(pay_row_id,provider,order_hash,quote_amount,quote_currency,local_amount_toman,checkout_url,created_at,wallet_invoice_sha256) VALUES ({pid},'{method}','{name}',100001,'toman',100001,'{payload}',UTC_TIMESTAMP()-INTERVAL 10 MINUTE,'')")
                assert php('issue',pid,method=method,api=True)=={'ok':True}
                if method=='bank_transfer':
                    intent['receipt_file_id']='receipt-'+name
                    payload=json.dumps(intent,separators=(',',':'))
                    sql(f"UPDATE pays SET state='have_sent',message_id=222,chat_id=9001 WHERE id={pid}; UPDATE payment_attempts SET stage='review',checkout_url='{payload}' WHERE pay_row_id={pid}")
                return pid
            try:
                issued=pay('hosted-issued'); uncertain=pay('hosted-uncertain')
                assert php('hosted',issued,bind=True)['status']=='issued'
                assert php('hosted',uncertain,bind=False)['status']=='reserved'
                bank_ids=[]
                for i in range(1,13):
                    pid=seed_api('bank_transfer',f'bank-{i}')
                    now=datetime.now(timezone.utc).replace(microsecond=0)
                    row=dict(id=i,public_uid='UID'+str(i),provider='BANK_FIXTURE',
                        provider_sms_id='provider'+str(i),sender='BANK',mobile_source='phone',
                        bank_key='fixture',rule_id=7,amount=100001,display_unit='toman',
                        sms_date=now.strftime('%Y-%m-%d'),sms_time=now.strftime('%H:%M:%S'),status='ready')
                    server.messages[str(i)]=dict(row)
                    assert php('reserve',pid,row=row),pid
                    if i!=12: assert php('consume',pid)['status']=='proven'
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
                snapshot=php('snapshot_all')
                original=dump_database(w,env,DB)
                # Backup scheduling writes LAST_BACKUP_TIME after delivery.
                # Run it on the restored fixture, not the migration source.
                restore_database(w,env,RESTORED,original)
                old_zip,old_backup=application_backup(w,env,RESTORED,prior,'payment-original')
                preview=migrate('preview')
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
                r=migrate('apply',preview['plan_sha256'])
                assert r['stats']==preview['stats']
                assert r['stats']['moved_profiles']==2 and r['stats']['converted_transactions']==13
                ddl()
                assert php('snapshot_all',root=ROOT)==snapshot
                checks.append('original_profile_invoice_operation_and_proof_identity')
                assert not {'wallet_merchant_profile','order_hash','local_amount_toman'} & {line.split('\t')[0] for line in sql('SHOW COLUMNS FROM payment_attempts').splitlines()}
                assert sql("SELECT COUNT(*) FROM payment_transactions WHERE evidence_payload LIKE 'achpa1:%'")=='13'
                assert code not in sql('SELECT evidence_payload FROM payment_transactions')
                checks.append('canonical_invoice_facts_one_profile_no_raw_code_copy')
                current=dump_database(w,env,DB)
                again=migrate('preview');assert again['stats']['converted_transactions']==0 and again['stats']['moved_profiles']==0
                migrate('apply',again['plan_sha256']);assert dump_database(w,env,DB)==current
                checks.append('repeat_conversion_no_rewrite')
                restore_database(w,env,RESTORED,current)
                new_zip,new_backup=application_backup(w,env,RESTORED,ROOT,'payment-current')
                restore_database(w,env,RESTORED,new_backup)
                assert php('snapshot_all',root=ROOT,db=RESTORED)==snapshot
                checks.append('converted_application_backup_restore')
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
                assert php('consume',bank_ids[-1],root=ROOT)['status']=='proven'
                assert sum(server.consumes.values())==12 and server.gift_consumes==1
                checks.append('original_pending_operation_resumes_once')
                metrics=dict(logical_before=r['stats']['before_bytes'],logical_after=r['stats']['after_bytes'],
                    app_zip_before=old_zip,app_zip_after=new_zip,profiles=r['stats']['profiles'],
                    transactions=r['stats']['transactions'])
                assert 0<metrics['logical_after']<metrics['logical_before'],metrics
            finally:
                server.shutdown();server.server_close();thread.join(timeout=5)
    result=dict(complete=True,cases=len(checks),checks=checks,metrics=metrics,
        owned_socket_only=True,loopback_evidence=True,prior_commit=BASE,production_effects=0)
    if args.report:args.report.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))

if __name__=='__main__':main()
