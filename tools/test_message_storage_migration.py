#!/usr/bin/env python3
"""Actual v0.16.1 writer -> current representation on a private SQL fixture."""
from __future__ import annotations
import argparse
import gzip
import json
from pathlib import Path
import subprocess
import tarfile
import shutil
import zipfile
import tempfile
import time

import database_fixture as owned
from message_281_schema_plan import statements
from test_current_automatic_backup import DRIVER as BACKUP_DRIVER

ROOT=Path(__file__).resolve().parents[1]
BASE='5a24af8a000b5c717b5e8bc6b93658f757e6eb88'
DB=owned.NAMES[0]
FIXTURE_KEY='SyntheticMessageMigrationFixtureKey2026'
PHP=r'''<?php
declare(strict_types=1);
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
$root=$argv[1];$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');$db->query("SET SESSION time_zone='+00:00'");
$GLOBALS['telegramWebhookSecret']='SyntheticMessageMigrationFixtureKey2026';
$GLOBALS['admin']=9001;$GLOBALS['botState']=['rewardChannel'=>'@fixture_report'];
require_once $root.'/messages/loader.php';
require_once $root.'/src/Finance/OperationalReports.php';
require_once $root.'/src/Finance/OperationalRetention.php';
require_once $root.'/src/Finance/ServiceDelivery.php';
require_once $root.'/src/Finance/DeliveryRetention.php';
require_once $root.'/src/Finance/ServiceConversionFacts.php';
$wire=0;$unknown=false;$rejected=false;
function check($ok,string $label): void {if (!$ok) throw new RuntimeException($label);}
function sendMessage($text,$keys,$mode,$to) {
    global $wire,$unknown,$rejected;
    ++$wire;
    if ($rejected) return (object)['ok'=>false,'error_code'=>400,'description'=>'Bad Request: invalid request'];
    return $unknown?(object)['ok'=>false]:fixtureMessageAck($to,10000+$wire);
}
function reportFacts(mysqli $db): array {
    // Match the existing promotion/advertising report page contract.
    $facts=[];$cursor=0;
    do {
        $q=achbotProviderStatement($db,'SELECT '.achbotServiceConversionColumns().' FROM service_operations o'.
            achbotServiceConversionJoins().' WHERE o.id>? ORDER BY o.id LIMIT 500','i',[$cursor]);
        try {$page=$q->get_result()->fetch_all(MYSQLI_ASSOC);} finally {$q->close();}
        foreach (achbotServiceConversionRetainedPage($db,$page) as $r) {
            $facts[]=achbotServiceConversionFacts($r,achbotServiceConversionQuote($r));$cursor=(int)$r['id'];
        }
    } while (count($page)===500);
    return $facts;
}
function originalFollowup(mysqli $db,array $r): array {
    $pay=$r['pay_row_id']===null?null:['id'=>(int)$r['pay_row_id']];
    if (achbotFollowupRetentionMarker($r)) {
        check(achbotFollowupRetainedValidLocked($db,$r),'fixture_original_compact:'.$r['id'].':'.substr($r['sealed_payload'],0,7));
        if (str_starts_with($r['sealed_payload'],'achfr1:')) return ['proof'=>$r['sealed_payload']];
        $v=achbotFollowupDuplicateRetainedEvidence($db,$r,str_starts_with($r['sealed_payload'],'achfs1:'),false);
        check($v!==null,'fixture_original_duplicate');
        return $v;
    }
    $event=null;
    $packet=function_exists('achbotPaymentEvidencePlainMarker')?
        achbotFollowupDecodePacket($db,$pay,$r,$r['pay_fingerprint'],$event):
        achbotFollowupDecodePacket($pay,$r,$r['pay_fingerprint'],$event);
    check($packet!==null,'fixture_original_followup:'.$r['id'].':'.$r['stage'].':'.substr($r['sealed_payload'],0,7).':'.($r['body_source_intent_id']??'root'));
    return ['event'=>$event,'content'=>$packet];
}
function originalDelivery(array $d): array {
    if (achbotDeliveryRetainedMarker($d)) {
        $p=achbotDeliveryRetainedDecode($d);check($p!==null,'fixture_original_delivery_compact');
        return $p;
    }
    if (function_exists('achbotServiceDeliveryOpenOriginal'))
        $body=achbotServiceDeliveryOpenOriginal($d,$d['effect_id']!==null);
    else $body=achbotPaymentEvidenceUnprotect(achbotServiceDeliveryPurpose((int)$d['service_operation_id'],
        (int)$d['ordinal'],(int)$d['effect_id'],(int)$d['order_id']),$d['sealed_payload']);
    check(is_array($body),'fixture_original_delivery');
    return ['binding'=>$body['binding'],'parts'=>$body['parts']];
}
function evidence(mysqli $db): array {
    $result=[];
    foreach (['payment_followup_intents','payment_delivery_intents'] as $table) {
        // Use the same native typed MySQLi row reader as the actual
        // maintenance/dispatch paths. Nonprepared query rows can stringify
        // numeric source IDs and give a false compact-binding mismatch.
        $q=achbotProviderStatement($db,'SELECT * FROM '.$table.' ORDER BY id');
        try {
            foreach ($q->get_result() as $r) {
                $body=$table==='payment_followup_intents'?originalFollowup($db,$r):originalDelivery($r);
                unset($r['sealed_payload'],$r['body_source_intent_id']);
                $result[$table][]=hash('sha256',json_encode([$r,$body],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE));
            }
        } finally {$q->close();}
    }
    return ['originals'=>$result,'conversion'=>reportFacts($db)];
}
if ($argv[4]==='seed') {
    // All full originals are written by the actual previous runtime.
    $db->query("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','manager'),('ADMIN_NOTIFY_9002','on')");
    $events=(int)($argv[5]??60);
    for ($i=1;$i<=$events;++$i) {
        $db->begin_transaction();
        $body=str_repeat('گزارش عملیات آزمایشی '.$i.' ',30);
        $page=str_repeat('جزئیات '.$i.' ',50);
        // The optional volume rehearsal uses varied exact byte lengths and
        // per-event content, not repeated copies of one encrypted packet.
        if ($events>60) {
            $body=str_repeat('گزارش عملیات آزمایشی '.$i.' ',10+$i%60).hash('sha256','event:'.$i);
            $page=str_repeat('جزئیات '.$i.' ',10+$i%100).hash('sha256','page:'.$i);
        }
        achbotOperationalReportStageLocked($db,'migration:'.$i,1001,9002,'orders',$body,
            '{"inline_keyboard":[]}',[$page]);
        $db->commit();
        if ($events>60 && $i>4 && $i%4!==0) check(achbotOperationalReportDispatch($db,'migration:'.$i),'scale_original_dispatch');
    }
    $rows=$db->query("SELECT id FROM payment_followup_intents WHERE operational_ref='migration:1' ORDER BY id")->fetch_all(MYSQLI_ASSOC);
    check(achbotFollowupDispatchOne($db,(int)$rows[0]['id'])==='acknowledged','fixture_old_ack');
    $unknown=true;
    check(achbotFollowupDispatchOne($db,(int)$rows[1]['id'])==='unknown','fixture_old_unknown');
    $unknown=false;
    // A real original terminal duplicate must survive conversion of its
    // earlier full root, with the original authenticated journal intact.
    check(achbotOperationalReportDispatch($db,'migration:2'),'fixture_old_terminal_dispatch');
    $rootRow=achbotProviderRow($db,"SELECT * FROM payment_followup_intents WHERE operational_ref='migration:2'
        AND stage='operational_report_p1' ORDER BY id LIMIT 1");
    $duplicate=achbotProviderRow($db,"SELECT * FROM payment_followup_intents WHERE operational_ref='migration:2'
        AND stage='operational_report_p1' AND id>? ORDER BY id LIMIT 1",'i',[(int)$rootRow['id']]);
    $name=achbotFollowupLeaseName($db,$duplicate);
    check((int)achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS held','s',[$name])['held']===1,'fixture_old_duplicate_lease');
    try {
        $db->begin_transaction();
        $proof=achbotOperationalRetentionFactLocked($db,$duplicate,time()+86400,true);
        check($proof['eligible'] && achbotOperationalRetentionFactLocked($db,$duplicate,time()+86400,false)===$proof,
            'fixture_old_duplicate_retention');
        $db->commit();
    } finally {achbotProviderRow($db,'SELECT RELEASE_LOCK(?)','s',[$name]);}
    // Original committed claim, known rejection, and terminal Wallet proof.
    $claimed=achbotProviderRow($db,"SELECT * FROM payment_followup_intents WHERE operational_ref='migration:3' ORDER BY id LIMIT 1");
    $db->begin_transaction();
    $claim=achbotFollowupAttemptClaimLocked($db,$claimed,0,null,achbotFollowupDefaultWire($claimed));
    check($claim['status']==='claimed','fixture_old_claim');$db->commit();
    $denied=achbotProviderRow($db,"SELECT id FROM payment_followup_intents WHERE operational_ref='migration:4' ORDER BY id LIMIT 1");
    $rejected=true;
    check(achbotFollowupDispatchOne($db,(int)$denied['id'])==='rejected','fixture_old_rejection');
    $rejected=false;
    require_once $root.'/src/Wallet/Ledger.php';
    require_once $root.'/src/Finance/WalletReports.php';
    $db->begin_transaction();
    $entry=achbotWalletApplyLocked($db,1001,'admin_adjustment','migration-wallet',1,100,9001);
    achbotWalletReportStageLocked($db,$entry['id'],9001);$db->commit();
    $wallet=achbotProviderRow($db,'SELECT * FROM payment_followup_intents WHERE wallet_entry_id=? ORDER BY id LIMIT 1','i',[$entry['id']]);
    check(achbotFollowupDispatchOne($db,(int)$wallet['id'])==='acknowledged','fixture_old_wallet_ack');
    $wallet=achbotProviderRow($db,'SELECT * FROM payment_followup_intents WHERE id=?','i',[(int)$wallet['id']]);
    $name=achbotFollowupLeaseName($db,$wallet);
    check((int)achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS held','s',[$name])['held']===1,'fixture_old_wallet_lease');
    try {
        $db->begin_transaction();
        $proof=achbotFollowupRetentionFactLocked($db,$wallet,time()+86400,true);
        check($proof['eligible'] && achbotFollowupRetentionFactLocked($db,$wallet,time()+86400,false)===$proof,
            'fixture_old_wallet_retention');
        $db->commit();
    } finally {achbotProviderRow($db,'SELECT RELEASE_LOCK(?)','s',[$name]);}
    // Distinguish the typed confidential receipt from ordinary photo and
    // customer notifications. The fixture never redeems a real code.
    $db->query("INSERT INTO pays(id,hash_id,user_id,type,price,request_date,state)
        VALUES(100,'fixture-gift',1001,'INCREASE_WALLET',100,1700000000,'have_sent'),
              (101,'fixture-photo',1001,'INCREASE_WALLET',100,1700000000,'have_sent')");
    $db->begin_transaction();
    foreach ([9001,9002] as $staff) {
        achbotFollowupStoreLocked($db,100,null,'receipt_admitted','receipt_notice','send',(string)$staff,null,
            str_repeat('a',64),['text'=>'Synthetic redeemable code: FIXTURE_ONLY_GIFT_CODE','keys'=>null,'mode'=>'HTML']);
        achbotFollowupStoreLocked($db,101,null,'receipt_admitted','receipt_notice','send',(string)$staff,null,
            str_repeat('b',64),['text'=>str_repeat('ordinary receipt ',25),'keys'=>null,'mode'=>'HTML','photo'=>'fixture-file']);
    }
    $db->commit();
    // Real delivery storage/journal functions, with a synthetic original
    // binding at the storage boundary (no provider or financial effect).
    for ($i=1;$i<=3;++$i) {
        $quote=['request'=>['kind'=>'RENEW','quantity'=>1,'order_id'=>10+$i,'server_id'=>3,'price'=>0],'target'=>[]];
        $serialized=achbotServiceJson($quote);$sha=hash('sha256',$serialized);
        $q=achbotProviderStatement($db,"INSERT INTO service_operations(id,command_kind,command_ref,user_row_id,userid,
            kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at)
            SELECT ?,'checkout',?,id,userid,'RENEW',?,?,0,'completed',NOW(6),NOW(6) FROM users WHERE userid=1001",
            'isss',[$i,'migration-'.$i,$serialized,$sha]);$q->close();
        $b=['v'=>2,'service_id'=>$i,'quote_sha256'=>$sha,'ordinal'=>1,'user_id'=>1001,'effect_id'=>null,
            'order_id'=>10+$i,'server_id'=>3,'native_operation'=>null,'native_target_key'=>null,
            'account_effect_id'=>1,'audit_id'=>$i,'intent_sha256'=>str_repeat('c',64),'result_sha256'=>str_repeat('d',64)];
        $packet=['kind'=>'text','uid'=>1001,'text'=>str_repeat('original renewal notice '.$i.' ',45),
            'mode'=>'HTML','keys'=>'{"inline_keyboard":[]}'];
        // The pre-keyboard journal writer emitted precisely these four
        // text fields; the v0.16.1 storage writer still accepts them.
        if ($i===3) {unset($packet['keys']);$packet['mode']='plain';}
        $db->begin_transaction();$id=achbotServiceDeliveryInsertBindingLocked($db,$b,$packet);$db->commit();
        if ($i===2) {
            $db->begin_transaction();
            $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=? FOR UPDATE','i',[$id]);
            $p=achbotProviderRow($db,'SELECT *,1 AS due FROM payment_delivery_parts WHERE intent_id=? FOR UPDATE','i',[$id]);
            $claim=achbotDeliveryPartClaimLocked($db,$d,$p);$db->commit();
            $db->begin_transaction();
            $r=achbotDeliveryPartFinishLocked($db,$id,$claim['token'],['result'=>'acknowledged','code'=>null,
                'retry_after'=>null,'ack'=>['chat_id'=>1001,'message_id'=>55]]);$db->commit();
            check($r['state']==='acknowledged','fixture_old_delivery_ack');
            $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=?','i',[$id]);
            $journal=achbotDeliveryRetentionHistoryLocked($db,$d);
            check($journal!==null,'fixture_old_delivery_history');
            $proof='achdr1:'.achbotPaymentEvidenceProtect(achbotDeliveryRetentionPurpose($d),
                ['binding'=>$b,'parent'=>achbotDeliveryRetentionParent($d),'journal'=>$journal]);
            $q=achbotProviderStatement($db,'UPDATE payment_delivery_intents SET sealed_payload=?,updated_at=updated_at WHERE id=?',
                'si',[$proof,$id]);$q->close();
        }
    }
    // Original QR renderer + previous storage/journal writer at the
    // synthetic nonpaid binding boundary. Real purchase/nonpaid lifecycle
    // recovery is separately qualified; this covers discarded packet fields.
    $db->query("INSERT INTO service_effects(id,source_kind,source_ref,actor_userid,ordinal,
        operation_id,target_server_id,target_key,endpoint_sha256,plan_id,remote_username,
        requested_expire,requested_bytes,request_sha256,state,order_id)
        VALUES(70,'free_trial','trial:1001',1001,1,REPEAT('a',32),3,'fixture-native',
        REPEAT('b',64),7,'fixture-qr',1800000000,1073741824,REPEAT('c',64),'local_recorded',70)");
    $b=['v'=>3,'service_id'=>null,'source_kind'=>'free_trial','source_ref'=>'trial:1001','ordinal'=>1,
        'user_id'=>1001,'effect_id'=>70,'order_id'=>70,'server_id'=>3,'native_operation'=>str_repeat('a',32),
        'native_target_key'=>'fixture-native','native_request_sha256'=>str_repeat('c',64),
        'native_user_id'=>70,'native_created_at'=>'2026-01-01T00:00:00Z','remark'=>'fixture-qr',
        'uuid'=>'fixture-uuid','expire'=>1800000000,'link_sha256'=>hash('sha256','[]'),
        'token_sha256'=>hash('sha256','fixture-token')];
    $backup=[];
    for ($i=1;$i<=3;++$i) $backup[]='https://fixture.invalid/sub/'.str_repeat((string)$i,1450);
    $packet=['kind'=>'qr','uid'=>1001,'bot_url'=>'https://t.me/fixture_bot']+
        achbotPurchaseRenderPacket('pasarguard',['links'=>[],
            'subscription_url'=>'https://fixture.invalid/sub/synthetic','backup_urls'=>$backup],
            [],[],'fixture_bot','fixture-qr',1,1);
    $parts=achbotSubscriptionDeliveryParts($packet);
    check(count($parts)>=3 && $parts[0]['kind']==='qr','fixture_qr_multipart');
    $db->begin_transaction();achbotServiceDeliveryInsertBindingLocked($db,$b,$packet);$db->commit();
    // Additional volume rows use the same historical delivery writer and
    // exact journal boundary as the focused fixture, not fabricated blobs.
    $deliveries=(int)($argv[6]??4);
    for ($i=4;$i<$deliveries;++$i) {
        $quote=['request'=>['kind'=>'RENEW','quantity'=>1,'order_id'=>1000+$i,'server_id'=>3,'price'=>0],'target'=>[]];
        $serialized=achbotServiceJson($quote);$sha=hash('sha256',$serialized);
        $q=achbotProviderStatement($db,"INSERT INTO service_operations(id,command_kind,command_ref,user_row_id,userid,
            kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at)
            SELECT ?,'checkout',?,id,userid,'RENEW',?,?,0,'completed',NOW(6),NOW(6) FROM users WHERE userid=1001",
            'isss',[$i,'migration-'.$i,$serialized,$sha]);$q->close();
        $b=['v'=>2,'service_id'=>$i,'quote_sha256'=>$sha,'ordinal'=>1,'user_id'=>1001,'effect_id'=>null,
            'order_id'=>1000+$i,'server_id'=>3,'native_operation'=>null,'native_target_key'=>null,
            'account_effect_id'=>1,'audit_id'=>$i,'intent_sha256'=>str_repeat('c',64),'result_sha256'=>str_repeat('d',64)];
        $packet=['kind'=>'text','uid'=>1001,'text'=>str_repeat('original renewal notice '.$i.' ',10+$i%80),
            'mode'=>'HTML','keys'=>'{"inline_keyboard":[]}'];
        $db->begin_transaction();$id=achbotServiceDeliveryInsertBindingLocked($db,$b,$packet);$db->commit();
        if ($i%4!==0) {
            $db->begin_transaction();
            $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=? FOR UPDATE','i',[$id]);
            $p=achbotProviderRow($db,'SELECT *,1 AS due FROM payment_delivery_parts WHERE intent_id=? FOR UPDATE','i',[$id]);
            $claim=achbotDeliveryPartClaimLocked($db,$d,$p);$db->commit();
            $db->begin_transaction();
            $r=achbotDeliveryPartFinishLocked($db,$id,$claim['token'],['result'=>'acknowledged','code'=>null,
                'retry_after'=>null,'ack'=>['chat_id'=>1001,'message_id'=>100000+$i]]);$db->commit();
            check($r['state']==='acknowledged','scale_old_delivery_ack');
        }
    }
    echo json_encode(evidence($db),JSON_THROW_ON_ERROR);exit;
}
if ($argv[4]==='unclassified') {
    // Synthetic authenticated historical metadata, not a broken MAC.
    // Prove the old reader/splitter ignored the extra nested packet field.
    $id=(int)$argv[5];
    $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=?','i',[$id]);
    $purpose=achbotServiceDeliveryPurpose((int)$d['service_operation_id'],(int)$d['ordinal'],
        (int)$d['effect_id'],(int)$d['order_id']);
    $body=achbotPaymentEvidenceUnprotect($purpose,$d['sealed_payload']);
    $body['packet']['fixture_original_metadata']='unclassified historical value';
    $valid=$d['effect_id']===null?achbotServiceTextPacketValid($body['packet'],(int)$d['user_id']):
        achbotServiceBuyPacketValid($body['packet'],(int)$d['user_id']);
    check($valid && achbotSubscriptionDeliveryParts($body['packet'])===$body['parts'],'fixture_old_packet_ignored_metadata');
    $saved=achbotPaymentEvidenceProtect($purpose,$body);
    $q=achbotProviderStatement($db,'UPDATE payment_delivery_intents SET sealed_payload=?,payload_sha256=?,
        updated_at=updated_at WHERE id=?','ssi',[$saved,hash('sha256',$saved),$id]);$q->close();
    echo json_encode(['status'=>'PASS']);exit;
}
if ($argv[4]==='evidence') {
    echo json_encode(evidence($db),JSON_THROW_ON_ERROR);exit;
}
if ($argv[4]==='receipt_targets') {
    require_once $root.'/src/Finance/ReceiptNotices.php';
    $targets=[];
    foreach ($db->query('SELECT id,chat_id,message_id,admins_messages FROM pays ORDER BY id') as $pay)
        $targets[(int)$pay['id']]=achbotReceiptMessageTargets($db,$pay);
    echo json_encode($targets,JSON_THROW_ON_ERROR);exit;
}
if ($argv[4]==='profile') {
    // Same independently restored dataset, real source-owned readers and
    // outbox writers with a local transport; no external latency claims.
    $timings=[];
    $rows=$db->query("SELECT * FROM payment_followup_intents WHERE operational_ref LIKE 'migration:%' ORDER BY id LIMIT 192")->fetch_all(MYSQLI_ASSOC);
    $query='SELECT '.achbotServiceConversionColumns().' FROM service_operations o'.achbotServiceConversionJoins().' WHERE o.id>0 ORDER BY o.id LIMIT 500';
    $plans=['conversion'=>json_decode($db->query('EXPLAIN FORMAT=JSON '.$query)->fetch_row()[0],true,512,JSON_THROW_ON_ERROR),
        'root_lookup'=>json_decode($db->query('EXPLAIN FORMAT=JSON SELECT * FROM payment_followup_intents WHERE id=1')->fetch_row()[0],true,512,JSON_THROW_ON_ERROR),
        'dependants'=>json_decode($db->query('EXPLAIN FORMAT=JSON SELECT id FROM payment_followup_intents WHERE body_source_intent_id=1 LIMIT 1')->fetch_row()[0],true,512,JSON_THROW_ON_ERROR)];
    $ids=array_column($db->query('SELECT id FROM service_operations ORDER BY id LIMIT 500')->fetch_all(MYSQLI_ASSOC),'id');
    if ($ids) {
        $markers="sealed_payload LIKE 'achdr1:%'".(function_exists('achbotPaymentEvidencePlainMarker')?" OR sealed_payload LIKE 'achpm1:%'":"");
        $plans['retained_page_lookup']=json_decode($db->query('EXPLAIN FORMAT=JSON SELECT * FROM payment_delivery_intents WHERE service_operation_id IN ('.implode(',',array_map('intval',$ids)).') AND ('.$markers.')')->fetch_row()[0],true,512,JSON_THROW_ON_ERROR);
    }
    // Warm both restored read paths identically before timed repetitions.
    foreach ($rows as $r) originalFollowup($db,$r);reportFacts($db);
    for ($i=0;$i<7;++$i) {
        $start=hrtime(true);
        foreach ($rows as $r) originalFollowup($db,$r);
        $timings['decode_ms'][]=(hrtime(true)-$start)/1e6;
        $start=hrtime(true);$facts=reportFacts($db);$timings['conversion_ms'][]=(hrtime(true)-$start)/1e6;
        check($facts!==[],'profile_conversion');
    }
    foreach (range(1,24) as $i) {
        $ref='profile:'.$i;$start=hrtime(true);
        $db->begin_transaction();achbotOperationalReportStageLocked($db,$ref,1001,9002,'orders',str_repeat('Profile original '.$i.' ',45));$db->commit();
        $timings['write_ms'][]=(hrtime(true)-$start)/1e6;
        $start=hrtime(true);check(achbotOperationalReportDispatch($db,$ref),'profile_dispatch');$timings['dispatch_ms'][]=(hrtime(true)-$start)/1e6;
    }
    foreach ($timings as &$samples) {sort($samples);$n=count($samples);$samples=['count'=>$n,'median'=>$samples[(int)floor(($n-1)*.5)],'p95'=>$samples[(int)floor(($n-1)*.95)],'max'=>$samples[$n-1]];}unset($samples);
    echo json_encode(['timings'=>$timings,'plans'=>$plans,'read_rows'=>count($rows),'report_rows'=>count($facts),'wire'=>$wire],JSON_THROW_ON_ERROR);exit;
}
if ($argv[4]==='recover') {
    // Replay the old terminal proofs and reconcile the committed claim;
    // explicit recovery uses the original digest/attempt identity.
    $find=static fn(string $ref)=>achbotProviderRow($db,'SELECT * FROM payment_followup_intents WHERE operational_ref=? ORDER BY id LIMIT 1','s',[$ref]);
    $claimed=$find('migration:3');$rejectedRow=$find('migration:4');
    check($claimed['state']==='dispatching' && $rejectedRow['state']==='rejected','fixture_restored_claim_rejection');
    check(achbotFollowupDispatchOne($db,(int)$claimed['id'])==='unknown' && $wire===0,'fixture_claim_no_replay');
    $claimed=$find('migration:3');
    check(achbotFollowupDispatchOne($db,(int)$claimed['id'])==='unknown' && $wire===0,'fixture_unknown_no_replay');
    foreach ([$claimed,$rejectedRow] as $r) {
        $token=achbotFollowupRedriveToken($r,9001);
        check(achbotFollowupDispatchOne($db,(int)$r['id'],9001,$token)==='acknowledged','fixture_explicit_recovery');
        check(achbotFollowupDispatchOne($db,(int)$r['id'],9001,$token)==='stale','fixture_recovery_token_stale');
    }
    check($wire===2,'fixture_only_explicit_wires');
    foreach ($db->query("SELECT id FROM payment_followup_intents WHERE sealed_payload LIKE 'achfr1:%' OR sealed_payload LIKE 'achfo1:%'") as $r)
        check(achbotFollowupDispatchOne($db,(int)$r['id'])==='acknowledged','fixture_terminal_replay');
    check($wire===2,'fixture_terminal_no_wire');
    $walletPending=achbotProviderRow($db,"SELECT id FROM payment_followup_intents WHERE wallet_entry_id IS NOT NULL AND state='pending' ORDER BY id LIMIT 1");
    check($walletPending!==null,'fixture_original_v5_pending');
    check(achbotFollowupDispatchOne($db,(int)$walletPending['id'])==='acknowledged','fixture_original_v5_restored');
    check($wire===3,'fixture_v5_original_wire');
    check(achbotFollowupDispatchOne($db,(int)$walletPending['id'])==='acknowledged' && $wire===3,'fixture_v5_no_replay');
    $unknownRoot=achbotProviderRow($db,"SELECT * FROM payment_followup_intents WHERE operational_ref='migration:1' AND state='unknown' ORDER BY id LIMIT 1");
    check($unknownRoot!==null,'fixture_original_unknown_root');
    $sibling=achbotProviderRow($db,"SELECT id FROM payment_followup_intents WHERE operational_ref=? AND stage=? AND state='pending' AND id>? ORDER BY id LIMIT 1",
        'ssi',[$unknownRoot['operational_ref'],$unknownRoot['stage'],(int)$unknownRoot['id']]);
    check($sibling!==null,'fixture_original_independent_sibling');
    check(achbotFollowupDispatchOne($db,(int)$sibling['id'])==='acknowledged' && $wire===4,'fixture_migrated_unknown_root_independent');
    check(achbotFollowupDispatchOne($db,(int)$unknownRoot['id'])==='unknown' && $wire===4,'fixture_original_unknown_root_not_replayed');
    echo json_encode(['wire'=>$wire]);exit;
}
if ($argv[4]==='new') {
    $db->begin_transaction();
    achbotOperationalReportStageLocked($db,'migration:new',1001,9002,'orders',str_repeat('New report ',80));
    $db->commit();
    $rows=$db->query("SELECT * FROM payment_followup_intents WHERE operational_ref='migration:new' ORDER BY id")->fetch_all(MYSQLI_ASSOC);
    check(count($rows)===3 && $rows[0]['body_source_intent_id']===null,'fixture_new_root');
    foreach ($rows as $r) {
        check(str_starts_with($r['sealed_payload'],'achpa1:'),'fixture_new_plain');
        if ($r['id']!==$rows[0]['id']) check((int)$r['body_source_intent_id']===(int)$rows[0]['id'],'fixture_new_reference');
    }
    $unknown=true;check(achbotFollowupDispatchOne($db,(int)$rows[0]['id'])==='unknown','fixture_new_root_unknown');
    $unknown=false;check(achbotFollowupDispatchOne($db,(int)$rows[1]['id'])==='acknowledged','fixture_new_reference_independent');
    echo json_encode(['wire'=>$wire,'checks'=>['new_plain_shared_writer','unknown_root_independent_recipient']]);exit;
}
require_once $root.'/tools/message_storage_migration.php';
echo json_encode(achbotMessageStorageMigrate($db,$argv[4]==='apply'?$argv[5]:null),JSON_THROW_ON_ERROR);
'''
from operational_report_fixture import with_message_ack
PHP=with_message_ack(PHP)

def dump_database(w,env,db):
    return subprocess.check_output(['mariadb-dump','--no-defaults','--socket='+str(w/'mysql.sock'),
        '-uroot','--single-transaction','--skip-lock-tables','--skip-dump-date','--hex-blob',db],env=env,timeout=60)


def restore_database(w,env,db,data):
    subprocess.run(['mariadb','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',db],
        input=data,env=env,capture_output=True,check=True,timeout=60)


def message_snapshot(w,env,db):
    return [owned.sql_command(w,env,f"SELECT id,HEX(sealed_payload),payload_sha256 FROM {table} ORDER BY id",db).strip()
        for table in ('payment_followup_intents','payment_delivery_intents')]


def protected_checksums(w,env,db,exclude=()):
    def sql(q):return owned.sql_command(w,env,q,db).strip()
    tables=[t for t in sql('SHOW TABLES').splitlines() if t not in ('payment_followup_intents','payment_delivery_intents',*exclude)]
    return [(name.removeprefix(db+'.'),checksum) for name,checksum in
        (line.split('\t',1) for line in sql('CHECKSUM TABLE '+','.join(tables)).splitlines())]


def migration_command(w,env,db,mode,*extra):
    return (['php',str(ROOT/'tools/message_storage_migrate.php'),mode,*extra],
        {**env,'ACHBOT_MIGRATION_DB_NAME':db,'ACHBOT_MIGRATION_DB_USER':'root',
         'ACHBOT_MIGRATION_DB_PASSWORD':'','ACHBOT_MIGRATION_DB_SOCKET':str(w/'mysql.sock'),
         'ACHBOT_MIGRATION_WEBHOOK_SECRET':FIXTURE_KEY})


def migration_evidence(w,env,driver,root,db):
    p=subprocess.run(['php',str(driver),str(root),str(w/'mysql.sock'),db,'evidence'],
        env=env,capture_output=True,text=True,timeout=600)
    assert p.returncode==0,p.stderr[-3000:]
    return json.loads(p.stdout)


def application_backup(w,env,db,root,label):
    # The existing automatic Backup driver captures an actual application ZIP
    # locally. No Telegram/provider endpoint is involved.
    backup_driver=w/'message-backup.php';backup_driver.write_text(BACKUP_DRIVER)
    backup_temp=w/'message-backup-temp';backup_temp.mkdir(mode=0o700,exist_ok=True)
    binary=shutil.which('mariadb-dump',path=env['PATH'])
    assert binary
    app=w/('message-backup-'+label);app.mkdir(mode=0o700)
    archive=w/('message-backup-'+label+'.zip')
    child={**env,'TMPDIR':str(backup_temp),'FIXTURE_DB':db,
        'FIXTURE_USER':'root','FIXTURE_PASSWORD':'','FIXTURE_CHANNEL':'fixture-channel',
        'ACHBOT_MYSQLDUMP_BIN':binary,'ACHBOT_MYSQLDUMP_SOCKET':str(w/'mysql.sock')}
    p=subprocess.run(['php',str(backup_driver),str(root),str(app),'success',str(archive)],
        env=child,cwd=app,capture_output=True,text=True,timeout=60)
    assert p.returncode==0,(label,p.stderr[-2000:])
    assert json.loads(p.stdout)==dict(result=True,attempts=1,deliveries=1)
    assert not list(backup_temp.glob('achbot-backup-[0-9a-f]*'))
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None and z.namelist()==['bot_backup.sql']
        raw=z.read('bot_backup.sql')
    size=archive.stat().st_size
    archive.unlink()
    return size,raw


def real_lifecycle(prior):
    """Continue actual original service and Native-route writers after restore.

    Use the established private HTTP peer, real financial service driver,
    Telegram journal assertions and application Backup, not fabricated
    purchase bindings or copied delivery packets.
    """
    import test_post_v9_nonpaid_routes as nonpaid
    import test_wallet_first_service_execution as paid
    source=nonpaid.DB
    restored=DB
    with owned.owned_database(prior/'database/current-schema.sql',
            seed_sql=owned.historical_seed((prior/'tools/database_fixture.py').read_text())) as (w,env), nonpaid.provider(w,env) as url:
        env={**env,'ACHBOT_FIXTURE_EVIDENCE_KEY':FIXTURE_KEY}
        def sql(q,db=source):return owned.sql_command(w,env,q,db).strip()
        nonpaid.configure_pg(w,env,url)
        sql(paid.WIRE_SCHEMA)
        sql("CREATE TABLE fixture_addon_merchant(id INT AUTO_INCREMENT PRIMARY KEY,action VARCHAR(10),amount INT) ENGINE=InnoDB")
        sql("""INSERT INTO setting(type,value) VALUES ('BOT_STATES','{"testAccount":"on","sellState":"on","walletState":"on","zarinpal":"on","cartToCartState":"on"}'),('INVITE_BANNER_AMOUNT','75'),('PAYMENT_KEYS','{"zarinpal":"fixture-merchant","bankAccount":"fixture-bank","holderName":"fixture-holder"}')""")
        sql("UPDATE users SET refered_by=9002 WHERE userid=1001; UPDATE server_info SET ucount=100 WHERE id=2")
        driver=w/'paid.php';driver.write_text(paid.PHP)
        native_driver=w/'nonpaid.php';native_driver.write_text(nonpaid.PHP)
        evidence_driver=w/'original.php';evidence_driver.write_text(PHP)
        def call(root,db,op,**kw):
            p=paid.run_fixture_php(w,env,driver,root,db,'strict',op,**kw)
            assert p.returncode==0,(op,p.returncode,p.stderr[-2000:])
            r=json.loads(p.stdout)
            assert r['ok'],(op,r,p.stderr[-1500:])
            return r['result']
        def old(op,**kw):return call(prior,source,op,**kw)
        def draft(label,kind='BUY_SUB',quantity=1):
            pay=old('checkout_insert',hash=label,type=kind,price=100*quantity,quantity=quantity)
            assert pay>0,(label,pay)
            return pay
        def hosted(label,kind='BUY_SUB'):
            pay=draft(label,kind)
            issued=old('checkout_hosted_issue',pay=pay,actor=1001)
            assert issued['status']=='issued',issued
            settled=old('checkout_hosted_verify',pay=pay,actor=1001)
            return pay,settled
        def wallet(label,quantity=1):
            draft(label,quantity=quantity)
            funded=old('checkout_wallet',hash=label)
            assert funded['status']=='funded',funded
            return funded['operation']
        def finish(op,quantity=1):
            for i in range(quantity):
                assert old('step',id=op)['status']=='applied'
                assert old('step',id=op)['status']==('completed' if i==quantity-1 else 'progressed')
            return [int(i) for i in sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op} ORDER BY id").splitlines()]
        def follow(op,stage,role='service_admin'):
            return int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='{stage}' AND role='{role}'"))
        def compact(op,id):
            proof=old(op,id=id,preview=True)
            assert proof['eligible'],(op,id,proof)
            assert old(op,id=id,preview=False)==proof
        # Actual hosted BUY, original checkout identity, v2 referral
        # and a separate real v4 wallet-credit notification.
        first,settled=hosted('historical-external')
        assert settled['funding']=='funded',settled
        op=settled['operation']
        late,settled=hosted('historical-topup','INCREASE_WALLET')
        assert settled['funding']=='wallet_only',settled
        funded=follow(op,'service_funded')
        assert old('followup',id=funded)=='acknowledged'
        mid=int(sql(f"SELECT ack_message_id FROM payment_followup_attempts WHERE intent_id={funded}"))
        aliases=','.join(f'https://backup{i}.fixture.invalid/'+('a'*1000) for i in range(6))
        sql(f"UPDATE server_config SET sub_links='{aliases}' WHERE id=2")
        did,=finish(op)
        assert int(sql(f"SELECT part_count FROM payment_delivery_intents WHERE id={did}"))>=3
        finished=follow(op,'service_completed')
        delivered=follow(op,'service_delivered')
        compact('retain_followup',funded)
        assert old('followup',id=finished,unknown_ack=True)=='pending'
        assert old('followup',id=finished)=='not_due'
        rate=dict(ok=False,error_code=429,description='Too Many Requests',parameters=dict(retry_after=35))
        assert old('deliver',id=did,responses={2:rate})=='pending'
        assert old('deliver',id=did)=='pending'
        assert old('referral',id=op)=='confirmed'
        referral=follow(op,'referral_reward','referral_inviter')
        assert old('followup',id=referral,unknown_ack=True)=='unknown'
        credit=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={late} AND stage='wallet_credit' AND role='customer'"))
        assert old('followup',id=credit,response=rate)=='pending'
        # Real wallet-funded terminal compact evidence and superseded
        # projections; no manufactured ACK or bypass of retention.
        terminal_op=wallet('historical-terminal')
        terminal,=finish(terminal_op)
        assert old('deliver',id=terminal)=='acknowledged'
        compact('historical_delivery_fact',terminal)
        terminal_funded=follow(terminal_op,'service_completed')
        assert old('followup',id=terminal_funded)=='acknowledged'
        assert sql(f"SELECT state FROM payment_followup_intents WHERE id={terminal_funded}")=='superseded'
        compact('retain_followup',terminal_funded)
        # Committed but abandoned first delivery claim.
        claimed_op=wallet('historical-claim')
        claimed,=finish(claimed_op)
        old('claim_delivery',id=claimed)
        # A true Free Trial Native handler produces a nonpaid original and
        # records uncertain Telegram delivery without a repeated Native POST.
        events=nonpaid.php(w,env,native_driver,source_root=prior,route='trial',notice='false')
        assert any(e.get('name')=='POST' for e in events),events
        trial=int(sql("SELECT id FROM payment_delivery_intents WHERE service_operation_id IS NULL"))
        assert int(sql(f"SELECT part_count FROM payment_delivery_intents WHERE id={trial}"))>=3
        assert sql(f"SELECT state FROM payment_delivery_intents WHERE id={trial}")=='unknown'
        assert sql("SELECT COUNT(*) FROM payment_delivery_intents WHERE sealed_payload LIKE 'achdr1:%'")=='1'
        assert sql("SELECT COUNT(*) FROM payment_followup_intents WHERE sealed_payload LIKE 'achfr1:%'")=='2'

        # Actual v1 manual receipt and rejection, including its independent
        # customer notification. Do not invent a payment fingerprint.
        rejected_pay=draft('historical-rejected')
        assert old('checkout_manual',pay=rejected_pay,submit=True)
        assert old('checkout_reject',pay=rejected_pay,hash='historical-rejected')
        rejected=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={rejected_pay} AND stage='manual_reject'"))
        invalid=dict(ok=False,error_code=400,description='Bad Request: invalid request')
        assert old('followup',id=rejected,response=invalid)=='rejected'
        # Real bulk purchase produces continuation pages that have an
        # identical body for the original owner and channel. Exercise the
        # v0.16.1 retention writer, not a synthesized achfs1 marker.
        sql("UPDATE server_config SET sub_links='' WHERE id=2")
        sql("UPDATE server_info SET remark='"+('b'*76)+"' WHERE id=2")
        bulk=wallet('historical-bulk',42)
        bulk_deliveries=finish(bulk,42)
        assert len(bulk_deliveries)==42
        rejected_delivery=bulk_deliveries[0]
        assert old('deliver',id=rejected_delivery,responses={1:invalid})=='rejected'
        pages=sql(f"SELECT id,stage,role FROM payment_followup_intents WHERE service_operation_id={bulk} AND stage LIKE 'service_completed_p%' ORDER BY id").splitlines()
        assert pages
        page_ids=[int(row.split('\t')[0]) for row in pages]
        for ident in page_ids:
            assert old('followup',id=ident)=='acknowledged'
        ids=','.join(map(str,page_ids))
        sql(f"UPDATE service_operations SET updated_at=updated_at-INTERVAL 100 DAY WHERE id={bulk}; "
            f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY,dispatched_at=dispatched_at-INTERVAL 100 DAY,acknowledged_at=acknowledged_at-INTERVAL 100 DAY WHERE id IN ({ids}); "
            f"UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 100 DAY,finished_at=finished_at-INTERVAL 100 DAY WHERE intent_id IN ({ids})")
        compact_pages=[]
        for ident in page_ids:
            proof=old('historical_followup_fact',id=ident,preview=True)
            if proof['eligible']:
                assert old('historical_followup_fact',id=ident,preview=False)==proof
                compact_pages.append(ident)
        assert compact_pages
        assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE id IN ({','.join(map(str,compact_pages))}) AND sealed_payload LIKE 'achfs1:%'")==str(len(compact_pages))
        # Count actual full legacy versions using the same source discriminators
        # the previous decoder has already verified in evidence().
        assert set(sql("""SELECT GROUP_CONCAT(DISTINCT CASE WHEN operational_ref IS NOT NULL THEN 6
            WHEN wallet_entry_id IS NOT NULL THEN 5 WHEN stage='wallet_credit' THEN 4
            WHEN pay_row_id IS NULL THEN 3 WHEN service_operation_id IS NOT NULL THEN 2 ELSE 1 END
            ORDER BY 1) FROM payment_followup_intents WHERE sealed_payload LIKE 'achpe1:%'""").split(','))=={'1','2','3','4','6'}
        # Historical mirrors supplement the actual predecessor's ACK journal.
        # Only synthetic legacy documents are seeded; the old reader is the oracle.
        for pay,mirrors in ((first,[{'chat_id':9001,'message_id':71000},
                                    {'chat_id':9002,'message_id':71001},
                                    {'chat_id':9002,'message_id':71001}]),
                            (late,[{'chat_id':9002,'message_id':71001}]),
                            (rejected_pay,[{'chat_id':9002,'message_id':71002,'original':'unknown'}])):
            assert sql(f"SELECT COALESCE(admins_messages,'') IN ('','[]') FROM pays WHERE id={pay}")=='1'
            encoded=json.dumps(mirrors,separators=(',',':')).encode().hex()
            sql(f"UPDATE pays SET admins_messages=UNHEX('{encoded}'),updated_at=updated_at WHERE id={pay}")
        def receipt_targets(root,database):
            p=subprocess.run(['php',str(evidence_driver),str(root),str(w/'mysql.sock'),database,'receipt_targets'],
                env=env,capture_output=True,text=True,timeout=60)
            assert p.returncode==0,p.stderr
            return json.loads(p.stdout)
        def table_facts(database,table,columns):
            return owned.table_value_projection(w,env,database,table,columns)
        # Synthetic consent on one existing active reference; capture it
        # before every original-value and application-backup observation.
        sql("UPDATE orders_list SET autoRenew='on' WHERE status=1 ORDER BY id LIMIT 1")
        pay_columns=owned.surviving_table_columns(w,env,source,'pays',{'admins_messages'})
        def receipt_bodies(database):
            return dict(row.split('\t',1) for row in sql("SELECT id,IFNULL(HEX(admins_messages),'NULL') FROM pays ORDER BY id",database).splitlines())
        def counters(database):
            return sql("SELECT TABLE_NAME,AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND AUTO_INCREMENT IS NOT NULL ORDER BY TABLE_NAME",database)
        original=message_snapshot(w,env,source)
        protected=protected_checksums(w,env,source)
        before=migration_evidence(w,env,evidence_driver,prior,source)
        original_pays=table_facts(source,'pays',pay_columns)
        original_receipts=receipt_bodies(source)
        original_targets=receipt_targets(prior,source)
        original_counters=counters(source)
        initial_dump=dump_database(w,env,source)
        restore_database(w,env,restored,initial_dump)
        old_zip,old_sql=application_backup(w,env,restored,prior,'real-before')
        def storage_cli(tool,mode,*extra):
            cmd,child=migration_command(w,env,source,mode,*extra)
            cmd[1]=str(ROOT/'tools'/tool)
            p=subprocess.run(cmd,env=child,capture_output=True,text=True,timeout=60)
            assert p.returncode==0,(p.returncode,p.stdout,p.stderr)
            return json.loads(p.stdout)
        def cli(mode,*extra):return storage_cli('message_storage_migrate.php',mode,*extra)
        def payment_cli(mode,*extra):return storage_cli('payment_storage_migrate.php',mode,*extra)
        def receipt_cli(mode,*extra):return storage_cli('order_receipt_281_migrate.php',mode,*extra)
        def ddl(statement):
            result=subprocess.run(['mariadb','--no-defaults','--socket='+str(w/'mysql.sock'),'-uroot',source],
                input=statement,env=env,text=True,capture_output=True,timeout=30)
            assert result.returncode==0,result.stderr
        from legacy_281_schema_plan import statements as retire_legacy
        # The exact untouched predecessor has no compact-receipt marker.
        assert sql("SELECT COUNT(*) FROM pays WHERE BINARY LEFT(admins_messages,7)=BINARY 'achrm1:'")=='0'
        plan=cli('preview')
        payment_plan=payment_cli('preview')
        receipt_plan=receipt_cli('preview')
        assert receipt_plan['stats']['dispositions'].get('converted')==2,receipt_plan
        assert receipt_plan['stats']['dispositions'].get('preserved_unknown',0)>=1
        ddl(retire_legacy()[0])
        assert dump_database(w,env,source)==initial_dump
        for statement in statements():ddl(statement)
        assert cli('apply',plan['plan_sha256'])['status']=='PASS'
        assert migration_evidence(w,env,evidence_driver,ROOT,source)==before
        assert protected_checksums(w,env,source)==protected
        converted=message_snapshot(w,env,source)
        # The current runtime also uses the canonical payment schema.
        # Prove message-only equivalence first (above); then perform the
        # exact separately reviewed payment transition before current replay.
        # Compare every surviving payment-attempt value with the original
        # profile bytes, not a misleading checksum across different DDL.
        attempt_columns=owned.surviving_table_columns(w,env,source,'payment_attempts',{'wallet_merchant_profile','order_hash','local_amount_toman'})
        def payment_attempt_facts(database):
            old='wallet_merchant_profile' in owned.surviving_table_columns(w,env,database,'payment_attempts',set())
            expr=[('COALESCE(wallet_merchant_profile,evidence_profile)' if old and c=='evidence_profile' else '`'+c+'`')
                for c in attempt_columns]
            return sql('SELECT '+','.join("IFNULL(HEX(CAST("+c+" AS BINARY)),'NULL')" for c in expr)+' FROM payment_attempts ORDER BY id',database)
        original_attempts=payment_attempt_facts(source)
        other=protected_checksums(w,env,source,('payment_attempts',))
        # This source-real hosted/Wallet/receipt fixture has no API
        # consumption payloads; the separate payment suite proves those.
        assert sql("SELECT COUNT(*) FROM payment_transactions WHERE evidence_payload IS NOT NULL")=='0'
        assert payment_cli('apply',payment_plan['plan_sha256'])['status']=='PASS'
        from payment_281_schema_plan import statements as payment_transition
        for statement in payment_transition():ddl(statement)
        assert payment_attempt_facts(source)==original_attempts
        assert protected_checksums(w,env,source,('payment_attempts',))==other
        assert migration_evidence(w,env,evidence_driver,ROOT,source)==before
        # The previous source's mandatory writer slots do not exist in the
        # new schema. Preserve every surviving value across this distinct
        # retirement before restoring the complete current schema.
        original_columns={t:owned.surviving_table_columns(w,env,source,t,retired)
            for t,retired in (('users',{'refcode'}),('orders_list',{'transid'}),('service_operations',set()))}
        def surviving_original_facts(database):
            return {t:table_facts(database,t,c) for t,c in original_columns.items()}
        old_surviving_facts=surviving_original_facts(source)
        receipt_applied=receipt_cli('apply',receipt_plan['plan_sha256'])
        assert receipt_applied['stats']==receipt_plan['stats']
        assert table_facts(source,'pays',pay_columns)==original_pays
        assert receipt_targets(ROOT,source)==original_targets
        converted_receipts=receipt_bodies(source)
        assert original_receipts.keys()==converted_receipts.keys()
        assert {i for i in original_receipts if original_receipts[i]!=converted_receipts[i]}=={str(first),str(late)}
        for statement in retire_legacy():ddl(statement)
        assert surviving_original_facts(source)==old_surviving_facts
        surviving_other=[(t,c) for t,c in other if t not in ('users','orders_list','pays')]
        assert protected_checksums(w,env,source,('payment_attempts','users','orders_list','pays'))==surviving_other
        assert counters(source)==original_counters
        # The historical representation transitions preserve their original
        # evidence. Qualify the actual current adjacent schema before the
        # current-runtime replay, without copying its DDL into the fixture.
        migrated_consent=owned.apply_and_verify_renewal_consent_migration(w,env,source)
        migrated_payment=owned.payment_transition_values(w,env,source)
        assert payment_attempt_facts(source)==original_attempts
        assert surviving_original_facts(source)==old_surviving_facts
        surviving_other=[(t,c) for t,c in surviving_other if t!='service_operations']
        assert protected_checksums(w,env,source,('payment_attempts','users','orders_list','pays','service_operations'))==surviving_other
        assert counters(source)==original_counters
        canonical_tables=owned.current_schema_tables()
        # The restored database is disposable and owned by this fixture.
        # Compare actual migrated definitions against a fresh empty schema.
        sql('DROP DATABASE '+restored+'; CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
        restore_database(w,env,restored,(ROOT/'database/current-schema.sql').read_bytes())
        def definitions(database):
            return {t:owned.normalized_create_table(sql('SHOW CREATE TABLE '+t,database)) for t in canonical_tables}
        assert definitions(source)==definitions(restored)
        final_dump=dump_database(w,env,source)
        for value in cli('preview')['tables'].values():
            assert value['before_bytes']==value['after_bytes']
        remaining_payment=payment_cli('preview')['stats']
        assert remaining_payment['moved_profiles']==remaining_payment['converted_transactions']==0
        remaining_receipt=receipt_cli('preview')['stats']
        assert not remaining_receipt['dispositions'].get('converted')
        assert remaining_receipt['before_bytes']==remaining_receipt['after_bytes']
        assert dump_database(w,env,source)==final_dump
        restore_database(w,env,restored,final_dump)
        assert owned.renewal_consent_values(w,env,restored)==migrated_consent
        assert owned.payment_transition_values(w,env,restored)==migrated_payment
        new_zip,new_sql=application_backup(w,env,restored,ROOT,'real-after')

        def recover(root,backup,expected,expected_receipts,expected_consent=None):
            restore_database(w,env,restored,backup)
            assert message_snapshot(w,env,restored)==expected
            assert payment_attempt_facts(restored)==original_attempts
            assert protected_checksums(w,env,restored,('payment_attempts','users','orders_list','pays','service_operations'))==surviving_other
            assert surviving_original_facts(restored)==old_surviving_facts
            if expected_consent is not None:
                assert owned.renewal_consent_values(w,env,restored)==expected_consent
                assert owned.payment_transition_values(w,env,restored)==migrated_payment
                assert sql("SELECT COUNT(*) FROM service_operations WHERE successful_at_us IS NOT NULL",restored)=='0'
            assert table_facts(restored,'pays',pay_columns)==original_pays
            assert receipt_bodies(restored)==expected_receipts
            assert receipt_targets(root,restored)==original_targets
            assert counters(restored)==original_counters
            assert migration_evidence(w,env,evidence_driver,root,restored)==before
            def run(op,**kw):return call(root,restored,op,**kw)
            def q(statement):return sql(statement,restored)
            finance=q('CHECKSUM TABLE users,wallet_entries,pays,payment_attempts,orders_list,service_effects,referral_awards')
            # Replay before authorization or retry time must not send.
            assert run('followup',id=referral)=='unknown'
            assert run('deliver',id=trial)=='unknown'
            assert run('deliver',id=terminal)=='acknowledged'
            assert run('followup',id=terminal_funded)=='superseded'
            for ident in compact_pages:
                assert run('followup',id=ident)=='acknowledged'
            assert run('followup',id=rejected)=='rejected'
            token=run('preview_followup',id=rejected,actor=9001)
            assert run('followup',id=rejected,actor=9001,confirmation=token)=='acknowledged'
            assert run('followup',id=rejected,actor=9001,confirmation=token)=='stale'
            # Recover exact predecessor edit, not a second message.
            q(f"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE id IN ({finished},{credit})")
            assert run('followup',id=finished)=='acknowledged'
            assert q(f"SELECT ack_message_id FROM payment_followup_attempts WHERE intent_id={finished} AND result='acknowledged'")==str(mid)
            # Advance fixture clock for a genuine persisted rate-limit retry.
            q(f"UPDATE payment_delivery_intents SET created_at=created_at-INTERVAL 40 SECOND,updated_at=updated_at WHERE id={did}; "
              f"UPDATE payment_delivery_attempts SET started_at=started_at-INTERVAL 40 SECOND,finished_at=finished_at-INTERVAL 40 SECOND WHERE intent_id={did}; "
              f"UPDATE payment_delivery_parts SET next_attempt_at=NOW(6) WHERE intent_id={did} AND state='pending'")
            assert run('deliver',id=did)=='acknowledged'
            assert run('followup',id=delivered)=='acknowledged'
            assert q(f"SELECT ack_message_id FROM payment_followup_attempts WHERE intent_id={delivered} AND result='acknowledged'")==str(mid)
            q(f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 40 SECOND,updated_at=updated_at WHERE id={credit}; "
              f"UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 40 SECOND,finished_at=finished_at-INTERVAL 40 SECOND WHERE intent_id={credit}")
            assert run('followup',id=credit)=='acknowledged'
            assert run('deliver',id=rejected_delivery)=='rejected'
            token=run('preview_delivery',id=rejected_delivery,part=1,actor=9001)
            assert run('deliver',id=rejected_delivery,part=1,actor=9001,confirmation=token)=='acknowledged'
            assert run('deliver',id=rejected_delivery,part=1,actor=9001,confirmation=token)=='stale'
            token=run('preview_followup',id=referral,actor=9001)
            assert run('followup',id=referral,actor=9001,confirmation='0'*20)=='stale'
            assert run('followup',id=referral,actor=9001,confirmation=token)=='acknowledged'
            assert run('deliver',id=claimed)=='unknown'
            for intent in (claimed,trial):
                parts=[int(i) for i in q(f"SELECT part_no FROM payment_delivery_parts WHERE intent_id={intent} AND state='unknown' ORDER BY part_no").splitlines()]
                assert parts
                for part in parts:
                    denied=run('preview_delivery',id=intent,part=part,actor=1001)
                    assert run('deliver',id=intent,part=part,actor=1001,confirmation=denied)=='denied'
                    token=run('preview_delivery',id=intent,part=part,actor=9001)
                    if intent==trial:
                        order=int(q(f"SELECT order_id FROM payment_delivery_intents WHERE id={trial}"))
                        journal=q(f"SELECT COUNT(*) FROM payment_delivery_attempts WHERE intent_id={trial}")
                        q(f"UPDATE orders_list SET userid=9002 WHERE id={order}")
                        assert run('deliver',id=trial,part=part,actor=9001,confirmation=token)=='deferred'
                        assert q(f"SELECT COUNT(*) FROM payment_delivery_attempts WHERE intent_id={trial}")==journal
                        q(f"UPDATE orders_list SET userid=1001 WHERE id={order}")
                    assert run('deliver',id=intent,part=part,actor=9001,confirmation='0'*20)=='stale'
                    run('deliver',id=intent,part=part,actor=9001,confirmation=token)
                assert run('deliver',id=intent)=='acknowledged'
            assert q('CHECKSUM TABLE users,wallet_entries,pays,payment_attempts,orders_list,service_effects,referral_awards')==finance
            # Independently captured immutable Telegram wire bytes, targets
            # and ordered attempts must match the original-runtime oracle.
            return [q(statement) for statement in (
                "SELECT id,intent_id,user_id,part_no,kind,HEX(qr),HEX(caption),HEX(keys_json),mode FROM fixture_telegram ORDER BY id",
                "SELECT id,intent_id,recipient,HEX(text),mode,HEX(keys_json) FROM fixture_followup ORDER BY id",
                "SELECT intent_id,attempt_no,actor_userid,part_no,result,telegram_error_code,retry_after_seconds,ack_chat_id,ack_message_id FROM payment_delivery_attempts ORDER BY id",
                "SELECT intent_id,attempt_no,actor_userid,wire_action,wire_recipient,wire_message_id,result,ack_chat_id,ack_message_id FROM payment_followup_attempts ORDER BY id")]
        with nonpaid.PEER.lock:trace=list(nonpaid.PEER.trace)
        old_result=recover(prior,old_sql,original,original_receipts)
        new_result=recover(ROOT,new_sql,converted,converted_receipts,migrated_consent)
        assert old_result==new_result,'real_source_restored_wire_or_journal_changed'
        with nonpaid.PEER.lock:
            assert nonpaid.PEER.trace==trace and not nonpaid.PEER.errors
        return {'rows':sum(t['rows'] for t in plan['tables'].values()),
            'original_zip_bytes':old_zip,'converted_zip_bytes':new_zip,
            'wire_rows':len(new_result[0].splitlines())+len(new_result[1].splitlines()),
            'receipt_rows_converted':receipt_applied['stats']['dispositions']['converted'],
            'canonical_tables':len(canonical_tables),
            'all_previews_read_only':True,'final_previews_no_change':True,
            'all_identity_counters_preserved':True,
            'adjacent_consent_evidence_preserved':True}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-disposable',required=True,action='store_true')
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--events',type=int,default=60,help='historical operational events in the disposable fixture')
    parser.add_argument('--deliveries',type=int,default=4,help='historical storage-boundary delivery intents')
    args=parser.parse_args()
    if args.events<4 or args.deliveries<4:parser.error('fixture requires at least four events and deliveries')
    checks=[]
    with tempfile.TemporaryDirectory(prefix='achbot-message-legacy-') as td:
        prior=Path(td)
        with (prior/'source.tar').open('wb') as f:
            subprocess.run(['git','archive','--format=tar',BASE],cwd=ROOT,stdout=f,check=True,timeout=30)
        with tarfile.open(prior/'source.tar') as tf:tf.extractall(prior,filter='data')
        (prior/'source.tar').unlink()
        lifecycle=real_lifecycle(prior)
        checks.append('real_checkout_native_restore_recovers_all_original_wire_and_journals')
        checks.append('combined_cutover_previews_receipts_schema_and_counters')
        with owned.owned_database(prior/'database/current-schema.sql',databases=tuple(owned.NAMES),
                seed_sql=owned.historical_seed((prior/'tools/database_fixture.py').read_text())) as (w,env):
            driver=w/'message_migration_fixture.php';driver.write_text(PHP)
            def sql(q,db=DB):return owned.sql_command(w,env,q,db).strip()
            def php(root,mode,*extra,db=DB,fail=None):
                p=subprocess.run(['php',str(driver),str(root),str(w/'mysql.sock'),db,mode,*extra],
                    env=env,capture_output=True,text=True,timeout=600)
                if fail is not None:
                    assert p.returncode!=0 and fail in p.stderr,p.stderr[-2000:]
                    return
                assert p.returncode==0,(mode,p.stderr[-3000:])
                return json.loads(p.stdout)
            resources={}
            measured_run=owned.owned_resource_measurement(w,env,DB,resources)
            def cli(mode,*extra,db=DB,measure=None):
                cmd,env_cli=migration_command(w,env,db,mode,*extra)
                p=measured_run(cmd,env_cli,measure) if measure else subprocess.run(cmd,
                    env=env_cli,capture_output=True,text=True,timeout=600)
                report=json.loads(p.stdout)
                assert not p.stderr and 'FIXTURE_ONLY_GIFT_CODE' not in p.stdout and 'SyntheticMessageMigrationFixtureKey2026' not in p.stdout
                return p.returncode,report
            def dump(db=DB):return dump_database(w,env,db)
            def snapshot(db=DB):return message_snapshot(w,env,db)
            def protected(db=DB):return protected_checksums(w,env,db)
            def inventory(db):
                return owned.owned_table_inventory(w,env,db,('payment_followup_intents','payment_followup_attempts','payment_delivery_intents','payment_delivery_parts','payment_delivery_attempts'))
            before=php(prior,'seed',str(args.events),str(args.deliveries));original=snapshot();other=protected()
            distributions={}
            for table in ('payment_followup_intents','payment_delivery_intents'):
                groups=sql(f"SELECT state,COUNT(*),SUM(OCTET_LENGTH(sealed_payload)),MIN(OCTET_LENGTH(sealed_payload)),MAX(OCTET_LENGTH(sealed_payload)) FROM {table} GROUP BY state ORDER BY state")
                distributions[table]={row[0]:dict(zip(('rows','bytes','min_bytes','max_bytes'),map(int,row[1:]),strict=True))
                    for line in groups.splitlines() if (row:=line.split('\t'))}
            physical_before=inventory(DB)
            old_dump=dump()
            start=time.monotonic();plan=php(ROOT,'preview');preview_seconds=time.monotonic()-start
            assert snapshot()==original and protected()==other
            assert cli('preview',measure='preview')==(0,plan)
            checks.append('actual_previous_writer_read_only_preview_preserves_every_original')
            assert plan['tables']['payment_followup_intents']['dispositions']['migrated_reference']>0
            assert plan['tables']['payment_delivery_intents']['dispositions']=={'migrated_plain':args.deliveries-1,'migrated_terminal_proof':1}
            restored=owned.NAMES[1]
            def restore(data):return restore_database(w,env,restored,data)
            def backup(root,label):return application_backup(w,env,restored,root,label)
            restore(old_dump)
            assert snapshot(restored)==original and protected(restored)==other
            assert php(prior,'evidence',db=restored)==before
            zip_before,backup_original=backup(prior,'before')
            start=time.monotonic();restore(backup_original);restore_before_seconds=time.monotonic()-start
            assert snapshot(restored)==original and protected(restored)==other
            assert php(prior,'evidence',db=restored)==before
            physical_restored_before=inventory(restored)
            profile_before=php(prior,'profile',db=restored)
            start=time.monotonic();assert php(prior,'recover',db=restored)=={'wire':4};recovery_before_seconds=time.monotonic()-start
            checks.append('original_runtime_database_key_pairing_restores')
            # Exercise both text and QR rejection through the actual CLI.
            # Earlier followups and deliveries would already have been
            # updated when apply reaches the bad packet; the entire SQL
            # dump must remain byte-identical after the failed transaction.
            for selector in ('service_operation_id=1','service_operation_id IS NULL'):
                restore(old_dump)
                for statement in statements():sql(statement,restored)
                old_plan=php(ROOT,'preview',db=restored)
                ident=sql('SELECT id FROM payment_delivery_intents WHERE '+selector,restored)
                assert php(prior,'unclassified',ident,db=restored)=={'status':'PASS'}
                unchanged=dump(restored)
                for mode,extra in (('preview',()),('apply',(old_plan['plan_sha256'],))):
                    code,blocked=cli(mode,*extra,db=restored)
                    assert code==2 and blocked['reason']=='message_migration_delivery_packet_unclassified',blocked
                    assert dump(restored)==unchanged
            checks.append('authenticated_unclassified_text_and_qr_packet_fields_block_atomic_conversion')
            for statement in statements():sql(statement)
            code,blocked=cli('apply','0'*64)
            assert code==2 and blocked['status']=='BLOCK' and blocked['reason']=='message_migration_preview_changed'
            assert snapshot()==original and protected()==other
            checks.append('wrong_preview_rolls_back_entire_conversion')
            start=time.monotonic();code,result=cli('apply',plan['plan_sha256'],measure='apply');apply_seconds=time.monotonic()-start
            assert code==0 and result['status']=='PASS'
            assert result['tables']==plan['tables'] and result['plan_sha256']==plan['plan_sha256']
            assert php(ROOT,'evidence')==before and protected()==other
            checks.append('exact_source_wire_digest_and_conversion_facts_preserved')
            assert sql("SELECT COUNT(*) FROM payment_delivery_intents WHERE sealed_payload LIKE 'achpm1:%' AND service_operation_id=3")=='1'
            assert sql("SELECT COUNT(*) FROM payment_delivery_intents WHERE sealed_payload LIKE 'achpm1:%' AND service_operation_id IS NULL AND part_count>=3")=='1'
            checks.append('classified_keyless_text_and_qr_multipart_originals_preserved')
            assert sql("SELECT COUNT(*) FROM payment_followup_intents WHERE sealed_payload LIKE '%FIXTURE_ONLY_GIFT_CODE%'")=='0'
            assert sql("SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id=100 AND sealed_payload LIKE 'achpe1:%'")=='1'
            assert sql("SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id=100 AND body_source_intent_id IS NOT NULL")=='1'
            assert sql("SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id=101 AND sealed_payload LIKE 'achpe1:%'")=='0'
            checks.append('typed_gift_confidentiality_and_ordinary_photo_migration')
            again=php(ROOT,'preview')
            assert all(t['before_bytes']==t['after_bytes'] for t in again['tables'].values())
            migrated=snapshot();php(ROOT,'apply',again['plan_sha256'])
            assert snapshot()==migrated and php(ROOT,'evidence')==before
            checks.append('idempotent_conversion_no_rewrite_or_replay')
            physical_after=inventory(DB)
            new_dump=dump()
            restore(new_dump)
            assert snapshot(restored)==migrated and php(ROOT,'evidence',db=restored)==before
            checks.append('actual_sql_dump_restore_preserves_mixed_original_proofs')
            zip_after,backup_converted=backup(ROOT,'after')
            start=time.monotonic();restore(backup_converted);restore_after_seconds=time.monotonic()-start
            assert snapshot(restored)==migrated and protected(restored)==other
            assert php(ROOT,'evidence',db=restored)==before
            checks.append('actual_application_zip_restores_original_and_converted_pairings')
            physical_restored_after=inventory(restored)
            profile_after=php(ROOT,'profile',db=restored)
            assert all(profile_after[k]==profile_before[k] for k in ('wire','read_rows','report_rows'))
            start=time.monotonic();assert php(ROOT,'recover',db=restored)=={'wire':4};recovery_after_seconds=time.monotonic()-start
            checks.append('restored_original_claim_rejection_explicit_recovery_and_terminal_replay')
            # Unknown or corrupted input is not disposable. The failed
            # preview is read-only and the previously validated data remains.
            sql("UPDATE payment_followup_intents SET sealed_payload='corrupt',updated_at=updated_at WHERE id=1")
            damaged=snapshot();php(ROOT,'preview',fail='message_migration_followup_original_invalid')
            assert snapshot()==damaged
            checks.append('unverifiable_original_blocks_without_mutation')
            checks.extend(php(ROOT,'new',db=restored)['checks'])
            metrics={'rows':sum(t['rows'] for t in plan['tables'].values()),
                'logical_before':sum(t['before_bytes'] for t in plan['tables'].values()),
                'logical_after':sum(t['after_bytes'] for t in plan['tables'].values()),
                'dump_before':len(old_dump),'dump_after':len(new_dump),
                'gzip_before':len(gzip.compress(old_dump,mtime=0)),'gzip_after':len(gzip.compress(new_dump,mtime=0)),
                'app_zip_before':zip_before,'app_zip_after':zip_after,
                'preview_seconds':preview_seconds,'apply_seconds':apply_seconds,
                'restore_before_seconds':restore_before_seconds,'restore_after_seconds':restore_after_seconds,
                'recovery_before_seconds':recovery_before_seconds,'recovery_after_seconds':recovery_after_seconds,
                'physical_before':physical_before,'physical_after':physical_after,
                'physical_restored_before':physical_restored_before,'physical_restored_after':physical_restored_after,
                'profile_before':profile_before,'profile_after':profile_after,'migration_resources':resources,
                'fixture_events':args.events,'fixture_deliveries':args.deliveries,'real_lifecycle':lifecycle,
                'original_distributions':distributions}
            assert metrics['logical_after']<metrics['logical_before'] and metrics['gzip_after']<metrics['gzip_before'],metrics
            assert 0<zip_after<zip_before,metrics
            report={'complete':True,'cases':len(checks),'checks':checks,'metrics':metrics,'source':BASE}
            args.report.write_text(json.dumps(report,indent=2)+'\n')
            print(json.dumps(report))
if __name__=='__main__':main()
