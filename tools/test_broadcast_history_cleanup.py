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
require_once $root.'/src/Broadcast/Retention.php';
require_once $root.'/src/Broadcast/AdvertisingReports.php';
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
$action=$spec['callback']??'jobCreate_'.($spec['action']??'pin').'_'.$id;
$frame=(object)['message_id'=>701,'date'=>time(),'chat'=>(object)['id'=>$actor,'type'=>'private'],
    'from'=>(object)['id'=>999999,'is_bot'=>true],
    'reply_markup'=>(object)['inline_keyboard'=>[[(object)['callback_data'=>$spec['keyboard']??$action]]]]];
function adSlice(mysqli $db,int $id,array $spec): array {
    if (!$db->begin_transaction()) throw new RuntimeException('fixture_begin');
    try {
        $r=achbotAdRetentionSliceLocked($db,$id,$spec['cutoff'],$spec['after']??0,$spec['batch']??2);
        if ($spec['rollback']??false) $db->rollback(); else $db->commit();
        return $r;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}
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
        'ad_report'=>achbotAdReport($db,$id),
        'ad_preview'=>achbotAdRetentionPreview($db,$id,$spec['cutoff']),
        'ad_slice'=>adSlice($db,$id,$spec),
        'ad_touch'=>achbotAdTouch($db,$actor,$spec['token'],$spec['message']??1000,$spec['event'],$spec['now'],$spec['destination']??null),

        'status'=>achbotBroadcastCleanupStatus($db,$id),
        'action'=>achbotBroadcastQueueAction($db,$actor,$primary,$id,$spec['action']??'pin',update:$update),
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
        # The global Storage cleanup landing/date/history requires Settings
        # authority. Individual-broadcast operations remain available.
        for cb in ('broadcastCleanup','broadcastCleanupDate_2','broadcastCleanupRequests_0','broadcastCleanPreview_2_d20260101'):
            assert not call('route',actor=9002,callback=cb)['events'],cb
        assert preview(actor=9002,mode=2,scope='d20260101') is None
        assert preview(actor=9002,mode=2)['jobs']
        sql("INSERT INTO setting(type,value) VALUES('ADMIN_ROLE_9002','manager')")
        bulk=preview(actor=9002,mode=2,scope='d20260101')
        assert bulk['jobs']
        assert call('route',actor=9002,callback='broadcastCleanup')['events']
        assert call('route',actor=9002,callback='broadcastCleanupDate_2',update=1500)['events']
        sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_9002'")
        assert not call('route',actor=9002,input='2026-01-01',update=1501)['events']
        assert confirm(bulk,actor=9002,mode=2,scope='d20260101')['status']=='denied'
        assert not call('route',actor=9002,callback='broadcastCleanGo_2_d20260101_'+bulk['token'])['events']
        assert sql('SELECT COUNT(*) FROM broadcast_history_cleanup')=='0'
        sql("UPDATE users SET step='none',temp=NULL WHERE userid=9002")
        sql("DELETE FROM setting WHERE type='ADMIN_ROLE_9002'")
        cases.append('settings_only_global_cleanup_preserves_scoped_operator_actions')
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
        res=call('route',actor=9002,callback='broadcastCleanPreview_2_j16')
        callbacks=lambda r:[b['callback_data'] for row in json.loads(r['events'][0][2])['inline_keyboard'] for b in row]
        keys=callbacks(res)
        assert 'broadcastOutcome_16_0' in keys and 'broadcastCleanup' not in keys
        cb=next(k for k in keys if k.startswith('broadcastCleanGo_2_j16_'))
        assert cb.endswith(p['token'])
        res=call('route',actor=9002,callback=cb)
        keys=callbacks(res)
        assert 'broadcastOutcome_16_0' in keys and 'st|home' not in keys and 'broadcastCleanupRequests_0' not in keys
        assert call('status',id=16)['state']=='queued'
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
        # Original ACKs, two independently pinned windows, and attribution
        # remain distinct. This fixture has no external requests.
        cutoff=1700001000
        def tracking(ident,track=100,attribute=200):
            sql(f"UPDATE send_list SET delivery_purpose='marketing',tracking_seconds={track},attribution_seconds={attribute} WHERE id={ident}")
        def entry(ident,uid,ack,track,touch=None,attribute=None):
            tail=',NULL,NULL,NULL' if touch is None else f',{touch},101,{touch+attribute}'
            sql(f"INSERT INTO broadcast_ad_entries(broadcast_id,user_row_id,userid,token_sha256,ack_at,track_until,last_touch_at,last_message_id,touch_until) SELECT {ident},id,userid,SHA2(MD5(CONCAT('{ident}:',userid)),256),{ack},{ack+track}{tail} FROM users WHERE userid={uid}")
        job(40,3,['acknowledged']*5)
        tracking(40)
        entry(40,1001,1700000000,100)
        entry(40,9001,1700000000,100,1700000050,200)
        entry(40,9002,1700000850,100,1700000949,200) # touch still in window
        entry(40,1002,1700000000,101) # contradictory original window
        entry(40,1003,1700000000,100,1700000050,200)
        # Seed an original admitted operation and its exact FK relation;
        # the real report verifier must preserve the original relation.
        quote=json.dumps({'request':{'kind':'BUY','price':100,'quantity':1,'server_id':1,'order_id':0}},separators=(',',':'))
        sql(f"INSERT INTO service_operations(id,command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at) SELECT 401,'checkout','fixture-401',id,userid,'BUY','{quote}',SHA2('{quote}',256),100,'awaiting_funds',UTC_TIMESTAMP(6),UTC_TIMESTAMP(6) FROM users WHERE userid=1003")
        sql("INSERT INTO broadcast_ad_attributions(service_operation_id,broadcast_id,user_row_id,touch_at,touch_message_id,admitted_at) SELECT 401,40,id,1700000050,101,1700000051 FROM users WHERE userid=1003")
        original=call('ad_report',id=40)
        assert original['tracked_ack']==5 and original['unique_entry']==3 and original['conversion']['admitted']==1 and original['conversion']['unknown']==0,original
        p=call('ad_preview',id=40,cutoff=cutoff)
        assert p=={'reason':None,'eligible':2,'touched':1},p
        # Force a failure after the actual deletion but before its counter
        # update; both the original rows and the report must be restored.
        before=sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=40 ORDER BY user_row_id')
        sql("CREATE TRIGGER fixture_ad_retention_fail BEFORE UPDATE ON send_list FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture ad checkpoint failure'")
        assert 'error' in call('ad_slice',id=40,cutoff=cutoff,batch=5)
        sql('DROP TRIGGER fixture_ad_retention_fail')
        assert sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=40 ORDER BY user_row_id')==before
        assert call('ad_report',id=40)==original
        r=call('ad_slice',id=40,cutoff=cutoff,batch=5,rollback=True)
        assert r['removed']==2 and call('ad_report',id=40)==original,r
        assert sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=40 ORDER BY user_row_id')==before
        # Run two separate connections concurrently from the same initial
        # cursor, then continue from zero. Each row contributes at most once.
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(call,'ad_slice',id=40,cutoff=cutoff,batch=2) for _ in range(2)]
            parallel_results=[f.result() for f in futures]
        assert all('error' not in r for r in parallel_results),parallel_results
        cursor=0
        while True:
            r=call('ad_slice',id=40,cutoff=cutoff,after=cursor,batch=2)
            assert r['scanned']<=2 and call('ad_report',id=40)==original,r
            if r['done']:break
            assert r['cursor']>cursor;cursor=r['cursor']
        assert sql('SELECT CONCAT(ad_compacted_ack,":",ad_compacted_touched) FROM send_list WHERE id=40')=='2:1'
        assert sql('SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id=40')=='3'
        assert sql('SELECT COUNT(*) FROM broadcast_ad_attributions WHERE service_operation_id=401')=='1'
        import hashlib
        assert call('ad_touch',id=40,actor=1001,token=hashlib.md5(b'40:1001').hexdigest(),event=1700000050,now=cutoff) is False
        assert call('ad_preview',id=40,cutoff=cutoff)['eligible']==0
        p=preview(id=40,mode=2);assert p['tracked_entries']==3,p
        assert confirm(p,id=40,mode=2)['status']=='queued';drain()
        assert call('ad_report',id=40)==original
        assert sql('SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id=40')=='3'
        cases.append('ad_retention_atomic_bounded_exact_cohort_with_attribution_and_existing_deep_cleanup')
        # Reverse the windows: an expired touch is insufficient while entry
        # remains valid. Cancelled-but-sending and inconsistent ACKs block.
        job(41,3,['acknowledged']);tracking(41,200,20)
        entry(41,1001,1700000900,200,1700000901,20)
        assert call('ad_preview',id=41,cutoff=cutoff)['eligible']==0
        assert call('ad_preview',id=41,cutoff=1700001100)['eligible']==1
        job(42,4,['acknowledged','sending']);tracking(42)
        entry(42,1001,1700000000,100)
        assert call('ad_slice',id=42,cutoff=cutoff)['reason']=='unresolved_dispatch'
        job(43,3,['acknowledged']);tracking(43)
        assert call('ad_slice',id=43,cutoff=cutoff)['reason']=='inconsistent_tracking'
        # A configured tracking policy without a purchase CTA does not
        # turn acknowledged, untracked recipients into missing ad evidence.
        sql("UPDATE send_list SET button_definition='[]' WHERE id=43")
        assert call('ad_report',id=43)['measurable'] is False
        assert call('ad_slice',id=43,cutoff=cutoff)['reason']=='not_terminal_tracked'
        p=preview(id=43);assert len(p['jobs'])==1 and p['tracked_entries']==0,p
        assert confirm(p,id=43)['status']=='queued';drain()
        cases.append('ad_retention_both_windows_unresolved_inconsistent_and_nonmeasurable_contracts')
        # Equal counts cannot substitute for original row/user identity.
        job(44,3,['acknowledged','acknowledged']);tracking(44)
        entry(44,1001,1700000000,100);entry(44,9001,1700000000,100)
        sql("UPDATE broadcast_ad_entries SET userid=9002 WHERE broadcast_id=44 AND userid=1001")
        conflict=sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=44 ORDER BY user_row_id')
        r=call('ad_slice',id=44,cutoff=cutoff,batch=1)
        assert r['reason']=='inconsistent_ack' and r['removed']==0 and r['blocked']==r['scanned']==2,r
        assert sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=44 ORDER BY user_row_id')==conflict
        assert not preview(id=44)['jobs']
        # An original completed Deep transition explains legitimately absent
        # message and recipient identities; count invariants still apply.
        job(45,3,['acknowledged','acknowledged']);tracking(45)
        entry(45,1001,1700000000,100);entry(45,9001,1700000000,100)
        report=call('ad_report',id=45)
        p=preview(id=45,mode=2);assert confirm(p,id=45,mode=2)['status']=='queued';drain()
        assert sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id=45')=='0'
        assert sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id=45')=='0'
        r=call('ad_slice',id=45,cutoff=cutoff,batch=1)
        assert r['removed']==1,r
        sql("UPDATE send_list SET ad_compacted_ack=0 WHERE id=45")
        r2=call('ad_slice',id=45,cutoff=cutoff,after=r['cursor'],batch=1)
        assert r2['reason']=='inconsistent_tracking' and r2['blocked']==1 and r2['removed']==0,r2
        sql("UPDATE send_list SET ad_compacted_ack=1 WHERE id=45")
        r2=call('ad_slice',id=45,cutoff=cutoff,after=r['cursor'],batch=1)
        assert r2['removed']==1 and call('ad_report',id=45)==report,r2
        assert call('ad_preview',id=45,cutoff=cutoff)['eligible']==0
        cases.append('ad_retention_original_ack_identity_and_resumed_cohort_after_deep')
        # Real partial Deep: exactly one removed message cannot explain
        # two absent message identities, even with matching total counts.
        job(46,3,['acknowledged']*4);tracking(46)
        for uid in (1001,9001,9002,1002):entry(46,uid,1700000000,100)
        first_row=int(sql('SELECT MIN(user_row_id) FROM broadcast_ad_entries WHERE broadcast_id=46'))
        sql(f"UPDATE broadcast_ad_entries SET ack_at={cutoff},track_until={cutoff+100} WHERE broadcast_id=46 AND user_row_id={first_row}")
        original=call('ad_report',id=46)
        p=preview(id=46,mode=2);assert confirm(p,id=46,mode=2)['status']=='queued'
        for _ in range(10):
            assert call('slice',batch=1) is True
            if sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id=46')=='3':break
        assert sql('SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id=46')=='0'
        assert sql('SELECT removed_messages FROM broadcast_history_cleanup WHERE broadcast_id=46')=='1'
        assert sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id=46')=='3'
        first=call('ad_slice',id=46,cutoff=cutoff,batch=1)
        assert first['removed']==0 and first['scanned']==1 and not first['done'],first
        oldrow,olduid=map(int,sql(f"SELECT e.user_row_id,e.userid FROM broadcast_ad_entries e JOIN bc_messages m ON m.broadcast_id=e.broadcast_id AND m.userid=e.userid WHERE e.broadcast_id=46 AND e.user_row_id>{first['cursor']} ORDER BY e.user_row_id LIMIT 1").split('\t'))
        fresh=int(sql('SELECT id FROM users WHERE userid=1003'))
        sql(f"UPDATE broadcast_ad_entries SET user_row_id={fresh},userid=1003 WHERE broadcast_id=46 AND user_row_id={oldrow}")
        conflict=sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=46 ORDER BY user_row_id')
        assert call('ad_preview',id=46,cutoff=cutoff)['reason']=='inconsistent_ack'
        resumed=call('ad_slice',id=46,cutoff=cutoff,batch=1,after=first['cursor'])
        assert resumed['reason']=='inconsistent_ack' and resumed['removed']==0,resumed
        assert sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=46 ORDER BY user_row_id')==conflict
        sql(f"UPDATE broadcast_ad_entries SET user_row_id={oldrow},userid={olduid} WHERE broadcast_id=46 AND user_row_id={fresh}")
        assert call('ad_report',id=46)==original
        assert call('ad_preview',id=46,cutoff=cutoff)['eligible']==3
        drain()
        assert call('ad_slice',id=46,cutoff=cutoff,batch=5)['removed']==3
        assert call('ad_report',id=46)==original
        cases.append('ad_retention_partial_deep_finite_missing_ack_budget')

        # A version-1 queued request cannot silently change the approved
        # deletion scope, even when part of its original work committed.
        job(50,3,['acknowledged']*3)
        orig=call('report',id=50)
        p=preview(id=50,mode=2)
        assert confirm(p,id=50,mode=2)['status']=='queued'
        assert call('slice',batch=2) is True
        sql("UPDATE broadcast_history_cleanup SET eligibility_version=1 WHERE broadcast_id=50")
        snapshot=sql('SELECT * FROM bc_messages WHERE broadcast_id=50 ORDER BY id')
        before=call('status',id=50)
        assert before['removed_recipients']==2
        assert call('slice') is True
        after=call('status',id=50)
        assert after['state']=='reconfirm' and after['removed_recipients']==2 and after['removed_messages']==0
        assert sql('SELECT * FROM bc_messages WHERE broadcast_id=50 ORDER BY id')==snapshot
        assert call('report',id=50)==orig
        p=preview(id=50,mode=2)
        assert confirm(p,id=50,mode=2)['status']=='queued'
        drain()
        assert call('report',id=50)==orig
        job(51,3,['acknowledged']*2)
        p=preview(id=51)
        assert confirm(p,id=51)['status']=='queued'
        sql("UPDATE broadcast_history_cleanup SET eligibility_version=1 WHERE broadcast_id=51")
        drain()
        assert call('status',id=51)['state']=='done'
        assert sql('SELECT COUNT(*) FROM bc_messages WHERE broadcast_id=51')=='2'
        cases.append('legacy_deep_reconfirmation_preserves_committed_prefix_and_smart_resumes')
        # A tracked plan uses the original acknowledged purchase action.
        # Rejected destination mismatches neither create nor refresh a touch.
        job(52,3,['acknowledged'])
        tracking(52)
        entry(52,1001,1700000000,100)
        definition=json.dumps([[{'kind':'plan','text':'Selected plan','plan':7,'category':3}]])
        sql(f"UPDATE send_list SET button_definition='{definition}' WHERE id=52")
        t=hashlib.md5(b'52:1001').hexdigest()
        kw=dict(id=52,actor=1001,token=t,event=1700000050,now=1700000051)
        before=sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=52')
        for destination in (None,{'plan':8,'category':3},{'plan':7,'category':4}):
            assert call('ad_touch',**kw,destination=destination) is False
            assert sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=52')==before
        assert call('ad_touch',**kw,destination={'plan':7,'category':3}) is True
        before=sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=52')
        assert call('ad_touch',**kw,destination={'plan':7,'category':3}) is False
        assert call('ad_touch',**dict(kw,event=1700000055,now=1700000056),message=1001,destination={'plan':8,'category':3}) is False
        assert sql('SELECT * FROM broadcast_ad_entries WHERE broadcast_id=52')==before
        job(53,3,['acknowledged'])
        tracking(53)
        entry(53,1001,1700000000,100)
        kw=dict(id=53,actor=1001,token=hashlib.md5(b'53:1001').hexdigest(),event=1700000050,now=1700000051)
        assert call('ad_touch',**kw,destination={'plan':7,'category':3}) is False
        assert call('ad_touch',**kw) is True
        cases.append('original_purchase_destination_required_for_attribution')



    result=dict(status='PASS',complete=True,cases=len(cases),scenarios=cases,external_requests=0,production_mutations=0)
    if args.report:args.report.write_text(json.dumps(result)+'\n')
    print(json.dumps(result))
if __name__=='__main__':main()
