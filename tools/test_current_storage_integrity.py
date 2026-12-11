#!/usr/bin/env python3
"""Disposable proof of current-schema backup/restore integrity.

This is a fixture using only the canonical schema and synthetic persisted data.
"""
import argparse
import json
from pathlib import Path
import subprocess
import database_fixture as owned

ROOT=Path(__file__).resolve().parents[1]
SEED="""
INSERT INTO setting(id,type,value) VALUES (71,'ACHBOT_PANEL_GROUP','Physical fixture'),
 (72,'PAYMENT_KEYS','{"manualUsdtRateToman":"100000","usdtAgentRateToman":"200000","smsApiHorizonHours":"12","manualUsdtWallet":"historical-unscoped","tronwallet":"historical-tron","unclassifiedFixture":"keep"}'),
 (73,'ACHBOT_ADMIN_PAYMENT_KEYS_SOURCE','{"version":1,"last_update_id":701,"actor_id":9001,"field_versions":{"manualUsdtRateToman":701,"usdtAgentRateToman":700,"smsApiHorizonHours":699,"previouslyEditableFixture":698}}'),
 (75,'FIXTURE_UNCLASSIFIED_SETTING','{"keep":"unchanged"}');
INSERT INTO server_config(id,panel_url,type,username,password,sub_links,provider_connection_id,provider_instance_key,provider_version,provider_enabled)
 VALUES(3,'https://fixture.invalid','pasarguard','fixture','fixture-key','fixture-sub',3,REPEAT('a',32),'5.5.1',1);
INSERT INTO server_info(id,title,ucount,remark,flag,panel_group_id,active) VALUES(3,'fixture','100','fixture','',71,1);
INSERT INTO server_categories(id,title,parent,active) VALUES(5,'fixture',0,1);
INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
 VALUES(7,5,3,'fixture',2592000,2147483648,100,'fixture',1,'fixture','[1,2]');
INSERT INTO orders_list(id,userid,token,fileid,server_id,remark,uuid,expire_date,link,amount,status,date,provider_effect_id,provider_remote_user_id,provider_remote_created_at)
 VALUES(19,1001,'fixture-token',7,3,'fixture-account','fixture-credential',1900000000,'["vless://fixture"]',100,1,'1700000000',21,17,'2026-10-26T05:00:00Z');
INSERT INTO increase_order(id,userid,server_id,remark,amount,date,volume,day) VALUES(22,'1001',3,'fixture-account',100,'1700000000',2,NULL);
INSERT INTO pays(id,hash_id,user_id,type,price,request_date,state,description,admins_messages,approved_by)
 VALUES(23,'fixture-payment',1001,'INCREASE_WALLET',100,1700000000,'paid','original receipt text','original staff receipt',9001);
INSERT INTO payment_attempts(id,pay_row_id,provider,quote_amount,quote_currency,stage,review_notice_claim_token,evidence_review_sent_at,evidence_projection_checked_at)
 VALUES(24,23,'bank_transfer',100,'toman','done',REPEAT('b',32),'2026-10-26 05:01:00','2026-10-26 05:02:00');
UPDATE users SET wallet=-100 WHERE userid=1001;
INSERT INTO wallet_entries(id,source_kind,source_ref,leg,user_row_id,userid,delta_toman,balance_before,balance_after,actor_userid,created_at)
 SELECT 25,'opening','fixture-opening',1,id,userid,-100,0,-100,9001,'2026-10-26 05:00:00' FROM users WHERE userid=1001;
INSERT INTO service_effects(id,source_kind,source_ref,actor_userid,ordinal,operation_id,target_server_id,target_group_id,target_key,endpoint_sha256,plan_id,remote_username,requested_expire,requested_bytes,request_sha256,state,order_id,provider_snapshot,provider_reference_id,provider_connection_id,provider_remote_user_id,provider_remote_created_at,provider_operation_marker,provider_entitlement_snapshot,provider_state)
 VALUES(21,'admin_bulk','fixture-source',9001,1,REPEAT('c',32),3,71,'pg:fixture',REPEAT('d',64),7,'fixture-account',1900000000,2147483648,REPEAT('e',64),'applied',19,'{"provider":"marzban","historical_origin":"fixture"}',21,3,17,'2026-10-26T05:00:00Z','fixture-original-marker','{"fixture":"original entitlement"}','linked');
INSERT INTO service_plan_changes(id,lock_key,source_order_id,plan_id,server_id,provider,state,intent_json)
 VALUES(26,CONCAT('achbot-plan-',LEFT(SHA2('pg:21',256),40)),19,7,3,'pasarguard','completed','{"fixture":"original sealed evidence"}');
"""
PHP=r"""<?php
mysqli_report($argv[4]==='strict'?MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT:MYSQLI_REPORT_OFF);
require $argv[1].'/src/Purchase/Core.php';
require $argv[1].'/src/Subscription/GiftBatch.php';
require $argv[1].'/src/Subscription/PhysicalService.php';
$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
function yes($v,$case) {if(!$v)throw new RuntimeException($case);}
yes(achbotListPanelGroups($db)===[['id'=>71,'name'=>'Physical fixture']],'group_id');
yes(achbotPanelGroup($db,3)===['id'=>71,'name'=>'Physical fixture'],'group_member');
yes(!achbotDeletePanelGroupRecord($db,71),'group_in_use');
$id=achbotCreatePanelGroupRecord($db,'new group '.$argv[4]);
yes(is_int($id)&&$id>0,'group_create');
yes(achbotDeletePanelGroupRecord($db,$id),'group_delete');
$o=achbotGiftOrder($db,19);
$prior=['id'=>19,'userid'=>1001,'server_id'=>3,'inbound_id'=>0,'fileid'=>7,'status'=>1,'expire_date'=>1900000000,'remark'=>'fixture-account','uuid'=>'fixture-credential'];
yes($o===$prior,'sealed_reference_encoding');
yes(achbotGiftReferenceProof([$o])['references_sha256']===hash('sha256',json_encode([$prior],JSON_THROW_ON_ERROR)),'sealed_reference_digest');
$plan=['id'=>7,'server_id'=>3,'provider_group_ids'=>'[1,2]'];
yes(achbotPhysicalPlanFingerprint($plan)===hash('sha256',json_encode([7,3,0,'[1,2]'],JSON_THROW_ON_ERROR)),'sealed_plan_fingerprint');
echo 'PASS';
"""
SPAM_PHP=r"""<?php
namespace AchBotSpamFixture {
    function time(){return $GLOBALS['fixtureNow'];}
    function strtotime($text){return \strtotime($text,time());}
}
namespace {
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
$root=$argv[1];
$connection=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
require $root.'/tools/source_scan.php';
eval('namespace AchBotSpamFixture;'.achbotExtractFunction($root.'/config.php','checkSpam'));
date_default_timezone_set('UTC');
$fixtureNow=1800000000;$admin=9001;$from_id=1001;
function yes($ok,$case){if(!$ok)throw new RuntimeException($case);}
function readSpam(){
    global $connection,$from_id;
    $s=$connection->prepare('SELECT spam_info FROM users WHERE userid=?');
    $s->bind_param('i',$from_id);$s->execute();
    return $s->get_result()->fetch_assoc()['spam_info'];
}
function testSpam($case,$initial,$expected,$result=null,$absent=false,$noWrite=false){
    global $connection,$from_id,$userInfo;
    $raw=is_array($initial)?json_encode($initial):$initial;
    $s=$connection->prepare('UPDATE users SET spam_info=? WHERE userid=?');
    $s->bind_param('si',$raw,$from_id);$s->execute();
    $userInfo=$absent?null:['spam_info'=>$raw];
    yes(\AchBotSpamFixture\checkSpam()===$result,$case.':result');
    $saved=readSpam();
    if($noWrite)yes($saved===$raw,$case.':exact');
    else yes(json_decode($saved,true)==$expected,$case.':state');
}
$n=$fixtureNow;
testSpam('empty',null,['date'=>$n+60,'count'=>1]);
testSpam('live',['date'=>$n-60,'count'=>50,'banned'=>$n+1],null,$n+1,false,true);
testSpam('boundary',['date'=>$n-60,'count'=>50,'banned'=>$n],null,$n,false,true);
testSpam('expired',['date'=>$n-1,'count'=>50,'banned'=>$n-1],['date'=>$n+60,'count'=>1]);
testSpam('window',['date'=>$n,'count'=>48,'banned'=>$n-1],['date'=>$n,'count'=>49]);
testSpam('threshold',['date'=>$n,'count'=>49,'banned'=>$n-1],['date'=>$n,'count'=>50,'banned'=>$n+86400]);
testSpam('new_ban',['date'=>$n,'count'=>50,'banned'=>$n+86400],null,$n+86400,false,true);
testSpam('extra',['date'=>$n-1,'count'=>50,'banned'=>$n-1,'unknown'=>'original'],
    ['date'=>$n+60,'count'=>1,'banned'=>$n-1,'unknown'=>'original']);
testSpam('old_type',['date'=>$n-1,'count'=>50,'banned'=>(string)($n-1)],
    ['date'=>$n+60,'count'=>1,'banned'=>(string)($n-1)]);
testSpam('malformed','{old',['date'=>$n+60,'count'=>1]);
testSpam('absent',['date'=>$n-1,'count'=>50,'banned'=>$n-1],null,null,true,true);
$from_id=$admin;
testSpam('admin',['date'=>$n-1,'count'=>50,'banned'=>$n-1],null,null,false,true);
echo 'PASS';
}
"""
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-disposable',action='store_true',required=True)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    checks=[]
    with owned.owned_database() as (work,env):
        source=owned.NAMES[0]; archive=owned.NAMES[1]; target=archive
        cli=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),'-uroot','--batch','--skip-column-names','--raw']
        def sql(query,db=source):
            return subprocess.check_output(cli+[db,'-e',query],env=env,text=True,timeout=30).rstrip('\n')
        def execute(data,db=source):
            return subprocess.run(cli+[db],input=data,text=True,env=env,capture_output=True,check=True,timeout=45)
        execute(SEED)
        sql('ALTER TABLE setting AUTO_INCREMENT=1000; ALTER TABLE orders_list AUTO_INCREMENT=1000')
        dump=subprocess.check_output(['mariadb-dump','--no-defaults','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),'-uroot','--single-transaction','--hex-blob',source],env=env,timeout=60)
        sql('DROP DATABASE '+archive+'; CREATE DATABASE '+archive+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
        execute(dump.decode(),archive)
        tables=sql('SHOW TABLES').splitlines()
        def columns(db,t):
            return [l.split('\t')[0] for l in sql("SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='"+db+"' AND TABLE_NAME='"+t+"' ORDER BY ORDINAL_POSITION",db).splitlines()]
        def rows(db,t,cols):
            # Ordered, binary-safe exact values with distinct NULLs.
            expressions=','.join('IFNULL(HEX(CAST(`'+c+'` AS BINARY)),\'NULL\')' for c in cols)
            return sorted(sql('SELECT '+expressions+' FROM `'+t+'`',db).splitlines())
        def counters(db):
            return dict(line.split('\t') for line in sql(
                "SELECT TABLE_NAME,AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA='"+db+"' AND AUTO_INCREMENT IS NOT NULL",db).splitlines())
        original_counters=counters(source)
        original={t:rows(source,t,columns(source,t)) for t in tables}
        assert all(rows(archive,t,columns(source,t))==original[t] for t in tables)
        assert counters(archive)==original_counters
        checks.append('complete_source_dump_restores_original_evidence')
        assert sql('SHOW TABLES',archive).splitlines()==tables
        assert all(columns(archive,t)==columns(source,t) for t in tables)
        assert all(rows(source,t,columns(source,t))==original[t] for t in tables)
        checks.append('all_current_table_values_and_generated_columns_preserved')
        assert counters(source)==original_counters==counters(archive)
        assert int(original_counters['setting'])>=1000 and int(original_counters['orders_list'])>=1000
        checks.append('identity_allocation_counters_preserved')
        # SQL FK checks are not retroactive after enabling them. Verify
        # all declared relationships explicitly, including composite
        # references and SQL's nullable child semantics.
        fks={}
        for line in sql("SELECT TABLE_NAME,CONSTRAINT_NAME,COLUMN_NAME,REFERENCED_TABLE_NAME,REFERENCED_COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA='"+target+"' AND REFERENCED_TABLE_NAME IS NOT NULL ORDER BY TABLE_NAME,CONSTRAINT_NAME,ORDINAL_POSITION",target).splitlines():
            table,name,col,ref,refcol=line.split('\t')
            fks.setdefault((table,name,ref),[]).append((col,refcol))
        assert fks
        for (table,name,ref),pairs in fks.items():
            on=' AND '.join('c.`'+col+'`=p.`'+refcol+'`' for col,refcol in pairs)
            present=' AND '.join('c.`'+col+'` IS NOT NULL' for col,_ in pairs)
            assert sql('SELECT COUNT(*) FROM `'+table+'` c WHERE '+present+' AND NOT EXISTS (SELECT 1 FROM `'+ref+'` p WHERE '+on+')',target)=='0',name
        checks.append('all_declared_foreign_key_relationships_verified')
        script=work/'storage_integrity.php';script.write_text(PHP)
        for mode in ('strict','off'):
            p=subprocess.run(['php',str(script),str(ROOT),str(work/'mysql.sock'),target,mode],env=env,capture_output=True,text=True,timeout=30)
            assert p.returncode==0 and p.stdout=='PASS',(mode,p.stdout,p.stderr)
            checks.append(mode+':current_groups_and_original_sealed_identity')
        script=work/'spam_integrity.php';script.write_text(SPAM_PHP)
        p=subprocess.run(['php',str(script),str(ROOT),str(work/'mysql.sock'),target],
            env=env,capture_output=True,text=True,timeout=30)
        assert p.returncode==0 and p.stdout=='PASS',(p.stdout,p.stderr)
        checks.append('expired_spam_state_compacts_without_policy_change')

    result={'complete':True,'status':'PASS','checks':checks,'scenarios':[case for case in checks if ':' not in case],'cases':len(checks),'tables':len(tables),'installed_mutations':0}
    if args.report:args.report.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
if __name__=='__main__':main()
