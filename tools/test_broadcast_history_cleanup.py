#!/usr/bin/env python3
"""Source-real terminal broadcast compaction, on a disposable socket-only DB."""
from __future__ import annotations
import argparse
import json
import subprocess
from pathlib import Path
import database_fixture as owned

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
DRIVER=r'''<?php
declare(strict_types=1);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');$spec=json_decode($argv[4],true,32,JSON_THROW_ON_ERROR);
require_once $root.'/src/Broadcast/HistoryCleanupRoutes.php';
require_once $root.'/src/Telegram/Conversation.php';
$actor=$spec['actor']??9001;$primary=9001;$id=$spec['id']??8;$mode=$spec['mode']??1;
$scope=$spec['scope']??'j'.$id;$GLOBALS['botToken']='999999:fixture';
$GLOBALS['events']=[];
function sendMessage($text,$keys,$format,$actor=9001) {
    $GLOBALS['events'][]=['send',$text,$keys,$actor];
    return (object)['ok'=>true,'result'=>(object)['message_id'=>700,'chat'=>(object)['id'=>$actor]]];
}
function editText($mid,$text,$keys,$format='HTML',$actor=9001) {
    $GLOBALS['events'][]=['edit',$text,$keys,$actor];
    return (object)['ok'=>true,'result'=>(object)['message_id'=>$mid,'chat'=>(object)['id'=>$actor]]];
}
function delMessage(...$args) {throw new RuntimeException('unexpected external delete');}
function bot(...$args) {throw new RuntimeException('unexpected external effect');}
$action=$spec['callback']??'jobCreate_pin_'.$id;
$frame=(object)['message_id'=>701,'date'=>time(),'chat'=>(object)['id'=>$actor,'type'=>'private'],
    'from'=>(object)['id'=>999999,'is_bot'=>true],
    'reply_markup'=>(object)['inline_keyboard'=>[[(object)['callback_data'=>$spec['keyboard']??$action]]]]];
$update=(object)['update_id'=>$spec['update']??1000,'callback_query'=>(object)['data'=>$action,
    'from'=>(object)['id'=>$spec['sender']??$actor,'is_bot'=>false],'message'=>$frame]];
if (isset($spec['input'])) $update=(object)['update_id'=>$spec['update']??1001,'message'=>(object)[
    'message_id'=>702,'date'=>time(),'chat'=>(object)['id'=>$actor,'type'=>'private'],
    'from'=>(object)['id'=>$actor,'is_bot'=>false],'text'=>$spec['input']]];
try {
    $row=$spec['op']==='route'?\AchBot\Telegram\Conversation\guardBroadcastProjection($db,$actor,
        achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$actor])??[],$update):null;
    $out=match($spec['op']) {
        'preview'=>achbotBroadcastCleanupPreview($db,$actor,$primary,$mode,$scope),
        'confirm'=>achbotBroadcastCleanupConfirm($db,$actor,$primary,$mode,$scope,$spec['token']),
        'slice'=>achbotBroadcastCleanupSlice($db,$primary,$spec['batch']??2),
        'report'=>achbotBroadcastOutcomeCounts($db,$id),
        'status'=>achbotBroadcastCleanupStatus($db,$id),
        'action'=>achbotBroadcastQueueAction($db,$actor,$primary,$id,'pin',update:$update),
        'route'=>['handled'=>$row===null || achbotBroadcastCleanupHandle($db,$actor,$primary,$row,$update),'events'=>$GLOBALS['events']],
        default=>throw new RuntimeException('fixture_op')
    };
} catch(Throwable $e) {$out=['error'=>$e->getMessage()];}
echo json_encode($out,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
'''

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-disposable',action='store_true',required=True)
    ap.add_argument('--report',type=Path)
    args=ap.parse_args();cases=[]
    with owned.owned_database(databases=(DB,)) as (w,env):
        sql=lambda q: owned.sql_command(w,env,q,DB).strip()
        driver=w/'cleanup.php';driver.write_text(DRIVER)
        def call(op,**spec):
            p=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**spec))],
                env=env,text=True,capture_output=True,timeout=30)
            assert p.returncode==0,(p.stdout,p.stderr)
            return json.loads(p.stdout)
        def preview(id=8,mode=1,actor=9001,**kw):
            return call('preview',id=id,mode=mode,actor=actor,**kw)
        def confirm(p,id=8,mode=1,actor=9001,**kw):
            return call('confirm',id=id,mode=mode,actor=actor,token=p['token'],**kw)
        def drain():
            for _ in range(100):
                r=call('slice')
                if r is False:return
                assert r is True,r
            raise AssertionError('fixture did not drain')
        sql("INSERT INTO users(userid,name,username,refcode,wallet,date,first_start) VALUES (1002,'Fixture','fixture','0',0,'1700000000','sent'),(1003,'Fixture','fixture','0',0,'1700000000','sent')")
        sql("UPDATE users SET step='none'")
        def job(id,state,states=None,old=True):
            created='2025-01-01 00:00:00' if old else '2026-11-29 00:00:00'
            frozen=",'{}',UTC_TIMESTAMP(6),9001" if states is not None else ',NULL,NULL,NULL'
            # Valid JSON snapshot with a real frozen definition.
            frozen=frozen.replace("'{}'","'{\"kind\":\"builtin\",\"group\":\"all\",\"definition\":{\"kind\":\"everyone\"}}'")
            sql(f"INSERT INTO send_list(id,state,type,title,text,text_html,created_at,sample_userid,sample_message_id,audience_snapshot,audience_frozen_at,confirmed_by) VALUES ({id},{state},'text','Synthetic {id}','fixture','fixture','{created}',1001,11001{frozen})")
            if states is None:return
            ids=[1001,9001,9002,1002,1003]
            for uid,st in zip(ids,states):
                attempted='NULL' if st=='pending' else 'UTC_TIMESTAMP(6)'
                resolved='NULL' if st in ('pending','sending') else 'UTC_TIMESTAMP(6)'
                error={'rejected':'403','deferred':'429'}.get(st,'NULL')
                sql(f"INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid,delivery_state,attempted_at,resolved_at,error_code) SELECT {id},id,userid,'{st}',{attempted},{resolved},{error} FROM users WHERE userid={uid}")
                if st=='acknowledged':
                    sql(f"INSERT INTO bc_messages(broadcast_id,userid,message_id) VALUES ({id},{uid},{uid+10000})")
        job(8,3,['acknowledged','acknowledged','rejected','unknown','skipped'])
        job(9,4,['pending','deferred','acknowledged','unknown','pending'])
        job(10,2,['sending','pending'])
        job(11,3,['acknowledged','rejected'])
        sql("INSERT INTO bc_jobs(id,broadcast_id,action,state) VALUES(31,11,'pin',1)")
        job(12,3);sql("INSERT INTO bc_messages(broadcast_id,userid,message_id,deleted) VALUES(12,1001,11001,1)")
        job(13,4,['sending'])
        job(14,3,['acknowledged']);sql('DELETE FROM bc_messages WHERE broadcast_id=14')
        job(15,3,['rejected'],old=False)
        job(16,3,['acknowledged','rejected'])
        job(17,3,['acknowledged','rejected'])
        original=call('report',id=8);before=sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id=8')
        p=preview();assert p['recipients']==4 and p['messages']==0 and len(p['jobs'])==1,p
        assert preview(actor=1001) is None
        assert confirm(p,actor=1001)['status']=='denied'
        assert confirm(p,actor=9002)['status']=='stale'
        assert confirm(p,mode=2)['status']=='stale'
        sql("INSERT INTO bc_jobs(broadcast_id,action,state) VALUES(8,'pin',1)")
        assert confirm(p)['status']=='stale'
        sql("UPDATE bc_jobs SET state=3 WHERE broadcast_id=8")
        assert confirm(p)['status']=='stale' # completed interposed action changes revision
        p=preview();assert confirm(p)=={'status':'queued','jobs':1}
        assert sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id=8')==before
        assert call('report')==original
        assert call('action')['status']=='history_compacted'
        assert confirm(p)['status']=='stale'
        assert call('slice',batch=2) is True
        assert call('status')['removed_recipients']==2 and call('report')==original
        assert call('slice',batch=2) is True
        assert call('status')['state']=='done'
        assert sql("SELECT delivery_state FROM broadcast_recipients WHERE broadcast_id=8")=='unknown'
        assert sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id=8')=='2'
        assert call('report')==original
        assert call('action')['status']=='created'
        sql('UPDATE bc_jobs SET state=3 WHERE broadcast_id=8')
        cases.append('smart_compaction_snapshot_exact_scope_and_restart_safe_preserved_management')
        p=preview(mode=2);assert (p['recipients'],p['messages'])==(0,2),p
        assert confirm(p,mode=2)['status']=='queued'
        assert call('slice',batch=1) is True
        assert call('report')==original and call('status')['removed_messages']==1
        assert call('action')['status']=='history_compacted'
        drain()
        assert call('status')['state']=='done' and call('report')==original
        assert sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id=8')=='0'
        assert sql('SELECT COUNT(*) FROM send_list WHERE id=8 AND sample_message_id IS NULL')=='1'
        assert sql("SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id=8 AND delivery_state='unknown'")=='1'
        assert call('action')['status']=='history_compacted'
        assert preview(mode=2)['jobs']==[]
        cases.append('deep_compaction_preserves_report_and_unknown_exact_action_rejection')
        # Active dispatch, active message management, unresolved in-flight,
        # and contradictory frozen ACK evidence remain untouched.
        for id in [10,11,13,14]:
            p=preview(id=id,mode=2)
            assert p['jobs']==[],(id,p)
        p=preview(mode=2,scope='d20260101')
        assert {j['id'] for j in p['jobs']}=={9,12,16,17},p
        assert p['blocked']==3,p
        cases.append('cutoff_excludes_active_inflight_conflicting_and_newer_jobs')
        # Exact authenticated route: bad actor/keyboard does not enqueue.
        res=call('route',id=9,callback='broadcastCleanPreview_2_j9')
        assert res['handled'] and len(res['events'])==1,res
        keys=json.loads(res['events'][0][2])['inline_keyboard']
        cb=keys[0][0]['callback_data']
        assert cb.startswith('broadcastCleanGo_2_j9_') and len(cb.encode())<=64
        report=call('report',id=9)
        assert report['counts']['cancelled']==3
        assert not call('route',id=9,callback=cb,keyboard='wrong')['events']
        assert not call('route',id=9,callback=cb,sender=9002)['events']
        assert call('status',id=9) is None
        res=call('route',id=9,callback=cb)
        assert res['events'] and call('status',id=9)['state']=='queued',res
        drain()
        assert call('report',id=9)==report
        assert sql("SELECT delivery_state FROM broadcast_recipients WHERE broadcast_id=9")=='unknown'
        cases.append('private_telegram_preview_confirmation_and_cancelled_cohort_preservation')
        # Date input uses existing editor generation, including Persian digits.
        r=call('route',callback='broadcastCleanupDate_2',update=2000)
        assert r['events'] and sql('SELECT step FROM users WHERE userid=9001')=='broadcastCleanupDate_2',r
        r=call('route',input='2026-02-30',update=2001)
        assert r['events'] and sql('SELECT step FROM users WHERE userid=9001')=='broadcastCleanupDate_2',r
        r=call('route',input='۲۰۲۶-۰۱-۰۱',update=2002)
        assert r['events'] and sql('SELECT step FROM users WHERE userid=9001')=='none',r
        kb=json.loads(r['events'][0][2])['inline_keyboard'];cb=kb[0][0]['callback_data']
        assert cb.startswith('broadcastCleanGo_2_d20260101_'),kb
        cases.append('cutoff_editor_validates_date_and_preserves_generation')
        # Legacy denominator remains unknown even after deleting its ACK IDs.
        orig=call('report',id=12);assert orig['total'] is None and orig['counts']['acknowledged']==1
        p=preview(id=12,mode=2);assert confirm(p,id=12,mode=2)['status']=='queued'
        drain();assert call('report',id=12)==orig
        cases.append('legacy_acknowledgement_kept_without_invented_denominator')
        # Permission changes terminate remaining destructive work without
        # erasing the durable audit; owner can preview the remaining scope.
        p=preview(id=16,mode=2,actor=9002)
        assert confirm(p,id=16,mode=2,actor=9002)['status']=='queued'
        assert call('slice',batch=1) is True
        sql("INSERT INTO setting(type,value) VALUES('ADMIN_ROLE_9002','support')")
        assert call('slice') is True and call('status',id=16)['state']=='revoked'
        assert sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id=16')=='1'
        p=preview(id=16,mode=2);assert confirm(p,id=16,mode=2)['status']=='queued'
        drain();assert call('status',id=16)['state']=='done'
        assert sql("SELECT COUNT(*) FROM broadcast_history_cleanup WHERE broadcast_id=16 AND state='revoked'")=='1'
        cases.append('permission_revocation_stops_remaining_deletion_and_owner_reconfirms')
        # Failure after DELETE but before recording progress rolls back both.
        p=preview(id=17,mode=2);assert confirm(p,id=17,mode=2)['status']=='queued'
        sql("CREATE TRIGGER fixture_cleanup_failure BEFORE UPDATE ON broadcast_history_cleanup FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture progress failure'")
        assert 'error' in call('slice')
        assert call('status',id=17)['removed_recipients']==0
        assert sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id=17')=='2'
        sql('DROP TRIGGER fixture_cleanup_failure');drain()
        assert call('status',id=17)['state']=='done'
        assert sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id=17')=='0'
        assert sql('SELECT wallet FROM users WHERE userid=1001')=='50000'
        assert sql('SELECT COUNT(*) FROM send_list WHERE id IN (8,9,10,11,12,13,14,15,16,17)')=='10'
        cases.append('delete_and_progress_atomic_failure_recovery_no_financial_mutation')
        # New never-admitted terminal drafts have a revision, unlike
        # genuine legacy cancellation with an unknown frozen denominator.
        sql("INSERT INTO send_list(id,state,type,title,text,draft_revision,draft_create_key,created_at) VALUES (31,4,'draft','Discarded incomplete','',REPEAT('a',32),REPEAT('b',64),'2025-01-01'),(32,4,'text','Discarded complete','fixture',REPEAT('c',32),NULL,'2025-01-01')")
        before=preview(mode=2,scope='d20260101')
        for ident in (31,32):
            p=preview(id=ident,mode=2)
            assert p['jobs']==[] and p['empty']==0 and p['blocked']==0,p
            assert call('report',id=ident)=={'error':'broadcast_report_missing'}
        job(33,4)
        sql("INSERT INTO bc_messages(broadcast_id,userid,message_id) VALUES(33,1001,11001)")
        p=preview(mode=2,scope='d20260101')
        assert p['empty']==before['empty'] and {j['id'] for j in p['jobs']}=={j['id'] for j in before['jobs']}|{33},p
        orig=call('report',id=33)
        assert orig['total'] is None and orig['counts']['acknowledged']==1,orig
        assert sql("SELECT COUNT(*) FROM send_list WHERE id IN (31,32) AND state=4")== '2'
        assert sql("SELECT draft_create_key FROM send_list WHERE id=31")=='b'*64
        assert sql("SELECT COUNT(*) FROM broadcast_history_cleanup WHERE broadcast_id IN (31,32)")=='0'
        cases.append('discarded_draft_tombstones_excluded_from_retention_preserve_legacy_unknown')

    result=dict(status='PASS',complete=True,cases=len(cases),scenarios=cases,external_requests=0,production_mutations=0)
    if args.report:args.report.write_text(json.dumps(result)+'\n')
    print(json.dumps(result))
if __name__=='__main__':main()
