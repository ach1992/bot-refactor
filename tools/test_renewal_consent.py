#!/usr/bin/env python3
"""Exact subscription consent facts, adjacent migration and real local transitions."""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path
import database_fixture as owned

ROOT=owned.ROOT
DB=owned.NAMES[1]
CLOCK="TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',UTC_TIMESTAMP(6))"
DRIVER=r'''<?php
declare(strict_types=1);
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');$db->query("SET time_zone='+05:30'");
require_once $root.'/src/Subscription/PhysicalService.php';
$s=json_decode($argv[4],true,512,JSON_THROW_ON_ERROR);
try {
    if ($s['op']==='migration') {
        $m=require $root.'/update/migration.php';
        $out=$m['inspect']($db);
        if (!empty($s['apply'])) {$m['apply']($db);$out=[$out,$m['inspect']($db)];}
    } elseif ($s['op']==='service_advance') {
        // Exercise the actual shared SQL transition in this +05:30
        // session without creating a second finalizer or Native effect.
        require_once $root.'/src/Services/Execution.php';
        $db->begin_transaction();
        try {
            $id=(int)$s['id'];
            $row=achbotProviderRow($db,'SELECT stage FROM service_operations WHERE id=? FOR UPDATE','i',[$id]);
            if ($row['stage']!=='applied') throw new RuntimeException('fixture_service_stage');
            achbotServiceExecutionAdvanceLocked($db,$id,'completed');
            $out=achbotProviderRow($db,'SELECT successful_at_us FROM service_operations WHERE id=?','i',[$id]);
            if (!empty($s['rollback'])) $db->rollback();else $db->commit();
        } catch(Throwable $e) {$db->rollback();throw $e;}
    } elseif ($s['op']==='fact') {
        $o=$s['row'];
        $out=[achbotRenewConsentCurrentFact($o),achbotRenewConsentContinuousFact($o,$s['from'],$s['now'])];
    } else {
        $db->begin_transaction();
        try {
            $id=(int)$s['id'];
            if ($s['op']==='toggle')
                $out=achbotRenewConsentToggleLocked($db,$id,$s['owner'],$s['current']);
            elseif ($s['op']==='transfer') {
                $row=$db->query("SELECT * FROM orders_list WHERE id=$id FOR UPDATE")->fetch_assoc();
                $out=achbotPhysicalUpdateOrders($db,[$row],$s['server'],$s['plan'],$s['clear']);
            } else throw new InvalidArgumentException('fixture_op');
            if (!empty($s['rollback'])) $db->rollback();else $db->commit();
        } catch(Throwable $e) {$db->rollback();throw $e;}
    }
} catch(Throwable $e) {$out=['error'=>$e->getMessage()];}
echo json_encode($out,JSON_THROW_ON_ERROR);
'''

def fixture(w,env):
    driver=w/'consent.php';driver.write_text(DRIVER)
    def call(op,**kw):
        p=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**kw))],env=env,capture_output=True,text=True,timeout=35)
        assert p.returncode==0 and not p.stderr.strip(),(op,p.stdout,p.stderr)
        return json.loads(p.stdout)
    def sql(q):return owned.sql_command(w,env,"SET time_zone='+00:00';"+q,DB).strip()
    return call,sql

def seed(sql):
    sql("""INSERT INTO orders_list(id,userid,token,fileid,server_id,remark,uuid,expire_date,link,amount,status,date,autoRenew)
        VALUES (91,1001,'fixture',2,1,'one','fixture-one',1700000000,'',100,1,'2025-01-01','on'),
        (92,1001,'fixture',2,1,'two','fixture-two',1700000000,'',100,1,'2025-01-01','off'),
        (93,1001,'fixture',2,1,'old','fixture-old',1700000000,'',100,0,'2025-01-01','on'),
        (94,1001,'fixture',2,1,'unknown','fixture-four',1700000000,'',100,1,'2025-01-01',NULL)""")

def state(sql,id):
    raw=sql(f'SELECT status,autoRenew,auto_renew_since_us,auto_renew_start_known FROM orders_list WHERE id={id}').split('\t')
    return dict(status=int(raw[0]),autoRenew=None if raw[1]=='NULL' else raw[1],
        auto_renew_since_us=None if raw[2]=='NULL' else int(raw[2]),auto_renew_start_known=int(raw[3]))

def verify():
    cases=[]
    with tempfile.TemporaryDirectory(prefix='renewal-consent-predecessor-') as tmp:
        old=Path(tmp)/'prior.sql'
        old.write_bytes(subprocess.check_output(['git','show','v0.18.3:database/current-schema.sql'],cwd=ROOT))
        with owned.owned_database(old,databases=(DB,),seed_sql=owned.seed_at_revision('v0.18.3')) as (w,env):
            call,sql=fixture(w,env);seed(sql)
            original=sql('SELECT * FROM orders_list ORDER BY id')
            sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('old-clock',1001,'INCREASE_WALLET',100,1700000000,'expired')")
            # A migrated historical completed service is not assigned a
            # fictitious completion time. Preserve every original field.
            payload=json.dumps({'request':{'order_id':0,'server_id':2}},separators=(',',':'))
            import hashlib
            digest=hashlib.sha256(payload.encode()).hexdigest()
            for stage in ('completed','cancelled'):
                sql(f"INSERT INTO service_operations(command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at) VALUES ('checkout','old-{stage}',1,1001,'BUY','{payload}','{digest}',0,'{stage}','2025-01-01','2025-01-02')")
            service_columns=owned.surviving_table_columns(w,env,DB,'service_operations',set())
            original_services=owned.table_value_projection(w,env,DB,'service_operations',service_columns)
            checksum=sql('CHECKSUM TABLE users,wallet_entries')
            pay_columns=owned.surviving_table_columns(w,env,DB,'pays',set())
            old_pays=owned.table_value_projection(w,env,DB,'pays',pay_columns)
            before=int(sql('SELECT '+CLOCK))
            assert call('migration',apply=True)==['before','after']
            after=int(sql('SELECT '+CLOCK))
            assert state(sql,91)['auto_renew_start_known']==0
            baseline=state(sql,91)['auto_renew_since_us']
            assert before<=baseline<=after
            for id in (92,93,94):
                assert state(sql,id)['auto_renew_since_us'] is None
            migrated=sql('SELECT * FROM orders_list ORDER BY id')
            assert ['\t'.join(row.split('\t')[:-2]) for row in migrated.splitlines()]==original.splitlines()
            assert sql('CHECKSUM TABLE users,wallet_entries')==checksum
            assert owned.table_value_projection(w,env,DB,'pays',pay_columns)==old_pays
            assert sql("SELECT CONCAT(local_transition_known,':',IFNULL(local_expired_at_us,'NULL'),':',IFNULL(local_declined_at_us,'NULL')) FROM pays WHERE hash_id='old-clock'")=='0:NULL:NULL'
            sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('new-clock',1001,'INCREASE_WALLET',100,1700000000,'pending')")
            assert sql("SELECT local_transition_known FROM pays WHERE hash_id='new-clock'")=='1'
            assert owned.table_value_projection(w,env,DB,'service_operations',service_columns)==original_services
            assert sql('SELECT COUNT(*) FROM service_operations WHERE successful_at_us IS NULL')=='2'
            assert call('fact',row=state(sql,91),**{'from':baseline-1,'now':after})==[True,None]
            assert call('fact',row=state(sql,91),**{'from':baseline,'now':after})==[True,True]
            ddl={table:owned.normalized_create_table(sql('SHOW CREATE TABLE '+table).split('\t',1)[1])
                for table in ('orders_list','service_operations','pays','payment_attempts')}
    with owned.owned_database(databases=(DB,)) as (w,env):
        call,sql=fixture(w,env);seed(sql)
        assert call('migration')=='after'
        assert {table:owned.normalized_create_table(sql('SHOW CREATE TABLE '+table).split('\t',1)[1])
            for table in ddl}==ddl
        cases.append('migration_observed_baseline_and_fresh_schema')
        # The full-success clock is written only with completed stage;
        # compare UTC under a non-UTC SQL session and force rollback.
        sql(f"INSERT INTO service_operations(id,command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at) VALUES (991,'checkout','clock-fixture',1,1001,'BUY','{payload}','{digest}',0,'applied','2025-01-01','2025-01-02')")
        low=int(sql('SELECT '+CLOCK))
        rolled=call('service_advance',id=991,rollback=True)['successful_at_us']
        assert low<=int(rolled)<=int(sql('SELECT '+CLOCK))
        assert sql("SELECT CONCAT(stage,':',IFNULL(successful_at_us,'NULL')) FROM service_operations WHERE id=991")=='applied:NULL'
        low=int(sql('SELECT '+CLOCK))
        success=int(call('service_advance',id=991)['successful_at_us'])
        assert low<=success<=int(sql('SELECT '+CLOCK))
        assert sql("SELECT CONCAT(stage,':',successful_at_us) FROM service_operations WHERE id=991")==f'completed:{success}'
        assert 'error' in call('service_advance',id=991)
        assert int(sql('SELECT successful_at_us FROM service_operations WHERE id=991'))==success
        cases.append('service_success_clock_utc_and_rollback')
        def fact(row,anchor,now=200):return call('fact',row=row,**{'from':anchor,'now':now})
        known=dict(status=1,autoRenew='on',auto_renew_since_us=100,auto_renew_start_known=1)
        assert fact(known,99)==[True,False]
        assert fact(known,100)==[True,True]
        assert fact(known,101)==[True,True]
        assert fact(known,201)==[True,None]
        assert fact(dict(known,auto_renew_since_us='100'),100)==[True,True]
        for missing in (None,True,'1e2','0100',201):
            assert fact(dict(known,auto_renew_since_us=missing),100)==[True,None]
        assert fact(dict(known,auto_renew_start_known=0),99)==[True,None]
        assert fact(dict(known,auto_renew_start_known=0),100)==[True,True]
        assert fact(dict(known,autoRenew=None),100)==[None,None]
        assert fact(dict(known,status=None),100)==[None,None]
        assert fact(dict(known,status=0),100)==[False,False]
        assert fact(dict(known,autoRenew='off'),100)==[False,False]
        cases.append('continuous_fact_exact_boundary_and_unknown')
        def toggle(id,current,owner=1001,**kw):return call('toggle',id=id,current=current,owner=owner,**kw)
        original=state(sql,92)
        assert 'error' in toggle(92,'off',owner=9001)
        assert 'error' in toggle(92,'on')
        assert 'error' in toggle(93,'on')
        assert toggle(92,'off',rollback=True)=='on'
        assert state(sql,92)==original
        before=int(sql('SELECT '+CLOCK))
        assert toggle(92,'off')=='on'
        after=int(sql('SELECT '+CLOCK))
        first=state(sql,92)
        assert before<=first['auto_renew_since_us']<=after and first['auto_renew_start_known']==1
        assert 'error' in toggle(92,'off') and state(sql,92)==first
        cases.append('toggle_owner_cas_and_transaction_rollback')
        other=state(sql,91)
        assert toggle(92,'on')=='off'
        assert state(sql,92)==original
        assert toggle(92,'off')=='on'
        second=state(sql,92)
        assert second['auto_renew_since_us']>first['auto_renew_since_us']
        assert state(sql,91)==other
        assert fact(second,first['auto_renew_since_us'],int(sql('SELECT '+CLOCK)))==[True,False]
        cases.append('re_enable_new_interval_and_independent_reference')
        assert call('transfer',id=92,server=2,plan=3,clear=False)==1
        assert state(sql,92)==second
        assert call('transfer',id=92,server=2,plan=4,clear=True,rollback=True)==1
        assert state(sql,92)==second
        assert call('transfer',id=92,server=2,plan=4,clear=True)==1
        assert state(sql,92)==original and state(sql,91)==other
        cases.append('ordinary_change_preserves_and_clear_ends_interval')
    return dict(status='PASS',complete=True,scenarios=cases,cases=len(cases),external_requests=0,production_mutations=0)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--run-disposable',action='store_true',required=True)
    p.add_argument('--report',type=Path)
    args=p.parse_args()
    result=verify()
    if args.report:args.report.write_text(json.dumps(result))
    print(json.dumps(result))
