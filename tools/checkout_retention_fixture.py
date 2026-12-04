"""Source-real original standard draft writer for storage-history fixtures.

Only used inside the existing owned socket-only database. All positive
benchmark rows pass the production insert/pin/seal path; negative histories
are explicitly changed after creation. No Native or Telegram calls.
"""
from pathlib import Path
import json
import subprocess

ROOT=Path(__file__).resolve().parents[1]
CATALOG_SQL="""INSERT INTO server_categories(id,title,parent,active) VALUES (1,'Fixture category',0,1);
INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (2,'Fixture server','1000000','fixture','',1,1);
INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled)
VALUES (2,'https://fixture.invalid','pasarguard','fixture','fixture',2,REPEAT('a',32),'5.5.1',1);
INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
VALUES (7,1,2,'Fixture plan',2592000,2147483648,100,'description',1,'fixture','[1]');
INSERT INTO setting(type,value) VALUES ('BOT_STATES','{"sellState":"on","walletState":"on","remark":"digits","agencyState":"off","plandelkhahState":"on","gbPrice":10,"dayPrice":20,"individualExistence":"on","renewAccountState":"on","increaseTimeState":"on","increaseVolumeState":"on"}');"""
DRIVER=r'''<?php
declare(strict_types=1);
$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);$db->set_charset('utf8mb4');
$root=$argv[1];$mode=$argv[4];$GLOBALS['admin']=9001;
require_once $root.'/src/Finance/CheckoutAdmission.php';
require_once $root.'/src/Panel/ProviderRuntime.php';
require_once $root.'/src/Diagnostics/EventLog.php';
$states=achbotPayUxCurrentStatesLocked($db);
function seedDraft(mysqli $db,int $uid,string $hash,?int $id,array $states,int $planId=7): int {
    $row=achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$uid]);
    $stamp=time();
    // The original standard writer stores the actual quoted price. Long
    // historical payload is not fabricated in this source-real workload.
    $description='fixture-original-name';
    $plan=achbotProviderRow($db,'SELECT * FROM server_plans WHERE id=?','i',[$planId]);
    if (!$plan) throw new RuntimeException('fixture_original_plan_missing');
    $price=achbotStandardPurchasePrice($row,$states,$planId,2,(int)$plan['price'],1,$uid,9001);
    $stmt=$db->prepare("INSERT INTO pays(id,hash_id,description,user_id,type,plan_id,server_id,volume,day,price,request_date,state,agent_bought)
        VALUES (?,?,?,?,'BUY_SUB',?,2,0,0,?,?,'pending',0)");
    $stmt->bind_param('issiiii',$id,$hash,$description,$uid,$planId,$price,$stamp);
    $id=achbotPayUxInsertDraft($db,$uid,$stmt,achbotAgencyQuotePolicy($row,$states,$planId,2),false,
        $plan,$states);
    $stmt->close();if ($id<=0) throw new RuntimeException('fixture_original_draft_writer');
    return $id;
}
if ($mode==='single') {
    $id=seedDraft($db,(int)$argv[5],$argv[6],(int)$argv[7],$states,(int)($argv[8]??7));
    echo json_encode(['id'=>$id],JSON_THROW_ON_ERROR);
} else {
    $n=(int)$argv[5];$ids=[];
    for ($i=1;$i<=$n;$i++) $ids[]=seedDraft($db,100000+$i,'expired-'.$i,null,$states);
    echo json_encode(['count'=>count($ids),'first'=>$ids[0],'last'=>end($ids)],JSON_THROW_ON_ERROR);
}
'''
def run(w,env,db,*args):
    driver=w/'checkout-retention-seed.php'
    driver.write_text(DRIVER)
    result=subprocess.run(['php',str(driver),str(ROOT),str(w/'mysql.sock'),db,*map(str,args)],
        env=env,capture_output=True,text=True,timeout=480)
    assert result.returncode==0,(result.stdout[-3000:],result.stderr[-4000:])
    return json.loads(result.stdout)
