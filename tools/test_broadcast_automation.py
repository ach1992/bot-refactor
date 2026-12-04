#!/usr/bin/env python3
"""Current typed advertising admission, episode identity and restart safety.
Only owned socket-only MariaDB, synthetic users and local queue evidence."""
import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import database_fixture as owned

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
DRIVER=r'''<?php
declare(strict_types=1);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');$spec=json_decode($argv[4],true,32,JSON_THROW_ON_ERROR);
require_once $root.'/src/Broadcast/Automation.php';
require_once $root.'/src/Broadcast/HistoryCleanup.php';
require_once $root.'/src/Storage/Maintenance.php';
$actor=$spec['actor']??9001;$primary=9001;$now=$spec['now']??1700000000;
$id=$spec['id']??1;
function locked(mysqli $db,callable $action): mixed {
    if (!$db->begin_transaction()) throw new RuntimeException('fixture_begin');
    try {$r=$action();if (!$db->commit()) throw new RuntimeException('fixture_commit');return $r;}
    catch(Throwable $e) {$db->rollback();throw $e;}
}
try {
    $out=match($spec['op']) {
        'create'=>locked($db,fn()=>achbotBroadcastCreateDraftLocked($db,$actor,$primary,$spec['group'],$spec['title'],$spec['key'])),
        'read'=>achbotBroadcastReadDraft($db,$id),
        'buttons'=>locked($db,function() use($db,$actor,$primary,$id,$spec) {achbotBroadcastSaveButtonsLocked($db,$actor,$primary,$id,$spec['revision'],$spec['rows']);return true;}),
        'draft_revision'=>achbotBroadcastDraftRevision(achbotBroadcastReadDraft($db,$id)),
        'edit'=>locked($db,function() use($db,$actor,$primary,$id,$spec) {achbotBroadcastEditDraftLocked($db,$actor,$primary,$id,$spec['revision'],$spec['title']??null,$spec['group']??null);return true;}),
        'content'=>locked($db,function() use($db,$actor,$primary,$id,$spec) {achbotBroadcastWriteContentLocked($db,$actor,$primary,$id,$spec['revision'],$spec['payload']);return true;}),
        'discard_token'=>achbotBroadcastDiscardToken(achbotBroadcastReadDraft($db,$id),$actor),
        'discard'=>locked($db,fn()=>achbotBroadcastDiscardLocked($db,$actor,$primary,$id,$spec['token'])),
        'manage'=>locked($db,fn()=>achbotBroadcastQueueActionLocked($db,$actor,$primary,$id,$spec['action'],$spec['input']??null,$spec['html']??null)),
        'stage'=>locked($db,fn()=>achbotAutomationStageEditLocked($db,$actor,$primary,$id,$spec['revision'])),
        'draft_preview'=>achbotBroadcastPreviewDraft($db,$actor,$primary,$id,'marketing'),
        'save_draft'=>locked($db,function() use($db,$actor,$primary,$id,$spec) {
            $job=achbotAutomationReadDraft($db,$id,true);
            achbotAutomationSaveDraftLocked($db,$actor,$primary,$id,achbotAutomationDraftRevision($job),$spec['config']);return true;
        }),
        'preview'=>achbotAutomationPreview($db,$actor,$primary,$id,$spec['config'],$now),
        'confirm'=>locked($db,fn()=>achbotAutomationConfirmLocked($db,$actor,$primary,$id,$spec['config'],$spec['token'],$now)),
        'immediate'=>achbotBroadcastConfirmDraft($db,$actor,$primary,$id,$spec['token']),
        'slice'=>achbotAutomationSlice($db,$primary,$now),
        'state'=>locked($db,function() use($db,$actor,$primary,$id,$spec,$now) {
            achbotAutomationStateLocked($db,$actor,$primary,$id,$spec['revision'],$spec['action'],$now);return true;
        }),
        'cancel'=>locked($db,fn()=>achbotBroadcastCancelLocked($db,$actor,$primary,$id)),
        'dispatch_authorized'=>achbotBroadcastDispatchAuthorized($db,achbotProviderRow($db,'SELECT * FROM send_list WHERE id=?','i',[$id]),$primary),
        'cleanup_preview'=>achbotBroadcastCleanupPreview($db,$actor,$primary,2,'j'.$id),
        'cleanup_confirm'=>achbotBroadcastCleanupConfirm($db,$actor,$primary,2,'j'.$id,$spec['token']),
        'cleanup_slice'=>achbotBroadcastCleanupSlice($db,$primary,2),
        'retention_begin'=>achbotStorageBeginPreview($db,$actor,$primary,'delivery'),
        'retention_slice'=>achbotStorageSlice($db,$primary,1),
        'retention_status'=>achbotStorageRequest($db,$spec['token']),
        'retention_control'=>achbotStorageControl($db,$actor,$primary,$spec['token'],$spec['version'],$spec['action']),
        'outcomes'=>achbotBroadcastOutcomeCounts($db,$id),
        default=>throw new RuntimeException('fixture_op')
    };
} catch(Throwable $e) {$out=['error'=>$e->getMessage(),'class'=>get_class($e),'sql_errno'=>$e instanceof AchbotProviderStorageException?$e->sqlErrno:null];}
echo json_encode($out,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
'''
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-disposable',action='store_true',required=True)
    ap.add_argument('--report',type=Path)
    args=ap.parse_args();cases=[]
    with owned.owned_database(databases=(DB,)) as (w,env):
        sql=lambda q: owned.sql_command(w,env,q,DB).strip()
        driver=w/'automation.php';driver.write_text(DRIVER)
        def call(op,**kw):
            p=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**kw))],
                env=env,text=True,capture_output=True,timeout=30)
            assert p.returncode==0,(p.stdout,p.stderr)
            return json.loads(p.stdout)
        t=1700000000
        sql("UPDATE users SET step='none',marketing_consent=0,marketing_revision=1,marketing_changed_at=UTC_TIMESTAMP(6); UPDATE users SET marketing_consent=1 WHERE userid=1001")
        sql("INSERT INTO users(userid,name,username,refcode,wallet,date,first_start,marketing_consent,marketing_revision,marketing_changed_at) VALUES (1002,'Other','fixture','0',50000,'1700000000','sent',0,1,UTC_TIMESTAMP(6))")
        def draft(group='all'):
            sql(f"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose) VALUES ('text','Fixture','fixture','fixture',0,'{group}','marketing')")
            j=int(sql('SELECT MAX(id) FROM send_list'))
            p=call('draft_preview',id=j)
            assert p is not None,p
            return j,p
        def config(mode='schedule',start=t,period=0,grace=60,cooldown=0):
            return dict(mode=mode,start_at=start,period_seconds=period,grace_seconds=grace,cooldown_seconds=cooldown)
        def add(c,group='all',actor=9001):
            j,_=draft(group)
            p=call('preview',id=j,config=c,actor=actor,now=t)
            assert p['count']==1,p
            i=call('confirm',id=j,config=c,token=p['token'],actor=actor,now=t)
            assert isinstance(i,int),i
            return i,j
        def ids(i):
            return [int(x) for x in sql(f'SELECT id FROM send_list WHERE automation_id={i} ORDER BY occurrence_at').splitlines()]
        def recipients(j):
            return sql(f'SELECT userid FROM broadcast_recipients WHERE broadcast_id={j} ORDER BY userid')
        def revision(i):return sql(f'SELECT revision FROM broadcast_automations WHERE id={i}')
        def transition(i,action,actor=9001):
            return call('state',id=i,action=action,revision=revision(i),actor=actor,now=t)
        def finish(j):
            # Synthetic terminal receipt evidence, no Telegram dispatch.
            sql(f"""UPDATE broadcast_recipients SET delivery_state='acknowledged',attempted_at=UTC_TIMESTAMP(6),resolved_at=UTC_TIMESTAMP(6) WHERE broadcast_id={j};
                INSERT INTO bc_messages(broadcast_id,userid,message_id) SELECT broadcast_id,userid,userid+10000 FROM broadcast_recipients WHERE broadcast_id={j};
                UPDATE send_list SET state=3 WHERE id={j};""")
        # Preview is a pure read; confirmation consumes exactly one source
        # draft into a template that cannot also be sent as an immediate job.
        j,p=draft();c=config(start=t+60)
        f=call('preview',id=j,config=c,now=t)
        assert f['count']==1 and sql('SELECT COUNT(*) FROM broadcast_automations')=='0'
        assert 'error' in call('confirm',id=j,config=dict(c,grace_seconds=61),token=f['token'],now=t)
        assert 'error' in call('confirm',id=j,config=c,token=f['token'],actor=9002,now=t)
        i=call('confirm',id=j,config=c,token=f['token'],now=t)
        assert isinstance(i,int),i
        assert call('immediate',id=j,token=p['token'])=='state'
        assert 'error' in call('confirm',id=j,config=c,token=f['token'],now=t)
        assert call('slice',now=t) is False
        with ThreadPoolExecutor(2) as pool:
            outcomes=list(pool.map(lambda _:call('slice',now=t+60),range(2)))
        assert sorted(outcomes)==[False,True],outcomes
        assert len(ids(i))==1 and recipients(ids(i)[0])=='1001'
        assert call('slice',now=t+120) is False
        assert sql(f'SELECT state FROM broadcast_automations WHERE id={i}')=='finished'
        cases.append('once_exact_preview_owner_concurrency_and_restart')
        j,p=draft();c=config(start=t+60)
        assert call('save_draft',id=j,config=c) is True
        reviewed=call('draft_preview',id=j)
        assert reviewed['scheduled'] and call('immediate',id=j,token=reviewed['token'])=='stale'
        assert call('save_draft',id=j,config=None) is True
        fresh=call('draft_preview',id=j)
        assert not fresh['scheduled'] and call('immediate',id=j,token=reviewed['token'])=='stale'
        assert call('immediate',id=j,token=fresh['token'])=='confirmed'
        assert sql(f'SELECT state FROM send_list WHERE id={j}')=='1'
        cases.append('explicit_delivery_mode_prevents_immediate_confirmation_of_scheduled_draft')
        # Latest recurring slot, no accumulated missed dispatches.
        i,_=add(config(start=t+100,period=100,grace=15))
        assert call('slice',now=t+415) is True
        assert len(ids(i))==1 and sql(f'SELECT occurrence_at FROM send_list WHERE id={ids(i)[0]}')==str(t+400)
        assert sql(f'SELECT skipped_occurrences FROM broadcast_automations WHERE id={i}')=='3'
        assert call('slice',now=t+520) is True and len(ids(i))==1
        assert sql(f'SELECT skipped_occurrences FROM broadcast_automations WHERE id={i}')=='4'
        assert transition(i,'pause') is True
        assert call('slice',now=t+900) is False
        assert transition(i,'resume') is True
        assert call('slice',now=t+900) is True
        assert len(ids(i))==2
        assert sql(f'SELECT skipped_occurrences FROM broadcast_automations WHERE id={i}')=='7'
        assert transition(i,'pause') is True
        cases.append('recurrence_grace_pause_resume_latest_slot_only')
        # Exact current named condition. One per observed continuous true
        # episode, regardless of a deleted historical message.
        d=json.dumps({'kind':'wallet','operator':'at_least','amount':1000},separators=(',',':'))
        sql(f"INSERT INTO customer_segments(id,title,definition,revision) VALUES (1,'Condition','{d}',REPEAT('a',32))")
        i,_=add(config('condition',start=t+1000,grace=0),'seg_1')
        result=call('slice',now=t+1000);assert result is True,result
        j=ids(i)[0];assert recipients(j)=='1001'
        finish(j)
        p=call('cleanup_preview',id=j);assert p['recipients']==p['messages']==1,p
        assert call('cleanup_confirm',id=j,token=p['token'])['status']=='queued'
        while call('cleanup_slice') is True:pass
        assert sql(f'SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id={j}')=='0'
        compacted=j
        assert call('slice',now=t+1060) is True and ids(i)==[j]
        sql('UPDATE users SET wallet=0 WHERE userid=1001')
        assert call('slice',now=t+1120) is True and ids(i)==[j]
        sql('UPDATE users SET wallet=50000 WHERE userid=1001')
        assert call('slice',now=t+1180) is True and len(ids(i))==2
        sql('UPDATE users SET marketing_consent=0,marketing_revision=marketing_revision+1,marketing_changed_at=UTC_TIMESTAMP(6) WHERE userid=1001')
        assert call('slice',now=t+1240) is True and len(ids(i))==2
        sql('UPDATE users SET marketing_consent=1,marketing_revision=marketing_revision+1,marketing_changed_at=UTC_TIMESTAMP(6) WHERE userid=1001')
        assert call('slice',now=t+1300) is True and len(ids(i))==3
        assert transition(i,'pause') is True
        cases.append('condition_episodes_consent_and_deep_cleanup_independence')
        i,_=add(config('condition',start=t+1400,grace=0,cooldown=180),'seg_1')
        assert call('slice',now=t+1400) is True and len(ids(i))==1
        sql('UPDATE users SET wallet=0 WHERE userid=1001')
        assert call('slice',now=t+1460) is True and len(ids(i))==1
        sql('UPDATE users SET wallet=50000 WHERE userid=1001')
        assert call('slice',now=t+1520) is True and len(ids(i))==1
        assert call('slice',now=t+1580) is True and len(ids(i))==2
        assert call('slice',now=t+1640) is True and len(ids(i))==2
        assert call('slice',now=t+1760) is True and len(ids(i))==3
        # Approved group definition changed even if still the same members.
        sql("UPDATE customer_segments SET revision=REPEAT('b',32) WHERE id=1")
        assert call('slice',now=t+1820) is True and len(ids(i))==3
        assert sql(f'SELECT CONCAT(state,":",reason) FROM broadcast_automations WHERE id={i}')=='review:definition_changed'
        cases.append('cooldown_continuous_and_reentry_group_revision_review')
        i,_=add(config(start=t+1900,period=100),actor=9002)
        assert call('slice',now=t+1900) is True
        j=ids(i)[0];assert call('dispatch_authorized',id=j) is True
        sql("UPDATE users SET isAdmin=0 WHERE userid=9002")
        assert call('dispatch_authorized',id=j) is False
        assert call('slice',now=t+2000) is True and len(ids(i))==1
        assert sql(f'SELECT CONCAT(state,":",reason) FROM broadcast_automations WHERE id={i}')=='review:authorization_changed'
        cases.append('role_revocation_blocks_future_and_current_dispatch')
        i,_=add(config(start=t+2100))
        sql(f'UPDATE broadcast_automations SET grace_seconds=999 WHERE id={i}')
        assert call('slice',now=t+2100) is True and not ids(i)
        assert sql(f'SELECT state FROM broadcast_automations WHERE id={i}')=='review'
        cases.append('direct_policy_change_requires_fresh_approval')
        i,_=add(config(start=t+2200,period=100))
        assert call('slice',now=t+2200) is True
        j=ids(i)[0];old=revision(i)
        assert 'error' in call('state',actor=1001,id=i,revision=old,action='end')
        assert 'error' in transition(i,'archive')
        assert transition(i,'end') is True
        assert sql(f'SELECT CONCAT(state,":",next_due IS NULL) FROM broadcast_automations WHERE id={i}')=='ended:1'
        assert sql(f'SELECT state FROM send_list WHERE id={j}')=='1'
        assert 'error' in call('state',id=i,revision=old,action='pause')
        assert 'error' in transition(i,'resume')
        assert call('cancel',id=j,actor=1001).get('error')=='broadcast_cancel_denied'
        assert call('cancel',id=j) is True
        assert call('cancel',id=j) is False
        assert recipients(j)=='1001'
        assert transition(i,'archive') is True
        assert sql(f'SELECT state FROM broadcast_automations WHERE id={i}')=='archived'
        assert call('slice',now=t+2300) is False and ids(i)==[j]
        assert 'error' in transition(i,'resume')
        cases.append('permanent_end_archive_and_independent_current_dispatch_stop')
        # Application commands need no Telegram message, callback or step.
        create=dict(title='Typed draft',group='all',key='app:fixture:1')
        assert 'error' in call('create',actor=1001,**create)
        d=call('create',**create);assert isinstance(d,int),d
        assert call('create',**create)==d
        assert call('read',id=d)['type']=='draft'
        rev=call('draft_revision',id=d);old_discard=call('discard_token',id=d)
        assert call('edit',id=d,revision=rev,title='New title',group='seg_1') is True
        assert 'error' in call('edit',id=d,revision=rev,title='Stale')
        rev=call('draft_revision',id=d)
        assert 'error' in call('content',id=d,actor=1001,revision=rev,payload=dict(type='text',text='text',html='text'))
        assert call('content',id=d,revision=rev,payload=dict(type='text',text='content',html='<b>content</b>')) is True
        assert call('create',**create)==d
        assert call('read',id=d)['text_html']=='<b>content</b>'
        assert call('discard',id=d,token=old_discard) is False
        p=call('draft_preview',id=d);discard=call('discard_token',id=d)
        assert call('immediate',id=d,token=p['token'],actor=9002)!='confirmed'
        assert call('immediate',id=d,token=p['token'])=='confirmed'
        assert call('discard',id=d,token=discard) is False
        assert recipients(d)=='1001'
        finish(d)
        assert 'error' in call('manage',id=d,action='pin',actor=1001)
        assert call('manage',id=d,action='pin')['status']=='created'
        assert call('manage',id=d,action='pin')['status']=='active'
        assert call('manage',id=compacted,action='pin')['status']=='history_compacted'
        unused=call('create',title='Unused',group='all',key='app:fixture:2')
        token=call('discard_token',id=unused)
        assert 'error' in call('discard',id=unused,token=token,actor=1001)
        assert call('discard',id=unused,token=token) is True
        assert call('discard',id=unused,token=token) is False
        assert call('create',title='Unused',group='all',key='app:fixture:2')==unused
        assert call('cleanup_preview',id=unused)['empty']==0 and call('cleanup_preview',id=unused)['jobs']==[]
        cases.append('typed_create_edit_content_revision_discard_confirm_and_management_without_transport')
        # Edit a paused future condition without replacing its earlier episode.
        template,_=draft()
        old_buttons=[[dict(kind='buy',text='Original action')]]
        assert call('buttons',id=template,revision=call('draft_revision',id=template),rows=old_buttons) is True
        c=config('condition',start=t+2400,grace=0)
        f=call('preview',id=template,config=c,now=t)
        i=call('confirm',id=template,config=c,token=f['token'],now=t)
        assert isinstance(i,int),i
        assert call('slice',now=t+2400) is True
        occurrence=ids(i)[0];finish(occurrence)
        assert transition(i,'pause') is True
        stage=call('stage',id=i,revision=revision(i));assert isinstance(stage,int),stage
        assert call('stage',id=i,revision=revision(i))==stage
        rev=call('draft_revision',id=stage)
        assert call('content',id=stage,revision=rev,payload=dict(type='text',text='future',html='future')) is True
        new_buttons=[[dict(kind='url',text='Future link',url='https://example.invalid/future')]]
        assert call('buttons',id=stage,revision=call('draft_revision',id=stage),rows=new_buttons) is True
        c=config('condition',start=t+2400,grace=0)
        f=call('preview',id=stage,config=c,now=t+2401)
        assert f['job']['text']=='future',f
        assert call('confirm',id=stage,config=c,token=f['token'],now=t+2401)==i
        assert sql(f'SELECT state FROM broadcast_automations WHERE id={i}')=='paused'
        assert sql(f'SELECT text FROM send_list WHERE id={template}')=='future'
        assert sql(f'SELECT text FROM send_list WHERE id={occurrence}')=='fixture'
        assert json.loads(sql(f'SELECT button_definition FROM send_list WHERE id={occurrence}'))==old_buttons
        assert json.loads(sql(f'SELECT button_definition FROM send_list WHERE id={template}'))==new_buttons
        assert transition(i,'resume') is True
        assert call('slice',now=t+2460) is True and ids(i)==[occurrence]
        cases.append('typed_reviewed_future_condition_edit_preserves_existing_episode_and_occurrence')
        stage=call('stage',id=i,revision=revision(i))
        assert isinstance(stage,int),stage
        assert call('discard',id=stage,token=call('discard_token',id=stage)) is True
        p=call('cleanup_preview',id=stage)
        assert p['jobs']==[] and p['empty']==0,p
        assert sql(f'SELECT COUNT(*) FROM send_list WHERE id={stage} AND state=4 AND draft_revision IS NOT NULL AND audience_frozen_at IS NULL AND edit_automation_id IS NULL')=='1'
        assert call('stage',id=i,revision=revision(i))!=stage
        assert sql(f'SELECT text FROM send_list WHERE id={template}')=='future'
        assert ids(i)==[occurrence]
        cases.append('discarded_stage_excluded_from_retention_keeps_rule_and_prior_occurrence')
        # Real condition admission for a second member leaves an independent
        # frozen queued occurrence, which must remain deliverable after End.
        sql("UPDATE users SET marketing_consent=1,marketing_revision=marketing_revision+1,marketing_changed_at=UTC_TIMESTAMP(6) WHERE userid=1002")
        assert call('slice',now=t+2520) is True
        queued=ids(i)[-1];assert queued!=occurrence and recipients(queued)=='1002'
        assert transition(i,'end') is True
        assert transition(i,'archive') is True
        sql(f"UPDATE broadcast_automations SET updated_at=UTC_TIMESTAMP()-INTERVAL 100 DAY WHERE id={i}")
        # Explicit contradictory synthetic member timestamp must be retained.
        sql(f"INSERT INTO broadcast_automation_members(automation_id,user_row_id,userid,eligible,sent_in_episode,last_admitted_at) SELECT {i},id,userid,1,1,UNIX_TIMESTAMP() FROM users WHERE userid=9001")
        original=sql(f'SELECT * FROM broadcast_automation_members WHERE automation_id={i} ORDER BY user_row_id')
        others=sql(f'SELECT * FROM broadcast_automation_members WHERE automation_id<>{i} ORDER BY automation_id,user_row_id')
        assert len(original.splitlines())==3 and others
        protected='broadcast_automations,send_list,broadcast_recipients,bc_messages,broadcast_ad_entries,broadcast_ad_attributions,users,pays,wallet_entries'
        before=sql('CHECKSUM TABLE '+protected)
        report=call('outcomes',id=occurrence);pending=call('outcomes',id=queued)
        def retention_begin():
            r=call('retention_begin');assert r['status']=='previewing',r
            return r['request']
        def retention_status(r):return call('retention_status',token=r['token'])
        def retention_control(r,action):
            return call('retention_control',token=r['token'],version=int(r['control_version']),action=action)
        def drain_retention(r,state):
            for _ in range(100):
                v=retention_status(r)
                if v['state']==state:return v
                z=call('retention_slice');assert z['status'] not in ('idle','failed','paused_preview','paused_cleanup'),z
            raise AssertionError('retention did not finish')
        r=drain_retention(retention_begin(),'ready')
        assert int(r['preview_eligible'])==2 and int(r['preview_excluded'])==1 and int(r['preview_blocked'])==1,r
        assert sql(f'SELECT * FROM broadcast_automation_members WHERE automation_id={i} ORDER BY user_row_id')==original
        assert retention_control(r,'confirm')['status']=='queued'
        # Each batch removes at most one checkpoint. Stop/resume after a
        # partial page; the committed cursor prevents duplicated accounting.
        for _ in range(30):
            call('retention_slice');v=retention_status(r)
            if int(v['processed_count'])==1:break
        else:raise AssertionError('no first checkpoint')
        assert v['state']=='queued' and int(v['target_id'])==i,v
        assert retention_control(v,'pause')['status']=='paused_cleanup'
        assert retention_control(retention_status(r),'resume')['status']=='queued'
        done=drain_retention(r,'done')
        assert int(done['processed_count'])==2 and int(done['excluded_count'])==1 and int(done['blocked_targets'])==1,done
        assert sql(f'SELECT userid FROM broadcast_automation_members WHERE automation_id={i}')=='9001'
        assert sql(f'SELECT * FROM broadcast_automation_members WHERE automation_id<>{i} ORDER BY automation_id,user_row_id')==others
        assert sql('CHECKSUM TABLE '+protected)==before
        assert call('outcomes',id=occurrence)==report and call('outcomes',id=queued)==pending
        assert call('dispatch_authorized',id=queued) is True
        assert 'error' in transition(i,'resume') and 'error' in call('stage',id=i,revision=revision(i))
        again=drain_retention(retention_begin(),'ready')
        assert int(again['preview_eligible'])==0 and int(again['preview_blocked'])==1,again
        cases.append('terminal_automation_members_retention_preserves_occurrences_and_resume_fences')



    result=dict(status='PASS',complete=True,cases=len(cases),scenarios=cases,external_requests=0)
    if args.report:args.report.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
