#!/usr/bin/env python3
"""Funded service execution against real PHP/MySQLi and an owned HTTP peer.

The peer models PasarGuard's existing authenticated, unique-name CREATE and
readback contract. It does not certify a deployed provider or Telegram delivery.
"""
from __future__ import annotations
from catalog_fixture import message as catalog_message
from service_matrix import ROUTES, methods_for

import argparse
import contextlib
import tempfile
import tarfile
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import hashlib
import hmac
import shutil
from urllib.parse import parse_qs
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from html import escape
import subprocess
import threading
import time
import re
from urllib.parse import unquote

import database_fixture as owned
from payment_policy_fixture import canonical_override, sql_value
import import_occupancy_fixture as imports

WIRE_SCHEMA="""
CREATE TABLE fixture_markup(id INT AUTO_INCREMENT PRIMARY KEY,
                chat_id BIGINT NOT NULL,message_id BIGINT NOT NULL,markup TEXT NULL) ENGINE=InnoDB;
CREATE TABLE fixture_receipt_projection(id INT AUTO_INCREMENT PRIMARY KEY,
                pay_id BIGINT NOT NULL,chat_id BIGINT NOT NULL,message_id BIGINT NOT NULL,body TEXT,keys_json TEXT) ENGINE=InnoDB;
CREATE TABLE fixture_followup(id INT AUTO_INCREMENT PRIMARY KEY,intent_id BIGINT UNSIGNED NOT NULL,
                recipient VARCHAR(128),text TEXT,mode VARCHAR(20),keys_json TEXT) ENGINE=InnoDB;
CREATE TABLE fixture_telegram (
                id INT AUTO_INCREMENT PRIMARY KEY, intent_id BIGINT UNSIGNED NOT NULL,
                user_id BIGINT NOT NULL, part_no INT NOT NULL,kind VARCHAR(12), qr TEXT, caption TEXT, keys_json TEXT, mode VARCHAR(12)) ENGINE=InnoDB;
"""

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
PHP=r'''<?php
declare(strict_types=1);
mysqli_report($argv[4]==='strict'?MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT:MYSQLI_REPORT_OFF);
define('ACHBOT_PG_TEST_LOOPBACK',true);
require $argv[1].'/src/Services/Execution.php';
require_once $argv[1].'/src/Services/Resolution.php';
require $argv[1].'/src/Services/AutomaticRenewal.php';
require_once $argv[1].'/src/Finance/ServiceDelivery.php';
require_once $argv[1].'/src/Purchase/OrderWrites.php';
require_once $argv[1].'/src/Finance/FundingCheckout.php';
$data='';
require_once $argv[1].'/src/Subscription/AccountDeletion.php';
$GLOBALS['telegramWebhookSecret']=getenv('ACHBOT_FIXTURE_EVIDENCE_KEY')?:'SyntheticServiceDeliveryKey_2026';
function setUser(...$args) {if (($GLOBALS['x']['op']??null)==='telegram_wallet') throw new RuntimeException('unexpected_wallet_wizard_reset');}
function RandomString(...$args) {return bin2hex(random_bytes(10));}
function getServerListKeys() {return '{}';}
function alert(...$args) {$GLOBALS['fixtureAlerts'][]=$args;}
function answerCallbackQuery(...$args) {$GLOBALS['fixtureAlerts'][]=$args;}
function fixtureDeliverySend(string $kind,int $uid,?string $text,?string $keys,?string $mode,$photo=null) {
    global $db,$x;
    $ctx=$GLOBALS['achbotTelegramDiagnosticContext'];
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']!==0)
        throw new RuntimeException('fixture_telegram_inside_transaction');
    $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=?','i',[$ctx['delivery_id']]);
    $p=achbotProviderRow($db,'SELECT * FROM payment_delivery_parts WHERE intent_id=? AND part_no=?','ii',[$d['id'],$ctx['delivery_part']]);
    $a=achbotProviderRow($db,'SELECT * FROM payment_delivery_attempts WHERE intent_id=? AND attempt_no=?','ii',[$d['id'],$ctx['delivery_attempt']]);
    if ($d['state']!=='dispatching' || $p['state']!=='dispatching' || $a['result']!=='dispatching' ||
        (int)$d['attempt_count']!==$ctx['delivery_attempt'] || (int)$p['last_attempt_no']!==$ctx['delivery_attempt'] ||
        $a['dispatch_token']!==$d['dispatch_token'] || (int)$a['part_no']!==$ctx['delivery_part'] ||
        (int)$a['actor_userid']!==(int)($x['op']==='telegram_review' && str_starts_with($x['callback'],'attentionService')?0:($x['actor']??0)) || (int)$d['user_id']!==$uid)
        throw new RuntimeException('fixture_telegram_claim_not_committed');
    $body=function_exists('achbotServiceDeliveryOpenOriginal')?
        achbotServiceDeliveryOpenOriginal($d,$d['effect_id']!==null):
        achbotPaymentEvidenceUnprotect(achbotServiceDeliveryPurpose((int)$d['service_operation_id'],
            (int)$d['ordinal'],(int)$d['effect_id'],(int)$d['order_id']),$d['sealed_payload']);
    $part=$body['parts'][$ctx['delivery_part']-1];
    if ($part['kind']!==$kind || !hash_equals($p['payload_sha256'],achbotDeliveryPartDigest($part)))
        throw new RuntimeException('fixture_part_source');
    $qr=null;
    if ($kind==='qr') {
        $path=$photo instanceof CURLFile?$photo->getFilename():$photo;
        if (!is_string($path) || !is_file($path) || (getimagesize($path)[2]??null)!==IMAGETYPE_PNG ||
            $text!==$part['caption'] || $keys!==null || $mode!==null)
            throw new RuntimeException('fixture_qr_wire');
        // Compare real generated image against original immutable URL.
        if ($x['op']==='deliver') {
            $expected=tempnam(sys_get_temp_dir(),'fixture-qr-');
            try {
                mt_srand(20261124);QRcode::png($part['qr'],$expected,'L',11,4);
                if (hash_file('sha256',$expected)!==hash_file('sha256',$path))
                    throw new RuntimeException('fixture_qr_bytes');
            } finally {unlink($expected);}
        }
        $GLOBALS['fixturePhotoPaths'][]=$path;
        $qr=$part['qr'];
    } elseif ($part['text']!==$text || $part['keys']!==$keys || $part['mode']!==$mode)
        throw new RuntimeException('fixture_text_wire');
    $s=achbotProviderStatement($db,'INSERT INTO fixture_telegram(intent_id,user_id,part_no,kind,qr,caption,keys_json,mode)
        VALUES (?,?,?,?,?,?,?,?)','iiisssss',[$d['id'],$uid,$ctx['delivery_part'],$kind,$qr,$text,$keys,$mode]);$messageId=(int)$s->insert_id;$s->close();
    if (($x['crash_after_part']??null)===$ctx['delivery_part']) exit(29);
    if (array_key_exists($ctx['delivery_part'],$x['responses']??[]))
        return json_decode(json_encode($x['responses'][$ctx['delivery_part']],JSON_THROW_ON_ERROR),false,64,JSON_THROW_ON_ERROR);
    return ($x['unknown_ack']??false)?(object)['ok'=>false]:fixtureMessageAck($uid,$messageId);
}
function sendPhoto($photo,$caption=null,$keys=null,$mode=null,$uid=null) {
    if (isset($GLOBALS['achbotTelegramDiagnosticContext']['followup_id'])) {
        $ack=sendMessage($caption,$keys,$mode,$uid);
        if (($ack->ok??false)===true) $ack->result->message_id=222;
        return $ack;
    }
    return fixtureDeliverySend('qr',$uid,$caption,$keys,$mode,$photo);
}

function sendMessage($text,$keys=null,$mode=null,$uid=null) {
    global $db,$x;
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']!==0)
        throw new RuntimeException('fixture_telegram_inside_transaction');
    $fid=$GLOBALS['achbotTelegramDiagnosticContext']['followup_id']??null;
    if ($fid!==null) {
        $d=achbotProviderRow($db,'SELECT id,state,stage,attempt_count,dispatch_token FROM payment_followup_intents WHERE id=?','i',[$fid]);
        $a=achbotProviderRow($db,'SELECT result,attempt_no,actor_userid,wire_action,wire_recipient,wire_message_id FROM payment_followup_attempts
            WHERE intent_id=? AND dispatch_token=?','is',[$fid,$d['dispatch_token']]);
        if ($d['state']!=='dispatching' || !$a || $a['result']!=='dispatching' ||
            (int)$a['attempt_no']!==(int)$d['attempt_count'] ||
            (int)$a['actor_userid']!==(int)($d['stage']==='receipt_admitted' || $x['op']==='plan_paid' || ($x['op']==='telegram_review' && str_starts_with($x['callback'],'attentionService'))?0:($x['actor']??0)))
            throw new RuntimeException('fixture_followup_claim_not_committed');
        $wireAction=str_starts_with((string)$mode,'edit_text:')?'edit_text':
            (str_starts_with((string)$mode,'edit:')?'edit_keys':'send');
        $wireMessage=$wireAction==='send'?null:(int)substr((string)$mode,strpos($mode,':')+1);
        if ($a['wire_action']!==$wireAction || $a['wire_recipient']!==(string)$uid ||
            ($a['wire_message_id']===null?null:(int)$a['wire_message_id'])!==$wireMessage)
            throw new RuntimeException('fixture_followup_wire_not_committed');
        $s=achbotProviderStatement($db,'INSERT INTO fixture_followup(intent_id,recipient,text,mode,keys_json) VALUES (?,?,?,?,?)',
            'issss',[$d['id'],(string)$uid,$text,$mode,$keys]);$mid=(int)$s->insert_id;$s->close();
        if (isset($x['response'])) return json_decode(json_encode($x['response'],JSON_THROW_ON_ERROR),false,64,JSON_THROW_ON_ERROR);
        return ($x['unknown_ack']??false)?(object)['ok'=>false]:fixtureMessageAck($uid,
            $wireMessage??$mid);
    }
    if ($x['op']==='addon_admin') {
        $GLOBALS['fixtureQuoteMessages'][]=['text'=>$text,'keys'=>json_decode($keys??'null',true)];
        return fixtureMessageAck((int)$GLOBALS['from_id'],12345);
    }
    if ($x['op']==='telegram_addon_quote') {
        $GLOBALS['fixtureQuoteMessages'][]=['text'=>$text,'keys'=>json_decode($keys??'null',true)];
        $actor=(int)$GLOBALS['from_id'];
        $latest=achbotProviderRow($db,'SELECT MAX(id) AS id FROM pays WHERE user_id=?','i',[$actor]);
        return (object)['ok'=>true,'result'=>(object)['message_id'=>200000+(int)$latest['id'],'chat'=>(object)['id'=>$actor]]];
    }
    if ($x['op']==='referral_config') return fixtureMessageAck((int)$uid,12345);
    if (in_array($x['op'],['checkout_discount','rotate_key'],true)) return (object)['ok'=>true];
    return fixtureDeliverySend('text',$uid,$text,$keys,$mode);
}
function bot($method,$data=[]) {
    global $db,$x;
    if ($x['op']==='telegram_wallet' && in_array($method,['editMessageText','editMessageReplyMarkup'],true)) {
        $ref=achbotProviderRow($db,'SELECT * FROM payment_message_refs WHERE chat_id=? AND message_id=?','ii',[(int)$data['chat_id'],(int)$data['message_id']]);
        if (!$ref || $ref['purpose']!=='status' || $ref['retired_reason']!==null ||
            (int)$data['chat_id']!==(int)$GLOBALS['from_id'] ||
            (int)achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']!==0)
            throw new RuntimeException('fixture_wallet_projection_target');
        $GLOBALS['fixtureWalletProjection'][]=$data;
        return fixtureMessageAck((int)$data['chat_id'],(int)$data['message_id']);
    }
    // An acknowledged, possibly late customer receipt may converge after its
    // followup transaction commits. Test the actual projection independently
    // of staff markup and financial-delivery sends.
    if (in_array($x['op'],['followup','maintain_followups'],true) && $method==='editMessageText') {
        $ref=achbotProviderRow($db,"SELECT r.*,p.user_id FROM payment_message_refs r JOIN pays p ON p.id=r.pay_row_id
            WHERE r.chat_id=? AND r.message_id=? AND r.kind='text' AND r.purpose IN ('receipt_view','selector','invoice','status') AND r.retired_reason IS NULL",
            'ii',[(int)$data['chat_id'],(int)$data['message_id']]);
        if (!$ref || (int)$ref['user_id']!==(int)$data['chat_id'] ||
            (int)achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']!==0 ||
            ($data['parse_mode']??null)!=='HTML')
            throw new RuntimeException('fixture_receipt_projection_target');
        [$pay,$attempt]=achbotPayUxProjectionSource($db,(int)$ref['pay_row_id']);
        $view=achbotPayUxReceiptView($db,(int)$ref['pay_row_id'],(int)$ref['user_id']);
        // The fixture's delete API deliberately provides no ACK. An old
        // selector/invoice is then sanitized in place, not a receipt edit.
        if ($view && (int)$view['id']!==(int)$ref['id']) {
            $body=achbotMessage('payment.payment_lifecycle.receipt_instruction_retired');
            $keys=inlineKeyboard([]);
        } else {
            $projection=achbotPayUxProjection($db,$pay,$attempt,$view?'receipt_view':$ref['purpose']);
            if (!$projection || $projection[2]) throw new RuntimeException('fixture_receipt_projection_purpose');
            [$body,$keys]=$projection;
        }
        if ($data['text']!==$body || $data['reply_markup']!==$keys)
            throw new RuntimeException('fixture_receipt_projection_content');
        $s=achbotProviderStatement($db,'INSERT INTO fixture_receipt_projection(pay_id,chat_id,message_id,body,keys_json) VALUES (?,?,?,?,?)',
            'iiiss',[(int)$ref['pay_row_id'],(int)$data['chat_id'],(int)$data['message_id'],$data['text'],$data['reply_markup']]);$s->close();
        return fixtureMessageAck((int)$data['chat_id'],(int)$data['message_id']);
    }
    if (!in_array($x['op'],['plan','plan_paid','plan_recover','plan_correct','reassign'],true) || $method!=='editMessageReplyMarkup' ||
        !in_array(array_keys($data),[['chat_id','message_id'],['chat_id','message_id','reply_markup']],true) ||
        (int)achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']!==0)
        throw new RuntimeException('fixture_unexpected_bot_markup');
    $s=achbotProviderStatement($db,'INSERT INTO fixture_markup(chat_id,message_id,markup) VALUES (?,?,?)',
        'iis',[(int)$data['chat_id'],(int)$data['message_id'],$data['reply_markup']??null]);$s->close();
    return fixtureMessageAck((int)$data['chat_id'],(int)$data['message_id']);
}
function achbotNotifyAdmins(...$args) {return true;}
function delMessage(...$args) {}
function editKeys($keys,$msgId,$ci) {return sendMessage($keys,null,'edit:'.$msgId,$ci);}
function editText($msgId,$text,$keys=null,$mode=null,$uid=null) {
    if (isset($GLOBALS['achbotTelegramDiagnosticContext']['followup_id']))
        return sendMessage($text,$keys,'edit_text:'.$msgId,$uid);
    if (($GLOBALS['x']['op']??'')==='addon_admin') return sendMessage($text,$keys,$mode,$uid);
    if (($GLOBALS['x']['op']??'')==='plan_paid') {
        $GLOBALS['fixturePlanEdits'][]=['message'=>$msgId,'body'=>$text];
        return fixtureMessageAck((int)$GLOBALS['from_id'],$msgId);
    }
    if (($GLOBALS['x']['op']??'')!=='telegram_review') throw new RuntimeException('fixture_unexpected_edit');
    $GLOBALS['fixtureReview'][]=['message'=>$msgId,'body'=>$text,'keys'=>json_decode($keys??'null',true),'mode'=>$mode,'user'=>$uid];
    return (object)['ok'=>true];
}

function fixtureAlias(mysqli $db,int $order,int $owner=9002): int {
    $ctx=achbotPgOrderContext($db,$order,true);$o=$ctx['order'];$a=$ctx['account'];
    $id=insertOrder($db,$owner,'',0,2,$o['remark'],'alias-'.$o['uuid'],
        (int)$o['expire_date'],$o['link'],0,time(),0,true);
    achbotRecordImportedOrderOriginLocked($db,$id,$owner,$owner,'pasarguard',2,$o['remark'],
        str_repeat('a',64),['remote_user_id'=>$a['remote_user_id'],'remote_created_at'=>$a['remote_created_at'],
            'remote_username'=>$a['remote_username']],$a['id']);
    achbotProviderBindOrder($db,$a,$id);
    return $id;
}
$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
if (!$db->set_charset('utf8mb4')) throw new RuntimeException('fixture_charset');
$connection=$db;$GLOBALS['admin']=9001;
$x=json_decode($argv[5],true,512,JSON_THROW_ON_ERROR);
if ($x['short_lock_timeout']??false) $db->query('SET SESSION innodb_lock_wait_timeout=2');
if ($x['read_committed']??false) $db->query('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED');
if ($x['qr_local_fail']??false) {
    class QRcode {public static function png(...$args) {throw new RuntimeException('fixture_qr_prepare');}}
}

$GLOBALS['botState']=array_replace(['rewardChannel'=>'@fixture_report'],$x['menu_state']??[]);
if (isset($x['menu_state'])) {
    // Deliberately unrelated webhook user; the notice must not use it.
    $GLOBALS['from_id']=1001;$GLOBALS['userInfo']=['isAdmin'=>0,'is_agent'=>0,'freetrial'=>'used'];
}
$GLOBALS['paymentKeys']=['bankAccount'=>'fixture-bank','holderName'=>'fixture-holder'];
''' + imports.PHP_IMPORT + r'''
try {
    $presentation=['bot_state'=>[],'bot_url'=>'https://bot.fixture.invalid','bot_username'=>'fixture_bot'];
    if ($x['op']==='import_occupancy') $r=fixtureImportOccupancy($db,$x);
    elseif ($x['op']==='step') $r=achbotServiceExecuteStep($db,$x['id'],$presentation,(bool)($x['force']??false));
    elseif ($x['op']==='resolution_preview') {
        $actor=(int)($x['actor']??9001);
        $r=achbotServiceResolutionPreview($db,$x['id'],$actor,9001);
        if ($r) $r['token']=achbotServiceResolutionToken($r,$actor,$x['decision']);
    }
    elseif ($x['op']==='resolve') $r=achbotServiceResolve($db,$x['id'],(int)($x['actor']??9001),9001,$x['decision'],$x['token']);
    elseif ($x['op']==='service_attention') $r=achbotServiceAttentionCaseOpen($db,$x['id']);
    elseif ($x['op']==='auto') $r=achbotServiceAutoRenewAdmit($db,$x['order'],(int)($x['owner']??1001),$x['bot_state']??['renewAutoState'=>'on']);
    elseif ($x['op']==='success_audience_fact') {
        require_once $argv[1].'/src/Customers/Audience.php';
        $row=achbotProviderRow($db,'SELECT id FROM users WHERE userid=?','i',[$x['owner']??1001]);
        $now=(int)$x['now'];$r=[];
        foreach ($x['definitions'] as $definition) {
            $observed=achbotAudienceMatchFact($db,(int)$row['id'],$definition,$now);
            $db->begin_transaction();
            try {
                $definitive=achbotAudienceMatchFact($db,(int)$row['id'],$definition,$now,true);
                if ($observed!==$definitive) throw new RuntimeException('fixture_success_fact_parity');
            } finally {$db->rollback();}
            $r[]=$observed;
        }
    }
    elseif ($x['op']==='success_payment_original') {
        require_once $argv[1].'/src/Finance/ServiceHistory.php';
        $source=achbotServiceSuccessActivitySources(array_keys(achbotServiceSuccessMetrics()),false,true)[0];
        $raw=achbotProviderRow($db,'SELECT '.$source['evidence'].' AS evidence FROM '.$source['from'].
            ' WHERE o.id=? AND ('.$source['predicate'].')','i',[$x['id']]);
        $row=$raw?json_decode($raw['evidence'],true,64,JSON_THROW_ON_ERROR):null;
        $fact=$row?achbotServiceFullSuccessFact($row):null;
        $r=$fact?achbotServiceSuccessPaymentFact($row,$fact):null;
    }
    elseif ($x['op']==='commercial_quote') {
        require_once $argv[1].'/src/Finance/CommercialQuote.php';
        $r=achbotCommercialQuoteRead($db,9001,$x['request'],null,[]);
    }
    elseif ($x['op']==='auto_thresholds') {
        $policy=achbotAutoRenewThresholds($x['bot_state']??[]);
        $r=['policy'=>$policy,'lifecycle'=>$policy===null?null:
            achbotServiceLifecycle($x['observation'],(int)$x['now'],$policy),
            'historical'=>achbotAutoRenewQuoteThresholds(['policy'=>['automatic_renewal'=>[]]]),
            'bad_pinned'=>achbotAutoRenewQuoteThresholds(['policy'=>['automatic_renewal'=>['thresholds'=>null]]])];
    }
    elseif ($x['op']==='subject_facts') {
        $obs=achbotServiceObservation((object)$x['remote'],$x['username']??'subject');
        $facts=achbotServiceEntitlementFacts($obs,(int)$x['now']);
        $r=['facts'=>$facts,'volume_comparisons'=>array_map(
            static fn($p)=>achbotServiceRemainingPercentCompare($facts['volume_ratio'],$p),$x['percentages']??[]),
            'lifecycle'=>achbotServiceLifecycle($obs,(int)$x['now'],['time_seconds'=>0,'volume_bytes'=>0])];
    }
    elseif ($x['op']==='subject_original') {
        require_once $argv[1].'/src/Finance/ServiceConversionFacts.php';
        $row=achbotProviderRow($db,'SELECT '.achbotServiceConversionColumns().',u.id AS owner_row
            FROM service_operations o JOIN users u ON u.id=o.user_row_id
            LEFT JOIN wallet_entries d ON d.id=o.debit_entry_id LEFT JOIN wallet_entries f ON f.id=o.refund_entry_id WHERE o.id=?','i',[$x['id']]);
        $quote=achbotServiceConversionQuote($row);
        $subject=achbotServiceSubjectFacts($quote,(int)$row['userid']);
        $wrong=$quote;$wrong['request']['order_id']++;
        $wrongTarget=$quote;$wrongTarget['target']['physical'].='-other';
        $missing=$quote;unset($missing['request']['policy']['subject_evidence']);
        $r=['subject'=>$subject,'success'=>achbotServiceFullSuccessFact($row)['subject']??null,
            'wrong_owner'=>achbotServiceSubjectFacts($quote,(int)$row['userid']+1),
            'wrong_reference'=>achbotServiceSubjectFacts($wrong,(int)$row['userid']),
            'wrong_target'=>achbotServiceSubjectFacts($wrongTarget,(int)$row['userid']),
            'missing'=>achbotServiceSubjectFacts($missing,(int)$row['userid'])];
    }
    elseif ($x['op']==='subject_history_identity') {
        require_once $argv[1].'/src/Finance/ServiceConversionFacts.php';
        $row=achbotProviderRow($db,'SELECT '.achbotServiceConversionColumns().',u.id AS owner_row
            FROM service_operations o JOIN users u ON u.id=o.user_row_id
            LEFT JOIN wallet_entries d ON d.id=o.debit_entry_id LEFT JOIN wallet_entries f ON f.id=o.refund_entry_id WHERE o.id=?','i',[$x['id']]);
        $f=achbotServiceFullSuccessFact($row);
        $current=['userid'=>$f['userid'],'order_id'=>$f['order_id'],'identity'=>achbotServiceSubjectHistoryIdentity($f['target'])];
        if ($current['identity']===null) throw new RuntimeException('fixture_missing_history_identity');
        $alias=$f;$alias['order_id']++;
        $replacement=$f;$replacement['target']['account']['native']['remote_user_id']++;
        $foreign=$f;$foreign['userid']++;
        $unknown=$f;unset($unknown['target']['account']['native']);
        $r=[achbotServiceSubjectHistoryMatch($current,$f,'reference'),
            achbotServiceSubjectHistoryMatch($current,$alias,'reference'),
            achbotServiceSubjectHistoryMatch($current,$alias,'physical'),
            achbotServiceSubjectHistoryMatch($current,$replacement,'reference'),
            achbotServiceSubjectHistoryMatch($current,$foreign,'physical'),
            achbotServiceSubjectHistoryMatch($current,$unknown,'reference')];
    }
    elseif ($x['op']==='gateway_history') {
        require_once $argv[1].'/src/Finance/PaymentLifecycle.php';
        $r=achbotCustomerHistoryCount($db,(int)$x['owner'],(string)$x['metric'],0,'older',false,time());
    }
    elseif ($x['op']==='sales_snapshot') {
        require_once $argv[1].'/src/Finance/ServiceHistory.php';
        $r=array_map('intval',achbotProviderRow($db,"SELECT COUNT(*) AS n,
            COALESCE(SUM(amount),0) AS total,COALESCE(SUM(wallet_origin),0) AS wallet_count,
            COALESCE(SUM(CASE WHEN wallet_origin THEN amount ELSE 0 END),0) AS wallet_total
            FROM (".achbotServiceSalesSql().") s"));
    }
    elseif ($x['op']==='due') {
        $other=null;
        if (isset($x['block_service'])) {
            $other=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
            if (!$other->set_charset('utf8mb4')) throw new RuntimeException('fixture_charset');
            $lock=achbotServiceExecutionLock($other,$x['block_service']);
            if ((int)achbotProviderRow($other,'SELECT GET_LOCK(?,0) AS acquired','s',[$lock])['acquired']!==1)
                throw new RuntimeException('fixture_block_due_service');
        }
        try {$r=achbotServiceExecuteDue($db,$x['limit'],10.0,$presentation);}
        finally {if ($other!==null) $other->close();}
    }
    elseif ($x['op']==='deliver') {
        $other=null;
        if ($x['block_account']??false) {
            $other=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
            if (!$other->set_charset('utf8mb4')) throw new RuntimeException('fixture_charset');
            $d=achbotProviderRow($db,'SELECT order_id FROM payment_delivery_intents WHERE id=?','i',[$x['id']]);
            $name=achbotPhysicalSessionLockName($other,achbotPgServiceAccountLock($other,(int)$d['order_id']));
            if ((int)achbotProviderRow($other,'SELECT GET_LOCK(?,0) AS acquired','s',[$name])['acquired']!==1)
                throw new RuntimeException('fixture_delivery_block_account');
        }
        mt_srand(20261124);
        try {$r=achbotServiceDeliveryDispatch($db,$x['id'],(int)($x['actor']??0),(int)($x['part']??0),$x['confirmation']??null);}
        finally {if ($other!==null) $other->close();}
    }
    elseif ($x['op']==='preview_delivery') {
        $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=?','i',[$x['id']]);
        $p=achbotProviderRow($db,'SELECT * FROM payment_delivery_parts WHERE intent_id=? AND part_no=?','ii',[$x['id'],$x['part']]);
        $r=achbotDeliveryPartRedriveToken($d,$p,$x['actor']);
    }
    elseif ($x['op']==='maintain_delivery') $r=achbotDeliveryMaintainPending($db,$x['limit'],10.0);
    elseif (in_array($x['op'],['telegram_wallet','telegram_approval'],true)) {
        $from_id=(int)($x['sender']??($x['op']==='telegram_approval'?9001:1001));$chat_id=$from_id;$callbackId='fixture-callback';
        $userInfo=achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$from_id]);
        $text='';$botUrl='https://bot.fixture.invalid/';$botUsername='fixture_bot';$botToken='999999:fixture-only';
        $botState=$GLOBALS['botState']+['walletState'=>'on','remark'=>'digits'];
        $data=$x['callback'];$GLOBALS['fixtureAlerts']=[];$GLOBALS['fixtureWalletProjection']=[];
        // Each synthetic draft has its own bot-authored selector, exactly as
        // Telegram sends it. Replay retains that message identity.
        preg_match('/\A(?:pw|pa)_([A-Za-z0-9_-]{1,50})\z/D',$data,$match);
        $p=achbotProviderRow($db,'SELECT id FROM pays WHERE hash_id=?','s',[$match[1]??'']);
        $message_id=100000+(int)($p['id']??0);
        $update=(object)['update_id'=>123456,'callback_query'=>(object)['id'=>$callbackId,'from'=>(object)['id'=>$from_id],
            'data'=>$data,'message'=>(object)['message_id'=>$message_id,'chat'=>(object)['id'=>$chat_id,'type'=>($x['group']??false)?'group':'private'],
                'from'=>(object)['id'=>999999,'is_bot'=>true],
                'reply_markup'=>(object)['inline_keyboard'=>[[(object)['callback_data'=>$data]]]]]]];
        if ($x['missing_key']??false) $GLOBALS['telegramWebhookSecret']=null;
        require $argv[1].'/src/Finance/Routes/PaymentActions.php';
        $r=['alerts'=>$GLOBALS['fixtureAlerts'],'projection'=>$GLOBALS['fixtureWalletProjection']];
    }
    elseif ($x['op']==='origin_lock_scope') {
        $blocker=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
        $blocker->set_charset('utf8mb4');
        $blocker->begin_transaction();
        try {
            $other=achbotProviderRow($db,"SELECT id FROM setting WHERE type='PAYMENT_KEYS' LIMIT 1");
            if (!$other) throw new RuntimeException('fixture_missing_unrelated_setting');
            achbotProviderRow($blocker,'SELECT id FROM setting WHERE id=? FOR UPDATE','i',[(int)$other['id']]);
            $db->query('SET SESSION innodb_lock_wait_timeout=2');
            $db->begin_transaction();
            try {$r=achbotImportedOrderOrigin($db,(int)$x['order'],true);}
            finally {$db->rollback();}
        } finally {$blocker->rollback();$blocker->close();}
    }
    elseif ($x['op']==='commercial_plan') {
        require_once $argv[1].'/src/Subscription/AccountDetails.php';
        $o=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=?','i',[(int)$x['order']]);
        $a=\AchBot\Subscription\AccountDetails\orderPlanActions($db,$o);
        $r=['origin'=>achbotOrderMayUsePaidPlan($db,$o),'choose'=>$a['choose'],'paid'=>isset($a['paid'])&&$a['paid']!==null];
    }
    elseif ($x['op']==='addon_admin') {
        $from_id=(int)$x['actor'];$chat_id=$from_id;$callbackId='fixture-admin';$message_id=722;
        $userInfo=achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$from_id]);
        $data=$x['callback']??'';$text=$x['text']??'';
        $cancelKey='{}';$removeKeyboard='{}';
        $GLOBALS['fixtureAlerts']=[];$GLOBALS['fixtureQuoteMessages']=[];
        $sender=(object)['id'=>$from_id];$chat=(object)['id'=>$from_id,'type'=>'private'];
        $update=(object)['update_id'=>(int)$x['update_id']];
        if ($data!=='') $update->callback_query=(object)['id'=>$callbackId,'data'=>$data,'from'=>$sender,
            'message'=>(object)['message_id'=>$message_id,'chat'=>$chat]];
        else $update->message=(object)['message_id'=>$message_id,'chat'=>$chat,'from'=>$sender,'text'=>$text];
        register_shutdown_function(static function() use ($db,$from_id) {
            $e=error_get_last();
            if ($e && in_array($e['type'],[E_ERROR,E_PARSE,E_CORE_ERROR,E_COMPILE_ERROR],true)) return;
            echo json_encode(['ok'=>true,'result'=>[
                'messages'=>$GLOBALS['fixtureQuoteMessages'],'alerts'=>$GLOBALS['fixtureAlerts'],
                'step'=>achbotProviderRow($db,'SELECT step FROM users WHERE userid=?','i',[$from_id])['step']
            ]],JSON_THROW_ON_ERROR);
        });
        require $argv[1].'/src/Plans/Intervals.php';
        exit;
    }
    elseif ($x['op']==='matrix_hosted_ipn') {
        require_once $argv[1].'/src/Finance/HostedReceipt.php';
        $r=achbotHostedReceiptIngestIpn($db,$x['raw'],$x['sig']);
    }
    elseif ($x['op']==='historical_checkout') {
        require_once $argv[1].'/src/Finance/CheckoutAdmission.php';
        $p=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$x['pay']]);
        $r=achbotCheckoutHistoricalContext($p);
    }
    elseif ($x['op']==='checkout_expire_draft') {
        require_once $argv[1].'/src/Finance/PaymentLifecycle.php';
        $r=achbotPayUxExpireDraft($db,(int)$x['pay']);
    }
    elseif ($x['op']==='checkout_expire_invoice') {
        require_once $argv[1].'/src/Finance/PaymentLifecycle.php';
        $r=achbotPayUxExpireInvoice($db,(int)$x['pay'],(int)$x['clock']);
    }
    elseif ($x['op']==='historical_checkout_retention') {
        require_once $argv[1].'/src/Finance/DraftRetention.php';
        $id=(int)$x['pay'];$p=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$id]);
        if (!achbotPayUxExpireDraft($db,$id,(int)$p['draft_expires_at']+1)) throw new RuntimeException('fixture_checkout_expire');
        $cutoff=time()+86400;
        $preview=achbotDraftRetentionPreview($db,$id,$cutoff);
        $lease=achbotOriginalDispatchLeaseBegin($db,$id);
        if ($lease!=='owned') throw new RuntimeException('fixture_checkout_retention_lease');
        try {
            $db->begin_transaction();
            $actual=achbotDraftRetentionCompactLocked($db,$id,$cutoff);
            $db->commit();
        } catch (Throwable $e) {$db->rollback();throw $e;}
        finally {achbotOriginalDispatchLeaseEnd($db,$id,$lease);}
        $r=['preview'=>$preview,'actual'=>$actual,'repeat'=>achbotDraftRetentionPreview($db,$id,$cutoff)];
    }
    elseif ($x['op']==='matrix_projection') {
        require_once $argv[1].'/src/Finance/PaymentMessages.php';
        [$p,$a]=achbotPayUxProjectionSource($db,(int)$x['pay']);
        $r=achbotPayUxProjection($db,$p,$a,'status');
    }
    elseif ($x['op']==='checkout_hosted_issue' || $x['op']==='checkout_hosted_verify') {
        require_once $argv[1].'/src/Finance/HostedReceipt.php';
        // No merchant network; use the documented SOAP response contract.
        class SoapClient {
            public function __construct($wsdl,$opts) {
                if ($wsdl!=='https://www.zarinpal.com/pg/services/WebGate/wsdl')
                    throw new RuntimeException('fixture_merchant_endpoint');
            }
            private function record(string $action,array $args): void {
                $db=$GLOBALS['db'];
                if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']!==0)
                    throw new RuntimeException('fixture_merchant_inside_transaction');
                $db->query("INSERT INTO fixture_addon_merchant(action,amount) VALUES ('".$action."',".(int)$args['Amount'].")");
            }
            public function PaymentRequest($args) {
                $this->record('issue',$args);
                return (object)['Status'=>100,'Authority'=>'fixture-addon-'.$GLOBALS['x']['pay']];
            }
            public function PaymentVerification($args) {
                $this->record('verify',$args);
                if ($GLOBALS['x']['fixture_unavailable']??false) throw new RuntimeException('fixture_soap_unavailable');
                return (object)['Status'=>100,'RefID'=>123];
            }
        }
        $uid=(int)$x['actor'];$pid=(int)$x['pay'];
        $method=$x['method']??'zarinpal';
        $r=$x['op']==='checkout_hosted_issue'?
            achbotHostedReceiptIssue($db,$pid,$uid,$method,'https://bot.fixture.invalid/','Fixture',$method==='nowpayments'?'fixture-ipn':null,(string)achbotProviderRow($db,'SELECT hash_id FROM pays WHERE id=?','i',[$pid])['hash_id']):
            achbotHostedReceiptVerify($db,$pid,$uid,$method,$x['reference']??('fixture-addon-'.$pid));
    }
    elseif ($x['op']==='telegram_addon_quote') {
        $from_id=(int)$x['actor'];$chat_id=$from_id;$callbackId='fixture-addon';$message_id=721;
        $userInfo=achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$from_id]);
        $text='';$botUrl='https://bot.fixture.invalid/';$botUsername='fixture_bot';
        $botState=json_decode(achbotProviderRow($db,"SELECT value FROM setting WHERE type='BOT_STATES'")['value'],true)
            +['nowPaymentOther'=>'off','zarinpal'=>'off','nextpay'=>'off','walletState'=>'on'];
        $nowpaymentsIpnSecret=$x['ipn_secret']??'fixture-ipn-secret';
        if (array_key_exists('settlement_policy',$x)) $nowpaymentsSettlementPolicy=$x['settlement_policy'];
        if (isset($x['stale_keys'])) $paymentKeys=array_replace($paymentKeys,$x['stale_keys']);
        $data=$x['callback'];$GLOBALS['fixtureAlerts']=[];$GLOBALS['fixtureQuoteMessages']=[];
        $update=(object)['update_id'=>123456,'callback_query'=>(object)['id'=>$callbackId,'from'=>(object)['id'=>$from_id],
            'data'=>$data,'message'=>(object)['message_id'=>$message_id,'chat'=>(object)['id'=>$chat_id,'type'=>'private']]]];
        require $argv[1].'/src/Finance/Routes/'.(str_starts_with($data,'renewAccount')?'RenewalCheckout':'Extensions').'.php';
        $r=['alerts'=>$GLOBALS['fixtureAlerts'],'messages'=>$GLOBALS['fixtureQuoteMessages']];
    }
    elseif ($x['op']==='original_receipt_quote') {
        require_once $argv[1].'/src/Finance/ManualReceipt.php';
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$x['pay']]);
        $r=achbotManualOriginalServiceQuote($db,$pay,(int)$pay['user_id'],$x['mode']);
    }
    elseif ($x['op']==='telegram_review') {
        $from_id=(int)$x['actor'];$chat_id=(int)($x['chat']??$from_id);
        $callbackId='fixture-review';$message_id=889;$data=$x['callback'];
        $GLOBALS['fixtureAlerts']=[];$GLOBALS['fixtureReview']=[];
        require $argv[1].'/src/Finance/Routes/AutomaticGatewayReview.php';
        $r=['alerts'=>$GLOBALS['fixtureAlerts'],'review'=>$GLOBALS['fixtureReview']];
    }
    elseif ($x['op']==='retired_callback') {
        require_once $argv[1].'/src/Finance/CheckoutAdmission.php';
        $p=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$x['pay']]);
        $r=['modes'=>array_map(static fn($mode)=>achbotCheckoutModeMatchesRequest($p,$mode),['standard','custom','renew','day','volume','sconfig']),
            'provider'=>achbotSupportsProviderType('marzban'),'subject'=>achbotProviderPaymentSubjectServer($db,$p)];
    }

    elseif ($x['op']==='plan_wizard_exact') {
        require_once $argv[1].'/src/Admin/ManagementFlow.php';
        $d=['nonce'=>'0123456789ab','rev'=>1,'kind'=>'plan','stage'=>'title','values'=>[]];
        foreach ([['text',$x['title']],['text','100'],['category','1'],['server','2'],
            ['text','12 h'],['text','500 MB'],['text','fixture exact units']] as [$action,$input])
            achbotPlanWizardAdvance($db,$d,$action,$input);
        achbotPlanWizardPrepare($db,$d);
        achbotPlanWizardAdvance($db,$d,'pick','0');
        achbotPlanWizardAdvance($db,$d,'done','0');
        [$body,$keys]=achbotPlanWizardView($db,$d);
        $db->begin_transaction();
        $id=achbotPlanWizardAdvance($db,$d,'save','0');
        $db->commit();
        $r=['id'=>$id,'review'=>$body,'row'=>achbotProviderRow($db,
            'SELECT duration_seconds,volume_bytes,price FROM server_plans WHERE id=?','i',[$id])];
    }
    elseif ($x['op']==='checkout_insert') {
        require_once $argv[1].'/src/Finance/CheckoutAdmission.php';
        $h=$x['hash'];$uid=(int)($x['actor']??1001);$type=$x['type'];$price=$x['price'];$sid=$type==='INCREASE_WALLET'?0:2;$plan=$type==='INCREASE_WALLET'?0:(int)($x['plan']??7);
        $order=(int)($x['order']??0);$days=(int)($x['days']??0);$volume=(int)($x['volume']??0);
        $count=(int)($x['quantity']??1);$description=(string)($x['description']??'fixture');$agent=(int)($x['agent_bought']??0);
        $snapshot=null;$scoped=false;
        if (isset($x['addon_kind'])) {
            $o=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=?','i',[$order]);
            $context=achbotAddonContext($db,$o);
            $offer=achbotAddonOfferById($db,$x['addon_kind'],$context,(int)$x['offer']);
            if (!$offer) throw new RuntimeException('fixture_offer_missing');
            $snapshot=achbotAddonQuote($o,$context,$x['addon_kind'],$offer,$price);
            $scoped=true;
        }
        $stmt=$db->prepare("INSERT INTO pays(hash_id,user_id,type,price,request_date,state,server_id,plan_id,order_id,day,volume,agent_count,description,addon_scope_snapshot,agent_bought)
            VALUES (?,?,?,?,UNIX_TIMESTAMP(),'pending',?,?,?,?,?,?,?,?,?)");
        $stmt->bind_param('sisiiiiiiissi',$h,$uid,$type,$price,$sid,$plan,$order,$days,$volume,$count,$description,$snapshot,$agent);
        $display=$plan?achbotProviderRow($db,'SELECT * FROM server_plans WHERE id=?','i',[$plan]):[];
        $pricingUser=achbotProviderRow($db,'SELECT is_agent,discount_percent FROM users WHERE userid=?','i',[$uid]);
        $pricingStates=json_decode(achbotProviderRow($db,"SELECT value FROM setting WHERE type='BOT_STATES'")['value'],true);
        $pricing=$x['pricing_policy']??achbotAgencyQuotePolicy($pricingUser,$pricingStates,$plan,$sid);
        $route=$type==='RENEW_ACCOUNT'?'renew':($scoped?($x['addon_kind']??null):null);
        $managed=$route===null?null:['route'=>$route,'order_id'=>$order];
        $r=achbotPayUxInsertDraft($db,$uid,$stmt,$pricing,$scoped,$display,['remark'=>$x['naming_mode']??'digits'],null,$managed);
        $stmt->close();
    }
    elseif ($x['op']==='attention_receipt') {
        require_once $argv[1].'/src/Finance/GatewayClient.php';
        $r=achbotGatewayAttentionCaseOpen($db,(int)$x['pay']);
    }
    elseif ($x['op']==='receipt_outcome') {
        require_once $argv[1].'/src/Finance/CheckoutRoutes.php';
        $r=achbotCheckoutReceiptOutcome($db,(int)$x['pay']);
    }
    elseif ($x['op']==='checkout_pin') {
        require_once $argv[1].'/src/Finance/CheckoutAdmission.php';
        $db->begin_transaction();
        achbotProviderPinPayment($db,$x['pay']);
        $p=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? FOR UPDATE','i',[$x['pay']]);
        $plan=achbotProviderRow($db,'SELECT * FROM server_plans WHERE id=?','i',[(int)$p['plan_id']]);
        achbotCheckoutSealDraftLocked($db,$x['pay'],$p,$plan,['remark'=>'digits']);
        $db->commit();$r=true;
    }
    elseif ($x['op']==='checkout_method_view') {
        require_once $argv[1].'/src/Purchase/CheckoutPresentation.php';
        $view=achbotCheckoutDraftView($db,(int)$x['pay'],(int)($x['actor']??1001),[]);
        if (!$view) throw new RuntimeException('fixture_method_view_unavailable');
        $r=['choices'=>$view['service_payment_choices']??null,'networks'=>$view['payment_networks'],
            'context'=>$view['context'],'body'=>achbotCheckoutBenefitCard($view,false,false),
            'historical'=>achbotCheckoutHistoricalContext($view['pay'])];
    }
    elseif ($x['op']==='checkout_discount') {
        require_once $argv[1].'/src/Finance/Discounts.php';
        $r=achbotDiscountApplyCode($db,(int)$x['pay'],$x['code'],(int)($x['actor']??1001),[]);
    }
    elseif ($x['op']==='checkout_discount_remove') {
        require_once $argv[1].'/src/Finance/Discounts.php';
        $r=achbotDiscountRemove($db,(int)$x['pay'],(int)($x['actor']??1001),[],$x['hash']);
    }
    elseif ($x['op']==='original_staff_caption') {
        require_once $argv[1].'/src/Finance/ManualCheckoutPresentation.php';
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$x['pay']]);
        $actor=achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[(int)$pay['user_id']]);
        $r=achbotReceiptStaffCaption($db,$pay,$x['mode'],'bank_transfer',$actor);
    }
    elseif ($x['op']==='promotion_report') {
        require_once $argv[1].'/src/Finance/PromotionReports.php';
        $r=achbotPromotionReport($db,(int)$x['rule']);
    }
    elseif ($x['op']==='checkout_wallet') {
        require_once $argv[1].'/src/Finance/CheckoutAdmission.php';
        $r=achbotCheckoutWallet($db,$x['hash'],(int)($x['actor']??1001),['remark'=>'digits']);
    }
    elseif ($x['op']==='service_reward_recover') {
        require_once $argv[1].'/src/Finance/ServiceRewards.php';
        $r=achbotServiceRewardRecoverBatch($db,9001,(int)($x['limit']??100));
    }
    elseif ($x['op']==='service_reward_settle') {
        require_once $argv[1].'/src/Finance/ServiceRewards.php';
        $r=achbotServiceRewardTrySettle($db,(int)$x['actor'],(int)$x['id'],9001);
    }
    elseif ($x['op']==='checkout_manual') {
        require_once $argv[1].'/src/Finance/ManualReceipt.php';
        $GLOBALS['botState']['cartToCartState']='on';
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$x['pay']]);
        $method=$x['method']??'bank_transfer';$uid=(int)($x['actor']??1001);
        $r=achbotManualClaim($db,$pay,$method,$uid,$x['network']??null);
        if ($r && ($x['submit']??false)) {
            require_once $argv[1].'/src/Finance/ReceiptNotices.php';
            $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[(int)$pay['id']]);
            $caption='fixture receipt';
            if ($x['original_caption']??false) {
                require_once $argv[1].'/src/Finance/ManualCheckoutPresentation.php';
                $actor=achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$uid]);
                $caption=achbotReceiptStaffCaption($db,$pay,achbotCheckoutMode($pay),$method,$actor);
                if (!is_string($caption)) throw new RuntimeException('fixture_original_caption');
            }
            if (!achbotManualAdmitReceipt($db,$pay,$method,$uid,'fixture-photo',$caption,inlineKeyboard([])))
                throw new RuntimeException('fixture_manual_admission');
            $notice=achbotProviderRow($db,"SELECT id FROM payment_followup_intents WHERE pay_row_id=? AND stage='receipt_admitted' AND recipient='9001'",'i',[(int)$pay['id']]);
            if (achbotFollowupDispatchOne($db,(int)$notice['id'])!=='acknowledged')
                throw new RuntimeException('fixture_manual_receipt');
        }
    }
    elseif ($x['op']==='checkout_manual_start') {
        require_once $argv[1].'/src/Finance/PaymentLifecycle.php';
        $r=achbotPayUxStartManualReceipt($db,(int)$x['pay'],$x['method']??'bank_transfer',(int)$x['actor']);
    }
    elseif ($x['op']==='checkout_approve') {
        require_once $argv[1].'/src/Finance/CheckoutRoutes.php';
        $r=achbotCheckoutApproveReceipt($db,$x['hash'],(int)($x['actor']??9001),9001);
    }
    elseif ($x['op']==='checkout_reject') {
        require_once $argv[1].'/src/Finance/CheckoutRoutes.php';
        require_once $argv[1].'/src/Finance/GatewayClient.php';
        $pid=(int)$x['pay'];$lease=achbotOriginalDispatchLeaseBegin($db,$pid);
        if ($lease!=='owned') throw new RuntimeException('fixture_reject_lease');
        try {
            if (!$db->begin_transaction()) throw new RuntimeException('fixture_reject_begin');
            try {
                $owner=(int)($x['owner']??1001);
                $pay=achbotCheckoutRejectReceiptLocked($db,$pid,$owner,(int)($x['actor']??9001),9001,$x['hash']);
                achbotFollowupInsertLocked($db,$pay,'manual_reject','customer','send',(string)$owner,null,
                    ['text'=>'fixture original rejection','keys'=>null,'mode'=>'HTML']);
                if (!$db->commit()) throw new RuntimeException('fixture_reject_commit');
                $r=true;
            } catch (Throwable $e) {$db->rollback();throw $e;}
        } finally {achbotOriginalDispatchLeaseEnd($db,$pid,$lease);}
    }
    elseif ($x['op']==='manual_receipt') {
        require_once $argv[1].'/src/Finance/ManualReceipt.php';
        $pid=$x['pay'];$pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$pid]);
        require_once $argv[1].'/tools/admitted_receipt_fixture.php';
        $issued=fixtureManualReceiptIssue($db,$pid,1001,'bank_transfer',$x['id']);
        if ($issued['status']!=='issued') throw new RuntimeException('fixture_manual_issue');
        require_once $argv[1].'/src/Finance/ReceiptNotices.php';
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=?','i',[$pid]);
        if (!achbotManualAdmitReceipt($db,$pay,'bank_transfer',1001,'fixture-photo','fixture receipt',inlineKeyboard([])))
            throw new RuntimeException('fixture_manual_admission');
        $notice=achbotProviderRow($db,"SELECT id FROM payment_followup_intents WHERE pay_row_id=? AND stage='receipt_admitted' AND recipient='9001'",'i',[$pid]);
        if (achbotFollowupDispatchOne($db,(int)$notice['id'])!=='acknowledged')
            throw new RuntimeException('fixture_manual_receipt');
        $r=achbotCheckoutSettleReceipt($db,$pid,1001,'manual',[],(int)($x['actor']??9001),9001);
    }
    elseif ($x['op']==='referral_config') {
        require_once $argv[1].'/src/Admin/ReferralSettings.php';
        $actor=9001;$GLOBALS['from_id']=$actor;
        $chat=(object)['id'=>$actor,'type'=>'private'];$sender=(object)['id'=>$actor];
        $cached=achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$actor]);
        $start=(object)['update_id'=>12340,'callback_query'=>(object)['data'=>'editInviteAmount','from'=>$sender,
            'message'=>(object)['message_id'=>12340,'chat'=>$chat,'from'=>(object)['is_bot'=>true]]]];
        if (!achbotReferralSettingsRoute($db,$actor,$start,$cached,'{"keyboard":[]}'))
            throw new RuntimeException('fixture_referral_start');
        $cached=achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$actor]);
        $input=(object)['update_id'=>12341,'message'=>(object)['from'=>$sender,'chat'=>$chat,'message_id'=>12341,'text'=>$x['value']]];
        if (!achbotReferralSettingsRoute($db,$actor,$input,$cached,'{"keyboard":[]}'))
            throw new RuntimeException('fixture_referral_save');
        $r=achbotPurchaseReferralPolicyAmount($db);
    }
    elseif ($x['op']==='referral') $r=achbotServiceReferralComplete($db,$x['id'],9001);
    elseif ($x['op']==='maintain_referrals') $r=achbotServiceReferralMaintainPending($db,9001,$x['limit'],10.0);
    elseif ($x['op']==='followup') $r=achbotFollowupDispatchOne($db,$x['id'],(int)($x['actor']??0),$x['confirmation']??null);
    elseif ($x['op']==='historical_auto_report_stage') {
        require_once $argv[1].'/src/Finance/ServiceReports.php';
        $db->begin_transaction();
        [$op,$quote]=achbotServiceReadLocked($db,(int)$x['owner'],(int)$x['id']);
        $content=achbotServiceAutoRenewReportContent($db,$op,$quote);
        // Model the old wording at the original authenticated staging boundary.
        // Never edit a sealed packet or synthesize an ACK journal.
        $content['text'].="\n".$x['historical_copy'];
        achbotFollowupStoreLocked($db,null,(int)$op['id'],'auto_renewal_report','service_admin','send',
            (string)$x['recipient'],null,achbotServiceReportFingerprintLocked($db,$op,$quote,'auto_renewal_report'),$content);
        $r=(int)$db->insert_id;
        $db->commit();
    }
    elseif ($x['op']==='historical_delivery_fact') {
        require_once $argv[1].'/src/Finance/DeliveryRetention.php';
        $target=achbotProviderRow($db,'SELECT id,service_operation_id,user_id,effect_id FROM payment_delivery_intents WHERE id=?','i',[(int)$x['id']]);
        $names=achbotDeliveryRetentionLeaseNames($db,$target);
        $owned=[];
        try {
            foreach ($names as $name) {
                if ((int)achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS n','s',[$name])['n']!==1)
                    throw new RuntimeException('fixture_delivery_lease');
                $owned[]=$name;
            }
            $db->begin_transaction();
            $r=achbotDeliveryRetentionFactLocked($db,$target,time()+86400,(bool)$x['preview']);
            $db->commit();
        } finally {
            foreach (array_reverse($owned) as $name) achbotProviderRow($db,'SELECT RELEASE_LOCK(?) AS n','s',[$name]);
        }
    }
    elseif ($x['op']==='historical_followup_fact') {
        require_once $argv[1].'/src/Finance/FollowupRetention.php';
        $target=achbotProviderRow($db,'SELECT id,service_operation_id,wallet_entry_id,pay_row_id,operational_ref,stage,kind,role,recipient,message_id FROM payment_followup_intents WHERE id=?','i',[(int)$x['id']]);
        $name=achbotFollowupLeaseName($db,$target);
        if ((int)achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS n','s',[$name])['n']!==1)
            throw new RuntimeException('fixture_followup_lease');
        try {
            $db->begin_transaction();
            $r=achbotFollowupRetentionFactLocked($db,$target,time()-90*86400,(bool)$x['preview']);
            $db->commit();
        } finally {achbotProviderRow($db,'SELECT RELEASE_LOCK(?) AS n','s',[$name]);}
    }
    elseif ($x['op']==='delivery_retention') {
        require_once $argv[1].'/src/Storage/Maintenance.php';
        $start=achbotStorageBeginPreview($db,9001,9001,$x['category']??'delivery');
        if ($start['status']!=='previewing') throw new RuntimeException('fixture_retention_preview');
        $token=$start['request']['token'];
        $drain=static function() use($db,$token) {
            do {
                $r=achbotStorageSlice($db,9001,100);
                if (!in_array($r['status'],['progress','ready','done'],true))
                    throw new RuntimeException('fixture_retention_'.$r['status']);
            } while ($r['status']==='progress');
            return achbotStorageRequest($db,$token);
        };
        $preview=$drain();
        if ($x['preview']??false) {
            achbotStorageControl($db,9001,9001,$token,(int)$preview['control_version'],'cancel');
            $r=$preview;
        } else {
            $c=achbotStorageControl($db,9001,9001,$token,(int)$preview['control_version'],'confirm');
            if ($c['status']!=='queued') throw new RuntimeException('fixture_retention_confirm');
            $r=['preview'=>$preview,'done'=>$drain()];
        }
    }
    elseif ($x['op']==='delivery_conversion') {
        require_once $argv[1].'/src/Finance/ServiceConversionFacts.php';
        $row=achbotProviderRow($db,'SELECT '.achbotServiceConversionColumns().' FROM service_operations o'.
            achbotServiceConversionJoins().' WHERE o.id=?','i',[$x['id']]);
        $row=achbotServiceConversionRetainedPage($db,[$row])[0];
        $r=achbotServiceConversionFacts($row,achbotServiceConversionQuote($row));
    }
    elseif ($x['op']==='delivery_historical') {
        require_once $argv[1].'/src/Finance/ServiceReports.php';
        $db->begin_transaction();
        try {
            [$op,$quote]=achbotServiceReadLocked($db,1001,$x['id']);
            $r=achbotServiceCompletionReportSourceLocked($db,$op,$quote,true);
            $db->rollback();
        } catch (Throwable $e) {$db->rollback();throw $e;}
        $r=['fingerprint'=>$r['fingerprint'],'accounts'=>$r['accounts'],'delivered'=>$r['delivered']];
    }
    elseif ($x['op']==='delivery_promotion_report') {
        require_once $argv[1].'/src/Finance/PromotionReports.php';
        $r=achbotPromotionReport($db,$x['rule']);
    }
    elseif ($x['op']==='delivery_ad_ack') {
        require_once $argv[1].'/src/Broadcast/Attribution.php';
        $job=achbotProviderRow($db,'SELECT * FROM send_list WHERE id=?','i',[$x['job']]);
        $owner=achbotProviderRow($db,'SELECT id FROM users WHERE userid=1001');
        $db->begin_transaction();
        try {
            achbotAdRecordAckLocked($db,$job,(int)$owner['id'],1001,$x['token'],time()-2);
            $db->commit();
        } catch (Throwable $e) {$db->rollback();throw $e;}
        $r=achbotAdTouch($db,1001,$x['token'],123456,time()-1,time());
    }
    elseif ($x['op']==='delivery_ad_report') {
        require_once $argv[1].'/src/Broadcast/AdvertisingReports.php';
        $r=achbotAdReport($db,$x['job']);
    }
    elseif ($x['op']==='retain_followup') {
        require_once $argv[1].'/src/Finance/FollowupRetention.php';
        // A synthetic future observation clock represents age without
        // rewriting the original sealed financial/Native fixture.
        $cutoff=time()+86400;
        $target=achbotFollowupRetentionNext($db,$cutoff,$x['id'],$x['id']-1);
        if (!$target) $r=['eligible'=>false,'payload_bytes'=>0,'reason'=>null];
        else {
            $name=achbotFollowupLeaseName($db,$target);
            if ((int)achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$name])['acquired']!==1)
                throw new RuntimeException('fixture_retention_lease');
            try {
                $db->begin_transaction();
                $r=achbotFollowupRetentionFactLocked($db,$target,$cutoff,$x['preview']??false);
                $db->commit();
            } catch (Throwable $error) {$db->rollback();throw $error;}
            finally {achbotProviderRow($db,'SELECT RELEASE_LOCK(?)','s',[$name]);}
        }
    }
    elseif ($x['op']==='preview_followup') {
        require_once $argv[1].'/src/Finance/FollowupAttempts.php';
        $r=achbotFollowupRedriveToken(achbotProviderRow($db,'SELECT * FROM payment_followup_intents WHERE id=?','i',[$x['id']]),$x['actor']);
    }
    elseif ($x['op']==='claim_followup') {
        require_once $argv[1].'/src/Finance/FollowupAttempts.php';
        $db->begin_transaction();
        $intent=achbotProviderRow($db,'SELECT * FROM payment_followup_intents WHERE id=? FOR UPDATE','i',[$x['id']]);
        $r=achbotFollowupAttemptClaimLocked($db,$intent,0,null,achbotFollowupDefaultWire($intent));
        $db->commit();
    }
    elseif ($x['op']==='maintain_followups') {
        $other=null;
        if (isset($x['block_service']) || isset($x['block_report'])) {
            $other=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
            if (!$other->set_charset('utf8mb4')) throw new RuntimeException('fixture_charset');
            $lock=isset($x['block_report'])?achbotFollowupLeaseName($other,achbotProviderRow($other,'SELECT * FROM payment_followup_intents WHERE id=?','i',[$x['block_report']])):achbotServiceExecutionLock($other,$x['block_service']);
            if ((int)achbotProviderRow($other,'SELECT GET_LOCK(?,0) AS acquired','s',[$lock])['acquired']!==1)
                throw new RuntimeException('fixture_block_service');
        }
        try {$r=achbotFollowupMaintainOriginalPending($db,$x['limit'],10.0);}
        finally {if ($other!==null) $other->close();}
    }
    elseif ($x['op']==='plan') $r=achbotPhysicalSelectPlan($db,$x['order'],$x['plan'],
        (int)($x['actor']??1001),(bool)($x['admin_intent']??false));
    elseif ($x['op']==='plan_lease_name') {
        $order=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=?','i',[$x['order']]);
        $r=achbotPhysicalSessionLockName($db,achbotPhysicalLockName($db,$order));
    }
    elseif ($x['op']==='plan_paid') {
        require_once $argv[1].'/src/Subscription/ChangePlan.php';
        $from_id=(int)$x['actor'];$botToken='999999:fixture-only';
        $GLOBALS['fixtureAlerts']=[];$GLOBALS['fixturePlanEdits']=[];
        $order=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=?','i',[$x['order']]);
        $context=$from_id===9001?'a':'c';
        $states=['changePlanState'=>'on'];
        $catalogue=achbotChangePlanKeyboard($db,$order,$states,$context);
        $action='confirmChangePlan_'.$x['order'].'_'.$x['plan'];
        $source=(object)['message_id'=>81,'from'=>(object)['id'=>999999,'is_bot'=>true],
            'chat'=>(object)['id'=>$from_id,'type'=>'private'],
            'reply_markup'=>json_decode($catalogue['keys'],false,512,JSON_THROW_ON_ERROR)];
        $update=(object)['update_id'=>123456,'callback_query'=>(object)['from'=>(object)['id'=>$from_id],
            'data'=>$action,'message'=>$source]];
        if (!\AchBot\Telegram\Conversation\verifiedCallback($update,$from_id,81))
            throw new RuntimeException('fixture_paid_plan_not_selectable');
        achbotChangePlanRoute($db,$update,$action,$states,$from_id,9001);
        $r=['alerts'=>$GLOBALS['fixtureAlerts'],'edits'=>$GLOBALS['fixturePlanEdits']];
    }
    elseif ($x['op']==='plan_recover') $r=achbotPhysicalRecoverPlan($db,$x['journal'],9001,$x['order']);
    elseif ($x['op']==='plan_correct') $r=achbotPhysicalCorrectPlan($db,$x['journal'],9001,$x['order']);
    elseif ($x['op']==='rotate_key') {
        require_once $argv[1].'/src/Panel/ProviderAdmin.php';
        $from_id=9001;$data='';$text=$x['key'];$cancelKey='{}';$message_id=1;$chat_id=9001;
        $userInfo=achbotProviderRow($db,'SELECT * FROM users WHERE userid=9001');
        $update=(object)['update_id'=>1234,'message'=>(object)['text'=>$text,
            'from'=>(object)['id'=>9001],'chat'=>(object)['type'=>'private','id'=>9001]]];
        $r=achbotHandleProviderAdmin();
    }
    elseif ($x['op']==='reassign') $r=achbotReassignLogicalServer($db,$x['order'],$x['server'],9001,true);
    elseif (in_array($x['op'],['delete','local_delete'],true)) {
        $o=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=?','i',[$x['order']]);
        if (!$o) $r='missing';
        elseif ($x['op']==='delete') $r=achbotSubscriptionDeleteConfirmed($db,$o,true);
        else $r=achbotAutoRenewPrepareDeletion($db,(int)$o['id']) &&
            achbotAutoRenewFinalizeDeletion($db,(int)$o['id'],(int)$o['server_id'],false,'local',9001);
    }
    elseif ($x['op']==='claim_delivery') {
        $db->begin_transaction();
        $d=achbotProviderRow($db,'SELECT * FROM payment_delivery_intents WHERE id=? FOR UPDATE','i',[$x['id']]);
        $p=achbotProviderRow($db,'SELECT *,1 AS due FROM payment_delivery_parts WHERE intent_id=? AND part_no=? FOR UPDATE','ii',[$x['id'],$x['part']??1]);
        $r=achbotDeliveryPartClaimLocked($db,$d,$p);$db->commit();
    }
    else {
        if (!$db->begin_transaction()) throw new RuntimeException('fixture_begin');
        $r=match($x['op']) {
            'issue'=>achbotServiceIssueLocked($db,(int)($x['owner']??1001),'fixture',$x['ref'],$x['quote']),
            'fund'=>achbotServiceFundLocked($db,(int)($x['owner']??1001),$x['id']),
            'alias'=>fixtureAlias($db,$x['order'],(int)($x['owner']??9002)),
            'pin'=>achbotCheckoutPinReceiptLocked($db,$x['pay'],1001),
            'settle'=>achbotCheckoutSettleReceiptLocked($db,$x['pay'],1001,'nextpay',
                ['reference'=>$x['reference'],'status'=>0,'amount'=>100]),

        };
        if (!$db->commit()) throw new RuntimeException('fixture_commit');
    }
    foreach ($GLOBALS['fixturePhotoPaths']??[] as $path) if (file_exists($path)) throw new RuntimeException('fixture_qr_temp_leaked');
    if ($x['lost_ack']??false) exit(19);
    echo json_encode(['ok'=>true,'result'=>$r],JSON_THROW_ON_ERROR);
} catch(Throwable $e) {
    $db->rollback();
    $failure=['ok'=>false,'reason'=>$e->getMessage()]+array_intersect_key(achbotDiagnosticLocalFailure($e),['sql_errno'=>true]);
    if ($x['concurrent_reward_admission']??false) $failure['location']=basename($e->getFile()).':'.$e->getLine();
    echo json_encode($failure,JSON_THROW_ON_ERROR);
}
'''

from operational_report_fixture import with_message_ack
PHP=with_message_ack(PHP)

@contextlib.contextmanager
def catalogue_baseline(legacy):
    """Use the actual published runtime and schema, not a reconstructed
    approximation. The migration-only section needs the old Git object."""
    if not legacy:
        yield ROOT
        return
    revision='4388c58c09764ba709de0efb43dc8eebc5b54608'
    assert subprocess.check_output(['git','rev-parse',revision+'^{tree}'],cwd=ROOT,text=True).strip()=='acb230437b8bbb725f3b54f298360affaa1b928b'
    with tempfile.TemporaryDirectory(prefix='achbot-282-original-') as d:
        root=Path(d)
        archive=root/'source.tar'
        with archive.open('wb') as f:
            subprocess.run(['git','archive','--format=tar',revision],cwd=ROOT,stdout=f,check=True,timeout=30)
        with tarfile.open(archive) as tf:tf.extractall(root,filter='data')
        archive.unlink()
        yield root


def run_fixture_php(work,env,driver,source_root,fixture_db,mysqli_mode,op,**kw):
    return subprocess.run(['php','-n','-d','extension=mysqlnd','-d','extension=mysqli','-d','extension=curl','-d','extension=gd','-d','extension=mbstring','-d','extension=ctype',
        '-d','allow_url_fopen=0','-d','disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail',
        str(driver),str(source_root),str(work/'mysql.sock'),fixture_db,mysqli_mode,json.dumps(dict(op=op,**kw))],
        env=env,text=True,encoding="utf-8",capture_output=True,timeout=25)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-disposable',required=True,action='store_true')
    ap.add_argument('--report',type=Path)
    focus=ap.add_mutually_exclusive_group()
    sections=('core','commerce','names','bulk','payment-actions','delivery-identity','reports','matrix','matrix-buy-variants','subject-evidence')
    focus.add_argument('--section',choices=('all',*sections,'plan-recovery','referral','resolution','catalogue-migration'),default='all',
        help='all runs the original combined suites; matrix sections require their own disposable database')
    # Keep the established focused developer entrypoints as aliases.
    for flag,section in (
        ('plan-recovery','plan-recovery'),('resolution','resolution'),
        ('referral-agent','referral'),('bulk-report','bulk'),
        ('zero-commercial','commerce'),('name-collision','names'),
        ('report-revisions','reports'),('payment-actions','payment-actions'),
        ('delivery-identity','delivery-identity')):
        focus.add_argument('--'+flag+'-only',dest='section',action='store_const',const=section)
    ap.add_argument('--mysqli-mode',choices=('both','strict','off'),default='both')
    args=ap.parse_args()
    active=set(sections)-{'matrix','matrix-buy-variants','subject-evidence'} if args.section=='all' else {args.section}
    modes=('strict','off') if args.mysqli_mode=='both' else (args.mysqli_mode,)
    if args.section=='bulk' and 'strict' not in modes:
        ap.error('The large report scenario uses strict MySQLi mode')
    cases=[];retention_metrics=[]
    legacy=args.section=='catalogue-migration'
    with catalogue_baseline(legacy) as baseline_root, owned.owned_database(
            baseline_root/'database/current-schema.sql',databases=(DB,),
            seed_sql=owned.historical_seed((baseline_root/'tools/database_fixture.py').read_text()) if legacy else owned.SEED) as (work,env):
        client=['mariadb','--no-defaults','--default-character-set=utf8mb4','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),'-uroot','--batch','--skip-column-names',DB]
        def sql(q):
            p=subprocess.run(client,input=q,text=True,encoding="utf-8",env=env,capture_output=True,timeout=15)
            assert p.returncode==0,(q,p.stderr)
            return p.stdout.strip()
        # The current outbox schedules new reports immediately. Isolate the
        # retry/lease scenario without changing any other report's real state,
        # payload or original schedule; restore its schedule after the check.
        def isolate_followup(rid):
            rows=sql(f"SELECT id,COALESCE(CAST(next_attempt_at AS CHAR),'NULL') FROM payment_followup_intents WHERE id<>{int(rid)} AND state IN ('pending','dispatching')").splitlines()
            ids=[int(row.split('\t',1)[0]) for row in rows]
            if ids:
                sql("UPDATE payment_followup_intents SET next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 HOUR),updated_at=updated_at WHERE id IN ("+','.join(map(str,ids))+")")
            return rows
        def restore_followups(rows):
            for row in rows:
                rid,stamp=row.split('\t',1)
                val='NULL' if stamp=='NULL' else "'"+stamp+"'"
                sql(f"UPDATE payment_followup_intents SET next_attempt_at={val},updated_at=updated_at WHERE id={int(rid)}")
        assert sql('SELECT @@character_set_client,@@character_set_connection,@@character_set_results')=='utf8mb4\tutf8mb4\tutf8mb4'
        lock=threading.Lock()
        users={};requests=[];faults=[];errors=[]
        merchant_responses={};merchant_calls=[]
        entered=threading.Event();release=threading.Event()
        subject_race=None
        next_native_id=0
        def make_user(body,note=None):
            nonlocal next_native_id
            next_native_id+=1
            return dict(body,id=next_native_id,created_at='2026-01-01T00:00:00Z',
                note=body['note'] if note is None else note,used_traffic=0,
                subscription_url='https://fixture.invalid/sub/'+str(next_native_id),
                proxy_settings={'vless':{'id':'fixture'}})
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def reply(self,status,data):
                wire=json.dumps(data).encode()
                self.send_response(status);self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(wire)));self.end_headers()
                try:self.wfile.write(wire)
                except (BrokenPipeError,ConnectionResetError):pass
            def reply_links(self,status,link):
                data=link.encode()
                self.send_response(status);self.send_header('Content-Type','text/plain')
                self.send_header('Content-Length',str(len(data)));self.end_headers()
                self.wfile.write(data)
            def matrix_merchant(self):
                try:
                    wire=self.rfile.read(int(self.headers.get('Content-Length',0)))
                    if self.path.startswith('/matrix/next/'):
                        body={k:v[0] for k,v in parse_qs(wire.decode()).items()}
                    else:body=json.loads(wire) if wire else {}
                    with lock:
                        merchant_calls.append((self.command,self.path,body,self.headers.get('X-Api-Key')))
                        status,payload=merchant_responses[self.path]
                    sql('SET innodb_lock_wait_timeout=2; UPDATE pays SET updated_at=NOW()')
                    return self.reply(status,payload)
                except Exception as e:
                    errors.append(repr(e));return self.reply(500,{})
            def do_GET(self):
                if self.path.startswith('/matrix/'):return self.matrix_merchant()
                try:
                    with lock:
                        public=imports.public_info(self.path,users.values())
                    if public is not None:
                        assert not self.headers.get('X-Api-Key') and not self.headers.get('Authorization')
                        with lock:requests.append(('IMPORT_INFO',self.path))
                        return self.reply(*public)
                    assert self.headers['X-Api-Key'] in ('fixture','fixture-rotated')
                    # Actual SQL writer on another connection proves no open
                    # InnoDB owner/effect lock spans the authenticated request.
                    with lock:
                        is_import_read=self.path.startswith('/api/user/by-id/') and any(
                            u['note']=='independent-native-origin' and str(u['id'])==self.path.rsplit('/',1)[1]
                            for u in users.values())
                    # The supported import rechecks a read-only proof inside
                    # its transaction; this is not a Native service write.
                    if not is_import_read:
                        sql('SET SESSION innodb_lock_wait_timeout=2; UPDATE users SET wallet=wallet WHERE userid=1001')
                    with lock:
                        requests.append(('GET',self.path))
                        if faults and (faults[0]=='get_unavailable' or (faults[0]=='correction_prewrite_get_unavailable' and sql("SELECT COUNT(*) FROM service_plan_changes WHERE provider='pasarguard_correction' AND state='prepared'")!='0')):
                            faults.pop(0);return self.reply(503,{})
                        if self.path=='/api/system':
                            return self.reply(200,{'version':'fixture'})
                        if self.path=='/api/admin':
                            return self.reply(200,{'role':{'is_owner':True,'access':{'require_template':False,'allowed_group_ids':[1,2]}}})
                        if self.path.startswith('/api/groups?'):
                            return self.reply(200,{'total':2,'groups':[
                                {'id':i,'name':'group','is_disabled':False,'inbound_tags':['vless']} for i in (1,2)]})
                        if self.path.startswith('/api/user/by-username/'):
                            u=users.get(unquote(self.path.rsplit('/',1)[1]))
                        elif re.fullmatch(r'/api/user/[0-9]+/subscription/links',self.path):
                            uid=int(self.path.split('/')[3])
                            assert any(v['id']==uid for v in users.values())
                            return self.reply_links(200,'vless://fixture-'+str(uid)+'@example.invalid:443#Original%20name\n')
                        elif self.path.startswith('/api/user/by-id/'):
                            u=next((v for v in users.values() if str(v['id'])==self.path.rsplit('/',1)[1]),None)
                        else:raise AssertionError(self.path)
                    # Both independent authenticated observations must overlap
                    # before either real checkout can reserve the shared award.
                    race=subject_race
                    if race is not None and u is not None and u['id'] in race['ids']:
                        with lock:
                            first=u['id'] not in race['seen']
                            if first:race['seen'].add(u['id'])
                        if first:race['barrier'].wait(10)
                    self.reply(200,u) if u is not None else self.reply(404,{})
                except Exception as e:
                    errors.append(repr(e));self.reply(500,{})
            def do_edit(self):
                try:
                    assert self.headers['X-Api-Key'] in ('fixture','fixture-rotated')
                    path=self.path.split('/')
                    native_id=int(path[4])
                    phase='reset' if self.command=='POST' else 'modify'
                    body=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0)))) if self.command=='PUT' else {}
                    if set(body)=={'group_ids'}:
                        state=sql("SELECT CONCAT(e.provider_state,':',j.state,':',JSON_UNQUOTE(JSON_EXTRACT(e.provider_mutation_snapshot,'$.phase'))) "
                            "FROM service_effects e JOIN service_plan_changes j ON e.provider_mutation_key=CONCAT('plan:',j.id) "
                            f"WHERE e.provider_remote_user_id={native_id}")
                        assert state=='mutating:dispatching:dispatching',state
                        with lock:
                            u=next(v for v in users.values() if v['id']==native_id)
                            requests.append(('PLAN_PUT',body.copy()))
                            fault=faults.pop(0) if faults else ''
                            if fault=='plan_put_unavailable':return self.reply(503,{})
                            u.update(body)
                            ack=u.copy()
                        return self.reply(503 if fault=='plan_put_lost' else 200,{} if fault=='plan_put_lost' else ack)
                    state=sql("SELECT CONCAT(e.provider_state,':',m.phase,':',o.stage,':',m.dispatch_started_at IS NOT NULL) "
                        "FROM service_effects e JOIN service_mutations m "
                        "ON m.account_effect_id=e.id AND e.provider_mutation_key=CONCAT('service:',m.service_operation_id) "
                        "JOIN service_operations o ON o.id=m.service_operation_id "
                        f"WHERE e.provider_remote_user_id={native_id}")
                    assert state=='mutating:'+phase+':dispatching:1',state
                    with lock:
                        u=next(v for v in users.values() if v['id']==native_id)
                        requests.append(('RESET' if phase=='reset' else 'PUT',body.copy()))
                        fault=faults.pop(0) if faults else ''
                        if fault==phase+'_unavailable':return self.reply(503,{})
                        if phase=='reset':
                            assert path[-1]=='reset'
                            u['used_traffic']=0
                        else:
                            assert set(body)<={'data_limit','expire','status'}
                            if fault=='modify_partial':
                                assert set(body)=={'data_limit','expire'}
                                u['data_limit']=body['data_limit']
                            else:u.update(body)
                        ack=u.copy()
                        if fault=='reset_traffic':
                            u['used_traffic']=123
                    if fault==phase+'_lost':return self.reply(503,{})
                    self.reply(200,ack)
                except Exception as e:
                    errors.append(repr(e));self.reply(500,{})
            def do_DELETE(self):
                try:
                    assert self.headers['X-Api-Key']=='fixture'
                    native_id=int(self.path.rsplit('/',1)[1])
                    state=sql("SELECT CONCAT(e.provider_state,':',o.status) FROM service_effects e "
                        "JOIN orders_list o ON o.provider_effect_id=e.id "
                        f"WHERE e.provider_remote_user_id={native_id}")
                    assert state=='mutating:0',state
                    with lock:
                        requests.append(('DELETE',native_id))
                        name=next(k for k,v in users.items() if v['id']==native_id)
                        del users[name]
                    self.send_response(204);self.end_headers()
                except Exception as e:
                    errors.append(repr(e));self.reply(500,{})
            def do_PUT(self):
                self.do_edit()
            def do_POST(self):
                if self.path.startswith('/matrix/'):return self.matrix_merchant()
                if self.path.endswith('/reset'):return self.do_edit()
                try:
                    assert self.path=='/api/user' and self.headers['X-Api-Key']=='fixture'
                    body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                    assert body['note'].startswith('achbot:v1:')
                    # Check committed dispatch intent before every POST.
                    state=sql("SELECT CONCAT(state,':',provider_state) FROM service_effects WHERE operation_id='"+body['note'].split(':')[-1]+"'")
                    assert state=='dispatching:dispatching',state
                    with lock:
                        requests.append(('POST',body.copy()))
                        fault=faults.pop(0) if faults else ''
                        if fault=='post_unavailable':return self.reply(503,{})
                        assert body['username'] not in users,'unexpected duplicate POST'
                        u=make_user(body);users[body['username']]=u
                    if fault=='pause':
                        entered.set()
                        assert release.wait(10)
                    if fault=='lost_response':return self.reply(503,{})
                    if fault=='conflict_after_create':return self.reply(409,{})
                    self.reply(201,u)
                except Exception as e:
                    errors.append(repr(e));self.reply(500,{})
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base='http://127.0.0.1:'+str(server.server_port)
        try:
            execution_root=baseline_root
            plan_columns='days,volume' if legacy else 'duration_seconds,volume_bytes'
            plan_values='30,2' if legacy else '2592000,2147483648'
            if active & {'matrix','matrix-buy-variants'}:
                execution_root=work/'matrix-source'; execution_root.mkdir()
                for directory in ('src','messages','phpqrcode','third_party'):
                    shutil.copytree(ROOT/directory,execution_root/directory)
                (execution_root/'tools').mkdir()
                shutil.copyfile(ROOT/'tools/admitted_receipt_fixture.php',execution_root/'tools/admitted_receipt_fixture.php')
                for file,replacements in {
                    'src/Finance/HostedMethods.php':{
                        'https://nextpay.org/nx/gateway/token':base+'/matrix/next/issue',
                        'https://nextpay.org/nx/gateway/verify':base+'/matrix/next/verify',
                        'https://api.nowpayments.io/v1/invoice':base+'/matrix/np/issue'},
                    'src/Finance/GatewayClient.php':{
                        'https://api.nowpayments.io/v1/payment/':base+'/matrix/np/payment/'},
                }.items():
                    pp=execution_root/file;ss=pp.read_text()
                    for before,after in replacements.items():
                        assert ss.count(before)==1,(file,before)
                        ss=ss.replace(before,after)
                    pp.write_text(ss)
            sql("""INSERT INTO pays(hash_id,user_id,type,price,request_date,state)
                VALUES ('legacy-delivery-fixture',1001,'INCREASE_WALLET',100,1700000000,'paid');""")
            # Seed the actual selected source schema, including the
            # original duplicated fields only on the historical runtime.
            fields='pay_row_id,provider,quote_amount,quote_currency,stage'
            values="id,'nextpay',price,'toman','done'"
            if legacy:
                fields+=',order_hash,local_amount_toman'
                values+=',hash_id,price'
            sql(f"INSERT INTO payment_attempts({fields}) SELECT {values} FROM pays WHERE hash_id='legacy-delivery-fixture'")
            sql("""INSERT INTO referral_awards(pay_row_id,buyer_userid,inviter_userid,amount_toman,state,before_balance,after_balance)
                SELECT id,1001,9002,50,'CONFIRMED',0,50 FROM pays WHERE hash_id='legacy-delivery-fixture';
                INSERT INTO payment_followup_intents(pay_row_id,intent_key,stage,kind,role,recipient,pay_fingerprint,sealed_payload,payload_sha256,state)
                SELECT id,REPEAT('a',64),'referral_reward','send','referral_inviter','9002',REPEAT('b',64),'historical-packet',REPEAT('c',64),'unknown'
                FROM pays WHERE hash_id='legacy-delivery-fixture'""")
            original_award=sql("SELECT id,pay_row_id,amount_toman,state,before_balance,after_balance FROM referral_awards")
            original_report=sql("SELECT id,pay_row_id,sealed_payload,state FROM payment_followup_intents")
            assert sql("SELECT COUNT(*) FROM payment_delivery_intents")=='0'
            assert sql("SELECT COUNT(*) FROM payment_delivery_parts")=='0'
            assert sql("SELECT COUNT(*) FROM payment_delivery_attempts")=='0'
            assert sql("SELECT id,pay_row_id,amount_toman,state,before_balance,after_balance FROM referral_awards")==original_award
            assert sql("SELECT id,pay_row_id,sealed_payload,state FROM payment_followup_intents")==original_report
            assert sql("SELECT COUNT(*) FROM referral_awards WHERE service_operation_id IS NOT NULL")=='0'
            assert sql("SELECT COUNT(*) FROM pays WHERE checkout_operation_id IS NOT NULL")=='0'

            sql(WIRE_SCHEMA)

            sql("INSERT INTO server_categories(id,title,parent,active) VALUES (1,'Fixture category',0,1)")
            sql("INSERT INTO setting(type,value) VALUES ('PAYMENT_KEYS','{\"bankAccount\":\"fixture-bank\",\"holderName\":\"fixture-holder\"}')")
            sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{\"renewAutoState\":\"on\",\"sellState\":\"on\",\"renewAccountState\":\"on\",\"increaseTimeState\":\"on\",\"increaseVolumeState\":\"on\",\"plandelkhahState\":\"on\",\"gbPrice\":10,\"dayPrice\":20}')")
            sql(f"""INSERT INTO server_config(id,panel_url,type,username,password)
                VALUES (2,'{base}','pasarguard','fixture','fixture');
                INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (2,'Fixture PG','100','pgfixture','',1,1);
                UPDATE server_config SET provider_connection_id=2,provider_instance_key=REPEAT('a',32),
                    provider_version='5.5.1',provider_enabled=1 WHERE id=2;
                INSERT INTO server_plans(id,catid,server_id,title,{plan_columns},price,descr,active,date,provider_group_ids)
                VALUES (7,1,2,'Fixture PG',{plan_values},100,'description',1,'fixture','[1,2]');""")
            sql(f"""INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled)
                VALUES (3,'{base}','pasarguard','fixture','fixture',2,REPEAT('a',32),'5.5.1',1);
                INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (3,'Fixture alias','200','pgalias','',1,1);
                INSERT INTO setting(type,value) VALUES ('ACHBOT_PANEL_GROUP','fixture group');
                UPDATE server_info SET panel_group_id=LAST_INSERT_ID() WHERE id IN (2,3);
                INSERT INTO server_plans(id,catid,server_id,title,{plan_columns},price,descr,active,date,provider_group_ids)
                VALUES (8,1,2,'Fixture PG next',{plan_values},100,'description',1,'fixture','[1,2]'),
                       (9,1,3,'Fixture PG alias',{plan_values},100,'description',1,'fixture','[1,2]'),
                       (10,1,2,'Fixture PG group change',{plan_values},100,'description',1,'fixture','[1]');""")
            sql('UPDATE users SET wallet=50000 WHERE userid=9002')
            sql("CREATE TABLE fixture_addon_merchant(id INT AUTO_INCREMENT PRIMARY KEY,action VARCHAR(10),amount INT) ENGINE=InnoDB")
            driver=work/'execution.php';driver.write_text(PHP)
            last_diagnostics=[]
            fixture_report_channel=None
            def php(mysqli_mode,op,*,return_diagnostics=False,fixture_db=DB,**kw):
                if fixture_report_channel is not None:
                    kw['menu_state']={'rewardChannel':fixture_report_channel,**kw.get('menu_state',{})}
                p=run_fixture_php(work,env,driver,execution_root,fixture_db,mysqli_mode,op,**kw)
                if kw.get('crash_after_part'):
                    assert p.returncode==29 and not p.stdout,(p.returncode,p.stdout,p.stderr)
                    return None
                if kw.get('lost_ack'):
                    assert p.returncode==19 and not p.stdout,(p.returncode,p.stdout,p.stderr)
                    return None
                assert p.returncode==0,(p.returncode,p.stdout,p.stderr)
                diagnostics=[]
                for line in p.stderr.splitlines():
                    if line.startswith('[AChBot] '):
                        diagnostics.append(json.loads(line[len('[AChBot] '):]))
                    else:
                        projection=re.match(r'achbot_payment_telegram_edit_deferred pay_id=([0-9]+) ref_id=([0-9]+)',line)
                        if projection:
                            ref=int(projection[2])
                            raise AssertionError((line,sql(f"SELECT pay_row_id,chat_id,message_id,purpose,retired_reason FROM payment_message_refs WHERE id={ref}")))
                        assert line.startswith(('achbot_auto_renew_','achbot_shared_plan_','achbot_shared_transfer_','achbot_subscription_delete_','achbot_plan_correction_')) or (op in ('telegram_wallet','telegram_approval') and line.startswith('achbot_admin_')) or re.fullmatch(r'achbot_followup_ack_unknown id=[1-9][0-9]*|achbot_qr_prepare_failed class=RuntimeException',line),line
                last_diagnostics[:]=diagnostics
                if 'expect_diagnostic' in kw:
                    expected=kw['expect_diagnostic']
                    assert any(all(item.get(k)==v for k,v in expected.items()) for item in diagnostics),(expected,diagnostics)
                try:r=json.loads(p.stdout)
                except ValueError as e:raise AssertionError((op,p.stdout,p.stderr)) from e
                if kw.get('concurrent_reward_admission'):
                    assert r['ok'] or r['reason']=='discount_quote_changed' or r.get('sql_errno') in (1020,1213),r
                    return r
                if kw.get('expect_concurrent_addon_denial'):
                    assert not r['ok'] and (r['reason']=='checkout_addon_changed' or r.get('sql_errno') in (1020,1213)),r
                    return r['reason']
                if 'expect_error' in kw:
                    assert not r['ok'] and r['reason']==kw['expect_error'],r
                    return r['reason']
                assert r['ok'],r
                return (r['result'],diagnostics) if return_diagnostics else r['result']
            def issue(mode,ref,quantity=1,server=2,plan=7,policy=None):
                return php(mode,'issue',ref=mode+'-'+ref,quote=dict(kind='BUY',variant='standard',price=100,
                    server_id=server,plan_id=plan,order_id=0,quantity=quantity,days=30,volume=2,
                    remark=mode+'-'+ref+'-12345',uuid='',naming_mode='digits',explicit_name=False,policy=policy or {}))
            def step(mode,id,status,reason=None):
                r=php(mode,'step',id=id)
                assert r['status']==status and (reason is None or r.get('reason')==reason),(mode,id,r,status,reason,last_diagnostics,sql(f"SELECT stage,kind FROM service_operations WHERE id={id}"))
                return r
            def retry(id):
                sql(f'UPDATE service_operations SET next_attempt_at=NOW(6) WHERE id={id}')
            def fund(mode,id):
                assert php(mode,'fund',id=id)=='funded'
            def assert_details_button(delivery, order, hosted=False):
                row=sql(f"SELECT keys_json FROM fixture_telegram WHERE intent_id={delivery}")
                buttons=json.loads(row)['inline_keyboard']
                expected=[[{'text':catalog_message('renewal.extensions.view_subscription_details'),
                            'callback_data':f'orderDetails{order}_open'}]]
                if hosted:
                    expected.append([{'text':catalog_message('gateway.gateway_return.perform_payment_effect.text.275b4903d9'),
                                      'callback_data':'mainMenu'}])
                assert buttons==expected,(delivery,buttons,expected)

            def finance():
                return tuple(sql(q) for q in ('SELECT userid,wallet FROM users ORDER BY id',
                    'SELECT source_kind,source_ref,delta_toman FROM wallet_entries ORDER BY id',
                    'SELECT id,ucount FROM server_info ORDER BY id'))
            def observed_auto(mode,order,owner=1001):
                tables='CHECKSUM TABLE users,orders_list,pays,service_operations,service_effects,service_mutations,wallet_entries,discount_redemptions,discounts'
                before=sql(tables);traffic=len(requests)
                q=php(mode,'commercial_quote',request=dict(customer_id=owner,route='auto_renew',order_id=order))['ordinary']
                assert len(requests)==traffic and sql(tables)==before
                assert q['status']=='conditional' and q['final_price_toman'] is not None,q
                return q
            # Independent oracle accumulated from the actual fixture events,
            # not from the retention selection or an expected aggregate.
            ambiguous_followups={}
            ambiguous_deliveries={}
            historical_auto_retained={}
            def age_followups(op,ids):
                targets=','.join(map(str,ids))
                sql(f"UPDATE service_operations SET updated_at=updated_at-INTERVAL 100 DAY WHERE id={op}; "
                    f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY,dispatched_at=dispatched_at-INTERVAL 100 DAY,acknowledged_at=acknowledged_at-INTERVAL 100 DAY WHERE id IN ({targets}); "
                    f"UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 100 DAY,finished_at=finished_at-INTERVAL 100 DAY WHERE intent_id IN ({targets})")
            # MariaDB batch output escapes backslashes. Read the actual
            # stored bytes via HEX, not escaped terminal output, for both
            # byte accounting and exact proof comparisons.
            def followup_packet(i):
                fields=sql(f"SELECT HEX(sealed_payload),payload_sha256,state,COALESCE(body_source_intent_id,0) FROM payment_followup_intents WHERE id={i}").split('\t')
                fields[0]=bytes.fromhex(fields[0]).decode('utf-8')
                return fields
            def delivery_packet(i):
                fields=sql(f"SELECT HEX(sealed_payload),payload_sha256,source_digest FROM payment_delivery_intents WHERE id={i}").split('\t')
                fields[0]=bytes.fromhex(fields[0]).decode('utf-8')
                return fields
            def audit_followups(mode,op,dispositions,kind):
                # Expected outcomes are provided by the originating fixture's
                # exact business events, audience, body and attempt history;
                # never infer eligibility from the retention result.
                def packet(i):
                    return followup_packet(i)
                before={i:packet(i) for i in dispositions}
                domain=sql('CHECKSUM TABLE service_operations,service_effects,service_mutations,orders_list,wallet_entries,pays,payment_delivery_intents,payment_delivery_parts,payment_delivery_attempts,payment_followup_attempts')
                wire=sql('SELECT COUNT(*) FROM fixture_followup');n=len(requests)
                measured=[]
                for i,expected in dispositions.items():
                    eligible=expected in ('projection','duplicate')
                    preview=php(mode,'historical_followup_fact',id=i,preview=True)
                    assert preview['eligible']==eligible,(kind,i,expected,preview)
                    if expected=='ambiguous':
                        assert preview['reason'] is not None,(kind,i,preview)
                        ambiguous_followups[i]=dict(mode=mode,kind=kind,packet=before[i],reason=preview['reason'])
                    assert packet(i)==before[i]
                    actual=php(mode,'historical_followup_fact',id=i,preview=False)
                    assert actual==preview,(kind,i,actual,preview)
                    after=packet(i);delta=len(before[i][0].encode('utf-8'))-len(after[0].encode('utf-8'))
                    assert delta==actual['payload_bytes'] and after[1:3]==before[i][1:3],(kind,i,actual,after[1:])
                    if not eligible:assert after==before[i]
                    elif expected=='projection':assert after[0].startswith('achfr1:') and after[3]=='0'
                    else:assert after[0].startswith('achfs1:') and int(after[3])<i and dispositions[int(after[3])]=='canonical'
                    if eligible:
                        assert not php(mode,'historical_followup_fact',id=i,preview=True)['eligible']
                        assert php(mode,'followup',id=i)=='acknowledged' or before[i][2]=='superseded'
                    measured.append(dict(id=i,disposition=expected,original_bytes=len(before[i][0].encode('utf-8')),retained_bytes=len(after[0].encode('utf-8')),saved_bytes=delta))
                assert sql('CHECKSUM TABLE service_operations,service_effects,service_mutations,orders_list,wallet_entries,pays,payment_delivery_intents,payment_delivery_parts,payment_delivery_attempts,payment_followup_attempts')==domain
                assert len(requests)==n and sql('SELECT COUNT(*) FROM fixture_followup')==wire
                retention_metrics.append(dict(mode=mode,kind=kind,original_population=len(measured),dispositions=measured,
                    original_bytes=sum(r['original_bytes'] for r in measured),retained_bytes=sum(r['retained_bytes'] for r in measured),
                    saved_bytes=sum(r['saved_bytes'] for r in measured)))
            def rows(id):
                return sql(f"SELECT ordinal,operation_id,remote_username,requested_expire,requested_bytes,state,COALESCE(provider_remote_user_id,0) FROM service_effects WHERE source_kind='service_operation' AND source_ref='{id}' ORDER BY ordinal").splitlines()
            def posts():
                return sum(v[0]=='POST' for v in requests)
            def edit(mode,ref,order,kind,days=0,volume=0,owner=1001,policy=None):
                sid,plan,remark,uuid=sql(f"SELECT server_id,fileid,remark,uuid FROM orders_list WHERE id={order}").split('\t')
                return php(mode,'issue',owner=owner,ref=mode+'-'+ref,
                    quote=dict(kind=kind,variant='managed',price=100,server_id=int(sid),plan_id=int(plan),
                        order_id=order,quantity=1,days=days,volume=volume,remark=remark,uuid=uuid,
                        policy=policy or {}))
            def invoice(mode,ref,op=None):
                ref=mode+'-'+ref
                sql(f"""INSERT INTO pays(hash_id,user_id,type,price,request_date,state,payid)
                    VALUES ('{ref}',1001,'INCREASE_WALLET',100,UNIX_TIMESTAMP(),'pending','inv-{ref}');
                    INSERT INTO payment_attempts(pay_row_id,provider,provider_reference,quote_amount,quote_currency,checkout_url,wallet_invoice_sha256,service_operation_id)
                    SELECT id,'nextpay','inv-{ref}',100,'toman','https://fixture.invalid/checkout','',{op if op is not None else 'NULL'} FROM pays WHERE hash_id='{ref}';""")
                pid=int(sql(f"SELECT id FROM pays WHERE hash_id='{ref}'"))
                php(mode,'pin',pay=pid)
                return pid,'inv-'+ref
            def settle(mode,receipt):
                return php(mode,'settle',pay=receipt[0],reference=receipt[1])
            def award(op):
                return sql(f"SELECT CONCAT(pay_row_id,':',amount_toman,':',state) FROM referral_awards WHERE service_operation_id={op}")
            def assert_referral_report(op,rid):
                # Exact staged/delivered operator projection: every unique
                # fact appears once; funding actor is an independent role.
                buyer,inviter,pid,h,entry,amount,before,after,created,actor=sql(f"""SELECT a.buyer_userid,a.inviter_userid,p.id,p.hash_id,w.id,w.delta_toman,
                    w.balance_before,w.balance_after,w.created_at,c.actor_userid
                    FROM referral_awards a JOIN pays p ON p.id=a.pay_row_id
                    JOIN wallet_entries w ON w.id=a.wallet_entry_id
                    JOIN payment_attempts pa ON pa.pay_row_id=p.id
                    JOIN wallet_entries c ON c.id=pa.wallet_credit_entry_id
                    WHERE a.service_operation_id={op}""").split('\t')
                local=datetime.fromisoformat(created).replace(tzinfo=timezone.utc).astimezone(ZoneInfo('Asia/Tehran')).strftime('%Y-%m-%d %H:%M:%S')
                fields=[
                    catalog_message('operational_reports.purchase_referral_title'),
                    catalog_message('operational_reports.purchase_referral_buyer',user=buyer),
                    catalog_message('operational_reports.purchase_referral_inviter',user=inviter),
                    catalog_message('operational_reports.wallet_facts',amount=f'{abs(int(amount)):,}',
                        before=f'{int(before):,}',after=f'{int(after):,}',entry=entry,date=local),
                    catalog_message('operational_reports.source_reference',reference=escape(f'P{pid} / {h} / svc_{op}')),
                ]
                if int(actor)>0: fields.append(catalog_message('operational_reports.actor',actor=actor))
                wire=bytes.fromhex(sql(f"SELECT HEX(text) FROM fixture_followup WHERE intent_id={rid}")).decode('utf-8')
                assert wire=='\n'.join(fields),(wire,fields)
                assert wire.count('مبلغ:')==1 and wire.count('شناسه معرف:')==1,wire
                assert 'شناسه عددی کاربر:' not in wire and 'شناسه پرداخت:' not in wire,wire
                assert wire.count(f'P{pid} / ')==1 and wire.count(f'W{entry}</code>')==1,wire
                return wire
            def mutation(id):
                return sql(f"SELECT phase,COALESCE(intent_sha256,''),COALESCE(reset_ack_at,''),COALESCE(audit_id,0) FROM service_mutations WHERE service_operation_id={id}")
            def writes():
                return [v for v in requests if v[0] in ('RESET','PUT')]
            def native(order):
                remark=sql(f"SELECT remark FROM orders_list WHERE id={order}")
                return users[remark]
            def original_subject_cases(mode):
                buy=issue(mode,'subject-proof')
                fund(mode,buy)
                for stage in ('applied','completed'):step(mode,buy,stage)
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                def insert_checkout(suffix,typ,**kw):
                    h=mode+'-ui-'+suffix
                    pid=php(mode,'checkout_insert',hash=h,type=typ,price=100,**kw)
                    assert pid>0,(h,typ,pid)
                    return h,pid
                # Current live entitlement differs from local plan/expiry.
                # The original admission proof must precede funding and
                # survive the actual renewal changing the Native boundaries.
                u=native(order);u['expire']=int(time.time())+7200
                u['data_limit']=1000;u['used_traffic']=333;u['status']='active'
                h,pid=insert_checkout('subject-renew','RENEW_ACCOUNT',order=order)
                before=len(requests);money=finance()
                php(mode,'checkout_wallet',hash=h,actor=9002,expect_error='checkout_draft_unavailable')
                assert len(requests)==before and finance()==money
                r=php(mode,'checkout_wallet',hash=h)
                assert r['status']=='funded',r
                op=r['operation']
                assert len(requests)==before+1 and requests[-1][0]=='GET',requests[before:]
                observed=php(mode,'subject_original',id=op)
                facts=observed['subject']['entitlement']
                assert facts['ended'] is False and facts['remaining_volume']==667 and facts['volume_ratio']==[667,1000],observed
                assert observed['success'] is None and all(observed[k] is None for k in ('wrong_owner','wrong_reference','wrong_target','missing'))
                assert 0<observed['subject']['observed_at_us']<=observed['subject']['admitted_at_us']
                for stage in ('progressed','progressed','applied','completed'):step(mode,op,stage)
                assert php(mode,'subject_original',id=op)['success']==observed['subject']
                assert php(mode,'success_payment_original',id=op)==dict(method='wallet',network=None,network_known=True,origin='wallet')
                before=len(requests);money=finance()
                assert php(mode,'checkout_wallet',hash=h)['status']=='already_funded'
                assert len(requests)==before and finance()==money
                # Observation outage is unknown, not a new checkout block.
                h,pid=insert_checkout('subject-renew-unobserved','RENEW_ACCOUNT',order=order)
                faults.append('get_unavailable')
                r=php(mode,'checkout_wallet',hash=h)
                assert r['status']=='funded',r
                op=r['operation']
                assert php(mode,'subject_original',id=op)['subject'] is None
                for stage in ('progressed','progressed','applied','completed'):step(mode,op,stage)
                assert php(mode,'subject_original',id=op)['success'] is None
                cases.append(mode+'_renewal_original_subject_proof_and_unknown_fallback')
            def original_subject_receipt_cases(mode):
                buy=issue(mode,'subject-receipts')
                fund(mode,buy)
                for stage in ('applied','completed'):step(mode,buy,stage)
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                for method in ('manual','hosted'):
                    u=native(order);u['expire']=int(time.time())+7200
                    u['data_limit']=1000;u['used_traffic']=125;u['status']='active'
                    h=mode+'-ui-subject-'+method
                    pid=php(mode,'checkout_insert',hash=h,type='RENEW_ACCOUNT',price=100,order=order)
                    assert pid>0
                    before=len(requests);money=finance()
                    if method=='manual':
                        assert php(mode,'checkout_manual',pay=pid,submit=True)
                    else:
                        assert php(mode,'checkout_hosted_issue',pay=pid,actor=1001)['status']=='issued'
                    assert len(requests)==before+1 and requests[-1][0]=='GET',requests[before:]
                    assert finance()==money
                    op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={pid}"))
                    observed=php(mode,'subject_original',id=op)
                    assert observed['subject']['entitlement']['volume_ratio']==[875,1000] and observed['success'] is None,observed
                    before=len(requests)
                    if method=='manual':
                        f=php(mode,'checkout_approve',hash=h)
                        assert f['funding']=='funded',f
                        assert php(mode,'checkout_approve',hash=h)['credit']['replayed']
                    else:
                        f=php(mode,'checkout_hosted_verify',pay=pid,actor=1001)
                        assert f['funding']=='funded',f
                        assert php(mode,'checkout_hosted_verify',pay=pid,actor=1001)['credit']['replayed']
                    assert len(requests)==before
                    for stage in ('progressed','progressed','applied','completed'):step(mode,op,stage)
                    assert php(mode,'subject_original',id=op)['success']==observed['subject']
                    expected='bank_transfer' if method=='manual' else 'zarinpal'
                    assert php(mode,'success_payment_original',id=op)==dict(method=expected,network=None,network_known=True,origin='direct')
                    # The same locked and preview history readers count
                    # actual funded completed services, not their credit
                    # events or prior unrelated Wallet deposits.
                    n=int(sql(f"SELECT COUNT(*) FROM service_operations o JOIN payment_attempts a ON a.service_operation_id=o.id WHERE o.userid=1001 AND o.kind='RENEW' AND o.stage='completed' AND a.wallet_funding_result='funded' AND a.provider='{expected}'"))
                    condition=dict(kind='activity',metrics=['success_manual_renew'],measure='count',operator='exactly',value=n,
                                   payment=dict(methods=[expected],origins=['direct']))
                    before=finance();calls=len(requests)
                    assert php(mode,'success_audience_fact',definitions=[condition],now=int(time.time()))==[True]
                    # Original quote/receipt identity and correct ledger
                    # proof remain essential even after actual completion.
                    pin=sql(f"SELECT wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}")
                    try:
                        sql(f"UPDATE payment_attempts SET wallet_invoice_sha256=REPEAT('0',64) WHERE pay_row_id={pid}")
                        assert php(mode,'success_payment_original',id=op) is None
                        assert php(mode,'success_audience_fact',definitions=[condition],now=int(time.time()))==[None]
                    finally:sql(f"UPDATE payment_attempts SET wallet_invoice_sha256='{pin}' WHERE pay_row_id={pid}")
                    assert php(mode,'success_audience_fact',definitions=[condition],now=int(time.time()))==[True]
                    assert finance()==before and len(requests)==calls
                cases.append(mode+'_renewal_original_receipt_subject_proof_and_replay')
                cases.append(mode+'_success_payment_history_original_receipt_wallet_and_unknown')
            def payment_lifecycle_cases(mode):
                uid=9301 if mode=='strict' else 9302
                sql(f"INSERT INTO users(userid,name,username,wallet,date,isAdmin,first_start) VALUES ({uid},'Receipt fixture','receipt_{uid}',0,'1700000000',0,'sent')")
                def draft(suffix):
                    h=mode+'-lifecycle-'+suffix
                    pid=php(mode,'checkout_insert',hash=h,type='INCREASE_WALLET',price=100,actor=uid)
                    assert pid>0,(h,pid)
                    return h,pid
                def condition(status,basis='current',value=1,**kw):
                    return dict(kind='payment_lifecycle',basis=basis,status=status,routes=['topup'],
                        operator='exactly',value=value,**kw)
                def facts(definitions,expected,now=None):
                    before=finance();calls=len(requests)
                    seen=php(mode,'success_audience_fact',definitions=definitions,owner=uid,now=now or int(time.time()))
                    assert seen==expected,(mode,definitions,seen,expected)
                    assert finance()==before and len(requests)==calls
                recent=dict(kind='rolling',seconds=300)
                bank=dict(methods=['bank_transfer']);hosted=dict(methods=['zarinpal'])
                h,pid=draft('manual')
                facts([condition('awaiting_payment'),condition('issued','event',0),condition('credited','event',0)],[True,True,True])
                assert php(mode,'checkout_manual',pay=pid,actor=uid)
                assert php(mode,'checkout_manual_start',pay=pid,actor=uid)
                facts([condition('awaiting_receipt',payment=bank),condition('issued','event',payment=bank,period=recent),
                       condition('receipt_started','event',payment=bank,period=recent),condition('verified',value=0)],[True]*4)
                assert php(mode,'checkout_manual',pay=pid,actor=uid,submit=True)
                facts([condition('receipt_review'),condition('credited',value=0)],[True,True])
                r=php(mode,'checkout_approve',hash=h)
                assert r['funding']=='wallet_only',r
                assert php(mode,'checkout_approve',hash=h)['credit']['replayed']
                facts([condition('credited'),condition('verified'),condition('credited','event',period=recent,payment=bank),
                       condition('verified','event',period=recent),condition('receipt_review',value=0)],[True,True,True,True,True])
                # Original credit time is not the request or update time.
                old=int(time.time())-600
                sql(f"UPDATE pays SET request_date={old},updated_at=FROM_UNIXTIME({old}) WHERE id={pid}")
                facts([condition('credited','event',period=recent)],[True])
                h2,p2=draft('hosted')
                assert php(mode,'checkout_hosted_issue',pay=p2,actor=uid)['status']=='issued'
                facts([condition('issued','event',payment=hosted),condition('issued','event',payment=hosted,period=recent),
                       condition('awaiting_payment',payment=hosted),condition('credited',payment=hosted,value=0)],[True,True,True,True])
                r=php(mode,'checkout_hosted_verify',pay=p2,actor=uid)
                assert r['funding']=='wallet_only',r
                facts([condition('credited',value=2),condition('credited','event',period=recent,payment=hosted),
                       condition('verified','event',value=2),condition('verified','event',period=recent,payment=hosted)],[True,True,True,True])
                h3,p3=draft('decline')
                assert php(mode,'checkout_manual',pay=p3,actor=uid,submit=True)
                assert php(mode,'checkout_reject',pay=p3,hash=h3,owner=uid)
                facts([condition('declined',payment=bank),condition('credited',value=2),
                       condition('declined','event',payment=bank,period=recent),condition('expired','event',value=0)],[True,True,True,True])
                # The actual writer's expiry is not a synthetic event at
                # the scheduled deadline or a later mutable update.
                h4,p4=draft('expired')
                sql(f"UPDATE pays SET draft_expires_at=UNIX_TIMESTAMP()-1 WHERE id={p4}")
                assert php(mode,'checkout_expire_draft',pay=p4)
                facts([condition('expired','event',period=recent),condition('expired','event',payment=bank,value=0)],[True,True])
                # Expiry by newer replacement alone is not elapsed timeout.
                h5,p5=draft('replaced');h6,p6=draft('newer')
                assert php(mode,'checkout_expire_draft',pay=p5)
                assert sql(f"SELECT IFNULL(local_expired_at_us,'NULL') FROM pays WHERE id={p5}")=='NULL'
                facts([condition('expired','event',value=1)],[True])
                # Legacy original terminal state retains unknown time.
                sql(f"UPDATE pays SET local_transition_known=0,local_declined_at_us=NULL,local_declined_by=NULL WHERE id={p3}")
                facts([condition('declined','event',payment=bank),condition('declined','event',payment=bank,period=recent)],[True,None])
                # A late verified receipt changes current payment state
                # without erasing the original local expiry event.
                h7,p7=draft('late')
                assert php(mode,'checkout_hosted_issue',pay=p7,actor=uid)['status']=='issued'
                assert php(mode,'checkout_expire_invoice',pay=p7,clock=int(time.time())+86400*365)
                expire_clock=sql(f"SELECT local_expired_at_us FROM pays WHERE id={p7}")
                assert expire_clock.isdigit()
                facts([condition('expired',payment=hosted),condition('expired','event',payment=hosted,period=recent)],[True,True])
                assert php(mode,'checkout_hosted_verify',pay=p7,actor=uid)['funding']=='wallet_only'
                assert php(mode,'checkout_hosted_verify',pay=p7,actor=uid)['credit']['replayed']
                assert sql(f"SELECT local_expired_at_us FROM pays WHERE id={p7}")==expire_clock
                facts([condition('expired',payment=hosted,value=0),condition('expired','event',payment=hosted,period=recent),
                       condition('credited',payment=hosted,value=2)],[True,True,True])
                # A contradictory pin is unknown, including on an exact-zero
                # query; it never becomes an admitted negative observation.
                pin=sql(f'SELECT wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}')
                sql(f"UPDATE payment_attempts SET wallet_invoice_sha256=REPEAT('0',64) WHERE pay_row_id={pid}")
                try:
                    facts([condition('credited',payment=bank),condition('credited',payment=bank,value=0)],[None,None])
                finally:sql(f"UPDATE payment_attempts SET wallet_invoice_sha256='{pin}' WHERE pay_row_id={pid}")
                facts([condition('credited',payment=bank)],[True])
                sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('{mode}-lifecycle-legacy',{uid},'INCREASE_WALLET',100,1700000000,'paid')")
                facts([condition('credited',value=3),condition('credited','event',value=3,period=recent)],[None,None])
                cases.append(mode+'_payment_lifecycle_actual_receipt_and_retained_event_clocks')
            def service_payment_choice_cases(mode):
                old_states=sql("SELECT value FROM setting WHERE type='BOT_STATES'")
                old_keys=sql("SELECT value FROM setting WHERE type='PAYMENT_KEYS'")
                states=json.loads(old_states);keys=json.loads(old_keys)
                states.update(walletState='on',cartToCartState='on',zarinpal='on',manualUsdtState='on')
                keys.update(manualUsdtWalletBEP20='0x'+'a'*40,manualUsdtWalletTRC20='TNPeeaaFB7K9cmo4uQpcU32zGK8G1NYqeL',manualUsdtRateToman='100',zarinpal='fixture-merchant')
                sql("UPDATE setting SET value='"+json.dumps(states)+"' WHERE type='BOT_STATES'; UPDATE setting SET value='"+json.dumps(keys)+"' WHERE type='PAYMENT_KEYS'")
                ids={}
                def rule(suffix,amount,priority,condition=None,kind='campaign',effect=None):
                    name=mode+'-method-'+suffix
                    cfg=dict(routes=['standard'],stack=True,scope=dict(plans=[7]))
                    if condition is not None:cfg['transaction_conditions']=condition
                    if effect is not None:cfg['volume']=dict(kind='fixed',value=effect)
                    sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{name}','{kind}','{name}','{json.dumps(cfg)}','amount',{amount},0,50,-1,{priority})")
                    ids[suffix]=int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
                    return name
                def draft(suffix):
                    h=mode+'-method-buy-'+suffix
                    pid=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=100)
                    assert pid>0,(suffix,last_diagnostics)
                    return pid,h
                def check(pid,expected):
                    before=finance();r=php(mode,'checkout_method_view',pay=pid)
                    assert r['historical'] and finance()==before,r
                    assert {k:v['price'] for k,v in r['choices'].items()}==expected,r
                    assert sql(f"SELECT COUNT(*) FROM discount_redemptions d JOIN service_operations o ON o.id=d.service_operation_id WHERE o.command_kind='checkout' AND o.command_ref='{pid}'")=='0'
                    return r
                def original(pid,method,network,price,expected):
                    row=json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={pid}"))
                    assert 'service_offers' not in row and row['service_payment']['method']==method and row['service_payment']['network']==network,row
                    assert sql(f"SELECT price FROM pays WHERE id={pid}")==str(price)
                    op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={pid}"))
                    payload=json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={op}"))['request']
                    assert payload['price']==price and payload['policy']['service_payment']==row['service_payment'],payload
                    actual={int(i) for i in sql(f"SELECT discount_id FROM discount_redemptions WHERE service_operation_id={op}").splitlines()}
                    assert actual=={ids[x] for x in expected},(actual,expected)
                    return op
                def complete(op):
                    for stage in ('applied','completed'):step(mode,op,stage)
                try:
                    method=lambda name:dict(kind='transaction_method',value=[name])
                    trc=dict(kind='all',conditions=[method('manual_usdt'),dict(kind='transaction_network',value=['TRC20'])])
                    rule('bank',20,1030,method('bank_transfer'),effect=2)
                    rule('hosted',10,1020,method('zarinpal'))
                    rule('trc',30,1010,trc)
                    rule('ordinary',5,1000)
                    code=rule('coupon',10,0,dict(kind='any',conditions=[method('bank_transfer'),trc]),'coupon')
                    prices={'B':80,'Z':90,'b':95,'c':70,'W':95}
                    # Read-only scenario uses the actual selected choice and
                    # must agree with the frozen checkout without holding it.
                    before=finance()
                    req=dict(customer_id=1001,route='standard',plan_id=7,quantity=1,purchase_mode='none')
                    unknown=php(mode,'commercial_quote',request=req)['ordinary']
                    assert unknown['status']=='conditional' and unknown['final_price_toman'] is None,unknown
                    for method_name,network,amount in [('bank_transfer',None,70),('manual_usdt','TRC20',60),
                        ('manual_usdt','BEP20',95),('wallet',None,95),('zarinpal',None,90)]:
                        observed=php(mode,'commercial_quote',request=dict(req,payment=dict(method=method_name,network=network),coupon_code=code))['ordinary']
                        assert observed['final_price_toman']==amount and observed['payment']['selected_availability']=='available',observed
                    assert finance()==before
                    pid,h=draft('bank')
                    check(pid,prices)
                    r=php(mode,'checkout_discount',pay=pid,code=code)
                    assert r['success'] and r['conditional'],r
                    with_coupon=dict(prices,B=70,c=60)
                    check(pid,with_coupon)
                    changed=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                    assert changed!=h
                    assert php(mode,'checkout_discount_remove',pay=pid,hash=changed)
                    check(pid,prices)
                    r=php(mode,'checkout_discount',pay=pid,code=code);assert r['success'],r
                    h=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                    assert php(mode,'checkout_manual',pay=pid,submit=True)
                    op=original(pid,'bank_transfer',None,70,['bank','coupon'])
                    sql(f"UPDATE discounts SET amount=25 WHERE id={ids['bank']}")
                    assert php(mode,'checkout_manual',pay=pid,submit=False)==False # receipt is already in review
                    r=php(mode,'checkout_approve',hash=h)
                    assert r['funding']=='funded',r
                    assert php(mode,'checkout_approve',hash=h)['credit']['replayed']
                    complete(op)
                    assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE service_operation_id={op} AND state='consumed'")=='2'
                    # Changed original offer is rejected before any hold or debit.
                    sql(f"UPDATE discounts SET amount=20 WHERE id={ids['bank']}")
                    pid,h=draft('stale')
                    check(pid,prices);money=finance()
                    sql(f"UPDATE discounts SET amount=25 WHERE id={ids['bank']}")
                    php(mode,'checkout_manual',pay=pid,expect_error='discount_quote_changed')
                    assert finance()==money and sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
                    # Ordinary method remains available at its own frozen price.
                    r=php(mode,'checkout_wallet',hash=h)
                    assert r['status']=='funded',r
                    op=original(pid,'wallet',None,95,['ordinary'])
                    assert php(mode,'checkout_wallet',hash=h)['status']=='already_funded'
                    complete(op)
                    sql(f"UPDATE discounts SET amount=20 WHERE id={ids['bank']}")
                    pid,h=draft('network')
                    check(pid,prices)
                    assert php(mode,'checkout_manual',pay=pid,method='manual_usdt',network='TRC20',submit=True)
                    op=original(pid,'manual_usdt','TRC20',70,['trc'])
                    r=php(mode,'checkout_approve',hash=h);assert r['funding']=='funded',r
                    complete(op)
                    pid,h=draft('hosted')
                    check(pid,prices)
                    assert php(mode,'checkout_hosted_issue',pay=pid,actor=1001)['status']=='issued'
                    op=original(pid,'zarinpal',None,90,['hosted'])
                    assert sql("SELECT amount FROM fixture_addon_merchant WHERE action='issue' ORDER BY id DESC LIMIT 1")=='90'
                    r=php(mode,'checkout_hosted_verify',pay=pid,actor=1001);assert r['funding']=='funded',r
                    assert php(mode,'checkout_hosted_verify',pay=pid,actor=1001)['credit']['replayed']
                    complete(op)
                    # A selected Wallet-only zero offer retains free
                    # confirmation even if the monetary Wallet method is off.
                    rule('free',100,1100,method('wallet'))
                    states['walletState']='off'
                    sql("UPDATE setting SET value='"+json.dumps(states)+"' WHERE type='BOT_STATES'")
                    pid,h=draft('free')
                    check(pid,dict(prices,W=0))
                    r=php(mode,'checkout_wallet',hash=h);assert r['status']=='funded',r
                    op=original(pid,'wallet',None,0,['free']);complete(op)
                    assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{op}'")=='0'
                finally:
                    if ids:sql("UPDATE discounts SET is_active=0 WHERE id IN ("+','.join(map(str,ids.values()))+")")
                    sql("UPDATE setting SET value='"+old_states.replace("'","''")+"' WHERE type='BOT_STATES'; UPDATE setting SET value='"+old_keys.replace("'","''")+"' WHERE type='PAYMENT_KEYS'")
                cases.append(mode+'_service_payment_choice_actual_campaign_coupon_wallet_manual_hosted')
            def current_benefit_pattern_cases(mode):
                uid=9401 if mode=='strict' else 9402
                sql(f"INSERT INTO users(userid,name,username,wallet,date,isAdmin,first_start) VALUES ({uid},'Pattern fixture','pattern_{uid}',10000,'1700000000',0,'sent')")
                old_price=int(sql('SELECT price FROM server_plans WHERE id=7'))
                ids=[]
                def rule(kind,label,pattern,priority=0):
                    code=mode+'-tier-'+label
                    cfg=dict(routes=['standard'],stack=True,scope=dict(plans=[7]),benefit_pattern=pattern)
                    sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{code}','{kind}','{code}','{json.dumps(cfg)}','amount',0,0,-1,-1,{priority})")
                    rid=int(sql(f"SELECT id FROM discounts WHERE hash_id='{code}'"));ids.append(rid)
                    return rid,code
                def draft(label,price):
                    sql(f"UPDATE server_plans SET price={price} WHERE id=7")
                    h=mode+'-tier-order-'+label
                    pid=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=price,actor=uid)
                    assert pid>0,(pid,price,last_diagnostics)
                    return pid,h
                def view(pid):
                    before=finance()
                    r=php(mode,'checkout_method_view',pay=pid,actor=uid)
                    assert r['historical'] and finance()==before,r
                    return r['context']
                money=lambda amount,typ='amount',**kw:dict(type=typ,amount=amount,**kw)
                tier=lambda t,**e:dict(threshold=t,effects=e)
                pattern=dict(kind='tiers',metric='price',maximum=150,tiers=[
                    tier(50,money=money(5)),tier(100,money=money(20,'percent',cap=15),volume=dict(kind='fixed',value=2)),
                    tier(125,money=money(25),days=dict(kind='fixed',value=3))])
                try:
                    rid,_=rule('campaign','campaign',pattern,20000)
                    for amount,price,threshold in [(49,49,None),(50,45,50),(99,94,50),(100,85,100),(124,109,100),(125,100,125),(150,125,125),(151,151,None)]:
                        pid,h=draft(str(amount),amount)
                        c=view(pid);f=c.get('campaign')
                        assert (f['pattern']['threshold'] if f else None)==threshold,c
                        assert int(sql(f"SELECT price FROM pays WHERE id={pid}"))==price,c
                    # Same engine, coupon stage uses price after campaign.
                    cid,code=rule('coupon','coupon',dict(kind='tiers',metric='price',tiers=[
                        tier(85,days=dict(kind='fixed',value=2))]))
                    pid,h=draft('stack',100)
                    r=php(mode,'checkout_discount',pay=pid,code=code,actor=uid)
                    assert r['success'] and r['price']==85 and r['bonus_days']==2,r
                    c=view(pid);assert c['campaign']['pattern']['value']==100 and c['discounts'][0]['pattern']['value']==85,c
                    h=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                    # Edit after display: fail before holds/debit; restore
                    # terms to issue and prove original grants survive edits.
                    changed=dict(pattern,tiers=[*pattern['tiers'][:1],tier(100,money=money(16)),*pattern['tiers'][2:]])
                    sql(f"UPDATE discounts SET rule_config=JSON_SET(rule_config,'$.benefit_pattern',JSON_EXTRACT('{json.dumps(changed)}','$')) WHERE id={rid}")
                    before=finance()
                    php(mode,'checkout_wallet',hash=h,actor=uid,expect_error='discount_quote_changed')
                    assert finance()==before and sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                    sql(f"UPDATE discounts SET rule_config=JSON_SET(rule_config,'$.benefit_pattern',JSON_EXTRACT('{json.dumps(pattern)}','$')) WHERE id={rid}")
                    r=php(mode,'checkout_wallet',hash=h,actor=uid);assert r['status']=='funded',r
                    op=r['operation']
                    q=json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={op}"))['request']
                    assert (q['price'],q['days'],q['volume'])==(85,32,4),q
                    assert q['policy']['campaign']['pattern']==c['campaign']['pattern']
                    assert q['policy']['discounts'][0]['pattern']==c['discounts'][0]['pattern']
                    sql(f"UPDATE discounts SET is_active=0 WHERE id IN ({rid},{cid})")
                    assert php(mode,'checkout_wallet',hash=h,actor=uid)['status']=='already_funded'
                    for stage in ('applied','completed'):step(mode,op,stage)
                    assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE service_operation_id={op} AND state='consumed'")=='2'
                    assert sql(f"SELECT wallet FROM users WHERE userid={uid}")=='9915'
                    # Retained customer history is separate from the
                    # proposed transaction and from already-held operations.
                    history=dict(kind='activity',metrics=['success_buy'],measure='count')
                    historical=dict(kind='tiers',metric='history',history=history,tiers=[
                        tier(1,money=money(10)),tier(2,money=money(20))])
                    hid,_=rule('campaign','history',historical,20001)
                    first,hfirst=draft('history-first',100)
                    c=view(first)
                    assert c['campaign']['pattern']['value']==1 and c['campaign']['pattern']['threshold']==1,c
                    assert sql(f"SELECT price FROM pays WHERE id={first}")=='90'
                    r=php(mode,'checkout_wallet',hash=hfirst,actor=uid);assert r['status']=='funded',r
                    hop=r['operation']
                    # Another draft may replace an unissued draft, but not
                    # the already funded original service command.
                    second,hsecond=draft('history-pending',100)
                    c=view(second)
                    assert c['campaign']['pattern']['value']==1 and c['campaign']['pattern']['threshold']==1,c
                    assert sql(f"SELECT price FROM pays WHERE id={second}")=='90'
                    for stage in ('applied','completed'):step(mode,hop,stage)
                    # Historical viewing is still the original offer;
                    # new admission cannot silently reprice it.
                    assert view(second)['campaign']['pattern']['value']==1
                    before=finance()
                    php(mode,'checkout_wallet',hash=hsecond,actor=uid,expect_error='discount_quote_changed')
                    assert finance()==before
                    fourth,hfourth=draft('history-next',100)
                    c=view(fourth)
                    assert c['campaign']['pattern']['value']==2 and c['campaign']['pattern']['threshold']==2,c
                    assert sql(f"SELECT price FROM pays WHERE id={fourth}")=='80'
                    assert php(mode,'checkout_wallet',hash=hfirst,actor=uid)['status']=='already_funded'
                    sql(f"UPDATE discounts SET is_active=0 WHERE id={hid}")
                    # Candidate is prospective, never a completed event. The
                    # same third-operation identity cannot be held twice.
                    recurring=dict(historical,candidate=True,cadence=dict(kind='every',interval=3))
                    mid,_=rule('campaign','milestone',recurring,20002)
                    pid,h=draft('milestone-reserve',100);fact=view(pid)['campaign']
                    assert fact['pattern']['value']==3 and fact['award']==dict(scope='customer',cycle='lifetime',milestone='3'),fact
                    funded=php(mode,'checkout_wallet',hash=h,actor=uid);assert funded['status']=='funded',funded
                    midop=funded['operation']
                    key=sql(f"SELECT award_key FROM discount_redemptions WHERE service_operation_id={midop} AND discount_id={mid}")
                    assert len(key)==64 and sql(f"SELECT CONCAT(state,':',award_state,':',award_active_key) FROM discount_redemptions WHERE service_operation_id={midop} AND discount_id={mid}")=='consumed:reserved:'+key
                    pending,hpending=draft('milestone-pending',100)
                    assert view(pending).get('campaign') is None and sql(f"SELECT price FROM pays WHERE id={pending}")=='100'
                    # Pause/edit is not a new campaign or a new award cycle.
                    changed=dict(recurring,tiers=[tier(1,money=money(15)),tier(2,money=money(25))])
                    sql(f"UPDATE discounts SET rule_config=JSON_SET(rule_config,'$.benefit_pattern',JSON_EXTRACT('{json.dumps(changed)}','$')),is_active=0 WHERE id={mid}")
                    assert php(mode,'checkout_wallet',hash=h,actor=uid)['status']=='already_funded'
                    for stage in ('applied','completed'):step(mode,midop,stage)
                    assert sql(f"SELECT CONCAT(state,':',award_state,':',award_active_key) FROM discount_redemptions WHERE service_operation_id={midop} AND discount_id={mid}")=='consumed:earned:'+key
                    sql(f"UPDATE discounts SET is_active=1 WHERE id={mid}")
                    after,hafter=draft('milestone-fourth',100)
                    assert view(after).get('campaign') is None
                    assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={mid}")=='1'
                    sql(f"UPDATE discounts SET is_active=0 WHERE id={mid}")
                    # Unfunded external cancellation releases a reserved
                    # milestone without deleting its original evidence.
                    once=dict(pattern,cadence=dict(kind='once'))
                    oid,_=rule('campaign','milestone-once',once,20003)
                    pid,h=draft('once-manual',100)
                    assert php(mode,'checkout_manual',pay=pid,actor=uid,submit=True)
                    rejected=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={pid}"))
                    key=sql(f"SELECT award_active_key FROM discount_redemptions WHERE service_operation_id={rejected} AND discount_id={oid}")
                    assert len(key)==64
                    assert sql(f"SELECT CONCAT(state,':',award_state) FROM discount_redemptions WHERE service_operation_id={rejected} AND discount_id={oid}")=='held:reserved'
                    assert php(mode,'checkout_reject',pay=pid,hash=h,owner=uid)
                    assert sql(f"SELECT CONCAT(state,':',award_state,':',award_key,':',award_active_key IS NULL) FROM discount_redemptions WHERE service_operation_id={rejected} AND discount_id={oid}")=='released:released:'+key+':1'
                    pid,h=draft('once-retry',100)
                    assert view(pid)['campaign']['award']['milestone']=='once'
                    retry=php(mode,'checkout_wallet',hash=h,actor=uid);assert retry['status']=='funded',retry
                    op=retry['operation']
                    assert sql(f"SELECT award_active_key FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={oid}")==key
                    for stage in ('applied','completed'):step(mode,op,stage)
                    assert sql(f"SELECT CONCAT(state,':',award_state) FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={oid}")=='consumed:earned'
                    after,hafter=draft('once-done',100)
                    assert view(after).get('campaign') is None
                finally:
                    if ids:sql("UPDATE discounts SET is_active=0 WHERE id IN ("+','.join(map(str,ids))+")")
                    sql(f"UPDATE server_plans SET price={old_price} WHERE id=7")
                cases.append(mode+'_current_transaction_tier_original_quote_and_coupon_stage')
                cases.append(mode+'_candidate_milestone_original_reservation_and_success')

            def service_reward_cases(mode):
                nonlocal subject_race
                uid=9451 if mode=='strict' else 9452
                sql(f"INSERT INTO users(userid,name,username,wallet,date,isAdmin,first_start) VALUES ({uid},'Reward fixture','reward_{uid}',10000,'1700000000',0,'sent')")
                old_price=int(sql('SELECT price FROM server_plans WHERE id=7'));ids=[]
                def rule(kind,label,config,amount,typ='amount',quota=-1,priority=26000,limit=-1):
                    code=mode+'-reward-'+label
                    sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{code}','{kind}','{code}','{json.dumps(config)}','{typ}',{amount},0,{quota},{limit},{priority})")
                    rid=int(sql(f"SELECT id FROM discounts WHERE hash_id='{code}'"));ids.append(rid);return rid,code
                def draft(label,owner=uid):
                    h=mode+'-reward-draft-'+label
                    pid=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=100,actor=owner)
                    assert pid>0,(pid,last_diagnostics)
                    return pid,h
                def view(pid,owner=uid):
                    before=finance()
                    r=php(mode,'checkout_method_view',pay=pid,actor=owner)
                    assert r['historical'] and finance()==before,r
                    return r['context']
                def claim(op,rid):
                    return sql(f"SELECT CONCAT(state,':',IFNULL(award_state,'none'),':',service_reward_toman,':',wallet_entry_id IS NOT NULL) FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={rid}")
                def balance(owner=uid):return int(sql(f"SELECT wallet FROM users WHERE userid={owner}"))
                cfg=dict(routes=['standard'],stack=True,scope=dict(plans=[7]))
                try:
                    sql("UPDATE server_plans SET price=100 WHERE id=7")
                    cid,_=rule('campaign','discount',cfg,20)
                    coupon,code=rule('coupon','coupon',cfg,10)
                    history=dict(kind='activity',metrics=['success_buy'],measure='sum')
                    pattern=dict(kind='tiers',metric='history',history=history,candidate=True,cadence=dict(kind='once'),
                        tiers=[dict(threshold=70,effects=dict(money=dict(type='percent',amount=50,cap=35))),
                               dict(threshold=80,effects=dict(money=dict(type='percent',amount=50,cap=40)))])
                    rid,_=rule('reward','net',dict(cfg,benefit_pattern=pattern),0,quota=2)
                    pid,h=draft('net')
                    c=view(pid)
                    assert c['service_reward']['base']==80 and c['service_reward']['reward']==40 and c['service_reward']['pattern']['value']==80,c
                    applied=php(mode,'checkout_discount',pay=pid,code=code,actor=uid)
                    assert applied['success'] and applied['price']==70,applied
                    c=view(pid);fact=c['service_reward']
                    assert fact['base']==70 and fact['reward']==35 and fact['pattern']['value']==70,c
                    h=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                    # Promise changed after display: preserve the original
                    # debit and no reserve, not silent reduction of reward.
                    sql(f"UPDATE discounts SET rule_config=JSON_SET(rule_config,'$.benefit_pattern.tiers[0].effects.money.cap',34) WHERE id={rid}")
                    before=finance()
                    php(mode,'checkout_wallet',hash=h,actor=uid,expect_error='discount_quote_changed')
                    assert finance()==before
                    sql(f"UPDATE discounts SET rule_config='{json.dumps(dict(cfg,benefit_pattern=pattern))}' WHERE id={rid}")
                    r=php(mode,'checkout_wallet',hash=h,actor=uid)
                    assert r['status']=='funded',r
                    op=r['operation']
                    assert balance()==9930 and claim(op,rid)=='held:reserved:35:0'
                    assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='2'
                    report=php(mode,'promotion_report',rule=rid)
                    assert report['promised']==35 and report['pending']==0 and report['bonus']==0 and report['unknown']==0,report
                    assert not sql("SELECT id FROM wallet_entries WHERE source_kind='wallet_service_reward' AND userid="+str(uid))
                    # Another original cannot reserve the same milestone
                    # even though ordinary service and allowance remain.
                    pid2,h2=draft('pending')
                    assert 'service_reward' not in view(pid2)
                    sql(f"UPDATE discounts SET is_active=0 WHERE id IN ({cid},{coupon},{rid})")
                    step(mode,op,'applied')
                    # Local credit failure AFTER successful service must
                    # not roll back completed stage or repeat Native work.
                    sql("CREATE TRIGGER fixture_service_cashback_fail BEFORE INSERT ON wallet_entries FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture reward post failure'")
                    try:step(mode,op,'completed')
                    finally:sql("DROP TRIGGER fixture_service_cashback_fail")
                    assert claim(op,rid)=='held:earned:35:0' and balance()==9930
                    pending=int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_reward_pending' AND role='service_customer'"))
                    # Actual outbox dispatch uses the original earned claim.
                    assert php(mode,'followup',id=pending)=='acknowledged'
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_reward_pending'")=='1'

                    assert sql(f"SELECT successful_at_us IS NOT NULL FROM service_operations WHERE id={op}")=='1'
                    report=php(mode,'promotion_report',rule=rid)
                    assert report['promised']==0 and report['pending']==35 and report['bonus']==0 and report['unknown']==0,report
                    wire=len(requests);assert php(mode,'service_reward_recover')>=1
                    assert len(requests)==wire and claim(op,rid)=='consumed:earned:35:1' and balance()==9965
                    assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='1'
                    report=php(mode,'promotion_report',rule=rid)
                    assert report['promised']==0 and report['pending']==0 and report['bonus']==35 and report['unknown']==0 and report['net']==70,report
                    assert php(mode,'service_reward_settle',id=op,actor=uid)['status']=='credited'
                    assert balance()==9965 and len(requests)==wire
                    assert php(mode,'followup',id=pending)=='acknowledged'
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_reward_pending'")=='1'

                    assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='wallet_service_reward' AND userid={uid} AND delta_toman=35")=='1'
                    entry=int(sql(f"SELECT wallet_entry_id FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={rid}"))
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE wallet_entry_id={entry} AND role='customer'")=='1'
                    assert php(mode,'checkout_wallet',hash=h,actor=uid)['status']=='already_funded'
                    sql(f"UPDATE discounts SET is_active=1 WHERE id={rid}")
                    pid3,h3=draft('earned');assert 'service_reward' not in view(pid3)
                    sql(f"UPDATE discounts SET is_active=0 WHERE id={rid}")
                    # Explicit method scope uses actual original receipt,
                    # not external value as a second financial base.
                    method=dict(kind='transaction_method',value=['bank_transfer'])
                    once=dict(kind='tiers',metric='price',cadence=dict(kind='once'),tiers=[dict(threshold=0,effects=dict(money=dict(type='amount',amount=11)))])
                    mrid,_=rule('reward','bank',dict(cfg,transaction_conditions=method,benefit_pattern=once),0)
                    mp,mh=draft('manual-cancel')
                    offers=view(mp)['service_offers']
                    assert offers['bank_transfer:']['reward']['reward']==11 and 'reward' not in offers['wallet:'],offers
                    assert php(mode,'checkout_manual',pay=mp,actor=uid,submit=True)
                    mop=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={mp}"))
                    assert claim(mop,mrid)=='held:reserved:11:0'
                    assert php(mode,'checkout_reject',pay=mp,hash=mh,owner=uid)
                    assert claim(mop,mrid)=='released:released:11:0'
                    mp,mh=draft('manual-success')
                    assert php(mode,'checkout_manual',pay=mp,actor=uid,submit=True)
                    r=php(mode,'checkout_approve',hash=mh);assert r['funding']=='funded',r
                    mop=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={mp}"))
                    for stage in ('applied','completed'):step(mode,mop,stage)
                    assert claim(mop,mrid)=='consumed:earned:11:1'
                    assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='wallet_service_reward' AND userid={uid} AND delta_toman=11")=='1'
                    sql(f"UPDATE discounts SET is_active=0 WHERE id={mrid}")
                    # One managed subscription allowance, independent of the customer allowance.
                    order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'"))
                    other=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{mop}'"))
                    for oid in (order,other):
                        native(oid)['expire']=int(time.time())+7200
                    srid,_=rule('reward','subject-quota',dict(routes=['renew'],stack=True,scope=dict(plans=[7]),subject_limit=1),7)
                    def renew(label,oid,owner=uid):
                        h=mode+'-reward-renew-'+label
                        pid=php(mode,'checkout_insert',hash=h,type='RENEW_ACCOUNT',price=100,actor=owner,order=oid)
                        assert pid>0,(pid,last_diagnostics)
                        return pid,h
                    first,fh=renew('reserve',order)
                    assert view(first)['service_reward']['reward']==7
                    assert php(mode,'checkout_manual',pay=first,actor=uid,submit=True)
                    firstop=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={first}"))
                    assert claim(firstop,srid)=='held:none:7:0'
                    second,sh=renew('held',order)
                    assert 'service_reward' not in view(second)
                    independent,ih=renew('other',other)
                    assert view(independent)['service_reward']['reward']==7
                    assert php(mode,'checkout_reject',hash=fh,pay=first,owner=uid)
                    assert claim(firstop,srid)=='released:none:7:0'
                    again,ah=renew('after-release',order)
                    assert view(again)['service_reward']['reward']==7
                    rr=php(mode,'checkout_wallet',hash=ah,actor=uid)
                    assert rr['status']=='funded',rr
                    renewop=rr['operation']
                    for stage in ('progressed','progressed','applied','completed'):step(mode,renewop,stage)
                    assert claim(renewop,srid)=='consumed:none:7:1'
                    blocked,bh=renew('consumed',order)
                    assert 'service_reward' not in view(blocked)
                    independent,ih=renew('other-after-consumed',other)
                    assert view(independent)['service_reward']['reward']==7
                    sql(f"UPDATE discounts SET is_active=0 WHERE id={srid}")
                    # A partial bulk purchase earns only explicitly authorized retained items.
                    prev_states=sql("SELECT value FROM setting WHERE type='BOT_STATES'")
                    prev_agent=sql(f"SELECT CONCAT(is_agent,':',IFNULL(discount_percent,'')) FROM users WHERE userid={uid}")
                    try:
                        sql("UPDATE setting SET value=JSON_SET(value,'$.agencyState','on','$.sellState','on') WHERE type='BOT_STATES'")
                        sql(f"""UPDATE users SET is_agent=1,discount_percent='{{"normal":0}}' WHERE userid={uid}""")
                        bulk_campaign,_=rule('campaign','bulk-price',cfg,200)
                        for per_item,label in ((True,'partial'),(False,'full-only')):
                            config=dict(cfg,reward_delivery='per_item') if per_item else cfg
                            partial_pattern=dict(kind='tiers',metric='price',tiers=[dict(threshold=0,effects=dict(money=dict(type='percent',amount=50,cap=45)))])
                            pr,_=rule('reward',label,dict(config,benefit_pattern=partial_pattern),0,quota=2)
                            h=mode+'-reward-bulk-'+label
                            pid=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=300,actor=uid,quantity=3,agent_bought=1)
                            assert pid>0,(pid,last_diagnostics)
                            c=view(pid);assert c['service_reward']['base']==100 and c['service_reward']['reward']==45,c
                            before=balance()
                            funded=php(mode,'checkout_wallet',hash=h,actor=uid)
                            assert funded['status']=='funded',funded
                            po=funded['operation']
                            assert balance()==before-100
                            step(mode,po,'applied');step(mode,po,'progressed')
                            faults.append('get_unavailable');step(mode,po,'pending','pg_vendor_unavailable')
                            plan=php(mode,'resolution_preview',id=po,decision='refunded')
                            assert plan['refund']==66 and plan['cancel_count']==2,plan
                            sql("CREATE TRIGGER fixture_partial_cashback_fail BEFORE INSERT ON wallet_entries FOR EACH ROW SET NEW.delta_toman=IF(NEW.source_kind='wallet_service_reward',0,NEW.delta_toman)")
                            try:
                                resolved=php(mode,'resolve',id=po,decision='refunded',token=plan['token'])
                                assert resolved==dict(status='refunded',refund=66,retained=1,cancelled=2),resolved
                            finally:sql("DROP TRIGGER fixture_partial_cashback_fail")
                            assert balance()==before-34
                            assert sql(f"SELECT successful_at_us IS NULL FROM service_operations WHERE id={po}")=='1'
                            report=php(mode,'promotion_report',rule=pr)
                            if per_item:
                                assert claim(po,pr)=='held:none:17:0'
                                assert report['partial']==1 and report['completed']==0 and report['pending']==17 and report['net']==34 and report['unknown']==0,report
                                wire=len(requests)
                                assert php(mode,'service_reward_recover')>=1
                                assert len(requests)==wire and balance()==before-17 and claim(po,pr)=='consumed:none:17:1'
                                report=php(mode,'promotion_report',rule=pr)
                                assert report['partial']==1 and report['completed']==0 and report['bonus']==17 and report['pending']==0 and report['unknown']==0,report
                                assert php(mode,'service_reward_settle',id=po,actor=uid)['status']=='credited' and balance()==before-17
                            else:
                                assert claim(po,pr)=='released:none:45:0'
                                assert report['partial']==0 and report['completed']==0 and report['bonus']==0 and report['unknown']==0,report
                            assert php(mode,'resolve',id=po,decision='refunded',token=plan['token'])['status']=='stale'
                            sql(f"UPDATE discounts SET is_active=0 WHERE id={pr}")
                    finally:
                        sql("UPDATE setting SET value='"+prev_states.replace("'","''")+"' WHERE type='BOT_STATES'")
                        ag,discount=prev_agent.split(':',1)
                        sql(f"UPDATE users SET is_agent={ag},discount_percent='"+discount.replace("'","''")+f"' WHERE userid={uid}")
                    sql(f"UPDATE discounts SET is_active=0 WHERE id={bulk_campaign}")
                    # Both credits are genuinely earned; fail only the local
                    # ledger write, then keep the oldest claim broken.
                    frid,_=rule('reward','fairness',cfg,7)
                    before=balance();ops=[];claims=[]
                    sql("CREATE TRIGGER fixture_fair_reward_fail BEFORE INSERT ON wallet_entries FOR EACH ROW SET NEW.delta_toman=IF(NEW.source_kind='wallet_service_reward',0,NEW.delta_toman)")
                    try:
                        for label in ('first','second'):
                            pid,h=draft('fair-'+label)
                            assert view(pid)['service_reward']['reward']==7
                            r=php(mode,'checkout_wallet',hash=h,actor=uid)
                            assert r['status']=='funded',r
                            op=r['operation'];ops.append(op)
                            for stage in ('applied','completed'):step(mode,op,stage)
                            assert claim(op,frid)=='held:none:7:0'
                            claims.append(int(sql(f"SELECT id FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={frid}")))
                    finally:sql('DROP TRIGGER fixture_fair_reward_fail')
                    assert balance()==before-200 and claims[0]<claims[1]
                    assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE id IN ({claims[0]},{claims[1]}) AND recovery_order_at IS NOT NULL")=='2'
                    first_order=sql(f"SELECT recovery_order_at FROM discount_redemptions WHERE id={claims[0]}")
                    wire=len(requests)
                    sql(f"CREATE TRIGGER fixture_fair_reward_fail BEFORE INSERT ON wallet_entries FOR EACH ROW SET NEW.delta_toman=IF(NEW.source_kind='wallet_service_reward' AND NEW.source_ref='{claims[0]}',0,NEW.delta_toman)")
                    try:
                        assert php(mode,'service_reward_recover',limit=1,expect_diagnostic=dict(event='achbot.finance.service_reward_deferred',service_operation_id=ops[0]))==0
                        assert sql(f"SELECT recovery_order_at FROM discount_redemptions WHERE id={claims[0]}")>first_order
                        assert php(mode,'service_reward_recover',limit=1)==1
                        assert claim(ops[0],frid)=='held:none:7:0' and claim(ops[1],frid)=='consumed:none:7:1'
                        assert balance()==before-193 and len(requests)==wire
                    finally:sql('DROP TRIGGER fixture_fair_reward_fail')
                    assert php(mode,'service_reward_recover',limit=1)==1
                    assert php(mode,'service_reward_recover',limit=1)==0
                    assert claim(ops[0],frid)=='consumed:none:7:1' and balance()==before-186 and len(requests)==wire
                    assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='wallet_service_reward' AND source_ref IN ('{claims[0]}','{claims[1]}') AND delta_toman=7")=='2'
                    sql(f"UPDATE discounts SET is_active=0 WHERE id={frid}")
                    renew_cfg=dict(routes=['renew'],stack=True,scope=dict(plans=[7]))
                    def complete_renew(op):
                        for stage in ('progressed','progressed','applied','completed'):step(mode,op,stage)
                    def race_awards(label,rid,targets,amount,award_state='none'):
                        nonlocal subject_race
                        offers=[]
                        for owner,oid in targets:
                            p,h=renew(label+'-'+str(oid),oid,owner)
                            assert view(p,owner)['service_reward']['reward']==amount
                            offers.append((owner,oid,p,h))
                        balances={owner:balance(owner) for owner,_ in targets}
                        native_ids={native(oid)['id'] for _,oid in targets}
                        assert len(native_ids)==2
                        race=dict(ids=native_ids,seen=set(),barrier=threading.Barrier(2))
                        def admit(offer):
                            owner,oid,p,h=offer
                            return php(mode,'checkout_wallet',hash=h,actor=owner,concurrent_reward_admission=True)
                        subject_race=race
                        try:
                            with ThreadPoolExecutor(max_workers=2) as pool:
                                results=list(pool.map(admit,offers))
                        finally:subject_race=None
                        assert race['seen']==native_ids,(race,results)
                        winners=[i for i,r in enumerate(results) if r['ok'] and r['result']['status']=='funded']
                        assert len(winners)==1,results
                        win=winners[0];lose=1-win
                        assert not results[lose]['ok'],results
                        op=results[win]['result']['operation'];wo,_,wp,_=offers[win]
                        lo,oid,lp,lh=offers[lose]
                        assert claim(op,rid)==f'held:{award_state}:{amount}:0'
                        assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={lp}")=='1'
                        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={rid}")=='1'
                        # Even if the simultaneous SQL transaction was selected
                        # as a deadlock victim, retry proves the real domain denial.
                        before=finance()
                        php(mode,'checkout_wallet',hash=lh,actor=lo,expect_error='discount_quote_changed')
                        assert finance()==before
                        assert balance(wo)==balances[wo]-100
                        if lo!=wo:assert balance(lo)==balances[lo]
                        ordinary,oh=renew(label+'-ordinary',oid,lo)
                        assert 'service_reward' not in view(ordinary,lo)
                        rr=php(mode,'checkout_wallet',hash=oh,actor=lo)
                        assert rr['status']=='funded' and not claim(rr['operation'],rid),rr
                        complete_renew(op);complete_renew(rr['operation'])
                        earned='earned' if award_state=='reserved' else 'none'
                        assert claim(op,rid)==f'consumed:{earned}:{amount}:1'
                        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={rid}")=='1'
                        for owner,start in balances.items():
                            expected=start-100*sum(1 for u,_ in targets if u==owner)+(amount if owner==wo else 0)
                            assert balance(owner)==expected,(owner,balance(owner),expected)
                        sql(f"UPDATE discounts SET is_active=0 WHERE id={rid}")
                    # Two independent subscriptions of one beneficiary
                    # quote the same candidate-inclusive customer milestone.
                    count=int(sql(f"SELECT COUNT(*) FROM service_operations WHERE userid={uid} AND kind='RENEW' AND command_kind='checkout' AND successful_at_us IS NOT NULL"))
                    milestone=count+1
                    cp=dict(kind='tiers',metric='history',history=dict(kind='activity',metrics=['success_manual_renew'],measure='count'),
                        candidate=True,cadence=dict(kind='milestones'),
                        tiers=[dict(threshold=milestone,effects=dict(money=dict(type='amount',amount=11)))])
                    crid,_=rule('reward','concurrent-milestone',dict(renew_cfg,benefit_pattern=cp),0)
                    race_awards('milestone-race',crid,[(uid,order),(uid,other)],11,'reserved')
                    # Customer quota races independently of milestone keys.
                    qrid,_=rule('reward','concurrent-customer-quota',renew_cfg,13,limit=1)
                    race_awards('customer-race',qrid,[(uid,order),(uid,other)],13)
                    # Two owners now compete for the final global allowance.
                    uid2=9471 if mode=='strict' else 9472
                    sql(f"INSERT INTO users(userid,name,username,wallet,date,isAdmin,first_start) VALUES ({uid2},'Reward race fixture','reward_{uid2}',10000,'1700000000',0,'sent')")
                    p,h=draft('global-owner',uid2)
                    rr=php(mode,'checkout_wallet',hash=h,actor=uid2);assert rr['status']=='funded',rr
                    for stage in ('applied','completed'):step(mode,rr['operation'],stage)
                    foreign=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{rr['operation']}'"))
                    native(foreign)['expire']=int(time.time())+7200
                    grid,_=rule('reward','concurrent-global-quota',renew_cfg,17,quota=1)
                    race_awards('global-race',grid,[(uid,order),(uid2,foreign)],17)
                    assert sql(f"SELECT expire_count FROM discounts WHERE id={grid}")=='0'
                    # Aliases are distinct order references for one verified
                    # physical subscription. A new reference cannot reset its quota.
                    alias=php(mode,'alias',order=order,owner=uid)
                    # Lock an unrelated existing setting: neither absence nor
                    # presence of immutable origin may require its row lock.
                    assert php(mode,'origin_lock_scope',order=order) is None
                    origin=php(mode,'origin_lock_scope',order=alias)
                    assert origin['order_id']==alias and origin['owner_userid']==uid,origin
                    origin_type=f'ACHBOT_SERVICE_ORIGIN:{alias}'
                    sql(f"INSERT INTO setting(type,value) SELECT type,value FROM setting WHERE type='{origin_type}'")
                    duplicate=int(sql(f"SELECT MAX(id) FROM setting WHERE type='{origin_type}'"))
                    try:
                        php(mode,'origin_lock_scope',order=alias,expect_error='service_origin_record_invalid')
                    finally:
                        sql(f"DELETE FROM setting WHERE id={duplicate}")
                    assert php(mode,'origin_lock_scope',order=alias)==origin
                    sql(f"UPDATE orders_list SET fileid=7 WHERE id={alias}")
                    arid,_=rule('reward','physical-alias-quota',dict(renew_cfg,subject_limit=1),19)
                    p,h=renew('alias-original',order)
                    ap,ah=renew('alias-quoted',alias)
                    assert view(p)['service_reward']['reward']==19 and view(ap)['service_reward']['reward']==19
                    rr=php(mode,'checkout_wallet',hash=h,actor=uid);assert rr['status']=='funded',rr
                    assert claim(rr['operation'],arid)=='held:none:19:0'
                    before=finance()
                    php(mode,'checkout_wallet',hash=ah,actor=uid,expect_error='discount_quote_changed')
                    assert finance()==before
                    complete_renew(rr['operation'])
                    assert claim(rr['operation'],arid)=='consumed:none:19:1'
                    ap,ah=renew('alias-ordinary',alias)
                    assert 'service_reward' not in view(ap)
                    p,h=renew('alias-independent',other)
                    assert view(p)['service_reward']['reward']==19
                    rr=php(mode,'checkout_wallet',hash=ah,actor=uid);assert rr['status']=='funded',rr
                    assert not claim(rr['operation'],arid)
                    complete_renew(rr['operation'])
                    assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={arid}")=='1'
                    sql(f"UPDATE discounts SET is_active=0 WHERE id={arid}")
                    # Zero-price commercial service is not a synthetic
                    # debit. A percentage of zero yields no reward; fixed
                    # credit is possible only when authored stacking allows it.
                    zid,_=rule('campaign','free-service',cfg,100)
                    pr,_=rule('reward','free-percentage',cfg,50,typ='percent')
                    p,h=draft('free-percentage')
                    assert sql(f"SELECT price FROM pays WHERE id={p}")=='0' and 'service_reward' not in view(p)
                    sql(f"UPDATE discounts SET is_active=0 WHERE id={pr}")
                    nr,_=rule('reward','free-nonstacking',dict(cfg,stack=False),23)
                    p,h=draft('free-nonstacking')
                    assert 'service_reward' not in view(p)
                    sql(f"UPDATE discounts SET is_active=0 WHERE id={nr}")
                    zr,_=rule('reward','free-fixed',cfg,23)
                    p,h=draft('free-fixed')
                    c=view(p)['service_reward'];assert c['base']==0 and c['reward']==23,c
                    before=balance();rr=php(mode,'checkout_wallet',hash=h,actor=uid)
                    assert rr['status']=='funded',rr
                    op=rr['operation']
                    assert balance()==before and claim(op,zr)=='held:none:23:0'
                    assert sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={op}")=='1'
                    for stage in ('applied','completed'):step(mode,op,stage)
                    assert claim(op,zr)=='consumed:none:23:1' and balance()==before+23
                    assert php(mode,'service_reward_settle',id=op,actor=uid)['status']=='credited'
                    assert balance()==before+23 and sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={zr}")=='1'
                finally:
                    if ids:sql("UPDATE discounts SET is_active=0 WHERE id IN ("+','.join(map(str,ids))+")")
                    sql(f"UPDATE server_plans SET price={old_price} WHERE id=7")
                cases.append(mode+'_service_reward_net_debit_milestone_independent_credit_recovery')
                cases.append(mode+'_service_reward_actual_receipt_cancel_release_and_retry')
                cases.append(mode+'_service_reward_subject_quota_hold_release_consumption')
                cases.append(mode+'_service_reward_partial_item_exact_refund_and_credit_recovery')
                cases.append(mode+'_service_reward_recovery_fairness_after_persistent_failure')
                cases.append(mode+'_service_reward_concurrent_customer_milestone_original_admissions')
                cases.append(mode+'_service_reward_concurrent_global_and_customer_allowances')
                cases.append(mode+'_service_reward_import_origin_independent_lock_scope')
                cases.append(mode+'_service_reward_physical_alias_allowance_and_ordinary_checkout')
                cases.append(mode+'_service_reward_zero_commercial_fixed_percent_stack_and_replay')

            def subject_history_cases(mode):
                def subscription(suffix):
                    buy=issue(mode,'history-'+suffix);fund(mode,buy)
                    for stage in ('applied','completed'):step(mode,buy,stage)
                    order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                    u=native(order);u['expire']=int(time.time())+7200
                    u['data_limit']=1000;u['used_traffic']=333;u['status']='active'
                    sql(f"UPDATE orders_list SET autoRenew='on',auto_renew_since_us=UNIX_TIMESTAMP()*1000000-86400000000,auto_renew_start_known=1 WHERE id={order}")
                    return order
                def draft(order,suffix,price):
                    h=mode+'-history-'+suffix
                    pid=php(mode,'checkout_insert',hash=h,type='RENEW_ACCOUNT',price=100,order=order)
                    assert pid>0 and sql(f"SELECT price FROM pays WHERE id={pid}")==str(price),(pid,last_diagnostics)
                    return h,pid
                def complete(h):
                    r=php(mode,'checkout_wallet',hash=h);assert r['status']=='funded',r
                    for stage in ('progressed','progressed','applied','completed'):step(mode,r['operation'],stage)
                    return r['operation']
                order=subscription('target')
                other=subscription('other')
                h,_=draft(order,'original',100);op=complete(h)
                assert php(mode,'subject_original',id=op)['success']['entitlement']['ended'] is False
                assert php(mode,'subject_history_identity',id=op)==[True,False,True,False,False,None]
                subject=dict(kind='subject_activity',identity='reference',continuous=True,
                    admission=dict(kind='subject_before_end',value=True),
                    value=dict(kind='activity',metrics=['success_manual_renew'],measure='streak',operator='at_least',value=1))
                name=mode+'-same-subscription'
                cfg=json.dumps(dict(routes=['renew'],stack=False,scope=dict(plans=[7]),subject_conditions=subject))
                sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{name}','campaign','{name}','{cfg}','amount',10,0,20,-1,1000)")
                rule=int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
                before=len(requests);money=finance()
                for oid,price in ((order,90),(other,100)):
                    quote=php(mode,'commercial_quote',request=dict(customer_id=1001,route='renew',order_id=oid))['ordinary']
                    assert quote['final_price_toman']==price,quote
                assert len(requests)==before and finance()==money
                h,pid=draft(other,'unrelated',100)
                h,pid=draft(order,'qualified',90);op=complete(h)
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={rule}")=='consumed'
                h,pid=draft(order,'stale',90);money=finance()
                sql(f"UPDATE orders_list SET autoRenew='off',auto_renew_since_us=NULL,auto_renew_start_known=0 WHERE id={order}")
                php(mode,'checkout_wallet',hash=h,expect_error='discount_quote_changed')
                assert finance()==money and sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                sql(f"UPDATE orders_list SET autoRenew='on',auto_renew_since_us=CAST(UNIX_TIMESTAMP(NOW(6))*1000000 AS UNSIGNED),auto_renew_start_known=1 WHERE id={order}")
                h,_=draft(order,'restarted',100)
                sql(f"UPDATE discounts SET is_active=0 WHERE id={rule}")
                cases.append(mode+'_same_subscription_history_actual_quote_admission_continuity')

                # The same numerical basis, pinned to this reference,
                # must not count a different subscription's successes.
                basis=dict(kind='subject_activity',identity='reference',
                    value=dict(kind='activity',metrics=['success_manual_renew'],measure='count'))
                pattern=dict(kind='tiers',metric='history',history=basis,tiers=[
                    dict(threshold=1,effects=dict(money=dict(type='amount',amount=10))),
                    dict(threshold=2,effects=dict(money=dict(type='amount',amount=20)))])
                name=mode+'-same-subscription-tier'
                cfg=json.dumps(dict(routes=['renew'],stack=False,scope=dict(plans=[7]),benefit_pattern=pattern))
                sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{name}','campaign','{name}','{cfg}','amount',0,0,20,-1,1000)")
                rule=int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
                money=finance();before=len(requests)
                for oid,price in ((order,80),(other,100)):
                    quote=php(mode,'commercial_quote',request=dict(customer_id=1001,route='renew',order_id=oid))['ordinary']
                    assert quote['final_price_toman']==price,quote
                assert len(requests)==before and finance()==money
                h,pid=draft(order,'reference-tier',80)
                hother,_=draft(other,'reference-tier-other',100)
                op=complete(h)
                original=json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={op}"))['request']['policy']['campaign']
                assert original['pattern']['value']==2 and original['pattern']['threshold']==2,original
                sql(f"UPDATE discounts SET is_active=0 WHERE id={rule}")
                cases.append(mode+'_retained_history_tiers_customer_and_subject')

                # The top-up is a customer Wallet credit, not a subscription
                # debit. Consent must predate its actual ledger posting, not
                # the invoice: create the invoice BEFORE opting back in.
                topup_hash=mode+'-anchor-topup'
                topup=php(mode,'checkout_insert',hash=topup_hash,type='INCREASE_WALLET',price=100)
                assert topup>0
                sql(f"UPDATE orders_list SET autoRenew='on',auto_renew_since_us=TIMESTAMPDIFF(MICROSECOND,'1970-01-01',UTC_TIMESTAMP(6)),auto_renew_start_known=1 WHERE id={order}")
                sql(f"UPDATE orders_list SET autoRenew='off',auto_renew_since_us=NULL,auto_renew_start_known=0 WHERE id={other}")
                subject=dict(kind='subject_topup_activity',value=dict(kind='activity',metrics=['credited_topup'],
                    measure='sum',operator='at_least',value=100,payment=dict(methods=['bank_transfer'])))
                name=mode+'-topup-consent-anchor'
                cfg=json.dumps(dict(routes=['renew'],stack=False,scope=dict(plans=[7]),subject_conditions=subject))
                sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{name}','campaign','{name}','{cfg}','amount',10,0,20,-1,1000)")
                rule=int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
                def anchor_price(oid,price):
                    money=finance();calls=len(requests)
                    quote=php(mode,'commercial_quote',request=dict(customer_id=1001,route='renew',order_id=oid))['ordinary']
                    assert quote['final_price_toman']==price,(quote,oid,price)
                    if price is None:
                        assert quote['conditional_price_toman']==100 and quote['campaign'] is None,quote
                    assert len(requests)==calls and finance()==money
                assert php(mode,'checkout_manual',pay=topup,submit=True)
                # The seeded legacy paid-looking invoice is unproven;
                # the submitted receipt cannot establish a positive offer.
                anchor_price(order,None)
                h,_=draft(order,'anchor-uncredited',100)
                credit=php(mode,'checkout_approve',hash=topup_hash)
                assert credit['funding']=='wallet_only',credit
                assert php(mode,'checkout_approve',hash=topup_hash)['credit']['replayed']
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{topup}' AND delta_toman=100")=='1'
                anchor_price(order,90)
                anchor_price(other,100)
                h,_=draft(order,'anchor-qualified',90);op=complete(h)
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={rule}")=='consumed'
                h,pid=draft(order,'anchor-stale',90);money=finance()
                sql(f"UPDATE orders_list SET autoRenew='off',auto_renew_since_us=NULL,auto_renew_start_known=0 WHERE id={order}")
                php(mode,'checkout_wallet',hash=h,expect_error='discount_quote_changed')
                assert finance()==money and sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                sql(f"UPDATE orders_list SET autoRenew='on',auto_renew_since_us=TIMESTAMPDIFF(MICROSECOND,'1970-01-01',UTC_TIMESTAMP(6)),auto_renew_start_known=1 WHERE id={order}")
                anchor_price(order,None)
                h,_=draft(order,'anchor-restarted',100)
                # A migrated observation after the credit cannot certify
                # uninterrupted consent before its first observed instant.
                sql(f"UPDATE orders_list SET auto_renew_start_known=0 WHERE id={order}")
                h,pid=draft(order,'anchor-observed-unknown',100)
                sql(f"UPDATE discounts SET is_active=0 WHERE id={rule}")
                cases.append(mode+'_verified_topup_original_credit_continuity_and_reconsent')

                # Explicit verified reset routes are part of the same exact
                # subscription history, not unrelated customer activity.
                subject=dict(kind='subject_activity',identity='reference',
                    value=dict(kind='activity',metrics=['success_manual_renew'],break_metrics=['success_auto_renew'],
                               measure='streak',operator='at_least',value=1))
                name=mode+'-same-reference-reset'
                cfg=json.dumps(dict(routes=['renew'],stack=False,scope=dict(plans=[7]),subject_conditions=subject))
                sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{name}','campaign','{name}','{cfg}','amount',10,0,20,-1,1000)")
                rule=int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
                def auto_complete(oid):
                    target=native(oid)
                    target['expire']=int(time.time())+7200
                    target['data_limit']=1000;target['used_traffic']=333;target['status']='active'
                    sql(f"UPDATE orders_list SET autoRenew='on',auto_renew_since_us=TIMESTAMPDIFF(MICROSECOND,'1970-01-01',UTC_TIMESTAMP(6)),auto_renew_start_known=1 WHERE id={oid}")
                    r=php(mode,'auto',order=oid);assert r['status']=='funded',r
                    for stage in ('progressed','applied','completed'):step(mode,r['id'],stage)
                anchor_price(order,90)
                anchor_price(other,100)
                auto_complete(other)
                anchor_price(order,90)
                auto_complete(order)
                anchor_price(order,100)
                h,_=draft(order,'manual-after-reset',100);complete(h)
                anchor_price(order,90)
                h,_=draft(order,'manual-requalified',90);op=complete(h)
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={rule}")=='consumed'
                sql(f"UPDATE discounts SET is_active=0 WHERE id={rule}")
                cases.append(mode+'_same_reference_explicit_route_reset_and_requalification')

                # An optional ended-entitlement reset breaks the current
                # streak and the retained successful stream, not purchases.
                order=subscription('end-reset')
                for suffix in ('end-first','end-second'):
                    h,_=draft(order,suffix,100);complete(h)
                subject=dict(kind='subject_activity',identity='reference',reset_on_end=True,
                    value=dict(kind='activity',metrics=['success_manual_renew'],measure='streak',operator='at_least',value=2))
                name=mode+'-entitlement-end-reset'
                cfg=json.dumps(dict(routes=['renew'],stack=False,scope=dict(plans=[7]),subject_conditions=subject))
                sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{name}','campaign','{name}','{cfg}','amount',10,0,20,-1,1000)")
                rule=int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
                # No fan-out for read-only previews; actual admission proves
                # the current endpoint and revalidates a previously shown offer.
                anchor_price(order,None)
                h,pid=draft(order,'end-active',90)
                u=native(order);u['used_traffic']=u['data_limit']
                money=finance()
                php(mode,'checkout_wallet',hash=h,expect_error='discount_quote_changed')
                assert finance()==money and sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                h,_=draft(order,'end-quota-new',100);op=complete(h)
                assert php(mode,'subject_original',id=op)['success']['entitlement']['ended'] is True
                h,_=draft(order,'end-quota-one',100);complete(h)
                h,_=draft(order,'end-quota-two',90)
                # The same reset applies to actual expiry, independently
                # of volume and the provider's textual status label.
                u=native(order);u['expire']=int(time.time())-10
                h,_=draft(order,'end-time-new',100);op=complete(h)
                assert php(mode,'subject_original',id=op)['success']['entitlement']['ended'] is True
                h,_=draft(order,'end-time-one',100);complete(h)
                h,_=draft(order,'end-time-two',90);op=complete(h)
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={rule}")=='consumed'
                sql(f"UPDATE discounts SET is_active=0 WHERE id={rule}")
                cases.append(mode+'_same_reference_ended_entitlement_resets_and_requalifies')
            def commercial_condition_cases(mode):
                buy=issue(mode,'subject-rule-buy');fund(mode,buy)
                for stage in ('applied','completed'):step(mode,buy,stage)
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                u=native(order)
                def entitlement(used=333):
                    u['expire']=int(time.time())+7200
                    u['data_limit']=1000;u['used_traffic']=used;u['status']='active'
                entitlement()
                sql(f"UPDATE orders_list SET autoRenew='on',auto_renew_since_us=UNIX_TIMESTAMP()*1000000-172800000000,auto_renew_start_known=1 WHERE id={order}")
                subject=dict(kind='all',conditions=[
                    dict(kind='subject_before_end',value=True),
                    dict(kind='subject_remaining_volume',operator='at_least',value=667),
                    dict(kind='subject_volume_percent',operator='at_least',value=66),
                    dict(kind='subject_auto_renew',value=True),
                    dict(kind='subject_continuous',operator='at_least',value=86400)])
                transaction=dict(kind='all',conditions=[
                    dict(kind='transaction_quantity',operator='exactly',value=1),
                    dict(kind='transaction_price',operator='at_least',value=100)])
                name=mode+'-exact-subject-rule'
                cfg=json.dumps(dict(routes=['renew','auto_renew'],stack=False,scope=dict(plans=[7]),subject_conditions=subject,transaction_conditions=transaction))
                sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{name}','campaign','{name}','{cfg}','amount',10,0,20,-1,1000)")
                rule=int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
                before=len(requests);money=finance()
                quote=php(mode,'commercial_quote',request=dict(customer_id=1001,route='renew',order_id=order))['ordinary']
                assert len(requests)==before and finance()==money,quote
                assert quote['final_price_toman'] is None or quote['final_price_toman']==100,quote
                h=mode+'-condition-renew'
                pid=php(mode,'checkout_insert',hash=h,type='RENEW_ACCOUNT',price=100,order=order)
                assert pid>0 and sql(f"SELECT price FROM pays WHERE id={pid}")=='90',(pid,last_diagnostics)
                before=len(requests);money=finance()
                php(mode,'telegram_wallet',callback='pw_'+h,missing_key=True)
                assert len(requests)==before and finance()==money
                entitlement(334)
                php(mode,'checkout_wallet',hash=h,expect_error='discount_quote_changed')
                assert finance()==money and sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                entitlement()
                r=php(mode,'checkout_wallet',hash=h);assert r['status']=='funded',r
                op=r['operation']
                assert sql(f"SELECT price_toman FROM service_operations WHERE id={op}")=='90'
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={rule}")=='consumed'
                for stage in ('progressed','progressed','applied','completed'):step(mode,op,stage)
                assert php(mode,'subject_original',id=op)['success']['entitlement']['remaining_volume']==667
                entitlement();h=mode+'-condition-outage';faults.append('get_unavailable')
                pid=php(mode,'checkout_insert',hash=h,type='RENEW_ACCOUNT',price=100,order=order)
                assert pid>0 and sql(f"SELECT price FROM pays WHERE id={pid}")=='100',(pid,last_diagnostics)
                r=php(mode,'checkout_wallet',hash=h);assert r['status']=='funded',r
                op=r['operation']
                for stage in ('progressed','progressed','applied','completed'):step(mode,op,stage)
                entitlement()
                reward_name=mode+'-auto-success-reward'
                reward_cfg=json.dumps(dict(routes=['auto_renew'],stack=True,scope=dict(plans=[7]),subject_conditions=subject))
                sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{reward_name}','reward','{reward_name}','{reward_cfg}','percent',10,0,2,-1,1000)")
                reward_rule=int(sql(f"SELECT id FROM discounts WHERE hash_id='{reward_name}'"))
                r=php(mode,'auto',order=order);assert r['status']=='funded',r
                op=r['id']
                assert sql(f"SELECT price_toman FROM service_operations WHERE id={op}")=='90',r
                assert sql(f"SELECT CONCAT(state,':',service_reward_toman) FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={reward_rule}")=='held:9'
                step(mode,op,'progressed');step(mode,op,'applied');step(mode,op,'completed')
                assert sql(f"SELECT CONCAT(state,':',service_reward_toman,':',wallet_entry_id IS NOT NULL) FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={reward_rule}")=='consumed:9:1'
                report=php(mode,'promotion_report',rule=reward_rule)
                assert report['bonus']==9 and report['net']==90 and report['unknown']==0,report
                sql(f"UPDATE discounts SET is_active=0 WHERE id={reward_rule}")
                assert php(mode,'success_payment_original',id=op)==dict(method='wallet',network=None,network_known=True,origin='automatic')
                cases.append(mode+'_service_reward_automatic_renewal_verified_net_debit')
                count=int(sql("SELECT COUNT(*) FROM service_operations WHERE userid=1001 AND command_kind='automatic_renewal' AND stage='completed' AND price_toman>0 AND resolution_kind IS NULL"))
                condition=dict(kind='activity',metrics=['success_auto_renew'],measure='count',operator='exactly',value=count,
                               payment=dict(methods=['wallet'],origins=['automatic']))
                wrong=dict(condition,payment=dict(methods=['wallet'],origins=['direct']),value=0)
                assert php(mode,'success_audience_fact',definitions=[condition,wrong],now=int(time.time()))==[True,True]
                sql(f"UPDATE discounts SET is_active=0 WHERE id={rule}")
                # Explicit code is evaluated with the same exact facts.
                entitlement();h=mode+'-condition-coupon'
                pid=php(mode,'checkout_insert',hash=h,type='RENEW_ACCOUNT',price=100,order=order);assert pid>0
                code=mode+'-subject-coupon';cfg=json.dumps(dict(routes=['renew'],stack=False,subject_conditions=subject,transaction_conditions=transaction))
                sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{cfg}','{code}','percent',10,0,1,1)")
                r=php(mode,'checkout_discount',pay=pid,code=code);assert r['success'] and r['price']==90,r
                h=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                entitlement(334);money=finance()
                php(mode,'checkout_wallet',hash=h,expect_error='discount_quote_changed')
                assert finance()==money
                entitlement()
                r=php(mode,'checkout_wallet',hash=h);assert r['status']=='funded',r
                for stage in ('progressed','progressed','applied','completed'):step(mode,r['operation'],stage)
                cases.append(mode+'_exact_subject_conditions_manual_coupon_automatic_revalidation_and_unknown')
            def verified_subject_cycle_cases(mode):
                h=mode+'-subject-cycle-buy'
                pid=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=100);assert pid>0
                r=php(mode,'checkout_wallet',hash=h);assert r['status']=='funded',r
                buy=r['operation']
                for stage in ('applied','completed'):step(mode,buy,stage)
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                u=native(order)
                # The unmodified original purchase proves a real cycle, not
                # the local order's current plan or assumed age.
                def renew(label,expected_total):
                    h=mode+'-cycle-'+label
                    pid=php(mode,'checkout_insert',hash=h,type='RENEW_ACCOUNT',price=100,order=order);assert pid>0
                    r=php(mode,'checkout_wallet',hash=h);assert r['status']=='funded',r
                    op=r['operation']
                    subject=php(mode,'subject_original',id=op)['subject']
                    ratio=subject['entitlement']['time_ratio']
                    if expected_total is None:assert ratio is None,subject
                    else:assert ratio is not None and ratio[1]==expected_total and 0<=ratio[0]<=ratio[1],subject
                    for stage in ('progressed','progressed','applied','completed'):step(mode,op,stage)
                    return subject
                duration=int(sql("SELECT duration_seconds FROM server_plans WHERE id=7"))
                renew('initial',duration)
                # Extend the real current cycle rather than use the purchased
                # extension's duration as the denominator.
                sql("INSERT INTO increase_day(volume,price) VALUES (1,100) ON DUPLICATE KEY UPDATE price=VALUES(price)")
                offer=int(sql("SELECT MAX(id) FROM increase_day WHERE volume=1 AND server_id IS NULL"))
                h=mode+'-cycle-add-time'
                pid=php(mode,'checkout_insert',hash=h,type=f'INCREASE_DAY_{order}_{offer}',price=100,order=order,days=1,addon_kind='day',offer=offer);assert pid>0
                r=php(mode,'checkout_wallet',hash=h);assert r['status']=='funded',r
                op=r['operation']
                for stage in ('progressed','applied','completed'):step(mode,op,stage)
                renew('extended',duration+86400)
                # An unjournaled external entitlement change does not supply
                # a denominator; a completed replacement then establishes one.
                expiry=u['expire'];u['expire']=(int(datetime.fromisoformat(expiry.replace('Z','+00:00')).timestamp()) if isinstance(expiry,str) else int(expiry))-60
                renew('changed',None)
                renew('replacement',duration)
                cases.append(mode+'_verified_current_cycle_purchase_renewal_extension_and_external_unknown')
            def report_revision_cases(mode):
                nonlocal fixture_report_channel
                def stage_id(op,stage,role='service_admin'):
                    return int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='{stage}' AND role='{role}'"))
                def state(rid):
                    return sql(f"SELECT state FROM payment_followup_intents WHERE id={rid}")
                def wire(rid):
                    return sql(f"SELECT CONCAT_WS(':',wire_action,wire_recipient,COALESCE(wire_message_id,0),result,COALESCE(ack_message_id,0)) FROM payment_followup_attempts WHERE intent_id={rid} ORDER BY attempt_no").splitlines()
                def ack(rid):
                    return int(sql(f"SELECT ack_message_id FROM payment_followup_attempts WHERE intent_id={rid} AND result='acknowledged'"))
                def due(rid):
                    sql(f"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE id={rid}")
                def create(label):
                    nonlocal fixture_report_channel
                    # Projection-only cases use a single original recipient.
                    # The ambiguous-send case explicitly exercises shared
                    # content and independent recipient dispatch.
                    fixture_report_channel='@fixture_report' if label=='ambiguous-send' else ''
                    op=issue(mode,'report-revision-'+label)
                    receipt=invoice(mode,'report-revision-'+label,op)
                    assert settle(mode,receipt)['funding']=='funded'
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={receipt[0]} AND stage='wallet_credit'")=='0'
                    return op,receipt[0]
                def complete(op):
                    step(mode,op,'applied');step(mode,op,'completed')
                    return int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op}"))
                def compact(rid):
                    original=sql(f"SELECT * FROM payment_followup_intents WHERE id={rid}")
                    digest=sql(f"SELECT payload_sha256 FROM payment_followup_intents WHERE id={rid}")
                    size=int(sql(f"SELECT OCTET_LENGTH(sealed_payload) FROM payment_followup_intents WHERE id={rid}"))
                    attempts=sql(f"SELECT * FROM payment_followup_attempts WHERE intent_id={rid} ORDER BY attempt_no")
                    estimate=php(mode,'retain_followup',id=rid,preview=True)
                    assert estimate['eligible'] and estimate['payload_bytes']==size-71,estimate
                    assert sql(f"SELECT * FROM payment_followup_intents WHERE id={rid}")==original
                    assert php(mode,'retain_followup',id=rid)==estimate
                    assert sql(f"SELECT payload_sha256 FROM payment_followup_intents WHERE id={rid}")==digest
                    marker=sql(f"SELECT sealed_payload FROM payment_followup_intents WHERE id={rid}")
                    assert re.fullmatch(r'achfr1:[a-f0-9]{64}',marker),marker
                    assert sql(f"SELECT * FROM payment_followup_attempts WHERE intent_id={rid} ORDER BY attempt_no")==attempts
                    assert php(mode,'retain_followup',id=rid)['eligible'] is False
                    return marker
                # Ready before first send: one final packet, old rows retained
                # as never-attempted superseded evidence.
                op,pid=create('terminal-first');funded=stage_id(op,'service_funded')
                did=complete(op);assert php(mode,'deliver',id=did)=='acknowledged'
                finished=stage_id(op,'service_completed');delivered=stage_id(op,'service_delivered')
                before=finance();n=len(requests)
                assert php(mode,'followup',id=funded)=='acknowledged'
                assert state(funded)==state(finished)=='superseded' and state(delivered)=='acknowledged'
                assert not wire(funded) and not wire(finished) and wire(delivered)[0].startswith('send:9001:0:acknowledged:')
                body=sql(f"SELECT text FROM fixture_followup WHERE intent_id={delivered}")
                assert 'Telegram' in body and f'P{pid}' in body and 'NextPay' in body
                credit=int(sql(f"SELECT wallet_credit_entry_id FROM payment_attempts WHERE pay_row_id={pid}"))
                debit=int(sql(f"SELECT debit_entry_id FROM service_operations WHERE id={op}"))
                assert f'W{credit}' in body and f'W{debit}' in body,body
                assert finance()==before and len(requests)==n
                for rid in (funded,finished,delivered):
                    compact(rid)
                    assert php(mode,'followup',id=rid)==state(rid)
                assert finance()==before and len(requests)==n
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id IN ({funded},{finished},{delivered})")=='1'
                cases.append(mode+'_logical_report_final_before_first_send')
                # Progress first, then edit exactly the pinned identity. A
                # failed edit recovers without operator or a duplicate send.
                op,pid=create('progress');funded=stage_id(op,'service_funded')
                assert php(mode,'followup',id=funded)=='acknowledged';mid=ack(funded)
                did=complete(op);finished=stage_id(op,'service_completed')
                before=finance();n=len(requests)
                marker=compact(funded)
                # An altered compact proof cannot authorize a new revision.
                sql(f"UPDATE payment_followup_intents SET sealed_payload='achfr1:{'0'*64}',updated_at=updated_at WHERE id={funded}")
                assert php(mode,'followup',id=finished)=='unavailable' and not wire(finished)
                sql(f"UPDATE payment_followup_intents SET sealed_payload='{marker}',updated_at=updated_at WHERE id={funded}")
                # A changed historical ACK cannot become a new edit target.
                sql(f"UPDATE payment_followup_attempts SET ack_message_id={mid+999} WHERE intent_id={funded}")
                assert php(mode,'followup',id=finished)=='unavailable' and not wire(finished)
                sql(f"UPDATE payment_followup_attempts SET ack_message_id={mid} WHERE intent_id={funded}")
                assert php(mode,'followup',id=finished,unknown_ack=True)=='pending'
                assert wire(finished)==[f'edit_text:9001:{mid}:unknown:0']
                assert php(mode,'followup',id=finished)=='not_due'
                assert php(mode,'deliver',id=did)=='acknowledged'
                delivered=stage_id(op,'service_delivered')
                assert php(mode,'followup',id=delivered)=='not_due'
                saved=isolate_followup(delivered)
                assert php(mode,'maintain_followups',limit=1)==[]
                restore_followups(saved)
                due(finished)
                assert php(mode,'followup',id=delivered,response=dict(ok=False,error_code=400,description='Bad Request: message is not modified'))=='acknowledged'
                assert ack(finished)==mid and state(delivered)=='pending'
                assert php(mode,'followup',id=delivered)=='acknowledged' and ack(delivered)==mid
                assert wire(delivered)==[f'edit_text:9001:{mid}:acknowledged:{mid}']
                # An earlier UNKNOWN is retained even after a later ACK.
                assert php(mode,'retain_followup',id=finished)['eligible'] is False
                compact(delivered)
                assert finance()==before and len(requests)==n
                cases.append(mode+'_logical_report_exact_edit_recovers_and_keeps_same_identity')
                cases.append(mode+'_logical_report_compact_predecessors_and_original_ack')
                # Known missing summary -> new send to the already pinned
                # chat. No fake ACK, never re-create receipt media.
                op,_=create('missing');funded=stage_id(op,'service_funded')
                assert php(mode,'followup',id=funded)=='acknowledged';mid=ack(funded)
                did=complete(op);finished=stage_id(op,'service_completed')
                assert php(mode,'followup',id=finished,response=dict(ok=False,error_code=400,description='Bad Request: message to edit not found'))=='pending'
                assert wire(finished)==[f'edit_text:9001:{mid}:rejected:0']
                assert php(mode,'followup',id=finished)=='acknowledged'
                replacement=ack(finished);assert replacement!=mid
                assert wire(finished)[1]==f'send:9001:0:acknowledged:{replacement}'
                compact(finished)
                assert php(mode,'deliver',id=did)=='acknowledged'
                delivered=stage_id(op,'service_delivered')
                # Even an earlier rejected attempt is bound to the compact proof.
                sql(f"UPDATE payment_followup_attempts SET failure_reason='fixture_changed' WHERE intent_id={finished} AND attempt_no=1")
                assert php(mode,'followup',id=delivered)=='unavailable' and not wire(delivered)
                sql(f"UPDATE payment_followup_attempts SET failure_reason='followup_edit_target_missing' WHERE intent_id={finished} AND attempt_no=1")
                assert php(mode,'followup',id=delivered)=='acknowledged' and ack(delivered)==replacement
                cases.append(mode+'_logical_report_deleted_message_replaced_once')
                # Unknown non-idempotent first send blocks only that logical
                # recipient. Native, delivery and the channel still succeed.
                op,_=create('ambiguous-send');funded=stage_id(op,'service_funded')
                assert php(mode,'followup',id=funded,unknown_ack=True)=='unknown'
                did=complete(op);assert php(mode,'deliver',id=did)=='acknowledged'
                delivered=stage_id(op,'service_delivered')
                assert php(mode,'followup',id=delivered)=='not_ready' and not wire(delivered)
                saved=isolate_followup(delivered)
                assert php(mode,'maintain_followups',limit=1)==[]
                restore_followups(saved)
                channel=stage_id(op,'service_delivered','service_channel')
                assert php(mode,'followup',id=channel)=='acknowledged'
                before=finance();n=len(requests)
                token=php(mode,'preview_followup',id=funded,actor=9001)
                assert php(mode,'followup',id=funded,actor=9001,confirmation=token)=='acknowledged'
                assert php(mode,'followup',id=delivered)=='acknowledged' and ack(delivered)==ack(funded)
                assert finance()==before and len(requests)==n
                cases.append(mode+'_logical_report_unknown_send_isolated_from_service_and_peer')
                # Retry-After is inherited across both unattempted revisions,
                # not bypassed by completing the service or delivering it.
                op,_=create('rate-inheritance');funded=stage_id(op,'service_funded')
                assert php(mode,'followup',id=funded,response=dict(ok=False,error_code=429,description='Too Many Requests',parameters=dict(retry_after=120)))=='pending'
                stamp=sql(f"SELECT next_attempt_at FROM payment_followup_intents WHERE id={funded}")
                did=complete(op);finished=stage_id(op,'service_completed')
                assert php(mode,'followup',id=finished)=='not_due'
                assert state(funded)=='superseded' and sql(f"SELECT next_attempt_at FROM payment_followup_intents WHERE id={finished}")==stamp
                assert php(mode,'deliver',id=did)=='acknowledged';delivered=stage_id(op,'service_delivered')
                assert php(mode,'followup',id=delivered)=='not_due'
                assert state(finished)=='superseded' and sql(f"SELECT next_attempt_at FROM payment_followup_intents WHERE id={delivered}")==stamp
                compact(funded);compact(finished)
                assert php(mode,'followup',id=delivered)=='not_due' and not wire(delivered)
                assert sql(f"SELECT next_attempt_at FROM payment_followup_intents WHERE id={delivered}")==stamp
                assert not wire(delivered);due(delivered)
                assert php(mode,'followup',id=delivered)=='acknowledged'
                assert wire(delivered)[0].startswith('send:9001:0:acknowledged:')
                cases.append(mode+'_logical_report_rate_limit_survives_multiple_revisions')
                # A different original report destination is not serialized
                # by the service execution or another recipient's lease.
                op,_=create('lock-independent');funded=stage_id(op,'service_funded')
                saved=isolate_followup(funded);due(funded)
                assert php(mode,'maintain_followups',limit=1,block_service=op)=={str(funded):'acknowledged'}
                restore_followups(saved)
                cases.append(mode+'_logical_report_transport_lease_independent_of_native')
                complete(op)
                fixture_report_channel=None

            def discount_lifecycle_cases(mode):
                nonlocal fixture_report_channel
                # All facts come from the real checkout and original service
                # operation; the provider is the existing owned loopback peer.
                def quota(op):
                    return sql(f"SELECT CONCAT(r.state,':',d.expire_count) FROM discount_redemptions r JOIN discounts d ON d.id=r.discount_id WHERE r.service_operation_id={op}")
                def funded(label,quantity=1,percent=10):
                    code=mode+'-coupon-'+label
                    base=100*quantity
                    pid=php(mode,'checkout_insert',hash=code,type='BUY_SUB',price=base,quantity=quantity)
                    assert pid>0,pid
                    sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','{code}','percent',{percent},0,1,1)")
                    r=php(mode,'checkout_discount',pay=pid,code=code)
                    assert r['success'] and r['price']==base-base*percent//100,r
                    h=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                    r=php(mode,'checkout_wallet',hash=h)
                    assert r['status']=='funded',r
                    op=r['operation']
                    assert quota(op)=='consumed:0'
                    return op,code
                def intent(op,stage,role='service_admin'):
                    return int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='{stage}' AND role='{role}'"))
                def ack(rid):
                    return int(sql(f"SELECT ack_message_id FROM payment_followup_attempts WHERE intent_id={rid} AND result='acknowledged'"))
                def body(rid,code,restored=False):
                    rows=sql(f"SELECT HEX(text) FROM fixture_followup WHERE intent_id={rid} ORDER BY id").splitlines()
                    assert rows,(rid,code)
                    for row in rows:
                        txt=bytes.fromhex(row).decode('utf-8')
                        assert txt.count('<code>'+code+'</code>')==1,txt
                        assert ('سهمیه بازگردانده شد' in txt)==restored,txt
                        if not restored:assert 'تخفیف مصرف‌شده' in txt,txt
                def complete(op,quantity=1):
                    for ordinal in range(quantity):
                        step(mode,op,'applied')
                        step(mode,op,'completed' if ordinal==quantity-1 else 'progressed')
                    return [int(v) for v in sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op} ORDER BY ordinal").splitlines()]
                def age_deliveries(op,delivery_ids):
                    ids=','.join(map(str,delivery_ids))
                    sql(f"UPDATE service_operations SET updated_at=updated_at-INTERVAL 100 DAY,resolved_at=resolved_at-INTERVAL 100 DAY WHERE id={op}; "
                        f"UPDATE payment_delivery_intents SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY,dispatched_at=dispatched_at-INTERVAL 100 DAY,acknowledged_at=acknowledged_at-INTERVAL 100 DAY WHERE id IN ({ids}); "
                        f"UPDATE payment_delivery_attempts SET started_at=started_at-INTERVAL 100 DAY,finished_at=finished_at-INTERVAL 100 DAY WHERE intent_id IN ({ids})")
                def protected_history():
                    return sql('CHECKSUM TABLE service_operations,service_effects,service_mutations,orders_list,wallet_entries,pays,payment_delivery_parts,payment_delivery_attempts,payment_followup_intents')
                def resolve(op,code,refund,retained,restored):
                    plan=php(mode,'resolution_preview',id=op,decision='refunded')
                    assert plan and plan['refund']==refund and plan['retained']==retained,plan
                    r=php(mode,'resolve',id=op,decision='refunded',token=plan['token'])
                    assert r['status']=='refunded' and r['retained']==retained,r
                    assert php(mode,'resolve',id=op,decision='refunded',token=plan['token'])['status']=='stale'
                    assert quota(op)==('restored:1' if restored else 'consumed:0')
                    rid=intent(op,'service_resolution')
                    assert php(mode,'followup',id=rid)=='acknowledged'
                    body(rid,code,restored)
                    return rid
                op,code=funded('before-first')
                f=intent(op,'service_funded')
                for did in complete(op):assert php(mode,'deliver',id=did)=='acknowledged'
                c=intent(op,'service_completed');d=intent(op,'service_delivered')
                assert php(mode,'followup',id=f)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM payment_followup_attempts WHERE intent_id IN ({f},{c})")=='0'
                body(d,code)
                cases.append(mode+'_discount_terminal_report_before_first_send')
                op,code=funded('progress')
                f=intent(op,'service_funded')
                assert php(mode,'followup',id=f)=='acknowledged'
                mid=ack(f);body(f,code)
                deliveries=complete(op);c=intent(op,'service_completed')
                assert php(mode,'followup',id=c,unknown_ack=True)=='pending'
                body(c,code)
                sql(f"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE id={c}")
                assert php(mode,'followup',id=c)=='acknowledged' and ack(c)==mid
                for did in deliveries:assert php(mode,'deliver',id=did)=='acknowledged'
                d=intent(op,'service_delivered')
                assert php(mode,'followup',id=d)=='acknowledged' and ack(d)==mid
                body(c,code);body(d,code)
                cases.append(mode+'_discount_report_funded_completion_delivery_same_message_retry')
                # The synthetic cohort ACK is recorded through the actual
                # ad entry/touch handlers; the real checkout admits attribution.
                sql("INSERT INTO send_list(type,state,title,text,audience_snapshot,audience_frozen_at,confirmed_by,delivery_purpose,tracking_seconds,attribution_seconds) VALUES ('text',3,'Retention ad fixture','Fixture','{}',UTC_TIMESTAMP(6),9001,'marketing',3600,3600)")
                ad=int(sql('SELECT MAX(id) FROM send_list'))
                sql(f"INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid,delivery_state,attempted_at,resolved_at) SELECT {ad},id,userid,'acknowledged',UTC_TIMESTAMP(6),UTC_TIMESTAMP(6) FROM users WHERE userid=1001")
                assert php(mode,'delivery_ad_ack',job=ad,token=('ab' if mode=='strict' else 'cd')*16)
                op,code=funded('bulk',quantity=3)
                assert sql(f"SELECT broadcast_id FROM broadcast_ad_attributions WHERE service_operation_id={op}")==str(ad)
                f=intent(op,'service_funded')
                delivery_ids=complete(op,3)
                # A recovered UNKNOWN remains original even after a later ACK.
                assert php(mode,'deliver',id=delivery_ids[0])=='acknowledged'
                assert php(mode,'deliver',id=delivery_ids[1],responses={2:None})=='unknown'
                token=php(mode,'preview_delivery',id=delivery_ids[1],part=2,actor=9001)
                assert php(mode,'deliver',id=delivery_ids[1],part=2,actor=9001,confirmation=token)=='acknowledged'
                assert php(mode,'deliver',id=delivery_ids[2])=='acknowledged'
                d=intent(op,'service_delivered')
                assert php(mode,'followup',id=f)=='acknowledged'
                body(d,code);assert quota(op)=='consumed:0'
                cases.append(mode+'_discount_bulk_terminal_report')
                # Use actual original delivery packets and report validators.
                # Age only this fixture's completed operation and delivery;
                # preserve original funding, Native, attempt and part facts.
                age_deliveries(op,delivery_ids)
                before=finance();n=len(requests)
                protected=protected_history()
                originals={did:delivery_packet(did) for did in delivery_ids}
                history=php(mode,'delivery_historical',id=op);assert history['delivered']
                conversion=php(mode,'delivery_conversion',id=op)
                assert conversion['recorded']==conversion['acknowledged']==3,conversion
                rule=int(sql(f"SELECT discount_id FROM discount_redemptions WHERE service_operation_id={op}"))
                promotion=php(mode,'delivery_promotion_report',rule=rule)
                assert promotion['recorded']==promotion['acknowledged']==3,promotion
                advertising=php(mode,'delivery_ad_report',job=ad)
                assert advertising['conversion']['recorded']==advertising['conversion']['acknowledged']==3,advertising
                ambiguous_deliveries[delivery_ids[1]]=dict(mode=mode,kind='recovered_unknown',packet=originals[delivery_ids[1]])
                # The both-mode suite intentionally keeps prior histories.
                # Reconcile all original aged terminal candidates by identity,
                # including earlier deliberately contradictory revisions.
                cutoff=int(time.time())-90*86400
                fids={int(x) for x in sql(f"SELECT id FROM payment_followup_intents WHERE updated_at<=FROM_UNIXTIME({cutoff}) AND state IN ('acknowledged','superseded') AND sealed_payload NOT LIKE 'achfr1:%' AND sealed_payload NOT LIKE 'achfs1:%' AND sealed_payload NOT LIKE 'achfo1:%'").splitlines()}
                dids={int(x) for x in sql(f"SELECT id FROM payment_delivery_intents WHERE updated_at<=FROM_UNIXTIME({cutoff}) AND state='acknowledged' AND sealed_payload NOT LIKE 'achdr1:%'").splitlines()}
                assert fids==set(ambiguous_followups),(mode,'prior followup identities',fids,ambiguous_followups)
                assert dids==set(ambiguous_deliveries)|set(delivery_ids),(mode,'delivery identities',dids,ambiguous_deliveries)
                def assert_ambiguous():
                    for i,original in ambiguous_followups.items():
                        packet=followup_packet(i)
                        assert packet==original['packet'],(mode,i,original['kind'])
                        fact=php(mode,'historical_followup_fact',id=i,preview=True)
                        assert not fact['eligible'] and fact['reason']==original['reason'],(mode,i,fact)
                    for i,original in ambiguous_deliveries.items():
                        assert delivery_packet(i)==original['packet'],(mode,i)
                        assert sql(f"SELECT COUNT(*) FROM payment_delivery_attempts WHERE intent_id={i} AND result='unknown'")=='1',(mode,i)
                assert_ambiguous()
                expected_blocked=len(ambiguous_followups)+len(ambiguous_deliveries)
                estimate=php(mode,'delivery_retention',preview=True)
                assert int(estimate['preview_eligible'])==2 and int(estimate['preview_blocked'])==int(estimate['preview_excluded'])==expected_blocked,estimate
                retention_metrics.append(dict(mode=mode,kind='cross_mode_retention_reconciliation',
                    blocked_followups=[dict(id=i,origin=v['mode'],reason=v['reason'],case=v['kind']) for i,v in ambiguous_followups.items()],
                    blocked_deliveries=[dict(id=i,origin=v['mode'],case=v['kind']) for i,v in ambiguous_deliveries.items()],
                    eligible_ids=[delivery_ids[0],delivery_ids[2]],blocked_count=expected_blocked))
                assert protected_history()==protected
                r=php(mode,'delivery_retention')
                assert r['done']['state']=='done' and int(r['done']['processed_count'])==2 and int(r['done']['blocked_targets'])==int(r['done']['excluded_count'])==expected_blocked,r
                assert_ambiguous()
                assert int(r['done']['source_index'])==9 and json.loads(r['done']['source_plan'])[2]['ceiling']>=max(delivery_ids),r
                # Plain UTF-8 originals may contain Persian; measure bytes, not characters.
                saved=0;markers={}
                for did in delivery_ids:
                    fields=delivery_packet(did)
                    if did==delivery_ids[1]:
                        assert fields==originals[did]
                    else:
                        assert fields[0].startswith('achdr1:achpa1:') and fields[1:]==originals[did][1:]
                        saved+=len(originals[did][0].encode('utf-8'))-len(fields[0].encode('utf-8'))
                        markers[did]=fields[0]
                    assert php(mode,'deliver',id=did)=='acknowledged'
                assert saved>0 and saved==int(r['done']['payload_bytes'])==int(r['preview']['preview_payload_bytes'])
                retention_metrics.append(dict(mode=mode,kind='bulk_buy',count=len(markers),
                    original_bytes=sum(len(originals[k][0].encode('utf-8')) for k in markers),
                    retained_bytes=sum(len(v.encode('utf-8')) for v in markers.values()),saved_bytes=saved))
                assert php(mode,'delivery_historical',id=op)==history
                assert php(mode,'delivery_conversion',id=op)==conversion
                assert php(mode,'delivery_promotion_report',rule=rule)==promotion
                assert php(mode,'delivery_ad_report',job=ad)==advertising
                assert php(mode,'followup',id=d)=='acknowledged'
                did=delivery_ids[0]
                # A marker cannot be treated as an original packet by SQL,
                # even if somebody rewrites the original checksum.
                sql(f"UPDATE payment_delivery_intents SET sealed_payload='achdr1:bad',updated_at=updated_at WHERE id={did}")
                assert php(mode,'deliver',id=did)=='deferred'
                assert php(mode,'delivery_historical',id=op,expect_error='service_delivery_retained_evidence_conflict')
                assert php(mode,'delivery_conversion',id=op)['recorded']==2
                assert php(mode,'delivery_ad_report',job=ad)['conversion']['recorded']==2
                assert php(mode,'delivery_promotion_report',rule=rule)['recorded']==2
                sql(f"UPDATE payment_delivery_intents SET payload_sha256=SHA2(sealed_payload,256),updated_at=updated_at WHERE id={did}")
                assert php(mode,'delivery_conversion',id=op)['recorded']==2
                sql(f"UPDATE payment_delivery_intents SET sealed_payload=UNHEX('{markers[did].encode('utf-8').hex()}'),payload_sha256='{originals[did][1]}',updated_at=updated_at WHERE id={did}")
                ackid=int(sql(f"SELECT ack_message_id FROM payment_delivery_attempts WHERE intent_id={did} AND part_no=1 AND result='acknowledged'"))
                sql(f"UPDATE payment_delivery_attempts SET ack_message_id={ackid+1} WHERE intent_id={did} AND part_no=1 AND result='acknowledged'")
                assert php(mode,'delivery_historical',id=op,expect_error='service_delivery_retained_evidence_conflict')
                assert php(mode,'deliver',id=did)=='deferred'
                sql(f"UPDATE payment_delivery_attempts SET ack_message_id={ackid} WHERE intent_id={did} AND part_no=1 AND result='acknowledged'")
                assert php(mode,'delivery_historical',id=op)==history
                assert php(mode,'delivery_promotion_report',rule=rule)==promotion
                assert php(mode,'delivery_ad_report',job=ad)==advertising
                assert php(mode,'deliver',id=did)=='acknowledged'
                assert int(php(mode,'delivery_retention')['done']['processed_count'])==0
                assert protected_history()==protected
                assert finance()==before and len(requests)==n
                cases.append(mode+'_terminal_customer_delivery_retention_preserves_conversion_reports_and_unknown_history')
                # End the synthetic attribution window without altering the
                # admitted historical relation used above.
                sql(f"UPDATE broadcast_ad_entries SET touch_until=last_touch_at+1 WHERE broadcast_id={ad}")
                op,code=funded('full-refund')
                f=intent(op,'service_funded')
                assert php(mode,'followup',id=f)=='acknowledged';mid=ack(f);body(f,code)
                rid=resolve(op,code,90,0,True)
                assert ack(rid)==mid
                cases.append(mode+'_discount_full_refund_restores_and_revises_report')
                op,code=funded('zero-refund',percent=100)
                assert sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={op}")=='1'
                f=intent(op,'service_funded')
                rid=resolve(op,code,0,0,True)
                assert sql(f"SELECT COUNT(*) FROM payment_followup_attempts WHERE intent_id={f}")=='0'
                cases.append(mode+'_discount_zero_price_full_no_effect_restoration')
                op,code=funded('partial',quantity=3)
                step(mode,op,'applied');step(mode,op,'progressed')
                faults.append('get_unavailable');step(mode,op,'pending','pg_vendor_unavailable')
                rid=resolve(op,code,180,1,False)
                did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op}"))
                assert php(mode,'deliver',id=did)=='acknowledged'
                age_deliveries(op,[did])
                protected=protected_history();before=finance();n=len(requests)
                conversion=php(mode,'delivery_conversion',id=op)
                assert (conversion['recorded'],conversion['acknowledged'],conversion['paid'],conversion['refunded'],conversion['net'])==(1,1,270,180,90),conversion
                rule=int(sql(f"SELECT discount_id FROM discount_redemptions WHERE service_operation_id={op}"))
                promotion=php(mode,'delivery_promotion_report',rule=rule)
                size=int(sql(f"SELECT OCTET_LENGTH(sealed_payload) FROM payment_delivery_intents WHERE id={did}"))
                r=php(mode,'delivery_retention')
                assert int(r['done']['processed_count'])==1,r
                retained=int(sql(f"SELECT OCTET_LENGTH(sealed_payload) FROM payment_delivery_intents WHERE id={did}"))
                assert size-retained==int(r['done']['payload_bytes'])>0
                retention_metrics.append(dict(mode=mode,kind='partial_buy',count=1,original_bytes=size,retained_bytes=retained,saved_bytes=size-retained))
                assert php(mode,'delivery_conversion',id=op)==conversion
                assert php(mode,'delivery_promotion_report',rule=rule)==promotion
                assert php(mode,'deliver',id=did)=='acknowledged'
                assert php(mode,'followup',id=rid)=='acknowledged'
                assert protected_history()==protected and finance()==before and len(requests)==n
                cases.append(mode+'_discount_partial_refund_keeps_consumption')
                cases.append(mode+'_terminal_partial_buy_delivery_retention_preserves_original_refund')
                # A later legitimate edit must not depend on old delivered
                # credentials; its own immutable mutation/audit is retained.
                order=int(sql(f"SELECT order_id FROM payment_delivery_intents WHERE id={did}"))
                e=edit(mode,'retention-edit',order,'ADD_VOLUME',volume=1);fund(mode,e)
                step(mode,e,'progressed');step(mode,e,'applied');step(mode,e,'completed')
                edit_did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={e}"))
                assert php(mode,'deliver',id=edit_did)=='acknowledged'
                age_deliveries(e,[edit_did])
                protected=protected_history();before=finance();n=len(requests)
                history=php(mode,'delivery_historical',id=e);assert history['delivered']
                size=int(sql(f"SELECT OCTET_LENGTH(sealed_payload) FROM payment_delivery_intents WHERE id={edit_did}"))
                r=php(mode,'delivery_retention')
                retained=int(sql(f"SELECT OCTET_LENGTH(sealed_payload) FROM payment_delivery_intents WHERE id={edit_did}"))
                assert int(r['done']['processed_count'])==1 and size-retained==int(r['done']['payload_bytes'])>0,r
                assert php(mode,'delivery_historical',id=e)==history and php(mode,'deliver',id=edit_did)=='acknowledged'
                assert protected_history()==protected and finance()==before and len(requests)==n
                retention_metrics.append(dict(mode=mode,kind='edit',count=1,original_bytes=size,retained_bytes=retained,saved_bytes=size-retained))
                cases.append(mode+'_terminal_service_edit_delivery_retention_preserves_original_audit')
                op,code=funded('uncertain')
                faults.append('lost_response');step(mode,op,'pending','pg_vendor_unavailable')
                plan=php(mode,'resolution_preview',id=op,decision='refunded')
                assert len(plan['unlinked'])==1,plan
                assert php(mode,'resolve',id=op,decision='refunded',token=plan['token'])['status']=='account_exists'
                name=rows(op)[0].split('\t')[2]
                with lock:del users[name]
                resolve(op,code,90,0,False)
                cases.append(mode+'_discount_uncertain_then_404_keeps_consumption')
                customer=int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_resolution' AND role='service_customer'"))
                assert php(mode,'followup',id=customer)=='acknowledged'
                age_followups(op,[customer])
                audit_followups(mode,op,{customer:'projection'},'service_resolution_customer')
                # Two independent real completed report chains. The second
                # one's ACK is internally consistent but references a wire
                # message other than its original predecessor.
                fixture_report_channel=''
                for broken in (False,True):
                    x,code=funded('historic-wire-'+str(int(broken)))
                    f=intent(x,'service_funded')
                    assert php(mode,'followup',id=f)=='acknowledged'
                    ds=complete(x)
                    c=intent(x,'service_completed')
                    assert php(mode,'followup',id=c)=='acknowledged' and ack(f)==ack(c)
                    for did in ds:assert php(mode,'deliver',id=did)=='acknowledged'
                    d=intent(x,'service_delivered')
                    assert php(mode,'followup',id=d)=='acknowledged' and ack(d)==ack(c)
                    age_followups(x,[f,c,d])
                    if broken:sql(f"UPDATE payment_followup_attempts SET wire_message_id=wire_message_id+1,ack_message_id=ack_message_id+1 WHERE intent_id={c}")
                    audit_followups(mode,x,{f:'projection',c:'ambiguous' if broken else 'projection',d:'ambiguous' if broken else 'projection'},'revision_predecessor_negative' if broken else 'revision_predecessor_positive')
                cases.append(mode+'_historical_revision_original_predecessor_and_ack_binding')
                fixture_report_channel=None


            def agent_referral_cases(mode):
                # Original external receipt funds the actual service and
                # finalization owns the decision; no simulated award writer.
                # A zero-discount agent, including bulk purchases, is excluded.
                sql("UPDATE users SET refered_by=9002,is_agent=1 WHERE userid=1001; "
                    "UPDATE users SET is_agent=0 WHERE userid=9002")
                assert php(mode,'referral_config',value='00075')==75
                assert sql("SELECT value FROM setting WHERE type='INVITE_BANNER_AMOUNT'")=='75'
                before=int(sql("SELECT wallet FROM users WHERE userid=9002"))
                for label,quantity,pinned,demote in (
                    ('current-agent',1,False,False),
                    ('agent-bulk',3,True,True),
                ):
                    sql("UPDATE users SET is_agent=1 WHERE userid=1001")
                    op=issue(mode,label,quantity,policy={'agent_bought':pinned})
                    receipt=invoice(mode,label+'-receipt',op)
                    assert settle(mode,receipt)['funding']=='funded'
                    if demote:
                        sql("UPDATE users SET is_agent=0 WHERE userid=1001")
                    for j in range(quantity):
                        step(mode,op,'applied')
                        step(mode,op,'completed' if j==quantity-1 else 'progressed')
                    assert not award(op)
                    assert php(mode,'referral',id=op)=='not_applicable'
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={op} AND stage='referral_reward'")=='0'
                    assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='purchase_referral' AND source_ref='{op}'")=='0'
                    assert int(sql("SELECT wallet FROM users WHERE userid=9002"))==before
                    assert sql(f"SELECT COUNT(*) FROM orders_list o JOIN service_effects e ON e.order_id=o.id WHERE e.source_kind='service_operation' AND e.source_ref='{op}'")==str(quantity)
                    # Demotion after completion must not backfill a reward.
                    sql("UPDATE users SET is_agent=0 WHERE userid=1001")
                    assert php(mode,'referral',id=op)=='not_applicable'
                    cases.append(mode+'_referral_excludes_'+label.replace('-','_'))
                # Ineligibility belongs to the buyer, not the inviter.
                sql("UPDATE users SET is_agent=1 WHERE userid=9002")
                op=issue(mode,'customer-agent-inviter',policy={'agent_bought':False})
                receipt=invoice(mode,'customer-agent-inviter-receipt',op)
                assert settle(mode,receipt)['funding']=='funded'
                step(mode,op,'applied');step(mode,op,'completed')
                assert award(op)==f'{receipt[0]}:75:NOT_ATTEMPTED'
                assert php(mode,'referral',id=op)=='confirmed'
                assert php(mode,'referral',id=op)=='confirmed'
                assert int(sql("SELECT wallet FROM users WHERE userid=9002"))==before+75
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='purchase_referral' AND source_ref='{op}'")=='1'
                cases.append(mode+'_referral_customer_purchase_agent_inviter_eligible')
                cases.append(mode+'_referral_actual_setting_route_purchase_completion')
                # Reuse the actual receipt-funded BUY engine; no fabricated
                # actor for the automatic reward, but retain the real funding actor.
                prior_role=sql("SELECT value FROM setting WHERE type='ADMIN_ROLE_9002'")
                prior_admin=sql("SELECT isAdmin FROM users WHERE userid=9002")
                sql("UPDATE users SET isAdmin=1 WHERE userid=9002; DELETE FROM setting WHERE type IN ('ADMIN_ROLE_9002','ADMIN_NOTIFY_9002'); INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','operator'),('ADMIN_NOTIFY_9002','off')")
                op=issue(mode,'manual-referral-actor')
                h=mode+'-manual-referral-actor'
                sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('{h}',1001,'BUY_SUB',100,UNIX_TIMESTAMP(),'pending')")
                pid=int(sql(f"SELECT id FROM pays WHERE hash_id='{h}'"))
                assert php(mode,'manual_receipt',pay=pid,id=op,actor=9002)['funding']=='funded'
                step(mode,op,'applied');step(mode,op,'completed')
                assert php(mode,'referral',id=op)=='confirmed'
                target_rows=sql(f"SELECT role,recipient,id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='referral_reward' ORDER BY role").splitlines()
                assert [v.split('\t')[:2] for v in target_rows]==[['referral_inviter','9002'],['report_actor','9002'],['service_admin','9001'],['service_channel','@fixture_report']],target_rows
                rid=int(target_rows[1].split('\t')[2])
                assert php(mode,'followup',id=rid)=='acknowledged'
                wire=assert_referral_report(op,rid)
                assert catalog_message('operational_reports.actor',actor=9002) in wire,wire
                assert php(mode,'referral',id=op)=='confirmed'
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='purchase_referral' AND source_ref='{op}'")=='1'
                sql(f"UPDATE users SET isAdmin={prior_admin} WHERE userid=9002; DELETE FROM setting WHERE type IN ('ADMIN_ROLE_9002','ADMIN_NOTIFY_9002')")
                if prior_role: sql(f"INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','{prior_role}')")
                cases.append(mode+'_referral_actual_funding_actor_common_audience')
                sql("UPDATE users SET refered_by=0,is_agent=0 WHERE userid=1001; "
                    "UPDATE users SET is_agent=0 WHERE userid=9002; "
                    "DELETE FROM setting WHERE type='INVITE_BANNER_AMOUNT'")
            def resolution_cases(mode):
                def review(cb,actor=9001,**kw):
                    return php(mode,'telegram_review',actor=actor,callback=cb,**kw)
                def confirmation(r,prefix):
                    assert len(r['review'])==1 and r['review'][0]['mode']=='HTML',r
                    return next(b['callback_data'] for row in r['review'][0]['keys']['inline_keyboard']
                                for b in row if b['callback_data'].startswith(prefix))
                # Resolution on the actual current-schema execution and UI paths.
                def resolve_op(op,decision='refunded',actor=9001):
                    plan=php(mode,'resolution_preview',id=op,decision=decision,actor=actor)
                    assert plan,plan
                    return php(mode,'resolve',id=op,decision=decision,actor=actor,token=plan['token'])
                # Full cancellation before any remote dispatch; no old name,
                # invoice, or claim can consume the original debit again.
                op=issue(mode,'resolution-full');fund(mode,op)
                assert not php(mode,'service_attention',id=op)
                sql(f"UPDATE service_operations SET next_attempt_at=NOW(6)-INTERVAL 3 MINUTE WHERE id={op}")
                assert php(mode,'service_attention',id=op)
                cases.append(mode+'_stalled_funded_worker_visible_without_failure_code')

                cap=int(sql('SELECT ucount FROM server_info WHERE id=2'))
                bal=int(sql('SELECT wallet FROM users WHERE userid=1001'))
                before=len(requests)
                plan=php(mode,'resolution_preview',id=op,decision='refunded')
                assert plan['refund']==100 and plan['cancel_count']==1 and not plan['can_close'],plan
                assert php(mode,'resolve',id=op,decision='refunded',actor=1001,token=plan['token'])['status']=='denied'
                assert php(mode,'resolve',id=op,decision='refunded',token='0'*20)['status']=='stale'
                r=php(mode,'resolve',id=op,decision='refunded',token=plan['token'])
                assert r==dict(status='refunded',refund=100,retained=0,cancelled=1),r
                assert php(mode,'resolve',id=op,decision='refunded',token=plan['token'])['status']=='stale'
                assert php(mode,'fund',id=op)=='request_invalidated'
                assert int(sql('SELECT ucount FROM server_info WHERE id=2'))==cap+1
                assert int(sql('SELECT wallet FROM users WHERE userid=1001'))==bal+100
                assert len(requests)==before
                step(mode,op,'cancelled')
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_refund' AND source_ref='{op}' AND delta_toman=100")=='1'
                for rid in sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_resolution'").splitlines():
                    assert php(mode,'followup',id=int(rid))=='acknowledged'
                cases.append(mode+'_resolution_full_refund_once_and_reports')

                # An operator may deliberately delete a logical server.
                # The missing inventory must not prevent an original refund.
                sid=31 if mode=='strict' else 32
                sql(f"""INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled)
                    SELECT {sid},panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled FROM server_config WHERE id=2;
                    INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES ({sid},'Fixture removed','10','removed','',1,1);
                    INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
                    VALUES ({sid},1,{sid},'Fixture removed',2592000,2147483648,100,'description',1,'fixture','[1,2]');""")
                op=issue(mode,'resolution-removed-server',server=sid,plan=sid);fund(mode,op)
                sql(f"START TRANSACTION; DELETE FROM server_config WHERE id={sid}; DELETE FROM server_info WHERE id={sid}; COMMIT")
                before=finance();bal=int(sql('SELECT wallet FROM users WHERE userid=1001'));wire=len(requests)
                assert resolve_op(op)==dict(status='refunded',refund=100,retained=0,cancelled=1)
                assert int(sql('SELECT wallet FROM users WHERE userid=1001'))==bal+100
                assert finance()[2]==before[2] and len(requests)==wire
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_refund' AND source_ref='{op}' AND delta_toman=100")=='1'
                cases.append(mode+'_resolution_refund_after_logical_server_delete')

                # A failed second ordinal does not strand or refund the first.
                op=issue(mode,'resolution-partial',3);fund(mode,op)
                step(mode,op,'applied');step(mode,op,'progressed')
                faults.append('get_unavailable');step(mode,op,'pending','pg_vendor_unavailable')
                assert php(mode,'service_attention',id=op)
                plan=php(mode,'resolution_preview',id=op,decision='refunded')
                assert plan['retained']==1 and plan['cancel_count']==2 and plan['refund']==66 and len(plan['unlinked'])==1,plan
                n=posts();cap=int(sql('SELECT ucount FROM server_info WHERE id=2'))
                bal=int(sql('SELECT wallet FROM users WHERE userid=1001'))
                assert not review(f'attentionServiceRefundC_{op}',actor=1001)['review']
                confirm=confirmation(review(f'attentionServiceRefundC_{op}'),'attentionServiceRefundS_')
                # UI's confirmation goes through the same atomic resolver.
                review(confirm)
                review(confirm)
                assert sql(f"SELECT CONCAT(stage,':',resolution_kind,':',cancelled_count) FROM service_operations WHERE id={op}")=='completed:refunded:2'
                assert sql(f"SELECT IFNULL(successful_at_us,'NULL') FROM service_operations WHERE id={op}")=='NULL'
                rejected=subprocess.run(client,input=f"UPDATE service_operations SET successful_at_us=1 WHERE id={op}",text=True,encoding="utf-8",env=env,capture_output=True,timeout=15)
                assert rejected.returncode!=0 and 'ck_service_success_at' in rejected.stderr,rejected
                assert sql(f"SELECT IFNULL(successful_at_us,'NULL') FROM service_operations WHERE id={op}")=='NULL'
                assert int(sql('SELECT ucount FROM server_info WHERE id=2'))==cap+2
                assert int(sql('SELECT wallet FROM users WHERE userid=1001'))==bal+66
                assert posts()==n
                assert sql(f"SELECT COUNT(*) FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}' AND state='cancelled'")=='1'
                assert sql(f"SELECT COUNT(*) FROM orders_list o JOIN service_effects e ON o.id=e.order_id WHERE e.source_kind='service_operation' AND e.source_ref='{op}' AND o.amount=34")=='1'
                retained_order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}' AND state='local_recorded'"))
                assert php(mode,'commercial_plan',order=retained_order)==dict(origin=True,choose=True,paid=True)
                did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op}"))
                assert php(mode,'deliver',id=did)=='acknowledged'
                step(mode,op,'completed')
                assert posts()==n
                report_id=int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_resolution' AND role='service_admin'"))
                assert php(mode,'followup',id=report_id)=='acknowledged'
                wire=sql(f"SELECT text FROM fixture_followup WHERE intent_id={report_id}")
                assert 'تعیین تکلیف شد' in wire and 'نیازمند بررسی است' not in wire,wire
                stored=bytes.fromhex(sql(f'SELECT HEX(text) FROM fixture_followup WHERE intent_id={report_id}')).decode('utf-8')
                assert 'تعیین تکلیف شد' in stored and 'نیازمند بررسی است' not in stored,stored
                assert rows(op)[0].split('\t')[2] in wire,wire
                cases.append(mode+'_resolution_partial_buy_exact_allocation_and_delivery')

                # Verified remote existence cannot be silently refunded.
                op=issue(mode,'resolution-created');fund(mode,op)
                faults.append('lost_response');step(mode,op,'pending','pg_vendor_unavailable')
                plan=php(mode,'resolution_preview',id=op,decision='refunded')
                f=finance()
                assert php(mode,'resolve',id=op,decision='refunded',token=plan['token'])['status']=='account_exists'
                assert finance()==f
                n=posts()
                assert php(mode,'step',id=op,force=True)['status']=='applied'
                step(mode,op,'completed')
                assert posts()==n
                cases.append(mode+'_resolution_existing_native_blocks_refund_and_immediate_retry')
                oid=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'"))

                # No dependency on a previous operation's entitlement. While
                # an operation is open, only its own field is a replay fence.
                native(oid)['data_limit']+=7
                e=edit(mode,'resolution-unrelated-edit',oid,'ADD_VOLUME',volume=1);fund(mode,e)
                step(mode,e,'progressed')
                before_quota=native(oid)['data_limit'];native(oid)['expire']=1800000000
                new_expiry=native(oid)['expire']
                step(mode,e,'applied');step(mode,e,'completed')
                assert native(oid)['data_limit']==before_quota+1073741824 and native(oid)['expire']==new_expiry
                cases.append(mode+'_resolution_independent_native_state_and_unrelated_field')

                # Explicit external closure releases the physical marker,
                # does not manufacture a provider result or financial credit.
                e=edit(mode,'resolution-close',oid,'ADD_VOLUME',volume=1);fund(mode,e)
                step(mode,e,'progressed');faults.append('modify_unavailable')
                step(mode,e,'pending','pg_vendor_unavailable')
                native(oid)['data_limit']+=19;retry(e)
                step(mode,e,'pending','pg_service_edit_entitlement_conflict')
                before=finance();n=len(writes())
                assert resolve_op(e,'closed')['status']=='closed'
                assert finance()==before and len(writes())==n
                step(mode,e,'cancelled')
                assert sql(f"SELECT CONCAT(stage,':',resolution_kind) FROM service_operations WHERE id={e}")=='cancelled:closed'
                effect=int(sql(f'SELECT provider_effect_id FROM orders_list WHERE id={oid}'))
                assert sql(f"SELECT provider_state FROM service_effects WHERE id={effect}")=='linked'
                e=edit(mode,'resolution-new-edit',oid,'ADD_TIME',days=2);fund(mode,e)
                step(mode,e,'progressed');step(mode,e,'applied');step(mode,e,'completed')
                cases.append(mode+'_resolution_close_releases_account_and_next_operation')

                # Unperformed edit may be refunded, but a readback proving
                # the requested target was applied blocks a refund.
                e=edit(mode,'resolution-edit-refund',oid,'ADD_VOLUME',volume=1);fund(mode,e)
                step(mode,e,'progressed')
                native(oid)['data_limit']+=1073741824
                quota=native(oid)['data_limit'];n=len(writes())
                bal=int(sql('SELECT wallet FROM users WHERE userid=1001'))
                assert resolve_op(e)['status']=='refunded'
                assert int(sql('SELECT wallet FROM users WHERE userid=1001'))==bal+100
                assert native(oid)['data_limit']==quota and len(writes())==n
                e=edit(mode,'resolution-edit-applied',oid,'ADD_VOLUME',volume=1);fund(mode,e)
                step(mode,e,'progressed');faults.append('modify_lost')
                step(mode,e,'pending','pg_vendor_unavailable')
                f=finance()
                assert resolve_op(e)['status']=='service_applied'
                assert finance()==f
                assert resolve_op(e,'closed')['status']=='closed'
                cases.append(mode+'_resolution_edit_refund_and_known_applied_fence')

                # A scheduled renewal has no pays row, yet appears in the
                # same admin inbox and can be explicitly finalized.
                sql(f"UPDATE orders_list SET notif=1,autoRenew='on',auto_renew_since_us=1700000000000000,auto_renew_start_known=1 WHERE id={oid}")
                native(oid)['used_traffic']=native(oid)['data_limit']
                r=php(mode,'auto',order=oid);assert r['status']=='funded',r
                aid=r['id'];faults.append('reset_unavailable')
                step(mode,aid,'pending','pg_vendor_unavailable')
                native(oid)['data_limit']+=11;retry(aid)
                step(mode,aid,'pending','pg_service_reset_baseline_conflict')
                assert php(mode,'service_attention',id=aid)
                assert sql(f'SELECT COUNT(*) FROM pays WHERE checkout_operation_id={aid}')=='0'
                card=review(f'attentionService_{aid}')
                confirm=confirmation(card,'attentionServiceCloseC_')
                assert confirm==f'attentionServiceCloseC_{aid}'
                r=resolve_op(aid);assert r['status']=='refunded',r
                assert sql(f'SELECT autoRenew,auto_renew_since_us,auto_renew_start_known FROM orders_list WHERE id={oid}')=='off\tNULL\t0'
                assert php(mode,'auto',order=oid)['status']=='ineligible'
                sql(f"UPDATE orders_list SET autoRenew='on' WHERE id={oid}")
                r=php(mode,'auto',order=oid);assert r['status']=='funded',r
                assert r['id']!=aid
                assert resolve_op(r['id'],'closed')['status']=='closed'
                cases.append(mode+'_resolution_auto_renewal_service_only_and_reenable')

            def rotate(mode,key):
                sql("UPDATE users SET step='pg:key:2:2' WHERE userid=9001")
                before=sum(x[0]=='PLAN_PUT' for x in requests)
                assert php(mode,'rotate_key',key=key) is True
                assert sql("SELECT DISTINCT password FROM server_config WHERE provider_connection_id=2")==key
                assert sql("SELECT step FROM users WHERE userid=9001")=='none'
                assert sum(x[0]=='PLAN_PUT' for x in requests)==before
            def plan_recovery_cases(mode):
                # A real plan attempt commits its journal before Native
                # readback. Its unresolved journal is not a new sale target.
                buy=issue(mode,'pending-plan');fund(mode,buy);step(mode,buy,'applied');step(mode,buy,'completed')
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                unpaid=edit(mode,'pending-plan-edit',order,'ADD_TIME',days=1)
                unrelated_buy=issue(mode,'unrelated-plan-draft');fund(mode,unrelated_buy)
                step(mode,unrelated_buy,'applied');step(mode,unrelated_buy,'completed')
                unrelated_order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{unrelated_buy}'"))
                # Hold the real account lease until the selector has
                # passed its unlocked check. Commit the configuration change
                # before admission acquires the lease and begins its transaction.
                # Observe the exact GET_LOCK wait; no production test hook.
                protected_tables=('CHECKSUM TABLE orders_list,pays,payment_attempts,service_operations,'
                    'service_effects,service_mutations,service_plan_changes,wallet_entries,payment_followup_intents')
                before=sql(protected_tables);f=finance();n=len(requests)
                native_before=json.dumps(native(order),sort_keys=True)
                lease=php(mode,'plan_lease_name',order=order)
                assert re.fullmatch(r'achbot-[a-f0-9]{56}',lease),lease
                holder_code=('mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);'
                    '$db=new mysqli("localhost","root","",$argv[2],0,$argv[1]);'
                    '$column=match($argv[3]){"price"=>"price","duration_seconds"=>"duration_seconds"};'
                    '$s=$db->prepare("SELECT GET_LOCK(?,0)");$s->bind_param("s",$argv[4]);$s->execute();'
                    'if ((int)$s->get_result()->fetch_row()[0]!==1) exit(3);$s->close();'
                    'echo "LOCKED\n";flush();'
                    'if (trim(fgets(STDIN))==="commit") {'
                    '$db->query("UPDATE server_plans SET ".$column."=0 WHERE id=10");'
                    'if ($db->affected_rows!==1) exit(4);}'
                    '$db->close();')
                for actor in (1001,9001):
                    for column in ('price','duration_seconds'):
                        original=int(sql(f'SELECT {column} FROM server_plans WHERE id=10'))
                        assert original>0
                        holder=subprocess.Popen(['php','-n','-d','extension=mysqlnd','-d','extension=mysqli',
                            '-r',holder_code,str(work/'mysql.sock'),DB,column,lease],
                            env=env,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                        try:
                            assert holder.stdout.readline().strip()=='LOCKED'
                            with ThreadPoolExecutor(max_workers=1) as pool:
                                worker=pool.submit(php,mode,'plan_paid',order=order,plan=10,actor=actor)
                                waiting=False
                                try:
                                    deadline=time.monotonic()+2.5
                                    while not worker.done() and time.monotonic()<deadline:
                                        observed=sql("SELECT CONCAT_WS(' | ',COMMAND,STATE,INFO) FROM information_schema.PROCESSLIST "
                                            "WHERE DB=DATABASE() AND ID<>CONNECTION_ID() AND INFO LIKE 'SELECT GET_LOCK(%'")
                                        waiting=bool(observed) and (lease in observed or 'GET_LOCK(?,3)' in observed)
                                        if waiting: break
                                        time.sleep(.01)
                                    assert waiting and not worker.done(),('paid selector did not reach account lease',actor,column,
                                        worker.result() if worker.done() else observed)
                                finally:
                                    _,err=holder.communicate('commit\n' if waiting else 'rollback\n',timeout=10)
                                    assert holder.returncode==0 and not err,err
                                result=worker.result()
                            assert result['alerts']==[[catalog_message('renewal.extensions.plan_selection_review'),True]] and result['edits']==[],(actor,column,result)
                            assert sql(f'SELECT {column} FROM server_plans WHERE id=10')=='0'
                            assert sql(protected_tables)==before and finance()==f and len(requests)==n,(actor,column,'unexpected effect')
                            assert json.dumps(native(order),sort_keys=True)==native_before
                            assert sql(f"SELECT stage FROM service_operations WHERE id={unpaid}")=='awaiting_funds'
                        finally:
                            if holder.poll() is None: holder.communicate('rollback\n',timeout=10)
                            sql(f'UPDATE server_plans SET {column}={original} WHERE id=10')
                # A read outage before any PUT must not create a permanent
                # hold, consume money or invalidate an otherwise valid quote.
                f=finance();n=sum(x[0]=='PLAN_PUT' for x in requests)
                faults.append('get_unavailable')
                r=php(mode,'plan',order=order,plan=8);assert not r['success'],r
                assert sql(f"SELECT state FROM service_plan_changes WHERE source_order_id={order} ORDER BY id DESC LIMIT 1")=='cancelled'
                assert finance()==f and sum(x[0]=='PLAN_PUT' for x in requests)==n
                # Simulate process loss after the original prepared commit.
                # No lease is held; the next original funding safely retires it.
                sql(f"INSERT INTO service_plan_changes(lock_key,source_order_id,plan_id,server_id,provider,state,intent_json) SELECT lock_key,source_order_id,plan_id,server_id,provider,'prepared',intent_json FROM service_plan_changes WHERE source_order_id={order} ORDER BY id DESC LIMIT 1")
                assert php(mode,'fund',id=unpaid)=='funded'
                assert sql(f"SELECT state FROM service_plan_changes WHERE source_order_id={order} ORDER BY id DESC LIMIT 1")=='cancelled'
                for stage in ('progressed','applied','completed'):step(mode,unpaid,stage)
                assert php(mode,'plan',order=order,plan=8)['success']
                cases.append(mode+'_plan_prewrite_outage_and_abandoned_preparation_recover_without_manual_hold')
                # Real never-dispatched cancelled preparations, not invented
                # terminal rows. Keep the entire committed journal and replay
                # authority untouched; age only the original cancelled rows.
                cancelled=list(map(int,sql(f"SELECT id FROM service_plan_changes WHERE source_order_id={order} AND state='cancelled' ORDER BY id").splitlines()))
                assert len(cancelled)==2,cancelled
                ids=','.join(map(str,cancelled))
                sql(f"UPDATE service_plan_changes SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY WHERE id IN ({ids})")
                original={i:sql(f"SELECT intent_json FROM service_plan_changes WHERE id={i}") for i in cancelled}
                protected=sql(f"SELECT * FROM service_plan_changes WHERE state<>'cancelled' ORDER BY id")
                before=finance();n=len(requests)
                tables=sql('CHECKSUM TABLE service_effects,service_operations,service_mutations,orders_list,wallet_entries,pays,payment_followup_intents')
                preview=php(mode,'delivery_retention',category='service',preview=True)
                assert int(preview['preview_eligible'])==2 and int(preview['preview_blocked'])==0,preview
                assert all(sql(f"SELECT intent_json FROM service_plan_changes WHERE id={i}")==body for i,body in original.items())
                r=php(mode,'delivery_retention',category='service')
                assert int(r['done']['processed_count'])==2 and int(r['done']['payload_bytes'])==int(preview['preview_payload_bytes'])>0,r
                saved=0;retained=0;total=0
                for i in cancelled:
                    payload=sql(f"SELECT intent_json FROM service_plan_changes WHERE id={i}")
                    compact=json.loads(payload)
                    total+=len(original[i].encode());retained+=len(payload.encode())
                    assert compact['version']==2 and compact['retention']=='cancelled_preparation'
                    assert compact['original_sha256']==hashlib.sha256(original[i].encode()).hexdigest()
                    assert compact['native_target']==json.loads(original[i])['native_target'] and 'old_rows' not in compact
                    assert not php(mode,'plan_recover',order=order,journal=i)['success']
                saved=total-retained
                assert saved==int(r['done']['payload_bytes'])
                retention_metrics.append(dict(mode=mode,kind='cancelled_plan',count=len(cancelled),
                    original_bytes=total,retained_bytes=retained,saved_bytes=saved))
                # A corrupted state cannot turn compact history back into a
                # dispatchable v1 intent. Restore synthetic corruption.
                i=cancelled[0]
                sql(f"UPDATE service_plan_changes SET state='dispatching',updated_at=updated_at WHERE id={i}")
                assert not php(mode,'plan_recover',order=order,journal=i)['success']
                sql(f"UPDATE service_plan_changes SET state='cancelled',updated_at=updated_at WHERE id={i}")
                assert int(php(mode,'delivery_retention',category='service')['done']['processed_count'])==0
                assert sql(f"SELECT * FROM service_plan_changes WHERE state<>'cancelled' ORDER BY id")==protected
                assert sql('CHECKSUM TABLE service_effects,service_operations,service_mutations,orders_list,wallet_entries,pays,payment_followup_intents')==tables
                assert finance()==before and len(requests)==n
                cases.append(mode+'_cancelled_plan_retention_preserves_original_identity_and_committed_evidence')
                # Actual group-changing PUT with lost ACK must retain a
                # durable hold. Exceed the former lifetime replay ceiling.
                unpaid=edit(mode,'actual-plan-pending-edit',order,'ADD_TIME',days=1)
                keys=['fixture-history:'+str(i) for i in range(4096)]
                snapshot=json.dumps({'version':1,'key':keys[-1],'consumed_keys':keys},separators=(',',':'))
                sql(f"UPDATE service_effects e JOIN orders_list o ON o.provider_effect_id=e.id SET e.provider_mutation_key='{keys[-1]}',e.provider_mutation_snapshot='{snapshot}' WHERE o.id={order}")
                f=finance();n=sum(x[0]=='PLAN_PUT' for x in requests)
                faults.append('plan_put_lost')
                r=php(mode,'plan_paid',order=order,plan=10,actor=9001)
                assert r['alerts']==[[catalog_message('renewal.extensions.plan_selection_review'),True]] and r['edits']==[],r
                assert sum(x[0]=='PLAN_PUT' for x in requests)==n+1
                assert sql(f"SELECT COUNT(*) FROM service_plan_changes WHERE source_order_id={order} AND state='dispatching'")=='1'
                assert php(mode,'fund',id=unpaid)=='request_invalidated' and finance()==f
                cases.append(mode+'_unresolved_plan_intent_blocks_new_debit')
                cases.append(mode+'_native_mutation_replay_history_has_no_lifetime_count_ceiling')
                rejected_hash=mode+'-blocked-plan-draft'
                assert php(mode,'checkout_insert',hash=rejected_hash,type='RENEW_ACCOUNT',price=100,order=order)==0
                assert sql(f"SELECT COUNT(*) FROM pays WHERE hash_id='{rejected_hash}'")=='0'
                # Lock the other account's actual unresolved journal using a
                # separate connection. The old global FOR UPDATE scan could
                # not create this unrelated draft within its short deadline.
                journal=int(sql(f"SELECT id FROM service_plan_changes WHERE source_order_id={order} AND state='dispatching'"))
                hold_php=('mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);'
                    '$db=new mysqli("localhost","root","",$argv[2],0,$argv[1]);'
                    '$db->begin_transaction();'
                    '$r=$db->query("SELECT id FROM service_plan_changes WHERE id=".(int)$argv[3]." FOR UPDATE");'
                    'if ($r->num_rows!==1) exit(3);echo "LOCKED\\n";flush();fgets(STDIN);$db->rollback();')
                holder=subprocess.Popen(['php','-n','-d','extension=mysqlnd','-d','extension=mysqli','-r',hold_php,
                    str(work/'mysql.sock'),DB,str(journal)],env=env,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                try:
                    assert holder.stdout.readline().strip()=='LOCKED'
                    accepted=php(mode,'checkout_insert',hash=mode+'-unrelated-plan-draft',type='RENEW_ACCOUNT',
                        price=100,order=unrelated_order,short_lock_timeout=True)
                    assert accepted>0 and finance()==f
                finally:
                    _,err=holder.communicate('release\n',timeout=10)
                    assert holder.returncode==0 and not err,err
                cases.append(mode+'_current_draft_scoped_to_own_plan_journal')
                # Credentials can rotate while a verified plan result is
                # awaiting local completion. Recover the exact account using
                # fresh credentials; never require the retired secret.
                rotate(mode,'fixture-rotated')
                # Commercial admission has already happened. Recovery uses
                # the sealed Native identity, not today's catalogue price.
                original=int(sql('SELECT price FROM server_plans WHERE id=10'))
                sql('UPDATE server_plans SET price=0 WHERE id=10')
                try:
                    r=php(mode,'plan_recover',order=order,journal=journal)
                    assert r['success'],r
                    assert sum(x[0]=='PLAN_PUT' for x in requests)==n+1 and finance()==f
                finally:sql(f'UPDATE server_plans SET price={original} WHERE id=10')
                assert sql(f"SELECT fileid FROM orders_list WHERE id={order}")=='10'
                assert sql(f"SELECT state FROM service_plan_changes WHERE id={journal}")=='committed'
                rotate(mode,'fixture')
                cases.append(mode+'_plan_lost_ack_recovers_with_current_rotated_credential')


                # A corrective preflight that never dispatches must not consume
                # the authorized one-shot write, including after restart.
                faults.append('plan_put_unavailable')
                r=php(mode,'plan',order=order,plan=7);assert not r['success'],r
                original=int(sql(f"SELECT id FROM service_plan_changes WHERE source_order_id={order} AND provider='pasarguard' AND state='dispatching'"))
                n=sum(x[0]=='PLAN_PUT' for x in requests);before=finance()
                faults.append('correction_prewrite_get_unavailable')
                r=php(mode,'plan_correct',order=order,journal=original);assert not r['success'],r
                assert sum(x[0]=='PLAN_PUT' for x in requests)==n and finance()==before
                assert sql(f"SELECT state FROM service_plan_changes WHERE source_order_id={order} AND provider='pasarguard_correction' ORDER BY id DESC LIMIT 1")=='cancelled'
                r=php(mode,'plan_correct',order=order,journal=original);assert r['success'],r
                assert sum(x[0]=='PLAN_PUT' for x in requests)==n+1 and finance()==before
                assert sql(f"SELECT fileid FROM orders_list WHERE id={order}")=='7'
                assert sql(f"SELECT state FROM service_plan_changes WHERE id={original}")=='committed'
                assert sql(f"SELECT state FROM service_plan_changes WHERE source_order_id={order} AND provider='pasarguard_correction' ORDER BY id DESC LIMIT 1")=='committed'
                cases.append(mode+'_plan_correction_prewrite_outage_does_not_consume_dispatch')

                # The same actual paid route accepts valid unlimited plans
                # for both contexts; direct staff access-plan management
                # retains its broader independent authority.
                current=native(order);entitlement=(current['data_limit'],current['expire'])
                f=finance()
                original=int(sql('SELECT volume_bytes FROM server_plans WHERE id=8'))
                sql('UPDATE server_plans SET volume_bytes=0 WHERE id=8')
                try:
                    for actor in (1001,9001):
                        for plan in (8,7):
                            r=php(mode,'plan_paid',order=order,plan=plan,actor=actor)
                            assert r['alerts']==[] and r['edits']==[dict(message=81,body=catalog_message('renewal.extensions.message.3067ddba76'))],r
                            assert sql(f'SELECT fileid FROM orders_list WHERE id={order}')==str(plan)
                            assert (native(order)['data_limit'],native(order)['expire'])==entitlement and finance()==f
                finally:sql(f'UPDATE server_plans SET volume_bytes={original} WHERE id=8')
                original=int(sql('SELECT price FROM server_plans WHERE id=10'))
                sql('UPDATE server_plans SET price=0 WHERE id=10')
                try:
                    r=php(mode,'plan',order=order,plan=10,actor=9001,admin_intent=True)
                    assert r['success'],r
                    assert sql(f'SELECT fileid FROM orders_list WHERE id={order}')=='10'
                    assert (native(order)['data_limit'],native(order)['expire'])==entitlement and finance()==f
                    assert php(mode,'plan',order=order,plan=7,actor=9001,admin_intent=True)['success']
                finally:sql(f'UPDATE server_plans SET price={original} WHERE id=10')
                assert sql(f'SELECT fileid FROM orders_list WHERE id={order}')=='7'
                assert (native(order)['data_limit'],native(order)['expire'])==entitlement and finance()==f
                cases.append(mode+'_paid_selector_locked_eligibility_both_roles_and_independent_admin_authority')

            if 'subject-evidence' in active:
                sql("UPDATE users SET wallet=50000 WHERE userid=1001; UPDATE server_info SET ucount=100 WHERE id=2")
                sql("UPDATE setting SET value=JSON_SET(value,'$.walletState','on','$.cartToCartState','on','$.zarinpal','on') WHERE type='BOT_STATES'; UPDATE setting SET value=JSON_SET(value,'$.zarinpal','fixture-merchant') WHERE type='PAYMENT_KEYS'")
                for mode in modes:
                    original_subject_cases(mode)
                    original_subject_receipt_cases(mode)
                    payment_lifecycle_cases(mode)
                    service_payment_choice_cases(mode)
                    subject_history_cases(mode)
                    commercial_condition_cases(mode)
                    verified_subject_cycle_cases(mode)
                    current_benefit_pattern_cases(mode)
                    service_reward_cases(mode)
            if 'core' in active:
                # Old prepaid claims are historical only. Neither the current
                # wallet callback nor a worker may adopt/replay them. Keep the
                # actual debit/capacity evidence for separate manual reconciliation.
                cases.extend(mode+'_current_schema_source_execution_without_migrations' for mode in modes)
                historical={}
                endpoint=hashlib.sha256(base.encode()).hexdigest()
                snapshot=json.dumps(dict(provider='pasarguard',panel_id=2,instance_key='a'*32,
                    endpoint_sha256=endpoint,group_ids=[1,2]),separators=(',',':'))
                for mode in modes:
                    uid={'strict':5101,'off':5102}[mode]
                    ref=mode+'-prepaid-custom'
                    # Persist the original financial projection (1000 less the
                    # already-paid 100) and its opening evidence. No old writer.
                    sql(f"""INSERT INTO users(userid,name,username,wallet,date)
                        VALUES ({uid},'Historical owner','historical-{uid}',900,'0');
                        INSERT INTO wallet_entries(source_kind,source_ref,leg,user_row_id,userid,
                        delta_toman,balance_before,balance_after,actor_userid,created_at)
                        SELECT 'opening',CAST(id AS CHAR),0,id,userid,wallet,0,wallet,0,UTC_TIMESTAMP(6)
                        FROM users WHERE userid={uid};
                        INSERT INTO pays(hash_id,user_id,type,price,request_date,state,server_id,plan_id,day,volume,agent_count,description,provider_snapshot)
                        VALUES ('{ref}',{uid},'BUY_SUB',100,UNIX_TIMESTAMP(),'processing_wallet',2,7,17,5,1,'{ref}','{snapshot}')""")
                    pid=int(sql(f"SELECT id FROM pays WHERE hash_id='{ref}'"))
                    capacity=int(sql('SELECT ucount FROM server_info WHERE id=2'))
                    assert capacity>0
                    sql('UPDATE server_info SET ucount=ucount-1 WHERE id=2')
                    assert int(sql('SELECT ucount FROM server_info WHERE id=2'))==capacity-1
                    digest=hashlib.sha256(json.dumps(['wallet_hold',pid,1,7,2,None,endpoint],separators=(',',':')).encode()).hexdigest()
                    sql(f"""INSERT INTO service_effects(pay_row_id,ordinal,reserved_count,operation_id,effect_kind,
                        target_server_id,target_key,endpoint_sha256,plan_id,remote_username,requested_expire,
                        requested_bytes,request_sha256,state)
                        VALUES ({pid},0,1,MD5('{ref}'),'wallet_hold',2,'pg:{'a'*32}','{endpoint}',7,
                        '#wallet_hold_{pid}',0,0,'{digest}','reserved')""")
                    historical[mode]=(pid,uid)
                before=finance();n=len(requests)
                for mode,(pid,uid) in historical.items():
                    ref=mode+'-prepaid-custom'
                    pay_before=sql(f"SELECT * FROM pays WHERE id={pid}")
                    effect_before=sql(f"SELECT * FROM service_effects WHERE pay_row_id={pid}")
                    assert php(mode,'checkout_wallet',hash=ref,actor=uid,expect_error='checkout_draft_unavailable')
                    assert sql(f"SELECT CONCAT(state,':',checkout_operation_id IS NULL) FROM pays WHERE id={pid}")=='processing_wallet:1'
                    assert sql(f"SELECT state FROM service_effects WHERE pay_row_id={pid}")=='reserved'
                    assert sql(f"SELECT * FROM pays WHERE id={pid}")==pay_before
                    assert sql(f"SELECT * FROM service_effects WHERE pay_row_id={pid}")==effect_before
                    assert finance()==before and len(requests)==n
                    cases.append(mode+'_historical_prepaid_claim_no_adoption_or_new_effect')
            for mode in modes if 'core' in active else ():
                now=int(time.time())
                default={'time_seconds':7200,'volume_bytes':214748365}
                def threshold(state,expiry,remaining,verified=True):
                    return php(mode,'auto_thresholds',bot_state=state,now=now,
                        observation={'verified':verified,'status':'active','expire':expiry,'remaining':remaining})
                for state,expiry,remaining,due in (
                    ({},now+7200,214748365,False),({},now+7199,None,True),
                    ({},None,214748364,True),({},None,None,False),
                    ({'autoRenewHours':'0','autoRenewGiB':'0'},now+1,1,False),
                    ({'autoRenewHours':'0','autoRenewGiB':'0'},now,1,True),
                    ({'autoRenewHours':'0','autoRenewGiB':'0'},None,0,True),
                    ({'autoRenewHours':'۴۸٫۵','autoRenewGiB':'1.5'},now+174599,None,True),
                    ({'autoRenewHours':'48.5','autoRenewGiB':'1.5'},now+174600,1610612736,False),
                    ({'autoRenewGiB':'0.0000000000000000000001'},None,1,False),
                ):
                    fact=threshold(state,expiry,remaining)
                    assert fact['historical']==default and fact['bad_pinned'] is None and fact['lifecycle']['renew']==due,fact
                assert threshold({},now,0,False)['lifecycle']['renew'] is False
                assert threshold({'autoRenewHours':'invalid'},now,0)['policy'] is None
                assert threshold({'autoRenewGiB':'8589934592'},None,0)['policy'] is None
                assert threshold({'autoRenewGiB':None},None,0)['policy'] is None
                a=threshold({},now+7200,214748365)['lifecycle']
                b=threshold({'autoRenewHours':'0','autoRenewGiB':'0'},now+7200,214748365)['lifecycle']
                assert {k:v for k,v in a.items() if k!='renew'}=={k:v for k,v in b.items() if k!='renew'}
                cases.append(mode+'_auto_threshold_exact_bounds_zero_unlimited_and_warning_independence')
                # The original normalized provider observation, not a local
                # plan, proves current finite/unlimited entitlement. Commercial
                # facts must not turn missing or inconsistent evidence into a
                # positive before-end fact or a zero percentage.
                def subject(*,status='active',expiry=now+60,quota=3,used=2,username='subject',percentages=(0,33,34,100)):
                    return php(mode,'subject_facts',now=now,remote={'username':username,'status':status,
                        'expire':expiry,'data_limit':quota,'used_traffic':used},percentages=list(percentages))
                f=subject()
                assert f['facts']=={'ended':False,'time_unlimited':False,'volume_unlimited':False,
                    'remaining_time':60,'remaining_volume':1,'time_ratio':None,'volume_ratio':[1,3]},f
                assert f['volume_comparisons']==[1,1,-1,-1] and not f['lifecycle']['renew'],f
                f=subject(quota=100,used=67,percentages=(32,33,34))
                assert f['volume_comparisons']==[1,0,-1],f
                f=subject(quota=9223372036854775807,used=0,percentages=(99,100))
                assert f['volume_comparisons']==[1,0],f
                f=subject(expiry=now,quota=100,used=0)
                assert f['facts']['ended'] is True and f['facts']['remaining_time']==0 and f['lifecycle']['ended'],f
                f=subject(expiry=now-1)
                assert f['facts']['ended'] is True and f['facts']['remaining_time']==0,f
                f=subject(expiry=None,quota=3,used=4,percentages=(0,1))
                assert f['facts']['ended'] is True and f['facts']['remaining_volume']==0 and f['volume_comparisons']==[0,-1],f
                for unlimited in (None,0):
                    f=subject(expiry=unlimited,quota=unlimited)
                    assert f['facts']=={'ended':False,'time_unlimited':True,'volume_unlimited':True,
                        'remaining_time':None,'remaining_volume':None,'time_ratio':None,'volume_ratio':None},f
                    assert all(v is None for v in f['volume_comparisons']) and not f['lifecycle']['renew'],f
                for bad in (dict(status='disabled'),dict(status='on_hold'),dict(username='other'),
                    dict(quota=-1),dict(used=-1),dict(expiry='invalid')):
                    f=subject(**bad)
                    assert all(v is None for v in f['facts'].values()) and all(v is None for v in f['volume_comparisons']),f
                    assert not f['lifecycle']['renew'],f
                for inconsistent in ('expired','limited'):
                    f=subject(status=inconsistent)
                    assert f['facts']['ended'] is None and not f['lifecycle']['ended'],f
                cases.append(mode+'_subject_entitlement_native_units_unknown_unlimited_and_exact_percent')
                # Isolate each test mode's scheduler from previously deferred
                # conflict fixtures; no terminal evidence is changed.
                sql("UPDATE service_operations SET next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 DAY) WHERE stage IN ('funded','prepared','dispatching','applied')")
                sql("UPDATE payment_delivery_intents SET updated_at=NOW() WHERE service_operation_id IS NOT NULL AND state='pending'")
                original=issue(mode,'rotate-funded-buy',server=3,plan=9);fund(mode,original)
                before=finance()
                rotate(mode,'fixture-rotated')
                rotate(mode,'fixture')
                assert finance()==before
                step(mode,original,'applied');step(mode,original,'completed')
                rebind_order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{original}'"))
                assert php(mode,'delete',order=rebind_order)=='complete'
                cases.append(mode+'_funded_buy_allows_actual_credential_rotation')
                id=issue(mode,'bulk',3);n=len(requests)
                step(mode,id,'awaiting_funds');assert len(requests)==n and not rows(id)
                cases.append(mode+'_unfunded_no_io')
                fund(mode,id);before=finance();n=posts()
                step(mode,id,'applied');assert posts()==n+1 and len(rows(id))==1
                # Verify atomic finalization after the Native success is
                # already committed. A failed delivery insert rolls back the
                # Order and link. Retry is GET-only, never another CREATE.
                sql("CREATE TRIGGER fixture_delivery_fail BEFORE INSERT ON payment_delivery_intents FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture rollback'")
                try:
                    step(mode,id,'pending','provider_storage_unavailable')
                    assert any(d.get('sql_errno')==1644 and d.get('sql_state')=='45000' and d.get('phase')=='apply' for d in last_diagnostics),last_diagnostics
                    assert sql(f"SELECT COUNT(*) FROM service_effects WHERE source_kind='service_operation' AND source_ref='{id}' AND order_id IS NOT NULL")=='0'
                    assert sql(f"SELECT COUNT(*) FROM payment_delivery_intents WHERE service_operation_id={id}")=='0'
                finally:sql('DROP TRIGGER fixture_delivery_fail')
                retry(id)
                step(mode,id,'progressed')
                assert sql(f"SELECT COUNT(*) FROM payment_delivery_intents WHERE service_operation_id={id}")=='1'
                first_delivery=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={id} AND ordinal=1"))
                assert php(mode,'deliver',id=first_delivery)=='not_ready'
                first_order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{id}' AND ordinal=1"))
                reqs=len(requests)
                assert php(mode,'local_delete',order=first_order) is False
                assert php(mode,'plan',order=first_order,plan=8)['reason']=='physical_pending_financial_effect'
                assert finance()==before and len(requests)==reqs
                cases.append(mode+'_unfinished_bulk_ordinal_keeps_ownership')
                faults.append('lost_response')
                step(mode,id,'pending','pg_vendor_unavailable')
                original=rows(id)[1].split('\t')[:5]
                assert posts()==n+2 and len(rows(id))==2
                step(mode,id,'not_due')
                retry(id);step(mode,id,'applied')
                assert rows(id)[1].split('\t')[:5]==original and posts()==n+2
                step(mode,id,'progressed')
                step(mode,id,'applied');assert posts()==n+3 and len(rows(id))==3
                assert len({row.split('\t')[2] for row in rows(id)})==3
                assert finance()==before
                cases.append(mode+'_bulk_lost_response_exact_ordinal')
                # The last ordinal and completed state commit together.
                clock="SELECT TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',UTC_TIMESTAMP(6))"
                assert sql(f"SELECT IFNULL(successful_at_us,'NULL') FROM service_operations WHERE id={id}")=='NULL'
                lower=int(sql(clock))
                php(mode,'step',id=id,lost_ack=True)
                upper=int(sql(clock))
                completed_at=int(sql(f"SELECT successful_at_us FROM service_operations WHERE id={id}"))
                assert lower<=completed_at<=upper
                step(mode,id,'completed')
                assert int(sql(f"SELECT successful_at_us FROM service_operations WHERE id={id}"))==completed_at
                assert posts()==n+3 and finance()==before
                assert sql(f"SELECT COUNT(*),SUM(o.amount),SUM(o.provider_effect_id=e.id) FROM service_effects e JOIN orders_list o ON o.id=e.order_id WHERE e.source_kind='service_operation' AND e.source_ref='{id}'")=='3\t100\t3'
                assert sql(f"SELECT COUNT(*) FROM payment_delivery_intents WHERE service_operation_id={id} AND state='pending'")=='3'
                assert all('\tlocal_recorded\t' in row for row in rows(id))
                reports=sql(f"SELECT id,role FROM payment_followup_intents WHERE service_operation_id={id} AND stage='service_completed' AND pay_row_id IS NULL ORDER BY role").splitlines()
                assert len(reports)==2,reports
                report_id=int(reports[0].split('\t')[0])
                reqs=len(requests)
                assert php(mode,'followup',id=report_id)=='acknowledged'
                assert php(mode,'followup',id=report_id)=='acknowledged'
                wire=sql(f"SELECT text FROM fixture_followup WHERE intent_id={report_id}")
                for row in rows(id):assert row.split('\t')[2] in wire,wire
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={report_id}")=='1'
                assert finance()==before and len(requests)==reqs
                cases.append(mode+'_bulk_completion_single_original_report_before_customer_ack')
                cases.append(mode+'_atomic_order_delivery_and_completion')
                delivery_ids=list(map(int,sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={id} ORDER BY ordinal").splitlines()))
                # Actual common claim + finish journal with Telegram boundary
                # spy; no new money or Native work for acknowledgement loss.
                reqs=len(requests)
                with ThreadPoolExecutor(3) as ex:
                    outcomes=list(ex.map(lambda _:php(mode,'deliver',id=delivery_ids[0]),range(3)))
                assert 'acknowledged' in outcomes and set(outcomes)<={'acknowledged','busy'},outcomes
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={delivery_ids[0]}")=='2'
                wire=sql(f"SELECT user_id,qr,caption,keys_json FROM fixture_telegram WHERE intent_id={delivery_ids[0]} ORDER BY part_no")
                assert wire.startswith('1001\t') and 'fixture_bot' in wire,wire
                assert sql(f"SELECT sealed_payload FROM payment_delivery_intents WHERE id={delivery_ids[0]}").startswith('achpa1:')
                assert php(mode,'deliver',id=delivery_ids[1],responses={2:None})=='unknown'
                assert php(mode,'deliver',id=delivery_ids[1])=='unknown'
                assert sql(f"SELECT GROUP_CONCAT(CONCAT(part_no,':',state) ORDER BY part_no) FROM payment_delivery_parts WHERE intent_id={delivery_ids[1]}")=='1:acknowledged,2:unknown'
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={delivery_ids[1]}")=='2'
                token=php(mode,'preview_delivery',id=delivery_ids[1],part=2,actor=1001)
                assert php(mode,'deliver',id=delivery_ids[1],part=2,actor=1001,confirmation=token)=='denied'
                token=php(mode,'preview_delivery',id=delivery_ids[1],part=2,actor=9001)
                assert php(mode,'deliver',id=delivery_ids[1],part=2,actor=9001,confirmation='0'*20)=='stale'
                assert php(mode,'deliver',id=delivery_ids[1],part=2,actor=9001,confirmation=token,responses={2:None})=='unknown'
                assert php(mode,'deliver',id=delivery_ids[1],part=2,actor=9001,confirmation=token)=='stale'
                token=php(mode,'preview_delivery',id=delivery_ids[1],part=2,actor=9001)
                assert php(mode,'deliver',id=delivery_ids[1],part=2,actor=9001,confirmation=token)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={delivery_ids[1]} AND part_no=1")=='1'
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={delivery_ids[1]} AND part_no=2")=='3'
                php(mode,'claim_delivery',id=delivery_ids[2])
                assert php(mode,'deliver',id=delivery_ids[2])=='unknown'
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={delivery_ids[2]} AND part_no=1")=='0'
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={delivery_ids[2]} AND part_no=2")=='1'
                assert sql(f"SELECT GROUP_CONCAT(CONCAT(part_no,':',state) ORDER BY part_no) FROM payment_delivery_parts WHERE intent_id={delivery_ids[2]}")=='1:unknown,2:acknowledged'
                token=php(mode,'preview_delivery',id=delivery_ids[2],part=1,actor=9001)
                assert php(mode,'deliver',id=delivery_ids[2],part=1,actor=9001,confirmation=token)=='acknowledged'
                assert php(mode,'deliver',id=delivery_ids[2])=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM payment_delivery_attempts a JOIN payment_delivery_intents d ON d.id=a.intent_id WHERE d.service_operation_id={id} AND a.result IN ('acknowledged','unknown')")=='9'
                assert len(requests)==reqs and finance()==before
                step(mode,id,'completed')
                cases.append(mode+'_delivery_ack_unknown_and_abandoned_claim')

                id=issue(mode,'unavailable');fund(mode,id);before=finance();n=posts()
                faults.append('get_unavailable');step(mode,id,'pending','pg_vendor_unavailable')
                original=rows(id)[0].split('\t')[:5];assert posts()==n
                retry(id);faults.append('post_unavailable');step(mode,id,'pending','pg_vendor_unavailable')
                assert posts()==n+1
                retry(id);step(mode,id,'applied')
                assert posts()==n+2 and rows(id)[0].split('\t')[:5]==original and finance()==before
                cases.append(mode+'_outage_same_identity')
                id=issue(mode,'conflict');fund(mode,id);before=finance();n=posts()
                faults.append('conflict_after_create');step(mode,id,'pending','pg_conflict')
                retry(id);step(mode,id,'applied')
                assert posts()==n+1 and finance()==before
                cases.append(mode+'_409_readback')
                id=issue(mode,'rollback');fund(mode,id);before=finance();n=posts()
                sql("""DELIMITER //
CREATE TRIGGER fixture_execution_failure BEFORE UPDATE ON service_effects FOR EACH ROW
                    BEGIN IF NEW.state='verified' THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture rollback'; END IF; END//
DELIMITER ;
""")
                try:
                    step(mode,id,'pending','provider_storage_unavailable')
                    assert posts()==n+1 and '\tdispatching\t0' in rows(id)[0]
                finally:sql('DROP TRIGGER fixture_execution_failure')
                retry(id);step(mode,id,'applied')
                assert posts()==n+1 and finance()==before
                cases.append(mode+'_local_commit_failure_recovery')
                id=issue(mode,'foreign');fund(mode,id);before=finance();n=posts()
                faults.append('get_unavailable');step(mode,id,'pending')
                name=rows(id)[0].split('\t')[2]
                with lock:
                    users[name]=make_user(dict(username=name,note='foreign',data_limit=1,expire=1800000000,
                        group_ids=[1],status='active',data_limit_reset_strategy='no_reset',next_plan=None))
                retry(id);step(mode,id,'pending','pg_create_name_identity_conflict')
                assert posts()==n and finance()==before
                cases.append(mode+'_foreign_identity_no_overwrite')
                id=issue(mode,'repoint');fund(mode,id);before=finance();n=len(requests)
                sql("UPDATE server_config SET provider_instance_key=REPEAT('b',32) WHERE id=2")
                step(mode,id,'pending')
                assert len(requests)==n and not rows(id) and finance()==before
                sql("UPDATE server_config SET provider_instance_key=REPEAT('a',32) WHERE id=2")
                retry(id);step(mode,id,'applied')
                cases.append(mode+'_original_panel_only')
                # A sales-disabled server does not undo a verified purchase.
                sql('UPDATE server_info SET active=0 WHERE id=2')
                step(mode,id,'completed')
                sql('UPDATE server_info SET active=1 WHERE id=2')
                cases.append(mode+'_funded_order_finalizes_after_sales_disabled')
                delivery=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={id}"))
                order=int(sql(f"SELECT order_id FROM payment_delivery_intents WHERE id={delivery}"))
                sql(f"UPDATE orders_list SET uuid='different-local-identity' WHERE id={order}")
                assert php(mode,'deliver',id=delivery)=='deferred'
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={delivery}")=='0'
                cases.append(mode+'_changed_order_no_stale_packet')
                next_id=issue(mode,'delivery-fair');fund(mode,next_id)
                step(mode,next_id,'applied');step(mode,next_id,'completed')
                next_delivery=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={next_id}"))
                sql(f"UPDATE payment_delivery_intents SET next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 DAY) WHERE state IN ('pending','dispatching') AND id NOT IN ({delivery},{next_delivery})")
                reqs=len(requests);before=finance()
                stats=php(mode,'maintain_delivery',limit=2)
                assert stats==dict(checked=2,acknowledged=1,unknown=0,deferred=1),stats
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={next_delivery}")=='2'
                assert php(mode,'maintain_delivery',limit=2)['checked']==0
                assert len(requests)==reqs and finance()==before
                cases.append(mode+'_shared_delivery_worker_fair_progress')


                id=issue(mode,'evidence');fund(mode,id);before=finance()
                faults.append('get_unavailable');step(mode,id,'pending')
                sql(f"UPDATE service_effects SET provider_entitlement_snapshot=JSON_SET(provider_entitlement_snapshot,'$.data_limit',1) WHERE source_kind='service_operation' AND source_ref='{id}'")
                n=len(requests);retry(id);step(mode,id,'pending','service_buy_account_evidence_missing')
                assert len(requests)==n and finance()==before
                cases.append(mode+'_changed_local_entitlement_no_io')
                id=issue(mode,'concurrent');fund(mode,id);before=finance();n=posts()
                faults.append('pause');entered.clear();release.clear()
                with ThreadPoolExecutor(max_workers=2) as ex:
                    future=ex.submit(php,mode,'step',id=id)
                    try:
                        assert entered.wait(10),errors
                        step(mode,id,'busy')
                    finally:release.set()
                    assert future.result()['status']=='applied'
                assert posts()==n+1 and finance()==before
                cases.append(mode+'_session_owner')
                # One deferred operation cannot monopolize the due batch.
                sql("UPDATE service_operations SET next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 DAY) WHERE stage='applied'")
                first=issue(mode,'fair-first');fund(mode,first)
                second=issue(mode,'fair-second');fund(mode,second)
                before=finance();faults.append('get_unavailable')
                r=php(mode,'due',limit=2)
                assert r[str(first)]['status']=='pending' and r[str(second)]['status']=='applied',r
                assert finance()==before
                cases.append(mode+'_due_fair_progress')
                sql("UPDATE service_operations SET next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 DAY) WHERE stage IN ('funded','prepared','dispatching','applied')")
                first=issue(mode,'busy-first');fund(mode,first)
                second=issue(mode,'busy-second');fund(mode,second)
                before=finance()
                r=php(mode,'due',limit=1,block_service=first)
                assert set(r)=={str(second)} and r[str(second)]['status']=='applied',r
                assert finance()==before
                step(mode,first,'applied')
                cases.append(mode+'_busy_due_head_does_not_starve_next_operation')
                # A source-real CREATE and linked Order are the original
                # account for every subsequent edit; no fabricated identity.
                buy=issue(mode,'edit-source');fund(mode,buy)
                step(mode,buy,'applied');step(mode,buy,'completed')
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                effect=int(sql(f"SELECT provider_effect_id FROM orders_list WHERE id={order}"))
                native(order)['used_traffic']=456
                native(order)['expire']=1800000000
                renewal=edit(mode,'edit-renew',order,'RENEW',days=30,volume=2)
                fund(mode,renewal);before=finance();n=len(writes())
                step(mode,renewal,'progressed')
                assert mutation(renewal).startswith('reset\t')
                faults.append('reset_traffic')
                step(mode,renewal,'progressed')
                assert mutation(renewal).startswith('modify\t') and mutation(renewal).split('\t')[2]
                original=mutation(renewal).split('\t')[1]
                assert native(order)['used_traffic']==123
                faults.append('modify_unavailable')
                # Freeze a different expiry to ensure a real PUT is needed:
                # the provider's valid current baseline has already been
                # observed; use its existing expiry, not an injected drift.
                step(mode,renewal,'pending','pg_vendor_unavailable')
                retry(renewal);step(mode,renewal,'applied')
                assert mutation(renewal).split('\t')[1]==original
                assert [v[0] for v in writes()[n:]]==['RESET','PUT','PUT']
                cases.append(mode+'_reset_ack_with_new_traffic_no_repeat_on_put_outage')
                # Force local completion rollback after verified Native target.
                sql("CREATE TRIGGER fixture_edit_delivery_fail BEFORE INSERT ON payment_delivery_intents FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture rollback'")
                try:
                    step(mode,renewal,'pending','provider_storage_unavailable')
                    assert mutation(renewal).startswith('verified\t') and mutation(renewal).endswith('\t0')
                finally:sql('DROP TRIGGER fixture_edit_delivery_fail')
                reqs=len(requests)
                assert sql(f"SELECT IFNULL(successful_at_us,'NULL') FROM service_operations WHERE id={renewal}")=='NULL'
                retry(renewal);lower=int(sql(clock))
                php(mode,'step',id=renewal,lost_ack=True)
                upper=int(sql(clock))
                renewal_success=int(sql(f"SELECT successful_at_us FROM service_operations WHERE id={renewal}"))
                assert lower<=renewal_success<=upper
                step(mode,renewal,'completed')
                assert int(sql(f"SELECT successful_at_us FROM service_operations WHERE id={renewal}"))==renewal_success
                cases.append(mode+'_full_success_clock_atomic_replay')
                assert len(requests)==reqs and finance()==before
                assert mutation(renewal).startswith('completed\t')
                assert sql(f"SELECT CONCAT(provider_state,':',COALESCE(provider_mutation_key,'')) FROM service_effects WHERE id={effect}")=='linked:'
                delivery=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={renewal}"))
                assert php(mode,'deliver',id=delivery)=='acknowledged'
                assert php(mode,'deliver',id=delivery)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={delivery}")=='1'
                assert_details_button(delivery,order)
                cases.append(mode+'_edit_local_atomic_finality_no_remote_replay')
                # Another local reference to the same physical account
                # uses exactly the same anchor and waits without HTTP.
                alias=php(mode,'alias',order=order)
                volume=edit(mode,'edit-volume',order,'ADD_VOLUME',volume=1)
                time_edit=edit(mode,'edit-time',alias,'ADD_TIME',days=3,owner=9002)
                fund(mode,volume);assert php(mode,'fund',owner=9002,id=time_edit)=='funded'
                before=finance();n=len(writes())
                step(mode,volume,'progressed')
                reqs=len(requests)
                step(mode,time_edit,'pending','service_edit_account_busy')
                assert len(requests)==reqs
                faults.append('modify_lost')
                quota=native(order)['data_limit']
                step(mode,volume,'pending','pg_vendor_unavailable')
                assert native(order)['data_limit']==quota+1073741824
                original=mutation(volume).split('\t')[1]
                retry(volume);step(mode,volume,'applied');step(mode,volume,'completed')
                assert mutation(volume).split('\t')[1]==original
                assert writes()[n:]==[('PUT',{'data_limit':quota+1073741824})]
                retry(time_edit);step(mode,time_edit,'progressed')
                step(mode,time_edit,'applied');step(mode,time_edit,'completed')
                assert len(writes())==n+2 and set(writes()[-1][1])=={'expire'}
                assert native(order)['data_limit']==quota+1073741824 and finance()==before
                for edit_id,order_id in [(volume,order),(time_edit,alias)]:
                    did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={edit_id}"))
                    assert php(mode,'deliver',id=did)=='acknowledged'
                    assert_details_button(did,order_id)
                cases.append(mode+'_wallet_edit_completion_details_exact_original_order')
                cases.append(mode+'_alias_fence_and_lost_put_absolute_addons')
                # Independent Native work before ANY write is not our result.
                # Even exact equality with the old prepared target cannot prove it.
                fresh=edit(mode,'edit-fresh-before-dispatch',order,'ADD_VOLUME',volume=1)
                fund(mode,fresh);step(mode,fresh,'progressed')
                faults.append('get_unavailable')
                step(mode,fresh,'pending','pg_vendor_unavailable')
                assert sql(f"SELECT dispatch_started_at IS NULL FROM service_mutations WHERE service_operation_id={fresh}")=='1'
                native(order)['data_limit']+=1073741824
                quota=native(order)['data_limit'];before=finance();n=len(writes())
                retry(fresh);step(mode,fresh,'applied');step(mode,fresh,'completed')
                assert native(order)['data_limit']==quota+1073741824 and finance()==before
                assert writes()[n:]==[('PUT',{'data_limit':quota+1073741824})]
                cases.append(mode+'_pre_dispatch_native_target_equality_not_our_effect')
                # After a possible dispatch, a different authoritative
                # entitlement is never overwritten or used for another delta.
                conflict=edit(mode,'edit-drift',order,'ADD_VOLUME',volume=1)
                fund(mode,conflict);step(mode,conflict,'progressed')
                faults.append('modify_unavailable')
                step(mode,conflict,'pending','pg_vendor_unavailable')
                native(order)['data_limit']+=7;retry(conflict)
                n=len(writes());before=finance()
                step(mode,conflict,'pending','pg_service_edit_entitlement_conflict')
                assert len(writes())==n and finance()==before
                cases.append(mode+'_edit_external_drift_no_blind_overwrite')
                # No historical renewal journal exists in this fixture.
                assert sql("SHOW TABLES LIKE 'automatic_renewal_attempts'")==''
                # Scheduled renewal uses the exact same operation/physical
                # journal, without creating a synthetic payment or attempt.
                buy=issue(mode,'auto-source');fund(mode,buy)
                step(mode,buy,'applied');step(mode,buy,'completed')
                ao=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                alias=php(mode,'alias',order=ao)
                # Real admission and first dispatch must agree on the original
                # configured threshold, including before any warning is sent.
                sql(f"UPDATE orders_list SET fileid=7,notif=0,autoRenew='on',auto_renew_since_us=1700000000000000,auto_renew_start_known=1 WHERE id IN ({ao},{alias})")
                native(ao)['used_traffic']=native(ao)['data_limit']-1073741824
                assert native(ao)['used_traffic']>=0
                native(ao)['expire']=int(time.time())+7*86400
                original_state=json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
                expanded=original_state|{'autoRenewHours':'2','autoRenewGiB':'1.5'}
                # A fresh locked setting is authoritative over the sweep's
                # broader snapshot, not a stale consent to debit.
                assert php(mode,'auto',order=ao,bot_state=expanded)['status']=='ineligible'
                sql("UPDATE setting SET value='"+json.dumps(expanded)+"' WHERE type='BOT_STATES'")
                n=len(writes());pays=sql("SELECT COUNT(*) FROM pays");attempts=sql("SELECT COUNT(*) FROM payment_attempts")
                f0=finance()
                histories={u:php(mode,'gateway_history',owner=u,metric='renew') for u in (1001,9002)}
                sales_before=php(mode,'sales_snapshot')
                assert all(isinstance(x,int) for x in histories.values()),histories
                assert php(mode,'auto',order=ao,bot_state={'renewAutoState':'off'})['status']=='ineligible'
                assert finance()==f0
                # Both competing owners hold active local aliases.
                projected={1001:observed_auto(mode,ao),9002:observed_auto(mode,alias,9002)}
                assert all(q['final_price_toman']>0 and q['payment']['wallet_sufficient'] is True for q in projected.values()),projected
                with ThreadPoolExecutor(max_workers=2) as ex:
                    a=ex.submit(php,mode,'auto',order=ao,bot_state=expanded)
                    b=ex.submit(php,mode,'auto',order=alias,owner=9002,bot_state=expanded)
                    results=[a.result(),b.result()]
                assert sorted(r['status'] for r in results)==['account_busy','funded'],results
                winner=next(r['id'] for r in results if r['status']=='funded')
                owner_order=ao if results[0]['status']=='funded' else alias
                uid=1001 if owner_order==ao else 9002
                pinned=json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={winner}"))['request']['policy']['automatic_renewal']['thresholds']
                assert pinned=={'time_seconds':7200,'volume_bytes':1610612736},pinned
                sql("UPDATE setting SET value='"+json.dumps(original_state)+"' WHERE type='BOT_STATES'")
                # Already funded: the configured cutoffs may change without
                # changing the due check or repricing the original operation.
                cases.append(mode+'_auto_configured_threshold_before_warning_and_pinned_dispatch')
                assert php(mode,'auto',order=owner_order,owner=uid)=={'status':'already_claimed','id':winner}
                assert len(writes())==n and mutation(winner).startswith('reset')
                assert all(php(mode,'gateway_history',owner=u,metric='renew')==v for u,v in histories.items())
                assert php(mode,'sales_snapshot')==sales_before
                before=finance()
                step(mode,winner,'progressed');step(mode,winner,'applied')
                reqs=len(requests)
                sql("CREATE TRIGGER fixture_auto_report_fail BEFORE INSERT ON payment_followup_intents FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture rollback'")
                try:
                    step(mode,winner,'pending')
                    assert mutation(winner).startswith('verified\t') and mutation(winner).endswith('\t0')
                    assert sql(f"SELECT COUNT(*) FROM payment_delivery_intents WHERE service_operation_id={winner}")=='0'
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={winner}")=='0'
                    assert finance()==before and len(requests)==reqs
                finally:sql('DROP TRIGGER fixture_auto_report_fail')
                retry(winner);php(mode,'step',id=winner,lost_ack=True)
                step(mode,winner,'completed')
                assert finance()==before and len(writes())==n+2 and len(requests)==reqs
                assert sql(f'SELECT DISTINCT autoRenew,auto_renew_since_us,auto_renew_start_known FROM orders_list WHERE id IN ({ao},{alias})')=='on\t1700000000000000\t1'
                cases.append(mode+'_auto_report_rollback_local_only_recovery')
                assert sql("SELECT COUNT(*) FROM pays")==pays and sql("SELECT COUNT(*) FROM payment_attempts")==attempts
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{winner}'")== '1'
                assert all(php(mode,'gateway_history',owner=u,metric='renew')==v+int(u==uid) for u,v in histories.items())
                cases.append(mode+'_gateway_history_counts_only_actual_completed_automatic_renewal')
                auto_price=int(sql(f"SELECT price_toman FROM service_operations WHERE id={winner}"))
                assert projected[uid]['final_price_toman']==auto_price,projected[uid]
                auto_sales=dict(sales_before)
                auto_sales['n']+=1;auto_sales['total']+=auto_price
                auto_sales['wallet_count']+=1;auto_sales['wallet_total']+=auto_price
                assert php(mode,'sales_snapshot')==auto_sales
                loser=alias if owner_order==ao else ao
                assert php(mode,'auto',order=loser,owner=9002 if loser==alias else 1001)['status']=='ineligible'
                did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={winner}"))
                assert php(mode,'deliver',id=did)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={did} AND user_id={uid} AND caption LIKE '%rn_%'")=='1'
                assert_details_button(did,owner_order)
                reports=sql(f"SELECT id,role,pay_row_id FROM payment_followup_intents WHERE service_operation_id={winner} ORDER BY id").splitlines()
                assert len(reports)==2 and all(x.endswith('\tNULL') for x in reports),reports
                sql("UPDATE payment_followup_intents SET updated_at=NOW() WHERE state='pending' AND next_attempt_at IS NULL")
                for oid in sql("SELECT id FROM payment_followup_intents WHERE operational_ref IS NOT NULL AND state='pending' ORDER BY id").splitlines():
                    assert php(mode,'followup',id=int(oid))=='acknowledged'
                report_id=int(reports[0].split('\t')[0])
                rate_limit=dict(ok=False,error_code=429,description='Too Many Requests',parameters=dict(retry_after=35))
                assert php(mode,'followup',id=report_id,response=rate_limit)=='pending'
                assert sql(f"SELECT CONCAT(result,':',telegram_error_code,':',retry_after_seconds) FROM payment_followup_attempts WHERE intent_id={report_id}")=='rejected:429:35'
                assert sql(f"SELECT next_attempt_at>NOW(6) FROM payment_followup_intents WHERE id={report_id}")=='1'
                assert php(mode,'followup',id=report_id)=='not_due'
                schedules=isolate_followup(report_id)
                assert php(mode,'maintain_followups',limit=10)==[]
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={report_id}")=='1'
                sql(f"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE id={report_id}")
                assert php(mode,'maintain_followups',limit=10,block_report=report_id)=={str(report_id):'busy'}
                assert sql(f"SELECT next_attempt_at>NOW(6) FROM payment_followup_intents WHERE id={report_id}")=='1'
                assert php(mode,'maintain_followups',limit=10)==[]
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={report_id}")=='1'
                cases.append(mode+'_followup_busy_due_row_deferred_fairly')
                sql(f"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE id={report_id}")
                # The fixture advances the persisted deadline; shift the original
                # first claim and completion by the same elapsed wait, before retry.
                sql(f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 40 SECOND,updated_at=updated_at WHERE id={report_id}; "
                    f"UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 40 SECOND,finished_at=finished_at-INTERVAL 40 SECOND WHERE intent_id={report_id}")
                assert php(mode,'maintain_followups',limit=10,block_service=winner)=={str(report_id):'acknowledged'}
                assert php(mode,'followup',id=report_id)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={report_id} AND text LIKE '%rn_%'")=='2'
                assert sql(f"SELECT GROUP_CONCAT(result ORDER BY attempt_no) FROM payment_followup_attempts WHERE intent_id={report_id}")=='rejected,acknowledged'
                restore_followups(schedules)
                cases.append(mode+'_followup_known_429_due_redelivery')
                report_id=int(reports[1].split('\t')[0])
                assert php(mode,'followup',id=report_id,response=dict(ok=False,error_code=500,description='Internal error'))=='unknown'
                assert php(mode,'followup',id=report_id)=='unknown'
                denied=php(mode,'preview_followup',id=report_id,actor=1001)
                assert php(mode,'followup',id=report_id,actor=1001,confirmation=denied)=='denied'
                preview=php(mode,'preview_followup',id=report_id,actor=9001)
                assert php(mode,'followup',id=report_id,actor=9001,confirmation='0'*20)=='stale'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={report_id}")=='1'
                php(mode,'followup',id=report_id,actor=9001,confirmation=preview,lost_ack=True)
                assert php(mode,'followup',id=report_id)=='acknowledged'
                assert php(mode,'followup',id=report_id,actor=9001,confirmation=preview)=='stale'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={report_id}")=='2'
                assert sql(f"SELECT GROUP_CONCAT(CONCAT(claim_state,':',result,':',actor_userid) ORDER BY attempt_no) FROM payment_followup_attempts WHERE intent_id={report_id}")=='pending:unknown:0,unknown:acknowledged:9001'
                cases.append(mode+'_followup_unknown_explicit_actor_bound_redrive')
                assert finance()==before and len(writes())==n+2
                cases.append(mode+'_automatic_renewal_source_only_reports_independent_ack')
                cases.append(mode+'_automatic_renewal_alias_single_charge_original_notice')
                cases.append(mode+'_automatic_renewal_without_historical_table')
                assert php(mode,'sales_snapshot')==auto_sales
                cases.append(mode+'_actual_auto_renewal_sales_once_despite_delivery_and_report_retries')
                # Original low-balance policy: disable auto renewal, no debit,
                # and no synthetic paid invoice or remote write.
                buy=issue(mode,'auto-low');fund(mode,buy);step(mode,buy,'applied');step(mode,buy,'completed')
                lo=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                sql(f"UPDATE orders_list SET notif=1,autoRenew='on',auto_renew_since_us=1700000000000000,auto_renew_start_known=1 WHERE id={lo}")
                native(lo)['used_traffic']=native(lo)['data_limit']
                saved=sql("SELECT wallet FROM users WHERE userid=1001")
                sql("UPDATE users SET wallet=0 WHERE userid=1001")
                before=finance();n=len(writes())
                projected_low=observed_auto(mode,lo)
                assert projected_low['final_price_toman']>0 and projected_low['payment']['wallet_sufficient'] is False,projected_low
                sql("CREATE TRIGGER fixture_low_report_fail BEFORE INSERT ON payment_followup_intents FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture rollback'")
                try:
                    assert php(mode,'auto',order=lo)['status']=='deferred'
                    assert sql(f"SELECT autoRenew,auto_renew_since_us,auto_renew_start_known FROM orders_list WHERE id={lo}")=='on\t1700000000000000\t1'
                    assert sql(f"SELECT COUNT(*) FROM service_operations WHERE command_kind='automatic_renewal_refusal' AND subject_order_id={lo}")=='0'
                    assert finance()==before and len(writes())==n
                finally:sql('DROP TRIGGER fixture_low_report_fail')
                php(mode,'auto',order=lo,lost_ack=True)
                cases.append(mode+'_auto_low_wallet_report_rollback_and_lost_commit_ack')
                assert sql(f"SELECT autoRenew,auto_renew_since_us,auto_renew_start_known FROM orders_list WHERE id={lo}")=='off\tNULL\t0'
                assert finance()==before and len(writes())==n
                sql(f"UPDATE users SET wallet={saved} WHERE userid=1001")
                refusal=int(sql(f"SELECT id FROM service_operations WHERE command_kind='automatic_renewal_refusal' AND subject_order_id={lo}"))
                assert int(sql(f"SELECT price_toman FROM service_operations WHERE id={refusal}"))==projected_low['final_price_toman'],projected_low
                assert sql(f"SELECT CONCAT(stage,':',failure_code,':',COALESCE(debit_entry_id,0)) FROM service_operations WHERE id={refusal}")=='cancelled:wallet_balance_insufficient:0'
                notice=int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={refusal} AND pay_row_id IS NULL AND stage='auto_renewal_low_wallet'"))
                assert php(mode,'auto',order=lo)['status']=='ineligible'
                assert php(mode,'followup',id=notice,response=dict(ok=False,error_code=403,description='Forbidden'))=='pending'
                assert php(mode,'followup',id=notice)=='not_due'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={notice}")=='1'
                sql(f"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE id={notice}")
                assert php(mode,'followup',id=notice)=='acknowledged'
                assert php(mode,'followup',id=notice)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={notice} AND recipient='1001'")=='2'
                cases.append(mode+'_followup_definite_permission_failure_automatic_recovery')
                # A later intentional re-enable can still renew the original cycle.
                sql(f"UPDATE orders_list SET autoRenew='on' WHERE id={lo}")
                r=php(mode,'auto',order=lo);assert r['status']=='funded',r
                aid=r['id'];step(mode,aid,'progressed');step(mode,aid,'applied');step(mode,aid,'completed')
                for row in sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={aid}").splitlines():
                    assert php(mode,'followup',id=int(row))=='acknowledged'
                age_followups(refusal,[notice])
                audit_followups(mode,refusal,{notice:'projection'},'auto_renewal_low_wallet')
                auto_reports=[int(v) for v in sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={aid} AND stage='auto_renewal_report' ORDER BY id").splitlines()]
                assert auto_reports
                age_followups(aid,auto_reports)
                # Terminal dependents release their direct reference before
                # the canonical reproducible body can be compacted.
                audit_followups(mode,aid,{i:'projection' for i in reversed(auto_reports)},'auto_renewal_report')
                # Original source-derived event, staged by the production sealed
                # writer under a historical wording. Two equal copies, a distinct
                # body and a recovered UNKNOWN are separate known dispositions.
                staff=list(range(9121 if mode=='strict' else 9131,9126 if mode=='strict' else 9136))
                for user in staff:
                    sql(f"INSERT INTO users(userid,name,username,wallet,date,isAdmin,first_start) VALUES ({user},'Historical report staff','staff_{user}',0,'1700000000',1,'sent'); "
                        f"INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_{user}','manager')")
                old_ids=[]
                for j,user in enumerate(staff):
                    ident=php(mode,'historical_auto_report_stage',id=aid,owner=1001,recipient=user,
                        historical_copy='Original historical wording' if j!=2 else 'Distinct historical wording')
                    assert ident>0
                    old_ids.append(ident)
                    if j==3:
                        assert php(mode,'followup',id=ident,unknown_ack=True)=='unknown'
                        token=php(mode,'preview_followup',id=ident,actor=9001)
                        assert php(mode,'followup',id=ident,actor=9001,confirmation=token)=='acknowledged'
                    else:assert php(mode,'followup',id=ident)=='acknowledged'
                # Age only the new rows, not the already-retained service/parent.
                targets=','.join(map(str,old_ids))
                sql(f"UPDATE payment_followup_intents SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY,dispatched_at=dispatched_at-INTERVAL 100 DAY,acknowledged_at=acknowledged_at-INTERVAL 100 DAY WHERE id IN ({targets}); "
                    f"UPDATE payment_followup_attempts SET started_at=started_at-INTERVAL 100 DAY,finished_at=finished_at-INTERVAL 100 DAY WHERE intent_id IN ({targets})")
                audit_followups(mode,aid,dict(zip(old_ids[:4],['canonical','duplicate','canonical','ambiguous'])),'historical_auto_duplicate')
                assert int(sql(f"SELECT body_source_intent_id FROM payment_followup_intents WHERE id={old_ids[1]}"))==old_ids[0]
                # Verify the direct reference and authenticated originals survive
                # a real dump/restore, with no replay send in the restored DB.
                restored='fixture_historical_auto_'+mode
                sql('CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
                path=work/(restored+'.sql')
                with path.open('wb') as f:
                    subprocess.run(['mariadb-dump','--no-defaults','--socket='+str(work/'mysql.sock'),'-uroot','--single-transaction','--skip-lock-tables',DB],env=env,stdout=f,stderr=subprocess.PIPE,check=True,timeout=60)
                with path.open('rb') as f:
                    subprocess.run(['mariadb','--no-defaults','--socket='+str(work/'mysql.sock'),'-uroot',restored],env=env,stdin=f,capture_output=True,check=True,timeout=60)
                check='CHECKSUM TABLE payment_followup_intents,payment_followup_attempts,service_operations,wallet_entries,fixture_followup'
                def restored_sql(q):return owned.sql_command(work,env,q,restored).strip()
                assert [row.split('\t')[-1] for row in restored_sql(check).splitlines()]==[row.split('\t')[-1] for row in sql(check).splitlines()]
                saved_wire=restored_sql('SELECT COUNT(*) FROM fixture_followup')
                assert php(mode,'followup',id=old_ids[1],fixture_db=restored)=='acknowledged'
                assert restored_sql('SELECT COUNT(*) FROM fixture_followup')==saved_wire
                sql('DROP DATABASE '+restored)
                # A deterministic original quote contradiction blocks a single
                # old report, rather than pausing the entire maintenance request.
                # Another valid 429-retried report on the same original event
                # is checked after restoring the source, independently.
                first=int(reports[0].split('\t')[0])
                age_followups(winner,[first])
                original_quote=sql(f"SELECT HEX(quote_payload),quote_sha256 FROM service_operations WHERE id={winner}").split('\t')
                raw=sql(f"SELECT HEX(sealed_payload) FROM payment_followup_intents WHERE id={first}")
                sql(f"UPDATE service_operations SET quote_payload=JSON_REMOVE(quote_payload,'$.request.policy.automatic_renewal.wallet_before'),quote_sha256=SHA2(quote_payload,256),updated_at=updated_at WHERE id={winner}")
                try:
                    blocked=php(mode,'historical_followup_fact',id=first,preview=True)
                    assert blocked=={'eligible':False,'payload_bytes':0,'reason':'followup_evidence_unconfirmed'},blocked
                    assert php(mode,'historical_followup_fact',id=first,preview=False)==blocked
                    tail=old_ids[4]
                    tail_size=int(sql(f"SELECT OCTET_LENGTH(sealed_payload) FROM payment_followup_intents WHERE id={tail}"))
                    before_ids={i:sql(f"SELECT sealed_payload,payload_sha256,state,COALESCE(body_source_intent_id,0) FROM payment_followup_intents WHERE id={i}") for i in [first,*old_ids[:4]]}
                    before_source=sql('CHECKSUM TABLE service_operations,wallet_entries,payment_followup_attempts')
                    wire=sql('SELECT COUNT(*) FROM fixture_followup');native_before=len(requests)
                    # The default both-mode run deliberately retains the
                    # previous mode's original history. Reconcile that history
                    # by identity, not by assuming an empty retention population.
                    # Role revocation preserves earlier staff packets but makes
                    # their current retention proof unavailable.
                    expected_prior_blocked=sum(v['blocked'] for v in historical_auto_retained.values())
                    for retained_id,expected in historical_auto_retained.items():
                        assert followup_packet(retained_id)==expected['packet'],(mode,retained_id)
                        fact=php(mode,'historical_followup_fact',id=retained_id,preview=True)
                        assert fact==dict(eligible=False,payload_bytes=0,
                            reason='followup_evidence_unconfirmed' if expected['blocked'] else None),(mode,retained_id,fact)
                    cutoff=int(time.time())-90*86400
                    candidates={int(x) for x in sql(f"SELECT id FROM payment_followup_intents WHERE updated_at<=FROM_UNIXTIME({cutoff}) AND state IN ('acknowledged','superseded') AND sealed_payload NOT LIKE 'achfr1:%' AND sealed_payload NOT LIKE 'achfs1:%' AND sealed_payload NOT LIKE 'achfo1:%'").splitlines()}
                    assert candidates==set(historical_auto_retained)|{first,old_ids[0],old_ids[2],old_ids[3],tail},(mode,candidates,historical_auto_retained.keys())
                    expected_blocked=2+expected_prior_blocked
                    expected_excluded=4+len(historical_auto_retained)
                    p=php(mode,'delivery_retention',preview=True)
                    assert int(p['preview_eligible'])==1 and int(p['preview_blocked'])==expected_blocked and int(p['preview_excluded'])==expected_excluded,p
                    done=php(mode,'delivery_retention')['done']
                    assert int(done['processed_count'])==1 and int(done['blocked_targets'])==expected_blocked and int(done['excluded_count'])==expected_excluded,done
                    assert all(followup_packet(i)==v['packet'] for i,v in historical_auto_retained.items())
                    assert before_ids=={i:sql(f"SELECT sealed_payload,payload_sha256,state,COALESCE(body_source_intent_id,0) FROM payment_followup_intents WHERE id={i}") for i in before_ids}
                    assert int(sql(f"SELECT body_source_intent_id FROM payment_followup_intents WHERE id={tail}"))==old_ids[0]
                    kept_size=int(sql(f"SELECT OCTET_LENGTH(sealed_payload) FROM payment_followup_intents WHERE id={tail}"))
                    assert int(done['payload_bytes'])==int(p['preview_payload_bytes'])==tail_size-kept_size>0
                    assert sql('CHECKSUM TABLE service_operations,wallet_entries,payment_followup_attempts')==before_source
                    assert php(mode,'followup',id=tail)=='acknowledged'
                    assert sql('SELECT COUNT(*) FROM fixture_followup')==wire and len(requests)==native_before
                    assert int(php(mode,'delivery_retention',preview=True)['preview_eligible'])==0
                    retention_metrics.append(dict(mode=mode,kind='historical_auto_blocked_source_continues',eligible_id=tail,blocked_ids=[first,old_ids[3]],original_bytes=tail_size,retained_bytes=kept_size,saved_bytes=tail_size-kept_size))
                finally:
                    sql(f"UPDATE service_operations SET quote_payload=UNHEX('{original_quote[0]}'),quote_sha256='{original_quote[1]}',updated_at=updated_at WHERE id={winner}")
                # The peer still retains its original UNKNOWN attempt even
                # after explicit recovery. Its shared content root cannot be
                # retired merely because the owner's source is now valid.
                assert sql(f"SELECT body_source_intent_id FROM payment_followup_intents WHERE id={int(reports[1].split(chr(9))[0])}")==str(first)
                audit_followups(mode,winner,{first:'canonical'},'valid_elapsed_auto_report_retry')
                # Subsequent business scenarios use the original audience.
                sql("UPDATE users SET isAdmin=0 WHERE userid IN ("+','.join(map(str,staff))+")")
                for retained_id,blocked in [(first,False),(old_ids[0],True),(old_ids[2],True),(old_ids[3],True)]:
                    fact=php(mode,'historical_followup_fact',id=retained_id,preview=True)
                    assert fact==dict(eligible=False,payload_bytes=0,
                        reason='followup_evidence_unconfirmed' if blocked else None),(mode,retained_id,fact)
                    historical_auto_retained[retained_id]=dict(packet=followup_packet(retained_id),blocked=blocked)
                cases.append(mode+'_historical_automatic_report_duplicate_original_restore_and_blocked_source')
                cases.append(mode+'_terminal_automatic_renewal_and_low_wallet_report_retention')
                cases.append(mode+'_auto_low_wallet_durable_notice_and_deliberate_reenable')
                cases.append(mode+'_automatic_renewal_low_wallet_no_charge')
                # Before the first possible reset, automatic renewal refreshes
                # Native state; after that boundary, it cannot change the intent.
                buy=issue(mode,'auto-drift');fund(mode,buy);step(mode,buy,'applied');step(mode,buy,'completed')
                od=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                sql(f"UPDATE orders_list SET notif=1,autoRenew='on' WHERE id={od}")
                native(od)['used_traffic']=native(od)['data_limit']
                r=php(mode,'auto',order=od);assert r['status']=='funded',r
                aid=r['id'];assert mutation(aid).startswith('reset')
                native(od)['data_limit']+=7
                faults.append('reset_unavailable')
                step(mode,aid,'pending','pg_vendor_unavailable')
                intent=json.loads(sql(f"SELECT intent_payload FROM service_mutations WHERE service_operation_id={aid}"))
                assert intent['before']['data_limit']==native(od)['data_limit']
                native(od)['data_limit']+=7;retry(aid)
                before=finance();n=len(writes())
                step(mode,aid,'pending','pg_service_reset_baseline_conflict')
                assert finance()==before and len(writes())==n
                cases.append(mode+'_automatic_renewal_funded_baseline_not_recomputed')
                # Full agent discount is allowed even with signed debt.
                buy=issue(mode,'auto-free');fund(mode,buy);step(mode,buy,'applied');step(mode,buy,'completed')
                od=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                sql(f"UPDATE orders_list SET notif=1,autoRenew='on' WHERE id={od}")
                saved=sql("SELECT wallet FROM users WHERE userid=1001")
                sql("UPDATE users SET wallet=-10,is_agent=1,discount_percent='"+json.dumps({'normal':100})+"' WHERE userid=1001")
                native(od)['used_traffic']=native(od)['data_limit'];native(od)['expire']=1800000000
                before=finance();n=len(writes())
                saved_states=sql("SELECT value FROM setting WHERE type='BOT_STATES'")
                sql("UPDATE setting SET value='"+json.dumps({'renewAutoState':'on','agencyState':'on'})+"' WHERE type='BOT_STATES'")
                projected_free=observed_auto(mode,od)
                assert projected_free['final_price_toman']==0 and projected_free['payment']['wallet_sufficient'] is True,projected_free
                ledger_before=sql('CHECKSUM TABLE wallet_entries')
                r=php(mode,'auto',order=od,bot_state={'renewAutoState':'on'});assert r['status']=='funded',r
                sql("UPDATE setting SET value='"+saved_states+"' WHERE type='BOT_STATES'")
                aid=r['id'];step(mode,aid,'progressed');step(mode,aid,'applied');step(mode,aid,'completed')
                assert finance()==before and len(writes())==n+2
                assert sql(f"SELECT price_toman,debit_entry_id FROM service_operations WHERE id={aid}")=='0\tNULL'
                assert sql('CHECKSUM TABLE wallet_entries')==ledger_before and sql("SELECT wallet FROM users WHERE userid=1001")=='-10'
                cases.append(mode+'_commercial_quote_auto_wallet_sufficiency_native_oracle')
                did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={aid}"))
                assert php(mode,'deliver',id=did)=='acknowledged'
                sql(f"UPDATE users SET wallet={saved},is_agent=0,discount_percent='' WHERE userid=1001")
                rids=[int(row) for row in sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={aid} ORDER BY id").splitlines()]
                assert len(rids)==2
                before=finance();n=len(writes());rid=rids[0]
                sql("CREATE TRIGGER fixture_followup_result_fail BEFORE UPDATE ON payment_followup_attempts FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture acknowledgement rollback'")
                try:
                    assert php(mode,'followup',id=rid)=='unknown'
                    assert sql(f"SELECT state FROM payment_followup_intents WHERE id={rid}")=='dispatching'
                    assert sql(f"SELECT result FROM payment_followup_attempts WHERE intent_id={rid}")=='dispatching'
                    assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}")=='1'
                finally:sql('DROP TRIGGER fixture_followup_result_fail')
                # Missing attempt evidence is corruption, not a historical
                # report compatibility mode. Keep the dispatch state intact.
                sql(f"CREATE TABLE fixture_saved_attempt LIKE payment_followup_attempts; INSERT INTO fixture_saved_attempt SELECT * FROM payment_followup_attempts WHERE intent_id={rid}; DELETE FROM payment_followup_attempts WHERE intent_id={rid}")
                try:
                    assert php(mode,'followup',id=rid)=='unavailable'
                    assert sql(f"SELECT state FROM payment_followup_intents WHERE id={rid}")=='dispatching'
                    assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}")=='1'
                finally:
                    sql("INSERT INTO payment_followup_attempts SELECT * FROM fixture_saved_attempt; DROP TABLE fixture_saved_attempt")
                cases.append(mode+'_missing_current_report_attempt_no_legacy_fallback')
                assert php(mode,'followup',id=rid)=='unknown'
                assert sql(f"SELECT result FROM payment_followup_attempts WHERE intent_id={rid}")=='unknown'
                assert php(mode,'followup',id=rid)=='unknown'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}")=='1'
                assert php(mode,'followup',id=rids[1])=='acknowledged'
                assert finance()==before and len(writes())==n
                cases.append(mode+'_followup_post_send_sql_rollback_never_auto_replays')
                cases.append(mode+'_automatic_renewal_full_discount_signed_debt_no_wallet_write')
                # The actual completed automatic-renewal events qualify
                # an ordinary shared group and campaign. No fake payments,
                # no delivery ACK prerequisite and no history-side writes.
                buy=issue(mode,'verified-history-benefit');fund(mode,buy)
                step(mode,buy,'applied');step(mode,buy,'completed')
                history_order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                sql(f"UPDATE orders_list SET autoRenew='on' WHERE id={history_order}")
                native(history_order)['used_traffic']=native(history_order)['data_limit']
                count=int(sql("SELECT COUNT(*) FROM service_operations WHERE userid=1001 AND command_kind='automatic_renewal' AND stage='completed' AND resolution_kind IS NULL AND successful_at_us IS NOT NULL"))
                assert count>0
                definition=dict(kind='activity',metrics=['success_auto_renew'],measure='count',operator='at_least',value=count)
                later=dict(definition,value=count+1)
                def history_facts():
                    before=sql('CHECKSUM TABLE users,pays,wallet_entries,service_operations,discounts,discount_redemptions')
                    reqs=len(requests)
                    out=php(mode,'success_audience_fact',definitions=[definition,later],now=int(time.time()))
                    assert sql('CHECKSUM TABLE users,pays,wallet_entries,service_operations,discounts,discount_redemptions')==before and len(requests)==reqs
                    return out
                facts=history_facts()
                assert facts[0] is True and facts[1] is not True,facts
                baseline=observed_auto(mode,history_order)['final_price_toman']
                assert baseline>=10
                name=mode+'_verified_history_benefit'
                sql(f"INSERT INTO customer_segments(title,definition,revision) VALUES ('{name}','{json.dumps(definition)}',REPEAT('a',32))")
                group=int(sql(f"SELECT id FROM customer_segments WHERE title='{name}'"))
                cfg=json.dumps(dict(routes=['auto_renew'],stack=False,segments=[group],scope=dict(plans=[7])))
                sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,priority) VALUES ('{name}','campaign','{name}','{cfg}','amount',10,0,2,1,1000)")
                rule=int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
                projected=observed_auto(mode,history_order)
                assert projected['campaign']['rule_id']==rule and projected['final_price_toman']==baseline-10,projected
                # The actual admission revalidates the same evidence, not
                # the hypothetical quote or a counted pending reservation.
                r=php(mode,'auto',order=history_order);assert r['status']=='funded',r
                history_op=r['id']
                observed=php(mode,'subject_original',id=history_op)
                assert observed['subject']['entitlement']['ended'] is True and observed['success'] is None,observed
                assert observed['subject']['consent']['autoRenew']=='on',observed
                assert int(sql(f"SELECT price_toman FROM service_operations WHERE id={history_op}"))==baseline-10
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={history_op} AND discount_id={rule}")=='consumed'
                facts=history_facts();assert facts[0] is True and facts[1] is not True,facts
                step(mode,history_op,'progressed');step(mode,history_op,'applied');step(mode,history_op,'completed')
                assert sql(f"SELECT COUNT(*) FROM payment_delivery_intents WHERE service_operation_id={history_op} AND state='pending'")=='1'
                assert history_facts()==[True,True]
                assert php(mode,'subject_original',id=history_op)['success']==observed['subject']
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{history_op}' AND delta_toman=-{baseline-10}")=='1'
                step(mode,history_op,'completed');assert history_facts()==[True,True]
                sql(f"UPDATE discounts SET is_active=0 WHERE id={rule}")
                cases.append(mode+'_full_success_activity_actual_auto_campaign_quote_admission_and_completion')
                # A funded edit owns the original subject even BEFORE a
                # Native mutation journal exists. Shared plan/transfer and
                # deletion must consult that same durable ownership.
                buy=issue(mode,'lifecycle');fund(mode,buy);step(mode,buy,'applied');step(mode,buy,'completed')
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                pending=edit(mode,'lifecycle-edit',order,'ADD_VOLUME',volume=1);fund(mode,pending)
                assert not mutation(pending)
                f=finance();n=len(writes());deletes=lambda:sum(v[0]=='DELETE' for v in requests)
                d=deletes()
                assert php(mode,'delete',order=order)=='review'
                assert php(mode,'local_delete',order=order) is False
                assert php(mode,'plan',order=order,plan=8)['reason']=='physical_pending_financial_effect'
                assert php(mode,'reassign',order=order,server=3) is None
                assert sql(f'SELECT stage FROM service_operations WHERE id={pending}')=='funded'
                assert finance()==f and len(writes())==n and deletes()==d
                step(mode,pending,'progressed');step(mode,pending,'applied');step(mode,pending,'completed')
                cases.append(mode+'_funded_before_dispatch_blocks_lifecycle_changes')

                # A successful plan change retires only unpaid original
                # quotes. Returning to the old plan cannot resurrect one.
                unpaid=edit(mode,'unpaid-plan',order,'ADD_TIME',days=1)
                other=edit(mode,'unpaid-unrelated',ao,'ADD_TIME',days=1)
                ref=mode+'-late-lifecycle'
                sql(f"""INSERT INTO pays(hash_id,user_id,type,price,request_date,state,payid)
                    VALUES ('{ref}',1001,'INCREASE_WALLET',100,UNIX_TIMESTAMP(),'pending','inv-{ref}');
                    INSERT INTO payment_attempts(pay_row_id,provider,provider_reference,quote_amount,quote_currency,checkout_url,wallet_invoice_sha256,service_operation_id)
                    SELECT id,'nextpay','inv-{ref}',100,'toman','https://fixture.invalid/checkout','',{unpaid} FROM pays WHERE hash_id='{ref}';""")
                pid=int(sql(f"SELECT id FROM pays WHERE hash_id='{ref}'"))
                php(mode,'pin',pay=pid)
                f=finance()
                r=php(mode,'plan',order=order,plan=8);assert r['success'],r
                assert sql(f'SELECT stage FROM service_operations WHERE id={unpaid}')=='cancelled'
                assert sql(f'SELECT stage FROM service_operations WHERE id={other}')=='awaiting_funds'
                r=php(mode,'plan',order=order,plan=7);assert r['success'],r
                assert finance()==f
                r=php(mode,'settle',pay=pid,reference='inv-'+ref);assert r['funding']=='request_invalidated' and not r['credit']['replayed'],r
                f=finance()
                r=php(mode,'settle',pay=pid,reference='inv-'+ref);assert r['funding']=='request_invalidated' and r['credit']['replayed'],r
                assert finance()==f
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{unpaid}'")=='0'
                cases.append(mode+'_verified_late_receipt_credits_cancelled_quote_once')

                # Paid unlimited volume is a valid selected renewal plan.
                # Changing its access plan must not modify current quota,
                # expiry, balance, or original financial history. The locked
                # physical plan gate (not just a catalogue fixture) is used.
                old_volume=int(sql("SELECT volume_bytes FROM server_plans WHERE id=8"))
                assert old_volume>0
                sql("UPDATE server_plans SET volume_bytes=0 WHERE id=8")
                current=native(order)
                entitlement=(current['data_limit'],current['expire'])
                before=finance()
                try:
                    r=php(mode,'plan',order=order,plan=8);assert r['success'],r
                    assert sql(f"SELECT fileid FROM orders_list WHERE id={order}")=='8'
                    assert (native(order)['data_limit'],native(order)['expire'])==entitlement
                    assert finance()==before
                    r=php(mode,'plan',order=order,plan=7);assert r['success'],r
                    assert sql(f"SELECT fileid FROM orders_list WHERE id={order}")=='7'
                    assert (native(order)['data_limit'],native(order)['expire'])==entitlement
                    assert finance()==before
                finally:
                    sql(f"UPDATE server_plans SET volume_bytes={old_volume} WHERE id=8")
                cases.append(mode+'_paid_unlimited_plan_selection_preserves_current_entitlement_and_money')

                # Real relocation, not a fabricated order row: capacity
                # remains tied to the original BUY reservation. Inject SQL
                # failure after Native DELETE and recover local finality.
                r=php(mode,'reassign',order=order,server=3);assert r is not None,r
                assert sql(f'SELECT CONCAT(server_id,":",fileid) FROM orders_list WHERE id={order}')=='3:0'
                counts=tuple(int(sql(f'SELECT ucount FROM server_info WHERE id={sid}')) for sid in (2,3))
                f=finance();d=deletes()
                sql("CREATE TRIGGER fixture_capacity_fail BEFORE UPDATE ON server_info FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture rollback'")
                try:
                    assert php(mode,'delete',order=order)=='local'
                    assert finance()==f and deletes()==d+1
                    assert sql(f'SELECT status FROM orders_list WHERE id={order}')=='0'
                finally:sql('DROP TRIGGER fixture_capacity_fail')
                # Recovery is tied to the actual claimed local subject, not
                # merely a matching physical Native account.
                eid=int(sql(f'SELECT provider_effect_id FROM orders_list WHERE id={order}'))
                reqs=len(requests)
                sql(f"UPDATE service_effects SET provider_mutation_snapshot=JSON_SET(provider_mutation_snapshot,'$.delete_subject.userid',9002) WHERE id={eid}")
                assert php(mode,'delete',order=order)=='review'
                assert finance()==f and len(requests)==reqs
                sql(f"UPDATE service_effects SET provider_mutation_snapshot=JSON_SET(provider_mutation_snapshot,'$.delete_subject.userid',1001) WHERE id={eid}")
                cases.append(mode+'_delete_recovery_subject_mismatch_no_io')
                assert php(mode,'delete',order=order)=='complete'
                assert deletes()==d+1 and finance()[:2]==f[:2]
                assert tuple(int(sql(f'SELECT ucount FROM server_info WHERE id={sid}')) for sid in (2,3))==(counts[0]+1,counts[1])
                f=finance()
                assert php(mode,'delete',order=order)=='missing' and finance()==f and deletes()==d+1
                cases.append(mode+'_relocated_delete_restores_original_slot_once_after_sql_failure')

                buy=issue(mode,'lifecycle-alias');fund(mode,buy);step(mode,buy,'applied');step(mode,buy,'completed')
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{buy}'"))
                alias=php(mode,'alias',order=order)
                pending=edit(mode,'alias-funded',alias,'ADD_TIME',days=1,owner=9002)
                assert php(mode,'fund',id=pending,owner=9002)=='funded'
                f=finance();n=len(requests)
                assert php(mode,'local_delete',order=order) is False
                assert php(mode,'plan',order=order,plan=8)['reason']=='physical_pending_financial_effect'
                assert php(mode,'reassign',order=order,server=3) is None
                assert finance()==f and len(requests)==n
                step(mode,pending,'progressed');step(mode,pending,'applied');step(mode,pending,'completed')
                own=edit(mode,'alias-original-unpaid',order,'ADD_TIME',days=1)
                peer=edit(mode,'alias-other-unpaid',alias,'ADD_TIME',days=1,owner=9002)
                f=finance();d=deletes()
                assert php(mode,'local_delete',order=order) is True
                assert sql(f'SELECT stage FROM service_operations WHERE id={own}')=='cancelled'
                assert sql(f'SELECT stage FROM service_operations WHERE id={peer}')=='awaiting_funds'
                assert finance()==f and deletes()==d
                assert php(mode,'delete',order=alias)=='complete'
                assert sql(f'SELECT stage FROM service_operations WHERE id={peer}')=='cancelled'
                assert finance()==f and deletes()==d+1
                cases.append(mode+'_funded_alias_protects_shared_account_no_unreserved_slot')

                if args.section=='all':
                    plan_recovery_cases(mode)

                # Actual externally funded BUY: one frozen reward for all
                # ordinals, no reward on another late receipt or wallet BUY.
                sql("UPDATE users SET refered_by=9002 WHERE userid=1001; INSERT INTO setting(type,value) VALUES ('INVITE_BANNER_AMOUNT','75')")
                op=issue(mode,'referral-bulk',3)
                first=invoice(mode,'referral-first',op);late=invoice(mode,'referral-late',op)
                assert settle(mode,first)['funding']=='funded'
                assert settle(mode,first)['credit']['replayed']
                assert settle(mode,late)['funding']=='already_funded'
                assert not award(op)
                for stage in ('applied','progressed','applied','progressed','applied'):
                    step(mode,op,stage);assert not award(op)
                php(mode,'step',id=op,lost_ack=True)
                assert sql(f"SELECT stage FROM service_operations WHERE id={op}")=='completed'
                assert award(op)==f'{first[0]}:75:NOT_ATTEMPTED'
                assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_funded'")=='2'
                assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE pay_row_id={late[0]} AND stage='wallet_credit'")=='3'
                report_id=int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_completed' AND role='service_admin'"))
                assert php(mode,'followup',id=report_id)=='acknowledged'
                wire=sql(f"SELECT text FROM fixture_followup WHERE intent_id={report_id}")
                assert 'nextpay' in wire.lower() and all(row.split('\t')[2] in wire for row in rows(op)),wire
                debit=sql(f"SELECT w.id,w.balance_before,w.balance_after FROM service_operations s JOIN wallet_entries w ON w.id=s.debit_entry_id WHERE s.id={op}").split('\t')
                assert f'P{first[0]}' in wire and f'W{debit[0]}' in wire,wire
                credit=sql(f"SELECT id,balance_before,balance_after,delta_toman FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{first[0]}'").split('\t')
                assert f'W{credit[0]}' in wire and f"اعتبار پرداخت: {int(credit[3]):,} تومان" in wire,wire
                assert f"موجودی قبل: {int(credit[1]):,} تومان" in wire,wire
                assert f"موجودی بعد: {int(debit[2]):,} تومان" in wire,wire
                assert wire.count('موجودی قبل:')==1 and wire.count('موجودی بعد:')==1,wire
                assert 'خالص تغییر موجودی: 0 تومان' in wire,wire
                cases.append(mode+'_service_report_original_receipt_and_wallet_debit')
                credit_id=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={late[0]} AND stage='wallet_credit' AND role='customer'"))
                assert php(mode,'followup',id=credit_id,response=dict(ok=False,error_code=429,description='Too Many Requests',parameters=dict(retry_after=35)))=='pending'
                assert php(mode,'followup',id=credit_id)=='not_due'
                sql(f"UPDATE payment_followup_intents SET next_attempt_at=NOW(6) WHERE id={credit_id}")
                assert php(mode,'followup',id=credit_id)=='acknowledged'
                assert sql(f"SELECT GROUP_CONCAT(result ORDER BY attempt_no) FROM payment_followup_attempts WHERE intent_id={credit_id}")=='rejected,acknowledged'
                cases.append(mode+'_external_funding_vs_retained_late_receipt_report_and_retry')
                cases.append(mode+'_external_bulk_referral_reserved_once_in_completion')
                sql("UPDATE setting SET value='999' WHERE type='INVITE_BANNER_AMOUNT'; UPDATE users SET refered_by=0 WHERE userid=1001")
                before=finance();n=len(requests)
                sql("CREATE TRIGGER fixture_reward_report_fail BEFORE INSERT ON payment_followup_intents FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture rollback'")
                try:
                    assert php(mode,'referral',id=op)=='deferred'
                    assert finance()==before and award(op)==f'{first[0]}:75:NOT_ATTEMPTED'
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={op} AND stage='referral_reward'")=='0'
                finally:sql('DROP TRIGGER fixture_reward_report_fail')
                assert php(mode,'maintain_referrals',limit=10)==[]
                sql(f"UPDATE referral_awards SET next_attempt_at=NOW(6) WHERE service_operation_id={op}")
                balance=int(sql("SELECT wallet FROM users WHERE userid=9002"))
                with ThreadPoolExecutor(max_workers=3) as pool:
                    jobs=[pool.submit(php,mode,'referral',id=op,lost_ack=True),
                          pool.submit(php,mode,'maintain_referrals',limit=10),
                          pool.submit(php,mode,'referral',id=op)]
                    assert jobs[0].result() is None
                    assert jobs[2].result()=='confirmed'
                    assert jobs[1].result() in ([],{str(op):'confirmed'})
                assert award(op)==f'{first[0]}:75:CONFIRMED'
                assert int(sql("SELECT wallet FROM users WHERE userid=9002"))==balance+75
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='purchase_referral' AND source_ref='{op}' AND delta_toman=75")=='1'
                assert len(requests)==n
                cases.append(mode+'_referral_credit_outbox_rollback_frozen_policy_concurrency_lost_ack')
                targets=dict(line.split('	') for line in sql(f"SELECT role,id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='referral_reward'").splitlines())
                assert set(targets)=={'referral_inviter','service_admin','service_channel'},targets
                rid=int(targets['service_admin'])
                with ThreadPoolExecutor(max_workers=3) as pool:
                    results=list(pool.map(lambda _:php(mode,'followup',id=rid),range(3)))
                assert 'acknowledged' in results and set(results)<={'acknowledged','busy'},results
                assert php(mode,'followup',id=rid)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}")=='1'
                assert_referral_report(op,rid)
                rid=int(targets['referral_inviter'])
                assert php(mode,'followup',id=rid,unknown_ack=True)=='unknown'
                assert php(mode,'followup',id=rid)=='unknown'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}")=='1'
                preview=php(mode,'preview_followup',id=rid,actor=9001)
                assert php(mode,'followup',id=rid,actor=9001,confirmation=preview,unknown_ack=True)=='unknown'
                assert php(mode,'followup',id=rid,actor=9001,confirmation=preview)=='stale'
                preview=php(mode,'preview_followup',id=rid,actor=9001)
                assert php(mode,'followup',id=rid,actor=9001,confirmation=preview)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}")=='3'
                cases.append(mode+'_followup_unknown_manual_attempt_not_repeated')
                sql("UPDATE payment_followup_intents SET updated_at=NOW() WHERE state='pending' AND next_attempt_at IS NULL")
                for oid in sql("SELECT id FROM payment_followup_intents WHERE operational_ref IS NOT NULL AND state='pending' ORDER BY id").splitlines():
                    assert php(mode,'followup',id=int(oid))=='acknowledged'
                rid=int(targets['service_channel'])
                assert php(mode,'claim_followup',id=rid)['status']=='claimed'
                sql(f"UPDATE payment_followup_intents SET updated_at=DATE_SUB(NOW(),INTERVAL 3 MINUTE) WHERE id={rid}")
                schedules=isolate_followup(rid)
                assert php(mode,'maintain_followups',limit=10)=={str(rid):'unknown'}
                restore_followups(schedules)
                assert php(mode,'followup',id=rid)=='unknown'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}")=='0'
                assert sql(f"SELECT result FROM payment_followup_attempts WHERE intent_id={rid}")=='unknown'
                assert len(requests)==n
                cases.append(mode+'_referral_reports_committed_claim_single_send_unknown_never_replayed')
                sql("UPDATE users SET refered_by=9002 WHERE userid=1001")
                op=issue(mode,'referral-wallet')
                receipt=invoice(mode,'referral-wallet-late',op)
                fund(mode,op);assert settle(mode,receipt)['funding']=='already_funded'
                step(mode,op,'applied');step(mode,op,'completed')
                assert not award(op) and php(mode,'referral',id=op)=='not_applicable'
                cases.append(mode+'_wallet_buy_late_receipt_never_earns_reward')
                sql("UPDATE setting SET value='0' WHERE type='INVITE_BANNER_AMOUNT'")
                op=issue(mode,'referral-disabled');receipt=invoice(mode,'referral-disabled',op)
                assert settle(mode,receipt)['funding']=='funded'
                step(mode,op,'applied');step(mode,op,'completed')
                assert award(op)==f'{receipt[0]}:0:DISABLED'
                sql("UPDATE setting SET value='100' WHERE type='INVITE_BANNER_AMOUNT'")
                assert php(mode,'referral',id=op)=='disabled'
                cases.append(mode+'_disabled_reward_decision_is_not_backfilled')
                sql("INSERT INTO users(userid,name,username,wallet,date,isAdmin,first_start) VALUES (8888,'Reward identity','reward_identity',0,'1700000000',0,'sent'); UPDATE users SET refered_by=8888 WHERE userid=1001")
                op=issue(mode,'referral-identity');receipt=invoice(mode,'referral-identity',op)
                assert settle(mode,receipt)['funding']=='funded'
                step(mode,op,'applied');step(mode,op,'completed')
                assert award(op)==f'{receipt[0]}:100:NOT_ATTEMPTED'
                sql("DELETE FROM users WHERE userid=8888; INSERT INTO users(userid,name,username,wallet,date,isAdmin,first_start) VALUES (8888,'Replacement','replacement',0,'1700000000',0,'sent')")
                assert php(mode,'referral',id=op)=='needs_review'
                assert award(op)==f'{receipt[0]}:100:NEEDS_REVIEW' and sql("SELECT wallet FROM users WHERE userid=8888")=='0'
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='purchase_referral' AND source_ref='{op}'")=='0'
                sql("DELETE FROM users WHERE userid=8888; UPDATE users SET refered_by=0 WHERE userid=1001; DELETE FROM setting WHERE type='INVITE_BANNER_AMOUNT'")
                cases.append(mode+'_referral_replaced_inviter_never_credited')
                # Hosted edit completion uses the same sealed original service
                # evidence. An unrelated later payment does not replace it.
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'"))
                for kind,days,volume in [('RENEW',30,2),('ADD_TIME',3,0),('ADD_VOLUME',0,1)]:
                    eid=edit(mode,'hosted-'+kind.lower(),order,kind,days=days,volume=volume)
                    receipt=invoice(mode,'hosted-'+kind.lower(),eid)
                    assert settle(mode,receipt)['funding']=='funded'
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={eid} AND stage='service_funded'")=='2'
                    for stage in (['progressed','progressed','applied','completed'] if kind=='RENEW' else ['progressed','applied','completed']):
                        step(mode,eid,stage)
                    report_id=int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={eid} AND stage='service_completed' AND role='service_admin'"))
                    before=finance();n=len(requests)
                    assert php(mode,'followup',id=report_id)=='acknowledged'
                    assert php(mode,'followup',id=report_id)=='acknowledged'
                    assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={report_id}")=='1'
                    did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={eid}"))
                    assert php(mode,'deliver',id=did)=='acknowledged'
                    wire=sql(f"SELECT caption,keys_json,mode FROM fixture_telegram WHERE intent_id={did}").split('	')
                    assert len(wire)==3 and wire[2]=='NULL',wire
                    assert_details_button(did,order,hosted=True)
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={eid} AND stage='service_delivered'")=='2'
                    assert finance()==before and len(requests)==n
                    cases.append(mode+'_hosted_'+kind.lower()+'_original_report_and_customer_menu')
                mid=edit(mode,'manual-addon',order,'ADD_TIME',days=2)
                ref=mode+'-manual-addon'
                sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('{ref}',1001,'INCREASE_DAY',100,UNIX_TIMESTAMP(),'pending')")
                pid=int(sql(f"SELECT id FROM pays WHERE hash_id='{ref}'"))
                assert php(mode,'manual_receipt',pay=pid,id=mid)['funding']=='funded'
                assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={mid} AND stage='service_funded'")=='2'
                step(mode,mid,'progressed');step(mode,mid,'applied')
                # The service completion transaction cannot lose its report.
                before=finance();n=len(requests)
                sql("CREATE TRIGGER fixture_service_report_fail BEFORE INSERT ON payment_followup_intents FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture rollback'")
                try:
                    step(mode,mid,'pending')
                    assert mutation(mid).startswith('verified\t')
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={mid} AND stage<>'service_funded'")=='0'
                finally:sql('DROP TRIGGER fixture_service_report_fail')
                retry(mid);step(mode,mid,'completed')
                assert finance()==before and len(requests)==n
                row=sql(f"SELECT id,role,recipient,message_id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit' AND role='receipt_primary'").split('\t')
                assert row[1:]==['receipt_primary','9001','222'],row
                rid=int(row[0])
                # Changing a stored receipt target cannot re-route the sealed edit.
                sql(f"UPDATE payment_followup_attempts SET ack_message_id=223 WHERE intent_id IN (SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='receipt_admitted' AND recipient='9001') AND result='acknowledged'")
                assert php(mode,'followup',id=rid)=='unavailable'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}")=='0'
                sql(f"UPDATE payment_followup_attempts SET ack_message_id=222 WHERE intent_id IN (SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='receipt_admitted' AND recipient='9001') AND result='acknowledged'")
                assert php(mode,'followup',id=rid)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid} AND mode='edit:222'")=='1'
                assert finance()==before and len(requests)==n
                cases.append(mode+'_manual_service_completion_rollback_and_exact_receipt_edit')
                did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={mid}"))
                assert php(mode,'deliver',id=did)=='acknowledged'
                wire=sql(f"SELECT caption,mode FROM fixture_telegram WHERE intent_id={did}")
                assert '<code>'+sql(f"SELECT remark FROM orders_list WHERE id={order}")+'</code>' in wire and wire.endswith('	HTML'),wire
                assert finance()==before and len(requests)==n
                assert_details_button(did,order)
                cases.append(mode+'_manual_edit_original_named_customer_copy')
                # Real multi-message BUY, not a fabricated packet. Long
                # backup aliases force the existing Telegram HTML splitter.
                aliases=','.join(f'https://backup{i}.fixture.invalid/'+('a'*1000) for i in range(6))
                sql(f"UPDATE server_config SET sub_links='{aliases}' WHERE id=2")
                multi=issue(mode,'multipart');fund(mode,multi);step(mode,multi,'applied')
                before=finance();n=posts()
                sql("CREATE TRIGGER fixture_part_insert_fail BEFORE INSERT ON payment_delivery_parts FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture part rollback'")
                try:
                    step(mode,multi,'pending','provider_storage_unavailable')
                    assert sql(f"SELECT COUNT(*) FROM payment_delivery_intents WHERE service_operation_id={multi}")=='0'
                    assert sql(f"SELECT COUNT(*) FROM service_effects WHERE source_kind='service_operation' AND source_ref='{multi}' AND order_id IS NOT NULL")=='0'
                finally:sql('DROP TRIGGER fixture_part_insert_fail')
                retry(multi);step(mode,multi,'completed')
                assert finance()==before and posts()==n
                did,count=map(int,sql(f"SELECT id,part_count FROM payment_delivery_intents WHERE service_operation_id={multi}").split('	'))
                assert count>=3,count
                sql("UPDATE server_config SET sub_links='' WHERE id=2")
                def part_states(d):
                    return sql(f"SELECT GROUP_CONCAT(state ORDER BY part_no) FROM payment_delivery_parts WHERE intent_id={d}").split(',')
                def wire_counts(d):
                    return dict((int(k),int(v)) for k,v in (r.split('	') for r in sql(f"SELECT part_no,COUNT(*) FROM fixture_telegram WHERE intent_id={d} GROUP BY part_no ORDER BY part_no").splitlines()))
                def due_part(d,p):
                    sql(f"UPDATE payment_delivery_parts SET next_attempt_at=NOW(6) WHERE intent_id={d} AND part_no={p}; UPDATE payment_delivery_intents SET next_attempt_at=NOW(6) WHERE id={d}")
                def buy_delivery(tag):
                    sid=issue(mode,tag);fund(mode,sid);step(mode,sid,'applied');step(mode,sid,'completed')
                    return int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={sid}"))
                before=finance();n=len(requests)
                rate=dict(ok=False,error_code=429,description='Too Many Requests',parameters=dict(retry_after=35))
                assert php(mode,'deliver',id=did,responses={2:rate})=='pending'
                assert part_states(did)==['acknowledged','pending']+['acknowledged']*(count-2)
                assert wire_counts(did)=={p:1 for p in range(1,count+1)}
                assert sql(f"SELECT CONCAT(result,':',telegram_error_code,':',retry_after_seconds) FROM payment_delivery_attempts WHERE intent_id={did} AND part_no=2")=='rejected:429:35'
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={did} AND keys_json IS NOT NULL AND keys_json<>'' AND part_no={count}")=='1'
                assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={did} AND keys_json IS NOT NULL AND keys_json<>'' AND part_no<>{count}")=='0'
                assert php(mode,'deliver',id=did)=='pending'
                assert wire_counts(did)=={p:1 for p in range(1,count+1)}
                # A false projection must not certify an unsent/rejected part.
                sql(f"UPDATE payment_delivery_parts SET state='acknowledged' WHERE intent_id={did} AND part_no=2")
                assert php(mode,'deliver',id=did)=='deferred'
                sql(f"UPDATE payment_delivery_parts SET state='pending' WHERE intent_id={did} AND part_no=2")
                sql(f"UPDATE payment_delivery_intents SET updated_at=NOW(),next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 DAY) WHERE service_operation_id IS NOT NULL AND state='pending' AND id<>{did}")
                sql(f"UPDATE payment_delivery_intents SET created_at=created_at-INTERVAL 40 SECOND,updated_at=updated_at WHERE id={did}; "
                    f"UPDATE payment_delivery_attempts SET started_at=started_at-INTERVAL 40 SECOND,finished_at=finished_at-INTERVAL 40 SECOND WHERE intent_id={did}")
                due_part(did,2)
                assert php(mode,'maintain_delivery',limit=1)==dict(checked=1,acknowledged=1,unknown=0,deferred=0)
                assert part_states(did)==['acknowledged']*count
                assert wire_counts(did)=={p:(2 if p==2 else 1) for p in range(1,count+1)}
                assert finance()==before and len(requests)==n
                original=sql(f"SELECT HEX(sealed_payload) FROM payment_delivery_intents WHERE id={did}")
                reject=int(sql(f"SELECT attempt_no FROM payment_delivery_attempts WHERE intent_id={did} AND result='rejected'"))
                original_end=sql(f"SELECT finished_at FROM payment_delivery_attempts WHERE intent_id={did} AND attempt_no=1")
                valid=php(mode,'historical_delivery_fact',id=did,preview=True)
                assert valid['eligible'] and valid['payload_bytes']>0,valid
                for edit_sql,restore_sql in [
                    (f"UPDATE payment_delivery_attempts SET retry_after_seconds=3600 WHERE intent_id={did} AND attempt_no={reject}",
                     f"UPDATE payment_delivery_attempts SET retry_after_seconds=35 WHERE intent_id={did} AND attempt_no={reject}"),
                    (f"UPDATE payment_delivery_attempts SET telegram_error_code=400 WHERE intent_id={did} AND attempt_no={reject}",
                     f"UPDATE payment_delivery_attempts SET telegram_error_code=429 WHERE intent_id={did} AND attempt_no={reject}"),
                    (f"UPDATE payment_delivery_attempts SET finished_at=finished_at+INTERVAL 10 SECOND WHERE intent_id={did} AND attempt_no=1",
                     f"UPDATE payment_delivery_attempts SET finished_at='{original_end}' WHERE intent_id={did} AND attempt_no=1"),
                ]:
                    sql(edit_sql)
                    blocked=php(mode,'historical_delivery_fact',id=did,preview=True)
                    assert not blocked['eligible'] and blocked['reason']=='delivery_evidence_unconfirmed',blocked
                    assert php(mode,'historical_delivery_fact',id=did,preview=False)==blocked
                    assert sql(f"SELECT HEX(sealed_payload) FROM payment_delivery_intents WHERE id={did}")==original
                    sql(restore_sql)
                assert php(mode,'historical_delivery_fact',id=did,preview=False)==valid
                assert php(mode,'deliver',id=did)=='acknowledged'
                assert wire_counts(did)=={p:(2 if p==2 else 1) for p in range(1,count+1)}
                cases.append(mode+'_paid_multipart_retention_requires_elapsed_retry_and_serial_history')
                cases.append(mode+'_multipart_atomic_manifest_frozen_text_429_due_only')
                # Local account lease and original credential proof must
                # remain valid on a part-specific operator redrive.
                did=buy_delivery('part-reject')
                before=finance();n=len(requests)
                assert php(mode,'deliver',id=did,block_account=True)=='busy'
                assert wire_counts(did)=={}
                digest=sql(f"SELECT payload_sha256 FROM payment_delivery_parts WHERE intent_id={did} AND part_no=1")
                sql(f"UPDATE payment_delivery_parts SET payload_sha256=REPEAT('0',64) WHERE intent_id={did} AND part_no=1")
                assert php(mode,'deliver',id=did)=='deferred' and wire_counts(did)=={}
                sql(f"UPDATE payment_delivery_parts SET payload_sha256='{digest}' WHERE intent_id={did} AND part_no=1")
                assert php(mode,'deliver',id=did,responses={1:dict(ok=False,error_code=400,description='Bad Request: invalid request')})=='rejected'
                assert part_states(did)==['rejected','acknowledged']
                assert php(mode,'deliver',id=did)=='rejected'
                token=php(mode,'preview_delivery',id=did,part=1,actor=9001)
                oid=int(sql(f"SELECT order_id FROM payment_delivery_intents WHERE id={did}"))
                uuid=sql(f"SELECT uuid FROM orders_list WHERE id={oid}")
                sql(f"UPDATE orders_list SET uuid='fixture-changed' WHERE id={oid}")
                assert php(mode,'deliver',id=did,part=1,actor=9001,confirmation=token)=='deferred'
                sql(f"UPDATE orders_list SET uuid='{uuid}' WHERE id={oid}")
                assert php(mode,'deliver',id=did,part=1,actor=9001,confirmation=token)=='acknowledged'
                assert wire_counts(did)=={1:2,2:1} and part_states(did)==['acknowledged']*2
                assert finance()==before and len(requests)==n
                cases.append(mode+'_part_rejection_redrive_exact_identity_and_account_lease')
                did=buy_delivery('temporary-forbidden')
                before=finance();n=len(requests)
                assert php(mode,'deliver',id=did,responses={1:dict(ok=False,error_code=403,description='Forbidden')})=='pending'
                assert part_states(did)==['pending','acknowledged'] and wire_counts(did)=={1:1,2:1}
                assert php(mode,'deliver',id=did)=='pending' and wire_counts(did)=={1:1,2:1}
                due_part(did,1)
                assert php(mode,'deliver',id=did)=='acknowledged'
                assert wire_counts(did)=={1:2,2:1} and finance()==before and len(requests)==n
                cases.append(mode+'_part_temporary_rejection_auto_retries_without_replaying_siblings')
                did=buy_delivery('qr-local-fail')
                before=finance();n=len(requests)
                assert php(mode,'deliver',id=did,qr_local_fail=True)=='pending'
                assert part_states(did)==['pending','acknowledged'] and wire_counts(did)=={2:1}
                assert sql(f"SELECT CONCAT(result,':',retry_after_seconds) FROM payment_delivery_attempts WHERE intent_id={did} AND part_no=1")=='local_failed:120'
                assert php(mode,'deliver',id=did)=='pending'
                assert wire_counts(did)=={2:1}
                due_part(did,1)
                assert php(mode,'deliver',id=did)=='acknowledged'
                assert wire_counts(did)=={1:1,2:1} and finance()==before and len(requests)==n
                cases.append(mode+'_qr_local_failure_never_claims_remote_rejection')
                did=buy_delivery('part-crash')
                before=finance();n=len(requests)
                php(mode,'deliver',id=did,crash_after_part=2)
                assert part_states(did)==['acknowledged','dispatching'] and wire_counts(did)=={1:1,2:1}
                assert php(mode,'deliver',id=did)=='unknown'
                assert php(mode,'deliver',id=did)=='unknown'
                assert part_states(did)==['acknowledged','unknown'] and wire_counts(did)=={1:1,2:1}
                assert finance()==before and len(requests)==n
                cases.append(mode+'_process_exit_after_wire_never_replays_confirmed_part')
                did=buy_delivery('part-ack-rollback')
                before=finance();n=len(requests)
                sql("""DELIMITER //
CREATE TRIGGER fixture_part_ack_fail BEFORE UPDATE ON payment_delivery_attempts FOR EACH ROW
                    BEGIN IF NEW.result='acknowledged' AND OLD.part_no=2 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture ack rollback'; END IF; END//
DELIMITER ;
""")
                try:
                    assert php(mode,'deliver',id=did)=='unknown'
                    assert part_states(did)==['acknowledged','dispatching'] and wire_counts(did)=={1:1,2:1}
                finally:sql('DROP TRIGGER fixture_part_ack_fail')
                assert php(mode,'deliver',id=did)=='unknown'
                assert part_states(did)==['acknowledged','unknown'] and wire_counts(did)=={1:1,2:1}
                assert finance()==before and len(requests)==n
                cases.append(mode+'_part_ack_sql_rollback_never_auto_replays')
                # Human approval of a real multi-order purchase. The
                # original operator may differ from both owner and worker.
                menu_state=dict(agencyState='on',sellState='off',testAccount='on',searchState='off',
                    helpChannel='@fixture_help')
                sql("UPDATE users SET isAdmin=1,is_agent=1,freetrial='not_used' WHERE userid=9002")
                sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','operator')")
                op=issue(mode,'manual-delivered-bulk',2)
                ref=mode+'-manual-delivered-bulk'
                sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state,agent_count) VALUES ('{ref}',1001,'BUY_SUB',100,UNIX_TIMESTAMP(),'pending',2)")
                pid=int(sql(f"SELECT id FROM pays WHERE hash_id='{ref}'"))
                assert php(mode,'manual_receipt',pay=pid,id=op,actor=9002)['funding']=='funded'
                for fid in sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_funded' ORDER BY id").splitlines():
                    assert php(mode,'followup',id=int(fid))=='acknowledged'
                step(mode,op,'applied');step(mode,op,'progressed');step(mode,op,'applied')
                before=finance();n=posts()
                sql("""DELIMITER //
CREATE TRIGGER fixture_manual_delivery_notice_fail BEFORE INSERT ON payment_followup_intents FOR EACH ROW
                    BEGIN IF NEW.stage='service_delivered' THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture delivered report rollback'; END IF; END//
DELIMITER ;
""")
                try:
                    step(mode,op,'pending')
                    assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={op} AND stage<>'service_funded'")=='0'
                    assert sql(f"SELECT COUNT(*) FROM payment_delivery_intents WHERE service_operation_id={op}")=='1'
                finally:sql('DROP TRIGGER fixture_manual_delivery_notice_fail')
                retry(op)
                assert php(mode,'step',id=op,menu_state=menu_state)['status']=='completed'
                assert finance()==before and posts()==n
                notices=dict((role,int(rid)) for role,rid in (row.split('	') for row in sql(
                    f"SELECT role,id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_delivered'").splitlines()))
                assert set(notices)=={'report_actor','service_admin','service_channel'},notices
                operator=notices['report_actor']
                edit_id=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='wallet_credit' AND role='receipt_primary'"))
                dids=list(map(int,sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op} ORDER BY ordinal").splitlines()))
                assert len(dids)==2
                before=finance();n=len(requests)
                # Awaiting delivery must not enter the bounded due queue or
                # prevent the independent terminal receipt edit.
                sql("UPDATE payment_followup_intents SET next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 DAY) WHERE state='pending'")
                sql(f"UPDATE payment_followup_intents SET next_attempt_at=NULL,updated_at=DATE_SUB(NOW(),INTERVAL 4 MINUTE) WHERE (service_operation_id={op} AND stage IN ('service_delivered','service_completed')) OR id={edit_id}")
                assert php(mode,'followup',id=operator)=='not_ready'
                assert php(mode,'maintain_followups',limit=1)=={str(edit_id):'acknowledged'}
                completion_ids=sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_completed' AND kind='send' ORDER BY id").splitlines()
                assert len(completion_ids)==3,completion_ids
                for cid in completion_ids:
                    assert php(mode,'maintain_followups',limit=1)=={cid:'acknowledged'}
                assert php(mode,'maintain_followups',limit=1)==[]
                assert sql(f"SELECT SUM(attempt_count) FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_delivered'")=='0'
                assert php(mode,'deliver',id=dids[0])=='acknowledged'
                assert php(mode,'deliver',id=dids[1],responses={2:None})=='unknown'
                assert php(mode,'followup',id=operator)=='not_ready'
                assert php(mode,'maintain_followups',limit=1)==[]
                # Neither a forged parent ACK nor a forged child projection
                # can replace the original per-message attempt evidence.
                sql(f"UPDATE payment_delivery_intents SET state='acknowledged',acknowledged_at=NOW(),last_result='acknowledged' WHERE id={dids[1]}")
                assert php(mode,'followup',id=operator)=='unavailable'
                sql(f"UPDATE payment_delivery_parts SET state='acknowledged' WHERE intent_id={dids[1]} AND part_no=2")
                assert php(mode,'followup',id=operator)=='unavailable'
                sql(f"UPDATE payment_delivery_parts SET state='unknown' WHERE intent_id={dids[1]} AND part_no=2; UPDATE payment_delivery_intents SET state='unknown',acknowledged_at=NULL,last_result='unknown' WHERE id={dids[1]}")
                token=php(mode,'preview_delivery',id=dids[1],part=2,actor=9001)
                assert php(mode,'deliver',id=dids[1],part=2,actor=9001,confirmation=token)=='acknowledged'
                assert wire_counts(dids[1])=={1:1,2:2}
                # The original approving operator remains eligible here to
                # verify their actual menu. Changed channel is terminal and
                # never rerouted; revoked staff are exercised by the outbox suite.
                assert php(mode,'followup',id=notices['service_channel'],menu_state={'rewardChannel':'@different_fixture'})=='skipped'
                assert sql(f"SELECT state,attempt_count,last_result FROM payment_followup_intents WHERE id={notices['service_channel']}")=='skipped\t0\trecipient_ineligible'
                with ThreadPoolExecutor(max_workers=3) as ex:
                    results=list(ex.map(lambda _:php(mode,'followup',id=operator),range(3)))
                assert 'acknowledged' in results and set(results)<={'acknowledged','busy'},results
                wire=sql(f"SELECT recipient,keys_json,mode FROM fixture_followup WHERE intent_id={operator}").split('	')
                assert wire[0]=='9002' and wire[2].startswith('edit_text:'),wire
                callbacks=[b.get('callback_data') for row in json.loads(wire[1])['inline_keyboard'] for b in row]
                assert {'agencySettings','increaseMyWallet','getTestAccount','agentConfigsList','managePanel','searchUsersConfig'}<=set(callbacks),callbacks
                # Closed sales applies to the non-primary operator's ordinary
                # purchase navigation, not to their authorized staff work.
                assert not {'agentOneBuy','agentMuchBuy','buySubscription','mySubscriptions','inviteFriends'} & set(callbacks),callbacks
                text=sql(f"SELECT text FROM fixture_followup WHERE intent_id={operator}")
                for original in rows(op):assert original.split('	')[2] in text
                assert ref in text
                out=php(mode,'maintain_followups',limit=4)
                assert out=={str(notices['service_admin']):'acknowledged'},out
                assert php(mode,'followup',id=notices['service_channel'])=='skipped'
                assert php(mode,'followup',id=operator)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id IN ({','.join(map(str,notices.values()))})")=='2'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id IN ({notices['service_admin']},{notices['service_channel']}) AND keys_json IS NULL")=='1'
                assert finance()==before and len(requests)==n
                cases.append(mode+'_manual_bulk_delivered_requires_all_real_parts_actor_context_and_fair_queue')
                # Renewal operator copy claims local renewal, not Telegram
                # delivery. It must remain independent of the customer ACK.
                ord_id=int(sql(f"SELECT order_id FROM payment_delivery_intents WHERE id={dids[0]}"))
                eid=edit(mode,'manual-renew-notice',ord_id,'RENEW',days=30,volume=2)
                ref=mode+'-manual-renew-notice'
                sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('{ref}',1001,'RENEW_ACCOUNT',100,UNIX_TIMESTAMP(),'pending')")
                pid=int(sql(f"SELECT id FROM pays WHERE hash_id='{ref}'"))
                assert php(mode,'manual_receipt',pay=pid,id=eid,actor=9002)['funding']=='funded'
                for stage in ['progressed','progressed','applied','completed']:step(mode,eid,stage)
                did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={eid}"))
                rid=int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={eid} AND stage='service_completed' AND role='report_actor'"))
                assert sql(f"SELECT COUNT(*) FROM payment_followup_intents WHERE service_operation_id={eid} AND stage='service_completed' AND kind='send' AND recipient='9002'")=='1'
                before=finance();n=len(requests)
                assert php(mode,'followup',id=rid)=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid} AND keys_json IS NOT NULL")=='1'
                assert sql(f"SELECT state FROM payment_delivery_intents WHERE id={did}")=='pending'
                assert php(mode,'deliver',id=did)=='acknowledged'
                assert sql(f"SELECT mode FROM fixture_telegram WHERE intent_id={did}")=='HTML'
                assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid} AND recipient='9002'")=='1'
                assert finance()==before and len(requests)==n
                assert_details_button(did,ord_id)
                cases.append(mode+'_manual_renewal_operator_independent_of_delivery_ack')
                sql("UPDATE users SET isAdmin=0,is_agent=0,freetrial=NULL WHERE userid=9002; DELETE FROM setting WHERE type='ADMIN_ROLE_9002'")
                # Actual persisted purchase draft -> Wallet command and manual
                # receipt entry points. Old synthetic commands remain isolated.
                sql("""DELETE FROM setting WHERE type='BOT_STATES'; INSERT INTO setting(type,value) VALUES ('BOT_STATES','{"walletState":"on","cartToCartState":"on","renewAutoState":"on","sellState":"on","renewAccountState":"on","increaseTimeState":"on","increaseVolumeState":"on","plandelkhahState":"on","gbPrice":10,"dayPrice":20}')""")
                sql("UPDATE users SET wallet=50000 WHERE userid=1001; UPDATE server_info SET ucount=100 WHERE id=2")
                def draft(suffix,price=100,typ='BUY_SUB'):
                    h=mode+'-checkout-'+suffix
                    sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state,server_id,plan_id,day,volume,agent_count,description) VALUES ('{h}',1001,'{typ}',{price},UNIX_TIMESTAMP(),'pending',2,7,0,0,1,'fixture')")
                    pid=int(sql(f"SELECT id FROM pays WHERE hash_id='{h}'"))
                    assert php(mode,'checkout_pin',pay=pid)
                    return h,pid
                h,pid=draft('changed-entitlement')
                prior=finance();before=len(requests)
                sql("UPDATE server_plans SET duration_seconds=2678400 WHERE id=7")
                php(mode,'checkout_wallet',hash=h,expect_error='service_plan_units_changed')
                assert finance()==prior and len(requests)==before
                assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                sql("UPDATE server_plans SET duration_seconds=2592000 WHERE id=7")
                cases.append(mode+'_displayed_plan_cannot_be_silently_requoted')
                code=mode+'-discount'
                sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','{code}','percent',20,0,2,1)")
                h,pid=draft('discount')
                assert not php(mode,'checkout_discount',pay=pid,code=code,actor=9002)['success']
                assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
                sql("CREATE TRIGGER fixture_discount_fail BEFORE UPDATE ON pays FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture_discount_failure'")
                try:
                    assert not php(mode,'checkout_discount',pay=pid,code=code)['success']
                    assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
                    assert sql(f"SELECT price FROM pays WHERE id={pid}")=='100'
                finally:
                    sql("DROP TRIGGER fixture_discount_fail")
                r=php(mode,'checkout_discount',pay=pid,code=code)
                assert r['success'] and r['price']==80,r
                assert sql(f"SELECT price FROM pays WHERE id={pid}")=='80'
                assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
                h=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                assert php(mode,'checkout_discount',pay=pid,code=code)['success']
                assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
                h=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                r=php(mode,'checkout_wallet',hash=h)
                assert r['status']=='funded',r
                assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='1'
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={r['operation']}")=='consumed'
                for stage in ('applied','completed'):step(mode,r['operation'],stage)
                cases.append(mode+'_discount_counter_and_quote_atomic_and_owner_bound')
                sales_before=php(mode,'sales_snapshot')
                h,pid=draft('wallet')
                before=len(requests)
                assert php(mode,'checkout_wallet',hash=h,actor=9002,expect_error='checkout_draft_unavailable')
                r=php(mode,'checkout_wallet',hash=h)
                assert r['status']=='funded',r
                op=r['operation']
                assert len(requests)==before
                assert sql(f"SELECT state,checkout_operation_id FROM pays WHERE id={pid}")==f'paid_with_wallet\t{op}'
                assert php(mode,'checkout_wallet',hash=h)['status']=='already_funded'
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{op}'")=='1'
                for stage in ('applied','completed'):step(mode,op,stage)
                wallet_sales=dict(sales_before)
                wallet_sales['n']+=1;wallet_sales['total']+=100
                wallet_sales['wallet_count']+=1;wallet_sales['wallet_total']+=100
                assert php(mode,'sales_snapshot')==wallet_sales
                cases.append(mode+'_real_wallet_draft_admission_and_execution')
                h,pid=draft('low',1000000)
                assert php(mode,'checkout_wallet',hash=h)['status']=='insufficient_funds'
                assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                assert php(mode,'checkout_manual',pay=pid,submit=True)
                assert php(mode,'checkout_wallet',hash=h,expect_error='checkout_original_attempt_conflict')
                r=php(mode,'checkout_approve',hash=h)
                assert r['funding']=='funded',r
                op=r['operation']
                assert php(mode,'checkout_approve',hash=h)['credit']['replayed']
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{op}'")=='1'
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{pid}'")=='1'
                for stage in ('applied','completed'):step(mode,op,stage)
                cases.append(mode+'_declined_wallet_switches_to_manual_exactly_once')
                # Use the same transactional draft insert as the Telegram
                # checkout controller, not only a synthetic service quote.
                sql("UPDATE users SET wallet=50000 WHERE userid=1001; UPDATE server_info SET ucount=100 WHERE id=2")
                def insert_checkout(suffix,typ,**kw):
                    h=mode+'-ui-'+suffix
                    pid=php(mode,'checkout_insert',hash=h,type=typ,price=100,**kw)
                    assert pid>0,(h,typ,pid)
                    return h,pid
                # Exercise the actual persisted UI route with the same limit
                # as management, funding and the Native absolute expiry.
                max_days=(2147483647-int(time.time()))//86400
                long_days=max_days-1
                sql(f"UPDATE server_plans SET duration_seconds={(max_days+1)*86400} WHERE id=7")
                before=finance();request_count=len(requests)
                assert php(mode,'checkout_insert',hash=mode+'-ui-overflow',type='BUY_SUB',price=100)==0
                assert finance()==before and len(requests)==request_count
                sql(f"UPDATE server_plans SET duration_seconds={(long_days)*86400} WHERE id=7")
                lh,lpid=insert_checkout('long','BUY_SUB')
                lr=php(mode,'checkout_wallet',hash=lh)
                assert lr['status']=='funded',lr
                long_op=lr['operation']
                assert json.loads(sql(f'SELECT quote_payload FROM service_operations WHERE id={long_op}'))['request']['days']==long_days
                for stage in ('applied','completed'):step(mode,long_op,stage)
                long_order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{long_op}'"))
                sql(f"UPDATE orders_list SET notif=1,autoRenew='on' WHERE id={long_order}")
                native(long_order)['used_traffic']=native(long_order)['data_limit']
                ar=php(mode,'auto',order=long_order)
                assert ar['status']=='funded',ar
                assert json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={ar['id']}"))['request']['days']==long_days
                for stage in ('progressed','applied','completed'):step(mode,ar['id'],stage)
                sql('UPDATE server_plans SET duration_seconds=2592000 WHERE id=7')
                cases.append(mode+'_actual_long_checkout_and_auto_renew_storage_bound')
                h,pid=insert_checkout('custom','BUY_SUB',days=10,volume=3,description=mode+'-custom-checkout')
                r=php(mode,'checkout_wallet',hash=h)
                assert r['status']=='funded',r
                op=r['operation']
                # Wallet-funded service checkout has no external receipt.
                # Its own operation can complete without inventing a receipt.
                assert php(mode,'receipt_outcome',pay=pid)=='unknown'
                for stage in ('applied','completed'):step(mode,op,stage)
                assert php(mode,'receipt_outcome',pay=pid)=='unknown'
                assert sql(f"SELECT stage FROM service_operations WHERE id={op}")=='completed'
                assert php(mode,'receipt_outcome',pay=0)=='unknown'
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'"))
                cases.append(mode+'_actual_custom_draft_and_review_completion_truth')
                # The real current receipt projection distinguishes credit,
                # original service finality and independently acknowledged delivery.
                rh,rpid=insert_checkout('receipt-outcome','BUY_SUB')
                assert php(mode,'checkout_manual',pay=rpid,submit=True)
                assert php(mode,'receipt_outcome',pay=rpid)=='unknown'
                sales_before=php(mode,'sales_snapshot')
                rr=php(mode,'checkout_approve',hash=rh)
                assert rr['funding']=='funded',rr
                rop=rr['operation']
                assert php(mode,'receipt_outcome',pay=rpid)=='service_pending'
                assert php(mode,'sales_snapshot')==sales_before
                for stage in ('applied','completed'):step(mode,rop,stage)
                assert php(mode,'receipt_outcome',pay=rpid)=='delivery_unconfirmed'
                did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={rop}"))
                # A corrupt parent projection without acknowledged parts is
                # not evidence of Telegram delivery. Restore fixture afterward.
                sql(f"UPDATE payment_delivery_intents SET state='acknowledged',acknowledged_at=NOW(6),last_result='acknowledged' WHERE id={did}")
                assert php(mode,'receipt_outcome',pay=rpid)=='unknown'
                sql(f"UPDATE payment_delivery_intents SET state='pending',acknowledged_at=NULL,last_result=NULL WHERE id={did}")
                assert php(mode,'deliver',id=did)=='acknowledged'
                assert php(mode,'receipt_outcome',pay=rpid)=='completed'
                assert php(mode,'checkout_approve',hash=rh)['credit']['replayed']
                external_sales=dict(sales_before)
                external_sales['n']+=1;external_sales['total']+=100
                assert php(mode,'sales_snapshot')==external_sales
                cases.append(mode+'_actual_external_sale_not_double_counted_as_wallet_or_delivery')
                cases.append(mode+'_receipt_projection_original_funding_service_and_delivery')
                def life(basis,status,value,**extra):
                    return dict(kind='service_lifecycle',basis=basis,status=status,operator='at_least',value=value,**extra)
                n=int(sql("SELECT COUNT(*) FROM service_operations WHERE userid=1001 AND command_kind='checkout' AND kind='BUY' AND resolution_kind='refunded'"))
                new_refund=life('event','refunded',n+1,routes=['buy'],period={'kind':'rolling','seconds':86400})
                assert php(mode,'success_audience_fact',definitions=[new_refund],now=int(time.time()))[0] is not True
                rh,rpid=insert_checkout('receipt-resolution','BUY_SUB')
                assert php(mode,'checkout_manual',pay=rpid,submit=True)
                rr=php(mode,'checkout_approve',hash=rh)
                assert rr['funding']=='funded',rr
                rop=rr['operation']
                plan=php(mode,'resolution_preview',id=rop,decision='refunded')
                assert plan and php(mode,'resolve',id=rop,decision='refunded',token=plan['token'])['status']=='refunded'
                assert php(mode,'receipt_outcome',pay=rpid)=='resolved_refunded'
                assert php(mode,'checkout_approve',hash=rh)['credit']['replayed']
                assert php(mode,'receipt_outcome',pay=rpid)=='resolved_refunded'
                assert php(mode,'sales_snapshot')==external_sales
                observed=php(mode,'success_audience_fact',definitions=[new_refund],now=int(time.time()))
                assert observed==[True],(new_refund,observed)
                cases.append(mode+'_actual_full_refund_not_service_sale')
                cases.append(mode+'_receipt_projection_resolved_original_never_reopened')
                h,pid=insert_checkout('bulk','BUY_SUB',quantity=2)
                r=php(mode,'checkout_wallet',hash=h)
                assert r['status']=='funded',r
                op=r['operation']
                for stage in ('applied','progressed','applied','completed'):step(mode,op,stage)
                assert sql(f"SELECT COUNT(*) FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}' AND state='local_recorded'")=='2'
                cases.append(mode+'_actual_bulk_checkout_draft')
                # The same real current checkout can keep one of three
                # originally allocated accounts and refund the exact rest.
                sales_before=php(mode,'sales_snapshot')
                partial_before=int(sql("SELECT COUNT(*) FROM service_operations WHERE userid=1001 AND command_kind='checkout' AND kind='BUY' AND stage='completed' AND resolution_kind='refunded'"))
                new_partial=life('current','partial_retained',partial_before+1,routes=['buy'])
                full_before=int(sql("SELECT COUNT(*) FROM service_operations WHERE userid=1001 AND command_kind='checkout' AND kind='BUY' AND stage='completed' AND resolution_kind IS NULL"))
                extra_full=life('current','completed',full_before+1,routes=['buy'])
                assert not any(f is True for f in php(mode,'success_audience_fact',definitions=[new_partial,extra_full],now=int(time.time())))
                ph,ppid=insert_checkout('sales-partial','BUY_SUB',quantity=3)
                pr=php(mode,'checkout_wallet',hash=ph);assert pr['status']=='funded',pr
                pop=pr['operation'];step(mode,pop,'applied');step(mode,pop,'progressed')
                faults.append('get_unavailable');step(mode,pop,'pending','pg_vendor_unavailable')
                assert php(mode,'sales_snapshot')==sales_before
                plan=php(mode,'resolution_preview',id=pop,decision='refunded')
                assert plan['refund']==66 and plan['retained']==1,plan
                assert php(mode,'resolve',id=pop,decision='refunded',token=plan['token'])['status']=='refunded'
                partial_sales=dict(sales_before)
                partial_sales['n']+=1;partial_sales['total']+=34
                partial_sales['wallet_count']+=1;partial_sales['wallet_total']+=34
                assert php(mode,'sales_snapshot')==partial_sales
                did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={pop}"))
                assert php(mode,'deliver',id=did)=='acknowledged'
                step(mode,pop,'completed')
                assert php(mode,'sales_snapshot')==partial_sales
                cases.append(mode+'_actual_partial_checkout_sale_uses_exact_original_refund')
                observed=php(mode,'success_audience_fact',definitions=[new_partial,extra_full],now=int(time.time()))
                assert observed[0] is True and observed[1] is not True,(new_partial,extra_full,observed)
                cases.append(mode+'_actual_checkout_lifecycle_refund_and_retained_partial')

                h,pid=insert_checkout('renew','RENEW_ACCOUNT',order=order)
                r=php(mode,'checkout_wallet',hash=h)
                assert r['status']=='funded',r
                op=r['operation']
                for stage in ('progressed','progressed','applied','completed'):step(mode,op,stage)
                cases.append(mode+'_actual_renew_checkout_draft')
                # A submitted current receipt is a financial claim, not
                # physical ownership. Supersede its original unpaid quote
                # on a verified plan change; preserve and credit late proof.
                h,pid=insert_checkout('plan-unpaid-receipt','RENEW_ACCOUNT',order=order)
                code=mode+'-supersession-coupon'
                sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','{code}','percent',20,0,1,1)")
                r=php(mode,'checkout_discount',pay=pid,code=code)
                assert r['success'] and r['price']==80,r
                h=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                assert php(mode,'checkout_manual',pay=pid,submit=True)
                prior=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={pid}"))
                assert php(mode,'subject_original',id=prior)['subject'] is not None
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={prior}")=='held'
                sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state,server_id,plan_id,order_id) VALUES ('{mode}-historical-bound',1001,'RENEW_ACCOUNT',100,UNIX_TIMESTAMP(),'processing',2,7,{order})")
                before=finance()
                markups=int(sql('SELECT COUNT(*) FROM fixture_markup'))
                r=php(mode,'plan',order=order,plan=8);assert r['success'],r
                assert int(sql('SELECT COUNT(*) FROM fixture_markup'))==markups+1
                assert sql('SELECT chat_id,message_id FROM fixture_markup ORDER BY id DESC LIMIT 1')=='9001\t222'
                markup=json.loads(sql('SELECT markup FROM fixture_markup ORDER BY id DESC LIMIT 1'))
                assert markup['inline_keyboard'][0][0]['callback_data']==f'attentionOpenCase_{pid}',markup
                assert sql(f"SELECT state FROM pays WHERE id={pid}")=='service_superseded'
                assert php(mode,'attention_receipt',pay=pid) is True
                assert sql(f"SELECT stage FROM service_operations WHERE id={prior}")=='cancelled'
                assert sql(f"SELECT state FROM pays WHERE hash_id='{mode}-historical-bound'")=='processing'
                r=php(mode,'plan',order=order,plan=7);assert r['success'],r
                assert finance()==before
                r=php(mode,'checkout_approve',hash=h)
                assert r['funding']=='request_invalidated',r
                assert sql(f"SELECT stage FROM service_operations WHERE id={prior}")=='cancelled'
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{prior}'")=='0'
                assert php(mode,'checkout_approve',hash=h)['credit']['replayed']
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={prior}")=='released'
                assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='1'
                cases.append(mode+'_discount_subject_supersession_releases_original_hold')
                cases.append(mode+'_physical_change_retires_current_draft_not_historical_receipt')
                for kind,table in [('day','increase_day'),('volume','increase_plan')]:
                    sql(f"INSERT INTO {table}(volume,price) VALUES (97,100) ON DUPLICATE KEY UPDATE price=100")
                    offer=int(sql(f"SELECT id FROM {table} WHERE volume=97 AND server_id IS NULL"))
                    typ=f"INCREASE_{kind.upper()}_{order}_{offer}"
                    h,pid=insert_checkout(kind,typ,order=order,days=97 if kind=='day' else 0,
                        volume=97 if kind=='volume' else 0,addon_kind=kind,offer=offer)
                    assert php(mode,'checkout_manual',pay=pid,submit=True)
                    r=php(mode,'checkout_approve',hash=h)
                    assert r['funding']=='funded',r
                    op=r['operation']
                    for stage in ('progressed','applied','completed'):step(mode,op,stage)
                    assert php(mode,'checkout_approve',hash=h)['credit']['replayed']
                    cases.append(mode+'_actual_scoped_'+kind+'_manual_checkout_draft')
                # Real Telegram callbacks through the current dispatch files,
                # not direct service-function-only evidence.
                def callback(suffix,typ,kind,**kw):
                    h,pid=insert_checkout(suffix,typ,**kw)
                    before=finance();wire=len(requests)
                    # Wrong customer and missing outbox key must fail without
                    # reserving the command, wallet or Native capacity.
                    php(mode,'telegram_wallet',callback='pw_'+h,sender=9002)
                    assert finance()==before and len(requests)==wire
                    php(mode,'telegram_wallet',callback='pw_'+h,missing_key=True)
                    assert finance()==before and len(requests)==wire
                    assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                    result=php(mode,'telegram_wallet',callback='pw_'+h)
                    assert result['projection'],(result,last_diagnostics)
                    assert sql(f"SELECT CONCAT(purpose,':',synced_digest IS NOT NULL) FROM payment_message_refs WHERE pay_row_id={pid} AND chat_id=1001")=='status:1'
                    op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={pid}"))
                    assert sql(f"SELECT state FROM pays WHERE id={pid}")=='paid_with_wallet'
                    assert sql(f"SELECT stage FROM service_operations WHERE id={op}")=='completed'
                    assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{op}'")=='1'
                    after=finance();native=posts()
                    php(mode,'telegram_wallet',callback='pw_'+h)
                    assert finance()==after and posts()==native
                    return op
                op=callback('cb-buy','BUY_SUB','buy')
                order_cb=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'"))
                callback('cb-custom','BUY_SUB','custom',days=10,volume=3,description=mode+'-actual-custom')
                callback('cb-renew','RENEW_ACCOUNT','renew',order=order_cb)
                for kind,table in [('day','increase_day'),('volume','increase_plan')]:
                    offer=int(sql(f"SELECT id FROM {table} WHERE volume=97 AND server_id IS NULL"))
                    callback('cb-'+kind,f"INCREASE_{kind.upper()}_{order_cb}_{offer}",kind,order=order_cb,
                        days=97 if kind=='day' else 0,volume=97 if kind=='volume' else 0,addon_kind=kind,offer=offer)
                cases.append(mode+'_five_real_wallet_callbacks_owner_schema_and_replay_fences')
                # New insufficient funds leave the actual draft usable.
                h,pid=insert_checkout('cb-low','BUY_SUB')
                wallet=int(sql('SELECT wallet FROM users WHERE userid=1001'))
                sql('UPDATE users SET wallet=0 WHERE userid=1001')
                before=finance();wire=len(requests)
                php(mode,'telegram_wallet',callback='pw_'+h)
                assert finance()==before and len(requests)==wire
                assert sql(f"SELECT CONCAT(state,':',checkout_operation_id IS NULL) FROM pays WHERE id={pid}")=='pending:1'
                assert php(mode,'checkout_manual',pay=pid,submit=True)
                r=php(mode,'checkout_approve',hash=h)
                assert r['funding']=='funded' and php(mode,'checkout_approve',hash=h)['credit']['replayed']
                for stage in ('applied','completed'):step(mode,r['operation'],stage)
                sql(f'UPDATE users SET wallet={wallet} WHERE userid=1001')
                cases.append(mode+'_actual_low_wallet_callback_switch_to_manual')
                # Names that the current Native CREATE would reject are
                # rejected at the local admission boundary, before debit.
                for i,name in enumerate(['x','ab','a--b','a__b','a-_b','a'*101]):
                    h,pid=insert_checkout('bad-name-'+str(i),'BUY_SUB',days=10,volume=3,description=name)
                    before=finance();wire=len(requests)
                    php(mode,'telegram_wallet',callback='pw_'+h)
                    assert finance()==before and len(requests)==wire
                    assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                cases.append(mode+'_invalid_native_names_never_debit_or_allocate')
                # Retired external renewal and unsupported panel: reject
                # all current wallet families without making Native calls.
                sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state,server_id,plan_id) VALUES ('{mode}-retired',1001,'RENEW_SCONFIG',100,UNIX_TIMESTAMP(),'pending',2,7)")
                pid=int(sql(f"SELECT id FROM pays WHERE hash_id='{mode}-retired'"))
                before=finance();wire=len(requests)
                assert php(mode,'retired_callback',pay=pid)==dict(modes=[False]*6,provider=False,subject=None)
                php(mode,'telegram_wallet',callback='pw_'+mode+'-retired')
                assert finance()==before and len(requests)==wire
                assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                cases.append(mode+'_retired_external_renewal_and_provider_denied')
                h,pid=insert_checkout('reject','BUY_SUB')
                assert php(mode,'checkout_manual',pay=pid,submit=True)
                op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={pid}"))
                prior=finance();before=len(requests)
                assert php(mode,'checkout_reject',pay=pid,hash=h,actor=9002,expect_error='manual_reject_stale')
                assert sql(f"SELECT state FROM pays WHERE id={pid}")=='have_sent'
                aid=int(sql(f"SELECT id FROM payment_attempts WHERE pay_row_id={pid}"))
                php(mode,'telegram_review',actor=9001,callback=f'gatewayReview_H_{aid}')
                assert sql(f"SELECT state FROM pays WHERE id={pid}")=='have_sent' and finance()==prior
                assert php(mode,'checkout_reject',pay=pid,hash=h)
                assert sql(f"SELECT CONCAT(state,':',approved_by) FROM pays WHERE id={pid}")=='declined:9001'
                assert sql(f"SELECT stage FROM service_operations WHERE id={op}")=='cancelled'
                assert sql(f"SELECT CONCAT(stage,':',provider_status) FROM payment_attempts WHERE pay_row_id={pid}")=='done:operator_rejected'
                assert php(mode,'checkout_approve',hash=h,expect_error='manual_receipt_original_unadmitted')
                assert php(mode,'checkout_reject',pay=pid,hash=h,expect_error='manual_reject_stale')
                rid=int(sql(f"SELECT id FROM payment_followup_intents WHERE pay_row_id={pid} AND stage='manual_reject'"))
                assert php(mode,'followup',id=rid,response=dict(ok=False,error_code=429,description='Too Many Requests',parameters=dict(retry_after=35)))=='pending'
                sql(f"UPDATE payment_followup_intents SET next_attempt_at=DATE_SUB(NOW(6),INTERVAL 1 SECOND) WHERE id={rid}")
                assert php(mode,'maintain_followups',limit=100).get(str(rid))=='acknowledged'
                assert sql(f"SELECT COUNT(*) FROM payment_followup_attempts WHERE intent_id={rid}")=='2'
                assert finance()==prior and len(requests)==before
                cases.append(mode+'_manual_rejection_cancels_original_and_recovers_notice_without_money')
                # Source-real operator confirmation and unknown delivery
                # recovery. Never construct an independent finance command.
                h,pid=insert_checkout('operator-redrive','BUY_SUB')
                php(mode,'telegram_wallet',callback='pw_'+h,unknown_ack=True)
                op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={pid}"))
                assert sql(f"SELECT stage FROM service_operations WHERE id={op}")=='completed'
                d=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op}"))
                part=int(sql(f"SELECT part_no FROM payment_delivery_parts WHERE intent_id={d} AND state='unknown' LIMIT 1"))
                # Pending aggregate must not hide individual unknown parts.
                original=sql(f"SELECT state FROM payment_delivery_intents WHERE id={d}")
                original_followups=sql(f"SELECT CONCAT(id,':',state) FROM payment_followup_intents WHERE service_operation_id={op}").splitlines()
                sql(f"UPDATE payment_delivery_intents SET state='pending' WHERE id={d}")
                sql(f"UPDATE payment_followup_intents SET state='pending' WHERE service_operation_id={op} AND state IN ('unknown','rejected')")
                assert php(mode,'service_attention',id=op)
                for saved in original_followups:
                    fid,state=saved.split(':')
                    sql(f"UPDATE payment_followup_intents SET state='{state}' WHERE id={fid}")
                sql(f"UPDATE payment_delivery_intents SET state='{original}' WHERE id={d}")
                cases.append(mode+'_unknown_delivery_part_visible_even_with_pending_aggregate')

                before=finance();wire=len(requests)
                def review(cb,actor=9001,**kw):
                    return php(mode,'telegram_review',actor=actor,callback=cb,**kw)
                def confirmation(r,prefix):
                    assert len(r['review'])==1 and r['review'][0]['mode']=='HTML',r
                    return next(b['callback_data'] for row in r['review'][0]['keys']['inline_keyboard']
                                for b in row if b['callback_data'].startswith(prefix))
                cb=f'attentionDeliveryC_{d}_{part}'
                assert not review(cb,actor=1001)['review']
                assert not review(cb,chat=-100123)['review']
                confirm=confirmation(review(cb),'attentionDeliveryS_')
                count=int(sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={d} AND part_no={part}"))
                assert not review(confirm,actor=1001)['review']
                assert int(sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={d} AND part_no={part}"))==count
                review(confirm)
                review(confirm)
                assert int(sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={d} AND part_no={part}"))==count+1
                assert sql(f"SELECT state FROM payment_delivery_parts WHERE intent_id={d} AND part_no={part}")=='acknowledged'
                # The same attention case can recover an original frozen
                # customer/admin report, not merely a part of the subscription.
                rid=int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND state='unknown' LIMIT 1"))
                cb=f'attentionReportC_{rid}'
                assert not review(cb,actor=1001)['review']
                confirm=confirmation(review(cb),'attentionReportS_')
                count=int(sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}"))
                review(confirm);review(confirm)
                assert int(sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}"))==count+1
                assert sql(f"SELECT state FROM payment_followup_intents WHERE id={rid}")=='acknowledged'
                assert finance()==before and len(requests)==wire
                cases.append(mode+'_actual_private_operator_delivery_and_report_confirmation_once')

                if args.section=='all':
                    resolution_cases(mode)
                    agent_referral_cases(mode)

                assert not faults and not errors,(faults,errors)
            if active & {'matrix','matrix-buy-variants'}:
                # One real source checkout, original external proof and Native
                # recovery per route/method/SQL mode. Merchant and Native
                # endpoints are owned loopback; no real payments or remote peers.
                def epoch(v):
                    return int(datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()) if isinstance(v,str) else int(v)
                def nrows(q):return int(sql(q))
                flags=dict(sellState='on',walletState='on',cartToCartState='on',
                    giftCardState='on',manualUsdtState='on',nextpay='on',zarinpal='on',
                    nowPaymentOther='on',nowPaymentWallet='on',renewAutoState='on',renewAccountState='on',
                    increaseTimeState='on',increaseVolumeState='on',agencyState='on',
                    plandelkhahState='on',gbPrice=10,dayPrice=20)
                keys=dict(bankAccount='fixture-bank',holderName='fixture-holder',
                    giftCardUrl='https://fixture.invalid/gift',
                    manualUsdtWalletBEP20='0x'+'a'*40,manualUsdtWalletERC20='0x'+'b'*40,
                    manualUsdtWalletTRC20='TNPeeaaFB7K9cmo4uQpcU32zGK8G1NYqeL',
                    manualTrxWallet='TNPeeaaFB7K9cmo4uQpcU32zGK8G1NYqeL',
                    manualUsdtRateToman='100',manualTrxRateToman='100',
                    nextpay='fixture-next',zarinpal='fixture-zarin',nowpayment='fixture-np')
                sql("UPDATE setting SET value='"+json.dumps(flags)+"' WHERE type='BOT_STATES'")
                sql("UPDATE setting SET value='"+json.dumps(keys)+"' WHERE type='PAYMENT_KEYS'")
                sql("INSERT INTO increase_day(volume,price) VALUES (7,100); INSERT INTO increase_plan(volume,price) VALUES (5,100)")
                dayoffer=nrows("SELECT id FROM increase_day WHERE volume=7 AND server_id IS NULL")
                voloffer=nrows("SELECT id FROM increase_plan WHERE volume=5 AND server_id IS NULL")
                routes=['standard','custom','renew','day','volume']
                cconfig=json.dumps(dict(routes=routes,stack=True,volume={'kind':'fixed','value':3},days={'kind':'fixed','value':2}))
                kconfig=json.dumps(dict(routes=routes,stack=True,volume={'kind':'fixed','value':1},days={'kind':'fixed','value':1}))
                sql("INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use) VALUES "
                    f"('matrix-campaign','campaign','Matrix campaign','{cconfig}','percent',20,0,-1,-1),"
                    f"('matrix-coupon','coupon','Matrix coupon','{kconfig}','amount',10,0,-1,-1)")
                ruleids=sql("SELECT id FROM discounts WHERE hash_id IN ('matrix-campaign','matrix-coupon') ORDER BY id").splitlines()
                assert len(ruleids)==2
                external={'nextpay','zarinpal','nowpayments'}
                manual={'bank_transfer','gift_card','manual_usdt','manual_trx'}
                def balance():return nrows("SELECT wallet FROM users WHERE userid=1001")
                def ledger():return nrows("SELECT COUNT(*) FROM wallet_entries")
                def counts(pid,op):
                    return (nrows(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{op}'"),
                        nrows(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{pid}'"))
                def redemption(op):
                    return sql(f"SELECT GROUP_CONCAT(state ORDER BY discount_id) FROM discount_redemptions WHERE service_operation_id={op}")
                def pause(on):
                    sql("UPDATE discounts SET is_active="+str(int(on))+" WHERE id IN ("+','.join(ruleids)+")")
                def display(pid):
                    return php(mode,'matrix_projection',pay=pid)
                for mode in modes:
                    for method,network in methods_for(args.section, modes, mode):
                        name=method+('-'+network.lower() if network else '')
                        order=None
                        selected=ROUTES[args.section]
                        for route in selected:
                            pause(True)
                            agency=route.startswith('agent-')
                            quantity=3 if route=='agent-bulk' else 1
                            initial=(100*quantity*9//10) if agency else 100
                            campaign_price=initial-initial*20//100
                            final_price=campaign_price-10
                            buy=route in ('standard','custom','agent-single','agent-bulk')
                            sql("UPDATE users SET is_agent="+str(int(agency))+",discount_percent='"+json.dumps(dict(normal=10))+"',step='none' WHERE userid=1001")
                            h=f'matrix-{mode}-{name}-{route}'
                            def create_checkout(hash_id):
                                if buy:
                                    kwargs={}
                                    if route=='custom':kwargs=dict(days=4,volume=2,description=hash_id.replace('_','-'))
                                    elif agency:kwargs=dict(agent_bought=1,quantity=quantity)
                                    pid=php(mode,'checkout_insert',hash=hash_id,type='BUY_SUB',price=initial,**kwargs)
                                    assert pid>0,(mode,name,route)
                                else:
                                    cb={'renew':f'renewAccount{order}','day':f'selectPlanDayIncrease{order}_{dayoffer}',
                                        'volume':f'increaseVolumePlan{order}_{voloffer}'}[route]
                                    rr=php(mode,'telegram_addon_quote',actor=1001,callback=cb)
                                    assert rr['messages'],(mode,name,route,rr)
                                    pid=nrows("SELECT MAX(id) FROM pays WHERE user_id=1001")
                                assert sql(f"SELECT price FROM pays WHERE id={pid}")==str(campaign_price),(mode,name,route,pid)
                                assert php(mode,'historical_checkout',pay=pid) is True,(mode,name,route,'original campaign context',pid)
                                rr=php(mode,'checkout_discount',pay=pid,code='matrix-coupon',actor=1001)
                                assert rr['success'] and rr['price']==final_price,(mode,name,route,rr)
                                assert php(mode,'historical_checkout',pay=pid) is True,(mode,name,route,'stacked coupon context',pid)
                                return pid
                            b=balance();l=ledger();nw=len(writes());np=posts()
                            if method=='wallet':
                                # Exercise one real abandoned writer per route and mode,
                                # including campaign/coupon, not a clone of a paid row.
                                abandoned=create_checkout(h+'-old')
                                identity="id,hash_id,user_id,type,plan_id,server_id,price,day,volume,order_id,request_date,draft_expires_at,agent_count,agent_bought"
                                original=sql(f"SELECT {identity} FROM pays WHERE id={abandoned}")
                                payload="COALESCE(OCTET_LENGTH(description),0)+COALESCE(OCTET_LENGTH(provider_snapshot),0)+COALESCE(OCTET_LENGTH(addon_scope_snapshot),0)+COALESCE(OCTET_LENGTH(checkout_draft_context),0)"
                                original_bytes=int(sql(f"SELECT {payload} FROM pays WHERE id={abandoned}"))
                                if route in ('day','volume'):
                                    original_scope=sql(f"SELECT HEX(addon_scope_snapshot) FROM pays WHERE id={abandoned}")
                                    original_context=sql(f"SELECT HEX(checkout_draft_context) FROM pays WHERE id={abandoned}")
                                    mutations=[
                                        "addon_scope_snapshot=JSON_REMOVE(addon_scope_snapshot,'$.native_entitlement')",
                                        "addon_scope_snapshot=JSON_SET(addon_scope_snapshot,'$.native_entitlement.expire',NULL)",
                                        "addon_scope_snapshot=JSON_SET(addon_scope_snapshot,'$.native_entitlement.quota',NULL)",
                                        "addon_scope_snapshot=JSON_SET(addon_scope_snapshot,'$.native_entitlement.observed_at',draft_expires_at+1)",
                                        "addon_scope_snapshot=JSON_SET(addon_scope_snapshot,'$.native_entitlement.quota',9223372036854775807)",
                                        "checkout_draft_context=JSON_SET(checkout_draft_context,'$.campaign.terms.config.stack',false)",
                                        "checkout_draft_context=JSON_SET(checkout_draft_context,'$.discounts[0].terms.config.stack',false)",
                                    ]
                                    # Clone the original quote, not a paid
                                    # row. Test actual expiry and cleanup of
                                    # each contradictory original separately.
                                    for n,mut in enumerate(mutations):
                                        sql(f"INSERT INTO pays(hash_id,user_id,type,plan_id,server_id,order_id,price,day,volume,description,agent_count,agent_bought,request_date,draft_expires_at,state,checkout_draft_context,provider_snapshot,addon_scope_snapshot) "
                                            f"SELECT CONCAT('invalid-',id,'-{n}'),user_id,type,plan_id,server_id,order_id,price,day,volume,description,agent_count,agent_bought,request_date,draft_expires_at,'pending',checkout_draft_context,provider_snapshot,addon_scope_snapshot FROM pays WHERE id={abandoned}")
                                        bad=nrows("SELECT MAX(id) FROM pays")
                                        sql(f"UPDATE pays SET {mut} WHERE id={bad}")
                                        original_bad=sql(f"SELECT HEX(checkout_draft_context),HEX(addon_scope_snapshot),HEX(provider_snapshot) FROM pays WHERE id={bad}")
                                        assert php(mode,'historical_checkout',pay=bad) is False,(mode,route,mut)
                                        blocked=php(mode,'historical_checkout_retention',pay=bad)
                                        assert not blocked['preview']['eligible'] and not blocked['actual']['compacted'] and blocked['preview']['reason']==blocked['actual']['reason']=='draft_evidence_unconfirmed',blocked
                                        assert sql(f"SELECT HEX(checkout_draft_context),HEX(addon_scope_snapshot),HEX(provider_snapshot) FROM pays WHERE id={bad}")==original_bad
                                    assert sql(f"SELECT HEX(addon_scope_snapshot) FROM pays WHERE id={abandoned}")==original_scope
                                    assert sql(f"SELECT HEX(checkout_draft_context) FROM pays WHERE id={abandoned}")==original_context

                                # Current mutable commercial terms cannot be used to
                                # classify the historical original.
                                pause(False)
                                result=php(mode,'historical_checkout_retention',pay=abandoned)
                                pause(True)
                                after_bytes=int(sql(f"SELECT {payload} FROM pays WHERE id={abandoned}"))
                                assert result['preview']['eligible'] and result['actual']['compacted'] and not result['repeat']['eligible'],result
                                assert original_bytes-after_bytes==result['preview']['payload_bytes']==result['actual']['payload_bytes']>0
                                assert sql(f"SELECT {identity} FROM pays WHERE id={abandoned}")==original
                                assert sql(f"SELECT state FROM pays WHERE id={abandoned}")=='expired'
                                assert nrows(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={abandoned}")==0
                                retention_metrics.append(dict(kind='abandoned_checkout',mode=mode,route=route,
                                    original_population=1,eligible_rows=1,original_bytes=original_bytes,retained_bytes=after_bytes,
                                    saved_bytes=original_bytes-after_bytes,repeat_eligible=0))
                            pid=create_checkout(h)
                            h=sql(f"SELECT hash_id FROM pays WHERE id={pid}")
                            assert (balance(),ledger(),len(writes()),posts())==(b,l,nw,np)
                            if route=='renew':
                                native(order)['used_traffic']=456
                                native(order)['expire']=int(time.time())+86400
                            oldid=native(order)['id'] if order is not None else None
                            oldquota=native(order)['data_limit'] if order is not None else 0
                            oldexpiry=epoch(native(order)['expire']) if order is not None else 0
                            if method=='wallet':
                                f=php(mode,'checkout_wallet',hash=h,actor=1001)
                                assert f['status']=='funded',f
                                op=f['operation'];pause(False)
                                assert php(mode,'checkout_wallet',hash=h,actor=1001)['status']=='already_funded'
                            elif method in manual:
                                assert php(mode,'checkout_manual',pay=pid,actor=1001,method=method,network=network,submit=True),(mode,name,route,last_diagnostics)
                                op=nrows(f"SELECT checkout_operation_id FROM pays WHERE id={pid}")
                                assert redemption(op)=='held,held',(mode,name,route,redemption(op))
                                assert balance()==b and ledger()==l
                                pause(False)
                                f=php(mode,'checkout_approve',hash=h)
                                assert f['funding']=='funded' and f['operation']==op,f
                                assert php(mode,'checkout_approve',hash=h)['credit']['replayed']
                            else:
                                ref=f'mx-{pid}';child=ref+'-child'
                                if method=='nextpay':merchant_responses['/matrix/next/issue']=(200,dict(code=-1,trans_id=ref))
                                elif method=='nowpayments':merchant_responses['/matrix/np/issue']=(200,dict(id=ref,invoice_url='https://nowpayments.io/payment/'+ref))
                                else:ref=f'fixture-addon-{pid}'
                                f=php(mode,'checkout_hosted_issue',pay=pid,actor=1001,method=method)
                                assert f['status']=='issued',(mode,name,route,f)
                                op=nrows(f"SELECT checkout_operation_id FROM pays WHERE id={pid}")
                                assert redemption(op)=='held,held' and balance()==b and ledger()==l
                                pause(False)
                                if method=='nextpay':
                                    merchant_responses['/matrix/next/verify']=(503,dict(code=0))
                                elif method=='nowpayments':
                                    payload=dict(payment_id=child,invoice_id=ref,order_id=h,price_amount=f'{final_price/100:.2f}',price_currency='usd',payment_status='finished')
                                    raw=json.dumps(payload,separators=(',',':'),sort_keys=True)
                                    assert php(mode,'matrix_hosted_ipn',raw=raw,sig=hmac.new(b'fixture-ipn',raw.encode(),hashlib.sha512).hexdigest())==200
                                    merchant_responses['/matrix/np/payment/'+child]=(503,payload);ref=child
                                unavailable=php(mode,'checkout_hosted_verify',pay=pid,actor=1001,method=method,reference=ref,fixture_unavailable=True)
                                assert unavailable['status']=='unavailable' and balance()==b and ledger()==l,(mode,name,route,unavailable)
                                assert redemption(op)=='held,held'
                                if method=='nextpay':merchant_responses['/matrix/next/verify']=(200,dict(code=0))
                                elif method=='nowpayments':merchant_responses['/matrix/np/payment/'+child]=(200,payload)
                                f=php(mode,'checkout_hosted_verify',pay=pid,actor=1001,method=method,reference=ref)
                                assert f['funding']=='funded',f
                                assert php(mode,'checkout_hosted_verify',pay=pid,actor=1001,method=method,reference=ref)['credit']['replayed']
                            assert counts(pid,op)==(1,0 if method=='wallet' else 1),(mode,name,route,counts(pid,op))
                            assert balance()==b-(final_price if method=='wallet' else 0)
                            assert redemption(op)=='consumed,consumed'
                            assert len(writes())==nw and posts()==np
                            q=json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={op}"))['request']
                            expected={'standard':(6,33),'custom':(6,7),'agent-single':(6,33),'agent-bulk':(6,33),'renew':(6,33),'day':(4,10),'volume':(9,3)}[route]
                            assert (q['price'],q['volume'],q['days'])==(final_price,*expected),(mode,name,route,q)
                            if route=='renew':
                                proof=php(mode,'subject_original',id=op)['subject']
                                assert proof is not None, (mode,name,method,route,op)
                                assert proof['entitlement']['remaining_volume']==oldquota-456,proof

                            assert not sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op}")
                            pending=display(pid)
                            assert catalog_message('payment.payment_lifecycle.progress_pending') in pending[0],(mode,name,route,pending)
                            if buy:
                                faults.append('get_unavailable')
                                step(mode,op,'pending','pg_vendor_unavailable')
                                assert posts()==np
                                retry(op);faults.append('lost_response')
                                step(mode,op,'pending','pg_vendor_unavailable')
                                assert posts()==np+1
                                retry(op);step(mode,op,'applied')
                                step(mode,op,'completed' if quantity==1 else 'progressed')
                                for ordinal in range(1,quantity):
                                    if ordinal==1:
                                        faults.append('lost_response')
                                        step(mode,op,'pending','pg_vendor_unavailable')
                                        retry(op)
                                    step(mode,op,'applied')
                                    step(mode,op,'completed' if ordinal==quantity-1 else 'progressed')
                                assert posts()==np+quantity
                                ids=list(map(int,sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}' ORDER BY ordinal").splitlines()))
                                assert len(ids)==quantity and len(set(ids))==quantity
                                assert len({native(i)['id'] for i in ids})==quantity
                                assert all(native(i)['data_limit']==expected[0]*1073741824 for i in ids)
                                assert all(abs(epoch(native(i)['expire'])-int(time.time())-expected[1]*86400)<180 for i in ids)
                                assert nrows(f"SELECT SUM(o.amount) FROM orders_list o JOIN service_effects e ON e.order_id=o.id WHERE e.source_kind='service_operation' AND e.source_ref='{op}'")==final_price
                                order=ids[0]
                            else:
                                step(mode,op,'progressed')
                                if route=='renew':step(mode,op,'progressed')
                                faults.append('modify_lost')
                                step(mode,op,'pending','pg_vendor_unavailable')
                                retry(op);step(mode,op,'applied');step(mode,op,'completed')
                                assert native(order)['id']==oldid
                                assert [v[0] for v in writes()[nw:]]==(['RESET','PUT'] if route=='renew' else ['PUT']),(mode,name,route,writes()[nw:])
                                if route=='renew':
                                    assert native(order)['data_limit']==6*1073741824 and native(order)['used_traffic']==0
                                    assert abs(epoch(native(order)['expire'])-int(time.time())-33*86400)<180
                                else:
                                    assert native(order)['data_limit']==oldquota+expected[0]*1073741824
                                    assert epoch(native(order)['expire'])==oldexpiry+expected[1]*86400
                            assert sql(f"SELECT stage FROM service_operations WHERE id={op}")=='completed'
                            assert counts(pid,op)==(1,0 if method=='wallet' else 1)
                            assert balance()==b-(final_price if method=='wallet' else 0)
                            undelivered=display(pid)
                            assert catalog_message('payment.payment_lifecycle.progress_delivery_unconfirmed') in undelivered[0],(mode,name,route,undelivered)
                            deliveries=list(map(int,sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op} ORDER BY ordinal").splitlines()))
                            assert len(deliveries)==quantity
                            for d in deliveries:
                                assert php(mode,'deliver',id=d)=='acknowledged',(mode,name,route)
                                sent=nrows(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={d}")
                                assert php(mode,'deliver',id=d)=='acknowledged'
                                assert nrows(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={d}")==sent
                            if not buy:
                                markup=json.loads(sql(f"SELECT keys_json FROM fixture_telegram WHERE intent_id={d}"))
                                assert sum(b.get('callback_data')==f'orderDetails{order}_open' for row in markup['inline_keyboard'] for b in row)==1,(mode,name,route,markup)
                            assert not faults and not errors,(faults,errors)
                            complete=display(pid)
                            assert catalog_message('payment.payment_lifecycle.progress_completed') in complete[0],(mode,name,route,complete)
                            cases.append(f'{mode}_matrix_{name}_{route}')
                            print('PASS',cases[-1],flush=True)
            if 'catalogue-migration' in active:
                # The entire original lifecycle is written by the published
                # v0.13.5 runtime on its exact schema. All runtime invocations
                # are synchronous; no worker or inbound writer runs during
                # snapshot/DDL. The peer remains the same physical instance.
                from plan_282_schema_plan import statements as plan_statements
                mode='strict'
                assert modes==('strict',),modes
                sql("""UPDATE users SET step='none',wallet=50000,is_agent=0 WHERE userid IN (1001,9002);
                    UPDATE setting SET value='{"sellState":"on","walletState":"on","cartToCartState":"on","renewAccountState":"on","renewAutoState":"on","agencyState":"off","remark":"digits"}' WHERE type='BOT_STATES';
                    INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('migration-original-coupon','percent',20,0,4,-1)""")
                def create_old(label,actor=1001,coupon=False):
                    h='old-'+label
                    p=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=100,actor=actor,quantity=0)
                    assert p>0,(label,p)
                    if coupon:
                        r=php(mode,'checkout_discount',pay=p,code='migration-original-coupon',actor=actor)
                        assert r['success'] and r['price']==80,r
                        h=r['view']['pay']['hash_id']
                    assert php(mode,'historical_checkout',pay=p) is True
                    return p,h
                def finish(op):
                    for i in range(5):
                        r=php(mode,'step',id=op)
                        assert r['status'] in ('progressed','applied','completed'),r
                        if r['status']=='completed':return
                    raise AssertionError(('migration_incomplete',op))
                paid,paid_hash=create_old('completed',coupon=True)
                assert php(mode,'checkout_manual',pay=paid,submit=True,original_caption=True)
                paid_op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={paid}"))
                result=php(mode,'checkout_approve',hash=paid_hash)
                assert result['funding']=='funded' and result['operation']==paid_op,result
                finish(paid_op)
                did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={paid_op}"))
                assert php(mode,'deliver',id=did)=='acknowledged'
                # Age just the real synthetic delivery and its source, as in
                # existing retention coverage. Original hashes are untouched.
                sql(f"UPDATE service_operations SET updated_at=updated_at-INTERVAL 100 DAY,resolved_at=resolved_at-INTERVAL 100 DAY WHERE id={paid_op}; "
                    f"UPDATE payment_delivery_intents SET created_at=created_at-INTERVAL 100 DAY,updated_at=updated_at-INTERVAL 100 DAY,dispatched_at=dispatched_at-INTERVAL 100 DAY,acknowledged_at=acknowledged_at-INTERVAL 100 DAY WHERE id={did}; "
                    f"UPDATE payment_delivery_attempts SET started_at=started_at-INTERVAL 100 DAY,finished_at=finished_at-INTERVAL 100 DAY WHERE intent_id={did}")
                r=php(mode,'delivery_retention')
                assert int(r['preview']['preview_eligible'])==int(r['done']['processed_count'])==1,r
                assert sql(f"SELECT sealed_payload FROM payment_delivery_intents WHERE id={did}").startswith('achdr1:achpe1:')
                history=php(mode,'delivery_historical',id=paid_op)
                assert history['delivered'],history
                awaiting,await_hash=create_old('awaiting',coupon=True)
                assert php(mode,'checkout_manual',pay=awaiting,submit=True,original_caption=True)
                await_op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={awaiting}"))
                assert sql(f"SELECT stage FROM service_operations WHERE id={await_op}")=='awaiting_funds'
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={await_op}")=='held'
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={paid_op}")=='consumed'
                unissued,unissued_hash=create_old('unissued',actor=9002)
                assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={unissued}")=='1'
                old_quote=php(mode,'original_receipt_quote',pay=awaiting,mode='standard')
                assert (old_quote['days'],old_quote['volume'],old_quote['price'])==(30,2,80)
                old_caption=php(mode,'original_staff_caption',pay=awaiting,mode='standard')
                assert '30 روز' in old_caption and '2 گیگ' in old_caption,old_caption
                # Compare every original table except the one whose
                # representation changes. Add exact binary JSON/evidence
                # readback in addition to MariaDB table checksums.
                tables=sql('SHOW TABLES').splitlines()
                protected=[t for t in tables if t!='server_plans']
                checksum_query='CHECKSUM TABLE '+','.join(protected)
                def checks(db=DB):
                    return [row.split('\t')[-1] for row in owned.sql_command(work,env,checksum_query,db).strip().splitlines()]
                before=checks()
                quote_query="SELECT id,HEX(quote_payload),quote_sha256 FROM service_operations ORDER BY id"
                pay_query="SELECT id,hash_id,price,HEX(checkout_draft_context),HEX(provider_snapshot) FROM pays ORDER BY id"
                proof_query="SELECT id,pay_row_id,wallet_invoice_sha256,HEX(evidence_profile) FROM payment_attempts ORDER BY id"
                delivery_query="SELECT id,HEX(sealed_payload),payload_sha256,source_digest FROM payment_delivery_intents ORDER BY id"
                originals=[sql(q) for q in (quote_query,pay_query,proof_query,delivery_query)]
                catalog_query="SELECT id,catid,server_id,HEX(title),price,HEX(descr),active,date,provider_group_ids FROM server_plans ORDER BY id"
                catalogue=sql(catalog_query)
                old_units=sql("SELECT id,days,volume FROM server_plans ORDER BY id")
                backup=work/'catalogue-before.sql'
                with backup.open('wb') as f:
                    subprocess.run(['mariadb-dump','--no-defaults','--socket='+str(work/'mysql.sock'),'-uroot','--single-transaction','--skip-lock-tables',DB],
                        env=env,stdout=f,stderr=subprocess.PIPE,check=True,timeout=60)
                backup_digest=hashlib.sha256(backup.read_bytes()).hexdigest()
                restored='fixture_catalogue_recovery'
                def restore():
                    sql('CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
                    assert hashlib.sha256(backup.read_bytes()).hexdigest()==backup_digest
                    with backup.open('rb') as f:
                        subprocess.run(['mariadb','--no-defaults','--socket='+str(work/'mysql.sock'),'-uroot',restored],
                            env=env,stdin=f,capture_output=True,check=True,timeout=60)
                    assert checks(restored)==before
                    assert owned.sql_command(work,env,catalog_query,restored).strip()==catalogue
                    assert owned.sql_command(work,env,"SELECT id,days,volume FROM server_plans ORDER BY id",restored).strip()==old_units
                restore()
                # Interruption after autocommitted additive DDL: do not run
                # either runtime on the partial schema; restore the fenced
                # original backup, then verify old runtime readability.
                for statement in plan_statements()[:2]:
                    r=subprocess.run(client[:-1]+[restored],input=statement,text=True,env=env,capture_output=True,timeout=30)
                    assert r.returncode==0,r.stderr
                assert owned.sql_command(work,env,"SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='server_plans' AND COLUMN_NAME IN ('days','volume','duration_seconds','volume_bytes')",restored).strip()=='4'
                assert checks(restored)==before
                sql('DROP DATABASE '+restored)
                restore()
                assert php(mode,'original_receipt_quote',pay=awaiting,mode='standard',fixture_db=restored)==old_quote
                sql('DROP DATABASE '+restored)
                cases.append(mode+'_published_catalogue_backup_restore_and_interrupted_transition')
                # Apply the exact shipped SQL in order on the fenced
                # original DB, without --force or any data rewrite.
                for statement in plan_statements():sql(statement)
                assert checks()==before
                assert [sql(q) for q in (quote_query,pay_query,proof_query,delivery_query)]==originals
                assert sql(catalog_query)==catalogue
                assert sql("SELECT COUNT(*) FROM server_plans WHERE duration_seconds=2592000 AND volume_bytes=2147483648")=='4'
                from message_281_schema_plan import statements as message_transition
                for statement in message_transition():sql(statement)
                # The earlier catalogue proof is complete above. Transition
                # the original payment representation before current replay,
                # using the same fixture key and reviewed DML/DDL as the
                # dedicated payment migration suite.
                migration_env={**env,'ACHBOT_MIGRATION_DB_NAME':DB,'ACHBOT_MIGRATION_DB_USER':'root',
                    'ACHBOT_MIGRATION_DB_PASSWORD':'','ACHBOT_MIGRATION_DB_SOCKET':str(work/'mysql.sock'),
                    'ACHBOT_MIGRATION_WEBHOOK_SECRET':env.get('ACHBOT_FIXTURE_EVIDENCE_KEY','SyntheticServiceDeliveryKey_2026')}
                def payment_migrate(mode,*extra):
                    result=subprocess.run(['php',str(ROOT/'tools/payment_storage_migrate.php'),mode,*extra],
                        env=migration_env,text=True,capture_output=True,timeout=60)
                    assert result.returncode==0,(result.stdout,result.stderr)
                    return json.loads(result.stdout)
                payment_preview=payment_migrate('preview')
                assert payment_migrate('apply',payment_preview['plan_sha256'])['status']=='PASS'
                from payment_281_schema_plan import statements as payment_transition
                for statement in payment_transition():sql(statement)
                assert [sql(q) for q in (quote_query,pay_query,proof_query,delivery_query)]==originals
                from legacy_281_schema_plan import statements as retire_legacy
                for statement in retire_legacy():sql(statement)
                # The current finalizer requires the actual adjacent
                # release-owned success/consent/stage schema. Rehearse it
                # before switching the historical source fixture to ROOT.
                service_columns=owned.surviving_table_columns(work,env,DB,'service_operations',set())
                prior_service=owned.table_value_projection(work,env,DB,'service_operations',service_columns)
                owned.apply_current_adjacent_migration(work,env,DB)
                assert owned.table_value_projection(work,env,DB,'service_operations',service_columns)==prior_service
                assert sql(f"SELECT IFNULL(successful_at_us,'NULL') FROM service_operations WHERE id={paid_op}")=='NULL'
                execution_root=ROOT
                assert php(mode,'historical_checkout',pay=unissued) is True
                assert php(mode,'original_receipt_quote',pay=awaiting,mode='standard')==old_quote
                assert php(mode,'original_staff_caption',pay=awaiting,mode='standard')==old_caption
                assert php(mode,'delivery_historical',id=paid_op)==history
                n=posts();wire=sql('SELECT COUNT(*) FROM fixture_telegram');money=finance()
                assert php(mode,'deliver',id=did)=='acknowledged'
                assert php(mode,'checkout_approve',hash=paid_hash)['credit']['replayed']
                assert posts()==n and sql('SELECT COUNT(*) FROM fixture_telegram')==wire and finance()==money
                assert [sql(q) for q in (quote_query,pay_query,proof_query,delivery_query)]==originals
                # The awaiting-funds old invoice and old unissued draft
                # remain actionable. Reuse original identity and terms.
                r=php(mode,'checkout_approve',hash=await_hash)
                assert r['funding']=='funded' and r['operation']==await_op,r
                finish(await_op)
                assert int(sql(f"SELECT successful_at_us FROM service_operations WHERE id={await_op}"))>0
                assert sql(f"SELECT IFNULL(successful_at_us,'NULL') FROM service_operations WHERE id={paid_op}")=='NULL'
                assert php(mode,'checkout_approve',hash=await_hash)['credit']['replayed']
                assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={await_op}")=='consumed'
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{await_op}'")=='1'
                assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{awaiting}'")=='1'
                r=php(mode,'checkout_wallet',hash=unissued_hash,actor=9002)
                assert r['status']=='funded',r
                old_draft_op=r['operation'];finish(old_draft_op)
                assert php(mode,'checkout_wallet',hash=unissued_hash,actor=9002)['status']=='already_funded'
                assert sql(f"SELECT COUNT(*) FROM service_effects WHERE source_kind='service_operation' AND source_ref IN ('{await_op}','{old_draft_op}') AND requested_bytes=2147483648")=='2'
                assert posts()==n+2
                for op in (await_op,old_draft_op):
                    order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'"))
                    peer=native(order)
                    assert peer['data_limit']==2147483648
                    assert abs(int(datetime.fromisoformat(peer['expire'].replace('Z','+00:00')).timestamp())-int(time.time())-2592000)<180
                assert sql(f"SELECT HEX(quote_payload),quote_sha256 FROM service_operations WHERE id={await_op}")==originals[0].splitlines()[1].split('\t',1)[1]
                assert sql("SELECT userid,wallet FROM users WHERE userid IN (1001,9002) ORDER BY userid")=='1001\t50000\n9002\t49900'
                cases.append(mode+'_published_catalogue_original_financial_native_delivery_replay')
                new=php(mode,'plan_wizard_exact',title='Migrated exact plan')
                ident=new['id'];h='new-exact-after-migration'
                p=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=100,plan=ident)
                assert p>0 and php(mode,'historical_checkout',pay=p) is True
                r=php(mode,'checkout_wallet',hash=h)
                assert r['status']=='funded',r
                op=r['operation'];finish(op)
                quote=json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={op}"))['request']
                assert (quote['days'],quote['volume'],quote['price'])==('s:43200','b:524288000',100)
                assert sql(f"SELECT requested_bytes FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'")=='524288000'
                assert posts()==n+3
                order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'"))
                peer=native(order)
                assert peer['data_limit']==524288000
                assert abs(int(datetime.fromisoformat(peer['expire'].replace('Z','+00:00')).timestamp())-int(time.time())-43200)<180
                assert not faults and not errors,(faults,errors)
                cases.append(mode+'_published_catalogue_new_exact_checkout_after_migration')
            if 'commerce' in active:
                # Original zero-price commercial checkout, through actual
                # reservation, Native execution, order, delivery and reports.
                for mode in modes:
                    sql("""DELETE FROM setting WHERE type='BOT_STATES'; INSERT INTO setting(type,value) VALUES ('BOT_STATES','{"sellState":"on","agencyState":"on","walletState":"off"}')""")
                    sql("""UPDATE users SET is_agent=1,discount_percent='{"normal":100}',step='none' WHERE userid=9002; UPDATE users SET step='none' WHERE userid=9001; UPDATE server_info SET ucount=100,state=1,active=1 WHERE id=2; UPDATE server_plans SET price=100,active=1 WHERE id=7""")
                    for label,uid,qty,agent in [('ordinary-agent',9002,1,0),('agent-single',9002,1,1),('agent-bulk',9002,3,1),('primary',9001,1,0)]:
                        h=mode+'-zero-commercial-'+label
                        name='zerocommercial'+str(uid)+(('1' if mode=='strict' else '2'))
                        manual=qty==1
                        if label=='primary':name+='9'
                        if label=='ordinary-agent':name+='8'
                        before=sql(f"SELECT wallet,freetrial FROM users WHERE userid={uid}")
                        ledger=sql("SELECT COUNT(*) FROM wallet_entries")
                        capacity=int(sql("SELECT ucount FROM server_info WHERE id=2"))
                        pid=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=0,actor=uid,quantity=qty,agent_bought=agent,description=name if manual else '',naming_mode='manual' if manual else 'digits')
                        assert pid>0,(mode,label,pid)
                        r=php(mode,'checkout_wallet',hash=h,actor=uid);assert r['status']=='funded',r
                        op=r['operation'];n=posts()
                        for i in range(qty):
                            step(mode,op,'applied')
                            step(mode,op,'completed' if i==qty-1 else 'progressed')
                        assert posts()==n+qty
                        assert sql(f"SELECT COUNT(*) FROM service_effects e JOIN orders_list o ON o.id=e.order_id WHERE e.source_kind='service_operation' AND e.source_ref='{op}' AND e.state='local_recorded' AND o.userid={uid} AND o.amount=0")==str(qty)
                        if manual:
                            assert sql(f"SELECT remote_username FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'")==name
                        assert sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={op}")=='1'
                        assert sql(f"SELECT wallet,freetrial FROM users WHERE userid={uid}")==before
                        assert sql("SELECT COUNT(*) FROM wallet_entries")==ledger
                        assert int(sql("SELECT ucount FROM server_info WHERE id=2"))==capacity-qty
                        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
                        deliveries=sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op} ORDER BY id").splitlines()
                        assert len(deliveries)==qty
                        for did in deliveries:
                            assert php(mode,'deliver',id=int(did))=='acknowledged'
                        for role in ('service_admin','service_channel'):
                            ids=sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND stage='service_completed' AND role='{role}'").splitlines()
                            assert len(ids)==1,(role,ids)
                            assert php(mode,'followup',id=int(ids[0]))=='acknowledged'
                        assert php(mode,'checkout_wallet',hash=h,actor=uid)['status']=='already_funded'
                        assert posts()==n+qty and sql("SELECT COUNT(*) FROM wallet_entries")==ledger
                        for linked in sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'").splitlines():
                            assert php(mode,'commercial_plan',order=int(linked))==dict(origin=True,choose=True,paid=True)
                        if label=='ordinary-agent':
                            ordinary_zero=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'"))
                    cases.append(mode+'_zero_commercial_actual_checkout_native_delivery_reports')
                    # Real add-on checkout route uses the active representative
                    # entitlement regardless of the original order flag.
                    oid=int(sql("SELECT MAX(id) FROM orders_list WHERE userid=9002"))
                    sql("""UPDATE setting SET value='{"agencyState":"on","walletState":"on","cartToCartState":"on","sellState":"on","renewAccountState":"on","increaseTimeState":"on","increaseVolumeState":"on","plandelkhahState":"on","gbPrice":10,"dayPrice":20}' WHERE type='BOT_STATES'""")
                    sql("""UPDATE users SET is_agent=1,discount_percent='{"normal":25}',step='none' WHERE userid=9002""")
                    for flag in (0,1):
                        sql(f"UPDATE orders_list SET agent_bought={flag} WHERE id={oid}")
                        for table,prefix in [('increase_day','selectPlanDayIncrease'),('increase_plan','increaseVolumePlan')]:
                            sql(f"INSERT INTO {table}(volume,price) VALUES (97,100) ON DUPLICATE KEY UPDATE price=100")
                            offer=int(sql(f"SELECT id FROM {table} WHERE volume=97 AND server_id IS NULL"))
                            before=int(sql("SELECT COUNT(*) FROM pays"))
                            r=php(mode,'telegram_addon_quote',actor=9002,callback=f'{prefix}{oid}_{offer}')
                            assert r['messages'] and int(sql("SELECT COUNT(*) FROM pays"))==before+1,r
                            assert sql("SELECT price FROM pays WHERE user_id=9002 ORDER BY id DESC LIMIT 1")=='75',r
                    sql("UPDATE users SET is_agent=0 WHERE userid=9002")
                    before=sql("SELECT COUNT(*) FROM pays")
                    assert php(mode,'checkout_insert',hash=mode+'-stale-agency-price',type='BUY_SUB',price=75,actor=9002,
                               pricing_policy={'active':True,'percent':25},
                               expect_diagnostic={'event':'achbot.finance.draft_creation_deferred','actor_id':9002,
                                   'server_id':2,'reason':'draft_agency_pricing_changed','class':'DomainException'})==0
                    assert sql("SELECT COUNT(*) FROM pays")==before
                    # A real duplicate-key failure keeps the numeric SQL
                    # cause in strict and non-strict modes without the hash.
                    existing=mode+'-duplicate-diagnostic-fixture'
                    assert php(mode,'checkout_insert',hash=existing,type='BUY_SUB',price=100,actor=9002)>0
                    before=sql("SELECT COUNT(*) FROM pays")
                    assert php(mode,'checkout_insert',hash=existing,type='BUY_SUB',price=100,actor=9002,
                               expect_diagnostic={'event':'achbot.finance.draft_creation_deferred','actor_id':9002,
                                   'sql_errno':1062,'reason':'internal_database_exception' if mode=='strict' else 'draft_insert_failed'})==0
                    assert sql("SELECT COUNT(*) FROM pays")==before
                    for table,prefix in [('increase_day','selectPlanDayIncrease'),('increase_plan','increaseVolumePlan')]:
                        offer=int(sql(f"SELECT id FROM {table} WHERE volume=97 AND server_id IS NULL"))
                        r=php(mode,'telegram_addon_quote',actor=9002,callback=f'{prefix}{oid}_{offer}')
                        assert r['messages'] and sql("SELECT price FROM pays WHERE user_id=9002 ORDER BY id DESC LIMIT 1")=='100',r
                    cases.append(mode+'_actual_addon_current_agency_pricing_and_draft_guard')
                    # Source-real positive ADD_TIME/ADD_VOLUME with the
                    # owned PasarGuard peer; no finance or merchant effects.
                    saved_states=sql("SELECT value FROM setting WHERE type='BOT_STATES'")
                    saved_keys=sql("SELECT value FROM setting WHERE type='PAYMENT_KEYS'").splitlines()
                    assert len(saved_keys)<=1
                    sql("DELETE FROM setting WHERE type='PAYMENT_KEYS'; INSERT INTO setting(type,value) VALUES ('PAYMENT_KEYS','{}')")
                    base_keys={'bankAccount':'fixture-bank','holderName':'fixture-holder'}
                    methods=[
                        ('walletState','wallet',{}),
                        ('cartToCartState','bank_transfer',{}),
                        ('giftCardState','gift_card',{'giftCardUrl':'https://fixture.invalid/gift'}),
                        ('manualUsdtState','manual_usdt',{'manualUsdtWalletBEP20':'0x'+'a'*40,'manualUsdtRateToman':'1000'}),
                        ('manualUsdtState','manual_trx',{'manualTrxWallet':'T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb','manualTrxRateToman':'1000'}),
                        ('zarinpal','zarinpal',{'zarinpal':'fixture-merchant'}),
                        ('nextpay','nextpay',{'nextpay':'fixture-merchant'}),
                        ('nowPaymentOther','nowpayments',{'nowpayment':'fixture-merchant','manualUsdtRateToman':'1000'}),
                    ]
                    def addon_state(**flags):
                        state=dict(sellState='on',agencyState='on',increaseTimeState='on',increaseVolumeState='on',walletState='off')
                        state.update(flags)
                        sql("UPDATE setting SET value="+sql_value(canonical_override(state))+" WHERE type='BOT_STATES'")
                    def addon_keys(keys):
                        sql("UPDATE setting SET value='"+json.dumps(keys)+"' WHERE type='PAYMENT_KEYS'")
                    def assert_addon_methods(expected,**configuration):
                        for table,route in [('increase_day','selectPlanDayIncrease'),('increase_plan','increaseVolumePlan')]:
                            offer=sql(f"SELECT id FROM {table} WHERE volume=97 AND server_id IS NULL")
                            before=finance()
                            count=int(sql("SELECT COUNT(*) FROM pays"))
                            attempts=sql("SELECT COUNT(*) FROM payment_attempts")
                            operations=sql("SELECT COUNT(*) FROM service_operations")
                            rr=php(mode,'telegram_addon_quote',actor=9002,callback=f'{route}{oid}_{offer}',**configuration)
                            assert rr['messages'] and int(sql("SELECT COUNT(*) FROM pays"))==count+1,rr
                            h,price=sql("SELECT hash_id,price FROM pays WHERE user_id=9002 ORDER BY id DESC LIMIT 1").split('\t')
                            assert price=='100',rr
                            assert 'مبلغ: 100 تومان' in rr['messages'][-1]['text'],rr
                            actual=set();cancel=False;coupon=False
                            for row in rr['messages'][-1]['keys']['inline_keyboard']:
                                for b in row:
                                    cb=b.get('callback_data','');url=b.get('url','')
                                    if cb=='dc_'+h:cancel=True
                                    elif cb=='dsc_'+h:coupon=True
                                    elif cb=='pw_'+h:actual.add('wallet')
                                    elif cb=='pm_b_'+h:actual.add('bank_transfer')
                                    elif cb=='pm_g_'+h:actual.add('gift_card')
                                    elif cb=='mcm_'+h:actual.add('crypto')
                                    else:
                                        urls={f'https://bot.fixture.invalid/pay/checkout.php?{flag}&hash_id={h}':m for flag,m in [('nowpayment','nowpayments'),('zarinpal','zarinpal'),('nextpay','nextpay')]}
                                        assert url in urls,(b,rr)
                                        actual.add(urls[url])
                            assert cancel and coupon and actual==expected,(mode,route,expected,actual,rr)
                            assert sql(f"SELECT COUNT(*) FROM payment_message_refs r JOIN pays p ON p.id=r.pay_row_id WHERE p.hash_id='{h}' AND r.chat_id=9002 AND r.purpose='selector' AND r.retired_reason IS NULL")=='1'
                            assert finance()==before
                            assert sql("SELECT COUNT(*) FROM payment_attempts")==attempts and sql("SELECT COUNT(*) FROM service_operations")==operations
                    for flag,method,keys in methods:
                        addon_keys(base_keys|keys)
                        addon_state(**{flag:'on'})
                        assert_addon_methods({'crypto' if method in ('manual_usdt','manual_trx') else method})
                    addon_state(nowPaymentWallet='on')
                    assert_addon_methods(set())
                    addon_state(zarinpal='on',nextpay='on',nowPaymentOther='on')
                    addon_keys(base_keys)
                    assert_addon_methods(set(),stale_keys={'zarinpal':'stale','nextpay':'stale','nowpayment':'stale','manualUsdtRateToman':'1000'})
                    addon_state(nowPaymentOther='on')
                    addon_keys(base_keys|methods[-1][2])
                    assert_addon_methods(set(),ipn_secret='')
                    assert_addon_methods(set(),settlement_policy={'outcome_currency':'usdttrc20','minimum_outcome_per_usd':'0'})
                    assert_addon_methods({'nowpayments'},settlement_policy={'outcome_currency':'usdttrc20','minimum_outcome_per_usd':'0.8'})
                    addon_keys(base_keys|{'nowpayment':'fixture-merchant','manualUsdtRateToman':'1000000000'})
                    assert_addon_methods(set())
                    for index,denied,allowed in [(4,'manual_trx','manual_usdt'),(3,'manual_usdt','manual_trx')]:
                        addon_keys(base_keys|methods[index][2])
                        addon_state(manualUsdtState='on',gatewayAudience={denied:'off',allowed:'all'})
                        assert_addon_methods(set())
                    sql("UPDATE setting SET value='"+saved_states+"' WHERE type='BOT_STATES'; DELETE FROM setting WHERE type='PAYMENT_KEYS'")
                    if saved_keys:
                        addon_keys_value=saved_keys[0].replace("'","''")
                        sql("INSERT INTO setting(type,value) VALUES ('PAYMENT_KEYS','"+addon_keys_value+"')")
                    cases.append(mode+'_positive_addons_shared_configured_method_eligibility')
                    # #240: genuine admin routes after noncanonical direct SQL.
                    sql("INSERT INTO users(userid,name,username,wallet,date,isAdmin,first_start) VALUES (9011,'Fixture manager','fixture_manager',0,'1700000000',1,'sent'); INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9011','manager')")
                    admin_seq=200000
                    def admin_call(actor=9001,callback='',text='',**kwargs):
                        nonlocal admin_seq
                        admin_seq+=1
                        return php(mode,'addon_admin',actor=actor,callback=callback,text=text,update_id=admin_seq,**kwargs)
                    def button(reply,prefix):
                        choices=[b['callback_data'] for m in reply['messages'] for row in (m['keys'] or {}).get('inline_keyboard',[]) for b in row if b.get('callback_data','').startswith(prefix)]
                        assert len(choices)==1,(prefix,choices,reply)
                        return choices[0]
                    def groups_editor(kind,actor=9001,edit=None,server=2):
                        tag='Day' if kind=='day' else 'Volume'
                        screen='dayPlanSettings' if kind=='day' else 'volumePlanSettings'
                        start='addNew'+tag+'Plan'
                        if edit is not None:
                            start=button(admin_call(actor,callback=screen),'addonEditScope'+tag+str(edit)+'_')
                        r=admin_call(actor,callback=start)
                        r=admin_call(actor,callback=button(r,'addonScopeGroups_'))
                        r=admin_call(actor,callback=button(r,'addonPickServer'+str(server)+'_'))
                        assert r['step']=='addon:groups',r
                        return admin_call(actor,text='1,2')
                    cancel=subprocess.check_output(['php','-r','require "messages/loader.php"; echo achbotMessage("legacy_buttons.cancel");'],cwd=ROOT,text=True)
                    def during_direct_edit(statement, action):
                        # Commit an actual conflicting direct edit only after
                        # the application is observed waiting on its DB lock.
                        proc=subprocess.Popen(client+['--unbuffered'],stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,
                            encoding='utf-8',env=env)
                        try:
                            proc.stdin.write("START TRANSACTION; "+statement+"; SELECT 'ready';\n")
                            proc.stdin.flush()
                            assert proc.stdout.readline().strip()=='ready'
                            with ThreadPoolExecutor(max_workers=1) as pool:
                                f=pool.submit(action)
                                try:
                                    deadline=time.monotonic()+8
                                    waiting=False
                                    # InnoDB information-schema lock snapshots are cached.
                                    time.sleep(.3)
                                    while time.monotonic()<deadline and not f.done():
                                        if int(sql("SELECT COUNT(*) FROM information_schema.INNODB_LOCK_WAITS")):
                                            waiting=True;break
                                        time.sleep(.3)
                                    assert waiting and not f.done(),('expected scoped lock wait',f.result() if f.done() else sql('SHOW FULL PROCESSLIST'))
                                finally:
                                    proc.stdin.write("COMMIT; SELECT 'done';\n");proc.stdin.flush()
                                    assert proc.stdout.readline().strip()=='done'
                                return f.result()
                        finally:
                            proc.stdin.close()
                            proc.wait(timeout=5)
                            assert proc.returncode==0,proc.stderr.read()
                    def rejected(r):
                        assert r['messages'] and all(not m['text'].startswith('✅') for m in r['messages']),r
                        assert r['step']!='none',r
                    for kind,table,tag,qtyfield in [('day','increase_day','Day','Day'),('volume','increase_plan','Volume','Volume')]:
                        screen=kind+'PlanSettings'
                        def add(q,scope,price=100,server=2):
                            scope_sql='NULL' if scope is None else "'"+scope+"'"
                            sql(f"INSERT INTO {table}(volume,price,server_id,group_ids) VALUES ({q},{price},{server},{scope_sql})")
                            return int(sql(f"SELECT MAX(id) FROM {table}"))
                        orig=add(73,'[2,1,1]');source=add(74,'[1,2]');other=add(73,None)
                        before=sql(f"SELECT id,volume,price,server_id,group_ids FROM {table} ORDER BY id")
                        assert groups_editor(kind)['step']=='addon:units'
                        rejected(admin_call(text='73-200',expect_diagnostic={'event':'achbot.addon.admin_write_deferred','reason':'addon_admin_duplicate_scope'}))
                        assert sql(f"SELECT id,volume,price,server_id,group_ids FROM {table} ORDER BY id")==before
                        admin_call(text=cancel)
                        rejected(groups_editor(kind,edit=other))
                        assert sql(f"SELECT id,volume,price,server_id,group_ids FROM {table} ORDER BY id")==before
                        admin_call(text=cancel)
                        r=admin_call(callback=button(admin_call(callback=screen),'change'+tag+'Plan'+qtyfield+str(source)+'_'))
                        assert r['step'].startswith('change')
                        rejected(admin_call(text='73',expect_diagnostic={'event':'achbot.addon.admin_write_deferred','reason':'addon_admin_duplicate_scope'}))
                        assert sql(f"SELECT volume FROM {table} WHERE id={source}")=='74'
                        assert admin_call(text='74')['step']=='none'
                        assert groups_editor(kind,edit=other,server=3)['step']=='none'
                        assert sql(f"SELECT server_id FROM {table} WHERE id={other}")=='3'
                        duplicate=add(73,'[1,2]')
                        admin_call(callback=button(admin_call(callback=screen),'change'+tag+'Plan'+qtyfield+str(duplicate)+'_'))
                        assert admin_call(text='75')['step']=='none'
                        assert sql(f"SELECT volume FROM {table} WHERE id={duplicate}")=='75'
                        for actor in (9001,9011):
                            assert groups_editor(kind,actor=actor)['step']=='addon:units'
                        admin_seq+=2
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            outcomes=list(pool.map(lambda pair:php(mode,'addon_admin',actor=pair[0],text='76-100',update_id=pair[1],read_committed=True),[(9001,admin_seq-1),(9011,admin_seq)]))
                        assert sql(f"SELECT COUNT(*) FROM {table} WHERE volume=76 AND server_id=2")=='1',outcomes
                        assert sum(o['step']=='none' for o in outcomes)==1,outcomes
                        for actor,o in zip((9001,9011),outcomes):
                            if o['step']!='none':rejected(o);admin_call(actor,text=cancel)
                        assert groups_editor(kind)['step']=='addon:units'
                        admin_seq+=1
                        r=during_direct_edit(f"INSERT INTO {table}(volume,price,server_id,group_ids) VALUES (77,100,2,'[2,1,1]')",
                            lambda:php(mode,'addon_admin',actor=9001,text='77-200',update_id=admin_seq,read_committed=True,
                                expect_diagnostic={'event':'achbot.addon.admin_write_deferred','reason':'addon_admin_duplicate_scope'}))
                        rejected(r)
                        assert sql(f"SELECT COUNT(*) FROM {table} WHERE volume=77")=='1'
                        admin_call(text=cancel)
                        sql(f"DELETE FROM {table} WHERE id IN ({orig},{source},{other},{duplicate}) OR volume IN (76,77)")
                    cases.append(mode+'_addon_admin_semantic_conflicts_and_concurrent_writes')
                    sql("DELETE FROM setting WHERE type='ADMIN_ROLE_9011'; DELETE FROM users WHERE userid=9011")
                    # All payment entry points share the current winner.
                    # Existing receipts retain originally admitted amounts.
                    addon_state(walletState='on',cartToCartState='on',zarinpal='on')
                    sql("DELETE FROM setting WHERE type='PAYMENT_KEYS'; INSERT INTO setting(type,value) VALUES ('PAYMENT_KEYS','{}')")
                    addon_keys(base_keys|{'zarinpal':'fixture-merchant'})
                    for kind,table,prefix in [('day','increase_day','selectPlanDayIncrease'),('volume','increase_plan','increaseVolumePlan')]:
                        sql(f"INSERT INTO {table}(volume,price,server_id,group_ids) VALUES (78,100,2,'[2,1,1]')")
                        offer=int(sql(f"SELECT id FROM {table} WHERE volume=78 AND server_id=2"))
                        def fresh():
                            r=php(mode,'telegram_addon_quote',actor=9002,callback=f'{prefix}{ordinary_zero}_{offer}')
                            assert r['messages'],r
                            h,pid,price=sql("SELECT hash_id,id,price FROM pays WHERE user_id=9002 ORDER BY id DESC LIMIT 1").split('\t')
                            assert price=='100'
                            return h,int(pid)
                        def conflict():
                            sql(f"INSERT INTO {table}(volume,price,server_id,group_ids) VALUES (78,100,2,'[1,2]')")
                        def clear_conflict():
                            sql(f"DELETE FROM {table} WHERE volume=78 AND group_ids='[1,2]'")
                        def financial_counts():
                            return finance(),sql("SELECT COUNT(*) FROM payment_attempts"),sql("SELECT COUNT(*) FROM service_operations"),sql("SELECT COUNT(*) FROM fixture_addon_merchant")
                        for method in ('wallet','manual','hosted'):
                            h,pid=fresh();conflict()
                            before=financial_counts()
                            if method=='wallet':
                                php(mode,'checkout_wallet',hash=h,actor=9002,expect_error='checkout_addon_changed',read_committed=True)
                            elif method=='manual':
                                assert not php(mode,'checkout_manual',pay=pid,actor=9002,read_committed=True,
                                    expect_diagnostic={'event':'achbot.finance.checkout_manual_admission_deferred','reason':'checkout_addon_changed'})
                            else:
                                php(mode,'checkout_hosted_issue',pay=pid,actor=9002,expect_error='checkout_addon_changed',read_committed=True)
                            assert financial_counts()==before
                            unrelated=sql(f"SELECT id FROM {table} WHERE volume=97 AND server_id IS NULL")
                            r=php(mode,'telegram_addon_quote',actor=9002,callback=f'{prefix}{ordinary_zero}_{unrelated}')
                            assert r['messages'],r
                            clear_conflict()
                        h,pid=fresh()
                        before=financial_counts()
                        during_direct_edit(f"INSERT INTO {table}(volume,price,server_id,group_ids) VALUES (78,100,2,'[1,2]')",
                            lambda:php(mode,'checkout_wallet',hash=h,actor=9002,expect_concurrent_addon_denial=True,read_committed=True))
                        assert financial_counts()==before
                        # A retry after a retryable concurrent SQL abort still
                        # sees the committed conflict, without taking money.
                        php(mode,'checkout_wallet',hash=h,actor=9002,expect_error='checkout_addon_changed')
                        assert financial_counts()==before
                        clear_conflict()
                        h,pid=fresh()
                        sql(f"UPDATE {table} SET price=150 WHERE id={offer}")
                        r=php(mode,'checkout_hosted_issue',pay=pid,actor=9002)
                        assert r['status']=='issued',r
                        assert sql("SELECT amount FROM fixture_addon_merchant ORDER BY id DESC LIMIT 1")=='100'
                        original=sql(f"SELECT price,addon_scope_snapshot FROM pays WHERE id={pid}")
                        conflict()
                        r=php(mode,'checkout_hosted_verify',pay=pid,actor=9002)
                        assert r['status']=='credited' and r['funding']=='funded',r
                        counts=financial_counts()
                        assert php(mode,'checkout_hosted_verify',pay=pid,actor=9002)['credit']['replayed']
                        assert financial_counts()[:3]==counts[:3]
                        assert sql(f"SELECT price,addon_scope_snapshot FROM pays WHERE id={pid}")==original
                        op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={pid}"))
                        for stage in ('progressed','applied','completed'):step(mode,op,stage)
                        clear_conflict()
                        sql(f"DELETE FROM {table} WHERE id={offer}")
                    sql("UPDATE setting SET value='"+saved_states+"' WHERE type='BOT_STATES'; DELETE FROM setting WHERE type='PAYMENT_KEYS'")
                    if saved_keys:sql("INSERT INTO setting(type,value) VALUES ('PAYMENT_KEYS','"+saved_keys[0].replace("'","''")+"')")
                    cases.append(mode+'_positive_addon_admission_conflict_and_original_settlement')

                    # A zero effective ordinary-mode BUY remains eligible after
                    # representative demotion, without rewriting its history.
                    assert php(mode,'commercial_plan',order=ordinary_zero)==dict(origin=True,choose=True,paid=True)
                    r=php(mode,'telegram_addon_quote',actor=9002,callback=f'renewAccount{ordinary_zero}')
                    assert r['messages'] and sql("SELECT price FROM pays WHERE user_id=9002 ORDER BY id DESC LIMIT 1")=='100',r
                    assert sql(f"SELECT amount,agent_bought FROM orders_list WHERE id={ordinary_zero}")=='0\t0'
                    cases.append(mode+'_ordinary_zero_commercial_origin_survives_demotion')
                    # A full discount-code purchase and a bulk order with
                    # individual zero allocation are real commercial origins.
                    # Discount-code zero and partial allocations retain
                    # the same durable commercial provenance.
                    for label,quantity,initial,discount,expected in (
                        ('discount-full',1,100,100,[0]),
                        ('discount-bulk',3,300,299,[1,0,0]),
                    ):
                        h=mode+'-'+label;code=h+'-code'
                        sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','{code}','amount',{discount},0,1,1)")
                        actor=1001 if quantity==1 else 9002
                        if quantity==3: sql("""UPDATE users SET is_agent=1,discount_percent='{"normal":0}' WHERE userid=9002""")
                        else: sql("UPDATE users SET is_agent=0 WHERE userid=1001")
                        pid=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=initial,actor=actor,quantity=quantity,agent_bought=int(quantity>1))
                        assert pid>0
                        r=php(mode,'checkout_discount',pay=pid,code=code,actor=actor)
                        assert r['success'] and r['price']==sum(expected),r
                        before_wallet=int(sql(f"SELECT wallet FROM users WHERE userid={actor}"))
                        h=sql(f'SELECT hash_id FROM pays WHERE id={pid}')
                        op=php(mode,'checkout_wallet',hash=h,actor=actor)['operation']
                        for j in range(quantity):
                            step(mode,op,'applied')
                            step(mode,op,'completed' if j==quantity-1 else 'progressed')
                        assert int(sql(f"SELECT wallet FROM users WHERE userid={actor}"))==before_wallet-sum(expected)
                        allocated_rows=sql(f"SELECT o.id,o.amount FROM orders_list o JOIN service_effects e ON e.order_id=o.id WHERE e.source_kind='service_operation' AND e.source_ref='{op}' ORDER BY e.ordinal").splitlines()
                        assert [int(row.split('\t')[1]) for row in allocated_rows]==expected,allocated_rows
                        for row in allocated_rows:
                            assert php(mode,'commercial_plan',order=int(row.split('\t')[0]))==dict(origin=True,choose=True,paid=True)
                        if quantity==1: discounted_order=int(allocated_rows[0].split('\t')[0])
                    cases.append(mode+'_discounted_and_zero_allocated_bulk_commercial_origin')
                    # A draft is not an issued payment. Revoking any manual
                    # operation policy before method admission must not debit.
                    for table,prefix,flag,kind in [('increase_day','selectPlanDayIncrease','increaseTimeState','day'),('increase_plan','increaseVolumePlan','increaseVolumeState','volume')]:
                        offer=int(sql(f"SELECT id FROM {table} WHERE volume=97 AND server_id IS NULL"))
                        r=php(mode,'telegram_addon_quote',actor=9002,callback=f'{prefix}{ordinary_zero}_{offer}')
                        assert r['messages'],r
                        h,pid=sql("SELECT hash_id,id FROM pays WHERE user_id=9002 ORDER BY id DESC LIMIT 1").split('\t')
                        saved=sql("SELECT value FROM setting WHERE type='BOT_STATES'")
                        sql("UPDATE setting SET value=JSON_SET(value,'$."+flag+"','off') WHERE type='BOT_STATES'")
                        before=finance();requests_before=len(requests)
                        php(mode,'checkout_wallet',hash=h,actor=9002,expect_error='checkout_managed_service_unavailable')
                        assert finance()==before and len(requests)==requests_before
                        assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
                        sql("UPDATE setting SET value='"+saved+"' WHERE type='BOT_STATES'")
                    cases.append(mode+'_managed_addon_policy_revocation_blocks_new_funding')
                    # Actual zero-value managed routes with all monetary
                    # methods disabled; free confirmation plus the approved
                    # optional unit-coupon entry and existing cancel.
                    sql("""UPDATE users SET is_agent=1,discount_percent='{"normal":100}' WHERE userid=9002""")
                    sql("""UPDATE setting SET value='{"sellState":"on","agencyState":"on","renewAccountState":"on","increaseTimeState":"on","increaseVolumeState":"on","walletState":"off"}' WHERE type='BOT_STATES'""")
                    for kind,callback,label in [
                        ('renew',f'renewAccount{ordinary_zero}','✅ تمدید رایگان'),
                        ('day',f'selectPlanDayIncrease{ordinary_zero}_'+sql("SELECT id FROM increase_day WHERE volume=97 AND server_id IS NULL"),'✅ افزایش زمان رایگان'),
                        ('volume',f'increaseVolumePlan{ordinary_zero}_'+sql("SELECT id FROM increase_plan WHERE volume=97 AND server_id IS NULL"),'✅ افزایش حجم رایگان'),
                    ]:
                        r=php(mode,'telegram_addon_quote',actor=9002,callback=callback)
                        assert r['messages'],r
                        h,pid,price=sql("SELECT hash_id,id,price FROM pays WHERE user_id=9002 ORDER BY id DESC LIMIT 1").split('\t')
                        assert price=='0'
                        buttons=[b for row in r['messages'][-1]['keys']['inline_keyboard'] for b in row]
                        assert buttons[0]==dict(text=label,callback_data='pw_'+h),buttons
                        assert [b['callback_data'] for b in buttons]==['pw_'+h,'dsc_'+h,'dc_'+h],buttons
                        assert r['messages'][-1]['text']==catalog_message('renewal.free_confirmation.prompt'),r
                        before=finance();request_count=len(requests)
                        # Current agency price must still authorize a raw
                        # zero; loss of agency discount is not a free grant.
                        sql("""UPDATE users SET discount_percent='{"normal":50}' WHERE userid=9002""")
                        php(mode,'checkout_wallet',hash=h,actor=9002,expect_error='checkout_zero_managed_changed')
                        assert finance()==before and len(requests)==request_count
                        sql("""UPDATE users SET discount_percent='{"normal":100}' WHERE userid=9002""")
                        # External zero attempt cannot be created even if a
                        # bank method is later enabled.
                        sql("UPDATE setting SET value=JSON_SET(value,'$.cartToCartState','on') WHERE type='BOT_STATES'")
                        assert not php(mode,'checkout_manual',pay=int(pid),actor=9002)
                        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
                        sql("UPDATE setting SET value=JSON_SET(value,'$.cartToCartState','off') WHERE type='BOT_STATES'")
                        result=php(mode,'checkout_wallet',hash=h,actor=9002)
                        assert result['status']=='funded' and finance()==before,result
                        assert php(mode,'checkout_wallet',hash=h,actor=9002)['status']=='already_funded'
                        assert sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={result['operation']}")=='1'
                        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
                        for stage in (('progressed','progressed','applied','completed') if kind=='renew' else ('progressed','applied','completed')):step(mode,result['operation'],stage)
                    cases.append(mode+'_zero_managed_free_confirmation_no_monetary_methods')

                    # Restore original fixture pricing for the existing auto
                    # renewal and receipt checks below.
                    sql("""UPDATE users SET is_agent=0,discount_percent='{"normal":25}' WHERE userid=9002""")


                    sql("UPDATE setting SET value='"+json.dumps({'renewAutoState':'on','agencyState':'on','walletState':'on','cartToCartState':'on','sellState':'on','renewAccountState':'on','increaseTimeState':'on','increaseVolumeState':'on'})+"' WHERE type='BOT_STATES'")
                    sql("UPDATE users SET is_agent=1 WHERE userid=9002")
                    sql(f"UPDATE orders_list SET notif=1,autoRenew='on',agent_bought=0 WHERE id={oid}")
                    native(oid)['used_traffic']=native(oid)['data_limit']
                    r=php(mode,'auto',order=oid,owner=9002,bot_state={'renewAutoState':'on','agencyState':'off'})
                    assert r['status']=='funded',r
                    aid=r['id']
                    assert sql(f"SELECT price_toman FROM service_operations WHERE id={aid}")=='75',r
                    for stage in ('progressed','applied','completed'):step(mode,aid,stage)
                    cases.append(mode+'_actual_auto_renew_current_agency_policy')
                    sql("UPDATE users SET is_agent=0 WHERE userid=9002")
                    # Campaigns flow through the existing native executor and the
                    # original financial/entitlement journal, never a gift job.
                    def promo_epoch(value):
                        return int(datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()) if isinstance(value,str) else int(value)
                    def promo_rule(label,routes,benefits,amount=20):
                        name=mode+'-promo-'+label
                        cfg=json.dumps(dict(routes=routes,stack=False,**benefits),separators=(',',':'))
                        sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use) VALUES ('{name}','campaign','{name}','{cfg}','percent',{amount},0,4,-1)")
                        return int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
                    def promo_complete(op):
                        for i in range(6):
                            result=php(mode,'step',id=op)
                            assert result['status'] in ('progressed','applied','completed'),result
                            if result['status']=='completed':return
                        raise AssertionError(('promotion_not_completed',op))
                    def promo_quote(op):
                        return json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={op}"))['request']
                    def promo_one_usage(rule,op):
                        assert sql(f"SELECT state FROM discount_redemptions WHERE discount_id={rule} AND service_operation_id={op}")=='consumed'
                    def promo_pause(rule):sql(f"UPDATE discounts SET is_active=0 WHERE id={rule}")
                    rid=promo_rule('bulk',['standard'],{'volume':{'kind':'fixed','value':2},'days':{'kind':'fixed','value':5}})
                    sql("""UPDATE users SET is_agent=1,discount_percent='{"normal":0}' WHERE userid=9002""")
                    h=mode+'-promo-bulk-buy'
                    pid=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=300,actor=9002,quantity=3,agent_bought=1)
                    assert pid>0 and sql(f"SELECT price FROM pays WHERE id={pid}")=='240'
                    before=int(sql("SELECT wallet FROM users WHERE userid=9002"))
                    op=php(mode,'checkout_wallet',hash=h,actor=9002)['operation']
                    promo_pause(rid)
                    assert (promo_quote(op)['price'],promo_quote(op)['volume'],promo_quote(op)['days'])==(240,4,35)
                    for j in range(3):
                        step(mode,op,'applied')
                        step(mode,op,'completed' if j==2 else 'progressed')
                    ids=[int(x) for x in sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}' ORDER BY ordinal").splitlines()]
                    assert len(ids)==3 and all(native(i)['data_limit']==4*1073741824 for i in ids),ids
                    assert all(abs(promo_epoch(native(i)['expire'])-int(time.time())-35*86400)<180 for i in ids),ids
                    assert int(sql("SELECT wallet FROM users WHERE userid=9002"))==before-240
                    promo_one_usage(rid,op)
                    assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='3'
                    assert php(mode,'checkout_wallet',hash=h,actor=9002)['status']=='already_funded'
                    report=php(mode,'promotion_report',rule=rid)
                    assert (report['funded'],report['completed'],report['paid'],report['recorded'],report['recorded_volume'],report['recorded_days'],report['unknown'])==(1,1,240,3,6,15,0),report
                    cases.append(mode+'_campaign_bulk_native_entitlements_once_and_pinned_after_pause')
                    sql("UPDATE users SET is_agent=0 WHERE userid=9002")
                    target=ids[0]
                    # Manual renewal and each add-on use the actual Telegram
                    # route and deliver the effective, not the catalog units.
                    for route,callback,bonus in [
                        ('renew',f'renewAccount{target}',{'volume':{'kind':'fixed','value':1},'days':{'kind':'fixed','value':3}}),
                        ('day',f'selectPlanDayIncrease{target}_'+sql("SELECT id FROM increase_day WHERE volume=97 AND server_id IS NULL"),{'days':{'kind':'fixed','value':2}}),
                        ('volume',f'increaseVolumePlan{target}_'+sql("SELECT id FROM increase_plan WHERE volume=97 AND server_id IS NULL"),{'volume':{'kind':'fixed','value':3}}),
                    ]:
                        rid=promo_rule(route,[route],bonus)
                        quota=native(target)['data_limit'];expiry=promo_epoch(native(target)['expire'])
                        spec=dict(customer_id=9002,route=route,order_id=target)
                        if route!='renew':spec['offer_id']=int(callback.rsplit('_',1)[1])
                        traffic=len(requests);financial=sql("CHECKSUM TABLE pays,orders_list,service_operations,wallet_entries,discount_redemptions,discounts")
                        read=php(mode,'commercial_quote',request=spec)['ordinary']
                        assert len(requests)==traffic and sql("CHECKSUM TABLE pays,orders_list,service_operations,wallet_entries,discount_redemptions,discounts")==financial
                        assert read['status']==('qualified' if route=='renew' else 'conditional'),read
                        assert read['final_price_toman']==80,read
                        r=php(mode,'telegram_addon_quote',actor=9002,callback=callback)
                        assert r['messages'],r
                        h,pid,price=sql("SELECT hash_id,id,price FROM pays WHERE user_id=9002 ORDER BY id DESC LIMIT 1").split('\t')
                        assert price=='80',(route,r)
                        # The actual managed quote must refuse a changed
                        # commercial price before any original is admitted.
                        table={'renew':'server_plans','day':'increase_day','volume':'increase_plan'}[route]
                        offer=7 if route=='renew' else int(callback.rsplit('_',1)[1])
                        before=sql(f"SELECT CONCAT((SELECT COUNT(*) FROM service_operations),':',(SELECT COUNT(*) FROM wallet_entries),':',(SELECT COUNT(*) FROM discount_redemptions),':',(SELECT COUNT(*) FROM payment_attempts),':',(SELECT COUNT(*) FROM service_effects))")
                        sql(f"UPDATE {table} SET price=200 WHERE id={offer}")
                        assert php(mode,'checkout_wallet',hash=h,actor=9002,expect_error='discount_quote_changed')
                        assert sql("SELECT CONCAT((SELECT COUNT(*) FROM service_operations),':',(SELECT COUNT(*) FROM wallet_entries),':',(SELECT COUNT(*) FROM discount_redemptions),':',(SELECT COUNT(*) FROM payment_attempts),':',(SELECT COUNT(*) FROM service_effects))")==before
                        assert sql(f"SELECT price FROM pays WHERE id={pid}")=='80'
                        sql(f"UPDATE {table} SET price=100 WHERE id={offer}")
                        op=php(mode,'checkout_wallet',hash=h,actor=9002)['operation']
                        q=promo_quote(op)
                        expected={'renew':(3,33),'day':(0,99),'volume':(100,0)}[route]
                        assert (q['volume'],q['days'])==expected,q
                        assert read['units']['volume_bytes']['effective_per_item']==expected[0]*1073741824,read
                        assert read['units']['duration_seconds']['effective_per_item']==expected[1]*86400,read
                        promo_pause(rid);promo_complete(op);promo_one_usage(rid,op)
                        if route=='renew':assert native(target)['data_limit']==3*1073741824
                        elif route=='volume':assert native(target)['data_limit']==quota+100*1073741824
                        else:assert promo_epoch(native(target)['expire'])==expiry+99*86400,(expiry,native(target)['expire'])
                        assert php(mode,'checkout_wallet',hash=h,actor=9002)['status']=='already_funded'
                    cases.append(mode+'_campaign_manual_renewal_and_addons_native_units')
                    cases.append(mode+'_promotion_managed_current_base_price_before_admission')
                    # Cross-dimensional fixed benefits share one original
                    # checkout, one physical mutation, one audit, one debit.
                    for route,subject in [('day',ids[1]),('volume',ids[2])]:
                        offer=sql("SELECT id FROM "+('increase_day' if route=='day' else 'increase_plan')+" WHERE volume=97 AND server_id IS NULL")
                        callback=(f'selectPlanDayIncrease{subject}_' if route=='day' else f'increaseVolumePlan{subject}_')+offer
                        rid=promo_rule('cross-'+route,[route],{'days':{'kind':'fixed','value':2},'volume':{'kind':'fixed','value':3}})
                        n=native(subject);oldquota=n['data_limit'];oldexpiry=promo_epoch(n['expire'])
                        oldwallet=int(sql("SELECT wallet FROM users WHERE userid=9002"))
                        traffic=len(requests);financial=sql("CHECKSUM TABLE pays,orders_list,service_operations,wallet_entries,discount_redemptions,discounts")
                        observed=php(mode,'commercial_quote',request=dict(customer_id=9002,route=route,order_id=subject,offer_id=int(offer)))['ordinary']
                        assert observed['status']=='conditional' and observed['final_price_toman'] is None,observed
                        assert 'promotion_cross_addon_native_unavailable' in observed['conditional_reasons'],observed
                        assert len(requests)==traffic and sql("CHECKSUM TABLE pays,orders_list,service_operations,wallet_entries,discount_redemptions,discounts")==financial
                        r=php(mode,'telegram_addon_quote',actor=9002,callback=callback)
                        assert r['messages'],r
                        h,pid,price=sql("SELECT hash_id,id,price FROM pays WHERE user_id=9002 ORDER BY id DESC LIMIT 1").split('\t')
                        assert price=='80',(route,r)
                        op=php(mode,'checkout_wallet',hash=h,actor=9002)['operation']
                        q=promo_quote(op)
                        days,vol=(99,3) if route=='day' else (2,100)
                        assert (q['days'],q['volume'],q['price'])==(days,vol,80),q
                        promo_pause(rid)
                        start=sum(v[0]=='PUT' for v in requests)
                        step(mode,op,'progressed')
                        faults.append('modify_lost')
                        step(mode,op,'pending','pg_vendor_unavailable')
                        assert native(subject)['data_limit']==oldquota+vol*1073741824
                        assert promo_epoch(native(subject)['expire'])==oldexpiry+days*86400
                        retry(op);step(mode,op,'applied');step(mode,op,'completed')
                        assert sum(v[0]=='PUT' for v in requests)==start+1
                        assert [v[1] for v in requests if v[0]=='PUT'][-1].keys()=={'expire','data_limit'}
                        assert sql(f"SELECT CONCAT(i.day,':',i.volume) FROM increase_order i JOIN service_mutations m ON m.audit_id=i.id WHERE m.service_operation_id={op}")==f'{days}:{vol}'
                        assert int(sql(f"SELECT expire_date FROM orders_list WHERE id={subject}"))==oldexpiry+days*86400
                        assert int(sql("SELECT wallet FROM users WHERE userid=9002"))==oldwallet-80
                        assert php(mode,'checkout_wallet',hash=h,actor=9002)['status']=='already_funded'
                        promo_one_usage(rid,op)
                        report=php(mode,'promotion_report',rule=rid)
                        assert (report['completed'],report['paid'],report['recorded_volume'],report['recorded_days'])==(1,80,3,2),report
                    cases.append(mode+'_cross_addon_both_routes_lost_ack_one_combined_mutation')
                    subject=ids[2]
                    offer=sql("SELECT id FROM increase_day WHERE volume=97 AND server_id IS NULL")
                    rid=promo_rule('cross-partial',['day'],{'volume':{'kind':'fixed','value':3}})
                    r=php(mode,'telegram_addon_quote',actor=9002,callback=f'selectPlanDayIncrease{subject}_'+offer)
                    assert r['messages'],r
                    h=sql("SELECT hash_id FROM pays WHERE user_id=9002 ORDER BY id DESC LIMIT 1")
                    op=php(mode,'checkout_wallet',hash=h,actor=9002)['operation']
                    assert (promo_quote(op)['days'],promo_quote(op)['volume'])==(97,3)
                    promo_pause(rid)
                    start=sum(v[0]=='PUT' for v in requests)
                    oldexpiry=promo_epoch(native(subject)['expire']);oldquota=native(subject)['data_limit']
                    step(mode,op,'progressed')
                    faults.append('modify_partial')
                    step(mode,op,'pending','pg_modify_entitlement_unconfirmed')
                    assert native(subject)['data_limit']==oldquota+3*1073741824
                    assert promo_epoch(native(subject)['expire'])==oldexpiry
                    retry(op);step(mode,op,'pending','pg_service_edit_entitlement_conflict')
                    assert sum(v[0]=='PUT' for v in requests)==start+1
                    assert sql(f"SELECT audit_id IS NULL FROM service_mutations WHERE service_operation_id={op}")=='1'
                    assert sql(f"SELECT COUNT(*) FROM payment_delivery_intents WHERE service_operation_id={op}")=='0'
                    promo_one_usage(rid,op)
                    cases.append(mode+'_cross_addon_partial_readback_no_replay_or_false_completion')
                    rid=promo_rule('auto',['auto_renew'],{'volume':{'kind':'fixed','value':2},'days':{'kind':'fixed','value':4}})
                    sql(f"UPDATE orders_list SET notif=1,autoRenew='on' WHERE id={target}")
                    native(target)['used_traffic']=native(target)['data_limit']
                    traffic=len(requests);financial=sql("CHECKSUM TABLE pays,orders_list,service_operations,wallet_entries,discount_redemptions,discounts")
                    observed=php(mode,'commercial_quote',request=dict(customer_id=9002,route='auto_renew',order_id=target))['ordinary']
                    assert observed['status']=='conditional' and observed['final_price_toman']==80,observed
                    assert len(requests)==traffic and sql("CHECKSUM TABLE pays,orders_list,service_operations,wallet_entries,discount_redemptions,discounts")==financial
                    r=php(mode,'auto',order=target,owner=9002,bot_state={'renewAutoState':'on','agencyState':'off'})
                    assert r['status']=='funded',r
                    op=r['id'];q=promo_quote(op)
                    assert observed['units']['volume_bytes']['effective_per_item']==q['volume']*1073741824,observed
                    assert observed['units']['duration_seconds']['effective_per_item']==q['days']*86400,observed
                    assert (q['price'],q['volume'],q['days'])==(80,4,34),q
                    promo_pause(rid);promo_complete(op);promo_one_usage(rid,op)
                    assert native(target)['data_limit']==4*1073741824
                    assert sql("SELECT CONCAT(price,':',volume_bytes,':',duration_seconds) FROM server_plans WHERE id=7")=='100:2147483648:2592000'
                    cases.append(mode+'_campaign_auto_renewal_uses_same_funding_and_native_pipeline')
                    cases.append(mode+'_commercial_quote_managed_and_automatic_native_oracle_no_provider_reads_or_writes')
                    pid=php(mode,'checkout_insert',hash=mode+'-receipt-labels',type='BUY_SUB',price=100)
                    assert pid>0 and php(mode,'checkout_manual',pay=pid,submit=False)
                    quote=php(mode,'original_receipt_quote',pay=pid,mode='standard')
                    assert quote and quote['days']==30 and quote['price']==100,quote
                    original=sql("SELECT title FROM server_plans WHERE id=7")
                    sql("UPDATE server_plans SET title='Changed after issue',duration_seconds=2678400,price=200 WHERE id=7")
                    assert php(mode,'original_receipt_quote',pay=pid,mode='standard')==quote
                    sql("UPDATE server_plans SET title='"+original.replace("'","''")+"',duration_seconds=2592000,price=100 WHERE id=7")
                    cases.append(mode+'_manual_receipt_original_frozen_quote')

                    # A new catalogue plan flows through the same persisted
                    # draft, Wallet, provider, delivery, reports and renewals.
                    sql("UPDATE users SET wallet=50000,is_agent=0,step='none' WHERE userid=1001; UPDATE server_info SET ucount=100 WHERE id=2")
                    created=php(mode,'plan_wizard_exact',title='Subunit '+mode)
                    pid=created['id']
                    assert int(created['row']['duration_seconds'])==43200 and int(created['row']['volume_bytes'])==524288000,created
                    assert '12 ساعت' in created['review'] and '500 مگابایت' in created['review'],created
                    h=mode+'-exact-subunit-buy'
                    invoice=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=100,plan=pid)
                    assert invoice>0 and php(mode,'historical_checkout',pay=invoice) is True,invoice
                    before=posts()
                    result=php(mode,'checkout_wallet',hash=h)
                    assert result['status']=='funded',result
                    op=result['operation'];q=promo_quote(op)
                    assert (q['days'],q['volume'],q['price'])==('s:43200','b:524288000',100),q
                    promo_complete(op)
                    assert posts()==before+1
                    assert php(mode,'checkout_wallet',hash=h)['status']=='already_funded'
                    assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{op}'")=='1'
                    order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'"))
                    assert native(order)['data_limit']==524288000 and abs(promo_epoch(native(order)['expire'])-int(time.time())-43200)<180
                    did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={op}"))
                    assert php(mode,'deliver',id=did)=='acknowledged'
                    delivered=sql(f"SELECT caption FROM fixture_telegram WHERE intent_id={did}")
                    assert '500 مگابایت' in delivered and '12 ساعت' in delivered,delivered
                    # Renew the same exact plan, then auto-renew it after
                    # exhausting traffic. Neither path consults a new unit UI.
                    h=mode+'-exact-subunit-renew'
                    invoice=php(mode,'checkout_insert',hash=h,type='RENEW_ACCOUNT',price=100,plan=pid,order=order)
                    assert invoice>0 and php(mode,'historical_checkout',pay=invoice) is True,invoice
                    result=php(mode,'checkout_wallet',hash=h);assert result['status']=='funded',result
                    op=result['operation'];q=promo_quote(op)
                    assert (q['days'],q['volume'])==('s:43200','b:524288000'),q
                    promo_complete(op)
                    assert native(order)['data_limit']==524288000 and abs(promo_epoch(native(order)['expire'])-int(time.time())-43200)<180
                    sql(f"UPDATE orders_list SET notif=1,autoRenew='on' WHERE id={order}")
                    native(order)['used_traffic']=native(order)['data_limit']
                    result=php(mode,'auto',order=order)
                    assert result['status']=='funded',result
                    q=promo_quote(result['id']);assert (q['days'],q['volume'])==('s:43200','b:524288000'),q
                    promo_complete(result['id'])
                    assert native(order)['data_limit']==524288000 and abs(promo_epoch(native(order)['expire'])-int(time.time())-43200)<180
                    cases.append(mode+'_exact_subunit_wizard_checkout_native_delivery_renew_and_auto')

                    # Existing per-subscription grant arithmetic and money
                    # policy also apply to exact subunit agent/bulk plans.
                    # 500 MiB*3 additional rounds down to 1 GiB; 12 hours
                    # + fixed 1 day is exactly 36 hours, not 1 or 2 days.
                    rid=promo_rule('exact-subunit-bulk',['standard'],{
                        'volume':{'kind':'ratio','numerator':3,'denominator':1},
                        'days':{'kind':'fixed','value':1}})
                    sql("""UPDATE users SET wallet=50000,is_agent=1,discount_percent='{"normal":0}' WHERE userid=9002""")
                    h=mode+'-exact-subunit-bulk'
                    invoice=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=200,plan=pid,actor=9002,quantity=2,agent_bought=1)
                    assert invoice>0 and sql(f"SELECT price FROM pays WHERE id={invoice}")=='160'
                    assert php(mode,'historical_checkout',pay=invoice) is True
                    result=php(mode,'checkout_wallet',hash=h,actor=9002)
                    assert result['status']=='funded',result
                    op=result['operation'];q=promo_quote(op)
                    assert (q['price'],q['days'],q['volume'])==(160,'s:129600','b:1598029824'),q
                    promo_pause(rid)
                    for j in range(2):
                        step(mode,op,'applied')
                        step(mode,op,'completed' if j==1 else 'progressed')
                    ids=[int(x) for x in sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}' ORDER BY ordinal").splitlines()]
                    assert len(ids)==2 and all(native(i)['data_limit']==1598029824 for i in ids),ids
                    assert all(abs(promo_epoch(native(i)['expire'])-int(time.time())-129600)<180 for i in ids),ids
                    assert int(sql("SELECT wallet FROM users WHERE userid=9002"))==49840
                    promo_one_usage(rid,op)
                    assert php(mode,'checkout_wallet',hash=h,actor=9002)['status']=='already_funded'
                    report=php(mode,'promotion_report',rule=rid)
                    assert (report['funded'],report['completed'],report['paid'],report['recorded'],report['recorded_volume'],report['recorded_days'],report['unknown'])==(1,1,160,2,2,2,0),report
                    cases.append(mode+'_exact_subunit_agent_bulk_ratio_and_fixed_grants_reports')

                    # Same exact base, with compatible/incompatible coupon
                    # stacking, removal, stale identity, and original receipt.
                    sql("UPDATE users SET wallet=50000,is_agent=0,step='none' WHERE userid=1001")
                    campaign=mode+'-subunit-stack';coupon=mode+'-subunit-coupon';denied=mode+'-subunit-no-stack'
                    cconfig=json.dumps(dict(routes=['standard'],stack=True,days={'kind':'fixed','value':1}))
                    kconfig=json.dumps(dict(routes=['standard'],stack=True,volume={'kind':'ratio','numerator':3,'denominator':1}))
                    badconfig=json.dumps(dict(routes=['standard'],stack=False,days={'kind':'fixed','value':1}))
                    sql("INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use) VALUES "
                        f"('{campaign}','campaign','Exact campaign','{cconfig}','percent',20,0,4,-1),"
                        f"('{coupon}','coupon','Exact coupon','{kconfig}','amount',10,0,4,-1),"
                        f"('{denied}','coupon','No stack','{badconfig}','amount',10,0,4,-1)")
                    stale=mode+'-exact-subunit-stale'
                    stale_id=php(mode,'checkout_insert',hash=stale,type='BUY_SUB',price=100,plan=pid,quantity=0)
                    assert stale_id>0
                    old_finance=finance();old_posts=posts()
                    sql(f"UPDATE server_plans SET volume_bytes=536870912 WHERE id={pid}")
                    # The already selected original must not acquire the new
                    # units even when a campaign changes the effective quote.
                    php(mode,'checkout_wallet',hash=stale,expect_error='service_plan_units_changed')
                    assert finance()==old_finance and posts()==old_posts
                    assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={stale_id}")=='1'
                    sql(f"UPDATE server_plans SET volume_bytes=524288000 WHERE id={pid}")
                    h=mode+'-exact-subunit-coupon'
                    invoice=php(mode,'checkout_insert',hash=h,type='BUY_SUB',price=100,plan=pid,quantity=0)
                    assert invoice>0 and sql(f"SELECT price FROM pays WHERE id={invoice}")=='80'
                    original=sql(f"SELECT hash_id,price,HEX(checkout_draft_context) FROM pays WHERE id={invoice}")
                    denied_result=php(mode,'checkout_discount',pay=invoice,code=denied)
                    assert not denied_result['success'] and denied_result['reason']=='discount_campaign_incompatible',denied_result
                    assert sql(f"SELECT hash_id,price,HEX(checkout_draft_context) FROM pays WHERE id={invoice}")==original
                    r=php(mode,'checkout_discount',pay=invoice,code=coupon)
                    assert r['success'] and r['price']==70 and r['bonus_volume']==1 and r['bonus_days']==0,r
                    assert (r['view']['quote']['volume'],r['view']['quote']['days'])==('b:1598029824','s:129600')
                    changed=r['view']['pay']['hash_id']
                    assert changed!=h and php(mode,'historical_checkout',pay=invoice) is True
                    assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id IN (SELECT id FROM discounts WHERE hash_id IN ('{campaign}','{coupon}'))")=='0'
                    r=php(mode,'checkout_discount_remove',pay=invoice,hash=changed)
                    assert r and int(r['pay']['price'])==80 and r['quote']['volume']=='b:524288000' and r['quote']['days']=='s:129600',r
                    assert r['pay']['hash_id']!=changed
                    assert php(mode,'checkout_discount_remove',pay=invoice,hash=changed) is None
                    r=php(mode,'checkout_discount',pay=invoice,code=coupon)
                    assert r['success'] and r['price']==70,r
                    h=r['view']['pay']['hash_id']
                    assert php(mode,'checkout_manual',pay=invoice,submit=True,original_caption=True)
                    op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={invoice}"))
                    assert sql(f"SELECT GROUP_CONCAT(state ORDER BY discount_id) FROM discount_redemptions WHERE service_operation_id={op}")=='held,held'
                    q=promo_quote(op)
                    assert (q['price'],q['days'],q['volume'])==(70,'s:129600','b:1598029824'),q
                    receipt=php(mode,'original_staff_caption',pay=invoice,mode='standard')
                    assert '36 ساعت' in receipt and '1524 مگابایت' in receipt,receipt
                    rendered=sql(f"SELECT text FROM fixture_followup WHERE intent_id IN (SELECT id FROM payment_followup_intents WHERE pay_row_id={invoice} AND stage='receipt_admitted')")
                    assert '36 ساعت' in rendered and '1524 مگابایت' in rendered,rendered
                    pinned=sql(f"SELECT HEX(quote_payload),quote_sha256 FROM service_operations WHERE id={op}")
                    attempt=sql(f"SELECT id,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={invoice}")
                    draft=sql(f"SELECT hash_id,price,HEX(checkout_draft_context) FROM pays WHERE id={invoice}")
                    # Changing the current plan does not reprice or reinterpret
                    # the original issued receipt. Restore before other tests.
                    sql(f"UPDATE server_plans SET duration_seconds=86400,volume_bytes=1073741824 WHERE id={pid}")
                    assert php(mode,'original_staff_caption',pay=invoice,mode='standard')==receipt
                    sql(f"UPDATE server_plans SET duration_seconds=43200,volume_bytes=524288000 WHERE id={pid}")
                    wallet=int(sql("SELECT wallet FROM users WHERE userid=1001"));n=posts()
                    result=php(mode,'checkout_approve',hash=h)
                    assert result['funding']=='funded' and result['operation']==op,result
                    assert php(mode,'checkout_approve',hash=h)['credit']['replayed']
                    promo_complete(op)
                    assert posts()==n+1
                    assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{op}'")=='1'
                    assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{invoice}'")=='1'
                    assert int(sql("SELECT wallet FROM users WHERE userid=1001"))==wallet
                    assert sql(f"SELECT GROUP_CONCAT(state ORDER BY discount_id) FROM discount_redemptions WHERE service_operation_id={op}")=='consumed,consumed'
                    assert sql(f"SELECT HEX(quote_payload),quote_sha256 FROM service_operations WHERE id={op}")==pinned
                    assert sql(f"SELECT id,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={invoice}")==attempt
                    assert sql(f"SELECT hash_id,price,HEX(checkout_draft_context) FROM pays WHERE id={invoice}")==draft
                    order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}'"))
                    assert native(order)['data_limit']==1598029824 and abs(promo_epoch(native(order)['expire'])-int(time.time())-129600)<180
                    for code in (campaign,coupon):
                        rid=int(sql(f"SELECT id FROM discounts WHERE hash_id='{code}'"))
                        report=php(mode,'promotion_report',rule=rid)
                        assert (report['funded'],report['completed'],report['paid'],report['recorded'],report['unknown'])==(1,1,70,1,0),report
                        promo_pause(rid)
                    cases.append(mode+'_exact_subunit_coupon_stack_remove_original_receipt_and_settlement')

                    sql("UPDATE users SET is_agent=0 WHERE userid=9002")



                    assert not faults and not errors,(faults,errors)
                sql("UPDATE users SET is_agent=0,discount_percent=NULL WHERE userid=9002")
            if 'names' in active:
                # Two independent claims on the same physical panel must not
                # strand a valid generated-name purchase. Cover single,
                # bulk, explicit-name refusal and uncertain-write replay.
                for mode in modes:
                    sql("UPDATE users SET wallet=50000 WHERE userid=1001; UPDATE server_info SET ucount=100,state=1,active=1 WHERE id IN (2,3)")
                    def named(ref,name,quantity=1,explicit=False,server=2,plan=7,owner=1001,**kw):
                        return php(mode,'issue',owner=owner,ref=mode+'-'+ref,**kw,quote=dict(kind='BUY',variant='standard',
                            price=100,server_id=server,plan_id=plan,order_id=0,quantity=quantity,days=30,volume=2,
                            remark=name,uuid='',naming_mode='manual' if explicit else 'digits',
                            explicit_name=explicit,policy={}))
                    base=mode+'-collision-'
                    first=named('collision-original',base+'99999')
                    exact=named('collision-explicit-late',base+'99999',explicit=True)
                    unfunded=named('collision-explicit-unfunded',base+'99999',explicit=True)
                    fund(mode,first);fund(mode,exact)
                    step(mode,first,'applied');step(mode,first,'completed')
                    before=finance();n=len(requests)
                    assert php(mode,'fund',id=unfunded)=='request_invalidated'
                    assert sql(f"SELECT failure_code FROM service_operations WHERE id={unfunded}")=='service_account_name_conflict'
                    assert named('collision-explicit-known',base+'99999',explicit=True,expect_error='service_account_name_conflict')
                    assert finance()==before and len(requests)==n and not rows(unfunded)
                    second=named('collision-alias',base+'99999',server=3,plan=9)
                    fund(mode,second);before=finance();n=posts()
                    faults.append('lost_response');step(mode,second,'pending','pg_vendor_unavailable')
                    reserved=rows(second)[0].split('\t')[:5]
                    assert reserved[2]==base+'10000' and posts()==n+1,reserved
                    retry(second);step(mode,second,'applied');step(mode,second,'completed')
                    assert rows(second)[0].split('\t')[:5]==reserved and posts()==n+1 and finance()==before
                    before=finance();n=len(requests)
                    step(mode,exact,'pending','service_account_name_conflict')
                    assert not rows(exact) and len(requests)==n and finance()==before
                    sql(f"UPDATE service_operations SET next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 DAY) WHERE id={exact}")
                    bulk=named('collision-bulk',base+'bulk-12345',quantity=2)
                    token=10000+((int(hashlib.sha256(f'service:{bulk}'.encode()).hexdigest()[:11],16)+1)%90000)
                    occupied=named('collision-bulk-occupant',base+'bulk-'+str(token))
                    fund(mode,occupied);step(mode,occupied,'applied');step(mode,occupied,'completed')
                    fund(mode,bulk);before=finance();n=posts()
                    for stage in ('applied','progressed','applied','completed'):step(mode,bulk,stage)
                    names=[r.split('\t')[2] for r in rows(bulk)]
                    assert len(set(names))==2 and base+'bulk-'+str(token) not in names and all(re.fullmatch(re.escape(base)+r'bulk-[1-9][0-9]{4}',v) for v in names),names
                    assert posts()==n+2 and finance()==before and not faults and not errors
                    # Separate users and logical aliases compete for the
                    # same physical username. A transient SQL deadlock may
                    # defer one claim; it never authorizes a second debit.
                    race_name=base+'race-12345'
                    other=named('collision-race-other',race_name,server=3,plan=9,owner=9002)
                    own=named('collision-race-own',race_name)
                    assert php(mode,'fund',id=other,owner=9002)=='funded'
                    fund(mode,own);before=finance();n=posts()
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        results=list(pool.map(lambda oid:php(mode,'step',id=oid,return_diagnostics=True),(own,other)))
                    for oid,(result,diagnostics) in zip((own,other),results):
                        if result['status']=='pending':
                            assert result['reason']=='provider_storage_unavailable',(result,diagnostics)
                            retry(oid);step(mode,oid,'applied')
                        else:assert result['status']=='applied',result
                        step(mode,oid,'completed')
                    assert posts()==n+2 and finance()==before and len({rows(oid)[0].split('\t')[2] for oid in (own,other)})==2
                    cases.append(mode+'_physical_generated_name_collision_before_dispatch_only')

                # F15: real imported origins use import:<order_id>, not pg:<instance>.
                for mode in modes:
                    sql("UPDATE users SET wallet=50000 WHERE userid IN (1001,9002); UPDATE server_info SET ucount=100,state=1,active=1 WHERE id IN (2,3)")
                    def imported_name(ref,name,quantity=1,explicit=False,server=2,plan=7,**kw):
                        return php(mode,'issue',ref=mode+'-import-'+ref,**kw,quote=dict(kind='BUY',variant='standard',
                            price=100,server_id=server,plan_id=plan,order_id=0,quantity=quantity,days=30,volume=2,
                            remark=name,uuid='',naming_mode='manual' if explicit else 'digits',
                            explicit_name=explicit,policy={}))
                    def remote_existing(name):
                        nonlocal next_native_id
                        with lock:
                            assert name not in users
                            next_native_id+=1
                            u=imports.external_user('http://127.0.0.1:'+str(server.server_port),next_native_id,name)
                            users[name]=u
                            return u['subscription_url']
                    def adopt(url,server_id=3,owner=9001,**kw):
                        return php(mode,'import_occupancy',server=server_id,owner=owner,url=url,**kw)
                    def import_identity(effect):
                        return sql(f"SELECT target_key,source_kind,source_ref,provider_remote_user_id,provider_operation_marker,provider_snapshot FROM service_effects WHERE id={effect}")
                    prefix=mode+'-import-'
                    name=prefix+'99999'
                    awaiting=imported_name('awaiting',name,explicit=True)
                    funded=imported_name('funded',name,explicit=True)
                    fund(mode,funded)
                    before=finance();n=posts()
                    url=remote_existing(name)
                    anchor=adopt(url)
                    attachment=adopt(url,server_id=2,owner=9002)
                    assert anchor['target']=='import:'+str(anchor['order'])
                    assert attachment['target']=='attachment:'+str(attachment['order']) and attachment['effect']==anchor['effect']
                    assert finance()==before and posts()==n
                    original=import_identity(anchor['effect'])
                    wire=len(requests)
                    assert php(mode,'fund',id=awaiting)=='request_invalidated'
                    assert sql(f"SELECT failure_code FROM service_operations WHERE id={awaiting}")=='service_account_name_conflict'
                    imported_name('known',name,explicit=True,expect_error='service_account_name_conflict')
                    step(mode,funded,'pending','service_account_name_conflict')
                    assert finance()==before and len(requests)==wire and not rows(awaiting) and not rows(funded)
                    sql(f"UPDATE service_operations SET next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 DAY) WHERE id={funded}")
                    # The next suffix is occupied by a different imported
                    # origin as well; both namespaces must be considered.
                    other=adopt(remote_existing(prefix+'10000'),server_id=2)
                    other_original=import_identity(other['effect'])
                    single=imported_name('single',name,server=3,plan=9)
                    fund(mode,single);before=finance();n=posts()
                    faults.append('lost_response');step(mode,single,'pending','pg_vendor_unavailable')
                    pinned=rows(single)[0].split('\t')[:5]
                    assert pinned[2]==prefix+'10001' and posts()==n+1,pinned
                    retry(single);step(mode,single,'applied');step(mode,single,'completed')
                    assert rows(single)[0].split('\t')[:5]==pinned and posts()==n+1 and finance()==before
                    assert import_identity(anchor['effect'])==original and import_identity(other['effect'])==other_original
                    bulk=imported_name('bulk',prefix+'bulk-12345',quantity=2,server=3,plan=9)
                    t=10000+((int(hashlib.sha256(f'service:{bulk}'.encode()).hexdigest()[:11],16)+1)%90000)
                    occupied=prefix+'bulk-'+str(t)
                    anchor_bulk=adopt(remote_existing(occupied),server_id=2)
                    original_bulk=import_identity(anchor_bulk['effect'])
                    fund(mode,bulk);before=finance();n=posts()
                    for stage in ('applied','progressed','applied','completed'):step(mode,bulk,stage)
                    names=[r.split('\t')[2] for r in rows(bulk)]
                    assert len(set(names))==2 and occupied not in names and all(re.fullmatch(re.escape(prefix)+r'bulk-[1-9][0-9]{4}',v) for v in names),names
                    assert posts()==n+2 and finance()==before and import_identity(anchor_bulk['effect'])==original_bulk

                    # Model the established verified-deletion/live-reference
                    # states of the real imported origin. The existing delete
                    # and re-import suites prove the actual deletion protocol.
                    with lock:del users[name]
                    sql(f"UPDATE service_effects SET provider_state='deleted' WHERE id={anchor['effect']}; UPDATE orders_list SET status=0 WHERE id={anchor['order']}")
                    imported_name('stale-live',name,explicit=True,expect_error='service_account_name_conflict')
                    sql(f"UPDATE orders_list SET status=0 WHERE id={attachment['order']}")
                    reusable=imported_name('retired-reuse',name)
                    fund(mode,reusable);before=finance();n=posts()
                    step(mode,reusable,'applied');step(mode,reusable,'completed')
                    assert rows(reusable)[0].split('\t')[2]==name and finance()==before and posts()==n+1
                    assert import_identity(anchor['effect'])==original
                    assert sql(f"SELECT provider_state FROM service_effects WHERE id={anchor['effect']}")=='deleted'
                    cases.append(mode+'_imported_physical_names_paid_explicit_generated_bulk_deleted_and_attachment')

                    # Deliberately hold a genuine new import transaction
                    # while a funded BUY on another alias competes. Use
                    # READ COMMITTED: the panel row lock, not an accidental
                    # repeatable-read gap lock, must serialize both claims.
                    race_name=prefix+'race-12345'
                    race=imported_name('race',race_name)
                    fund(mode,race);before=finance();n=posts()
                    race_url=remote_existing(race_name)
                    barrier=work/('import-barrier-'+mode);barrier.mkdir()
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        pending=pool.submit(adopt,race_url,3,9001,barrier=str(barrier),read_committed=True)
                        try:
                            deadline=time.monotonic()+6
                            while not (barrier/'ready').exists() and not pending.done() and time.monotonic()<deadline:time.sleep(.02)
                            assert (barrier/'ready').exists(),pending.result() if pending.done() else 'import not ready'
                            # Prove the import transaction owns the row of
                            # the OTHER logical alias, not merely its own.
                            probe=subprocess.run(client,input='START TRANSACTION; SELECT id FROM server_config WHERE id=2 FOR UPDATE NOWAIT; ROLLBACK;',
                                text=True,env=env,capture_output=True,timeout=3)
                            assert probe.returncode!=0 and 'ERROR 1205' in probe.stderr,probe
                            worker=pool.submit(php,mode,'step',id=race,read_committed=True)
                            # INNODB_LOCK_WAITS is not reliably populated by
                            # all supported MariaDB builds. Observe the exact
                            # outstanding locking SQL plus the NOWAIT proof.
                            wait_sql=("SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE DB=DATABASE() "
                                "AND COMMAND='Execute' AND TIME>=1 AND INFO LIKE 'SELECT c.*,i.title FROM server_config c JOIN server_info i ON i.id=c.id%' "
                                "AND INFO LIKE '%FOR UPDATE%'")
                            deadline=time.monotonic()+4
                            waiting=False
                            while not worker.done() and time.monotonic()<deadline:
                                waiting=int(sql(wait_sql))>0
                                if waiting:break
                                time.sleep(.03)
                            assert waiting and not worker.done(),('missing physical reservation wait',worker.result() if worker.done() else sql('SHOW FULL PROCESSLIST'),last_diagnostics)
                        finally:(barrier/'release').touch()
                        race_anchor=pending.result()
                        result=worker.result()
                    assert result['status']=='applied',result
                    step(mode,race,'completed')
                    assert rows(race)[0].split('\t')[2]!=race_name and posts()==n+1 and finance()==before
                    assert race_anchor['target']=='import:'+str(race_anchor['order'])

                    # Reverse ownership: a committed CREATE reservation
                    # cannot be bypassed by a subsequent competing import
                    # of an independently existing remote account.
                    foreign=prefix+'foreign-12345'
                    op=imported_name('foreign',foreign)
                    fund(mode,op);before=finance();n=posts()
                    foreign_url=remote_existing(foreign)
                    step(mode,op,'pending','pg_create_name_identity_conflict')
                    pinned=rows(op)[0]
                    counts=sql("SELECT COUNT(*) FROM orders_list; SELECT COUNT(*) FROM service_effects; SELECT COUNT(*) FROM add_link")
                    adopt(foreign_url,expect_error='provider_adoption_username_conflict')
                    assert sql("SELECT COUNT(*) FROM orders_list; SELECT COUNT(*) FROM service_effects; SELECT COUNT(*) FROM add_link")==counts
                    retry(op);step(mode,op,'pending','pg_create_name_identity_conflict')
                    assert rows(op)[0]==pinned and posts()==n and finance()==before and not faults and not errors
                    sql(f"UPDATE service_operations SET next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 DAY) WHERE id={op}")
                    cases.append(mode+'_import_create_physical_lock_read_committed_and_original_fence')
            if 'bulk' in active and 'strict' in modes:
                # Actual large BUY: every Native name and original order ID
                # is present in exactly one bounded report per recipient.
                mode='strict'
                sql('UPDATE users SET wallet=50000 WHERE userid=1001; UPDATE server_info SET ucount=100 WHERE id=2')
                # Exercise continuation boundaries with realistic larger IDs.
                sql('ALTER TABLE orders_list AUTO_INCREMENT=1000000')
                op=issue(mode,'bulk-report-'+('x'*76),42)
                fund(mode,op)
                for i in range(42):
                    step(mode,op,'applied')
                    step(mode,op,'completed' if i==41 else 'progressed')
                names=sql(f"SELECT remote_username,order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{op}' ORDER BY ordinal").splitlines()
                assert len(names)==42 and all(len(v.split('\t')[0])>=80 for v in names),names
                before=finance();n=len(requests)
                max_wire=0;max_display=0
                for role in ('service_admin','service_channel'):
                    ids=list(map(int,sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={op} AND role='{role}' AND (stage='service_completed' OR stage LIKE 'service_completed_p%') ORDER BY id").splitlines()))
                    assert len(ids)>1,(role,ids)
                    bodies=[]
                    for rid in ids:
                        assert php(mode,'followup',id=rid)=='acknowledged'
                        assert php(mode,'followup',id=rid)=='acknowledged'
                        assert sql(f"SELECT COUNT(*) FROM fixture_followup WHERE intent_id={rid}")=='1'
                        # The batch client escapes line breaks and backslashes.
                        # Verify the actual wire body, not its SQL display.
                        body=bytes.fromhex(sql(f"SELECT HEX(text) FROM fixture_followup WHERE intent_id={rid}")).decode('utf-8')
                        size=len(body.encode('utf-8'))
                        assert size==int(sql(f"SELECT OCTET_LENGTH(text) FROM fixture_followup WHERE intent_id={rid}"))
                        assert size<=4000,(role,rid,size)
                        max_wire=max(max_wire,size)
                        max_display=max(max_display,len(sql(f"SELECT text FROM fixture_followup WHERE intent_id={rid}").encode('utf-8')))
                        bodies.append(body)
                    for line in names:
                        name,oid=line.split('\t')
                        assert sum(f'<code>{name}</code> (#{oid})' in body for body in bodies)==1,(role,name,oid)
                assert finance()==before and len(requests)==n
                assert max_display>max_wire,(max_wire,max_display)
                cases.append('actual_large_buy_all_names_bounded_durable_owner_channel_reports')
                def page_dispositions(op,stage):
                    pages=sql(f"SELECT id,stage FROM payment_followup_intents WHERE service_operation_id={op} AND stage LIKE '{stage}_p%' ORDER BY id").splitlines()
                    assert pages,(op,stage)
                    expected={};original={}
                    for row in pages:
                        ident,page=row.split('\t');ident=int(ident)
                        assert php(mode,'followup',id=ident)=='acknowledged'
                        wire=sql(f"SELECT HEX(text),COALESCE(HEX(keys_json),'NULL') FROM fixture_followup WHERE intent_id={ident}")
                        key=(page,wire)
                        reference=sql(f"SELECT COALESCE(body_source_intent_id,0) FROM payment_followup_intents WHERE id={ident}")
                        if key in original and reference!='0':
                            assert int(reference)==original[key],(ident,reference,original[key])
                            expected[ident]='shared'
                        else:
                            expected[ident]='duplicate' if key in original else 'canonical'
                        original.setdefault(key,ident)
                    assert 'shared' in expected.values() or 'duplicate' in expected.values(),expected
                    return expected
                completed=page_dispositions(op,'service_completed')
                age_followups(op,completed)
                audit_followups(mode,op,completed,'service_completed_continuation')
                # Original partial bulk resolution must have real retained
                # account names, the original refund, and real continuation
                # pages, not fabricated stage labels.
                partial=issue(mode,'partial-report-'+('z'*72),42);fund(mode,partial)
                for _ in range(40):step(mode,partial,'applied');step(mode,partial,'progressed')
                faults.append('get_unavailable');step(mode,partial,'pending','pg_vendor_unavailable')
                plan=php(mode,'resolution_preview',id=partial,decision='refunded')
                assert plan and plan['retained']==40 and plan['refund']>0,plan
                result=php(mode,'resolve',id=partial,decision='refunded',token=plan['token'])
                assert result['status']=='refunded' and result['retained']==40,result
                resolved=page_dispositions(partial,'service_resolution')
                customer=int(sql(f"SELECT id FROM payment_followup_intents WHERE service_operation_id={partial} AND stage='service_resolution' AND role='service_customer'"))
                assert php(mode,'followup',id=customer)=='acknowledged'
                resolved[customer]='projection';age_followups(partial,resolved)
                audit_followups(mode,partial,resolved,'service_partial_refund_continuation_and_customer')
                cases.append('terminal_service_continuations_and_partial_refund_exact_original_deduplication')

            if 'plan-recovery' in active:
                for mode in modes:
                    plan_recovery_cases(mode)
                    assert not faults and not errors,(faults,errors)
            if 'referral' in active:
                for mode in modes:
                    agent_referral_cases(mode)
                    assert not faults and not errors,(faults,errors)
            if 'resolution' in active:
                for mode in modes:
                    resolution_cases(mode)
                    assert not faults and not errors,(faults,errors)
            if 'payment-actions' in active:
                sql("""UPDATE users SET wallet=50000,refered_by=0,step='none',is_agent=0 WHERE userid=1001;
                    UPDATE server_info SET ucount=100,state=1,active=1 WHERE id=2;
                    UPDATE server_plans SET duration_seconds=2592000,volume_bytes=2147483648,price=100,active=1 WHERE id=7;
                    DELETE FROM setting WHERE type='BOT_STATES'; INSERT INTO setting(type,value) VALUES ('BOT_STATES','{"sellState":"on","walletState":"on","cartToCartState":"on","renewAccountState":"on","increaseTimeState":"on","increaseVolumeState":"on","plandelkhahState":"on","gbPrice":10,"dayPrice":20}')""")
                for mode in modes:
                    def new_invoice(label,typ,**kw):
                        h=mode+'-action-'+label
                        p=php(mode,'checkout_insert',hash=h,type=typ,price=100,**kw)
                        assert p>0,(label,p,last_diagnostics)
                        return h,p
                    def check_action(h,p,staff=False,legacy=None):
                        op='telegram_approval' if staff else 'telegram_wallet'
                        action=('pa_' if staff else 'pw_')+h
                        before=finance();n=len(requests)
                        if legacy:
                            php(mode,op,callback=legacy+h)
                        php(mode,op,callback=action,sender=1001 if staff else 9002)
                        php(mode,op,callback=action,group=True)
                        assert finance()==before and len(requests)==n
                        if staff:
                            assert sql(f"SELECT state FROM pays WHERE id={p}")=='have_sent'
                        else:
                            assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={p}")=='1'
                        php(mode,op,callback=action)
                        row=sql(f"SELECT state,COALESCE(checkout_operation_id,0) FROM pays WHERE id={p}").split('\t')
                        assert row[0]==('paid' if staff else 'paid_with_wallet'),(h,row,last_diagnostics)
                        sid=int(row[1])
                        if staff:
                            assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='payment_credit' AND source_ref='{p}'")=='1'
                        if sid:
                            assert sql(f"SELECT stage FROM service_operations WHERE id={sid}")=='completed'
                            assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{sid}'")=='1'
                        after=finance();writes=[r for r in requests if r[0] in ('POST','PUT','PLAN_PUT','RESET','DELETE')]
                        php(mode,op,callback=action)
                        assert finance()==after and [r for r in requests if r[0] in ('POST','PUT','PLAN_PUT','RESET','DELETE')]==writes
                        return sid
                    h,p=new_invoice('wallet-buy','BUY_SUB')
                    sid=check_action(h,p,legacy='payBuyWithWallet')
                    order=int(sql(f"SELECT order_id FROM service_effects WHERE source_kind='service_operation' AND source_ref='{sid}'"))
                    assert order>0
                    sql("INSERT INTO increase_day(volume,price) VALUES (5,100) ON DUPLICATE KEY UPDATE price=VALUES(price); INSERT INTO increase_plan(volume,price) VALUES (5,100) ON DUPLICATE KEY UPDATE price=VALUES(price)")
                    day=int(sql("SELECT MAX(id) FROM increase_day WHERE volume=5 AND server_id IS NULL"))
                    vol=int(sql("SELECT MAX(id) FROM increase_plan WHERE volume=5 AND server_id IS NULL"))
                    subjects=[
                        ('buy','BUY_SUB',{},'payBuyWithWallet','accept'),
                        ('custom','BUY_SUB',dict(days=4,volume=4,description=mode+'-action-custom'),'payCustomWithWallet','accCustom'),
                        ('renew','RENEW_ACCOUNT',dict(order=order),'payRenewWithWallet','approveRenewAcc'),
                        ('day',f'INCREASE_DAY_{order}_{day}',dict(order=order,days=5,addon_kind='day',offer=day),'payIncreaseDayWithWallet','approveIncreaseDay'),
                        ('volume',f'INCREASE_VOLUME_{order}_{vol}',dict(order=order,volume=5,addon_kind='volume',offer=vol),'payIncreaseWithWallet','approveIncreaseVolume'),
                        ('topup','INCREASE_WALLET',{},None,'approvePayment')]
                    for label,typ,kw,old_wallet,old_approve in subjects:
                        if old_wallet and label!='buy':
                            h,p=new_invoice('wallet-'+label,typ,**kw)
                            check_action(h,p,legacy=old_wallet)
                        if label=='custom':kw=dict(kw,description=mode+'-approval-custom')
                        h,p=new_invoice('staff-'+label,typ,**kw)
                        assert php(mode,'checkout_manual',pay=p,submit=True),(label,last_diagnostics)
                        check_action(h,p,staff=True,legacy=old_approve)
                    cases.append(mode+'_single_wallet_and_staff_dispatch_all_original_subjects')
            if 'delivery-identity' in active:
                for mode in modes:
                    # Isolate scheduling without modifying historical packets or attempts.
                    sql("UPDATE payment_delivery_intents SET next_attempt_at=DATE_ADD(NOW(6),INTERVAL 1 HOUR) WHERE state IN ('pending','dispatching')")
                    def identity_delivery(tag):
                        sid=issue(mode,mode+'-delivery-identity-'+tag)
                        fund(mode,sid);step(mode,sid,'applied');step(mode,sid,'completed')
                        did=int(sql(f"SELECT id FROM payment_delivery_intents WHERE service_operation_id={sid}"))
                        assert sql(f"SELECT part_count FROM payment_delivery_intents WHERE id={did}")=='2'
                        return did
                    # Both fresh intents are due without a fabricated old timestamp.
                    bad=identity_delivery('blocked');good=identity_delivery('fresh')
                    bad_order=int(sql(f"SELECT order_id FROM payment_delivery_intents WHERE id={bad}"))
                    sql(f"UPDATE orders_list SET uuid='fixture-obsolete-credential' WHERE id={bad_order}")
                    before=finance();n=len(requests)
                    assert php(mode,'maintain_delivery',limit=2)==dict(checked=2,acknowledged=1,unknown=0,deferred=1)
                    assert sql(f"SELECT COUNT(*) FROM payment_delivery_attempts WHERE intent_id={bad}")=='0'
                    assert sql(f"SELECT COUNT(*) FROM payment_delivery_attempts WHERE intent_id={good} AND result='acknowledged' AND ack_chat_id=1001 AND ack_message_id>0")=='2'
                    assert sql(f"SELECT next_attempt_at>NOW(6) FROM payment_delivery_intents WHERE id={bad}")=='1'
                    assert finance()==before and len(requests)==n
                    cases.append(mode+'_new_delivery_due_immediately_and_failed_preflight_yields')
                    # Malformed or foreign success cannot certify either a photo or text.
                    for i,response in enumerate([dict(ok=True),dict(ok=True,result=dict(chat=dict(id=9001),message_id=22)),dict(ok=True,result=dict(chat=dict(id=1001),message_id=0)),dict(ok=True,error_code=400,result=dict(chat=dict(id=1001),message_id=22))]):
                        did=identity_delivery('malformed-'+str(i))
                        before=finance();n=len(requests)
                        part=1+i%2
                        assert php(mode,'deliver',id=did,responses={part:response})=='unknown'
                        assert sql(f"SELECT COUNT(*) FROM payment_delivery_attempts WHERE intent_id={did} AND result='unknown' AND ack_chat_id IS NULL AND ack_message_id IS NULL")=='1'
                        assert sql(f"SELECT COUNT(*) FROM payment_delivery_attempts WHERE intent_id={did} AND result='acknowledged' AND ack_chat_id=1001 AND ack_message_id>0")=='1'
                        assert php(mode,'deliver',id=did)=='unknown'
                        assert sql(f"SELECT COUNT(*) FROM fixture_telegram WHERE intent_id={did}")=='2'
                        assert finance()==before and len(requests)==n
                    cases.append(mode+'_customer_photo_text_ack_identity_and_independent_sibling')
            if 'reports' in active:
                sql("UPDATE users SET wallet=50000,refered_by=0 WHERE userid=1001; UPDATE server_info SET ucount=100 WHERE id=2")
                for mode in modes:
                    report_revision_cases(mode)
                    sql("UPDATE users SET step='none',is_agent=0,discount_percent=NULL WHERE userid=1001; UPDATE setting SET value=JSON_SET(value,'$.sellState','on','$.walletState','on') WHERE type='BOT_STATES'; UPDATE server_plans SET duration_seconds=2592000,volume_bytes=2147483648,price=100,active=1 WHERE id=7; UPDATE server_info SET active=1,state=1 WHERE id=2")
                    discount_lifecycle_cases(mode)
        finally:
            release.set();server.shutdown();server.server_close();thread.join(5)
    result=dict(complete=True,cases=len(cases),checks=cases,requests=len(requests),posts=posts(),
        section=args.section,mysqli_modes=list(modes),retention_metrics=retention_metrics)
    if args.report:args.report.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))

if __name__=='__main__':main()
