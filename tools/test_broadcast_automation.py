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
    if (isset($spec['tz'])) {
        $zone=$spec['tz'];
        if (!in_array($zone,['+05:30','-05:30'],true)) throw new RuntimeException('fixture_timezone');
        $db->query("SET time_zone='$zone'");
    }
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
        'draft_preview'=>achbotBroadcastPreviewDraft($db,$actor,$primary,$id,$spec['purpose']??'marketing'),
        'review'=>achbotAutomationReviewFacts($db,$actor,$primary,$id,$now,false),
        'reapprove'=>locked($db,function() use($db,$actor,$primary,$id,$spec,$now) {
            achbotAutomationReapproveLocked($db,$actor,$primary,$id,$spec['token'],$now);return true;
        }),
        'marketing_group_preview'=>achbotMarketingGroupPreview($db,$actor,$primary,$id),
        'marketing_group_restore'=>achbotMarketingGroupRestore($db,$actor,$primary,$id,$spec['token']),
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
        'retention_slice'=>achbotStorageSlice($db,$primary,(int)($spec['batch']??1)),
        'retention_status'=>achbotStorageRequest($db,$spec['token']),
        'retention_control'=>achbotStorageControl($db,$actor,$primary,$spec['token'],$spec['version'],$spec['action']),
        'terminal_members'=>locked($db,fn()=>achbotAutomationRetentionPageLocked($db,$id,$now,0,100,$spec['preview'])),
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
        def draft(group='all',purpose='marketing'):
            assert purpose in ('marketing','service')
            sql(f"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose) VALUES ('text','Fixture','fixture','fixture',0,'{group}','{purpose}')")
            j=int(sql('SELECT MAX(id) FROM send_list'))
            p=call('draft_preview',id=j,purpose=purpose)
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
        def drain_retention(r,state,tz=None,batch=1):
            for _ in range(100):
                v=retention_status(r)
                if v['state']==state:return v
                z=call('retention_slice',batch=batch,**({'tz':tz} if tz else {}));assert z['status'] not in ('idle','failed','paused_preview','paused_cleanup'),z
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
        retention_metrics=[dict(kind='ended_automation_members',original_population=3,
            eligible_rows=2,retained_rows=1,blocked_rows=1,repeat_eligible=0,payload_bytes_measured=False,
            reason='fixed identity/timestamp membership rows; future admission timestamp contradictory')]
        cases.append('terminal_automation_members_retention_preserves_occurrences_and_resume_fences')

        # Independent disposition oracle: choose fixture histories from
        # the original create/discard/admission commands, not from the
        # retention SELECT. The full protected rows and payload values are
        # captured before preview and compared after execution.
        assert retention_control(again,'cancel')['status']=='cancelled'
        # A whole page of contradictory member records must count records,
        # not just one blocked rule. Preserve exact original membership bytes.
        sql(f"INSERT INTO broadcast_automation_members(automation_id,user_row_id,userid,eligible,sent_in_episode,last_admitted_at) SELECT {i},id,userid,1,1,UNIX_TIMESTAMP() FROM users WHERE userid=9002")
        two=sql(f'SELECT * FROM broadcast_automation_members WHERE automation_id={i} ORDER BY user_row_id')
        assert len(two.splitlines())==2
        multi=drain_retention(retention_begin(),'ready',batch=100)
        assert int(multi['preview_eligible'])==0 and int(multi['preview_excluded'])==2 and int(multi['preview_blocked'])==2,multi
        assert retention_control(multi,'confirm')['status']=='queued'
        multi=drain_retention(multi,'done',batch=100)
        assert int(multi['processed_count'])==0 and int(multi['excluded_count'])==2 and int(multi['blocked_targets'])==2,multi
        assert sql(f'SELECT * FROM broadcast_automation_members WHERE automation_id={i} ORDER BY user_row_id')==two
        cases.append('terminal_automation_multiple_blocked_members_counted_as_records')
        # Keep the subsequent independently measured fixture population intact.
        sql(f"DELETE FROM broadcast_automation_members WHERE automation_id={i} AND userid=9002")
        def discarded_fixture(key,mode='discard'):
            d=call('create',title='Original draft',group='all',key=key)
            assert isinstance(d,int),d
            assert call('content',id=d,revision=call('draft_revision',id=d),
                payload=dict(type='photo',text='Original caption',html='<b>Original caption</b>',file='fixture-media-id')) is True
            assert call('buttons',id=d,revision=call('draft_revision',id=d),
                rows=[[dict(kind='url',text='Link',url='https://example.invalid/fixture')]]) is True
            token=call('discard_token',id=d)
            if mode=='discard':
                assert call('discard',id=d,token=token,tz='+05:30') is True
                assert sql(f'SELECT ABS(TIMESTAMPDIFF(SECOND,discarded_not_after,UTC_TIMESTAMP()))<10 FROM send_list WHERE id={d}')=='1'
                assert sql(f"SELECT title IS NULL AND text IS NULL AND text_html IS NULL AND file_id IS NULL AND audience_snapshot IS NULL AND button_definition IS NULL AND target_group IS NULL AND delivery_purpose IS NULL AND automation_draft_config IS NULL FROM send_list WHERE id={d}")=='1'
                # Explicitly simulate the previous-version retained payload
                # to preserve the migration/retention oracle below.
                sql(f"UPDATE send_list SET type='photo',title='Legacy draft',text='Legacy caption',text_html='<b>Legacy caption</b>',file_id='fixture-media-id',target_group='all',delivery_purpose='marketing' WHERE id={d}")
            elif mode=='cancel':
                f=call('draft_preview',id=d)
                assert call('immediate',id=d,token=f['token'])=='confirmed'
                assert call('cancel',id=d) is True
                assert sql(f'SELECT discarded_not_after IS NULL FROM send_list WHERE id={d}')=='1'
            return d,token
        old,old_token=discarded_fixture('retention:old')
        recent,_=discarded_fixture('retention:recent')
        legacy,_=discarded_fixture('retention:legacy')
        contradiction,_=discarded_fixture('retention:contradiction')
        bad_time,_=discarded_fixture('retention:bad-time')
        opened,_=discarded_fixture('retention:open','open')
        cancelled,_=discarded_fixture('retention:cancelled','cancel')
        # A real source-owned discard of the automation edit stage can be
        # cleaned too, without erasing its effective template or occurrence.
        # Staged cancellation is also immediately scrubbed. Model an
        # installed legacy stage separately for the old retention operation.
        assert sql(f'SELECT title IS NULL AND text IS NULL AND audience_snapshot IS NULL AND automation_draft_config IS NULL FROM send_list WHERE id={stage}')=='1'
        sql(f"UPDATE send_list SET type='text',title='Legacy stage',text='Legacy staged fixture',target_group='all',delivery_purpose='marketing' WHERE id={stage}")
        eligible=[old,stage]
        for j in [*eligible,legacy,contradiction]:
            sql(f'UPDATE send_list SET created_at=NOW()-INTERVAL 101 DAY,discarded_not_after=UTC_TIMESTAMP()-INTERVAL 100 DAY WHERE id={j}')
        sql(f'UPDATE send_list SET discarded_not_after=NULL WHERE id={legacy}')
        sql(f'UPDATE send_list SET discarded_not_after=UTC_TIMESTAMP()-INTERVAL 100 DAY WHERE id={bad_time}')
        sql(f'UPDATE send_list SET created_at=NOW()-INTERVAL 101 DAY WHERE id IN ({opened},{cancelled},{recent})')
        sql(f"UPDATE send_list SET discarded_not_after=UTC_TIMESTAMP()-INTERVAL 90 DAY-INTERVAL 30 MINUTE WHERE id={old}")
        sql(f"UPDATE send_list SET discarded_not_after=UTC_TIMESTAMP()-INTERVAL 90 DAY+INTERVAL 30 MINUTE WHERE id={recent}")
        sql(f"INSERT INTO bc_messages(broadcast_id,userid,message_id) VALUES ({contradiction},9001,54321)")
        def row(j):return sql(f'SELECT * FROM send_list WHERE id={j}')
        def identity(j):return sql(f'SELECT id,state,type,title,target_group,delivery_purpose,draft_revision,draft_create_key,created_at,discarded_not_after FROM send_list WHERE id={j}')
        unchanged=[recent,legacy,contradiction,bad_time,opened,cancelled,template,occurrence,queued,unused]
        saved={j:row(j) for j in [*eligible,*unchanged]}
        identities={j:identity(j) for j in eligible}
        # Independent byte oracle: actual before/after SQL OCTET_LENGTH.
        variable_fields=['text','text_html','file_id','audience_snapshot','automation_draft_config','button_definition','copy_origin']
        byte_expr='+'.join('COALESCE(OCTET_LENGTH('+f+'),0)' for f in variable_fields)
        expected_bytes=sum(int(sql(f'SELECT {byte_expr} FROM send_list WHERE id={j}')) for j in eligible)
        protected_bytes=sum(int(sql(f'SELECT {byte_expr} FROM send_list WHERE id={j}')) for j in unchanged)
        original_protected_count=len(unchanged)
        protected_no_draft=protected.replace(',send_list','')
        checksums=sql('CHECKSUM TABLE '+protected_no_draft+',bc_jobs,broadcast_history_cleanup,broadcast_automation_members')
        r=drain_retention(retention_begin(),'ready',tz='+05:30')
        assert int(r['preview_eligible'])==len(eligible) and int(r['preview_payload_bytes'])==expected_bytes,r
        assert all(row(j)==v for j,v in saved.items())
        later,_=discarded_fixture('retention:later')
        sql(f'UPDATE send_list SET created_at=NOW()-INTERVAL 101 DAY,discarded_not_after=UTC_TIMESTAMP()-INTERVAL 100 DAY WHERE id={later}')
        saved[later]=row(later);unchanged.append(later)
        assert retention_control(r,'confirm')['status']=='queued'
        done=drain_retention(r,'done',tz='-05:30')
        assert int(done['processed_count'])==len(eligible) and int(done['payload_bytes'])==expected_bytes,done
        for j in eligible:
            assert identity(j)==identities[j]
            assert int(sql(f'SELECT {byte_expr} FROM send_list WHERE id={j}'))==0
            assert sql(f'SELECT chat_id IS NULL AND message_id IS NULL AND tracking_seconds IS NULL AND attribution_seconds IS NULL FROM send_list WHERE id={j}')=='1'
            assert call('read',id=j) is None
            assert 'error' in call('outcomes',id=j)
        assert all(row(j)==saved[j] for j in unchanged)
        assert sql('CHECKSUM TABLE '+protected_no_draft+',bc_jobs,broadcast_history_cleanup,broadcast_automation_members')==checksums
        assert call('create',title='Original draft',group='all',key='retention:old')==old
        assert call('discard',id=old,token=old_token) is False
        assert call('outcomes',id=occurrence)==report and call('outcomes',id=queued)==pending
        r=drain_retention(retention_begin(),'ready')
        assert int(r['preview_eligible'])==1,r
        assert retention_control(r,'confirm')['status']=='queued'
        done=drain_retention(r,'done')
        assert int(done['processed_count'])==1,done
        r=drain_retention(retention_begin(),'ready')
        assert int(r['preview_eligible'])==0,r
        assert retention_control(r,'cancel')['status']=='cancelled'
        retention_metrics.append(dict(kind='discarded_broadcast_draft',original_population=len(eligible)+original_protected_count,
            eligible_rows=len(eligible),original_bytes=expected_bytes+protected_bytes,retained_bytes=protected_bytes,
            saved_bytes=expected_bytes,protected_rows=original_protected_count,
            protected_reasons=['within_cutoff','missing_historical_bound','contradictory_reference','invalid_time',
                'open_draft','admitted_cancelled','automation_template','occurrence','queued_occurrence','unused_draft'],
            repeat_eligible=0))
        cases.append('discarded_broadcast_draft_oracle_closure_horizon_replay_and_protected_history')

        # Source-real mode transitions: a condition's membership is retained
        # by the schedule edit. Only irreversible terminal states retire it.
        sql("UPDATE users SET marketing_consent=0 WHERE userid=1002")
        def switched(slot,terminal):
            rule,_=add(config('condition',start=slot,grace=0))
            for _ in range(20):
                if ids(rule):break
                assert call('slice',now=slot) is True
            assert ids(rule) and int(sql(f'SELECT COUNT(*) FROM broadcast_automation_members WHERE automation_id={rule}'))==1
            assert transition(rule,'pause') is True
            stage_id=call('stage',id=rule,revision=revision(rule))
            c=config('schedule',start=slot+60)
            assert call('save_draft',id=stage_id,config=c) is True
            f=call('preview',id=stage_id,config=c,now=slot+1)
            assert 'token' in f,f
            assert call('confirm',id=stage_id,config=c,token=f['token'],now=slot+1)==rule
            assert sql(f'SELECT mode FROM broadcast_automations WHERE id={rule}')=='schedule'
            assert int(sql(f'SELECT COUNT(*) FROM broadcast_automation_members WHERE automation_id={rule}'))==1
            if terminal=='finished':
                assert transition(rule,'resume') is True
                for _ in range(20):
                    if sql(f'SELECT state FROM broadcast_automations WHERE id={rule}')=='finished':break
                    assert call('slice',now=slot+60) is True
                assert sql(f'SELECT state FROM broadcast_automations WHERE id={rule}')=='finished'
            elif terminal in ('ended','archived'):
                assert transition(rule,'end') is True
                if terminal=='archived':assert transition(rule,'archive') is True
            assert sql(f'SELECT state FROM broadcast_automations WHERE id={rule}')==terminal
            return rule
        ended=switched(t+3100,'ended')
        finished=switched(t+3200,'finished')
        paused=switched(t+3300,'paused')
        recent_schedule=switched(t+3400,'archived')
        terminal_rules=[ended,finished]
        request=retention_begin()
        cutoff=int(request['cutoff'])
        # The UTC DATETIME terminal timestamps are intentionally on both
        # sides of the fixed boundary; the session time zone is not UTC.
        for rule in terminal_rules:
            sql(f"UPDATE broadcast_automations SET updated_at=TIMESTAMPADD(SECOND,{cutoff-1800},'1970-01-01 00:00:00') WHERE id={rule}")
            sql(f"UPDATE broadcast_automation_members SET last_admitted_at={cutoff-1801} WHERE automation_id={rule}")
        sql(f"UPDATE broadcast_automations SET updated_at=TIMESTAMPADD(SECOND,{cutoff+1800},'1970-01-01 00:00:00') WHERE id={recent_schedule}")
        sql(f"UPDATE broadcast_automations SET updated_at=TIMESTAMPADD(SECOND,{cutoff-1800},'1970-01-01 00:00:00') WHERE id={paused}")
        def other_members():
            return sql(f'SELECT * FROM broadcast_automation_members WHERE automation_id NOT IN ({ended},{finished}) ORDER BY automation_id,user_row_id')
        all_members=sql('SELECT * FROM broadcast_automation_members ORDER BY automation_id,user_row_id')
        before_other=other_members()
        tables=','.join(row for row in sql('SHOW TABLES').splitlines() if row not in ('broadcast_automation_members','storage_maintenance'))
        checks=sql('CHECKSUM TABLE '+tables)
        ready=drain_retention(request,'ready',tz='+05:30')
        assert int(ready['preview_eligible'])==2,ready
        assert sql('SELECT * FROM broadcast_automation_members ORDER BY automation_id,user_row_id')==all_members
        assert retention_control(ready,'confirm')['status']=='queued'
        done=drain_retention(ready,'done',tz='-05:30')
        assert int(done['processed_count'])==2,done
        assert sql(f'SELECT COUNT(*) FROM broadcast_automation_members WHERE automation_id IN ({ended},{finished})')=='0'
        assert other_members()==before_other and sql('CHECKSUM TABLE '+tables)==checks
        for rule in terminal_rules:
            assert 'error' in transition(rule,'resume')
            assert 'error' in call('stage',id=rule,revision=revision(rule))
        # A fresh request with reversed session offset also finds no eligible
        # residual: the archived rule just inside the cutoff remains intact.
        again=drain_retention(retention_begin(),'ready',tz='-05:30')
        assert int(again['preview_eligible'])==0,again
        assert retention_control(again,'cancel')['status']=='cancelled'
        assert other_members()==before_other
        retention_metrics.append(dict(kind='terminal_schedule_members',original_population=4,eligible_rows=2,
            retained_rows=2,protected_reasons=['paused_resumable','within_cutoff'],repeat_eligible=0,payload_bytes_measured=False))
        cases.append('terminal_schedule_after_condition_edit_utc_cutoff_and_full_preservation')





    cases.extend(verify_service_modes())
    cases.extend(verify_large_consumers())
    result=dict(status='PASS',complete=True,cases=len(cases),scenarios=cases,external_requests=0,retention_metrics=retention_metrics)
    if args.report:args.report.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False))
def verify_service_modes():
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
        def draft(group='all',purpose='marketing'):
            assert purpose in ('marketing','service')
            sql(f"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose) VALUES ('text','Fixture','fixture','fixture',0,'{group}','{purpose}')")
            j=int(sql('SELECT MAX(id) FROM send_list'))
            p=call('draft_preview',id=j,purpose=purpose)
            assert p is not None,p
            return j,p
        def config(mode='schedule',start=t,period=0,grace=60,cooldown=0):
            return dict(mode=mode,start_at=start,period_seconds=period,grace_seconds=grace,cooldown_seconds=cooldown)
        def ids(i):
            return [int(x) for x in sql(f'SELECT id FROM send_list WHERE automation_id={i} ORDER BY occurrence_at').splitlines()]
        def recipients(j):
            return sql(f'SELECT userid FROM broadcast_recipients WHERE broadcast_id={j} ORDER BY userid')
        def revision(i):return sql(f'SELECT revision FROM broadcast_automations WHERE id={i}')
        def transition(i,action,actor=9001):
            return call('state',id=i,action=action,revision=revision(i),actor=actor,now=t)
        # Both delivery purposes use the same rule engine; only marketing
        # consults the recipient's marketing preference. Preserve timing
        # when switching purpose and bind it to a new review.
        j,p=draft();c=config(start=t-600,period=120,grace=60)
        assert call('save_draft',id=j,config=c) is True
        sql(f'UPDATE send_list SET tracking_seconds=600,attribution_seconds=600 WHERE id={j}')
        m=call('preview',id=j,config=c,now=t-600)
        assert m['count']==1
        p=call('draft_preview',id=j,purpose='service')
        assert p['scheduled'] and p['count']==4 and p['tracking_seconds'] is None and p['attribution_seconds'] is None,p
        f=call('preview',id=j,config=c,now=t-600)
        assert f['count']==4 and f['token']!=m['token'],f
        assert 'error' in call('confirm',id=j,config=c,token=m['token'],now=t-600)
        service_rule=call('confirm',id=j,config=c,token=f['token'],now=t-600)
        assert isinstance(service_rule,int),service_rule
        assert call('slice',now=t-600) is True
        first=ids(service_rule)[0]
        assert recipients(first)=='1001\n1002\n9001\n9002'
        assert sql(f"SELECT CONCAT(delivery_purpose,':',tracking_seconds IS NULL,':',attribution_seconds IS NULL) FROM send_list WHERE id={first}")=='service:1:1'
        assert call('slice',now=t-480) is True
        assert len(ids(service_rule))==2
        assert transition(service_rule,'pause') is True
        re=call('review',id=service_rule,now=t-480)
        assert re['count']==4 and re['job']['delivery_purpose']=='service',re
        assert call('reapprove',id=service_rule,token=re['token'],now=t-480) is True
        assert transition(service_rule,'pause') is True
        staged=call('stage',id=service_rule,revision=revision(service_rule))
        assert isinstance(staged,int),staged
        assert call('read',id=staged)['delivery_purpose']=='service'
        p=call('draft_preview',id=staged,purpose='marketing')
        assert p['scheduled'] and p['count']==1
        review=call('preview',id=staged,config=c,now=t-480)
        assert call('confirm',id=staged,config=c,token=review['token'],now=t-480)==service_rule
        assert sql(f"SELECT delivery_purpose FROM send_list WHERE id={first}")=='service'
        assert sql(f"SELECT s.delivery_purpose FROM send_list s JOIN broadcast_automations a ON a.template_job_id=s.id WHERE a.id={service_rule}")=='marketing'
        j,p=draft(purpose='service');c=config(start=t-360)
        f=call('preview',id=j,config=c,now=t-360)
        rule=call('confirm',id=j,config=c,token=f['token'],now=t-360)
        assert isinstance(rule,int),rule
        assert call('slice',now=t-360) is True and recipients(ids(rule)[0])=='1001\n1002\n9001\n9002'
        j,p=draft(purpose='service');c=config('condition',start=t-240,grace=0)
        f=call('preview',id=j,config=c,now=t-240)
        rule=call('confirm',id=j,config=c,token=f['token'],now=t-240)
        assert isinstance(rule,int),rule
        assert call('slice',now=t-240) is True and recipients(ids(rule)[0])=='1001\n1002\n9001\n9002'
        sql("UPDATE users SET marketing_consent=1,marketing_revision=marketing_revision+1,marketing_changed_at=UTC_TIMESTAMP(6) WHERE userid=1002")
        assert call('slice',now=t-180) is True and len(ids(rule))==1
        sql("UPDATE users SET marketing_consent=0,marketing_revision=marketing_revision+1,marketing_changed_at=UTC_TIMESTAMP(6) WHERE userid=1002")
        assert call('slice',now=t-120) is True and len(ids(rule))==1
        assert transition(rule,'pause') is True
        assert transition(rule,'end') is True
        protected='broadcast_automations,send_list,broadcast_recipients,broadcast_ad_entries,broadcast_ad_attributions,users,pays,wallet_entries'
        before=sql('CHECKSUM TABLE '+protected)
        cutoff=int(sql('SELECT UNIX_TIMESTAMP(UTC_TIMESTAMP())'))+86400
        preview=call('terminal_members',id=rule,now=cutoff,preview=True)
        assert preview['eligible']==4 and preview['removed']==0,preview
        removed=call('terminal_members',id=rule,now=cutoff,preview=False)
        assert removed['removed']==4 and removed['done'],removed
        assert sql('CHECKSUM TABLE '+protected)==before
        return ['service_once_recurring_condition_preference_independence_purpose_switch_and_review',
                'service_terminal_checkpoint_retention_preserves_admitted_and_financial_history']


def verify_large_consumers():
    """Real admission, no transport. All users, groups and jobs are synthetic."""
    cases=[]
    with owned.owned_database(databases=(DB,)) as (w,env):
        sql=lambda q: owned.sql_command(w,env,q,DB).strip()
        driver=w/'large-automation.php';driver.write_text(DRIVER)
        def call(op,**kw):
            p=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**kw))],
                env=env,text=True,capture_output=True,timeout=90)
            assert p.returncode==0,(op,p.stdout[-1500:],p.stderr[-2500:])
            return json.loads(p.stdout)
        def sql_input(q):
            p=subprocess.run(['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--batch',DB],
                input=q,env=env,text=True,capture_output=True,timeout=45)
            assert p.returncode==0,p.stderr[-2000:]
        t=1790000000
        sql("""UPDATE users SET step='none',marketing_consent=0,marketing_revision=1,marketing_changed_at=UTC_TIMESTAMP(6);
            UPDATE users SET marketing_consent=1 WHERE userid=1001;
            INSERT INTO users(userid,name,username,refcode,date,step,marketing_consent,marketing_revision,marketing_changed_at) VALUES
            (1002,'Second','fixture','0','1700000000','none',1,1,UTC_TIMESTAMP(6)),
            (1003,'Blocked','fixture','0','1700000000','banned',0,1,UTC_TIMESTAMP(6)),
            (1004,'Opted out','fixture','0','1700000000','none',0,1,UTC_TIMESTAMP(6)),
            (1005,'Outside','fixture','0','1700000000','none',1,1,UTC_TIMESTAMP(6)),
            (1006,'Unknown','fixture','0','invalid','none',1,1,UTC_TIMESTAMP(6))""")
        bulk=list(range(300000,304100))
        sql_input("INSERT INTO users(userid,name,username,refcode,date,marketing_consent,marketing_revision,marketing_changed_at) VALUES "+
            ','.join(f"({uid},'Page fixture','fixture','0','1700000000',1,1,UTC_TIMESTAMP(6))" for uid in bulk)+";")
        a=[1001,1002,1003,1004]+bulk+list(range(400000,428896))
        b=[1001,1002,1006]+list(range(500000,532997))
        assert len(a)==len(b)==33000
        definition={'kind':'all','conditions':[{'kind':'any','conditions':[{'kind':'users','ids':a},{'kind':'users','ids':b}]},
            {'kind':'registered','operator':'at_least','days':1}]}
        def group(title,d):
            sql_input(f"INSERT INTO customer_segments(title,definition,revision) VALUES ('{title}','{json.dumps(d,separators=(',',':'))}',REPEAT('a',32));")
            return int(sql('SELECT MAX(id) FROM customer_segments'))
        g=group('Oversized shared group',definition)
        def draft(g,purpose='marketing'):
            sql(f"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose) VALUES ('text','Large fixture','fixture','fixture',0,'seg_{g}','{purpose}')")
            j=int(sql('SELECT MAX(id) FROM send_list'))
            p=call('draft_preview',id=j,purpose=purpose)
            assert p is not None,'large preview unavailable'
            return j,p
        def recipients(j):
            raw=sql(f'SELECT userid FROM broadcast_recipients WHERE broadcast_id={j} ORDER BY userid')
            return list(map(int,raw.splitlines())) if raw else []
        def occurrences(i):
            raw=sql(f'SELECT id FROM send_list WHERE automation_id={i} ORDER BY occurrence_at')
            return list(map(int,raw.splitlines())) if raw else []
        def member(i,uid):
            return sql(f"SELECT CONCAT(eligible,':',sent_in_episode,':',COALESCE(last_admitted_at,'null')) FROM broadcast_automation_members WHERE automation_id={i} AND userid={uid}")
        def set_consent(uid,on):
            sql(f"UPDATE users SET marketing_consent={int(on)},marketing_reenabled_by=NULL,marketing_revision=marketing_revision+1,marketing_changed_at=UTC_TIMESTAMP(6) WHERE userid={uid}")
        def config(start,cooldown):
            return dict(mode='condition',start_at=start,period_seconds=0,grace_seconds=0,cooldown_seconds=cooldown)
        def add(g,c,expected):
            j,p=draft(g)
            assert p['count']==expected
            f=call('preview',id=j,config=c,now=c['start_at'])
            assert f['count']==expected
            i=call('confirm',id=j,config=c,token=f['token'],now=c['start_at'])
            assert isinstance(i,int),i
            return i,j
        def transition(i,action,now):
            return call('state',id=i,action=action,revision=sql(f'SELECT revision FROM broadcast_automations WHERE id={i}'),now=now)
        j,p=draft(g)
        assert p['count']==4102 and call('draft_preview',id=j,actor=1005) is None
        assert call('immediate',id=j,token=p['token'],actor=1005)=='denied'
        sql(f"UPDATE customer_segments SET revision=REPEAT('b',32) WHERE id={g}")
        assert call('immediate',id=j,token=p['token'])=='stale'
        assert recipients(j)==[]
        p=call('draft_preview',id=j)
        # Fail on the second physical page; the FIRST page must roll back.
        sql_input("""DELIMITER //
CREATE TRIGGER fixture_large_freeze_failure BEFORE INSERT ON broadcast_recipients FOR EACH ROW
BEGIN IF NEW.userid=304099 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture second page'; END IF; END//
DELIMITER ;
""")
        try:
            assert call('immediate',id=j,token=p['token'])=='denied'
            assert recipients(j)==[] and sql(f'SELECT state FROM send_list WHERE id={j}')=='0'
        finally:sql('DROP TRIGGER fixture_large_freeze_failure')
        assert call('immediate',id=j,token=p['token'])=='confirmed'
        assert recipients(j)==[1001,1002]+bulk
        assert call('immediate',id=j,token=p['token'])=='state'
        service,sp=draft(g,'service')
        assert sp['count']==4103
        assert call('immediate',id=service,token=sp['token'])=='confirmed'
        assert recipients(service)==[1001,1002,1004]+bulk
        cases.append('oversized_broadcast_preview_exact_frozen_rows_purpose_revision_and_rollback')

        # Restore uses the same group, physical IDs and exact revision-bound
        # token. Blocked and unknown customers must never be included.
        m=call('marketing_group_preview',id=g)
        assert (m['enabled'],m['disabled'],m['excluded'])==(4102,1,1),m
        assert call('marketing_group_restore',id=g,actor=1005,token=m['token'])['status']=='denied'
        set_consent(1004,False)
        assert call('marketing_group_restore',id=g,token=m['token'])['status']=='stale'
        m=call('marketing_group_preview',id=g)
        assert call('marketing_group_restore',id=g,token=m['token'])=={'status':'restored','count':1}
        assert sql("SELECT CONCAT(marketing_consent,':',marketing_reenabled_by) FROM users WHERE userid=1004")=='0:9001'
        assert sql("SELECT marketing_reenabled_by IS NULL FROM users WHERE userid=1003")=='1'
        set_consent(1004,False)
        cases.append('oversized_marketing_group_exact_revision_and_recipient_policy')

        sql("UPDATE users SET marketing_consent=0,marketing_revision=marketing_revision+1,marketing_changed_at=UTC_TIMESTAMP(6) WHERE userid BETWEEN 300000 AND 304099")
        i,template=add(g,config(t,0),2)
        sql_input("""DELIMITER //
CREATE TRIGGER fixture_large_occurrence_failure BEFORE INSERT ON broadcast_recipients FOR EACH ROW
BEGIN IF NEW.userid=1002 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture occurrence rollback'; END IF; END//
DELIMITER ;
""")
        try:
            assert 'error' in call('slice',now=t)
            assert occurrences(i)==[] and member(i,1001)=='' and sql(f'SELECT next_due FROM broadcast_automations WHERE id={i}')==str(t)
        finally:sql('DROP TRIGGER fixture_large_occurrence_failure')
        assert call('slice',now=t) is True
        first=occurrences(i)[0];assert recipients(first)==[1001,1002]
        assert member(i,1001)==f'1:1:{t}'
        sql(f"UPDATE users SET date='invalid' WHERE userid=1001; UPDATE users SET date='{t}' WHERE userid=1002")
        assert call('slice',now=t+60) is True and occurrences(i)==[first]
        assert member(i,1001)==f'1:1:{t}' and member(i,1002)==''
        sql("UPDATE users SET date='1700000000' WHERE userid IN (1001,1002)")
        assert call('slice',now=t+120) is True
        assert len(occurrences(i))==2 and recipients(occurrences(i)[1])==[1002]
        sql("UPDATE users SET date='1700000000' WHERE userid=1006")
        assert call('slice',now=t+180) is True
        assert len(occurrences(i))==3 and recipients(occurrences(i)[2])==[1006]
        assert transition(i,'pause',t+180) is True
        review=call('review',id=i,now=t+180)
        assert review['count']==3
        sql(f"UPDATE customer_segments SET revision=REPEAT('c',32) WHERE id={g}")
        assert 'error' in call('reapprove',id=i,token=review['token'],now=t+180)
        review=call('review',id=i,now=t+180)
        assert review['count']==3 and call('reapprove',id=i,token=review['token'],now=t+180) is True
        assert transition(i,'pause',t+180) is True
        assert recipients(first)==[1001,1002] and recipients(j)==[1001,1002]+bulk and recipients(service)==[1001,1002,1004]+bulk
        cases.append('oversized_automation_observe_true_false_unknown_review_and_atomic_occurrence')

        # Exactly 65,534 predicate parameters fit observation with one
        # extra parameter, but not the occurrence JOIN/cooldown or freeze.
        edge=group('Overhead fixture',{'kind':'users','ids':[1001]+list(range(600000,665533))})
        k,_=add(edge,config(t+300,180),1)
        assert call('slice',now=t+300) is True
        assert len(occurrences(k))==1 and recipients(occurrences(k)[0])==[1001]
        set_consent(1001,False)
        assert call('slice',now=t+360) is True and len(occurrences(k))==1
        assert member(k,1001)==f'0:0:{t+300}'
        set_consent(1001,True)
        assert call('slice',now=t+420) is True and len(occurrences(k))==1
        assert member(k,1001)==f'1:0:{t+300}'
        assert call('slice',now=t+480) is True and len(occurrences(k))==2
        assert recipients(occurrences(k)[1])==[1001] and member(k,1001)==f'1:1:{t+480}'
        cases.append('oversized_automation_consumer_parameter_overhead_and_cooldown')
    return cases


if __name__=='__main__':main()
