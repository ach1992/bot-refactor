#!/usr/bin/env python3
"""Actual v0.16.1 writer -> current representation on a private SQL fixture."""
from __future__ import annotations
import argparse
import gzip
import json
from pathlib import Path
import subprocess
import tarfile
import shutil
import zipfile
import tempfile
import time

import database_fixture as owned
from message_281_schema_plan import statements
from test_current_automatic_backup import DRIVER as BACKUP_DRIVER

ROOT=Path(__file__).resolve().parents[1]
BASE='5a24af8a000b5c717b5e8bc6b93658f757e6eb88'
DB=owned.NAMES[0]
PHP=r'''<?php
declare(strict_types=1);
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');$db->query("SET SESSION time_zone='+00:00'");
$GLOBALS['telegramWebhookSecret']='SyntheticMessageMigrationFixtureKey2026';
$GLOBALS['admin']=9001;$GLOBALS['botState']=['rewardChannel'=>'@fixture_report'];
require_once $root.'/messages/loader.php';
require_once $root.'/src/Finance/OperationalReports.php';
require_once $root.'/src/Finance/OperationalRetention.php';
require_once $root.'/src/Finance/ServiceDelivery.php';
require_once $root.'/src/Finance/DeliveryRetention.php';
require_once $root.'/src/Finance/ServiceConversionFacts.php';
$wire=0;$unknown=false;
function check($ok,string $label): void {if (!$ok) throw new RuntimeException($label);}
function sendMessage($text,$keys,$mode,$to) {
    global $wire,$unknown;
    ++$wire;return $unknown?(object)['ok'=>false]:fixtureMessageAck($to,10000+$wire);
}
function reportFacts(mysqli $db): array {
    $q=$db->query('SELECT '.achbotServiceConversionColumns().' FROM service_operations o'.
        achbotServiceConversionJoins().' ORDER BY o.id');
    $rows=achbotServiceConversionRetainedPage($db,$q->fetch_all(MYSQLI_ASSOC));
    return array_map(static fn($r)=>achbotServiceConversionFacts($r,achbotServiceConversionQuote($r)),$rows);
}
function originalFollowup(mysqli $db,array $r): array {
    $pay=$r['pay_row_id']===null?null:['id'=>(int)$r['pay_row_id']];
    if (achbotFollowupRetentionMarker($r)) {
        $v=achbotOperationalRetainedEvidence($db,$r,false);
        check($v!==null,'fixture_original_compact');
        return $v;
    }
    $event=null;
    $packet=function_exists('achbotPaymentEvidencePlainMarker')?
        achbotFollowupDecodePacket($db,$pay,$r,$r['pay_fingerprint'],$event):
        achbotFollowupDecodePacket($pay,$r,$r['pay_fingerprint'],$event);
    check($packet!==null,'fixture_original_followup:'.$r['id'].':'.$r['stage'].':'.substr($r['sealed_payload'],0,7).':'.($r['body_source_intent_id']??'root'));
    return ['event'=>$event,'content'=>$packet];
}
function originalDelivery(array $d): array {
    if (achbotDeliveryRetainedMarker($d)) {
        $p=achbotDeliveryRetainedDecode($d);check($p!==null,'fixture_original_delivery_compact');
        return $p;
    }
    if (function_exists('achbotServiceDeliveryOpenOriginal'))
        $body=achbotServiceDeliveryOpenOriginal($d,$d['effect_id']!==null);
    else $body=achbotPaymentEvidenceUnprotect(achbotServiceDeliveryPurpose((int)$d['service_operation_id'],
        (int)$d['ordinal'],(int)$d['effect_id'],(int)$d['order_id']),$d['sealed_payload']);
    check(is_array($body),'fixture_original_delivery');
    return ['binding'=>$body['binding'],'parts'=>$body['parts']];
}
function evidence(mysqli $db): array {
    $result=[];
    foreach (['payment_followup_intents','payment_delivery_intents'] as $table) {
        foreach ($db->query('SELECT * FROM '.$table.' ORDER BY id') as $r) {
            $body=$table==='payment_followup_intents'?originalFollowup($db,$r):originalDelivery($r);
            unset($r['sealed_payload'],$r['body_source_intent_id']);
            $result[$table][]=hash('sha256',json_encode([$r,$body],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE));
        }
    }
    return ['originals'=>$result,'conversion'=>reportFacts($db)];
}
if ($argv[4]==='seed') {
    // All full originals are written by the actual previous runtime.
    $db->query("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','manager'),('ADMIN_NOTIFY_9002','on')");
    for ($i=1;$i<=60;++$i) {
        $db->begin_transaction();
        $body=str_repeat('گزارش عملیات آزمایشی '.$i.' ',30);
        achbotOperationalReportStageLocked($db,'migration:'.$i,1001,9002,'orders',$body,
            '{"inline_keyboard":[]}',[str_repeat('جزئیات '.$i.' ',50)]);
        $db->commit();
    }
    $rows=$db->query("SELECT id FROM payment_followup_intents WHERE operational_ref='migration:1' ORDER BY id")->fetch_all(MYSQLI_ASSOC);
    check(achbotFollowupDispatchOne($db,(int)$rows[0]['id'])==='acknowledged','fixture_old_ack');
    $unknown=true;
    check(achbotFollowupDispatchOne($db,(int)$rows[1]['id'])==='unknown','fixture_old_unknown');
    $unknown=false;
    // A real original terminal duplicate must survive conversion of its
    // earlier full root, with the original authenticated journal intact.
    check(achbotOperationalReportDispatch($db,'migration:2'),'fixture_old_terminal_dispatch');
    $rootRow=achbotProviderRow($db,"SELECT * FROM payment_followup_intents WHERE operational_ref='migration:2'
        AND stage='operational_report_p1' ORDER BY id LIMIT 1");
    $duplicate=achbotProviderRow($db,"SELECT * FROM payment_followup_intents WHERE operational_ref='migration:2'
        AND stage='operational_report_p1' AND id>? ORDER BY id LIMIT 1",'i',[(int)$rootRow['id']]);
    $rootHistory=achbotFollowupRetentionHistoryLocked($db,$rootRow,null,true,false);
    $history=achbotFollowupRetentionHistoryLocked($db,$duplicate,null,true,false);
    check($rootHistory!==null && $history!==null,'fixture_old_duplicate_history');
    $proof=achbotFollowupDuplicateProof($duplicate,$history,$rootRow,$rootHistory,false);
    $q=achbotProviderStatement($db,'UPDATE payment_followup_intents SET sealed_payload=?,body_source_intent_id=?,
        updated_at=updated_at WHERE id=?','sii',[$proof,(int)$rootRow['id'],(int)$duplicate['id']]);$q->close();
    // Distinguish the typed confidential receipt from ordinary photo and
    // customer notifications. The fixture never redeems a real code.
    $db->query("INSERT INTO pays(id,hash_id,user_id,type,price,request_date,state)
        VALUES(100,'fixture-gift',1001,'INCREASE_WALLET',100,1700000000,'have_sent'),
              (101,'fixture-photo',1001,'INCREASE_WALLET',100,1700000000,'have_sent')");
    $db->begin_transaction();
    foreach ([9001,9002] as $staff) {
        achbotFollowupStoreLocked($db,100,null,'receipt_admitted','receipt_notice','send',(string)$staff,null,
            str_repeat('a',64),['text'=>'Synthetic redeemable code: FIXTURE_ONLY_GIFT_CODE','keys'=>null,'mode'=>'HTML']);
        achbotFollowupStoreLocked($db,101,null,'receipt_admitted','receipt_notice','send',(string)$staff,null,
            str_repeat('b',64),['text'=>str_repeat('ordinary receipt ',25),'keys'=>null,'mode'=>'HTML','photo'=>'fixture-file']);
    }
    $db->commit();
    // Real delivery storage/journal functions, with a synthetic original
    // binding at the storage boundary (no provider or financial effect).
    for ($i=1;$i<=3;++$i) {
        $quote=['request'=>['kind'=>'RENEW','quantity'=>1,'order_id'=>10+$i,'server_id'=>3,'price'=>0],'target'=>[]];
        $serialized=achbotServiceJson($quote);$sha=hash('sha256',$serialized);
        $q=achbotProviderStatement($db,"INSERT INTO service_operations(id,command_kind,command_ref,user_row_id,userid,
            kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at)
            SELECT ?,'checkout',?,id,userid,'RENEW',?,?,0,'completed',NOW(6),NOW(6) FROM users WHERE userid=1001",
            'isss',[$i,'migration-'.$i,$serialized,$sha]);$q->close();
        $b=['v'=>2,'service_id'=>$i,'quote_sha256'=>$sha,'ordinal'=>1,'user_id'=>1001,'effect_id'=>null,
            'order_id'=>10+$i,'server_id'=>3,'native_operation'=>null,'native_target_key'=>null,
            'account_effect_id'=>1,'audit_id'=>$i,'intent_sha256'=>str_repeat('c',64),'result_sha256'=>str_repeat('d',64)];
        $packet=['kind'=>'text','uid'=>1001,'text'=>str_repeat('original renewal notice '.$i.' ',45),
            'mode'=>'HTML','keys'=>'{"inline_keyboard":[]}'];
        // The pre-keyboard journal writer emitted precisely these four
        // text fields; the v0.16.1 storage writer still accepts them.
        if ($i===3) {unset($packet['keys']);$packet['mode']='plain';}
        $db->begin_transaction();$id=achbotServiceDeliveryInsertBindingLocked($db,$b,$packet);$db->commit();
        if ($i===2) {
            $db->begin_transaction();
            $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=? FOR UPDATE','i',[$id]);
            $p=achbotProviderRow($db,'SELECT *,1 AS due FROM payment_delivery_parts WHERE intent_id=? FOR UPDATE','i',[$id]);
            $claim=achbotDeliveryPartClaimLocked($db,$d,$p);$db->commit();
            $db->begin_transaction();
            $r=achbotDeliveryPartFinishLocked($db,$id,$claim['token'],['result'=>'acknowledged','code'=>null,
                'retry_after'=>null,'ack'=>['chat_id'=>1001,'message_id'=>55]]);$db->commit();
            check($r['state']==='acknowledged','fixture_old_delivery_ack');
            $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=?','i',[$id]);
            $journal=achbotDeliveryRetentionHistoryLocked($db,$d);
            check($journal!==null,'fixture_old_delivery_history');
            $proof='achdr1:'.achbotPaymentEvidenceProtect(achbotDeliveryRetentionPurpose($d),
                ['binding'=>$b,'parent'=>achbotDeliveryRetentionParent($d),'journal'=>$journal]);
            $q=achbotProviderStatement($db,'UPDATE payment_delivery_intents SET sealed_payload=?,updated_at=updated_at WHERE id=?',
                'si',[$proof,$id]);$q->close();
        }
    }
    // Original QR renderer + previous storage/journal writer at the
    // synthetic nonpaid binding boundary. Real purchase/nonpaid lifecycle
    // recovery is separately qualified; this covers discarded packet fields.
    $db->query("INSERT INTO service_effects(id,source_kind,source_ref,actor_userid,ordinal,
        operation_id,target_server_id,target_key,endpoint_sha256,plan_id,remote_username,
        requested_expire,requested_bytes,request_sha256,state,order_id)
        VALUES(70,'free_trial','trial:1001',1001,1,REPEAT('a',32),3,'fixture-native',
        REPEAT('b',64),7,'fixture-qr',1800000000,1073741824,REPEAT('c',64),'local_recorded',70)");
    $b=['v'=>3,'service_id'=>null,'source_kind'=>'free_trial','source_ref'=>'trial:1001','ordinal'=>1,
        'user_id'=>1001,'effect_id'=>70,'order_id'=>70,'server_id'=>3,'native_operation'=>str_repeat('a',32),
        'native_target_key'=>'fixture-native','native_request_sha256'=>str_repeat('c',64),
        'native_user_id'=>70,'native_created_at'=>'2026-01-01T00:00:00Z','remark'=>'fixture-qr',
        'uuid'=>'fixture-uuid','expire'=>1800000000,'link_sha256'=>hash('sha256','[]'),
        'token_sha256'=>hash('sha256','fixture-token')];
    $backup=[];
    for ($i=1;$i<=3;++$i) $backup[]='https://fixture.invalid/sub/'.str_repeat((string)$i,1450);
    $packet=['kind'=>'qr','uid'=>1001,'bot_url'=>'https://t.me/fixture_bot']+
        achbotPurchaseRenderPacket('pasarguard',['links'=>[],
            'subscription_url'=>'https://fixture.invalid/sub/synthetic','backup_urls'=>$backup],
            [],[],'fixture_bot','fixture-qr',1,1);
    $parts=achbotSubscriptionDeliveryParts($packet);
    check(count($parts)>=3 && $parts[0]['kind']==='qr','fixture_qr_multipart');
    $db->begin_transaction();achbotServiceDeliveryInsertBindingLocked($db,$b,$packet);$db->commit();
    echo json_encode(evidence($db),JSON_THROW_ON_ERROR);exit;
}
if ($argv[4]==='unclassified') {
    // Synthetic authenticated historical metadata, not a broken MAC.
    // Prove the old reader/splitter ignored the extra nested packet field.
    $id=(int)$argv[5];
    $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=?','i',[$id]);
    $purpose=achbotServiceDeliveryPurpose((int)$d['service_operation_id'],(int)$d['ordinal'],
        (int)$d['effect_id'],(int)$d['order_id']);
    $body=achbotPaymentEvidenceUnprotect($purpose,$d['sealed_payload']);
    $body['packet']['fixture_original_metadata']='unclassified historical value';
    $valid=$d['effect_id']===null?achbotServiceTextPacketValid($body['packet'],(int)$d['user_id']):
        achbotServiceBuyPacketValid($body['packet'],(int)$d['user_id']);
    check($valid && achbotSubscriptionDeliveryParts($body['packet'])===$body['parts'],'fixture_old_packet_ignored_metadata');
    $saved=achbotPaymentEvidenceProtect($purpose,$body);
    $q=achbotProviderStatement($db,'UPDATE payment_delivery_intents SET sealed_payload=?,payload_sha256=?,
        updated_at=updated_at WHERE id=?','ssi',[$saved,hash('sha256',$saved),$id]);$q->close();
    echo json_encode(['status'=>'PASS']);exit;
}
if ($argv[4]==='evidence') {
    echo json_encode(evidence($db),JSON_THROW_ON_ERROR);exit;
}
if ($argv[4]==='new') {
    $db->begin_transaction();
    achbotOperationalReportStageLocked($db,'migration:new',1001,9002,'orders',str_repeat('New report ',80));
    $db->commit();
    $rows=$db->query("SELECT * FROM payment_followup_intents WHERE operational_ref='migration:new' ORDER BY id")->fetch_all(MYSQLI_ASSOC);
    check(count($rows)===3 && $rows[0]['body_source_intent_id']===null,'fixture_new_root');
    foreach ($rows as $r) {
        check(str_starts_with($r['sealed_payload'],'achpa1:'),'fixture_new_plain');
        if ($r['id']!==$rows[0]['id']) check((int)$r['body_source_intent_id']===(int)$rows[0]['id'],'fixture_new_reference');
    }
    $unknown=true;check(achbotFollowupDispatchOne($db,(int)$rows[0]['id'])==='unknown','fixture_new_root_unknown');
    $unknown=false;check(achbotFollowupDispatchOne($db,(int)$rows[1]['id'])==='acknowledged','fixture_new_reference_independent');
    echo json_encode(['wire'=>$wire,'checks'=>['new_plain_shared_writer','unknown_root_independent_recipient']]);exit;
}
require_once $root.'/tools/message_storage_migration.php';
echo json_encode(achbotMessageStorageMigrate($db,$argv[4]==='apply'?$argv[5]:null),JSON_THROW_ON_ERROR);
'''
from operational_report_fixture import with_message_ack
PHP=with_message_ack(PHP)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-disposable',required=True,action='store_true')
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    checks=[]
    with tempfile.TemporaryDirectory(prefix='achbot-message-legacy-') as td:
        prior=Path(td)
        with (prior/'source.tar').open('wb') as f:
            subprocess.run(['git','archive','--format=tar',BASE],cwd=ROOT,stdout=f,check=True,timeout=30)
        with tarfile.open(prior/'source.tar') as tf:tf.extractall(prior,filter='data')
        (prior/'source.tar').unlink()
        with owned.owned_database(prior/'database/current-schema.sql',databases=tuple(owned.NAMES)) as (w,env):
            driver=w/'message_migration_fixture.php';driver.write_text(PHP)
            def sql(q,db=DB):return owned.sql_command(w,env,q,db).strip()
            def php(root,mode,*extra,db=DB,fail=None):
                p=subprocess.run(['php',str(driver),str(root),str(w/'mysql.sock'),db,mode,*extra],
                    env=env,capture_output=True,text=True,timeout=120)
                if fail is not None:
                    assert p.returncode!=0 and fail in p.stderr,p.stderr[-2000:]
                    return
                assert p.returncode==0,(mode,p.stderr[-3000:])
                return json.loads(p.stdout)
            def cli(mode,*extra,db=DB):
                env_cli={**env,'ACHBOT_MIGRATION_DB_NAME':db,'ACHBOT_MIGRATION_DB_USER':'root',
                    'ACHBOT_MIGRATION_DB_PASSWORD':'','ACHBOT_MIGRATION_DB_SOCKET':str(w/'mysql.sock'),
                    'ACHBOT_MIGRATION_WEBHOOK_SECRET':'SyntheticMessageMigrationFixtureKey2026'}
                p=subprocess.run(['php',str(ROOT/'tools/message_storage_migrate.php'),mode,*extra],
                    env=env_cli,capture_output=True,text=True,timeout=120)
                report=json.loads(p.stdout)
                assert not p.stderr and 'FIXTURE_ONLY_GIFT_CODE' not in p.stdout and 'SyntheticMessageMigrationFixtureKey2026' not in p.stdout
                return p.returncode,report
            def dump(db=DB):
                return subprocess.check_output(['mariadb-dump','--no-defaults','--socket='+str(w/'mysql.sock'),
                    '-uroot','--single-transaction','--skip-lock-tables','--skip-dump-date','--hex-blob',db],env=env,timeout=60)
            def snapshot(db=DB):
                return [sql(f"SELECT id,HEX(sealed_payload),payload_sha256 FROM {table} ORDER BY id",db)
                    for table in ('payment_followup_intents','payment_delivery_intents')]
            def protected(db=DB):
                tables=[t for t in sql('SHOW TABLES',db).splitlines() if t not in ('payment_followup_intents','payment_delivery_intents')]
                return [(name.removeprefix(db+'.'),checksum) for name,checksum in
                    (line.split('\t',1) for line in sql('CHECKSUM TABLE '+','.join(tables),db).splitlines())]
            before=php(prior,'seed');original=snapshot();other=protected()
            old_dump=dump()
            start=time.monotonic();plan=php(ROOT,'preview');preview_seconds=time.monotonic()-start
            assert snapshot()==original and protected()==other
            assert cli('preview')==(0,plan)
            checks.append('actual_previous_writer_read_only_preview_preserves_every_original')
            assert plan['tables']['payment_followup_intents']['dispositions']['migrated_reference']>0
            assert plan['tables']['payment_delivery_intents']['dispositions']=={'migrated_plain':3,'migrated_terminal_proof':1}
            restored=owned.NAMES[1]
            def restore(data):
                subprocess.run(['mariadb','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',restored],
                    input=data,env=env,capture_output=True,check=True,timeout=60)
            # Reuse the existing real dump/ZIP/scheduler delivery fixture.
            # Capture only the local ZIP; no Telegram or external provider.
            backup_driver=w/'message_backup.php';backup_driver.write_text(BACKUP_DRIVER)
            backup_temp=w/'message-backup-temp';backup_temp.mkdir(mode=0o700)
            binary=shutil.which('mariadb-dump',path=env['PATH'])
            assert binary
            def backup(root,label):
                app=w/('message-backup-'+label);app.mkdir(mode=0o700)
                archive=w/('message-backup-'+label+'.zip')
                child={**env,'TMPDIR':str(backup_temp),'FIXTURE_DB':restored,
                    'FIXTURE_USER':'root','FIXTURE_PASSWORD':'','FIXTURE_CHANNEL':'fixture-channel',
                    'ACHBOT_MYSQLDUMP_BIN':binary,'ACHBOT_MYSQLDUMP_SOCKET':str(w/'mysql.sock')}
                p=subprocess.run(['php',str(backup_driver),str(root),str(app),'success',str(archive)],
                    env=child,cwd=app,capture_output=True,text=True,timeout=60)
                assert p.returncode==0,(label,p.stderr[-2000:])
                assert json.loads(p.stdout)==dict(result=True,attempts=1,deliveries=1)
                assert not list(backup_temp.glob('achbot-backup-[0-9a-f]*'))
                with zipfile.ZipFile(archive) as z:
                    assert z.testzip() is None and z.namelist()==['bot_backup.sql']
                    raw=z.read('bot_backup.sql')
                size=archive.stat().st_size
                archive.unlink()
                return size,raw
            restore(old_dump)
            assert snapshot(restored)==original and protected(restored)==other
            assert php(prior,'evidence',db=restored)==before
            zip_before,backup_original=backup(prior,'before')
            restore(backup_original)
            assert snapshot(restored)==original and protected(restored)==other
            assert php(prior,'evidence',db=restored)==before
            checks.append('original_runtime_database_key_pairing_restores')
            # Exercise both text and QR rejection through the actual CLI.
            # Earlier followups and deliveries would already have been
            # updated when apply reaches the bad packet; the entire SQL
            # dump must remain byte-identical after the failed transaction.
            for selector in ('service_operation_id=1','service_operation_id IS NULL'):
                restore(old_dump)
                for statement in statements():sql(statement,restored)
                old_plan=php(ROOT,'preview',db=restored)
                ident=sql('SELECT id FROM payment_delivery_intents WHERE '+selector,restored)
                assert php(prior,'unclassified',ident,db=restored)=={'status':'PASS'}
                unchanged=dump(restored)
                for mode,extra in (('preview',()),('apply',(old_plan['plan_sha256'],))):
                    code,blocked=cli(mode,*extra,db=restored)
                    assert code==2 and blocked['reason']=='message_migration_delivery_packet_unclassified',blocked
                    assert dump(restored)==unchanged
            checks.append('authenticated_unclassified_text_and_qr_packet_fields_block_atomic_conversion')
            for statement in statements():sql(statement)
            code,blocked=cli('apply','0'*64)
            assert code==2 and blocked['status']=='BLOCK' and blocked['reason']=='message_migration_preview_changed'
            assert snapshot()==original and protected()==other
            checks.append('wrong_preview_rolls_back_entire_conversion')
            start=time.monotonic();code,result=cli('apply',plan['plan_sha256']);apply_seconds=time.monotonic()-start
            assert code==0 and result['status']=='PASS'
            assert result['tables']==plan['tables'] and result['plan_sha256']==plan['plan_sha256']
            assert php(ROOT,'evidence')==before and protected()==other
            checks.append('exact_source_wire_digest_and_conversion_facts_preserved')
            assert sql("SELECT COUNT(*) FROM payment_delivery_intents WHERE sealed_payload LIKE 'achpm1:%' AND service_operation_id=3")=='1'
            assert sql("SELECT COUNT(*) FROM payment_delivery_intents WHERE sealed_payload LIKE 'achpm1:%' AND service_operation_id IS NULL AND part_count>=3")=='1'
            checks.append('classified_keyless_text_and_qr_multipart_originals_preserved')
            assert sql("SELECT COUNT(*) FROM payment_followup_intents WHERE sealed_payload LIKE '%FIXTURE_ONLY_GIFT_CODE%'")=='0'
            assert sql("SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id=100 AND sealed_payload LIKE 'achpe1:%'")=='1'
            assert sql("SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id=100 AND body_source_intent_id IS NOT NULL")=='1'
            assert sql("SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id=101 AND sealed_payload LIKE 'achpe1:%'")=='0'
            checks.append('typed_gift_confidentiality_and_ordinary_photo_migration')
            again=php(ROOT,'preview')
            assert all(t['before_bytes']==t['after_bytes'] for t in again['tables'].values())
            migrated=snapshot();php(ROOT,'apply',again['plan_sha256'])
            assert snapshot()==migrated and php(ROOT,'evidence')==before
            checks.append('idempotent_conversion_no_rewrite_or_replay')
            new_dump=dump()
            restore(new_dump)
            assert snapshot(restored)==migrated and php(ROOT,'evidence',db=restored)==before
            checks.append('actual_sql_dump_restore_preserves_mixed_original_proofs')
            zip_after,backup_converted=backup(ROOT,'after')
            restore(backup_converted)
            assert snapshot(restored)==migrated and protected(restored)==other
            assert php(ROOT,'evidence',db=restored)==before
            checks.append('actual_application_zip_restores_original_and_converted_pairings')
            # Unknown or corrupted input is not disposable. The failed
            # preview is read-only and the previously validated data remains.
            sql("UPDATE payment_followup_intents SET sealed_payload='corrupt',updated_at=updated_at WHERE id=1")
            damaged=snapshot();php(ROOT,'preview',fail='message_migration_followup_original_invalid')
            assert snapshot()==damaged
            checks.append('unverifiable_original_blocks_without_mutation')
            checks.extend(php(ROOT,'new',db=restored)['checks'])
            metrics={'rows':sum(t['rows'] for t in plan['tables'].values()),
                'logical_before':sum(t['before_bytes'] for t in plan['tables'].values()),
                'logical_after':sum(t['after_bytes'] for t in plan['tables'].values()),
                'dump_before':len(old_dump),'dump_after':len(new_dump),
                'gzip_before':len(gzip.compress(old_dump,mtime=0)),'gzip_after':len(gzip.compress(new_dump,mtime=0)),
                'app_zip_before':zip_before,'app_zip_after':zip_after,
                'preview_seconds':preview_seconds,'apply_seconds':apply_seconds}
            assert metrics['logical_after']<metrics['logical_before'] and metrics['gzip_after']<metrics['gzip_before'],metrics
            assert 0<zip_after<zip_before,metrics
            report={'complete':True,'cases':len(checks),'checks':checks,'metrics':metrics,'source':BASE}
            args.report.write_text(json.dumps(report,indent=2)+'\n')
            print(json.dumps(report))
if __name__=='__main__':main()
