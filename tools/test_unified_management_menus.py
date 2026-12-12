#!/usr/bin/env python3
"""AChBot source-real server/plan menus and context cancellation on disposable SQL."""
from __future__ import annotations
import argparse
import json
import subprocess
from pathlib import Path
import database_fixture as owned

ROOT=Path(__file__).resolve().parents[1]
PHP=r'''<?php
error_reporting(E_ALL & ~E_DEPRECATED);
set_error_handler(static function($severity,$message,$file,$line) {
    if ($severity===E_DEPRECATED) return true;
    throw new ErrorException($message,0,$severity,$file,$line);
});
$root=$argv[1];$connection=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$connection->set_charset('utf8mb4');
require $root.'/messages/loader.php';
require_once $root.'/src/Purchase/Core.php';
require $root.'/src/Panel/ProviderAdmin.php';
require $root.'/src/Subscription/ServerDisplaySettings.php';
function achbotSupportsPanel($type) {return achbotSupportsProviderType($type);}
$events=[];$checks=0;
function sendMessage(...$args) {$GLOBALS['events'][]=$args;return (object)['ok'=>true];}
function alert(...$args) {$GLOBALS['events'][]=['alert',...$args];}
function yes($condition,$case) {
    if (!$condition) throw new RuntimeException($case);
    ++$GLOBALS['checks'];
}
function callbacks($markup) {
    $data=is_string($markup)?json_decode($markup,true):$markup;
    $all=[];
    foreach ($data['inline_keyboard']??[] as $row) {
        yes(is_array($row) && count($row)>0,'empty keyboard row');
        foreach ($row as $button) if (isset($button['callback_data'])) {
            yes(strlen($button['callback_data'])<=64,'callback length');
            $all[]=$button['callback_data'];
        }
    }
    return $all;
}
function containsAll($actual,$expected,$case) {yes(array_diff($expected,$actual)===[],$case);}
function noCallbacks($actual,$pattern,$case) {
    yes(!array_filter($actual,static fn($value)=>preg_match($pattern,$value)),$case);
}
$config=file_get_contents($root.'/config.php');
foreach ([
    ['function getServerConfigKeys(','function getServerListKeys('],
    ['function getServerListKeys(','function getCategoriesKeys('],
    ['function getPanelGroupKeys(','function getServerConfigKeys('],
    ['function getPlanDetailsKeys(','// BEGIN create user and admin get order detail'],
] as [$start,$end]) {
    $a=strpos($config,$start);$b=strpos($config,$end,$a);
    eval(str_replace('__DIR__',var_export($root,true),substr($config,$a,$b-$a)));
}
$buttonValues=achbotMessages('legacy_buttons');
$removeKeyboard=json_encode(['remove_keyboard'=>true]);$cancelKey=json_encode(['keyboard'=>[[$buttonValues['cancel']]]]);
$admin=9001;$from_id=$chat_id=9001;$message_id=10;
$connection->query("INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES
    (1,'Marzban',10,'mb','F',1,1),(2,'PG <title>',20,'pg','G',1,1),(3,'Retired',5,'old','',1,1)");
$connection->query("INSERT INTO server_config(id,panel_url,type,username,password) VALUES
    (1,'https://marzban.invalid','marzban','user','secret'),
    (2,'https://pg.invalid','pasarguard','',''),
    (3,'https://retired.invalid','retired','','')");
$connection->query("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date) VALUES
    (41,0,1,'MB plan',2592000,21474836480,1000,'Description',1,'1700000000'),
    (42,0,2,'PG plan',3456000,32212254720,2000,'Description',1,'1700000000'),
    (43,0,3,'Old plan',3456000,32212254720,2000,'Description',1,'1700000000'),
    (44,0,1,'Other retired plan',3456000,32212254720,2000,'Description',1,'1700000000')");
$list=callbacks(getServerListKeys());
yes(count(array_filter($list,static fn($value)=>$value==='addManagedServer'))===1,'one common server entry');
noCallbacks($list,'/^(?:addNewMarzbanPanel|pgConnections|pgAddConnection)$/','no connection hierarchy in main list');
containsAll($list,['showServerSettings1_0','showServerSettings2_0'],'server names open management');
foreach ([2] as $sid) {
    $keys=callbacks(getServerConfigKeys($sid,15));
    containsAll($keys,['editServerName'.$sid,'editServerFlag'.$sid,'editServerMax'.$sid,
        'editServerRemark'.$sid,'serverDisplay'.$sid,'plansList'.$sid,'newPlanForServer'.$sid,
        'wizwizdeleteserver'.$sid,'nextServerPage15'],'common server actions');
    noCallbacks($keys,'/^(?:pgConnections|addNewMarzbanPanel)$/','server settings do not divert to physical connection list');
}
$pg=callbacks(getServerConfigKeys(2));
containsAll($pg,['editPanelGroup2','pgRotateServerKey2'],'physical group shared; native groups only on plan');
noCallbacks($pg,'/^pgServerGroups/','PG server-native group selector retired');
noCallbacks($pg,'/^(?:changesServerLoginInfo|editSubLinks)/','PG omits Marzban-only credentials and backup-link synthesis');
$pg=callbacks(getPlanDetailsKeys(42));
containsAll($pg,['planDays42','planVolume42','wizwizplanname42',
    'wizwizplanrial42','wizwizplaneditdes42','pgPlanGroups42'],
    'PG keeps the existing editable product fields and native Groups');
noCallbacks($pg,'/^(?:marzbanHostSettings|changeCustom|editDestName|editServerNames|editSpiderX|editFlow|wizwizplanslimit|wizwizplansinobundid)/',
    'retired plan fields absent even when old row flags remain set');
yes(getPlanDetailsKeys(41)===null && getPlanDetailsKeys(999)===null &&
    getPlanDetailsKeys(43)===null && getPlanDetailsKeys(44)===null,
    'retired Marzban and unsupported plans have no management action');
$mb=callbacks(getServerConfigKeys(1));
containsAll($mb,['nextServerPage0'],'historical Marzban record retains safe navigation');
noCallbacks($mb,'/^(?:editPanelGroup|editServer|changesServerLoginInfo|editSubLinks|newPlanForServer|plansList)/',
    'retired Marzban record has no active provider administration');
// Shared physical-panel grouping is independent of native plan access and
// has a single provider-neutral administrator selector (not a PG server Group).
$connection->query("INSERT INTO setting(type,value) VALUES
    ('ACHBOT_PANEL_GROUP','Physical Marzban fixture'),
    ('ACHBOT_PANEL_GROUP','Physical PasarGuard fixture')");
$marzbanGroup=(int)$connection->query("SELECT id FROM setting
    WHERE type='ACHBOT_PANEL_GROUP' AND value='Physical Marzban fixture'")->fetch_row()[0];
$pgGroup=(int)$connection->query("SELECT id FROM setting
    WHERE type='ACHBOT_PANEL_GROUP' AND value='Physical PasarGuard fixture'")->fetch_row()[0];
yes($marzbanGroup>0 && $pgGroup>0 && $marzbanGroup!==$pgGroup,
    'two_distinct_manual_physical_panel_groups');
$connection->query("UPDATE server_info SET panel_group_id=$marzbanGroup WHERE id=1");
$connection->query("UPDATE server_info SET panel_group_id=$pgGroup WHERE id=2");
yes(achbotPanelGroup($connection,1)===null,
    'retired provider cannot acquire physical group identity');
yes(achbotPanelGroup($connection,2)['name']==='Physical PasarGuard fixture',
    'pasarguard_group_membership_is_visible');
yes(achbotPanelGroup($connection,3)===null,
    'unsupported_panel_cannot_acquire_shared_group_identity');
foreach ([2] as $sid) {
    $assigned=$sid===1?$marzbanGroup:$pgGroup;
    $groupMenu=callbacks(getPanelGroupKeys($sid));
    containsAll($groupMenu,[
        'setServerPanelGroup_'.$sid.'_'.$marzbanGroup,
        'setServerPanelGroup_'.$sid.'_'.$pgGroup,
        'setServerPanelGroup_'.$sid.'_0','showServerSettings'.$sid.'_0'],
        'shared_group_editor_lists_groups_none_and_back_'.$sid);
    noCallbacks($groupMenu,'/^selectNewPanelGroup_/',
        'existing_server_group_editor_cannot_start_new_server_'.$sid);
    noCallbacks($groupMenu,'/^pg(?:ServerGroups|PlanGroups)/',
        'logical_group_editor_never_edits_native_pg_entitlements_'.$sid);
    $serverKeyboard=json_decode(getServerConfigKeys($sid),true,64,JSON_THROW_ON_ERROR);
    $matched=array_values(array_filter(array_merge(...$serverKeyboard['inline_keyboard']),
        static fn($button)=>($button['callback_data']??'')==='editPanelGroup'.$sid));
    yes(count($matched)===1,'exactly_one_shared_group_editor_'.$sid);
    yes($matched[0]['text']===($sid===1?'Physical Marzban fixture':'Physical PasarGuard fixture'),
        'saved_group_name_visible_on_real_provider_server_'.$sid);
    $keys=callbacks($serverKeyboard);
    containsAll($keys,['editPanelGroup'.$sid],
        'provider_server_keyboard_keeps_shared_group_editor_'.$sid);
    noCallbacks($keys,'/^pgServerGroups/',
        'native_pg_server_group_stays_retired_on_both_providers_'.$sid);
}
// Retired wizard starts are inert and old group aliases are absent.
require_once $root.'/src/Admin/ManagementFlow.php';
$userInfo=['step'=>'none'];$text=null;
$botSource=file_get_contents($root.'/botRuntime.php');
foreach (['manageMarzbanPanelGroups','editMarzbanGroup','addMarzbanPanelGroup',
    'newMarzbanPanelGroup','deleteMarzbanPanelGroup_'] as $old) {
    yes(!str_contains($botSource,$old),'retired_group_route_absent_'.$old);
}
foreach (['pgConnections','pgAddConnection','pgNewServer2'] as $old) {
    $data=$old;
    yes(achbotHandleManagement()===false,'retired_management_start_inert_'.$old);
    yes(achbotAdminRequestCapability($old)===null,'retired_capability_absent_'.$old);
}
foreach (['managePanelGroups','addPanelGroup','newPanelGroup','deletePanelGroup_2',
    'editPanelGroup2','setServerPanelGroup_2_0'] as $current) {
    yes(achbotAdminRequestCapability($current)==='servers','current_group_capability_'.$current);
}
foreach (['pgServerGroups2','pgRotateKey10'] as $old) {
    $data=$old;$userInfo=['step'=>'none'];
    yes(achbotHandleProviderAdmin()===false,'retired_provider_route_inert_'.$old);
    yes(achbotAdminRequestCapability($old)===null,'retired_provider_capability_absent_'.$old);
}
$data='';
$groupManagement=callbacks(getPanelGroupsManagementKeys());
containsAll($groupManagement,[
    'deletePanelGroup_'.$marzbanGroup,
    'deletePanelGroup_'.$pgGroup,
    'addPanelGroup','serversSetting'],
    'shared_group_management_can_add_remove_and_return');
noCallbacks($groupManagement,'/^pgServerGroups/',
    'common_group_management_has_no_legacy_native_server_groups');
$unsupported=callbacks(getServerConfigKeys(3));
$missing=callbacks(getServerConfigKeys(999));
containsAll($unsupported,['nextServerPage0'],
    'unsupported_native_provider_still_has_safe_navigation');
containsAll($missing,['nextServerPage0'],
    'unknown_server_still_has_safe_navigation');
noCallbacks($unsupported,'/^(?:editPanelGroup|pgServerGroups|pgPlanGroups)/',
    'unsupported_provider_never_offers_logical_or_native_group_edit');
noCallbacks($missing,'/^(?:editPanelGroup|pgServerGroups|pgPlanGroups)/',
    'missing_server_never_offers_logical_or_native_group_edit');
noCallbacks($list,'/^switchLocationState/',
    'admin_server_listing_does_not_expose_retired_transfer_toggle');
$pgPlanKeyboard=callbacks(getPlanDetailsKeys(42));
containsAll($pgPlanKeyboard,['pgPlanGroups42'],
    'native_pg_groups_remain_plan_only_even_when_panel_group_assigned');
noCallbacks($pgPlanKeyboard,'/^editPanelGroup/',
    'physical_group_changes_never_start_from_pg_plan_access');
$before=$connection->query('SHOW CREATE TABLE server_info')->fetch_row()[1];
$userInfo=$connection->query('SELECT * FROM users WHERE userid=9001')->fetch_assoc();
$data='pgPlanGroups999';$text='';$events=[];
$update=(object)['update_id'=>98,'callback_query'=>(object)['data'=>$data,'from'=>(object)['id'=>9001],
    'message'=>(object)['message_id'=>10,'chat'=>(object)['id'=>9001,'type'=>'private']]]];
yes(achbotHandleProviderAdmin()===true,'unavailable_provider_request_consumed');
yes(count($events)===1 && $events[0][1]===null,'unavailable_provider_start_no_cancel_keyboard');
$data='';$text=null;

$events=[];achbotServerDisplayShow($connection,2);
yes(str_contains($events[0][0],'PG &lt;title&gt;') && !str_contains($events[0][0],'PG <title>') &&
    $events[0][2]==='HTML','display editor identifies and escapes the server');
foreach ([
    ['pg:groups:plan:42','planDays42'],
    ['pg:key:10:2','serverDisplay2'],
    ['pg:server:10','addManagedServer'],
    ['pg:connection','addManagedServer'],
] as $index=>[$step,$target]) {
    $stmt=$connection->prepare('UPDATE users SET step=?,temp=? WHERE userid=9001');
    $temporary='private-draft-not-echoed';$stmt->bind_param('ss',$step,$temporary);$stmt->execute();$stmt->close();
    $userInfo=$connection->query('SELECT * FROM users WHERE userid=9001')->fetch_assoc();
    $data='';$text=$buttonValues['cancel'];$events=[];
    $update=(object)['update_id'=>100+$index,'message'=>(object)[
        'message_id'=>10,'text'=>$buttonValues['cancel'],'from'=>(object)['id'=>9001],
        'chat'=>(object)['id'=>9001,'type'=>'private']]];
    yes(achbotHandleProviderAdmin()===true,'cancel is fully consumed');
    $current=$connection->query('SELECT step,temp FROM users WHERE userid=9001')->fetch_assoc();
    yes($current['step']==='none' && $current['temp']===null && $userInfo['step']==='none','cancel clears persisted and cached draft');
    yes(count($events)===2 && (json_decode($events[0][1],true)['remove_keyboard']??false)===true,
        'cancel removes reply keyboard with one response');
    containsAll(callbacks($events[1][1]),[$target],'cancel returns to edited object');
    yes(!str_contains(json_encode($events),'private-draft-not-echoed'),'cancel never echoes private state');
}
$connection->query("UPDATE users SET step='pg:groups:plan:42',isAdmin=0 WHERE userid=9002");
$from_id=$chat_id=9002;$userInfo=['step'=>'pg:groups:plan:42','isAdmin'=>1];$data='';$text=$buttonValues['cancel'];
$update=(object)['update_id'=>200,'message'=>(object)['message_id'=>10,'text'=>$buttonValues['cancel'],
    'from'=>(object)['id'=>9002],'chat'=>(object)['id'=>9002,'type'=>'private']]];
yes(achbotHandleProviderAdmin()===false,'revoked administrator can reach ordinary own-editor cancel');
yes($connection->query('SELECT step FROM users WHERE userid=9002')->fetch_row()[0]==='pg:groups:plan:42',
    'provider handler cannot mutate state after revocation');
$from_id=$chat_id=9001;$userInfo=['step'=>'pg:groups:plan:42','isAdmin'=>1];
$connection->query("UPDATE users SET step='protected-new-flow',temp='keep' WHERE userid=9001");
$update=(object)['update_id'=>201,'message'=>(object)['message_id'=>10,'text'=>$buttonValues['cancel'],
    'from'=>(object)['id'=>9001],'chat'=>(object)['id'=>9001,'type'=>'private']]];
yes(achbotHandleProviderAdmin()===true,'stale cancel consumed without generic fallthrough');
yes($connection->query('SELECT step FROM users WHERE userid=9001')->fetch_row()[0]==='protected-new-flow',
    'stale cancel preserves newer workflow');
$connection->query("UPDATE users SET step='pg:groups:plan:42' WHERE userid=9001");
$userInfo['step']='pg:groups:plan:42';
$update->message->from->id=1001;
yes(achbotHandleProviderAdmin()===true,'forged sender rejected');
yes($connection->query('SELECT step FROM users WHERE userid=9001')->fetch_row()[0]==='pg:groups:plan:42',
    'forged cancel makes no write');
yes($connection->query('SHOW CREATE TABLE server_info')->fetch_row()[1]===$before,'no schema mutation by menus or cancellation');

// Exact units: actual field editor callbacks, validation, persistence and
// displayed labels. The wizard uses this same parser for new plans.
$connection->query("UPDATE users SET step='none',temp=NULL WHERE userid=9001");
$from_id=$chat_id=9001;$admin=9001;
foreach ([
    ['Days','duration_seconds','۱۲ ساعت',43200,'12 ساعت'],
    ['Volume','volume_bytes','۵۰۰ MB',524288000,'500 مگابایت'],
] as $i=>[$suffix,$column,$value,$expected,$label]) {
    $userInfo=$connection->query('SELECT * FROM users WHERE userid=9001')->fetch_assoc();
    $data='plan'.$suffix.'42';$text=null;$events=[];
    $update=(object)['update_id'=>301+$i*10,'callback_query'=>(object)['data'=>$data,'from'=>(object)['id'=>9001],
        'message'=>(object)['message_id'=>10,'chat'=>(object)['id'=>9001,'type'=>'private']]]];
    yes(achbotHandleManagementFields()===true,'exact_plan_editor_open_'.$column);
    $userInfo=$connection->query('SELECT * FROM users WHERE userid=9001')->fetch_assoc();
    yes(str_starts_with($userInfo['step'],'achbotField|'),'exact_plan_editor_persisted_'.$column);
    $before=$connection->query("SELECT $column FROM server_plans WHERE id=42")->fetch_row()[0];
    $data='';$text='0';$events=[];
    $update=(object)['update_id'=>302+$i*10,'message'=>(object)['message_id'=>10,'text'=>$text,
        'from'=>(object)['id'=>9001],'chat'=>(object)['id'=>9001,'type'=>'private']]];
    yes(achbotHandleManagementFields()===true,'exact_plan_editor_rejects_zero_'.$column);
    yes($connection->query("SELECT $column FROM server_plans WHERE id=42")->fetch_row()[0]===$before,'invalid_unit_no_mutation_'.$column);
    $text=$value;$update->message->text=$value;$update->update_id++;$events=[];
    yes(achbotHandleManagementFields()===true,'exact_plan_editor_save_'.$column);
    yes((int)$connection->query("SELECT $column FROM server_plans WHERE id=42")->fetch_row()[0]===$expected,'exact_plan_editor_native_storage_'.$column);
    $persisted=$connection->query('SELECT step,temp FROM users WHERE userid=9001')->fetch_assoc();
    yes($persisted['step']==='none' && $persisted['temp']===null,'exact_plan_editor_closed_'.$column);
    yes(str_contains(json_encode(json_decode(getPlanDetailsKeys(42),true),JSON_UNESCAPED_UNICODE),$label),'exact_plan_editor_display_'.$column);
}
foreach ([['days','36 h',129600],['days','2',172800],['volume','512mb',536870912],
    ['volume','۲ گیگابایت',2147483648],['volume','1 GB',1073741824],['days','١٢ ساعت',43200]] as [$field,$input,$expected])
    yes(achbotPlanUnitInput($input,$field)===$expected,'exact_unit_input_'.$field);
foreach ([['days','0 h'],['days','1.5'],['days','999999999999999999999 h'],['days','1 MB'],
    ['volume','-1 MB'],['volume','1e3'],['volume','0 MB'],['volume','0.5 GB'],['volume','999999999999999999999 GB']] as [$field,$input]) {
    $bad=false;try {achbotPlanUnitInput($input,$field);} catch(RuntimeException $e) {$bad=$e->getMessage()==='management_input';}
    yes($bad,'invalid_exact_unit_input_'.$field);
}
yes(achbotUnitEncode(1073741824,'volume')===1 && achbotUnitEncode(86400,'days')===1 &&
    achbotUnitEncode(0,'volume')===0 && achbotUnitDecode('b:1073741824','volume')===null &&
    achbotUnitDecode('s:43200','days')===43200 && achbotUnitDecode('b:524288000','volume')===524288000,
    'canonical_exact_and_legacy_scalar_encodings');
foreach ([
    [1,'days',false,'1 روز'],['s:43200','days',false,'12 ساعت'],
    ['s:60','days',false,'1 دقیقه'],['s:1','days',false,'1 ثانیه'],
    [1,'volume',false,'1 گیگابایت'],[1,'volume',true,'1 گیگ'],
    ['b:1048576','volume',false,'1 مگابایت'],['b:1024','volume',false,'1 کیلوبایت'],
    ['b:1','volume',false,'1 بایت']
] as [$value,$field,$short,$expected])
    yes(achbotUnitLabel($value,$field,$short)===$expected,'exact_unit_literal_label_'.$field);
yes(achbotUnitTransitionLabel('b:524288000','b:536870912','volume')==='500 → 512 مگابایت',
    'same_unit_transition');
yes(achbotUnitTransitionLabel('s:43200',2,'days')==='12 ساعت → 2 روز',
    'mixed_unit_transition');
yes(achbotPlanUnitDisplay(['volume_bytes'=>0],'volume')===['state'=>'unlimited','display'=>''] &&
    achbotPlanUnit(['volume_bytes'=>0],'volume',true)===0 &&
    achbotPlanUnit(['volume_bytes'=>0],'volume')===null &&
    achbotPlanUnitDisplay([],'volume')===['state'=>'unknown','display'=>''],'zero_unlimited_distinct_from_unknown');
$old=['days'=>30,'volume'=>2];achbotPlanWizardNativeDraft($old);
yes($old===['duration_seconds'=>2592000,'volume_bytes'=>2147483648],'legacy_unissued_wizard_draft_preserved');

// Exercise the actual common locked read and both terminal operations.
// Cancellation intentionally accepts expired or changed-entity warnings.
function checkDeleteIntentParity(mysqli $db): array {
    $reports=[];
    $db->query("UPDATE users SET step='none',temp=NULL,isAdmin=1 WHERE userid=9002");
    $db->query("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','manager')");
    $actor=9002;$owner=9001;$key='ACHBOT_ADMIN_DELETE_INTENT:'.$actor;
    $nonce='0123456789abcdef';
    $stableState=static function() use($db) {
        $out=[];
        foreach (['users','server_info','server_config','server_plans'] as $table)
            $out[$table]=$db->query("SELECT * FROM $table ORDER BY id")->fetch_all(MYSQLI_ASSOC);
        return $out;
    };
    $read=static function() use($db,$key) {
        $q=$db->prepare('SELECT value FROM setting WHERE type=? ORDER BY id');
        $q->bind_param('s',$key);$q->execute();
        $rows=array_column($q->get_result()->fetch_all(MYSQLI_ASSOC),'value');$q->close();
        return $rows;
    };
    $normalize=static function(array $rows,int $issued,string $label): array {
        return array_map(static function($raw) use($issued,$label) {
            // Only the fixture-generated clock is normalized after the exact
            // persisted bytes have already been compared.
            return str_replace(['"issued":'.$issued.',','"issued":"'.$issued.'",'],
                ['"issued":"'.$label.'",','"issued":"'.$label.'-string",'],$raw);
        },$rows);
    };
    foreach ([true,false] as $strict) {
        mysqli_report($strict?MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT:MYSQLI_REPORT_OFF);
        foreach (['server'=>2,'plan'=>42] as $kind=>$id) {
            $digest=achbotAdminIntentEntityDigest($db,$kind,$id,false);
            yes(is_string($digest)&&strlen($digest)===64,'fixture_existing_entity_digest');
            foreach (['consume','cancel'] as $action) {
                $fn=$action==='consume'?'achbotAdminIntentConsumeLocked':'achbotAdminIntentCancelLocked';
                $cases=[
                    'valid','expired','future','bad_issued','changed_digest','missing_entity',
                    'wrong_version','wrong_actor','wrong_kind','wrong_id','wrong_nonce',
                    'wrong_message','old_source','missing_source','invalid_json','absent_row',
                    'duplicate_row','wrong_frame','foreign_sender','group_chat','other_editor',
                    'revoked_role','write_failure','caller_rollback',
                ];
                foreach ($cases as $case) {
                    $db->query("DELETE FROM setting WHERE type='$key'");
                    $db->query("UPDATE users SET step='none',temp=NULL WHERE userid=$actor");
                    $db->query("UPDATE setting SET value='manager' WHERE type='ADMIN_ROLE_9002'");
                    $target=$case==='missing_entity'?9999:$id;
                    $issued=time()+match($case){'expired'=>-1200,'future'=>1200,default=>-30};
                    $timeLabel=match($case){'expired'=>'expired','future'=>'future',default=>'valid'};
                    $intent=['version'=>1,'actor'=>$actor,'kind'=>$kind,'id'=>$target,
                        'nonce'=>$nonce,'message'=>77,'source'=>100,'issued'=>$issued,'digest'=>$digest];
                    $data='fixtureDelete'.$kind;$update=(object)['update_id'=>101,
                        'callback_query'=>(object)['data'=>$data,'from'=>(object)['id'=>$actor],
                            'message'=>(object)['message_id'=>77,'chat'=>(object)['id'=>$actor,'type'=>'private']]]];
                    $expected=null;
                    switch ($case) {
                        case 'wrong_version':$intent['version']=2;break;
                        case 'wrong_actor':$intent['actor']=9001;break;
                        case 'wrong_kind':$intent['kind']=$kind==='plan'?'server':'plan';break;
                        case 'wrong_id':$intent['id']=$target+1;break;
                        case 'wrong_nonce':$intent['nonce']='1111111111111111';break;
                        case 'wrong_message':$intent['message']=78;break;
                        case 'old_source':$intent['source']=101;break;
                        case 'missing_source':unset($intent['source']);break;
                        case 'bad_issued':$intent['issued']=(string)$issued;break;
                        case 'changed_digest':$intent['digest']=str_repeat('0',64);break;
                        case 'wrong_frame':$update->callback_query->data='different';break;
                        case 'foreign_sender':$update->callback_query->from->id=9001;break;
                        case 'group_chat':$update->callback_query->message->chat->type='group';break;
                        case 'other_editor':$db->query("UPDATE users SET step='other' WHERE userid=$actor");break;
                        case 'revoked_role':$db->query("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_9002'");break;
                    }
                    if (in_array($case,['wrong_frame','foreign_sender','group_chat'],true))
                        $expected='management_private_required';
                    elseif ($case==='other_editor') $expected='management_other_flow';
                    elseif ($case==='revoked_role') $expected='management_admin_required';
                    elseif ($case==='write_failure') $expected=$strict?'fixture intent write failure':'management_storage';
                    elseif (!in_array($case,['valid','caller_rollback','expired','future','bad_issued','changed_digest','missing_entity'],true) ||
                            ($action==='consume' && in_array($case,['expired','future','bad_issued','changed_digest','missing_entity'],true)))
                        $expected='management_stale';
                    $raw=$case==='invalid_json'?'not-json':json_encode($intent,JSON_THROW_ON_ERROR);
                    if ($case!=='absent_row') {
                        $q=$db->prepare('INSERT INTO setting(type,value) VALUES (?,?)');
                        $q->bind_param('ss',$key,$raw);$q->execute();
                        if ($case==='duplicate_row') $q->execute();
                        $q->close();
                    }
                    if ($case==='write_failure')
                        $db->query("CREATE TRIGGER fixture_intent_fail BEFORE UPDATE ON setting FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture intent write failure'");
                    $before=$read();$state=$stableState();$error=null;$errorClass=null;$inside=null;$replay=null;
                    try {
                        $db->begin_transaction();
                        try {
                            $fn($db,$actor,$owner,$kind,$target,$nonce,$update,$data);
                            $inside=$read();
                            yes($inside===['{}'],'intent_consumed_inside_caller_transaction');
                            if ($case==='caller_rollback') $db->rollback(); else $db->commit();
                        } catch (Throwable $e) {
                            $error=$e->getMessage();$errorClass=get_class($e);$db->rollback();
                        }
                        yes($error===$expected,'intent_expected_'.$kind.'_'.$action.'_'.$case.':'.(string)$error);
                        $after=$read();
                        yes($after===($expected!==null||$case==='caller_rollback'?$before:['{}']),
                            'intent_exact_persisted_state_'.$kind.'_'.$action.'_'.$case);
                        yes($stableState()===$state,'intent_does_not_mutate_entities_or_actors');
                        if ($expected===null && $case!=='caller_rollback') {
                            $db->begin_transaction();
                            try {$fn($db,$actor,$owner,$kind,$target,$nonce,$update,$data);}
                            catch(Throwable $e) {$replay=$e->getMessage();}
                            finally {$db->rollback();}
                            yes($replay==='management_stale' && $read()===['{}'],'intent_replay_rejected');
                        }
                        $name=($strict?'strict':'off').':'.$kind.':'.$action.':'.$case;
                        $reports[$name]=['before'=>$normalize($before,$issued,$timeLabel),
                            'inside'=>$inside,'after'=>$after===$before?'same_as_before':$normalize($after,$issued,$timeLabel),
                            'error'=>$error,'error_class'=>$errorClass,'replay'=>$replay,
                            'actor_and_entities_unchanged'=>true];
                    } finally {
                        if ($case==='write_failure') $db->query('DROP TRIGGER fixture_intent_fail');
                    }
                }
            }
        }
    }
    mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
    $db->query("DELETE FROM setting WHERE type IN ('$key','ADMIN_ROLE_9002')");
    return $reports;
}
$intentReports=checkDeleteIntentParity($connection);
echo json_encode(['complete'=>true,'checks'=>$checks,'network_calls'=>0,
    'database'=>'owned socket MariaDB','optional_011_missing_cancel_proven'=>true]+
    (($argv[4]??'')==='focused'?['focused'=>$intentReports]:[]),JSON_THROW_ON_ERROR);
'''

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--run-disposable',action='store_true',required=True)
    parser.add_argument('--report',type=Path)
    parser.add_argument('--focused-intent-report',action='store_true')
    args=parser.parse_args()
    with owned.owned_database(databases=(owned.NAMES[1],)) as (work,env):
        runner=work/'unified-management-menus.php'
        runner.write_text(PHP)
        result=subprocess.run(['php','-d','disable_functions=curl_init',str(runner),str(ROOT),
            str(work/'mysql.sock'),owned.NAMES[1], 'focused' if args.focused_intent_report else 'ordinary'],env=env,capture_output=True,text=True,timeout=45)
        if result.returncode:
            raise RuntimeError(result.stdout[-1500:]+'\n'+result.stderr[-3500:])
        report=json.loads(result.stdout)
    if args.report:args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))

if __name__=='__main__':main()
