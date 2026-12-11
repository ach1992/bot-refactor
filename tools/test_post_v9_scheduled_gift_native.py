#!/usr/bin/env python3
"""Real scheduled Gift Worker, native PasarGuard loopback, disposable MariaDB."""
from __future__ import annotations
import argparse
import copy
import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import notification_fixture
import provider_storage_fixture as storage
import database_fixture as owned
import direct_gift_fixture as direct
import existing_subscription_fixture as multi
import test_post_v9_pasarguard_client as pg
import scheduled_gift_fixture as worker

ROOT=Path(__file__).resolve().parents[1]
CONFIG=r'''<?php
define('ACHBOT_PG_TEST_LOOPBACK',true);
$connection=new mysqli('localhost','root','',getenv('ACHBOT_DIRECT_DB'),0,getenv('ACHBOT_DIRECT_SOCKET'));
$connection->set_charset('utf8mb4');
$admin=9001;
$telegramWebhookSecret='fixture-direct-gift-token-NotReal_2026';
$botState=['rewardChannel'=>'@fixturechannel'];
require_once __DIR__.'/messages/loader.php';
require_once __DIR__.'/notifications-under-test.php';
require_once __DIR__.'/src/Purchase/Core.php';
require_once __DIR__.'/src/Presentation/Text.php';
function sendMessage($text,$keys=null,$mode=null,$recipient=null) {
    file_put_contents(getenv('ACHBOT_DIRECT_LOG'),json_encode(['recipient'=>(string)$recipient,'text'=>$text,
        'context'=>$GLOBALS['achbotTelegramDiagnosticContext']??null],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE)."\n",FILE_APPEND);
    if (getenv('ACHBOT_GIFT_INTERRUPT')==='1' && (string)$recipient==='1001' &&
        isset($GLOBALS['achbotTelegramDiagnosticContext']['followup_id'])) exit(0);
    return isset($GLOBALS['achbotTelegramDiagnosticContext']['followup_id'])?fixtureMessageAck($recipient):(object)['ok'=>true];
}
function bot($method,$args=[]) {return (object)['ok'=>true];}
'''
ENQUEUE=r'''<?php
require __DIR__.'/config.php';
require_once __DIR__.'/src/Subscription/GiftBatch.php';
$actor=9002;$step='giftServerVolume2_2';
$update=(object)['update_id'=>(int)$argv[1],'message'=>(object)[
    'from'=>(object)['id'=>$actor,'is_bot'=>false],
    'chat'=>(object)['id'=>$actor,'type'=>'private'],'message_id'=>91,'text'=>'1024']];
$source=achbotGiftTelegramSource($update,$actor,$actor,91,'1024');
echo json_encode(achbotGiftNewBatch($connection,2,1024,2,$source,9001,$step),JSON_THROW_ON_ERROR);
'''
DAY=r'''<?php
require __DIR__.'/config.php';
$userInfo=['step'=>'giftServerDay2','isAdmin'=>true];
$from_id=9002;$text=$argv[1];
function setUser($step){echo json_encode(['step'=>$step]);return true;}
require __DIR__.'/day-route.php';
'''

from operational_report_fixture import with_message_ack
CONFIG=with_message_ack(CONFIG)

def run(work,env,stage,script,*args,interrupt=False):
    result=subprocess.run(['php','-d','display_errors=0',str(stage/script),*map(str,args)],
        cwd=stage,env={**env,'ACHBOT_DIRECT_DB':direct.DB,
        'ACHBOT_DIRECT_SOCKET':str(work/'mysql.sock'),'ACHBOT_DIRECT_LOG':str(stage/'worker.jsonl'),
        'http_proxy':'','https_proxy':'','all_proxy':'','no_proxy':'127.0.0.1,localhost',
        'ACHBOT_GIFT_INTERRUPT':'1' if interrupt else '0'},
        capture_output=True,text=True,timeout=90)
    assert result.returncode==0,(script,result.stdout[-1000:],result.stderr[-1800:])
    assert 'fixture-private-key' not in result.stderr and direct.SECRET not in result.stderr
    return result.stdout

def roster_cases(work,env,stage,checks):
    # Native membership is the ordered, deduplicated local account references
    # verified against actual per-account HTTP responses, not a vendor list stub.
    q=lambda sql:direct.q(work,env,sql)
    created='2026-10-26T05:00:00.123456Z'
    with multi.existing_panel() as (server,url):
        q("INSERT INTO users(userid,name,username,refcode,wallet,date) VALUES(1002,'Second','fixture-second','0',0,'1700000000')")
        money=q('SELECT userid,wallet FROM users ORDER BY id; SELECT * FROM pays ORDER BY id; SELECT * FROM wallet_entries ORDER BY id')
        update=800
        def write_ids():
            return [int(path.rsplit('/',1)[1]) for verb,path,*_ in server.trace if verb=='PUT']
        def member(order,effect,remote,name,owner=1002,status='active'):
            marker='achbot:v1:'+format(effect+100,'032x')
            user=copy.deepcopy(pg.USER)
            user.update(id=remote,username=name,note=marker,expire=direct.OLD_EXPIRY,status=status)
            server.users[remote]=user
            entitlement=dict(data_limit=2147483648,expire=direct.OLD_EXPIRY,group_ids=[2,5],status=status)
            sql=''
            if order!=91:
                sql=("INSERT INTO orders_list(id,userid,token,transid,fileid,server_id,remark,uuid,expire_date,link,amount,status,date,notif) "
                    f"SELECT {order},{owner},'fixture-{order}','fixture',7,2,{storage.text(name)},'fixture-{order}',expire_date,link,100,1,date,1 FROM orders_list WHERE id=91;")
            return sql+storage.identity(effect,order,1,url,remote,created,name,marker,entitlement)
        def reset(second=True,second_status='active'):
            q("DELETE FROM payment_followup_attempts; DELETE FROM payment_followup_intents WHERE body_source_intent_id IS NOT NULL; DELETE FROM payment_followup_intents; "
              "DELETE FROM gift_list; DELETE FROM setting WHERE type LIKE 'ACHBOT_GIFT_%' OR type LIKE 'ACHBOT_SERVICE_ORIGIN:%'; "
              "DELETE FROM orders_list WHERE id<>91; UPDATE orders_list SET provider_effect_id=NULL,provider_remote_user_id=NULL,provider_remote_created_at=NULL,notif=1,status=1 WHERE id=91; "
              "DELETE FROM service_effects;")
            q(storage.connection(2,1,url))
            server.users.clear();server.trace.clear();server.violations.clear();server.on_read=None
            q(member(91,1,17,'fixture-user',1001))
            if second:q(member(92,2,18,'bob',status=second_status))
        def enqueue():
            nonlocal update
            update+=1
            q("UPDATE users SET step='giftServerVolume2_2' WHERE userid=9002")
            job=json.loads(run(work,env,stage,'enqueue.php',update))
            assert job['created'],job
            return job['id']
        def tick(interrupt=False):
            run(work,env,stage,'worker.php',interrupt=interrupt)
            assert not server.violations,server.violations
        def meta(gift):
            raw=q(f"SELECT value FROM setting WHERE type='ACHBOT_GIFT_ROSTER_{gift}'")
            return json.loads(raw) if raw else None
        def offset(gift):
            raw=q(f'SELECT `offset` FROM gift_list WHERE id={gift}')
            return int(raw) if raw else None
        def hold(gift,expected_offset,reason,name=None):
            assert offset(gift)==expected_offset,(offset(gift),expected_offset)
            raw=q(f"SELECT value FROM setting WHERE type='ACHBOT_GIFT_HOLD_{gift}'")
            detail=json.loads(raw)
            assert detail['reason']==reason and detail['recipient_index']==-expected_offset-1,detail
            if name is not None:assert detail['username']==name,detail
            return detail
        def first(gift):
            tick(interrupt=True)
            manifest=meta(gift)
            assert write_ids()==[17] and offset(gift)==1 and manifest['count']==2 and manifest['cursor']==1,(write_ids(),offset(gift),manifest)
            assert server.users[17]['data_limit']==3221225472 and server.users[18]['data_limit']==2147483648
        def reorder():
            # Earlier local alias makes Bob first in the actual Native list,
            # retaining the same physical account and original owner.
            q("INSERT INTO orders_list(id,userid,token,transid,fileid,server_id,remark,uuid,expire_date,link,amount,status,date,notif,"
              "provider_effect_id,provider_remote_user_id,provider_remote_created_at) "
              "SELECT 90,userid,'alias-token','alias',0,2,remark,'alias-uuid',expire_date,link,0,1,date,notif,"
              "provider_effect_id,provider_remote_user_id,provider_remote_created_at FROM orders_list WHERE id=92")
            origin=dict(version=1,kind='external_import',order_id=90,owner_userid=1002,actor_userid=9002,
                provider='pasarguard',server_id=2,remark='bob',proof_sha256='c'*64,
                native_identity=dict(remote_user_id=18,remote_created_at=created,remote_username='bob'),
                capacity_reserved=False,provider_account_id=2)
            q("INSERT INTO setting(type,value) VALUES('ACHBOT_SERVICE_ORIGIN:90',"+storage.text(json.dumps(origin,separators=(',',':')))+")")
        def reads():
            return [int(path.rsplit('/',1)[1]) for verb,path,*_ in server.trace if verb=='GET' and path.startswith('/api/user/by-id/') and path.rsplit('/',1)[1].isdigit()]
        def complete(gift,expected):
            tick()
            assert write_ids()==expected and offset(gift) is None and meta(gift) is None
            assert q(f"SELECT COUNT(*) FROM setting WHERE type='ACHBOT_GIFT_ROSTER_PART_{gift}' OR type='ACHBOT_GIFT_HOLD_{gift}'")=='0'
        def passed(name):
            assert q('SELECT userid,wallet FROM users ORDER BY id; SELECT * FROM pays ORDER BY id; SELECT * FROM wallet_entries ORDER BY id')==money
            checks.append(name)

        reset();gift=enqueue();first(gift)
        passed('r1a_interrupt_after_first_commit_durable_username_cursor')
        q(member(89,3,19,'carol'));server.trace.clear();tick()
        assert reads()[:3]==[19,17,18],reads()[:3]
        assert write_ids()==[18] and offset(gift)==2 and meta(gift)['cursor']==2
        assert server.users[17]['data_limit']==3221225472 and server.users[18]['data_limit']==3221225472
        assert q('SELECT expire_date,notif FROM orders_list WHERE id=92')==f'{direct.OLD_EXPIRY}\t0'
        passed('r1a_insert_prepend_only_original_pending_username_edited')
        assert server.users[19]['data_limit']==2147483648
        passed('r1a_late_added_user_explicitly_excluded')
        reorder();server.trace.clear();complete(gift,[])
        assert reads()[:3]==[19,18,17],reads()[:3]
        passed('r1a_reordered_final_cleanup_no_replay_and_no_orphans')

        reset();gift=enqueue();first(gift);reorder();server.trace.clear();tick()
        assert reads()[:2]==[18,17] and write_ids()==[18] and offset(gift)==2 and meta(gift)['cursor']==2
        assert server.users[17]['data_limit']==3221225472 and server.users[18]['data_limit']==3221225472
        passed('r1a_reorder_without_insertion_exactly_once_per_username')

        reset();gift=enqueue();first(gift)
        q('UPDATE orders_list SET status=0 WHERE id=92');q(member(89,3,19,'carol'));server.trace.clear();tick()
        assert not write_ids() and meta(gift)['cursor']==1
        detail=hold(gift,-2,'snapshot_recipient_missing','bob')
        passed('r1a_deleted_pending_member_holds_without_substitution')
        q('UPDATE orders_list SET status=1 WHERE id=92');tick()
        assert not write_ids() and hold(gift,-2,'snapshot_recipient_missing','bob')==detail
        passed('r1a_deleted_member_return_requires_operator_reconciliation')

        reset();gift=enqueue();first(gift);q(f'UPDATE gift_list SET `offset`=0 WHERE id={gift}')
        server.trace.clear();tick()
        assert not write_ids() and meta(gift)['cursor']==1
        hold(gift,-1,'roster_snapshot_requires_reconciliation')
        passed('r1a_legacy_cursor_reset_detected_by_independent_roster_progress')

        reset();gift=enqueue();q(f'UPDATE gift_list SET `offset`=1 WHERE id={gift}');tick()
        assert not write_ids() and meta(gift) is None
        hold(gift,-2,'roster_snapshot_requires_reconciliation')
        passed('r1a_legacy_inflight_without_snapshot_fails_closed')

        reset();gift=enqueue();server.users[18]['username']='fixture-user';tick()
        assert not write_ids() and meta(gift) is None
        hold(gift,-1,'provider_membership_ambiguous')
        passed('r1a_ambiguous_provider_usernames_never_edited')

        reset();gift=enqueue();first(gift);damaged=meta(gift);damaged['chunks'][0]['hash']='0'*64
        q(f"UPDATE setting SET value={storage.text(json.dumps(damaged,separators=(',',':')))} WHERE type='ACHBOT_GIFT_ROSTER_{gift}'")
        server.trace.clear();tick()
        assert not write_ids();hold(gift,-2,'roster_snapshot_requires_reconciliation')
        passed('r1a_corrupt_roster_chunk_digest_no_external_replay')

        reset(second=False)
        names=['u'+str(i).zfill(6)+'x'*70 for i in range(650)]
        # Bounded SQL batches avoid the OS per-argument size limit.
        for start in range(0,len(names),25):
            q(''.join(member(1000+i,1000+i,1000+i,names[i],status='disabled')
                      for i in range(start,min(start+25,len(names)))))
        gift=enqueue();tick(interrupt=True);manifest=meta(gift)
        assert write_ids()==[17] and offset(gift)==1 and manifest['cursor']==1 and manifest['count']==651 and len(manifest['chunks'])>=2
        assert q(f"SELECT COUNT(*) FROM setting WHERE type='ACHBOT_GIFT_ROSTER_PART_{gift}'")==str(len(manifest['chunks']))
        frozen=[]
        for chunk in manifest['chunks']:
            raw=q(f"SELECT value FROM setting WHERE id={chunk['id']} AND type='ACHBOT_GIFT_ROSTER_PART_{gift}'")
            values=json.loads(raw)
            assert len(raw.encode())<=32000 and hashlib.sha256(raw.encode()).hexdigest()==chunk['hash'] and len(values)==chunk['count']
            frozen.extend(values)
        assert frozen==['fixture-user']+names
        passed('r1a_large_roster_bounded_chunks_preserve_all_original_members')

        reset(second_status='disabled');gift=enqueue()
        entered=threading.Event();release=threading.Event()
        def pause_first_read():
            entered.set()
            if not release.wait(15):raise RuntimeError('owned_parallel_roster_timeout')
        server.on_read=pause_first_read
        with ThreadPoolExecutor(max_workers=2) as pool:
            first_worker=pool.submit(tick)
            try:
                assert entered.wait(12),'first worker never reached HTTP roster'
                second_worker=pool.submit(tick)
                deadline=time.monotonic()+12
                while reads().count(17)<2 and time.monotonic()<deadline:time.sleep(.02)
                assert reads().count(17)>=2,'second worker never reached overlapping HTTP roster'
            finally:release.set()
            first_worker.result();second_worker.result()
        assert write_ids()==[17] and offset(gift)==2 and meta(gift)['cursor']==2
        assert server.users[17]['data_limit']==3221225472 and server.users[18]['data_limit']==2147483648
        passed('r1a_parallel_cron_workers_one_remote_increment')
        complete(gift,[17])
        passed('r1a_parallel_completion_lifecycle_consistent')


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--run-disposable',action='store_true',required=True)
    p.add_argument('--report',type=Path)
    args=p.parse_args()
    checks=[]
    with owned.owned_database(databases=(direct.DB,)) as (work,env),pg.panel() as (server,url):
        stage=direct.setup(work,env)
        direct.reset(work,env)
        q=lambda sql:direct.q(work,env,sql)
        q(storage.connection(2,1,url))
        server.user=copy.deepcopy(pg.USER);server.user.update(username='fixture-user',expire=direct.OLD_EXPIRY)
        q(storage.identity(1,91,1,url,17,'2026-10-26T05:00:00.123456Z','fixture-user',pg.MARKER,
            dict(data_limit=2147483648,expire=direct.OLD_EXPIRY,group_ids=[2,5],status='active')))
        (stage/'settings').mkdir()
        shutil.copyfile(ROOT/'settings/gift2all.php',stage/'settings/gift2all.php')
        notification_fixture.stage_router(stage)
        supports=subprocess.check_output(['php','-r',
            "require $argv[1]; echo achbotExtractFunction($argv[2], 'achbotSupportsPanel');",
            str(ROOT/'tools/source_scan.php'),str(ROOT/'config.php')],cwd=ROOT,text=True)
        (stage/'config.php').write_text(CONFIG+'\n'+supports+'\n')
        (stage/'enqueue.php').write_text(ENQUEUE)
        (stage/'worker.php').write_text(worker.RUNNER)
        bot=(ROOT/'bot.php').read_text()
        start=bot.index("if(preg_match('/^giftServerDay")
        end=bot.index("if(preg_match('/^giftServerVolume",start)
        (stage/'day-route.php').write_text('<?php\n'+bot[start:end])
        (stage/'day.php').write_text(DAY)
        for invalid in ('1.5','-1','999999999999','no'):
            assert not run(work,env,stage,'day.php',invalid),invalid
        for accepted in ('2.0','۲.۰','٢.٠'):
            assert json.loads(run(work,env,stage,'day.php',accepted))['step']=='giftServerVolume2_2',accepted
        checks.append('actual_day_route_rejects_fraction_and_overflow_canonicalizes_whole_units')
        q("UPDATE users SET step='giftServerVolume2_2' WHERE userid=9002")
        money=q('SELECT userid,wallet FROM users ORDER BY id; SELECT * FROM pays ORDER BY id')
        enqueued=json.loads(run(work,env,stage,'enqueue.php',701))
        assert enqueued['created'],enqueued
        run(work,env,stage,'worker.php')
        assert server.write_count==1,(server.trace,q('SELECT * FROM gift_list'))
        remote=server.user
        expiry=remote['expire']
        if isinstance(expiry,str):expiry=int(datetime.fromisoformat(expiry.replace('Z','+00:00')).timestamp())
        assert expiry==direct.OLD_EXPIRY+2*86400 and remote['data_limit']==3221225472,remote
        run(work,env,stage,'worker.php')
        assert server.write_count==1 and q('SELECT COUNT(*) FROM gift_list')=='0'
        ref='batch:'+str(enqueued['id'])+':0'
        rows=q("SELECT role,recipient,state FROM payment_followup_intents WHERE operational_ref='"+ref+"' ORDER BY role,recipient")
        assert '9001\tacknowledged' in rows and '9002\tacknowledged' in rows and '@fixturechannel\tacknowledged' in rows,rows
        events=[json.loads(line) for line in (stage/'worker.jsonl').read_text().splitlines()]
        assert any(e['recipient']=='1001' for e in events),events
        assert q('SELECT userid,wallet FROM users ORDER BY id; SELECT * FROM pays ORDER BY id')==money
        checks.append('actual_scheduled_worker_native_write_and_original_customer_owner_actor_channel')
        run(work,env,stage,'worker.php')
        assert not json.loads(run(work,env,stage,'enqueue.php',701))['created']
        assert server.write_count==1 and q('SELECT COUNT(*) FROM gift_list')=='0'
        checks.append('completed_worker_and_source_replay_never_repeat_native_write')
        q("UPDATE users SET step='giftServerVolume2_2' WHERE userid=9002")
        held=json.loads(run(work,env,stage,'enqueue.php',702))
        assert held['created']
        server.mode='write_lost'
        run(work,env,stage,'worker.php')
        count=server.write_count
        assert count==2,(server.trace,q('SELECT * FROM gift_list'))
        assert int(q('SELECT `offset` FROM gift_list WHERE id='+str(held['id'])))<0
        run(work,env,stage,'worker.php')
        assert server.write_count==count
        assert q('SELECT COUNT(*) FROM payment_followup_intents WHERE operational_ref LIKE \'batch:'+str(held['id'])+':%\'')=='0'
        assert q('SELECT userid,wallet FROM users ORDER BY id; SELECT * FROM pays ORDER BY id')==money
        checks.append('uncertain_worker_write_keeps_hold_and_never_replays_or_reports_success')
        roster_cases(work,env,stage,checks)
    report={'complete':True,'status':'PASS','cases':len(checks),'scenarios':checks,
        'actual_worker':True,'actual_native_adapter':True,'real_provider_requests':0,'production_operations':0}
    if args.report:args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))

if __name__=='__main__':main()
