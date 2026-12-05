#!/usr/bin/env python3
"""Measure actual frozen broadcast storage, query paths and SQL backup/restore.

Only disposable socket-only MariaDB with synthetic identities. Optional
engineering benchmark; not a hardware-independent CI performance gate.
"""
import argparse
import gzip
import json
import statistics
import subprocess
import time
from pathlib import Path

import database_fixture as fixture

ROOT = Path(__file__).resolve().parents[1]
DB = fixture.NAMES[1]
DRIVER = r'''<?php
declare(strict_types=1);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');
require_once $root.'/src/Admin/Access.php';
require_once $root.'/src/Broadcast/Automation.php';
require_once $root.'/src/Broadcast/AdvertisingReports.php';
$n=(int)$argv[4];$samples=[];$tracked=($argv[5]??'')==='tracked';$clock=time();$rule=null;
function timed(callable $fn): array {
    $start=hrtime(true);$v=$fn();
    return ['ms'=>(hrtime(true)-$start)/1e6,'value'=>$v];
}
if ($tracked) {
    achbotBroadcastQuery($db,"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose,tracking_seconds,attribution_seconds)
        VALUES ('text','Synthetic automation','Synthetic','Synthetic',0,'all','marketing',604800,604800)");
    $template=(int)$db->insert_id;
    if (!achbotBroadcastPreviewDraft($db,9001,9001,$template)) throw new RuntimeException('template preview');
    $config=['mode'=>'condition','start_at'=>$clock,'period_seconds'=>0,'grace_seconds'=>0,'cooldown_seconds'=>60];
    $approval=timed(fn()=>achbotAutomationPreview($db,9001,9001,$template,$config,$clock));
    if (!$db->begin_transaction()) throw new RuntimeException('benchmark_confirm_begin');
    try {
        $rule=achbotAutomationConfirmLocked($db,9001,9001,$template,$config,$approval['value']['token'],$clock);
        if (!$db->commit()) throw new RuntimeException('benchmark_confirm_commit');
    } catch (Throwable $error) {$db->rollback();throw $error;}
}
for ($i=0;$i<$n;$i++) {
    if ($tracked) {
        $p=$approval;
        $c=timed(fn()=>achbotAutomationSlice($db,9001,$clock+$i*60));
        if (!$c['value']) throw new RuntimeException('automation occurrence failed');
        $id=(int)achbotProviderRow($db,'SELECT id FROM send_list WHERE automation_id=? AND occurrence_at=?','ii',[$rule,$clock+$i*60])['id'];
        $recipients=$p['value']['count'];
    } else {
        achbotBroadcastQuery($db,"INSERT INTO send_list(type,title,text,text_html,state,target_group)
            VALUES ('text','Synthetic benchmark','Synthetic','Synthetic',0,'all')");
        $id=(int)$db->insert_id;
        $p=timed(fn()=>achbotBroadcastPreviewDraft($db,9001,9001,$id));
        if (!$p['value']) throw new RuntimeException('preview failed');
        $c=timed(fn()=>achbotBroadcastConfirmDraft($db,9001,9001,$id,$p['value']['token']));
        if ($c['value']!=='confirmed') throw new RuntimeException('confirm failed');
        $recipients=$p['value']['count'];
    }
    // Mixed synthetic historical outcomes, written set-wise solely to
    // seed volume. Actual dispatch transactions are measured separately.
    achbotBroadcastQuery($db,"INSERT INTO bc_messages(broadcast_id,userid,message_id)
        SELECT broadcast_id,userid,user_row_id+10000 FROM broadcast_recipients
        WHERE broadcast_id=? AND MOD(user_row_id,10)<8",[$id]);
    achbotBroadcastQuery($db,"UPDATE broadcast_recipients SET delivery_state=IF(MOD(user_row_id,10)<8,'acknowledged','unknown'),
        attempted_at=UTC_TIMESTAMP(6),resolved_at=UTC_TIMESTAMP(6) WHERE broadcast_id=?",[$id]);
    achbotBroadcastQuery($db,'UPDATE send_list SET state=3 WHERE id=?',[$id]);
    if ($tracked) {
        // Synthetic ACK/touch rows for volume only, not simulated real conversions.
        // Token hashes are unique deterministic fixture values; no real delivery.
        achbotBroadcastQuery($db,"INSERT INTO broadcast_ad_entries(broadcast_id,user_row_id,userid,token_sha256,ack_at,track_until,last_touch_at,last_message_id,touch_until)
            SELECT broadcast_id,user_row_id,userid,SHA2(CONCAT('fixture:',broadcast_id,':',user_row_id),256),?,?+604800,
            IF(MOD(user_row_id,5)=0,?+1,NULL),IF(MOD(user_row_id,5)=0,user_row_id+20000,NULL),IF(MOD(user_row_id,5)=0,?+604801,NULL)
            FROM broadcast_recipients WHERE broadcast_id=? AND delivery_state='acknowledged'",[$clock,$clock,$clock,$clock,$id]);
    }
    $r=timed(fn()=>achbotAdReport($db,$id));
    if ($r['value']['outcome']['total']!==$recipients || ($tracked && !$r['value']['evidence_complete'])) throw new RuntimeException('cohort drift');
    $samples[]=['id'=>$id,'preview_ms'=>$p['ms'],'freeze_ms'=>$c['ms'],'report_ms'=>$r['ms'],'recipients'=>$recipients];
}
achbotBroadcastQuery($db,"INSERT INTO send_list(type,title,text,text_html,state,target_group)
    VALUES ('text','Synthetic active','Synthetic','Synthetic',0,'all')");
$id=(int)$db->insert_id;
if ($tracked) achbotBroadcastQuery($db,"UPDATE send_list SET delivery_purpose='marketing',tracking_seconds=604800,attribution_seconds=604800 WHERE id=?",[$id]);
$p=achbotBroadcastPreviewDraft($db,9001,9001,$id);
if (!$p || achbotBroadcastConfirmDraft($db,9001,9001,$id,$p['token'])!=='confirmed')
    throw new RuntimeException('active confirm failed');
achbotBroadcastQuery($db,'UPDATE send_list SET state=2 WHERE id=?',[$id]);
$job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=?','i',[$id]);
$select=timed(function() use($db,$job) {
    return achbotBroadcastJobRecipients($db,$job,0,400)->fetch_all(MYSQLI_ASSOC);
});
$offset=0;$times=[];
foreach ($select['value'] as $row) {
    $rowId=(int)$row['id'];$uid=(int)$row['userid'];
    $c=timed(fn()=>achbotBroadcastClaimRecipient($db,$job,$offset,$rowId,$uid));
    if (!$c['value']) throw new RuntimeException('claim failed');
    $offset=$rowId;
    $r=timed(fn()=>achbotBroadcastResolveRecipient($db,(int)$job['id'],$rowId,$uid,'acknowledged',null,$rowId+10000,0,$tracked?bin2hex(random_bytes(16)):null));
    $times[]=$c['ms']+$r['ms'];
}
echo json_encode(['historical'=>$samples,'batch_select_ms'=>$select['ms'],'claim_ack_ms'=>$times,
    'active_id'=>$id,'active'=>achbotBroadcastOutcomeCounts($db,$id),'automation_id'=>$rule],JSON_THROW_ON_ERROR);
'''

CLEANUP_DRIVER = r"""<?php
declare(strict_types=1);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');
require_once $root.'/src/Broadcast/HistoryCleanup.php';
require_once $root.'/src/Broadcast/AdvertisingReports.php';
$mode=(int)$argv[4];$scope='d'.(new DateTimeImmutable('tomorrow',new DateTimeZone('Asia/Tehran')))->format('Ymd');
$reports=[];
$rows=achbotBroadcastQuery($db,'SELECT id FROM send_list WHERE state=3 ORDER BY id');
foreach ($rows as $row) $reports[(int)$row['id']]=achbotAdReport($db,(int)$row['id']);
$rows->free();
$start=hrtime(true);$p=achbotBroadcastCleanupPreview($db,9001,9001,$mode,$scope);
$preview=(hrtime(true)-$start)/1e6;
if (!$p || count($p['jobs'])!==count($reports)) throw new RuntimeException('cleanup preview mismatch');
$start=hrtime(true);$c=achbotBroadcastCleanupConfirm($db,9001,9001,$mode,$scope,$p['token']);
$confirm=(hrtime(true)-$start)/1e6;
if ($c['status']!=='queued') throw new RuntimeException('cleanup confirmation failed');
$times=[];$start=hrtime(true);
while (true) {
    $t=hrtime(true);
    if (!achbotBroadcastCleanupSlice($db,9001)) break;
    $times[]=(hrtime(true)-$t)/1e6;
}
$seconds=(hrtime(true)-$start)/1e9;
$reportTimes=[];
foreach ($reports as $id=>$original) {
    $t=hrtime(true);
    if (achbotAdReport($db,$id)!==$original) throw new RuntimeException('cleanup report drift');
    $reportTimes[]=(hrtime(true)-$t)/1e6;
    $status=achbotBroadcastCleanupStatus($db,$id);
    if ($status['state']!=='done') throw new RuntimeException('cleanup not complete');
}
echo json_encode(['mode'=>$mode,'preview_ms'=>$preview,'confirm_ms'=>$confirm,'processing_seconds'=>$seconds,
    'transaction_ms'=>$times,'report_ms'=>$reportTimes,'removed_recipients'=>$p['recipients'],'removed_messages'=>$p['messages'],
    'all_reports_preserved'=>true],JSON_THROW_ON_ERROR);
"""

AD_RETENTION_DRIVER = r'''<?php
declare(strict_types=1);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');
require_once $root.'/src/Broadcast/Retention.php';
require_once $root.'/src/Broadcast/AdvertisingReports.php';
$cutoff=(int)$argv[4];
$rows=achbotBroadcastQuery($db,'SELECT id FROM send_list WHERE state IN (2,3) ORDER BY id');
$reports=[];$before=[];$after=[];$times=[];$removed=0;$scanned=0;$started=hrtime(true);
foreach ($rows as $row) {
    $id=(int)$row['id'];$t=hrtime(true);$reports[$id]=achbotAdReport($db,$id);
    $before[]=(hrtime(true)-$t)/1e6;
}
$rows->free();
if (($argv[5]??'')==='reports') {echo json_encode($reports,JSON_THROW_ON_ERROR);exit;}
foreach ($reports as $id=>$original) {
    $cursor=0;
    do {
        $t=hrtime(true);
        if (!$db->begin_transaction()) throw new RuntimeException('benchmark_ad_begin');
        try {
            $r=achbotAdRetentionSliceLocked($db,$id,$cutoff,$cursor,1000);
            if (!$db->commit()) throw new RuntimeException('benchmark_ad_commit');
        } catch (Throwable $e) {$db->rollback();throw $e;}
        $times[]=(hrtime(true)-$t)/1e6;
        $removed+=$r['removed'];$scanned+=$r['scanned'];
        if (!$r['done'] && $r['cursor']<=$cursor) throw new RuntimeException('benchmark_ad_no_progress');
        $cursor=$r['cursor'];
    } while (!$r['done']);
    $t=hrtime(true);
    if (achbotAdReport($db,$id)!==$original) throw new RuntimeException('benchmark_ad_report_changed');
    $after[]=(hrtime(true)-$t)/1e6;
}
echo json_encode(['removed'=>$removed,'scanned'=>$scanned,'transaction_ms'=>$times,
    'report_before_ms'=>$before,'report_after_ms'=>$after,'seconds'=>(hrtime(true)-$started)/1e9,
    'reports'=>$reports,'all_reports_preserved'=>true],JSON_THROW_ON_ERROR);
'''

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-disposable',action='store_true',required=True)
    p.add_argument('--users',type=int,default=50000)
    p.add_argument('--jobs',type=int,default=10)
    p.add_argument('--tracked-automation',action='store_true',help='measure real conditional admission and retained synthetic ACK/touch evidence')
    p.add_argument('--cleanup',action='store_true',help='also measure both explicit cleanup modes and verify restored final state')
    p.add_argument('--ad-retention',action='store_true',help='benchmark expired unconverted advertising compaction and separate physical rebuild')
    p.add_argument('--report',type=Path)
    args=p.parse_args()
    # Workload knobs are benchmark resource controls, not product limits.
    if args.users<400 or args.jobs<1: p.error('use at least 400 users and one historical job')
    if args.ad_retention and not args.tracked_automation: p.error('--ad-retention requires --tracked-automation')
    with fixture.owned_database(databases=(DB,)) as (w,env):
        sql=lambda q,db=DB: fixture.sql_command(w,env,q,db).strip()
        client=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--batch']
        def command(args,**kwargs):
            return subprocess.run(args,env=env,check=True,timeout=600,**kwargs)
        def measure(fn):
            t=time.monotonic();v=fn();return v,round(time.monotonic()-t,3)
        sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,first_start) SELECT 1000000+seq,'Synthetic','synthetic','0',0,'1700000000','sent' FROM seq_1_to_{args.users}")
        # Synthetic worst-case fully opted-in cohort. Never infer consent
        # from installed membership; this database is fixture-owned.
        sql("UPDATE users SET marketing_consent=1,marketing_revision=1,marketing_changed_at=UTC_TIMESTAMP(6)")
        driver=w/'benchmark.php';driver.write_text(DRIVER)
        result=command(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,str(args.jobs),'tracked' if args.tracked_automation else 'manual'],capture_output=True,text=True)
        report=json.loads(result.stdout)
        assert len(report['claim_ack_ms'])==400
        assert report['active']['counts']['acknowledged']==400
        tables=['users','send_list','broadcast_recipients','bc_messages','broadcast_history_cleanup','broadcast_automations','broadcast_automation_members','broadcast_ad_entries','broadcast_ad_attributions']
        def snapshot():
            rows={}
            for table in tables:
                sql('ANALYZE TABLE '+table)
                count=int(sql('SELECT COUNT(*) FROM '+table))
                data,index,free=map(int,sql("SELECT DATA_LENGTH,INDEX_LENGTH,DATA_FREE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='"+table+"'").split('\t'))
                rows[table]={'rows':count,'data_bytes':data,'index_bytes':index,
                    'physical_ibd_bytes':(w/'data'/DB/(table+'.ibd')).stat().st_size,
                    'allocated_ibd_bytes':(w/'data'/DB/(table+'.ibd')).stat().st_blocks*512,'data_free_bytes':free}
            return rows
        def backup(rows,verify=False,verify_reports=None):
            dump=w/'backup.sql'
            with dump.open('wb') as out:
                _,dump_s=measure(lambda:command(['mariadb-dump','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--single-transaction',DB],stdout=out))
            gz=w/'backup.sql.gz'
            def compress():
                with dump.open('rb') as src,gzip.open(gz,'wb') as dest:
                    while chunk:=src.read(1024*1024):dest.write(chunk)
            _,compress_s=measure(compress)
            info={'sql_bytes':dump.stat().st_size,'gzip_bytes':gz.stat().st_size,'dump_seconds':dump_s,'compression_seconds':compress_s}
            if verify:
                restored='broadcast_restore_fixture'
                sql('CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci',None)
                def restore():
                    with gzip.open(gz,'rb') as src:
                        proc=subprocess.Popen(client+[restored],env=env,stdin=subprocess.PIPE)
                        try:
                            while chunk:=src.read(1024*1024):proc.stdin.write(chunk)
                            proc.stdin.close()
                            if proc.wait(timeout=600)!=0:raise RuntimeError('restore failed')
                        finally:
                            if proc.poll() is None:proc.kill();proc.wait()
                _,restore_s=measure(restore)
                for table in tables:
                    assert int(sql('SELECT COUNT(*) FROM '+table,restored))==rows[table]['rows'],table
                    assert sql('CHECKSUM TABLE '+table).split('\t')[-1]==sql('CHECKSUM TABLE '+table,restored).split('\t')[-1],table
                if verify_reports is not None:
                    assert ad_reports(restored)==verify_reports
                    info['reports_verified']=True
                info.update(restore_seconds=restore_s,checksums_verified=True)
                sql('DROP DATABASE '+restored,None)
            return info
        rows=snapshot()
        expected=(args.users+3)*(args.jobs+1)
        assert rows['broadcast_recipients']['rows']==expected
        initial_backup=backup(rows,verify=not args.cleanup and not args.ad_retention)
        def metric(values):
            v=sorted(values)
            return {'min':round(v[0],3),'median':round(statistics.median(v),3),'p95':round(v[(len(v)*95+99)//100-1],3),'max':round(v[-1],3)}
        out={'complete':True,'status':'PASS','mariadb':sql('SELECT VERSION()'),'synthetic_users':args.users+3,
             'historical_jobs':args.jobs,'tracked_automation':args.tracked_automation,'recipient_rows':expected,'tables':rows,
             'timings_ms':{k:metric([h[k] for h in report['historical']]) for k in ['preview_ms','freeze_ms','report_ms']},
             'batch_select_ms':round(report['batch_select_ms'],3),'claim_and_ack_ms':metric(report['claim_ack_ms']),
             'backup':initial_backup,
             'active':report['active'],'network_requests':0,'production_mutations':0,'buffer_pool_bytes':int(sql('SELECT @@innodb_buffer_pool_size'))}
        if args.cleanup:
            cleanup_driver=w/'cleanup.php';cleanup_driver.write_text(CLEANUP_DRIVER)
            results={}
            # Every active recipient/ACK and every uncertain historical
            # recipient is an independent protected dependency.
            active_id=report['active_id']
            active_before=[sql(f'SELECT COUNT(*) FROM {table} WHERE broadcast_id={active_id}')
                for table in ['broadcast_recipients','bc_messages']]
            unknown_before=int(sql("SELECT COUNT(*) FROM broadcast_recipients WHERE delivery_state='unknown'"))
            retained={table:sql('CHECKSUM TABLE '+table).split('\t')[-1] for table in ['broadcast_automations','broadcast_automation_members','broadcast_ad_entries','broadcast_ad_attributions']}
            if args.tracked_automation:
                assert rows['broadcast_automation_members']['rows']==args.users+3
                assert rows['broadcast_ad_entries']['rows']>400
            before_rows=rows
            for mode,label in [(1,'smart'),(2,'deep')]:
                p=command(['php',str(cleanup_driver),str(ROOT),str(w/'mysql.sock'),DB,str(mode)],capture_output=True,text=True)
                r=json.loads(p.stdout)
                after_rows=snapshot()
                assert before_rows['broadcast_recipients']['rows']-after_rows['broadcast_recipients']['rows']==r['removed_recipients']
                assert before_rows['bc_messages']['rows']-after_rows['bc_messages']['rows']==r['removed_messages']
                assert int(sql("SELECT COUNT(*) FROM broadcast_recipients WHERE delivery_state='unknown'"))==unknown_before
                assert [sql(f'SELECT COUNT(*) FROM {table} WHERE broadcast_id={active_id}')
                    for table in ['broadcast_recipients','bc_messages']]==active_before
                assert all(sql('CHECKSUM TABLE '+table).split('\t')[-1]==checksum for table,checksum in retained.items())
                r['transaction_ms']=metric(r['transaction_ms'])
                r['report_ms']=metric(r['report_ms'])
                r['tables']=after_rows
                r['backup']=backup(after_rows,verify=mode==2)
                results[label]=r
                before_rows=after_rows
            out['cleanup']=results
            out['protected_unknown_rows']=unknown_before
            out['active_unchanged']=True
            out['automation_and_attribution_evidence_unchanged']=True
        if args.ad_retention:
            ad_driver=w/'ad_retention.php';ad_driver.write_text(AD_RETENTION_DRIVER)
            # Synthetic future cutoff only in this owned fixture. Production
            # callers derive their cutoff from actual clock and retention.
            cutoff=int(time.time())+2*604800+30*86400
            def ad_reports(db):
                p=command(['php',str(ad_driver),str(ROOT),str(w/'mysql.sock'),db,str(cutoff),'reports'],capture_output=True,text=True)
                return json.loads(p.stdout)
            before=before_rows if args.cleanup else rows
            active_id=report['active_id']
            protected=['broadcast_ad_attributions','broadcast_automations','broadcast_automation_members','broadcast_recipients','bc_messages']
            protected_hash={t:sql('CHECKSUM TABLE '+t).split('	')[-1] for t in protected}
            active_count=int(sql(f'SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id={active_id}'))
            p=command(['php',str(ad_driver),str(ROOT),str(w/'mysql.sock'),DB,str(cutoff)],capture_output=True,text=True)
            r=json.loads(p.stdout);reports=r.pop('reports');after=snapshot()
            assert r['removed']==before['broadcast_ad_entries']['rows']-active_count
            assert after['broadcast_ad_entries']['rows']==active_count
            assert all(sql('CHECKSUM TABLE '+t).split('	')[-1]==v for t,v in protected_hash.items())
            for k in ('transaction_ms','report_before_ms','report_after_ms'):r[k]=metric(r[k])
            r['tables_before']=before;r['tables_after_logical']=after
            r['backup_after_logical']=backup(after,verify=True,verify_reports=reports)
            # Explicit physical rebuild on the disposable table only.
            # It is not part of the logical worker or an activation command.
            _,elapsed=measure(lambda:sql('OPTIMIZE TABLE broadcast_ad_entries'))
            rebuilt=snapshot()
            assert ad_reports(DB)==reports
            assert rebuilt['broadcast_ad_entries']['rows']==active_count
            r['physical_rebuild_seconds']=elapsed;r['tables_after_rebuild']=rebuilt
            r['protected_tables_unchanged']=True;r['active_unchanged']=True
            out['ad_retention']=r
        text=json.dumps(out,ensure_ascii=False,indent=2)
        if args.report:args.report.write_text(text+'\n')
        print(text)

if __name__=='__main__':main()
