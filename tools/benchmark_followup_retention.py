#!/usr/bin/env python3
"""Disposable real Wallet/outbox retention benchmark; no network or live DB."""
from __future__ import annotations
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import database_fixture as fixture

ROOT=Path(__file__).resolve().parents[1]
DB=fixture.NAMES[1]
DRIVER=r'''<?php
declare(strict_types=1);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');
require_once $root.'/src/Storage/Maintenance.php';
require_once $root.'/src/Wallet/Ledger.php';
require_once $root.'/src/Finance/WalletReports.php';
require_once $root.'/messages/loader.php';
$GLOBALS['admin']=9001;$GLOBALS['telegramWebhookSecret']='FixtureRetentionBenchmarkKey2026';
$GLOBALS['botState']=['rewardChannel'=>''];$wire=0;$unknown=false;
function check(bool $ok,string $reason): void {if (!$ok) throw new RuntimeException($reason);}
function sendMessage($text,$keys,$mode,$recipient) {
    global $db,$wire,$unknown;
    check((int)achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']===0,'wire_in_transaction');
    ++$wire;$id=(int)$GLOBALS['achbotTelegramDiagnosticContext']['followup_id'];
    return $unknown?(object)['ok'=>false]:
        (object)['ok'=>true,'result'=>(object)['chat'=>(object)['id'=>(int)$recipient],'message_id'=>100000+$id]];
}
function drain(mysqli $db): array {
    $times=[];$start=hrtime(true);
    do {
        $t=hrtime(true);$r=achbotStorageSlice($db,9001);$times[]=(hrtime(true)-$t)/1e6;
        check(in_array($r['status'],['idle','progress','ready','done'],true),'turn_'.$r['status']);
    } while ($r['status']!=='idle');
    sort($times);$n=count($times);
    return ['turns'=>$n,'seconds'=>(hrtime(true)-$start)/1e9,
        'median_ms'=>$times[(int)floor(($n-1)*.5)],'p95_ms'=>$times[(int)floor(($n-1)*.95)],'max_ms'=>$times[$n-1]];
}
if ($argv[4]==='seed') {
    $db->query('UPDATE users SET isAdmin=0 WHERE userid<>9001');
    $n=(int)$argv[5];$eligible=0;
    for ($i=1;$i<=$n;++$i) {
        $db->begin_transaction();
        $e=achbotWalletApplyLocked($db,1001,'admin_adjustment','bench-'.$i,1,100,9001);
        achbotWalletReportStageLocked($db,$e['id'],9001);
        $r=achbotProviderRow($db,'SELECT id FROM payment_followup_intents WHERE wallet_entry_id=? AND recipient=\'9001\'','i',[$e['id']]);
        check($db->commit(),'seed_commit');$id=(int)$r['id'];
        $unknown=$i%10===1;
        if ($i%10!==2) check(achbotFollowupDispatchOne($db,$id)===($unknown?'unknown':'acknowledged'),'seed_dispatch');
        if ($i%10>2) {
            // Only fixture timestamps move; the original financial source is unchanged.
            $db->query("UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 120 DAY,
                updated_at=updated_at-INTERVAL 120 DAY,dispatched_at=dispatched_at-INTERVAL 120 DAY,acknowledged_at=acknowledged_at-INTERVAL 120 DAY WHERE id=".$id);
            $db->query("UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 120 DAY,
                finished_at=finished_at-INTERVAL 120 DAY WHERE intent_id=".$id);
            ++$eligible;
        }
    }
    echo json_encode(['eligible'=>$eligible,'wire'=>$wire],JSON_THROW_ON_ERROR);exit;
}
if ($argv[4]==='verify') {
    $s=achbotProviderStatement($db,"SELECT id FROM payment_followup_intents WHERE sealed_payload LIKE 'achfr1:%' ORDER BY id");
    $n=0;foreach ($s->get_result() as $r) {
        check(achbotFollowupDispatchOne($db,(int)$r['id'])==='acknowledged','restored_replay');++$n;
    }
    $s->close();check($wire===0,'duplicate_wire');echo json_encode(['verified'=>$n,'wire'=>$wire]);exit;
}
$r=achbotStorageBeginPreview($db,9001,9001,'delivery');check($r['status']==='previewing','preview_begin');
$preview=drain($db);$row=achbotStorageRequest($db,$r['request']['token']);check($row['state']==='ready','preview_ready');
$preview['request']=$row;
$r=achbotStorageControl($db,9001,9001,$row['token'],(int)$row['control_version'],'confirm');
check($r['status']==='queued','confirm');$cleanup=drain($db);
$cleanup['request']=achbotStorageRequest($db,$row['token']);check($cleanup['request']['state']==='done','cleanup_done');
$r=achbotStorageBeginPreview($db,9001,9001,'delivery');$repeat=drain($db);
$repeat['request']=achbotStorageRequest($db,$r['request']['token']);
check((int)$repeat['request']['preview_eligible']===0,'repeat_eligible');check($wire===0,'cleanup_wire');
echo json_encode(compact('preview','cleanup','repeat'),JSON_THROW_ON_ERROR);
'''
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-disposable',action='store_true',required=True)
    p.add_argument('--rows',type=int,default=1000);p.add_argument('--report',type=Path)
    args=p.parse_args()
    if args.rows<=0:p.error('positive fixture row count required')
    with fixture.owned_database(databases=(DB,)) as (w,env):
        def sql(q,db=DB):return fixture.sql_command(w,env,q,db).strip()
        socket=str(w/'mysql.sock')
        client=['mariadb','--no-defaults','--default-character-set=utf8mb4','--protocol=SOCKET',
                '--socket='+socket,'-uroot','--batch','--skip-column-names','--raw']
        driver=w/'followup_benchmark.php';driver.write_text(DRIVER)
        def php(mode,db=DB):
            r=subprocess.run(['php',str(driver),str(ROOT),socket,db,mode,str(args.rows)],
                env=env,capture_output=True,text=True,timeout=240)
            assert r.returncode==0,(r.stdout[-2000:],r.stderr[-2000:])
            return json.loads(r.stdout)
        def checksum(t,db=DB):return sql('CHECKSUM TABLE '+t,db).split('\t')[-1]
        table='payment_followup_intents'
        seed=php('seed')
        inventory_query=(ROOT/'tools/storage_reclaim_inventory.sql').read_text()
        def inventory():
            # Execute the exact read-only operator inventory, not an assumed
            # layout based on the current global file_per_table setting.
            columns=('schema','table','engine','estimated_rows','data_bytes',
                     'index_bytes','estimated_free_bytes','space','file_bytes',
                     'allocated_bytes','filename','layout')
            rows=[dict(zip(columns,r.split('\t'),strict=True))
                  for r in sql(inventory_query).splitlines()]
            assert all(r['schema']==DB for r in rows)
            return {r['table']:r for r in rows}
        def snapshot():
            sql('ANALYZE TABLE '+table)
            inv=inventory()
            assert set(inv)==fixture.current_schema_tables()
            meta=inv[table]
            assert meta['engine']=='InnoDB' and meta['layout']=='file_per_table',meta
            reported=Path(meta['filename'])
            if not reported.is_absolute():reported=w/'data'/reported
            f=reported.stat()
            assert reported.resolve()==(w/'data'/DB/(table+'.ibd')).resolve()
            assert int(meta['file_bytes'])==f.st_size and int(meta['allocated_bytes'])==f.st_blocks*512,meta
            vals=sql(f'SELECT COUNT(*),SUM(OCTET_LENGTH(sealed_payload)) FROM {table}').split('\t')
            fs=reported.parent.stat()
            v=os.statvfs(reported.parent)
            return dict(rows=int(vals[0]),payload_bytes=int(vals[1]),physical_file_bytes=f.st_size,
                        allocated_bytes=f.st_blocks*512,metadata_free_bytes=int(meta['estimated_free_bytes']),
                        metadata_data_bytes=int(meta['data_bytes']),metadata_index_bytes=int(meta['index_bytes']),
                        tablespace_id=int(meta['space']),layout=meta['layout'],
                        filesystem_available_bytes=v.f_bavail*v.f_frsize,filesystem_device=fs.st_dev)
        def backup(path):
            start=time.monotonic()
            with path.open('wb') as f:
                subprocess.run(['mariadb-dump','--no-defaults','--socket='+socket,'-uroot',
                    '--single-transaction','--skip-lock-tables','--quick','--skip-comments',DB],
                    env=env,stdout=f,stderr=subprocess.PIPE,check=True,timeout=180)
            z=path.with_suffix('.gz')
            with path.open('rb') as source,gzip.open(z,'wb',compresslevel=6) as target:shutil.copyfileobj(source,target)
            return dict(sql_bytes=path.stat().st_size,gzip_bytes=z.stat().st_size,seconds=time.monotonic()-start)
        fields=sql(f"SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='{table}' AND COLUMN_NAME<>'sealed_payload' ORDER BY ORDINAL_POSITION").splitlines()
        dims=','.join('`'+f+'`' for f in fields)
        def digest(q):return hashlib.sha256(sql(q).encode()).hexdigest()
        original=digest(f'SELECT {dims} FROM {table} ORDER BY id')
        protected_where="state<>'acknowledged' OR updated_at>NOW()-INTERVAL 90 DAY"
        protected=digest(f'SELECT * FROM {table} WHERE {protected_where} ORDER BY id')
        original_tables={t:checksum(t) for t in ['users','wallet_entries','payment_followup_attempts','pays','service_operations','payment_delivery_intents']}
        before=snapshot();backup_before=backup(w/'before.sql')
        assert before['rows']==args.rows,before
        result=php('run');after=snapshot()
        assert int(result['preview']['request']['preview_eligible'])==seed['eligible'],result
        assert int(result['cleanup']['request']['processed_count'])==seed['eligible'],result
        assert int(result['cleanup']['request']['payload_bytes'])==before['payload_bytes']-after['payload_bytes']
        assert before['rows']==after['rows'] and digest(f'SELECT {dims} FROM {table} ORDER BY id')==original
        assert digest(f'SELECT * FROM {table} WHERE {protected_where} ORDER BY id')==protected
        assert {t:checksum(t) for t in original_tables}==original_tables
        backup_after=backup(w/'after.sql')
        restored='retention_restore'
        sql('CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci',None)
        start=time.monotonic()
        with (w/'after.sql').open('rb') as f:
            subprocess.run(client+[restored],env=env,stdin=f,capture_output=True,check=True,timeout=180)
        checks={t:checksum(t)==checksum(t,restored) for t in fixture.current_schema_tables()}
        assert all(checks.values()),checks
        verify=php('verify',restored);assert verify=={'verified':seed['eligible'],'wire':0},verify
        restore_seconds=time.monotonic()-start
        # Physical maintenance is separate from logical cleanup. Verify all
        # original table checksums across the actual isolated rebuild, not
        # merely that the compacted replay still works.
        before_rebuild={t:checksum(t) for t in fixture.current_schema_tables()}
        start=time.monotonic();rebuild_result=sql('OPTIMIZE TABLE '+table);rebuild_seconds=time.monotonic()-start
        assert any(row.split('\t')[-2:]==['status','OK'] for row in rebuild_result.splitlines()),rebuild_result
        physical=snapshot()
        assert before_rebuild=={t:checksum(t) for t in fixture.current_schema_tables()}
        assert php('verify')==verify
        # The current global default is not proof of an existing table's
        # physical layout. Create a shared-space probe solely in this owned
        # private fixture, then restore the default before inventory.
        assert sql('SELECT @@global.innodb_file_per_table')=='1'
        sql('SET GLOBAL innodb_file_per_table=OFF')
        try:
            sql('CREATE TABLE storage_shared_probe(id INT PRIMARY KEY) ENGINE=InnoDB')
        finally:
            sql('SET GLOBAL innodb_file_per_table=ON')
        probe=inventory()['storage_shared_probe']
        assert probe['space']=='0' and probe['layout']=='shared_system',probe
        out=dict(status='PASS',complete=True,synthetic_rows=args.rows,eligible=seed['eligible'],
            physical_inventory_verified=True,physical_rebuild_all_checksums_exact=True,
            shared_space_layout_verified=True,
            before=before,after_logical=after,after_rebuild=physical,backup_before=backup_before,backup_after=backup_after,
            restored_tables=len(checks),restore_seconds=restore_seconds,rebuild_seconds=rebuild_seconds,
            original_dimensions_exact=True,protected_rows_exact=True,original_ledger_attempts_exact=True,
            restored_replay=verify,external_requests=0,production_mutations=0,**result)
        if args.report:args.report.write_text(json.dumps(out,indent=2)+'\n')
        print(json.dumps(out))
if __name__=='__main__':main()
