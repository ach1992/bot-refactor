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
require_once $root.'/tools/order_receipt_281_migration.php';
try {
    echo json_encode(achbotOrderReceiptMirrorMigrate($db,$argv[4]==='apply'?$argv[5]:null),JSON_THROW_ON_ERROR);
} catch (RuntimeException $e) {
    echo json_encode(['status'=>'BLOCK','reason'=>$e->getMessage()],JSON_THROW_ON_ERROR);exit(2);
}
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
            t=time.monotonic();plan=php(ROOT,'preview');preview=time.monotonic()-t
            assert bodies()==before and original_facts()==facts
            checks.append('exact_previous_reader_and_read_only_preview')
            assert plan['stats']['dispositions']['converted']==1004,plan['stats']
            assert plan['stats']['dispositions']['preserved_unknown']==5,plan['stats']
            assert php(ROOT,'apply','0'*64,code=2)['reason']=='receipt_mirror_preview_changed'
            assert bodies()==before and original_facts()==facts
            checks.append('changed_plan_rolls_back_all_rows')
            t=time.monotonic();result=php(ROOT,'apply',plan['plan_sha256']);elapsed=time.monotonic()-t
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
            after=bodies();again=php(ROOT,'preview')
            assert again['stats']['before_bytes']==again['stats']['after_bytes']
            assert php(ROOT,'apply',again['plan_sha256'])['status']=='PASS'
            assert bodies()==after and original_facts()==facts and php(ROOT,'read')==original
            checks.append('repeat_conversion_is_exact_noop')
            new_dump=dump()
            metrics=dict(rows=plan['stats']['rows'],converted=plan['stats']['dispositions']['converted'],
                logical_before=plan['stats']['before_bytes'],logical_after=plan['stats']['after_bytes'],
                dump_before=len(old_dump),dump_after=len(new_dump),gzip_before=len(gzip.compress(old_dump,mtime=0)),
                gzip_after=len(gzip.compress(new_dump,mtime=0)),preview_seconds=preview,apply_seconds=elapsed)
            assert metrics['logical_after']<metrics['logical_before'] and metrics['gzip_after']<metrics['gzip_before'],metrics
            report=dict(complete=True,status='PASS',cases=len(checks),checks=checks,metrics=metrics,source=BASE)
            args.report.write_text(json.dumps(report,indent=2)+'\n')
            print(json.dumps(report))
if __name__=='__main__':main()
