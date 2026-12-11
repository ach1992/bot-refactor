#!/usr/bin/env python3
"""Lossless compact historical receipt references, using the exact prior reader."""
from __future__ import annotations
import argparse
import gzip
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import time

import database_fixture as owned

ROOT=Path(__file__).resolve().parents[1]
BASE='5a24af8a000b5c717b5e8bc6b93658f757e6eb88'
PHP=r'''<?php
declare(strict_types=1);
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');$db->query("SET time_zone='+00:00'");
$GLOBALS['admin']=9001;
require_once $root.'/src/Finance/ReceiptNotices.php';
if ($argv[4]==='read') {
    $out=[];
    foreach ($db->query('SELECT * FROM pays ORDER BY id') as $pay)
        $out[(int)$pay['id']]=achbotReceiptMessageTargets($db,$pay);
    echo json_encode($out,JSON_THROW_ON_ERROR);exit;
}
throw new RuntimeException('fixture_reader_only');
'''

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-disposable',required=True,action='store_true')
    ap.add_argument('--report',type=Path,required=True)
    args=ap.parse_args()
    checks=[]
    with tempfile.TemporaryDirectory(prefix='achbot-receipt-original-') as td:
        prior=Path(td)
        with (prior/'source.tar').open('wb') as f:
            subprocess.run(['git','archive','--format=tar',BASE],cwd=ROOT,stdout=f,check=True,timeout=30)
        with tarfile.open(prior/'source.tar') as tf:tf.extractall(prior,filter='data')
        (prior/'source.tar').unlink()
        with owned.owned_database(databases=(owned.NAMES[0],)) as (w,env):
            db=owned.NAMES[0]
            driver=w/'receipt-storage.php';driver.write_text(PHP)
            def sql(q):return owned.sql_command(w,env,q,db).rstrip('\n')
            def php(root,mode,*extra,code=0):
                p=subprocess.run(['php',str(driver),str(root),str(w/'mysql.sock'),db,mode,*extra],
                    env=env,capture_output=True,text=True,timeout=90)
                assert p.returncode==code,(mode,p.stderr[-3000:],p.stdout[:400])
                return json.loads(p.stdout)
            def migrate(mode,*extra,code=0):
                config=dict(env,ACHBOT_MIGRATION_DB_NAME=db,ACHBOT_MIGRATION_DB_USER='root',
                    ACHBOT_MIGRATION_DB_PASSWORD='',ACHBOT_MIGRATION_DB_SOCKET=str(w/'mysql.sock'))
                p=subprocess.run(['php',str(ROOT/'tools/order_receipt_281_migrate.php'),mode,*extra],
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
            # Representative one/two-mirror population; IDs and values are synthetic.
            sql("""INSERT INTO pays(id,hash_id,user_id,type,price,request_date,state,chat_id,message_id,admins_messages,updated_at)
                SELECT 100+seq,CONCAT('fixture-many-',seq),1001,'INCREASE_WALLET',100,1700000000,'paid','9001',80000+seq,
                CONCAT('[{"chat_id":9002,"message_id":',90000+seq,'}',IF(MOD(seq,5)=0,
                  CONCAT(',{"chat_id":9003,"message_id":',100000+seq,'}'),''),']'),'2026-01-01 01:02:03'
                FROM seq_1_to_1000""")
            cols=[v for v in sql("SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='pays' ORDER BY ORDINAL_POSITION").splitlines() if v!='admins_messages']
            def original_facts():
                projection=','.join("IFNULL(HEX(CAST("+chr(96)+c+chr(96)+" AS BINARY)),'NULL')" for c in cols)
                return sql('SELECT '+projection+' FROM pays ORDER BY id')
            def bodies():return sql("SELECT id,IFNULL(HEX(admins_messages),'NULL') FROM pays ORDER BY id")
            def dump():
                return subprocess.check_output(['mariadb-dump','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',
                    '--single-transaction','--skip-lock-tables','--skip-dump-date','--hex-blob',db],env=env,timeout=60)
            facts=original_facts();before=bodies();old_dump=dump()
            original=php(prior,'read')
            t=time.monotonic();plan=migrate('preview');preview=time.monotonic()-t
            assert bodies()==before and original_facts()==facts
            checks.append('exact_previous_reader_and_read_only_preview')
            assert plan['stats']['dispositions']['converted']==1004,plan['stats']
            assert plan['stats']['dispositions']['preserved_unknown']==5,plan['stats']
            assert migrate('apply','0'*64,code=2)['reason']=='receipt_mirror_preview_changed'
            assert bodies()==before and original_facts()==facts
            checks.append('changed_plan_rolls_back_all_rows')
            t=time.monotonic();result=migrate('apply',plan['plan_sha256']);elapsed=time.monotonic()-t
            assert result['stats']==plan['stats']
            assert original_facts()==facts and php(ROOT,'read')==original
            assert original['1']==[dict(chat_id=9001,message_id=71000,role='receipt_primary'),
                dict(chat_id=9002,message_id=71001,role='receipt_mirror'),
                dict(chat_id=9003,message_id=71002,role='receipt_mirror')]
            assert any(r['chat_id']==9002 and r['message_id']==71001 for r in original['2'])
            checks.append('exact_order_role_duplicates_and_cross_payment_pairs_preserved')
            previous=dict(x.split('\t',1) for x in before.splitlines())
            current=dict(x.split('\t',1) for x in bodies().splitlines())
            assert all(current[str(i)]==previous[str(i)] for i in [4,5,6,7,8,9,11,12])
            checks.append('opaque_unknown_duplicate_key_and_empty_originals_unchanged')
            assert sql("SELECT COUNT(*) FROM payment_message_refs")=='0'
            assert sql("SELECT COUNT(*) FROM payment_followup_intents")=='0'
            checks.append('no_new_global_message_ownership_or_dispatch')
            after=bodies();again=migrate('preview')
            assert again['stats']['before_bytes']==again['stats']['after_bytes']
            assert migrate('apply',again['plan_sha256'])['status']=='PASS'
            assert bodies()==after and original_facts()==facts and php(ROOT,'read')==original
            checks.append('repeat_conversion_is_exact_noop')
            new_dump=dump()
            metrics=dict(rows=plan['stats']['rows'],converted=plan['stats']['dispositions']['converted'],
                logical_before=plan['stats']['before_bytes'],logical_after=plan['stats']['after_bytes'],
                dump_before=len(old_dump),dump_after=len(new_dump),gzip_before=len(gzip.compress(old_dump,mtime=0)),
                gzip_after=len(gzip.compress(new_dump,mtime=0)),preview_seconds=preview,apply_seconds=elapsed)
            assert metrics['logical_after']<metrics['logical_before'] and metrics['gzip_after']<metrics['gzip_before'],metrics
            restored_mirrors='fixture_receipt_restore'
            sql('CREATE DATABASE '+restored_mirrors+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
            subprocess.run(['mariadb','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',restored_mirrors],
                input=new_dump,env=env,check=True,capture_output=True,timeout=60)
            assert owned.sql_command(w,env,"SELECT id,IFNULL(HEX(admins_messages),'NULL') FROM pays ORDER BY id",restored_mirrors).rstrip('\n')==after
            restored_reader=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),restored_mirrors,'read'],
                env=env,capture_output=True,text=True,timeout=90,check=True)
            assert json.loads(restored_reader.stdout)==original
            checks.append('compact_receipt_backup_restores_exact_reader_targets')
            from legacy_281_schema_plan import statements as legacy_plan
            old_db='fixture_retired_slots'
            old_schema=(prior/'database/current-schema.sql').read_text()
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
                ALTER TABLE users AUTO_INCREMENT=300;
                ALTER TABLE orders_list AUTO_INCREMENT=400;""")
            def facts_projection():
                data={}
                for table in ('users','orders_list'):
                    columns=legacy("SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='"+table+"' ORDER BY ORDINAL_POSITION").splitlines()
                    columns=[c for c in columns if c not in ('refcode','transid')]
                    expressions=','.join("IFNULL(HEX(CAST("+chr(96)+c+chr(96)+" AS BINARY)),'NULL')" for c in columns)
                    data[table]=legacy("SELECT "+expressions+" FROM "+table+" ORDER BY id")
                return data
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
            actual={k:owned.normalized_create_table(v) for k,v in defs(old_db).items()}
            expected={k:owned.normalized_create_table(v) for k,v in defs(db).items()}
            assert actual==expected,[t for t in sorted(set(actual)|set(expected)) if actual.get(t)!=expected.get(t)]
            checks.append('retired_slots_exact_schema_and_all_surviving_values')
            restored='fixture_retired_restore'
            sql('CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
            subprocess.run(['mariadb','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',restored],
                input=backup,env=env,check=True,capture_output=True,timeout=60)
            assert owned.sql_command(w,env,"SELECT refcode,wallet FROM users ORDER BY id",restored).rstrip('\n')=='0\t-120\n\t300'
            assert owned.sql_command(w,env,"SELECT transid,token FROM orders_list",restored).rstrip('\n')=='\toriginal-token'
            checks.append('original_schema_backup_restores_retired_slots')
            report=dict(complete=True,status='PASS',cases=len(checks),checks=checks,metrics=metrics,source=BASE)
            args.report.write_text(json.dumps(report,indent=2)+'\n')
            print(json.dumps(report))
if __name__=='__main__':main()
