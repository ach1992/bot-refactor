#!/usr/bin/env python3
"""Combined storage workload, on one owned socket-only MariaDB.

Reuses the real Wallet writer/dispatcher and broadcast admission benchmarks,
and the original checkout writer with synthetic history/negative cases. Plan preparations and
import caches are synthetic historical records, not simulated Native effects.
This measures mixed coordinator/restore behavior, not installed capacity or
a substitute for real service/settlement acceptance tests.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time
import database_fixture as fixture
import benchmark_draft_retention as draft
import benchmark_broadcast_storage as broadcast
import benchmark_followup_retention as followup

ROOT=Path(__file__).resolve().parents[1]
DB=fixture.NAMES[1]
DRIVER=r'''<?php
declare(strict_types=1);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');
require_once $root.'/src/Storage/Maintenance.php';
$GLOBALS['admin']=9001;$GLOBALS['telegramWebhookSecret']='FixtureRetentionBenchmarkKey2026';
$GLOBALS['botState']=['rewardChannel'=>''];
function check(bool $v,string $reason): void {if (!$v) throw new RuntimeException($reason);}
function sendMessage(...$args) {throw new RuntimeException('unexpected_cleanup_wire');}
$categories=array_keys(achbotStorageDefaults()['days']);
function beginAll(mysqli $db,array $categories): array {
    $requests=[];
    foreach ($categories as $category) {
        $r=achbotStorageBeginPreview($db,9001,9001,$category);
        check($r['status']==='previewing','preview_begin');
        $requests[$category]=$r['request'];
    }
    return $requests;
}
function drainAll(mysqli $db,array $requests,?mysqli $holder=null,int $pay=0): array {
    $times=[];$start=hrtime(true);$deferred=0;$first=[];$released=false;
    do {
        $pick=achbotProviderRow($db,"SELECT id,category FROM storage_maintenance WHERE state IN ('previewing','queued')
            AND next_due<=? ORDER BY last_served_at,id LIMIT 1",'i',[time()]);
        $t=hrtime(true);$r=achbotStorageSlice($db,9001);$times[]=(hrtime(true)-$t)/1e6;
        check(in_array($r['status'],['idle','progress','ready','done','deferred'],true),'turn_'.$r['status']);
        if ($pick && count($first)<count($requests)) $first[]=$pick['category'];
        if ($r['status']==='deferred') {
            ++$deferred;
            check($holder!==null && !$released && $pick['category']==='abandoned_checkout','unexpected_deferral');
            achbotOriginalDispatchLeaseEnd($holder,$pay,'owned');$released=true;
        }
        if ($r['status']==='idle') {
            $active=(int)achbotProviderRow($db,"SELECT COUNT(*) AS n FROM storage_maintenance WHERE state IN ('previewing','queued')")['n'];
            if (!$active) break;
            usleep(100000);
        }
    } while(true);
    check(count(array_unique($first))===count($requests),'first_rotation_not_fair');
    if ($holder!==null) check($released && $deferred===1,'contention_not_exercised');
    $rows=[];
    foreach ($requests as $category=>$row) $rows[$category]=achbotStorageRequest($db,$row['token']);
    sort($times);$n=count($times);
    return ['requests'=>$rows,'first_rotation'=>$first,'deferred'=>$deferred,
        'turns'=>$n,'seconds'=>(hrtime(true)-$start)/1e9,'median_ms'=>$times[(int)floor(($n-1)*.5)],
        'p95_ms'=>$times[(int)floor(($n-1)*.95)],'max_ms'=>$times[$n-1]];
}
$preview=drainAll($db,beginAll($db,$categories));
foreach ($preview['requests'] as $row) {
    check($row['state']==='ready','not_ready');
    $r=achbotStorageControl($db,9001,9001,$row['token'],(int)$row['control_version'],'confirm');
    check($r['status']==='queued','not_queued');
}
$pay=(int)achbotProviderRow($db,"SELECT id FROM pays WHERE hash_id LIKE 'expired-%' ORDER BY updated_at,id LIMIT 1")['id'];
$holder=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
check(achbotOriginalDispatchLeaseBegin($holder,$pay)==='owned','fixture_payment_lease');
$cleanup=drainAll($db,$preview['requests'],$holder,$pay);$holder->close();
$repeat=drainAll($db,beginAll($db,$categories));
foreach ($cleanup['requests'] as $row) check($row['state']==='done','not_done');
foreach ($repeat['requests'] as $row) check((int)$row['preview_eligible']===0,'repeat_eligible');
echo json_encode(compact('preview','cleanup','repeat'),JSON_THROW_ON_ERROR);
'''

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-disposable',action='store_true',required=True)
    p.add_argument('--users',type=int,default=3000)
    p.add_argument('--jobs',type=int,default=3)
    p.add_argument('--wallet-rows',type=int,default=1000)
    p.add_argument('--service-rows',type=int,default=150)
    p.add_argument('--report',type=Path)
    a=p.parse_args()
    if a.users<400 or a.jobs<1 or a.wallet_rows<10 or a.service_rows<3:
        p.error('fixture requires 400 users, one dispatch, ten reports, and three service records')
    with fixture.owned_database(databases=(DB,)) as (w,env):
        clock=int(time.time())
        def sql(q,db=DB):return fixture.sql_command(w,env,q,db).strip()
        def php(script,body,*args,db=DB):
            f=w/script;f.write_text(body)
            p=subprocess.run(['php',str(f),str(ROOT),str(w/'mysql.sock'),db,*map(str,args)],
                env=env,capture_output=True,text=True,timeout=360)
            assert p.returncode==0,(script,p.stdout[-2000:],p.stderr[-4000:])
            return json.loads(p.stdout)
        def digest(q,db=DB):return hashlib.sha256(sql(q,db).encode()).hexdigest()
        def checksum(t,db=DB):return sql('CHECKSUM TABLE '+t,db).split('\t')[-1]
        draft.seed_history(sql,a.users,clock,w,env,DB)
        wallet=php('wallet.php',followup.DRIVER,'seed',a.wallet_rows)
        # Separate ambiguous originals from issued and recent legitimate data.
        # Derive the population by fixture origin, never by the selector.
        sql("INSERT INTO pays(hash_id,user_id,type,plan_id,server_id,price,day,volume,request_date,state,updated_at,description,provider_snapshot,checkout_draft_context,draft_expires_at) "
            "SELECT CONCAT('ambiguous-',user_id),user_id,type,plan_id,server_id,price,day,volume,request_date,state,updated_at,description,provider_snapshot,JSON_OBJECT('version',1),draft_expires_at "
            "FROM pays WHERE hash_id LIKE 'expired-%' AND MOD(user_id,10)=0")
        ambiguous_pays=a.users//10
        ambiguous_wallet=a.wallet_rows//10
        sql("UPDATE payment_followup_intents f JOIN wallet_entries e ON e.id=f.wallet_entry_id SET "
            "f.created_at=f.created_at-INTERVAL 120 DAY,f.updated_at=f.updated_at-INTERVAL 120 DAY,"
            "f.dispatched_at=f.dispatched_at-INTERVAL 120 DAY,f.acknowledged_at=f.acknowledged_at-INTERVAL 120 DAY "
            "WHERE MOD(CAST(SUBSTRING(e.source_ref,7) AS UNSIGNED),10)=0")
        sql("UPDATE payment_followup_attempts t JOIN payment_followup_intents f ON f.id=t.intent_id JOIN wallet_entries e ON e.id=f.wallet_entry_id SET "
            "t.started_at=t.started_at-INTERVAL 120 DAY,t.finished_at=t.finished_at-INTERVAL 120 DAY,t.actor_userid=9001 "
            "WHERE MOD(CAST(SUBSTRING(e.source_ref,7) AS UNSIGNED),10)=0")
        sql('UPDATE users SET marketing_consent=1,marketing_revision=1,marketing_changed_at=UTC_TIMESTAMP(6)')
        dispatches=php('broadcast.php',broadcast.DRIVER,a.jobs,'tracked')
        assert dispatches['active']['counts']['acknowledged']==400
        active=int(dispatches['active_id'])
        sql("UPDATE broadcast_ad_entries e JOIN send_list s ON s.id=e.broadcast_id SET "
            "e.ack_at=e.ack_at-10368000,e.track_until=e.track_until-10368000,"
            "e.last_touch_at=e.last_touch_at-10368000,e.touch_until=e.touch_until-10368000 WHERE s.state=3")
        # Service-side synthetic old preparations, including a protected
        # committed and dispatching original for every cancelled example.
        expected_plan=0
        rows=[]
        for i in range(1,a.service_rows+1):
            state=('cancelled','committed','dispatching')[i%3]
            key='achbot-plan-'+hashlib.sha1(str(i).encode()).hexdigest()
            body=json.dumps(dict(version=1,provider='pasarguard',lock_key=key,source_order_id=i,
                selected_server_id=2,new_plan_id=7,plan_sha256='a'*64,physical_target_sha256='b'*64,
                pg_identity_sha256='c'*64,old_rows=[dict(id=i,server_id=2,fileid=8)],
                native_target=dict(groups=[1,2]),created_at='2026-01-01T00:00:00+00:00',physical_target_format=2),
                separators=(',',':'))
            rows.append(f"({i},'{key}',{i},7,2,'pasarguard','{state}','{body}',NOW()-INTERVAL 121 DAY,NOW()-INTERVAL 120 DAY)")
            expected_plan+=state=='cancelled'
        sql('INSERT INTO service_plan_changes(id,lock_key,source_order_id,plan_id,server_id,provider,state,intent_json,created_at,updated_at) VALUES '+','.join(rows))
        sql(f"INSERT INTO add_link(remark,token,added_by,created_at) SELECT CONCAT('obsolete-',seq),SHA2(CONCAT('old-',seq),256),100001,NOW()-INTERVAL 120 DAY FROM seq_1_to_{a.service_rows}")
        sql("INSERT INTO add_link(remark,token,added_by,created_at) VALUES ('current','fixture-current',1001,NOW()-INTERVAL 120 DAY),('recent','fixture-recent',1001,NOW())")
        sql("""UPDATE users SET temp='{"import_url":"https://fixture.invalid/sub/fixture-current","remark":"current"}' WHERE userid=1001""")
        def reports(db=DB):
            return dict(checkout=php('draft.php',draft.DRIVER,'reports',clock,db=db),
                advertising=php('ad.php',broadcast.AD_RETENTION_DRIVER,clock,'reports',db=db))
        expected_ad=int(sql(f'SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id<>{active}'))
        expected={'advertising':expected_ad,'abandoned_checkout':a.users,
            'delivery':wallet['eligible'],'service':expected_plan+a.service_rows}
        tables=sorted(fixture.current_schema_tables())
        changed={'pays','send_list','broadcast_ad_entries','payment_followup_intents','service_plan_changes','add_link','storage_maintenance'}
        protected={t:checksum(t) for t in tables if t not in changed}
        # Expected membership derives from fixture origin, not cleanup SQL.
        protected_queries={
            'pays':"SELECT * FROM pays WHERE hash_id NOT LIKE 'expired-%' ORDER BY id",
            'wallet':"""SELECT f.* FROM payment_followup_intents f JOIN wallet_entries e ON e.id=f.wallet_entry_id
                WHERE MOD(CAST(SUBSTRING(e.source_ref,7) AS UNSIGNED),10) IN (0,1,2) ORDER BY f.id""",
            'ad':f"SELECT * FROM broadcast_ad_entries WHERE broadcast_id={active} ORDER BY user_row_id",
            'plan':"SELECT * FROM service_plan_changes WHERE MOD(id,3)<>0 ORDER BY id",
            'cache':"SELECT * FROM add_link WHERE remark IN ('current','recent') ORDER BY id",
        }
        original={k:digest(q) for k,q in protected_queries.items()}
        mutable={'pays':['description','provider_snapshot','addon_scope_snapshot','checkout_draft_context'],
            'payment_followup_intents':['sealed_payload'],'send_list':['history_summary','ad_compacted_ack','ad_compacted_touched'],
            'service_plan_changes':['intent_json']}
        def dimensions():
            values={}
            for t,omit in mutable.items():
                fields=sql(f"SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='{t}' ORDER BY ORDINAL_POSITION").splitlines()
                cols=','.join('`'+f+'`' for f in fields if f not in omit)
                values[t]=digest(f'SELECT {cols} FROM {t} ORDER BY id')
            return values
        dims=dimensions()
        def snapshot():
            result={}
            for t in sorted(changed-{'storage_maintenance'}):
                sql('ANALYZE TABLE '+t)
                f=(w/'data'/DB/(t+'.ibd')).stat()
                data,index,free=map(int,sql(f"SELECT DATA_LENGTH,INDEX_LENGTH,DATA_FREE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='{t}'").split('\t'))
                result[t]=dict(rows=int(sql('SELECT COUNT(*) FROM '+t)),allocated_bytes=f.st_blocks*512,
                    data_bytes=data,index_bytes=index,reusable_bytes=free)
            return result
        def backup(name):
            path=w/(name+'.sql');start=time.monotonic()
            with path.open('wb') as f:
                subprocess.run(['mariadb-dump','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',
                    '--single-transaction','--skip-lock-tables','--quick','--skip-comments',DB],
                    env=env,stdout=f,stderr=subprocess.PIPE,check=True,timeout=180)
            z=path.with_suffix('.gz')
            with path.open('rb') as source,gzip.open(z,'wb') as target:shutil.copyfileobj(source,target)
            return path,dict(sql_bytes=path.stat().st_size,gzip_bytes=z.stat().st_size,seconds=time.monotonic()-start)
        def payloads():
            queries={
                'abandoned_checkout':"SELECT COALESCE(SUM(COALESCE(OCTET_LENGTH(description),0)+COALESCE(OCTET_LENGTH(provider_snapshot),0)+COALESCE(OCTET_LENGTH(addon_scope_snapshot),0)+COALESCE(OCTET_LENGTH(checkout_draft_context),0)),0) FROM pays",
                'delivery':"SELECT COALESCE(SUM(OCTET_LENGTH(sealed_payload)),0) FROM payment_followup_intents",
                'plan':"SELECT COALESCE(SUM(OCTET_LENGTH(intent_json)),0) FROM service_plan_changes",
                'cache':"SELECT COALESCE(SUM(OCTET_LENGTH(remark)+OCTET_LENGTH(token)),0) FROM add_link",
            }
            result={k:int(sql(q)) for k,q in queries.items()}
            return {'abandoned_checkout':result['abandoned_checkout'],'delivery':result['delivery'],
                'service':result['plan']+result['cache']}
        pay_bytes="COALESCE(OCTET_LENGTH(description),0)+COALESCE(OCTET_LENGTH(provider_snapshot),0)+COALESCE(OCTET_LENGTH(addon_scope_snapshot),0)+COALESCE(OCTET_LENGTH(checkout_draft_context),0)"
        wallet_from="payment_followup_intents f JOIN wallet_entries e ON e.id=f.wallet_entry_id"
        wallet_mod="MOD(CAST(SUBSTRING(e.source_ref,7) AS UNSIGNED),10)"
        populations={
            'checkout_obsolete':('pays',"hash_id LIKE 'expired-%'",pay_bytes,'compaction'),
            'checkout_ambiguous':('pays',"hash_id LIKE 'ambiguous-%'",pay_bytes,'blocked'),
            'checkout_predecessor':('pays',"hash_id LIKE 'old-%'",pay_bytes,'protected_predecessor'),
            'checkout_issued':('pays',"hash_id LIKE 'issued-%'",pay_bytes,'original_invoice_identity'),
            'checkout_paid':('pays',"hash_id LIKE 'historical-%'",pay_bytes,'financial_history'),
            'wallet_ack':(wallet_from,wallet_mod+'>2','OCTET_LENGTH(f.sealed_payload)','compaction'),
            'wallet_conflict':(wallet_from,wallet_mod+'=0','OCTET_LENGTH(f.sealed_payload)','blocked'),
            'wallet_unknown':(wallet_from,wallet_mod+'=1','OCTET_LENGTH(f.sealed_payload)','unresolved_original'),
            'wallet_pending':(wallet_from,wallet_mod+'=2','OCTET_LENGTH(f.sealed_payload)','pending_original'),
            'plan_cancelled':('service_plan_changes','MOD(id,3)=0','OCTET_LENGTH(intent_json)','compaction'),
            'plan_committed':('service_plan_changes','MOD(id,3)=1','OCTET_LENGTH(intent_json)','committed_original'),
            'plan_dispatching':('service_plan_changes','MOD(id,3)=2','OCTET_LENGTH(intent_json)','recovery_original'),
            'cache_obsolete':('add_link',"remark LIKE 'obsolete-%'",'OCTET_LENGTH(remark)+OCTET_LENGTH(token)','deletion'),
            'cache_current':('add_link',"remark='current'",'OCTET_LENGTH(remark)+OCTET_LENGTH(token)','active_original'),
            'cache_recent':('add_link',"remark='recent'",'OCTET_LENGTH(remark)+OCTET_LENGTH(token)','within_retention_period'),
        }
        def population_bytes():
            return {name:tuple(map(int,sql(f"SELECT COUNT(*),COALESCE(SUM({expr}),0) FROM {table} WHERE {where}").split('\t')))
                    for name,(table,where,expr,_) in populations.items()}
        populations_before=population_bytes()
        before=snapshot();payload_before=payloads();fact_before=reports();_,backup_before=backup('before')
        r=php('mixed.php',DRIVER)
        for cat,n in expected.items():
            assert int(r['preview']['requests'][cat]['preview_eligible'])==n,(cat,r)
            assert int(r['cleanup']['requests'][cat]['processed_count'])==n,(cat,r)
        assert int(r['preview']['requests']['delivery']['preview_blocked'])==ambiguous_wallet
        assert int(r['cleanup']['requests']['delivery']['blocked_targets'])==ambiguous_wallet
        # Actual source writer retires the previous pending draft; its
        # incomplete fixture context remains protected, as does the
        # deliberately ambiguous clone. Count the in-scope aged rows.
        expected_checkout_blocked=ambiguous_pays
        assert int(r['preview']['requests']['abandoned_checkout']['preview_blocked'])==expected_checkout_blocked,r['preview']['requests']['abandoned_checkout']
        assert int(r['cleanup']['requests']['abandoned_checkout']['blocked_targets'])==expected_checkout_blocked
        populations_after=population_bytes()
        reconciliation={}
        for name,(_,_,_,disposition) in populations.items():
            nr,nb=populations_before[name];ar,ab=populations_after[name]
            if disposition=='compaction':assert ar==nr and 0<=ab<nb,(name,nr,nb,ar,ab)
            elif disposition=='deletion':assert (ar,ab)==(0,0),(name,ar,ab)
            else:assert (ar,ab)==(nr,nb),(name,nr,nb,ar,ab)
            reconciliation[name]=dict(disposition=disposition,original_rows=nr,original_payload_bytes=nb,
                retained_rows=ar,retained_payload_bytes=ab,saved_payload_bytes=nb-ab,
                eligible_rows=nr if disposition in ('compaction','deletion') else 0)
        for category,prefix in [('abandoned_checkout','checkout_'),('delivery','wallet_')]:
            assert sum(v['eligible_rows'] for k,v in reconciliation.items() if k.startswith(prefix))==expected[category]
        assert sum(v['eligible_rows'] for k,v in reconciliation.items() if k.startswith(('cache_','plan_')))==expected['service']
        reconciliation['ad_expired']=dict(disposition='deletion',original_rows=expected_ad,retained_rows=0,eligible_rows=expected_ad,
            payload_bytes_measured=False,reason='fixed evidence row removal; not represented as payload byte saving')
        reconciliation['ad_active']=dict(disposition='active_original',original_rows=400,retained_rows=400,eligible_rows=0,
            payload_bytes_measured=False)
        payload_after=payloads()
        for cat in payload_before:
            removed=payload_before[cat]-payload_after[cat]
            assert int(r['preview']['requests'][cat]['preview_payload_bytes'])==removed,(cat,removed)
            assert int(r['cleanup']['requests'][cat]['payload_bytes'])==removed,(cat,removed)
        assert dimensions()==dims
        assert {t:checksum(t) for t in protected}==protected
        assert {k:digest(q) for k,q in protected_queries.items()}==original
        assert int(sql("SELECT COUNT(*) FROM pays WHERE hash_id LIKE 'expired-%' AND JSON_VALUE(checkout_draft_context,'$.retention')='closed_draft'"))==a.users
        assert int(sql("SELECT COUNT(*) FROM payment_followup_intents WHERE sealed_payload LIKE 'achfr1:%'"))==wallet['eligible']
        assert int(sql("SELECT COUNT(*) FROM service_plan_changes WHERE JSON_VALUE(intent_json,'$.retention')='cancelled_preparation'"))==expected_plan
        assert int(sql("SELECT COUNT(*) FROM add_link"))==2
        assert int(sql("SELECT COUNT(*) FROM broadcast_ad_entries"))==400
        assert reports()==fact_before
        after=snapshot();path,backup_after=backup('after')
        restore='mixed_restore';sql('CREATE DATABASE '+restore+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci',None)
        start=time.monotonic()
        with path.open('rb') as f:
            subprocess.run(['mariadb','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',restore],env=env,stdin=f,
                capture_output=True,check=True,timeout=180)
        checks={t:checksum(t)==checksum(t,restore) for t in tables}
        assert all(checks.values()),checks
        assert reports(restore)==fact_before
        verify=php('wallet.php',followup.DRIVER,'verify',a.wallet_rows,db=restore)
        assert verify=={'verified':wallet['eligible'],'wire':0},verify
        restore_seconds=time.monotonic()-start
        # Explicit physical rehearsal on fixture-owned tables only. Neither
        # the normal coordinator nor its automatic policy performs this DDL.
        logical_checks={t:checksum(t) for t in tables}
        start=time.monotonic()
        for t in sorted(changed-{'storage_maintenance','send_list'}):
            result=sql('OPTIMIZE TABLE '+t)
            assert any(row.split('\t')[-2:]==['status','OK'] for row in result.splitlines()),result
        rebuild_seconds=time.monotonic()-start
        physical=snapshot()
        assert {t:checksum(t) for t in tables}==logical_checks
        assert reports()==fact_before
        assert php('wallet.php',followup.DRIVER,'verify',a.wallet_rows)==verify
        out=dict(status='PASS',complete=True,scope='mixed original checkout, Wallet and broadcast writers, synthetic plan preparation/import cache; other families verified in source-domain suites',
            reconciliation=reconciliation,
            users=a.users+3,dispatches=a.jobs+1,wallet_rows=a.wallet_rows,service_preparations=a.service_rows,
            expected_eligible=expected,protected_tables=len(protected),restored_tables=len(checks),
            original_dimensions_exact=True,protected_rows_exact=True,report_facts_exact=True,restored_replay=verify,
            before=before,after_logical=after,after_rebuild=physical,payload_before=payload_before,payload_after=payload_after,
            backup_before=backup_before,backup_after=backup_after,restore_seconds=restore_seconds,rebuild_seconds=rebuild_seconds,
            rebuild_all_checksums_exact=True,external_requests=0,production_mutations=0,**r)
        if a.report:a.report.write_text(json.dumps(out,indent=2)+'\n')
        print(json.dumps(out))
if __name__=='__main__':main()
