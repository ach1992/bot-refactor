#!/usr/bin/env python3
"""Lossless compact historical receipt references, using the exact prior reader."""
from __future__ import annotations
import argparse
import gzip
import json
import re
from pathlib import Path
import subprocess
import tarfile
import tempfile
import time

import database_fixture as owned
from test_message_storage_migration import application_backup,dump_database,restore_database

ROOT=Path(__file__).resolve().parents[1]
BASE='731210f8a666bcdb676a344b700fdda25460f37b'
HISTORICAL_BASE='5a24af8a000b5c717b5e8bc6b93658f757e6eb88'
PHP=r'''<?php
declare(strict_types=1);
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');$db->query("SET time_zone='+00:00'");
$GLOBALS['admin']=9001;
$GLOBALS['telegramWebhookSecret']='SyntheticReceiptStorageFixtureKey2026';
require_once $root.'/src/Finance/ReceiptNotices.php';
if ($argv[4]==='read') {
    $out=[];
    foreach ($db->query('SELECT * FROM pays ORDER BY id') as $pay)
        $out[(int)$pay['id']]=achbotReceiptMessageTargets($db,$pay);
    echo json_encode($out,JSON_THROW_ON_ERROR);exit;
}
if ($argv[4]==='journal') {
    require_once $root.'/src/Finance/FollowupAttempts.php';
    $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=1');
    foreach ([['receipt_notice',9002,71001],['view_9004',9004,71010],['customer',9005,71011]] as [$role,$who,$mid]) {
        $db->begin_transaction();
        achbotFollowupStoreLocked($db,1,null,'receipt_admitted',$role,'send',(string)$who,null,
            achbotPaymentEvidencePayFingerprint($pay),['text'=>'Synthetic receipt','keys'=>null,'mode'=>'HTML']);
        $r=achbotProviderRow($db,'SELECT * FROM payment_followup_intents WHERE pay_row_id=1 AND role=?','s',[$role]);
        $claim=achbotFollowupAttemptClaimLocked($db,$r,0,null,achbotFollowupDefaultWire($r));
        if ($claim['status']!=='claimed') throw new RuntimeException('fixture_claim');
        $db->commit();$db->begin_transaction();
        $finished=achbotFollowupAttemptFinishLocked($db,(int)$r['id'],$claim['token'],
            ['result'=>'acknowledged','code'=>null,'retry_after'=>null,'ack'=>['chat_id'=>$who,'message_id'=>$mid]]);
        if ($finished!=='acknowledged') throw new RuntimeException('fixture_finish');
        $db->commit();
    }
    echo json_encode(true);exit;
}
if ($argv[4]==='authorize') {
    $out=[];
    foreach ([1,2,4] as $id) {
        $db->begin_transaction();
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$id]);
        foreach ([[9001,71000],[9001,71003],[9002,71001],[9003,71002],[9004,71010],[9005,71011],[9002,71005],[9002,99999]] as [$chat,$mid])
            $out[$id][]=achbotReceiptTargetAllowed($db,$pay,['recipient'=>(string)$chat,'message_id'=>$mid,'role'=>'receipt_mirror']);
        $db->commit();
    }
    echo json_encode($out,JSON_THROW_ON_ERROR);exit;
}
if ($argv[4]==='benchmark') {
    $samples=['read_targets_ms'=>[],'locked_authorization_ms'=>[]];
    foreach (json_decode($argv[5],true,512,JSON_THROW_ON_ERROR) as $id) {
        $t=hrtime(true);
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$id]);
        $targets=achbotReceiptMessageTargets($db,$pay);
        $samples['read_targets_ms'][]=(hrtime(true)-$t)/1e6;
        if (!$targets) throw new RuntimeException('fixture_benchmark_targets');
        $last=$targets[count($targets)-1];
        $t=hrtime(true);$db->begin_transaction();
        if (!achbotReceiptTargetAllowed($db,$pay,['recipient'=>(string)$last['chat_id'],'message_id'=>$last['message_id'],'role'=>$last['role']]))
            throw new RuntimeException('fixture_benchmark_authorization');
        $db->commit();$samples['locked_authorization_ms'][]=(hrtime(true)-$t)/1e6;
    }
    echo json_encode($samples,JSON_THROW_ON_ERROR);exit;
}
throw new RuntimeException('fixture_reader_only');
'''

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-disposable',required=True,action='store_true')
    ap.add_argument('--report',type=Path,required=True)
    ap.add_argument('--benchmark-mirrors',type=int,default=1000)
    args=ap.parse_args()
    n=args.benchmark_mirrors
    if n<1000:ap.error('benchmark requires at least 1000 synthetic mirror documents')
    checks=[]
    with tempfile.TemporaryDirectory(prefix='achbot-receipt-original-') as td:
        prior=Path(td)
        with (prior/'source.tar').open('wb') as f:
            subprocess.run(['git','archive','--format=tar',BASE],cwd=ROOT,stdout=f,check=True,timeout=30)
        with tarfile.open(prior/'source.tar') as tf:tf.extractall(prior,filter='data')
        (prior/'source.tar').unlink()
        with owned.owned_database(prior/'database/current-schema.sql',
                seed_sql=owned.historical_seed((prior/'tools/database_fixture.py').read_text())) as (w,env):
            db,restored_db=owned.NAMES
            resources={};measured=owned.owned_resource_measurement(w,env,db,resources)
            tables=('pays','users','orders_list','payment_followup_intents','payment_followup_attempts')
            driver=w/'receipt-storage.php';driver.write_text(PHP)
            def sql(q,database=db):return owned.sql_command(w,env,q,database).rstrip('\n')
            def php(root,mode,*extra,code=0,database=db):
                p=subprocess.run(['php',str(driver),str(root),str(w/'mysql.sock'),database,mode,*extra],
                    env=env,capture_output=True,text=True,timeout=90)
                assert p.returncode==code,(mode,p.stderr[-3000:],p.stdout[:400])
                return json.loads(p.stdout)
            def migrate(mode,*extra,code=0,measure=None):
                config=dict(env,ACHBOT_MIGRATION_DB_NAME=db,ACHBOT_MIGRATION_DB_USER='root',
                    ACHBOT_MIGRATION_DB_PASSWORD='',ACHBOT_MIGRATION_DB_SOCKET=str(w/'mysql.sock'))
                cmd=['php',str(ROOT/'tools/order_receipt_281_migrate.php'),mode,*extra]
                p=measured(cmd,config,measure) if measure else subprocess.run(cmd,
                    env=config,capture_output=True,text=True,timeout=90)
                assert p.returncode==code,(mode,p.stderr[-3000:],p.stdout[:400])
                return json.loads(p.stdout)
            def seed(i,body,primary=(9001,71000)):
                raw='NULL' if body is None else "UNHEX('"+body.encode().hex()+"')"
                sql(f"""INSERT INTO pays(id,hash_id,user_id,type,price,request_date,state,chat_id,message_id,admins_messages,updated_at)
                    VALUES({i},'fixture-{i}',1001,'INCREASE_WALLET',100,1700000000,'paid',
                    '{primary[0]}',{primary[1]},{raw},'2026-01-01 01:02:03')""")
            def doc(pairs):
                return json.dumps([dict(chat_id=c,message_id=m) for c,m in pairs],separators=(',',':'))
            seed(1,doc([(9001,71000),(9002,71001),(9002,71001),(9003,71002)]))
            seed(2,doc([(9002,71001)]),primary=(9001,71003))
            seed(3,doc([('9002','71004'),(9223372036854775807,2147483648)]))
            seed(4,'[{"chat_id":9002,"message_id":71005,"other":"original evidence"}]')
            seed(5,'legacy opaque receipt evidence')
            seed(6,'[[9002,71006]]')
            seed(7,'[]')
            seed(8,None)
            seed(9,'[{"chat_id":9002,"chat_id":9003,"message_id":71007}]')
            seed(10,' [ { "chat_id":9002, "message_id":71008 } ] ')
            seed(11,'[{"chat_id":"0009002","message_id":71009}]')
            seed(12,'')
            # Approximate audited mirror-document and row-count ratios; all values synthetic.
            sql("""INSERT INTO pays(id,hash_id,user_id,type,price,request_date,state,chat_id,message_id,admins_messages,updated_at)
                SELECT 100+seq,CONCAT('fixture-many-',seq),1001,'INCREASE_WALLET',100,1700000000,'paid','9001',80000+seq,
                CONCAT('[{"chat_id":9002,"message_id":',90000+seq,'}',IF(MOD(seq,11)=0,
                  CONCAT(',{"chat_id":9003,"message_id":',100000+seq,'}'),''),']'),'2026-01-01 01:02:03'
                FROM seq_1_to_"""+str(n))
            total=round(n*125515/71873)
            users=round(total*64804/125515)
            orders=round(total*2221/125515)
            sql("""INSERT INTO pays(id,hash_id,user_id,type,price,request_date,state,admins_messages)
                SELECT 200+"""+str(n)+"""+seq,CONCAT('fixture-no-mirror-',seq),1001,'INCREASE_WALLET',100,1700000000,
                IF(MOD(seq,3)=0,'pending','declined'),IF(MOD(seq,2)=0,NULL,'[]') FROM seq_1_to_"""+str(total-n-12))
            sql("""INSERT INTO users(userid,name,username,refcode,date)
                SELECT 200000000+seq,'Synthetic customer',CONCAT('fixture-',seq),IF(MOD(seq,2)=0,'0',''),'1700000000'
                FROM seq_1_to_"""+str(users-3))
            sql("""INSERT INTO orders_list(userid,token,transid,fileid,server_id,remark,expire_date,link,amount,status,date)
                SELECT 200000000+seq,CONCAT('fixture-token-',seq),'',7,2,CONCAT('fixture-order-',seq),
                1900000000,JSON_ARRAY(CONCAT('fixture-original-',seq)),100,1,'1700000000' FROM seq_1_to_"""+str(orders))
            # Include genuine observed and non-observed consent states in
            # the predecessor fixture, before recording any original values.
            sql("UPDATE orders_list SET autoRenew='on' ORDER BY id LIMIT 1")
            sql("UPDATE orders_list SET autoRenew='on',status=0 ORDER BY id DESC LIMIT 1")
            assert php(prior,'journal') is True
            def table_facts(database,table,columns):
                return owned.table_value_projection(w,env,database,table,columns)
            def original_columns(database,retired):
                return {t:owned.surviving_table_columns(w,env,database,t,c) for t,c in retired.items()}
            stable_columns=original_columns(db,{'pays':{'admins_messages'},'users':{'refcode'},'orders_list':{'transid'},'service_operations':set()})
            def stable_facts(database):
                return {t:table_facts(database,t,c) for t,c in stable_columns.items()}
            def consent_facts(database):
                return owned.renewal_consent_values(w,env,database)
            def other_checks(database):
                remaining=[t for t in sql('SHOW TABLES',database).splitlines() if t not in ('pays','users','orders_list','service_operations')]
                return [(name.split('.')[-1],value) for name,value in
                    (line.split('\t',1) for line in sql('CHECKSUM TABLE '+','.join(remaining),database).splitlines())]
            def performance(root,database):
                ids=[1,2,3]+[101+(i*(n-1)//96) for i in range(97)]
                samples=php(root,'benchmark',json.dumps(ids),database=database)
                return {k:owned.latency_distribution(v) for k,v in samples.items()}
            def plans(root,database):
                source=(root/'src/Finance/ReceiptNotices.php').read_text()
                reader=source.split('function achbotReceiptMessageTargets',1)[1].split('function achbotReceiptTargetAllowed',1)[0]
                query=re.search(r'achbotProviderStatement\(\$db,"(SELECT a\.ack_chat_id,.*?ORDER BY a\.id)"',reader,re.S).group(1).replace('f.pay_row_id=?','f.pay_row_id=1')
                return {name:dict(sql=q,explain=json.loads(sql('EXPLAIN FORMAT=JSON '+q,database))) for name,q in
                    [('pay','SELECT * FROM pays WHERE id=1'),('journal',query)]}
            def original_facts():return table_facts(db,'pays',stable_columns['pays'])
            def bodies():return sql("SELECT id,IFNULL(HEX(admins_messages),'NULL') FROM pays ORDER BY id")
            def dump():return dump_database(w,env,db)
            facts=original_facts();before=bodies();old_dump=dump()
            stable=stable_facts(db);checksums=other_checks(db)
            original=php(prior,'read');authorization=php(prior,'authorize')
            restore_database(w,env,restored_db,old_dump)
            old_zip,old_sql=application_backup(w,env,restored_db,prior,'receipt-before')
            restore_database(w,env,restored_db,old_sql)
            assert stable_facts(restored_db)==stable and other_checks(restored_db)==checksums
            assert sql("SELECT id,IFNULL(HEX(admins_messages),'NULL') FROM pays ORDER BY id",restored_db)==before
            assert php(prior,'read',database=restored_db)==original
            assert php(prior,'authorize',database=restored_db)==authorization
            inventory_before=owned.owned_table_inventory(w,env,restored_db,tables)
            perf_before=performance(prior,restored_db);plans_before=plans(prior,restored_db)
            t=time.monotonic();plan=migrate('preview',measure='preview');preview=time.monotonic()-t
            assert bodies()==before and original_facts()==facts
            checks.append('exact_previous_reader_and_read_only_preview')
            assert plan['stats']['dispositions']['converted']==n+4,plan['stats']
            assert plan['stats']['dispositions']['preserved_unknown']==5,plan['stats']
            assert migrate('apply','0'*64,code=2)['reason']=='receipt_mirror_preview_changed'
            assert bodies()==before and original_facts()==facts
            checks.append('changed_plan_rolls_back_all_rows')
            t=time.monotonic();result=migrate('apply',plan['plan_sha256'],measure='apply');elapsed=time.monotonic()-t
            assert result['stats']==plan['stats']
            assert original_facts()==facts and php(ROOT,'read')==original
            assert original['1']==[dict(chat_id=9001,message_id=71000,role='receipt_primary'),
                dict(chat_id=9002,message_id=71001,role='receipt_mirror'),
                dict(chat_id=9003,message_id=71002,role='receipt_mirror'),
                dict(chat_id=9004,message_id=71010,role='receipt_mirror')]
            assert any(r['chat_id']==9002 and r['message_id']==71001 for r in original['2'])
            checks.append('exact_order_role_duplicates_and_cross_payment_pairs_preserved')
            previous=dict(x.split('\t',1) for x in before.splitlines())
            current=dict(x.split('\t',1) for x in bodies().splitlines())
            assert all(current[str(i)]==previous[str(i)] for i in [4,5,6,7,8,9,11,12])
            checks.append('opaque_unknown_duplicate_key_and_empty_originals_unchanged')
            assert sql("SELECT COUNT(*) FROM payment_message_refs")=='0'
            assert sql("SELECT COUNT(*) FROM payment_followup_intents")=='3'
            assert other_checks(db)==checksums, (set(other_checks(db))-set(checksums),set(checksums)-set(other_checks(db)))
            assert php(ROOT,'authorize')==authorization=={
                '1':[True,False,True,True,True,False,False,False],
                '2':[False,True,True,False,False,False,False,False],
                '4':[True,False,False,False,False,False,True,False]}
            checks.append('actual_ack_journal_and_per_payment_target_authorization_preserved')
            checks.append('no_new_global_message_ownership_or_dispatch')
            after=bodies();again=migrate('preview')
            assert again['stats']['before_bytes']==again['stats']['after_bytes']
            assert migrate('apply',again['plan_sha256'])['status']=='PASS'
            assert bodies()==after and original_facts()==facts and php(ROOT,'read')==original
            checks.append('repeat_conversion_is_exact_noop')
            from legacy_281_schema_plan import statements as legacy_plan
            ddl='\n\n'.join(legacy_plan())
            with tempfile.TemporaryFile() as f:
                f.write(ddl.encode());f.seek(0)
                p=measured(['mariadb','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',db],env,'retire_legacy',stdin=f)
                assert p.returncode==0,p.stderr
            assert stable_facts(db)==stable and other_checks(db)==checksums
            # Measure the actual historical compaction independently of
            # unrelated additive columns in the current adjacent release.
            compact_dump=dump()
            migrated_consent=owned.apply_and_verify_renewal_consent_migration(w,env,db)
            migrated_payment=owned.payment_transition_values(w,env,db)
            assert stable_facts(db)==stable and other_checks(db)==checksums
            new_dump=dump()
            restore_database(w,env,restored_db,new_dump)
            assert consent_facts(restored_db)==migrated_consent
            assert owned.payment_transition_values(w,env,restored_db)==migrated_payment
            new_zip,new_sql=application_backup(w,env,restored_db,ROOT,'receipt-after')
            metrics=dict(rows=plan['stats']['rows'],converted=plan['stats']['dispositions']['converted'],
                logical_before=plan['stats']['before_bytes'],logical_after=plan['stats']['after_bytes'],
                dump_before=len(old_dump),dump_after=len(compact_dump),gzip_before=len(gzip.compress(old_dump,mtime=0)),
                gzip_after=len(gzip.compress(compact_dump,mtime=0)),
                current_dump_after=len(new_dump),current_gzip_after=len(gzip.compress(new_dump,mtime=0)),
                preview_seconds=preview,apply_seconds=elapsed,
                app_zip_before=old_zip,app_zip_after=new_zip)
            assert metrics['logical_after']<metrics['logical_before'] and metrics['gzip_after']<metrics['gzip_before'],metrics
            restore_database(w,env,restored_db,new_sql)
            assert sql("SELECT id,IFNULL(HEX(admins_messages),'NULL') FROM pays ORDER BY id",restored_db)==after
            assert stable_facts(restored_db)==stable and other_checks(restored_db)==checksums
            assert consent_facts(restored_db)==migrated_consent
            assert owned.payment_transition_values(w,env,restored_db)==migrated_payment
            assert php(ROOT,'read',database=restored_db)==original
            assert php(ROOT,'authorize',database=restored_db)==authorization
            checks.append('compact_receipt_backup_restores_exact_reader_targets')
            benchmark=dict(workload=dict(pays=total,users=users,orders=orders,synthetic_mirror_documents=n,
                    fixture_edge_cases=12,read_and_authorization_samples=100),
                environment=dict(mariadb=sql('SELECT VERSION()'),php=subprocess.check_output(['php','-r','echo PHP_VERSION;'],text=True),
                    innodb_buffer_pool_bytes=int(sql('SELECT @@innodb_buffer_pool_size'))),
                physical_before=inventory_before,physical_after=owned.owned_table_inventory(w,env,restored_db,tables),
                performance_before=perf_before,performance_after=performance(ROOT,restored_db),
                query_plans_before=plans_before,query_plans_after=plans(ROOT,restored_db),migration_resources=resources)
            assert {t:int(sql('SELECT COUNT(*) FROM '+t)) for t in ('pays','users','orders_list')}=={'pays':total,'users':users,'orders_list':orders}
            checks.append('representative_matched_storage_query_and_resource_benchmark')
            old_db='fixture_retired_slots'
            old_schema=subprocess.check_output(['git','show',HISTORICAL_BASE+':database/current-schema.sql'],cwd=ROOT,text=True)
            def legacy(q):return owned.sql_command(w,env,q,old_db).rstrip('\n')
            def defs(database):
                return {t:owned.sql_command(w,env,'SHOW CREATE TABLE '+t,database).strip()
                    for t in owned.sql_command(w,env,'SHOW TABLES',database).splitlines()}
            sql('CREATE DATABASE '+old_db+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
            legacy(old_schema)
            # The integrated Package I constraint transition precedes
            # Package III's guarded retirement. No original message rows
            # exist in this isolated schema-equivalence fixture.
            from message_281_schema_plan import statements as message_transition
            for statement in message_transition():legacy(statement)
            from payment_281_schema_plan import statements as payment_transition
            for statement in payment_transition():legacy(statement)
            legacy("""INSERT INTO users(id,userid,name,username,refcode,date,wallet,refered_by)
                VALUES (1,1001,'Fixture','fixture','0','1700000000',-120,NULL),
                       (2,1002,'Second','second','','1700000001',300,1001);
                INSERT INTO orders_list(id,userid,token,transid,fileid,server_id,remark,uuid,expire_date,link,amount,status,date)
                VALUES (1,1001,'original-token','',7,2,'original-account','original-uuid',1900000000,'["vless://fixture"]',100,1,'1700000000');
                UPDATE orders_list SET autoRenew='on' WHERE id=1;
                INSERT INTO orders_list(id,userid,token,transid,fileid,server_id,remark,uuid,expire_date,link,amount,status,date,autoRenew)
                VALUES (2,1002,'second-token','',7,2,'second-account','second-uuid',1900000000,'[]',100,0,'1700000000','on');
                ALTER TABLE users AUTO_INCREMENT=300;
                ALTER TABLE orders_list AUTO_INCREMENT=400;""")
            historical_columns=original_columns(old_db,{'users':{'refcode'},'orders_list':{'transid'}})
            def facts_projection(database=old_db):
                return {t:table_facts(database,t,c) for t,c in historical_columns.items()}
            original=facts_projection()
            def assert_guard(column,table,reason):
                legacy("UPDATE "+table+" SET "+column+"='historical-nondefault' WHERE id=1")
                # The CLI runner handles DELIMITER exactly as deployment SQL does.
                try:
                    for statement in legacy_plan():legacy(statement)
                except RuntimeError as err:assert reason in str(err),str(err)
                else:raise AssertionError('unsafe drop accepted')
                assert legacy("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND COLUMN_NAME IN ('refcode','transid')")=='2'
                assert legacy("SELECT "+column+" FROM "+table+" WHERE id=1")=='historical-nondefault'
                assert facts_projection()==original
                legacy("UPDATE "+table+" SET "+column+"="+("'0'" if column=='refcode' else "''")+" WHERE id=1")
            assert_guard('refcode','users','legacy_281_meaningful_refcode')
            assert_guard('transid','orders_list','legacy_281_meaningful_transid')
            checks.append('both_nondefault_legacy_values_block_before_any_ddl')
            backup=subprocess.check_output(['mariadb-dump','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',
                '--single-transaction','--skip-lock-tables','--hex-blob',old_db],env=env,timeout=60)
            for statement in legacy_plan():legacy(statement)
            assert facts_projection()==original
            assert legacy("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND COLUMN_NAME IN ('refcode','transid')")=='0'
            assert legacy("SELECT TABLE_NAME,AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('users','orders_list') ORDER BY TABLE_NAME")=='orders_list\t400\nusers\t300'
            owned.apply_and_verify_renewal_consent_migration(w,env,old_db)
            assert facts_projection()==original
            assert legacy("SELECT TABLE_NAME,AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('users','orders_list') ORDER BY TABLE_NAME")=='orders_list\t400\nusers\t300'
            actual={k:owned.normalized_create_table(v) for k,v in defs(old_db).items()}
            canonical='fixture_current_schema'
            sql('CREATE DATABASE '+canonical+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
            sql((ROOT/'database/current-schema.sql').read_text(),canonical)
            expected={k:owned.normalized_create_table(v) for k,v in defs(canonical).items()}
            assert {k:owned.normalized_create_table(v) for k,v in defs(db).items()}==expected
            assert actual==expected,[t for t in sorted(set(actual)|set(expected)) if actual.get(t)!=expected.get(t)]
            checks.append('retired_slots_exact_schema_and_all_surviving_values')
            checks.append('adjacent_consent_baseline_and_backup_preserved')
            restored='fixture_retired_restore'
            sql('CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
            subprocess.run(['mariadb','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',restored],
                input=backup,env=env,check=True,capture_output=True,timeout=60)
            assert owned.sql_command(w,env,"SELECT refcode,wallet FROM users ORDER BY id",restored).rstrip('\n')=='0\t-120\n\t300'
            assert owned.sql_command(w,env,"SELECT transid,token FROM orders_list ORDER BY id",restored).rstrip('\n')=='\toriginal-token\n\tsecond-token'
            checks.append('original_schema_backup_restores_retired_slots')
            # DDL autocommits: stop at a verified partial state and recover
            # the entire original snapshot, not an old writer on mixed DDL.
            for statement in legacy_plan()[:2]:sql(statement,restored)
            assert sql("SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND COLUMN_NAME IN ('refcode','transid')",restored)=='transid'
            restore_database(w,env,restored,backup)
            assert sql("SELECT refcode,wallet FROM users ORDER BY id",restored)=='0\t-120\n\t300'
            assert sql("SELECT transid,token FROM orders_list ORDER BY id",restored)=='\toriginal-token\n\tsecond-token'
            assert facts_projection(restored)==original
            assert sql("SELECT TABLE_NAME,AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('users','orders_list') ORDER BY TABLE_NAME",restored)=='orders_list\t400\nusers\t300'
            checks.append('interrupted_legacy_ddl_recovers_original_backup')

            report=dict(complete=True,status='PASS',cases=len(checks),checks=checks,metrics=metrics,benchmark=benchmark,
                source=BASE,historical_source=HISTORICAL_BASE,
                candidate_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                candidate_tree=subprocess.check_output(['git','rev-parse','HEAD^{tree}'],cwd=ROOT,text=True).strip(),
                candidate_clean=not subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip(),
                owned_socket_only=True,production_effects=0)
            args.report.write_text(json.dumps(report,indent=2)+'\n')
            print(json.dumps(report))
if __name__=='__main__':main()
