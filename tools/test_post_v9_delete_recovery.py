#!/usr/bin/env python3
"""Original account DELETE retry via user/staff Telegram callbacks (source-real).

Only isolated MariaDB/socket, local HTTP panel, synthetic Telegram. Never live.
"""
from __future__ import annotations
import argparse
import contextlib
import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from catalog_fixture import message as catalog_message

import provider_storage_fixture as storage
import operational_report_fixture as reports
import native_identity_fixture as api
import test_post_v9_pasarguard_client as native

ROOT = Path(__file__).resolve().parents[1]
CREATED = '2026-10-26T05:00:00.123456Z'

@contextlib.contextmanager
def current_delete_sandbox():
    # This test exercises the current physical-service deletion guard, which
    # uses mandatory indexed locking reads and the current service ownership
    # journal. Install these only in the disposable database.
    with api.sandbox() as fixture:
        sql=fixture[0]
        assert 'idx_pays_order_ref_v1' in sql('SHOW INDEX FROM pays')
        assert 'idx_pays_type_ref_v1' in sql('SHOW INDEX FROM pays')
        yield fixture


PHP = r'''<?php
error_reporting(E_ALL & ~E_DEPRECATED);
set_error_handler(static function($level,$message) {throw new ErrorException($message,0,$level);});
define('ACHBOT_PG_TEST_LOOPBACK',true);
$_SERVER['SCRIPT_FILENAME']=__FILE__;
$root=$argv[1];
$case=json_decode($argv[4],true,64,JSON_THROW_ON_ERROR);
$connection=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$connection->set_charset('utf8mb4');
$from_id=(int)($case['actor']??1001);$admin=9001;$telegramWebhookSecret='FixtureDeleteReportSecret2026';$userInfo=[];
$user=$connection->prepare('SELECT * FROM users WHERE userid=?');
$user->bind_param('i',$from_id);$user->execute();
$userInfo=$user->get_result()->fetch_assoc()??['isAdmin'=>0];$user->close();
$data=$case['callback'];$match=[];$first_name='Fixture';$username='fixture';
$message_id=5;$update=(object)['callback_query'=>(object)[
 'from'=>(object)['first_name'=>'Fixture','username'=>'fixture']]];
$buttonValues=['back_to_main'=>'Back'];
$GLOBALS['events']=[];
function achbotSupportsPanel($type){return in_array($type,['pasarguard','marzban'],true);}
function jdate(...$args){return 'fixture-date';}
function alert(...$args){$GLOBALS['events'][]=['type'=>'alert','text'=>$args[0]];return (object)['ok'=>true];}
function editText(...$args){$GLOBALS['events'][]=['type'=>'edit','text'=>$args[1],'keyboard'=>$args[2]??null,'parse_mode'=>$args[3]??null];return (object)['ok'=>true];}
function achbotNotifyAdmins(...$args){$GLOBALS['events'][]=['type'=>'staff_notice','data'=>$args[1],'options'=>$args[2]??[]];return [['response'=>(object)['ok'=>true]]];}
function sendToAllAdmins(...$args){$GLOBALS['events'][]=['type'=>'staff_notice'];return (object)['ok'=>true];}
function sendMessage(...$args){
    $ctx=$GLOBALS['achbotTelegramDiagnosticContext']??[];
    if (isset($ctx['operational_ref'])) {
        $r=achbotProviderRow($GLOBALS['connection'],'SELECT * FROM payment_followup_intents WHERE id=?','i',[$ctx['followup_id']]);
        $event=null;
        $packet=achbotFollowupDecodePacket($GLOBALS['connection'],null,$r,$r['pay_fingerprint'],$event);
        if (!$packet || $r['state']!=='dispatching') throw new RuntimeException('fixture_uncommitted_report');
        $GLOBALS['events'][]=['type'=>'staff_notice','data'=>['text'=>$args[0],'parse_mode'=>$args[2]],
            'options'=>['report_ref'=>$event['reference'],'report_actor'=>$event['actor']]];
    } else $GLOBALS['events'][]=['type'=>'message','recipient'=>$args[3]??null];
    return isset($ctx['followup_id'])?fixtureMessageAck($args[3]):(object)['ok'=>true];
}
register_shutdown_function(static function() {
 echo json_encode(['events'=>$GLOBALS['events']],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
});
try {
    if ($data==='fixture-scheduled') {
        require_once $root.'/src/Finance/ReceiptHelpers.php';
        $buttonValues=['back_to_main'=>'Back','my_subscriptions'=>'Subs','sharj'=>'Wallet'];
        require $root.'/src/Notifications/Warnings.php';
        $GLOBALS['events'][]=['type'=>'cron_done'];
    } else {
        if (in_array($data,['fixture-claim-only','fixture-cron-claim-only','fixture-unpinned-only'],true))
        $data='fixture-no-route';
        require $root.'/src/Subscription/AccountDeletion.php';
    }
    if (in_array($case['callback'],[
        'fixture-claim-only','fixture-cron-claim-only','fixture-unpinned-only'],true)) {
        $unpinned=$case['callback']==='fixture-unpinned-only';
        $restoreCapacity=$case['callback']!=='fixture-cron-claim-only';
        $target=achbotProviderDeletionTarget($connection,2,'fixture_user');
        $ok=achbotAutoRenewPrepareDeletion($connection,41,null,
            static function(mysqli $db,array $order) use ($target,$unpinned,$restoreCapacity): void {
                if ((int)$order['id']!==41)throw new RuntimeException('fixture_order_changed');
                if (!$unpinned) {
                    achbotPgClaimOriginalDelete($db,$order,$target,$restoreCapacity);
                } else {
                    // Old installed sources did not pin original capacity
                    // policy, whether the DELETE began in Cron or in the UI.
                    $ctx=achbotPgOrderContext($db,41,true);
                    $key='delete:'.(int)$ctx['account']['id'];
                    achbotPgBeginMutation($db,$ctx,$key,'delete',['phase'=>'claimed'],true);
                }
            });
        $GLOBALS['events'][]=['type'=>'claim','ok'=>$ok];
    }
} catch(Throwable $error) { $GLOBALS['events'][]=['type'=>'error','code'=>$error->getMessage()]; }
'''


from operational_report_fixture import with_message_ack
PHP=with_message_ack(PHP)

def setup(sql, provider_url: str, epoch: int):
    sql("UPDATE service_effects SET source_kind='admin_bulk',effect_kind='create',"
        "state='local_recorded',order_id=41,reserved_count=1 WHERE id=1")
    sql(storage.identity(1, 41, 1, provider_url, 17, CREATED, 'fixture_user',
        native.MARKER, {'group_ids': [2, 5], 'data_limit': native.USER['data_limit'],
                        'expire': epoch, 'status': 'active'}, existing=True))
    assert sql('SELECT provider_state FROM service_effects WHERE id=1') == 'linked'
    assert sql('SELECT status FROM orders_list WHERE id=41') == '1'



def setup_legacy(sql, provider_url: str, epoch: int):
    """One real historical-cutover reference; immutable native/origin proof."""
    snapshot={
        'provider':'pasarguard','panel_id':1,'instance_key':api.INSTANCE,
        'endpoint_sha256':hashlib.sha256(provider_url.encode()).hexdigest(),
        'group_ids':[2,5],'identity_mode':'historical_cutover',
        'migration':{'version':1,'tenant':'fixture-installation','source_server_id':2,
            'source_input_sha256':'a'*64,'native_input_sha256':'b'*64,
            'mapping_input_sha256':'c'*64,
            'references':[{'order_id':41,'owner_id':1001,'plan_id':7}]}}
    native_snapshot={'version':1,'id':17,'username':'fixture_user',
        'created_at':CREATED,'group_ids':[2,5],
        'data_limit':native.USER['data_limit'],'used_traffic':10,
        'expire':epoch,'status':'active','native_schedules_clear':True}
    encoded=json.dumps(snapshot,separators=(',',':'))
    record=json.dumps(native_snapshot,separators=(',',':'))
    digest=hashlib.sha256(encoded.encode()).hexdigest()
    source_ref='legacy:2:'+hashlib.sha256(b'fixture_user').hexdigest()
    sql('UPDATE service_effects SET '
        "source_kind='legacy_migration',actor_userid=NULL,ordinal=1,reserved_count=0,"
        "effect_kind='adopt',operation_id=REPEAT('d',32),target_server_id=2,"
        'target_key='+api.quote_sql('pg:'+api.INSTANCE)+','
        'source_ref='+api.quote_sql(source_ref)+','
        'endpoint_sha256='+api.quote_sql(snapshot['endpoint_sha256'])+','
        "plan_id=0,remote_username='fixture_user',"
        'requested_expire='+str(epoch)+','
        'requested_bytes='+str(native.USER['data_limit'])+','
        'request_sha256='+api.quote_sql(digest)+','
        "state='local_recorded',order_id=NULL,verified_at=UTC_TIMESTAMP(),"
        'provider_snapshot='+api.quote_sql(encoded)+','
        'provider_reference_id=1,provider_connection_id=1,'
        'provider_remote_user_id=17,provider_remote_created_at='+api.quote_sql(CREATED)+','
        'provider_operation_marker='+api.quote_sql('achbot:adopt:'+'d'*32)+','
        'provider_entitlement_snapshot='+api.quote_sql(record)+','
        "provider_state='linked' WHERE id=1")
    sql('UPDATE orders_list SET provider_effect_id=1,provider_remote_user_id=17,'
        'provider_remote_created_at='+api.quote_sql(CREATED)+' WHERE id=41')
    assert sql('SELECT source_kind FROM service_effects WHERE id=1') == 'legacy_migration'


def driver(run, callback: str, actor: int = 1001):
    script = run.fixture_work / 'deletion-route.php'
    if not script.exists(): script.write_text(PHP)
    p = subprocess.run(['php','-n','-d','extension=mysqlnd','-d','extension=mysqli',
        '-d','extension=curl','-d','allow_url_fopen=0','-d','log_errors=1',
        '-d','error_log=/dev/stderr',str(script),str(ROOT),
        str(run.fixture_socket),api.DB,json.dumps({'callback':callback,'actor':actor})],
        cwd=run.fixture_work,env=run.fixture_env,capture_output=True,text=True,timeout=35)
    if p.returncode or not p.stdout.strip():
        raise AssertionError(('php_failed',callback,p.returncode,p.stderr[-1000:],p.stdout[-400:]))
    if 'fixture-private-key' in p.stderr or 'fixture-private-key' in p.stdout:
        raise AssertionError('private Native credential emitted')
    result=json.loads(p.stdout)
    if any(e['type']=='error' for e in result['events']):
        raise AssertionError(('php_exception',callback,result,p.stderr[-600:]))
    return result


def outcome(value) -> str:
    return value['events'][-1]['type'] if value['events'] else 'none'


DELETE_COPY = 'subscription.account_deletion.no_dont_delete.'


def expect_retry(value, *, local=False):
    messages=[e['text'] for e in value['events'] if e['type']=='alert']
    expected='alert.e2cbeb044b' if local else 'alert.9347ccc8b0'
    assert messages and messages[-1]==catalog_message(DELETE_COPY+expected),value


def expect_review(value, *, staff=False):
    messages=[e['text'] for e in value['events'] if e['type']=='alert']
    expected='alert.1186ae9204' if staff else 'alert.fc1b571950'
    assert messages and messages[-1]==catalog_message(DELETE_COPY+expected),value


def deleted_message(event):
    return event['type']=='edit' and event['text']==catalog_message(
        DELETE_COPY+'message.ab50b51b1f',remark='fixture_user')


def case_retry(mode: str, actor: int, *, legacy: bool=False):
    checks=[]
    with current_delete_sandbox() as (sql, run, provider, epoch):
        provider_url=sql('SELECT panel_url FROM server_config WHERE id=2')
        if legacy: setup_legacy(sql,provider_url,epoch)
        else: setup(sql,provider_url,epoch)
        sql("UPDATE orders_list SET autoRenew='on',auto_renew_since_us=1700000000000000,auto_renew_start_known=1 WHERE id=41")
        capacity_before=int(sql('SELECT ucount FROM server_info WHERE id=2'))
        callback=('yesDeleteUserConfig41' if actor==9001 else 'yesDeleteConfig41')
        if legacy: provider.user['note']='old-note-from-migration'
        before_user=json.loads(json.dumps(provider.user))
        provider.mode=mode
        first=driver(run,callback,actor)
        assert outcome(first)=='alert',(mode,first)
        expect_retry(first)
        assert sql('SELECT status FROM orders_list WHERE id=41')=='0',mode
        assert sql('SELECT autoRenew,auto_renew_since_us,auto_renew_start_known FROM orders_list WHERE id=41')=='off\tNULL\t0',mode
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating',mode
        assert sql('SELECT provider_mutation_key FROM service_effects WHERE id=1')=='delete:1',mode
        snapshot=json.loads(sql('SELECT provider_mutation_snapshot FROM service_effects WHERE id=1'))
        assert snapshot['delete_restore_capacity'] is True,(mode,snapshot)
        assert sql('SELECT JSON_UNQUOTE(JSON_EXTRACT(provider_mutation_snapshot,\'$.phase\')) FROM service_effects WHERE id=1')=='dispatching',mode
        assert provider.write_count==1,(mode,provider.trace)
        checks.append(f'{"legacy_" if legacy else ""}{mode}_original_callback_held_and_original_native_attempt_once')
        if mode=='delete_lie':
            assert provider.user is not None,mode
            assert provider.user==before_user,mode
        else:
            assert provider.user is None,mode
        provider.mode='ok'
        second=driver(run,callback,actor)
        assert any(deleted_message(event) for event in second['events']),(mode,second)
        reports=[e for e in second['events'] if e['type']=='staff_notice']
        assert len(reports)==1 and reports[0]['options']['report_ref']=='delete:41',second
        assert '41' in reports[0]['data']['text'] and reports[0]['data']['parse_mode']=='HTML'
        assert reports[0]['options'].get('report_actor',0)==(9001 if actor==9001 else 0)
        assert second['events'].index(reports[0])<next(i for i,e in enumerate(second['events']) if e['type']=='edit')
        assert sql('SELECT COUNT(*) FROM orders_list WHERE id=41')=='0',mode
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='deleted',mode
        assert provider.write_count==(2 if mode=='delete_lie' else 1),(mode,provider.trace)
        assert sql('SELECT ucount FROM server_info WHERE id=2')==str(
            capacity_before+(0 if legacy else 1)),(mode,legacy)
        checks.append(f'{"legacy_" if legacy else ""}{mode}_original_identity_resumed_without_duplicate_remote_delete')
        replay=driver(run,callback,actor)
        assert outcome(replay)=='alert',replay
        assert provider.write_count==(2 if mode=='delete_lie' else 1)
        assert sql('SELECT ucount FROM server_info WHERE id=2')==str(
            capacity_before+(0 if legacy else 1))
        checks.append(f'{"legacy_" if legacy else ""}{mode}_repeated_callback_after_success_no_effect')
    return checks



def case_local_retry(*, legacy: bool):
    # Real native deletion succeeds, but the original SQL finalizer fails.
    # The next callback must ONLY finalize locally, never DELETE by ID twice.
    with current_delete_sandbox() as (sql, run, provider, epoch):
        url=sql('SELECT panel_url FROM server_config WHERE id=2')
        if legacy: setup_legacy(sql,url,epoch)
        else: setup(sql,url,epoch)
        capacity_before=int(sql('SELECT ucount FROM server_info WHERE id=2'))
        if legacy:
            sql("CREATE TRIGGER test_delete_block BEFORE DELETE ON orders_list FOR EACH ROW "
                "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture_block_delete'")
        else:
            sql('UPDATE server_info SET ucount=2147483647 WHERE id=2')
        first=driver(run,'yesDeleteConfig41')
        assert outcome(first)=='alert',first
        expect_retry(first,local=True)
        assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='deleted'
        assert provider.user is None and provider.write_count==1
        if legacy: sql('DROP TRIGGER test_delete_block')
        else: sql(f'UPDATE server_info SET ucount={capacity_before} WHERE id=2')
        second=driver(run,'yesDeleteConfig41')
        assert any(deleted_message(e) for e in second['events']),second
        assert sql('SELECT COUNT(*) FROM orders_list WHERE id=41')=='0'
        assert provider.write_count==1
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='deleted'
        assert sql('SELECT ucount FROM server_info WHERE id=2')==str(
            capacity_before+(0 if legacy else 1))
        replay=driver(run,'yesDeleteConfig41')
        assert outcome(replay)=='alert' and provider.write_count==1,replay
        assert sql('SELECT ucount FROM server_info WHERE id=2')==str(
            capacity_before+(0 if legacy else 1))
    return [f'{"legacy" if legacy else "created"}_verified_remote_deletion_retries_only_local_finalizer']


def case_changed_identity():
    with current_delete_sandbox() as (sql, run, provider, epoch):
        url=sql('SELECT panel_url FROM server_config WHERE id=2')
        setup(sql,url,epoch)
        provider.mode='delete_lie'
        initial=driver(run,'yesDeleteConfig41')
        assert outcome(initial)=='alert'
        expect_retry(initial)
        assert provider.write_count==1
        provider.mode='ok'
        original_created=provider.user['created_at']
        provider.user['created_at']='2025-01-01T00:00:00Z'
        protected=driver(run,'yesDeleteConfig41')
        assert outcome(protected)=='alert'
        expect_review(protected)
        assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating'
        assert provider.write_count==1
        provider.user['created_at']=original_created
        assert any(deleted_message(e) for e in driver(run,'yesDeleteConfig41')['events'])
        assert provider.write_count==2
        assert sql('SELECT COUNT(*) FROM orders_list WHERE id=41')=='0'
    return ['replaced_incarnation_never_deleted_original_claim_resumes_once_restored']




def case_delete_readback_foreign_identity():
    # The DELETE gets HTTP204, but by-ID HTTP200 in the next GET is a FOREIGN
    # incarnation. It must not be interpreted as a retryable original account.
    with current_delete_sandbox() as (sql,run,provider,epoch):
        url=sql('SELECT panel_url FROM server_config WHERE id=2')
        setup(sql,url,epoch)
        provider.mode='delete_lie'
        original=api.DriftHandler.handle_request
        saw_delete=[False];injected=[False]

        def foreign_after_delete(self):
            path=urlsplit(self.path).path
            if self.command=='DELETE' and path=='/api/user/by-id/17':
                saw_delete[0]=True
            if (self.command=='GET' and path=='/api/user/by-id/17'
                    and saw_delete[0] and not injected[0]):
                injected[0]=True
                old_created=provider.user['created_at']
                provider.user['created_at']='2025-01-01T00:00:00Z'
                try:return original(self)
                finally:provider.user['created_at']=old_created
            return original(self)

        api.DriftHandler.handle_request=foreign_after_delete
        try: first=driver(run,'yesDeleteConfig41')
        finally:api.DriftHandler.handle_request=original
        assert saw_delete[0] and injected[0]
        assert outcome(first)=='alert',first
        expect_review(first)
        assert provider.write_count==1
        assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating'
        provider.mode='ok'
        resumed=driver(run,'yesDeleteConfig41')
        assert any(deleted_message(e) for e in resumed['events']),resumed
        assert provider.write_count==2
        assert sql('SELECT COUNT(*) FROM orders_list WHERE id=41')=='0'
    return ['post_delete_http200_foreign_native_incarnation_requires_review_not_retry']


def case_recovery_authority_denied():
    # A real permission/identity barrier cannot be fixed merely by repeating
    # confirmation. Error guidance must not promise another DELETE attempt.
    with current_delete_sandbox() as (sql,run,provider,epoch):
        url=sql('SELECT panel_url FROM server_config WHERE id=2')
        setup(sql,url,epoch)
        provider.mode='delete_lie'
        first=driver(run,'yesDeleteConfig41')
        expect_retry(first)
        assert provider.write_count==1
        provider.mode='http_403'
        blocked=driver(run,'yesDeleteConfig41')
        expect_review(blocked)
        assert provider.write_count==1
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating'
        provider.mode='ok'
        restored=driver(run,'yesDeleteConfig41')
        assert any(deleted_message(e) for e in restored['events'])
        assert provider.write_count==2
    return ['native_permission_denied_requires_review_not_reconfirm_prompt']


def case_no_intent():
    with current_delete_sandbox() as (sql, run, provider, epoch):
        url=sql('SELECT panel_url FROM server_config WHERE id=2')
        setup(sql,url,epoch)
        sql("UPDATE orders_list SET status=0,autoRenew='off' WHERE id=41")
        denied=driver(run,'yesDeleteConfig41')
        assert outcome(denied)=='alert'
        expect_review(denied)
        assert provider.write_count==0
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='linked'
    return ['zero_status_without_original_dispatched_deletion_cannot_trigger_native_delete']



def case_claimed_before_dispatch():
    checks=[]
    for native_absent in (False,True):
        with current_delete_sandbox() as (sql,run,provider,epoch):
            url=sql('SELECT panel_url FROM server_config WHERE id=2')
            setup(sql,url,epoch)
            result=driver(run,'fixture-claim-only')
            assert result['events']==[{'type':'claim','ok':True}],result
            assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
            assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating'
            assert sql("SELECT JSON_EXTRACT(provider_mutation_snapshot,'$.phase') IS NULL FROM service_effects WHERE id=1")== '1'
            assert provider.write_count==0
            if native_absent:provider.user=None
            resumed=driver(run,'yesDeleteConfig41')
            assert any(deleted_message(e) for e in resumed['events']),resumed
            assert sql('SELECT COUNT(*) FROM orders_list WHERE id=41')=='0'
            assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='deleted'
            assert provider.write_count==(0 if native_absent else 1)
            checks.append('committed_claimed_before_dispatched_resumes_'+('already_absent' if native_absent else 'same_original_native_id'))
    return checks


def case_atomic_claim_rollback():
    with current_delete_sandbox() as (sql,run,provider,epoch):
        url=sql('SELECT panel_url FROM server_config WHERE id=2')
        setup(sql,url,epoch)
        sql("CREATE TRIGGER fixture_block_status BEFORE UPDATE ON orders_list FOR EACH ROW "
            "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture_block_status'")
        result=driver(run,'fixture-claim-only')
        assert result['events']==[{'type':'claim','ok':False}],result
        assert sql('SELECT status FROM orders_list WHERE id=41')=='1'
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='linked'
        assert provider.write_count==0
    return ['failed_local_fence_rolls_back_uncommitted_native_claim_atomically']



def case_scheduled_vs_manual():
    """Cron owns the original physical lock while its DELETE is in flight.

    Pause the real local HTTP DELETE after the durable Cron dispatch journal;
    a simultaneous original user confirmation must not issue another DELETE.
    Exercise success, verified HTTP204-but-account-remains and timed-out ACK.
    """
    checks=[]
    for mode in ('ok','delete_lie','write_timeout'):
        with current_delete_sandbox() as (sql,run,provider,epoch):
            url=sql('SELECT panel_url FROM server_config WHERE id=2')
            setup(sql,url,epoch)
            sql('UPDATE orders_list SET date=1700000000,notif=UNIX_TIMESTAMP()-1,'
                'expire_date=1700000000 WHERE id=41')
            provider.user['status']='expired'
            provider.user['expire']='2025-01-01T00:00:00Z'
            provider.mode=mode
            wallet_before=sql('SELECT wallet FROM users WHERE userid=1001')
            pays_before=sql('SELECT COUNT(*) FROM pays')
            capacity_before=int(sql('SELECT ucount FROM server_info WHERE id=2'))
            started=threading.Event();released=threading.Event()
            gate_guard=threading.Lock()
            in_flight=[0];highest=[0];delete_entries=[0]
            original=api.DriftHandler.handle_request

            def hold_delete(self):
                if self.command!='DELETE' or urlsplit(self.path).path!='/api/user/by-id/17':
                    return original(self)
                with gate_guard:
                    in_flight[0]+=1
                    delete_entries[0]+=1
                    highest[0]=max(highest[0],in_flight[0])
                started.set()
                try:
                    assert released.wait(9),'fixture_original_delete_gate_timed_out'
                    return original(self)
                finally:
                    with gate_guard:in_flight[0]-=1

            api.DriftHandler.handle_request=hold_delete
            try:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    cron=pool.submit(driver,run,'fixture-scheduled')
                    try:
                        assert started.wait(12),'real_scheduled_delete_not_dispatched'
                        assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
                        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating'
                        snap=json.loads(sql('SELECT provider_mutation_snapshot FROM service_effects WHERE id=1'))
                        assert snap['delete_restore_capacity'] is False,(mode,snap)
                        assert sql("SELECT JSON_UNQUOTE(JSON_EXTRACT(provider_mutation_snapshot,'$.phase')) FROM service_effects WHERE id=1")=='dispatching'
                        callback='yesDeleteUserConfig41' if mode=='delete_lie' else 'yesDeleteConfig41'
                        actor=9001 if mode=='delete_lie' else 1001
                        pending=pool.submit(driver,run,callback,actor)
                        blocked=pending.result(timeout=7)
                        assert outcome(blocked)=='alert',blocked
                        expect_retry(blocked)
                        assert delete_entries[0]==1 and highest[0]==1,(mode,delete_entries,highest)
                        assert provider.write_count==0,(mode,provider.trace)
                        checks.append(mode+'_cron_original_in_flight_prevents_manual_duplicate_delete')
                    finally:
                        released.set()
                    cron_result=cron.result(timeout=28)
                assert any(e['type']=='cron_done' for e in cron_result['events']),cron_result
            finally:
                released.set()
                api.DriftHandler.handle_request=original
            assert delete_entries[0]==1 and highest[0]==1,(mode,delete_entries,highest)
            assert provider.write_count==1,(mode,provider.trace)
            assert sql('SELECT wallet FROM users WHERE userid=1001')==wallet_before
            assert sql('SELECT COUNT(*) FROM pays')==pays_before
            assert sql('SELECT ucount FROM server_info WHERE id=2')==str(capacity_before)
            if mode=='ok':
                assert sql('SELECT COUNT(*) FROM orders_list WHERE id=41')=='0'
                assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='deleted'
                checks.append('cron_success_finishes_once_without_user_duplicate_or_financial_effect')
            else:
                assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
                assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating'
                scheduled_again=driver(run,'fixture-scheduled')
                assert any(e['type']=='cron_done' for e in scheduled_again['events'])
                assert provider.write_count==1,'Cron must not automatically replay held DELETE'
                provider.mode='ok'
                resumed=driver(run,'yesDeleteConfig41')
                assert any(deleted_message(e) for e in resumed['events']),resumed
                assert sql('SELECT COUNT(*) FROM orders_list WHERE id=41')=='0'
                assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='deleted'
                assert provider.write_count==(1 if mode=='write_timeout' else 2)
                assert sql('SELECT ucount FROM server_info WHERE id=2')==str(capacity_before)
                replay=driver(run,'yesDeleteConfig41')
                assert outcome(replay)=='alert' and provider.write_count==(
                    1 if mode=='write_timeout' else 2)
                assert sql('SELECT ucount FROM server_info WHERE id=2')==str(capacity_before)
                assert sql('SELECT wallet FROM users WHERE userid=1001')==wallet_before
                assert sql('SELECT COUNT(*) FROM pays')==pays_before
                checks.append(mode+'_cron_failure_requires_explicit_safe_reconfirmation_only')
    return checks



def case_original_capacity_claims():
    """A crash after the atomic claim/fence must not change origin policy."""
    checks=[]
    for cron in (False,True):
        for actor in (1001,9001):
            with current_delete_sandbox() as (sql,run,provider,epoch):
                setup(sql,sql('SELECT panel_url FROM server_config WHERE id=2'),epoch)
                capacity=int(sql('SELECT ucount FROM server_info WHERE id=2'))
                before_payments=sql('SELECT * FROM pays ORDER BY id')
                before_wallet=sql('SELECT wallet FROM users WHERE userid=1001')
                claim='fixture-cron-claim-only' if cron else 'fixture-claim-only'
                assert driver(run,claim)['events']==[{'type':'claim','ok':True}]
                snap=json.loads(sql('SELECT provider_mutation_snapshot FROM service_effects WHERE id=1'))
                assert snap['delete_restore_capacity'] is (not cron),snap
                assert snap['changes']=={'phase':'claimed'} and 'phase' not in snap
                assert provider.write_count==0
                callback='yesDeleteUserConfig41' if actor==9001 else 'yesDeleteConfig41'
                restored=driver(run,callback,actor)
                assert any(deleted_message(e) for e in restored['events']),restored
                assert provider.write_count==1 and provider.user is None
                expected=capacity+(0 if cron else 1)
                assert sql('SELECT ucount FROM server_info WHERE id=2')==str(expected)
                assert sql('SELECT * FROM pays ORDER BY id')==before_payments
                assert sql('SELECT wallet FROM users WHERE userid=1001')==before_wallet
                repeat=driver(run,callback,actor)
                assert outcome(repeat)=='alert' and provider.write_count==1
                assert sql('SELECT ucount FROM server_info WHERE id=2')==str(expected)
                checks.append(('cron' if cron else 'manual')+'_claimed_before_dispatch_'+
                    ('admin' if actor==9001 else 'owner')+'_preserves_initial_capacity_pin')
    return checks


def case_unpinned_legacy_capacity():
    """Do not guess whether an older unmarked claim originated in Cron/UI."""
    checks=[]
    for legacy in (True,False):
        with current_delete_sandbox() as (sql,run,provider,epoch):
            url=sql('SELECT panel_url FROM server_config WHERE id=2')
            if legacy:
                setup_legacy(sql,url,epoch)
                provider.user['note']='historical-note'
            else: setup(sql,url,epoch)
            capacity=int(sql('SELECT ucount FROM server_info WHERE id=2'))
            before_payment=sql('SELECT * FROM pays ORDER BY id')
            before_wallet=sql('SELECT wallet FROM users WHERE userid=1001')
            assert driver(run,'fixture-unpinned-only')['events']==[{'type':'claim','ok':True}]
            snap=json.loads(sql('SELECT provider_mutation_snapshot FROM service_effects WHERE id=1'))
            assert 'delete_restore_capacity' not in snap
            answer=driver(run,'yesDeleteConfig41')
            if legacy:
                assert any(deleted_message(e) for e in answer['events']),answer
                assert sql('SELECT COUNT(*) FROM orders_list WHERE id=41')=='0'
                assert provider.write_count==1
                checks.append('old_unpinned_migrated_account_no_reserved_capacity_completes_without_slot')
            else:
                expect_review(answer)
                assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
                assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating'
                assert provider.write_count==0
                checks.append('old_unpinned_reserved_account_needs_proven_policy_before_recovery')
            assert sql('SELECT ucount FROM server_info WHERE id=2')==str(capacity)
            assert sql('SELECT * FROM pays ORDER BY id')==before_payment
            assert sql('SELECT wallet FROM users WHERE userid=1001')==before_wallet
    return checks



def case_cron_native_reactivated_before_delete():
    # A service can be renewed externally after an earlier expiry observation.
    # The Cron dispatch guard must check the final ORIGINAL Native identity
    # and entitlement immediately before sending the irreversible DELETE.
    with current_delete_sandbox() as (sql,run,provider,epoch):
        setup(sql,sql('SELECT panel_url FROM server_config WHERE id=2'),epoch)
        sql('UPDATE orders_list SET date=1700000000,notif=UNIX_TIMESTAMP()-1,'
            'expire_date=1700000000 WHERE id=41')
        provider.user['status']='expired'
        provider.user['expire']='2025-01-01T00:00:00Z'
        capacity=int(sql('SELECT ucount FROM server_info WHERE id=2'))
        original=api.DriftHandler.handle_request
        changed=[False]

        def renew_after_fence(self):
            if (self.command=='GET' and urlsplit(self.path).path=='/api/user/by-id/17' and
                sql('SELECT status FROM orders_list WHERE id=41')=='0' and not changed[0]):
                changed[0]=True
                provider.user['status']='active'
                provider.user['expire']='2100-01-01T00:00:00Z'
            return original(self)

        api.DriftHandler.handle_request=renew_after_fence
        try: cron=driver(run,'fixture-scheduled')
        finally:api.DriftHandler.handle_request=original
        assert changed[0] and outcome(cron)=='cron_done',cron
        assert provider.write_count==0 and provider.user is not None
        assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
        snapshot=json.loads(sql('SELECT provider_mutation_snapshot FROM service_effects WHERE id=1'))
        assert snapshot['delete_restore_capacity'] is False
        assert snapshot['changes']=={'phase':'claimed'}
        assert sql('SELECT ucount FROM server_info WHERE id=2')==str(capacity)
        skipped=driver(run,'fixture-scheduled')
        assert outcome(skipped)=='cron_done' and provider.write_count==0
        # The owner may explicitly authorize deletion of the now-active
        # ORIGINAL account; this cannot change the original Cron capacity.
        restored=driver(run,'yesDeleteConfig41')
        assert any(deleted_message(e) for e in restored['events']),restored
        assert provider.write_count==1 and provider.user is None
        assert sql('SELECT ucount FROM server_info WHERE id=2')==str(capacity)
    return ['cron_final_by_id_read_rejects_reactivated_native_before_remote_delete']


def case_cron_local_finalizer_failure():
    checks=[]
    for actor in (1001,9001):
        with current_delete_sandbox() as (sql,run,provider,epoch):
            setup(sql,sql('SELECT panel_url FROM server_config WHERE id=2'),epoch)
            sql('UPDATE orders_list SET date=1700000000,notif=UNIX_TIMESTAMP()-1,'
                'expire_date=1700000000 WHERE id=41')
            provider.user['status']='expired'
            provider.user['expire']='2025-01-01T00:00:00Z'
            capacity=int(sql('SELECT ucount FROM server_info WHERE id=2'))
            wallet_before=sql('SELECT wallet FROM users WHERE userid=1001')
            pays_before=sql('SELECT * FROM pays ORDER BY id')
            sql("CREATE TRIGGER fixture_block_cron_finalize BEFORE DELETE ON orders_list "
                "FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture_cron_finality'")
            cron=driver(run,'fixture-scheduled')
            assert outcome(cron)=='cron_done' and not any(e['type']=='message' for e in cron['events']),cron
            assert provider.user is None and provider.write_count==1
            assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='deleted'
            assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
            assert sql('SELECT ucount FROM server_info WHERE id=2')==str(capacity)
            held=driver(run,'fixture-scheduled')
            assert outcome(held)=='cron_done' and provider.write_count==1
            sql('DROP TRIGGER fixture_block_cron_finalize')
            callback='yesDeleteUserConfig41' if actor==9001 else 'yesDeleteConfig41'
            restored=driver(run,callback,actor)
            assert any(deleted_message(e) for e in restored['events']),restored
            assert provider.write_count==1
            assert sql('SELECT COUNT(*) FROM orders_list WHERE id=41')=='0'
            assert sql('SELECT ucount FROM server_info WHERE id=2')==str(capacity)
            assert sql('SELECT wallet FROM users WHERE userid=1001')==wallet_before
            assert sql('SELECT * FROM pays ORDER BY id')==pays_before
            repeated=driver(run,callback,actor)
            assert outcome(repeated)=='alert' and provider.write_count==1
            assert sql('SELECT ucount FROM server_info WHERE id=2')==str(capacity)
            checks.append('cron_native_deleted_sql_finality_failure_recovered_by_'+
                ('admin' if actor==9001 else 'owner')+'_without_capacity_change_or_second_delete')
    return checks


def case_concurrent():
    with current_delete_sandbox() as (sql, run, provider, epoch):
        url=sql('SELECT panel_url FROM server_config WHERE id=2')
        setup(sql,url,epoch)
        provider.mode='write_lost'
        started=threading.Event();released=threading.Event()
        original=api.DriftHandler.handle_request
        entries=[]
        def hold_delete(self):
            if self.command=='DELETE' and urlsplit(self.path).path=='/api/user/by-id/17':
                entries.append(self.path)
                started.set()
                assert released.wait(9),'fixture_original_delete_gate_timed_out'
            return original(self)
        api.DriftHandler.handle_request=hold_delete
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                first=pool.submit(driver,run,'yesDeleteConfig41')
                try:
                    assert started.wait(12),'real_original_delete_not_dispatched'
                    assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
                    assert sql("SELECT JSON_UNQUOTE(JSON_EXTRACT(provider_mutation_snapshot,'$.phase')) FROM service_effects WHERE id=1")=='dispatching'
                    second=pool.submit(driver,run,'yesDeleteConfig41')
                    blocked=second.result(timeout=7)
                    assert outcome(blocked)=='alert',blocked
                    expect_retry(blocked)
                    assert len(entries)==1 and provider.write_count==0
                finally:
                    released.set()
                lost=first.result(timeout=25)
                assert outcome(lost)=='alert',lost
                expect_retry(lost)
        finally:
            released.set()
            api.DriftHandler.handle_request=original
        assert len(entries)==1 and provider.write_count==1 and provider.user is None
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating'
        provider.mode='ok'
        assert any(deleted_message(e) for e in driver(run,'yesDeleteConfig41')['events'])
        assert provider.write_count==1
    return ['concurrent_repeated_confirmation_waits_for_original_physical_account_lease']


def case_native_finality_retry():
    # Remote DELETE definitely ran on the first request but its ACK was lost.
    # A second request fails specifically at the Native journal terminal write;
    # its third attempt must commit BOTH Native and SQL finality without DELETE.
    with current_delete_sandbox() as (sql, run, provider, epoch):
        url=sql('SELECT panel_url FROM server_config WHERE id=2')
        setup(sql,url,epoch)
        provider.mode='write_lost'
        assert outcome(driver(run,'yesDeleteConfig41'))=='alert'
        assert provider.user is None and provider.write_count==1
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating'
        sql("CREATE TRIGGER fixture_block_effect BEFORE UPDATE ON service_effects "
            "FOR EACH ROW SIGNAL SQLSTATE '45000' "
            "SET MESSAGE_TEXT='fixture_block_native_finality'")
        provider.mode='ok'
        failed=driver(run,'yesDeleteConfig41')
        assert outcome(failed)=='alert',failed
        expect_retry(failed)
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='mutating'
        assert sql('SELECT status FROM orders_list WHERE id=41')=='0'
        assert provider.write_count==1
        sql('DROP TRIGGER fixture_block_effect')
        recovered=driver(run,'yesDeleteConfig41')
        assert any(deleted_message(e)
                   for e in recovered['events']),recovered
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='deleted'
        assert sql('SELECT COUNT(*) FROM orders_list WHERE id=41')=='0'
        assert provider.write_count==1
    return ['lost_remote_ack_and_failed_native_finality_recovered_without_second_delete']


def setup_shared_legacy(sql, url, epoch, owner=1001):
    setup_legacy(sql,url,epoch)
    if owner!=1001:
        sql("INSERT INTO users (userid,name,username,wallet,date,isAdmin,first_start) "
            "VALUES (1002,'Peer','peer',60000,'1700000000',0,'sent')")
    snapshot=json.loads(sql('SELECT provider_snapshot FROM service_effects WHERE id=1'))
    snapshot['migration']['references'].append(
        {'order_id':42,'owner_id':owner,'plan_id':7})
    encoded=json.dumps(snapshot,separators=(',',':'))
    digest=hashlib.sha256(encoded.encode()).hexdigest()
    sql('UPDATE service_effects SET provider_snapshot='+api.quote_sql(encoded)+
        ',request_sha256='+api.quote_sql(digest)+' WHERE id=1')
    sql("INSERT INTO orders_list (id,userid,token,fileid,server_id,"
        "remark,uuid,expire_date,link,amount,status,date,autoRenew,"
        "provider_effect_id,provider_remote_user_id,provider_remote_created_at) VALUES "
        f"(42,{owner},'second-local-token',7,2,'fixture_user',"
        "'second-proxy',0,'[]',1200,1,'1700000000','off',1,17,"+
        api.quote_sql(CREATED)+")")


def case_shared_historical_reference():
    # Manual deletion must still not silently delete a second live reference.
    with current_delete_sandbox() as (sql,run,provider,epoch):
        setup_shared_legacy(sql,sql('SELECT panel_url FROM server_config WHERE id=2'),epoch)
        first=driver(run,'yesDeleteUserConfig41',9001)
        assert outcome(first)=='alert',first
        expect_review(first,staff=True)
        assert sql('SELECT status FROM orders_list WHERE id=41')=='1'
        assert sql('SELECT status FROM orders_list WHERE id=42')=='1'
        assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='linked'
        assert provider.write_count==0
    return ['shared_historical_physical_identity_blocks_before_order_fence_and_native_claim']


def case_shared_expired_reference():
    checks=[]
    for mode in ('ok','write_timeout','local_failure','reactivated','late_reactivated'):
        with current_delete_sandbox() as (sql,run,provider,epoch):
            setup_shared_legacy(sql,sql('SELECT panel_url FROM server_config WHERE id=2'),epoch,1002)
            # One matured grace admits the expired physical account; another
            # intentional reference need not have its own matured timer.
            sql('UPDATE orders_list SET date=1700000000,expire_date=1700000000,'
                'notif=UNIX_TIMESTAMP()-1 WHERE id=41')
            sql('UPDATE orders_list SET notif=0 WHERE id=42')
            keys={'pays':'id','wallet_entries':'id','service_operations':'id',
                'service_mutations':'service_operation_id','increase_order':'id'}
            before={t:sql(f'SELECT * FROM {t} ORDER BY {key}') for t,key in keys.items()}
            capacity=sql('SELECT ucount FROM server_info WHERE id=2')
            provenance=sql('SELECT provider_snapshot FROM service_effects WHERE id=1')
            if mode!='reactivated':
                provider.user['status']='expired'
                provider.user['expire']='2025-01-01T00:00:00Z'
            if mode=='write_timeout':
                provider.mode='write_timeout'
            if mode=='local_failure':
                sql("DELIMITER //\nCREATE TRIGGER fixture_block_peer_delete BEFORE DELETE ON orders_list "
                    "FOR EACH ROW BEGIN IF OLD.id=42 THEN SIGNAL SQLSTATE '45000' "
                    "SET MESSAGE_TEXT='fixture_block_peer_delete'; END IF; END//\nDELIMITER ;")
            original=api.DriftHandler.handle_request
            reads=[0]
            def reactivate_before_write(self):
                if (self.command=='GET' and urlsplit(self.path).path=='/api/user/by-id/17' and
                    sql('SELECT COUNT(*) FROM orders_list WHERE status=0 AND id IN (41,42)')=='2'):
                    reads[0]+=1
                    if reads[0]==2:
                        provider.user['status']='active'
                        provider.user['expire']='2100-01-01T00:00:00Z'
                return original(self)
            if mode=='late_reactivated':
                api.DriftHandler.handle_request=reactivate_before_write
            try: first=driver(run,'fixture-scheduled')
            finally: api.DriftHandler.handle_request=original
            assert any(e['type']=='cron_done' for e in first['events']),first
            if mode=='late_reactivated':
                assert reads[0]>=2 and provider.write_count==0 and provider.user is not None
                assert sql('SELECT COUNT(*) FROM orders_list WHERE status=0 AND id IN (41,42)')=='2'
                assert outcome(driver(run,'yesDeleteConfig42',1002))=='alert'
                assert provider.write_count==0 and provider.user is not None
                checks.append('shared_physical_reactivated_final_read_and_recovery_do_not_delete')
                continue
            if mode=='reactivated':
                assert provider.write_count==0 and provider.user is not None
                assert sql('SELECT COUNT(*) FROM orders_list WHERE status=1 AND id IN (41,42)')=='2'
                checks.append('shared_physical_active_observation_prevents_expiry_deletion')
                continue
            assert provider.user is None and provider.write_count==1,(mode,provider.trace)
            if mode!='ok':
                assert sql('SELECT COUNT(*) FROM orders_list WHERE status=0 AND id IN (41,42)')=='2'
                assert sql('SELECT provider_state FROM service_effects WHERE id=1')==(
                    'deleted' if mode=='local_failure' else 'mutating')
                assert not sql("SELECT id FROM payment_followup_intents WHERE operational_ref IN ('delete:41','delete:42')")
                if mode=='local_failure':
                    sql('DROP TRIGGER fixture_block_peer_delete')
                provider.mode='ok'
                driver(run,'fixture-scheduled')
                assert provider.write_count==1
                # Recovery by the second actual owner, not the original row.
                recovered=driver(run,'yesDeleteConfig42',1002)
                assert any(deleted_message(e) for e in recovered['events']),recovered
            else:
                assert {int(e['recipient']) for e in first['events']
                    if e['type']=='message' and e.get('recipient') is not None}=={1001,1002},first
            assert sql('SELECT COUNT(*) FROM orders_list WHERE id IN (41,42)')=='0'
            assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='deleted'
            journal=json.loads(sql('SELECT provider_mutation_snapshot FROM service_effects WHERE id=1'))
            assert journal['delete_restore_capacity'] is False
            assert journal['delete_subjects']==[
                {'order_id':41,'userid':1001,'server_id':2},
                {'order_id':42,'userid':1002,'server_id':2}],journal
            assert sql('SELECT provider_snapshot FROM service_effects WHERE id=1')==provenance
            assert sql('SELECT ucount FROM server_info WHERE id=2')==capacity
            assert all(sql(f'SELECT * FROM {t} ORDER BY {keys[t]}')==v for t,v in before.items())
            assert sql("SELECT COUNT(DISTINCT operational_ref) FROM payment_followup_intents "
                "WHERE operational_ref IN ('delete:41','delete:42')")=='2'
            driver(run,'fixture-scheduled')
            assert provider.write_count==1
            checks.append('shared_physical_expiry_'+mode+'_finalizes_all_references_once')
    return checks


def case_shared_expiry_secondary_work():
    # Shape-valid fixture rows exercise the scheduled route's real shared
    # ownership and retirement guard, not the full checkout settlement path.
    # Late-credit execution remains covered by the existing service suite.
    checks=[]
    for funded in (True,False):
        with current_delete_sandbox() as (sql,run,provider,epoch):
            setup_shared_legacy(sql,sql('SELECT panel_url FROM server_config WHERE id=2'),epoch,1002)
            sql('UPDATE orders_list SET date=1700000000,expire_date=1700000000,'
                'notif=UNIX_TIMESTAMP()-1 WHERE id=41')
            sql('UPDATE orders_list SET notif=0 WHERE id=42')
            provider.user['status']='expired'
            provider.user['expire']='2025-01-01T00:00:00Z'
            owner=int(sql('SELECT id FROM users WHERE userid=1002'))
            quote=api.quote_sql(json.dumps({'request':{'order_id':42,'server_id':2,
                'kind':'ADD_TIME','price':1200,'quantity':1}},separators=(',',':')))
            sql("INSERT INTO service_operations(command_kind,command_ref,user_row_id,userid,kind,"
                "quote_payload,quote_sha256,price_toman,created_at,updated_at) VALUES "
                f"('checkout','fixture-peer',{owner},1002,'ADD_TIME',{quote},SHA2({quote},256),1200,NOW(6),NOW(6))")
            op=int(sql("SELECT id FROM service_operations WHERE command_ref='fixture-peer'"))
            sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state,server_id,order_id,"
                "checkout_draft_context,draft_expires_at,checkout_operation_id) VALUES "
                f"('fixture-peer',1002,'INCREASE_DAY_42_1',1200,UNIX_TIMESTAMP(),'pending',2,42,"
                "'{\"version\":1}',UNIX_TIMESTAMP()+1800,"+str(op)+")")
            if funded:
                sql("INSERT INTO wallet_entries(source_kind,source_ref,leg,user_row_id,userid,delta_toman,"
                    "balance_before,balance_after,actor_userid,created_at) VALUES "
                    f"('service_debit','{op}',0,{owner},1002,-1200,60000,58800,0,NOW(6))")
                debit=int(sql(f"SELECT id FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{op}'"))
                sql(f"UPDATE users SET wallet=58800 WHERE id={owner}; "
                    f"UPDATE service_operations SET stage='funded',debit_entry_id={debit} WHERE id={op}")
            wallet=sql('SELECT userid,wallet FROM users ORDER BY id')
            ledger=sql('SELECT * FROM wallet_entries ORDER BY id')
            original=sql(f'SELECT quote_payload,quote_sha256,price_toman,userid FROM service_operations WHERE id={op}')
            payment=sql("SELECT id,hash_id,user_id,type,price,request_date,order_id,checkout_draft_context,"
                "checkout_operation_id FROM pays WHERE hash_id='fixture-peer'")
            result=driver(run,'fixture-scheduled')
            assert outcome(result)=='cron_done',result
            if funded:
                assert provider.write_count==0 and provider.user is not None
                assert sql('SELECT COUNT(*) FROM orders_list WHERE status=1 AND id IN (41,42)')=='2'
                assert sql(f'SELECT stage FROM service_operations WHERE id={op}')=='funded'
                assert sql("SELECT state FROM pays WHERE hash_id='fixture-peer'")=='pending'
                assert sql('SELECT provider_state FROM service_effects WHERE id=1')=='linked'
                checks.append('shared_physical_expiry_secondary_funded_work_defers')
            else:
                assert provider.write_count==1 and provider.user is None
                assert sql('SELECT COUNT(*) FROM orders_list WHERE id IN (41,42)')=='0'
                assert sql(f'SELECT stage FROM service_operations WHERE id={op}')=='cancelled'
                assert sql(f'SELECT failure_code FROM service_operations WHERE id={op}')=='service_subject_superseded'
                assert sql("SELECT state FROM pays WHERE hash_id='fixture-peer'")=='service_superseded'
                checks.append('shared_physical_expiry_secondary_unpaid_work_retires_preserving_invoice')
            assert sql('SELECT userid,wallet FROM users ORDER BY id')==wallet
            assert sql('SELECT * FROM wallet_entries ORDER BY id')==ledger
            assert sql(f'SELECT quote_payload,quote_sha256,price_toman,userid FROM service_operations WHERE id={op}')==original
            assert sql("SELECT id,hash_id,user_id,type,price,request_date,order_id,checkout_draft_context,"
                "checkout_operation_id FROM pays WHERE hash_id='fixture-peer'")==payment
    return checks


def case_unauthorized():
    with current_delete_sandbox() as (sql, run, provider, epoch):
        url=sql('SELECT panel_url FROM server_config WHERE id=2')
        setup(sql,url,epoch)
        result=driver(run,'yesDeleteConfig41',actor=1002)
        assert outcome(result)=='alert',result
        assert sql('SELECT status FROM orders_list WHERE id=41')=='1'
        assert provider.write_count==0
        # Already-issued callbacks retain their raw numeric capture (including
        # leading zeroes) and the original non-anchored suffix acceptance.
        # Owner preview uses the original raw interpolation; staff uses HTML
        # escaping. Neither path may alter the order or contact a mutation.
        sql("UPDATE orders_list SET remark='fixture<&>' WHERE id=41")
        before=sql('SELECT * FROM orders_list WHERE id=41')
        suffix='00041legacy'
        shared=catalog_message('subscription.account_deletion.shared_effect_notice')
        for callback, actor, confirm, key, remark, mode in (
            ('deleteMyConfig',1001,'yesDeleteConfig','subscription.account_deletion.message.acb79596be','fixture<&>','HTML'),
            ('delUserConfig',9001,'yesDeleteUserConfig',DELETE_COPY+'message.2ddfbc22e4','fixture&lt;&amp;&gt;',None),
            ('delUserConfig',9002,'yesDeleteUserConfig',DELETE_COPY+'message.2ddfbc22e4','fixture&lt;&amp;&gt;',None),
        ):
            events=driver(run,callback+suffix,actor=actor)['events']
            assert len(events)==1,events
            event=events[0]
            assert event['type']=='edit' and event['parse_mode']==mode,event
            assert event['text']==catalog_message(key,remark=remark)+'\n\n'+shared,event
            assert json.loads(event['keyboard'])=={'inline_keyboard':[[
                {'text':catalog_message('labels.confirm_yes'),'callback_data':confirm+'00041'},
                {'text':catalog_message('subscription.account_deletion.button.5f5c4c72bd'),'callback_data':'noDontDelete'},
            ]]},event
        for callback,actor,key in (
            ('deleteMyConfig41',9001,'subscription.account_deletion.alert.a370755120'),
            ('deleteMyConfig99999',1001,'subscription.account_deletion.alert.a370755120'),
            ('yesDeleteConfig99999',1001,'subscription.account_deletion.alert.a370755120'),
            ('delUserConfig41',1001,'subscription.account_deletion.alert.a370755120'),
            ('yesDeleteUserConfig41',1001,'subscription.account_deletion.alert.a370755120'),
            ('delUserConfig99999',9001,DELETE_COPY+'alert.bd8e953385'),
            ('yesDeleteUserConfig99999',9002,DELETE_COPY+'alert.bd8e953385'),
        ):
            assert driver(run,callback,actor=actor)['events']==[
                {'type':'alert','text':catalog_message(key)}],(callback,actor)
        assert sql('SELECT * FROM orders_list WHERE id=41')==before
        assert provider.write_count==0
    return ['foreign_owner_cannot_delete_or_consume_native_intent']


# Independent fixture families. Each scenario still owns its database and peer;
# a full developer invocation retains every original case occurrence.
SECTIONS = {
    'callback': ('owner','admin','legacy','unauthorized','concurrent'),
    'recovery': ('local','drift','authority','readback_identity','shared','native_finality'),
    'claims': ('claimed','capacity_claims','old_unpinned'),
    'cron': ('cron_race','cron_drift','cron_finality','shared_expired'),
}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--run-disposable',required=True,action='store_true')
    scope=ap.add_mutually_exclusive_group()
    scope.add_argument('--case',choices=['all',*(case for group in SECTIONS.values() for case in group)],default='all')
    scope.add_argument('--section',choices=SECTIONS)

    ap.add_argument('--report',type=Path)
    args=ap.parse_args();checks=[]
    selected=set(SECTIONS[args.section]) if args.section else (
        {case for group in SECTIONS.values() for case in group}
        if args.case=='all' else {args.case})
    if 'owner' in selected:
        for mode in ['delete_lie','write_timeout']:
            checks.extend(case_retry(mode,1001))
    if 'admin' in selected:
        checks.extend(case_retry('delete_lie',9001))
    if 'legacy' in selected:
        checks.extend(case_retry('write_timeout',1001,legacy=True))
    if 'unauthorized' in selected:
        checks.extend(case_unauthorized())
    if 'local' in selected:
        checks.extend(case_local_retry(legacy=False))
        checks.extend(case_local_retry(legacy=True))
    if 'drift' in selected:
        checks.extend(case_changed_identity())
        checks.extend(case_no_intent())
    if 'authority' in selected:
        checks.extend(case_recovery_authority_denied())
    if 'readback_identity' in selected:
        checks.extend(case_delete_readback_foreign_identity())
    if 'concurrent' in selected:
        checks.extend(case_concurrent())
    if 'cron_race' in selected:
        checks.extend(case_scheduled_vs_manual())
    if 'claimed' in selected:
        checks.extend(case_claimed_before_dispatch())
        checks.extend(case_atomic_claim_rollback())
    if 'capacity_claims' in selected:
        checks.extend(case_original_capacity_claims())
    if 'old_unpinned' in selected:
        checks.extend(case_unpinned_legacy_capacity())
    if 'cron_drift' in selected:
        checks.extend(case_cron_native_reactivated_before_delete())
    if 'cron_finality' in selected:
        checks.extend(case_cron_local_finalizer_failure())
    if 'shared_expired' in selected:
        checks.extend(case_shared_expired_reference())
        checks.extend(case_shared_expiry_secondary_work())
    if 'shared' in selected:
        checks.extend(case_shared_historical_reference())
    if 'native_finality' in selected:
        checks.extend(case_native_finality_retry())
    payload={'complete':True,'section':args.section or args.case,'cases':len(checks),'checks':checks,'php85_current_source':True,
        'owned_mariadb':True,'owned_http_provider':True,'live_mutations':0}
    if args.report:args.report.write_text(json.dumps(payload,indent=2)+'\n')
    print(json.dumps(payload))

if __name__=='__main__': main()
