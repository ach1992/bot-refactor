#!/usr/bin/env python3
"""Measure real closed-draft coordinator, exact facts, backup and allocation.

Synthetic identities on the private socket-only MariaDB fixture. Not a
production forecast or a hardware-independent CI throughput requirement.
"""
from __future__ import annotations
import argparse
import gzip
import json
import subprocess
import time
from pathlib import Path
import database_fixture as fixture

ROOT=Path(__file__).resolve().parents[1]
DB=fixture.NAMES[1]
DRIVER=r'''<?php
declare(strict_types=1);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');
require_once $root.'/src/Storage/Maintenance.php';
require_once $root.'/src/Finance/ServiceHistory.php';
require_once $root.'/src/Customers/Audience.php';
$clock=(int)$argv[5];
function requireFact(bool $ok,string $reason): void {
    if (!$ok) throw new RuntimeException($reason);
}
function reportFacts(mysqli $db,int $clock): array {
    $windows=['week'=>$clock-7*86400,'month'=>$clock-30*86400,'year'=>$clock-365*86400];
    $result=['incoming'=>achbotIncomingPaymentSummary($db),
        'incoming_month'=>achbotIncomingPaymentSummary($db,null,$windows['month'],$clock),
        'sales'=>achbotServiceSalesSummary($db,$windows,$clock),
        'purchase_count'=>achbotServicePurchaseCount($db,1,$clock)];
    foreach ([0,7,30,365] as $days)
        $result['abandoned_'.$days]=achbotAudienceCount($db,['kind'=>'abandoned_buy','days'=>$days],$clock);
    // Old pending selectors have a future expiry but a newer successor.
    // Use actual production eligibility, not merely a stored state count.
    $q=achbotProviderStatement($db,"SELECT * FROM pays WHERE hash_id LIKE 'old-%' ORDER BY id LIMIT 20");
    foreach ($q->get_result() as $pay) {
        $result['stale'][$pay['hash_id']]=[achbotPayUxHasNewer($db,$pay),achbotPayUxUnclaimedDraftUsable($db,$pay)];
        requireFact($result['stale'][$pay['hash_id']]===[true,false],'stale_selector_changed');
    }
    $q->close();
    return $result;
}
function drain(mysqli $db): array {
    $times=[];$start=hrtime(true);
    do {
        $t=hrtime(true);$r=achbotStorageSlice($db,9001);
        $times[]=(hrtime(true)-$t)/1e6;
        requireFact(in_array($r['status'],['idle','progress','ready','done'],true),'unexpected_turn_'.$r['status']);
    } while ($r['status']!=='idle');
    sort($times);$n=count($times);
    return ['turns'=>$n,'seconds'=>(hrtime(true)-$start)/1e9,'median_ms'=>$times[(int)floor(($n-1)/2)],
        'p95_ms'=>$times[(int)floor(($n-1)*.95)],'max_ms'=>$times[$n-1]];
}
if ($argv[4]==='reports') {echo json_encode(reportFacts($db,$clock),JSON_THROW_ON_ERROR);exit;}
$before=reportFacts($db,$clock);
$start=hrtime(true);$r=achbotStorageBeginPreview($db,9001,9001,'abandoned_checkout');
requireFact($r['status']==='previewing','preview_begin');
$preview=drain($db);
$row=achbotStorageRequest($db,$r['request']['token']);
requireFact($row['state']==='ready','preview_not_ready');
$preview['request']=$row;
$r=achbotStorageControl($db,9001,9001,$row['token'],(int)$row['control_version'],'confirm');
requireFact($r['status']==='queued','confirm_failed');
$cleanup=drain($db);
$after=reportFacts($db,$clock);
requireFact($after===$before,'report_facts_changed');
$cleanup['request']=achbotStorageRequest($db,$row['token']);
requireFact($cleanup['request']['state']==='done','not_done');
$again=achbotStorageBeginPreview($db,9001,9001,'abandoned_checkout');
$repeat=drain($db);
$repeat['request']=achbotStorageRequest($db,$again['request']['token']);
requireFact((int)$repeat['request']['preview_eligible']===0,'repeated_eligible');
echo json_encode(['before'=>$before,'after'=>$after,'preview'=>$preview,'cleanup'=>$cleanup,
    'repeat_preview'=>$repeat,'total_seconds'=>(hrtime(true)-$start)/1e9],JSON_THROW_ON_ERROR);
'''

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-disposable',action='store_true',required=True)
    p.add_argument('--users',type=int,default=3000)
    p.add_argument('--report',type=Path)
    args=p.parse_args()
    if args.users<=0:p.error('positive synthetic user count required')
    n=args.users;clock=int(time.time())
    with fixture.owned_database(databases=(DB,)) as (w,env):
        def sql(q,db=DB):return fixture.sql_command(w,env,q,db).strip()
        client=['mariadb','--no-defaults','--default-character-set=utf8mb4','--protocol=SOCKET',
                '--socket='+str(w/'mysql.sock'),'-uroot','--batch','--skip-column-names','--raw']
        def checksum(t,db=DB):return sql('CHECKSUM TABLE '+t,db).split('\t')[-1]
        sql(f"""INSERT INTO users(userid,name,username,refcode,date,is_agent,first_start)
            SELECT 100000+seq,'Synthetic','synthetic','0','1700000000',MOD(seq,5)=0,'sent'
            FROM seq_1_to_{n}""")
        # Every owner has a stale pending predecessor, an old positively
        # unissued terminal draft, and a distinct uncertain issued-reference
        # row. Only the middle record is eligible. Historical paid BUY and
        # top-up facts on different subsets exercise reports/rankings.
        cols="hash_id,user_id,type,plan_id,server_id,price,day,volume,request_date,state,updated_at,description,provider_snapshot,checkout_draft_context,draft_expires_at,payid"
        sql(f"""INSERT INTO pays({cols}) SELECT CONCAT('old-',seq),100000+seq,'BUY_SUB',1+MOD(seq,9),1+MOD(seq,4),
            100+seq,0,0,{clock},'pending',NOW(),NULL,NULL,'{{"version":1}}',{clock+3600},NULL FROM seq_1_to_{n}""")
        sql(f"""INSERT INTO pays({cols}) SELECT CONCAT('expired-',seq),100000+seq,'BUY_SUB',1+MOD(seq,9),1+MOD(seq,4),
            100+seq,0,0,{clock}-86400*(12+MOD(seq,20)),'expired',FROM_UNIXTIME({clock}-86400*(11+MOD(seq,20))),
            REPEAT(SHA2(CONCAT('desc',seq),256),48),JSON_OBJECT('fixture',REPEAT(SHA2(CONCAT('pin',seq),256),16)),
            JSON_OBJECT('version',1,'fixture',REPEAT(SHA2(CONCAT('context',seq),256),32)),
            {clock}-86400*(12+MOD(seq,20))+1800,NULL FROM seq_1_to_{n}""")
        sql(f"""INSERT INTO pays({cols}) SELECT CONCAT('issued-',seq),100000+seq,'BUY_SUB',1+MOD(seq,9),1+MOD(seq,4),
            200+seq,0,0,{clock}-86400*(12+MOD(seq,20)),'expired',FROM_UNIXTIME({clock}-86400*(11+MOD(seq,20))),
            REPEAT(SHA2(CONCAT('issued',seq),256),12),NULL,'{{"version":1}}',
            {clock}-86400*(12+MOD(seq,20))+1800,CONCAT('synthetic-unknown-',seq) FROM seq_1_to_{n}""")
        sql(f"""INSERT INTO pays({cols}) SELECT CONCAT('historical-',seq),100000+seq,
            IF(MOD(seq,2)=0,'BUY_SUB','INCREASE_WALLET'),1+MOD(seq,9),1+MOD(seq,4),1000+seq,0,0,
            {clock}-86400*(10+MOD(seq,60)),'paid',FROM_UNIXTIME({clock}-86400*(10+MOD(seq,60))),NULL,NULL,NULL,NULL,NULL
            FROM seq_1_to_{n} WHERE MOD(seq,3)=0""")
        def snapshot():
            sql('ANALYZE TABLE pays')
            values=sql("SELECT TABLE_ROWS,DATA_LENGTH,INDEX_LENGTH,DATA_FREE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='pays'").split('\t')
            f=(w/'data'/DB/'pays.ibd').stat()
            return dict(rows=int(sql('SELECT COUNT(*) FROM pays')),
                estimated_rows=int(values[0]),data_bytes=int(values[1]),index_bytes=int(values[2]),reusable_bytes=int(values[3]),
                physical_file_bytes=f.st_size,allocated_bytes=f.st_blocks*512,
                payload_bytes=int(sql("SELECT COALESCE(SUM(COALESCE(OCTET_LENGTH(description),0)+COALESCE(OCTET_LENGTH(provider_snapshot),0)+COALESCE(OCTET_LENGTH(addon_scope_snapshot),0)+COALESCE(OCTET_LENGTH(checkout_draft_context),0)),0) FROM pays")))
        def backup(path):
            start=time.monotonic()
            with path.open('wb') as f:
                subprocess.run(['mariadb-dump','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',
                    '--single-transaction','--skip-lock-tables','--quick','--skip-comments',DB],
                    env=env,stdout=f,stderr=subprocess.PIPE,check=True,timeout=180)
            z=path.with_suffix('.sql.gz')
            with path.open('rb') as source,gzip.open(z,'wb',compresslevel=6) as target:
                import shutil
                shutil.copyfileobj(source,target)
            return dict(sql_bytes=path.stat().st_size,gzip_bytes=z.stat().st_size,seconds=time.monotonic()-start)
        driver=w/'draft_benchmark.php';driver.write_text(DRIVER)
        def php(mode,db=DB):
            r=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),db,mode,str(clock)],
                env=env,capture_output=True,text=True,timeout=240)
            assert r.returncode==0,(r.stdout[-2000:],r.stderr[-2000:])
            return json.loads(r.stdout)
        dims="id,hash_id,user_id,type,plan_id,server_id,price,day,volume,request_date,state,updated_at,draft_expires_at,payid"
        def digest(query):
            import hashlib
            h=hashlib.sha256()
            proc=subprocess.Popen(client+[DB,'-e',query],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            for b in iter(lambda:proc.stdout.read(1024*1024),b''):h.update(b)
            err=proc.stderr.read();assert proc.wait(timeout=30)==0,err
            return h.hexdigest()
        original_dims=digest('SELECT '+dims+' FROM pays ORDER BY id')
        protected=digest("SELECT * FROM pays WHERE hash_id NOT LIKE 'expired-%' ORDER BY id")
        before=snapshot();backup_before=backup(w/'before.sql')
        # Measure the actual indexed keyset selector at a representative
        # noninitial cursor. No customer data or external requests.
        t=sql("SELECT updated_at FROM pays WHERE hash_id='expired-1'")
        ceiling=int(sql('SELECT MAX(id) FROM pays'))
        sample=f"""SELECT p.id,p.updated_at FROM pays p FORCE INDEX(idx_pays_state_updated_at)
            WHERE p.state='expired' AND p.updated_at<=FROM_UNIXTIME({clock-7*86400}) AND p.id<={ceiling}
            AND COALESCE(JSON_VALUE(p.checkout_draft_context,'$.retention'),'')<>'closed_draft'
            AND (p.updated_at>'{t}' OR (p.updated_at='{t}' AND p.id>{n+1})) ORDER BY p.updated_at,p.id LIMIT 1"""
        plan=json.loads(sql('ANALYZE FORMAT=JSON '+sample))
        r=php('run')
        after=snapshot()
        assert int(r['preview']['request']['preview_eligible'])==n,r['preview']
        assert int(r['cleanup']['request']['processed_count'])==n,r['cleanup']
        assert int(r['cleanup']['request']['payload_bytes'])==before['payload_bytes']-after['payload_bytes']
        assert before['rows']==after['rows'] and digest('SELECT '+dims+' FROM pays ORDER BY id')==original_dims
        assert digest("SELECT * FROM pays WHERE hash_id NOT LIKE 'expired-%' ORDER BY id")==protected
        backup_after=backup(w/'after.sql')
        restored='lifecycle_restore'
        sql('CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci',None)
        start=time.monotonic()
        with (w/'after.sql').open('rb') as f:
            subprocess.run(client+[restored],env=env,stdin=f,capture_output=True,check=True,timeout=180)
        checks={t:checksum(t)==checksum(t,restored) for t in fixture.current_schema_tables()}
        assert all(checks.values()),checks
        assert php('reports',restored)==r['before']
        restore_seconds=time.monotonic()-start
        # Physical reclaim is separately measured, not performed by the
        # coordinator. This table is exclusively a disposable fixture.
        start=time.monotonic();sql('OPTIMIZE TABLE pays');physical_seconds=time.monotonic()-start
        physical=snapshot()
        assert php('reports')==r['before']
        out=dict(status='PASS',complete=True,synthetic_users=n,mariadb=sql('SELECT VERSION()'),
            before=before,after_logical=after,after_rebuild=physical,backup_before=backup_before,
            backup_after=backup_after,restore_seconds=restore_seconds,restored_tables=len(checks),
            rebuild_seconds=physical_seconds,report_facts_exact=True,protected_rows_exact=True,
            dimensions_exact=True,preview=r['preview'],cleanup=r['cleanup'],repeat_preview=r['repeat_preview'],
            report_facts=r['before'],indexed_keyset_analyze=plan,external_requests=0,production_mutations=0)
        if args.report:args.report.write_text(json.dumps(out,indent=2)+'\n')
        print(json.dumps(out))

if __name__=='__main__':main()
