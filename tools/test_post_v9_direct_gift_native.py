#!/usr/bin/env python3
"""Actual direct bot route + native adapters on owned loopback/socket fixtures.

No installed tenant, real provider, Telegram or financial operation is used.
The existing direct-gift suite supplies the unmodified route extraction and
wizard harness; its synthetic Marzban edit is replaced with the real facade.
"""
from __future__ import annotations
import argparse
import copy
import contextlib
import io
from datetime import datetime
import json
from pathlib import Path
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import provider_storage_fixture as storage
import operational_report_fixture as reports
import database_fixture as owned
import direct_gift_fixture as direct
import retired_panel_http_fixture as physical
import test_post_v9_pasarguard_client as pg

ROOT=Path(__file__).resolve().parents[1]


class NativePayloadPanel(physical.Panel):
    def route(self):
        if self.command!='PUT':return super().route()
        raw=self.rfile.read(int(self.headers.get('Content-Length','0')))
        self.server.put_payloads.append(json.loads(raw))
        stream=self.rfile;self.rfile=io.BytesIO(raw)
        try:return super().route()
        finally:self.rfile=stream


@contextlib.contextmanager
def traced_panels():
    # Observe exact wire bytes while retaining the existing HTTP fixture.
    original=physical.Panel;physical.Panel=NativePayloadPanel
    try:
        with physical.panels() as values:
            values[0].put_payloads=[];values[1].put_payloads=[]
            yield values
    finally:physical.Panel=original


def native_driver(stage):
    php=direct.PHP
    start=php.index('function editMarzbanConfig(')
    end=php.index("require_once __DIR__.'/src/Purchase/Core.php';",start)
    php=php[:start]+php[end:]
    php=php.replace("if (PHP_SAPI !== 'cli') exit(3);", "if (PHP_SAPI !== 'cli') exit(3);\ndefine('ACHBOT_PG_TEST_LOOPBACK',true);")
    (stage/'driver.php').write_text(php)


def call(work,env,stage,**spec):
    proc=subprocess.run(physical.php_args(stage,'driver.php')+[json.dumps(spec)],
        cwd=stage,env={**env,'ACHBOT_DIRECT_DB':direct.DB,
        'ACHBOT_DIRECT_SOCKET':str(work/'mysql.sock'),
        'ACHBOT_DIRECT_LOG':str(stage/'effects.jsonl'),
        'http_proxy':'','https_proxy':'','all_proxy':'',
        'no_proxy':'127.0.0.1,localhost'},capture_output=True,text=True,timeout=38)
    direct.ensure(proc.returncode==0,'Actual native direct PHP failed: '+
        repr((proc.returncode,proc.stdout[-700:],proc.stderr[-700:])))
    direct.ensure(all(secret not in proc.stderr for secret in
        ['fixture-password','fixture-private-key',direct.SECRET]),'Private diagnostic leak')
    return json.loads(proc.stdout)


def prepare_wizard(work,env,stage,days,update=500,message=50,actor=9001,sid=2,require_volume=True):
    for spec in [dict(kind='callback',update_id=update,message_id=message,text='giftToUser'+str(sid)),
                 dict(kind='message',update_id=update+1,message_id=message+1,text='fixture-user'),
                 dict(kind='message',update_id=update+2,message_id=message+2,text=str(days))]:
        call(work,env,stage,actor=actor,**spec)
    step=direct.q(work,env,'SELECT step FROM users WHERE userid='+str(actor))
    if require_volume:assert step.startswith('achbotDirectGiftVolume:'),step
    return dict(kind='message',actor=actor,update_id=update+3,message_id=message+3)

def wizard(work,env,stage,days,volume,update=500,message=50):
    final=prepare_wizard(work,env,stage,days,update,message,require_volume=False)
    return call(work,env,stage,text=str(volume),**final)


def zero_expiry_case(work,env,stage,server,url_pg,checks,observations):
    direct.reset(work,env)
    direct.q(work,env,'DELETE FROM service_effects')
    direct.q(work,env,storage.connection(2,1,url_pg))
    server.user=copy.deepcopy(pg.USER);server.user.update(username='fixture-user',expire=0)
    server.trace=[];server.write_count=0;server.mode='ok'
    direct.q(work,env,storage.identity(1,91,1,url_pg,17,
        '2026-10-26T05:00:00.123456Z','fixture-user',pg.MARKER,
        dict(data_limit=2147483648,expire=0,group_ids=[2,5],status='active')))
    before_money=direct.q(work,env,'SELECT userid,wallet FROM users ORDER BY id;SELECT * FROM pays ORDER BY id')
    result=wizard(work,env,stage,0,1024)
    journal=direct.rows(work,env,'SOURCE');marker=direct.rows(work,env,'ACCOUNT')
    name='pasarguard_zero_expiry_quota_held'
    ok=(len(journal)==1 and journal[0]['state']=='review' and len(marker)==1 and
        marker[0]['state']=='review' and server.write_count==0 and
        direct.q(work,env,'SELECT expire_date FROM orders_list WHERE id=91')==str(direct.OLD_EXPIRY) and
        direct.q(work,env,'SELECT userid,wallet FROM users ORDER BY id;SELECT * FROM pays ORDER BY id')==before_money)
    observations.append(dict(scenario=name,passed=ok,actual=dict(journal=journal,writes=server.write_count,events=result['events'])))
    if ok:checks.append(name)
    call(work,env,stage,kind='message',update_id=503,message_id=53,text='1024')
    ok=server.write_count==0
    observations.append(dict(scenario=name+'_replay',passed=ok,actual=dict(writes=server.write_count)))
    if ok:checks.append(name+'_replay')


def claim_safety_cases(work,env,stage,server,url_pg,checks,observations):
    """Exercise actual Native route with independent PHP and MariaDB sessions."""
    q=lambda sql:direct.q(work,env,sql)
    source=lambda:direct.rows(work,env,'SOURCE')
    account=lambda:direct.rows(work,env,'ACCOUNT')
    created='2026-10-26T05:00:00.123456Z'
    def seed(alias=False):
        q("DELETE FROM payment_followup_attempts; DELETE FROM payment_followup_intents WHERE body_source_intent_id IS NOT NULL; DELETE FROM payment_followup_intents; "
          "DELETE FROM setting WHERE type='ACHBOT_SERVICE_ORIGIN:92'; "
          "UPDATE orders_list SET userid=1001,notif=1 WHERE id=91")
        direct.reset(work,env)
        q('DELETE FROM service_effects')
        q(storage.connection(2,1,url_pg))
        q("INSERT INTO setting(type,value) SELECT 'ADMIN_ROLE_9002','manager' WHERE NOT EXISTS "
          "(SELECT 1 FROM setting WHERE type='ADMIN_ROLE_9002')")
        server.user=copy.deepcopy(pg.USER);server.user.update(username='fixture-user',expire=direct.OLD_EXPIRY)
        server.trace=[];server.write_count=0;server.mode='ok'
        q(storage.identity(1,91,1,url_pg,17,created,'fixture-user',pg.MARKER,
            dict(data_limit=2147483648,expire=direct.OLD_EXPIRY,group_ids=[2,5],status='active')))
        if alias:
            q("INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES(4,'Alias',5,'fixture','',1,1) "
              "ON DUPLICATE KEY UPDATE active=1,state=1")
            q(storage.connection(4,1,url_pg))
            q("INSERT INTO orders_list(id,userid,token,transid,fileid,server_id,remark,uuid,expire_date,link,amount,status,date,"
              "provider_effect_id,provider_remote_user_id,provider_remote_created_at) "
              "SELECT 92,userid,'alias-token','alias',0,4,remark,'alias-uuid',expire_date,link,0,1,date,"
              "provider_effect_id,provider_remote_user_id,provider_remote_created_at FROM orders_list WHERE id=91")
            # Persist the current external-import reference contract, not a
            # migration or a second originating physical account.
            origin=dict(version=1,kind='external_import',order_id=92,owner_userid=1001,
                actor_userid=9002,provider='pasarguard',server_id=4,remark='fixture-user',
                proof_sha256='c'*64,native_identity=dict(remote_user_id=17,
                    remote_created_at=created,remote_username='fixture-user'),
                capacity_reserved=False,provider_account_id=1)
            q("INSERT INTO setting(type,value) VALUES('ACHBOT_SERVICE_ORIGIN:92',"+
              storage.text(json.dumps(origin,separators=(',',':')))+")")
    def passed(name):
        checks.append(name);observations.append(dict(scenario=name,passed=True))
    def money():
        return q('SELECT userid,wallet FROM users ORDER BY id; SELECT * FROM pays ORDER BY id; SELECT * FROM wallet_entries ORDER BY id')
    def prepare(actor=9001,sid=2,update=500,message=50):
        return prepare_wizard(work,env,stage,0,update,message,actor,sid)
    def finish(spec,**extra):
        return call(work,env,stage,**spec,text='1024',**extra)
    def wait_for(predicate,why,timeout=12):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if predicate():return
            time.sleep(.02)
        raise AssertionError(why)
    def row_lock_wait():
        for sql in ['SELECT COUNT(*) FROM information_schema.INNODB_LOCK_WAITS',
                    "SELECT COUNT(*) FROM information_schema.INNODB_TRX WHERE trx_state='LOCK WAIT'",
                    "SHOW GLOBAL STATUS LIKE 'Innodb_row_lock_current_waits'"]:
            try:
                raw=q(sql).split()
                if raw and raw[-1].isdigit() and int(raw[-1])>0:return True
            except RuntimeError:continue
        return False
    def race(first_spec,second_spec,alias):
        gates={k:stage/('current-claim-'+k) for k in
               ['pause_ready','release_commit','post_commit_ready','release_effect','second_begin']}
        for path in gates.values():path.unlink(missing_ok=True)
        first_step=q('SELECT step FROM users WHERE userid=9001')
        with ThreadPoolExecutor(max_workers=2) as pool:
            try:
                first=pool.submit(finish,first_spec,mode='pause_claim_commit',**{k:str(v) for k,v in gates.items()})
                wait_for(gates['pause_ready'].exists,'claim did not reach pre-commit gate')
                assert not source() and not account() and server.write_count==0
                second_extra=dict(mode='probe_second_started',second_begin=str(gates['second_begin']))
                if not alias:second_extra['stale_step']=first_step
                second=pool.submit(finish,second_spec,**second_extra)
                wait_for(gates['second_begin'].exists,'second PHP transaction did not start')
                wait_for(row_lock_wait,'no real InnoDB row-lock wait observed')
                gates['release_commit'].write_text('go')
                wait_for(gates['post_commit_ready'].exists,'first claim did not commit')
                loser=second.result(timeout=25)
                assert len(source())==len(account())==1 and source()[0]['state']=='pending'
                assert server.write_count==0
                if alias:
                    assert any('انتظار' in event for event in loser['events']),loser
                    assert q('SELECT step FROM users WHERE userid=9002')=='none'
                gates['release_effect'].write_text('go')
                winner=first.result(timeout=25)
                assert len(source())==len(account())==1 and source()[0]['state']=='completed'
                assert account()[0]['state']=='completed' and server.write_count==1,winner
                if alias:assert source()[0]['reference_ids']==[91,92]
            finally:
                gates['release_commit'].write_text('go');gates['release_effect'].write_text('go')

    seed();initial=money();final=prepare()
    q('UPDATE orders_list SET userid=9002 WHERE id=91')
    rejected=finish(final)
    assert not source() and not account() and server.write_count==0
    assert not any('✅' in e for e in rejected['events']) and money()==initial
    passed('changed_recipient_before_current_claim_no_effect')

    seed();initial=money();final=prepare()
    race(final,final,False)
    assert money()==initial
    passed('same_authenticated_source_concurrent_current_claim_one_native_effect')

    for isolation in ('REPEATABLE READ','READ COMMITTED'):
        q('SET GLOBAL TRANSACTION ISOLATION LEVEL '+isolation)
        try:
            seed(alias=True);initial=money()
            assert q('SELECT @@tx_isolation').replace('-',' ')==isolation
            first=prepare();second=prepare(9002,4,600,60)
            race(first,second,True)
            assert money()==initial
            passed('aliased_admin_claim_lockwait_'+isolation.lower().replace(' ','_'))
        finally:q('SET GLOBAL TRANSACTION ISOLATION LEVEL REPEATABLE READ')

    seed(alias=True);initial=money()
    first=prepare();second=prepare(9002,4,600,60)
    server.mode='write_lost'
    finish(first)
    assert len(source())==len(account())==1 and account()[0]['state']=='review'
    count=server.write_count
    held=finish(second)
    assert count==1 and server.write_count==count and len(source())==len(account())==1
    assert account()[0]['state']=='review' and money()==initial
    assert not any('✅' in e for e in held['events'])
    passed('unresolved_native_write_hold_blocks_other_logical_order_admin')

    seed();initial=money();first=prepare();finish(first)
    assert server.write_count==1 and account()[0]['state']=='completed'
    finish(first)
    assert server.write_count==1 and len(source())==1
    second=prepare(update=600,message=60);finish(second)
    assert server.write_count==2 and len(source())==2 and len(account())==1
    assert all(row['state']=='completed' for row in source()) and money()==initial
    passed('completed_marker_reusable_only_after_distinct_authorized_wizard')

    for name,table,operation in [('step','users','UPDATE'),('journal','setting','INSERT')]:
        seed();initial=money();final=prepare()
        before=q('SELECT step FROM users WHERE userid=9001')
        q("CREATE TRIGGER fixture_direct_abort BEFORE "+operation+" ON "+table+
          " FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture claim abort'")
        try:
            rejected=finish(final)
            assert not source() and not account() and server.write_count==0
            assert q('SELECT step FROM users WHERE userid=9001')==before and money()==initial
            assert not any('✅' in e for e in rejected['events'])
        finally:q('DROP TRIGGER fixture_direct_abort')
        passed('direct_gift_'+name+'_sql_failure_atomic_no_native_dispatch')

def main():
    p=argparse.ArgumentParser();p.add_argument('--run-disposable',action='store_true',required=True)
    p.add_argument('--report',type=Path);args=p.parse_args()
    checks=[];observations=[]
    with owned.owned_database(databases=(direct.DB,)) as (work,env),pg.panel() as (server,url_pg):
        stage=direct.setup(work,env);native_driver(stage)
        for provider in ['pasarguard']:
            cases=[
                ('combined',2,1024,0),('days_only',2,0,0),('volume_only',0,1024,0),
                ('volume_stale_local_future',0,1024,100),
                ('volume_stale_local_past',0,1024,-100),
                ('days_stale_local_future',2,0,2000000),
                ('combined_stale_local_future',2,1024,2000000)]
            negative=['native_identity_drift','readback_unverified','write_lost','scheduled_reset']
            negative+=['unlimited_time','unlimited_volume']
            cases += [(name,2,1024,0) for name in negative]
            for name,days,volume,local_delta in cases:
                direct.q(work,env,'DELETE FROM payment_followup_attempts; DELETE FROM payment_followup_intents WHERE body_source_intent_id IS NOT NULL; DELETE FROM payment_followup_intents')
                direct.reset(work,env)
                local_expire=direct.OLD_EXPIRY+local_delta
                direct.q(work,env,'UPDATE orders_list SET expire_date='+str(local_expire)+',notif=1 WHERE id=91')
                direct.q(work,env,'DELETE FROM service_effects')
                direct.q(work,env,storage.connection(2,1,url_pg))
                server.user=copy.deepcopy(pg.USER);server.user['username']='fixture-user'
                server.user['expire']=direct.OLD_EXPIRY
                server.trace=[];server.write_count=0;server.mode='ok'
                direct.q(work,env,storage.identity(1,91,1,url_pg,17,
                    '2026-10-26T05:00:00.123456Z','fixture-user',pg.MARKER,
                    dict(data_limit=2147483648,expire=direct.OLD_EXPIRY,group_ids=[2,5],status='active')))
                if name in negative:
                    server.mode={'native_identity_drift':'foreign_created',
                        'readback_unverified':'modify_lie'}.get(name,name)
                    if name=='unlimited_time':server.user['expire']=None;server.mode='ok'
                    elif name=='unlimited_volume':server.user['data_limit']=None;server.mode='ok'
                before_money=direct.q(work,env,'SELECT userid,wallet FROM users ORDER BY id;SELECT * FROM pays ORDER BY id')
                result=wizard(work,env,stage,days,volume)
                journals=direct.rows(work,env,'SOURCE');markers=direct.rows(work,env,'ACCOUNT')
                native_user=server.user
                writes=server.write_count
                expected_expire=direct.OLD_EXPIRY+days*86400
                expected_local=local_expire
                expected_bytes=2147483648+(volume//1024)*1073741824
                actual=dict(state=journals[0]['state'] if journals else None,
                    review_reason=journals[0].get('review_reason') if journals else None,
                    writes=writes,native_expire=native_user['expire'],native_bytes=native_user['data_limit'],
                    local_expire=direct.q(work,env,'SELECT expire_date FROM orders_list WHERE id=91'),
                    notif=direct.q(work,env,'SELECT notif FROM orders_list WHERE id=91'),
                    trace=server.trace,
                    events=result['events'])
                # Native PG encodes expiry as an ISO timestamp on writes.
                native_expire=(int(datetime.fromisoformat(native_user['expire'].replace('Z','+00:00')).timestamp())
                    if isinstance(native_user['expire'],str) else native_user['expire'])
                ok=(actual['state']=='completed' and writes==1 and native_expire==expected_expire and
                    native_user['data_limit']==expected_bytes and actual['local_expire']==str(expected_local) and
                    markers[0]['state']=='completed' and direct.q(work,env,
                    'SELECT userid,wallet FROM users ORDER BY id;SELECT * FROM pays ORDER BY id')==before_money and
                    ('fixture-password' not in json.dumps(journals)) and
                    ('fixture-private-key' not in json.dumps(journals)))
                if days:ok=ok and journals[0].get('before_expire')==direct.OLD_EXPIRY
                else:ok=ok and actual['notif']=='1'
                if name in negative:
                    expected_writes=1 if name in ['readback_lost','readback_unverified','write_lost'] else 0
                    ok=(actual['state']=='review' and markers[0]['state']=='review' and
                        writes==expected_writes and actual['local_expire']==str(local_expire) and
                        not any('✅' in event for event in result['events']) and
                        direct.q(work,env,'SELECT userid,wallet FROM users ORDER BY id;SELECT * FROM pays ORDER BY id')==before_money)
                scenario=provider+'_'+name
                observations.append(dict(scenario=scenario,passed=ok,actual=actual))
                if ok:checks.append(scenario)
                # An authenticated replay must never dispatch a second PUT.
                replay=call(work,env,stage,kind='message',update_id=503,message_id=53,text=str(volume))
                current_writes=server.write_count
                replay_ok=current_writes==writes
                observations.append(dict(scenario=scenario+'_replay',passed=replay_ok,actual=dict(writes=current_writes)))
                if replay_ok:checks.append(scenario+'_replay')
                if name in negative:
                    wizard(work,env,stage,days,volume,update=600,message=60)
                    hold_writes=server.write_count
                    hold_ok=hold_writes==writes and len(direct.rows(work,env,'SOURCE'))==1
                    observations.append(dict(scenario=scenario+'_new_source_hold',passed=hold_ok,actual=dict(writes=hold_writes)))
                    if hold_ok:checks.append(scenario+'_new_source_hold')
        zero_expiry_case(work,env,stage,server,url_pg,checks,observations)
        claim_safety_cases(work,env,stage,server,url_pg,checks,observations)
    report=dict(complete=len(checks)==len(observations),cases=len(checks),scenarios=checks,
        observations=observations,actual_bot_route=True,actual_native_adapters=True,
        owned_mariadb_only=True,loopback_only=True,real_provider_requests=0,production_operations=0,
        pasarguard_zero_expiry_semantics_preserved='pasarguard_zero_expiry_quota_held' in checks)
    if args.report:args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(dict(complete=report['complete'],cases=len(checks),
        failed=[x for x in observations if not x['passed']]),ensure_ascii=False,indent=2))
    if not report['complete']:raise SystemExit(1)


if __name__=='__main__':main()
