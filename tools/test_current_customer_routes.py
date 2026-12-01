#!/usr/bin/env python3
"""Current consumer regression for content ownership, catalogue and checkout UI.

All actual route source is used against disposable MariaDB. The Telegram
transport is an in-process recording double; no external network or secrets.
"""
from catalog_fixture import message as catalog_message
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import time

import database_fixture as owned
from database_fixture import sql_command

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
DRIVER=r'''<?php
declare(strict_types=1);
error_reporting(E_ALL);
set_error_handler(static function($n,$s){throw new ErrorException($s,0,$n);});
$root=$argv[1];$dbName=$argv[3];
$connection=new mysqli('localhost','root','',$dbName,0,$argv[2]);
$connection->set_charset('utf8mb4');
require $root.'/src/Purchase/Core.php';
require_once $root.'/src/Finance/CheckoutAdmission.php';
require_once $root.'/src/Admin/Access.php';
require_once $root.'/src/Presentation/MainMenu.php';
require_once $root.'/tools/source_scan.php';
require_once $root.'/src/Telegram/UserProfile.php';
foreach (['setUser','getMainKeys','getMainMenuButtonsKeys','getCategoriesKeys','RandomString'] as $name)
    eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
eval(achbotExtractFunction($root.'/bot.php','achbotWebhookIngressAuthenticated'));
$telegramWebhookSecret='Synthetic_Current_Routes_2026';
$_SERVER['REQUEST_METHOD']='POST';$_SERVER['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN']=$telegramWebhookSecret;
$spec=json_decode($argv[4],true,512,JSON_THROW_ON_ERROR);
if (isset($spec['fixture_native_loopback'])) {
    // Comparative route fixture can use the existing owned PasarGuard HTTP
    // peer only. It never loads any real configuration or credentials.
    $url=$spec['fixture_native_loopback'];
    if (!is_string($url) || !preg_match('#^http://127\\.0\\.0\\.1:[1-9][0-9]{0,4}$#D',$url) ||
        (!empty($spec['fixture_native_http_enabled']) && !in_array($spec['op'],['extensions','wallet','native_detail','native_auto_renew'],true)) ||
        (int)achbotProviderRow($connection,"SELECT COUNT(*) AS n FROM server_config WHERE panel_url<>?",'s',[$url])['n']!==0)
        throw new RuntimeException('fixture_native_endpoint');
    define('ACHBOT_PG_TEST_LOOPBACK',true);
}
// Only the isolated recording fixture seeds the non-secret bank quote suffix.
if (isset($spec['fixture_mt_seed'])) mt_srand((int)$spec['fixture_mt_seed']);
$from_id=(int)($spec['actor']??2001);$admin=9001;$chat_id=$from_id;
$botToken='999999:fixture-only';$botUsername='fixture_bot';$callbackId='fixture';$message_id=(int)($spec['message_id']??81);$username='fixture';$first_name='Fixture';
$userInfo=achbotProviderRow($connection,'SELECT * FROM users WHERE userid=?','i',[$from_id])??[];
$botState=json_decode(achbotProviderRow($connection,"SELECT value FROM setting WHERE type='BOT_STATES'")['value'],true);
$robotState=$botState['botState']??'on';$botUrl='https://fixture.invalid/';
$paymentKeys=json_decode(achbotProviderRow($connection,"SELECT value FROM setting WHERE type='PAYMENT_KEYS'")['value'],true)??[];
$nowpaymentsIpnSecret=$spec['ipn_secret']??'fixture-ipn-secret';
if (array_key_exists('settlement_policy',$spec))
    $nowpaymentsSettlementPolicy=$spec['settlement_policy'];
if (isset($spec['stale_state'])) $botState=array_replace($botState,$spec['stale_state']);
if (isset($spec['stale_keys'])) $paymentKeys=array_replace($paymentKeys,$spec['stale_keys']);
$cancelKey=json_encode(['keyboard'=>[[achbotMessage('legacy_buttons.cancel')]],'resize_keyboard'=>true]);$removeKeyboard=json_encode(['remove_keyboard'=>true]);$events=[];$inviteReward=0;$joinLink='https://t.me/fixture';
$channelLock=$spec['forced']??'';$joinMembershipVerified=$spec['member']??false;
$data=$spec['callback']??'';$text=$spec['text']??'';
$chat=(object)['id'=>(int)($spec['chat']??$from_id),'type'=>$spec['chat_type']??'private'];
$sender=(object)['id'=>$from_id,'first_name'=>'Fixture','username'=>'fixture'];
$update=$data!==''?(object)['callback_query'=>(object)['from'=>$sender,'data'=>$data,
    'message'=>(object)['chat'=>$chat,'message_id'=>$message_id,'from'=>(object)['id'=>999999,'is_bot'=>true],
      'reply_markup'=>(object)['inline_keyboard'=>[[(object)['callback_data'=>$data]]]]]]]:
    (object)['message'=>(object)['from'=>$sender,'chat'=>$chat,'message_id'=>(int)($spec['message_id']??82),'text'=>$text]];
$update->update_id=(int)($spec['update_id']??100001);
if (isset($update->callback_query)) $update->callback_query->id=(string)($spec['callback_id']??('fixture-'.$from_id.'-'.$update->update_id));
if (isset($update->message)) {
    $update->message->date=(int)($spec['message_date']??time());
    if (in_array($spec['op'],['discount_admin','promotion_admin'],true) && !isset($spec['message_id'])) $update->message->message_id=$update->update_id;
}

if (!empty($spec['unproven_button']) && isset($update->callback_query)) unset($update->callback_query->message->reply_markup);
if (isset($spec['photo']) && isset($update->message)) $update->message->photo=[(object)['file_id'=>$spec['photo']]];
// Explicit fixture-only barrier AFTER reading the actor's current row.
// Independent PHP requests overlap; one can be released after the other
// commits, proving both orders without depending on thread scheduling.
if (isset($spec['hold_after_cache'])) {
    $gate='achbot_fixture_'.(string)$spec['hold_after_cache'];
    if (!preg_match('/^achbot_fixture_[a-z0-9_]+$/D',$gate)) throw new RuntimeException('fixture_gate_invalid');
    file_put_contents(dirname($argv[2]).'/'.$gate.'.ready','cached');
    $locked=achbotProviderRow($connection,'SELECT GET_LOCK(?,15) AS acquired','s',[$gate]);
    if ((int)($locked['acquired']??0)!==1) throw new RuntimeException('fixture_gate_not_acquired');
    achbotProviderRow($connection,'SELECT RELEASE_LOCK(?) AS released','s',[$gate]);
}

/** Deterministic barrier in real route transport, never a SQL transaction.
 * Python holds the other connection until the exact interleaving is proven. */
function fixtureTransportGate(string $action): void {
    $spec=$GLOBALS['spec'];$db=$GLOBALS['connection'];
    if (($spec['transport_gate']??null)!==$action) return;
    if (!empty($GLOBALS['fixture_gate_entered'])) return;
    $GLOBALS['fixture_gate_entered']=true;
    $key=(string)($spec['gate_id']??'');
    if (!preg_match('/^[a-z0-9_]+$/D',$key)) throw new RuntimeException('fixture_transport_gate_invalid');
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']!==0)
        throw new RuntimeException('fixture_transport_in_sql_transaction');
    $pay=(int)$spec['gate_pay'];
    $lock=achbotProviderRow($db,'SELECT IS_USED_LOCK(?) AS holder,CONNECTION_ID() AS self','s',[achbotHostedWorkerLockName($db,$pay)]);
    if ($action==='merchant') {
        if ($lock['holder']!==null || !achbotProviderRow($db,"SELECT id FROM payment_attempts WHERE pay_row_id=? AND stage='creating'",'i',[$pay]))
            throw new RuntimeException('fixture_merchant_before_reservation_or_lease_release');
    } elseif ((int)$lock['holder']!==(int)$lock['self'])
        throw new RuntimeException('fixture_selector_without_original_lease');
    $path=dirname($GLOBALS['argv'][2]).'/gate_'.$key;
    file_put_contents($path.'.ready','ready');
    $until=microtime(true)+14;
    while (!is_file($path.'.go') && microtime(true)<$until) usleep(20000);
    if (!is_file($path.'.go')) throw new RuntimeException('fixture_transport_gate_timeout');
}
function sendMessage($text,$keys=null,$mode=null,$uid=null){
    $GLOBALS['events'][]=['send',$text,$keys,$mode];
    $ordinal=($GLOBALS['fixture_send_ordinal']??0);
    $GLOBALS['fixture_send_ordinal']=$ordinal+1;
    if (!isset($GLOBALS['spec']['gate_send_ordinal']) || $GLOBALS['spec']['gate_send_ordinal']===$ordinal)
        fixtureTransportGate('send');
    if (array_key_exists($ordinal,$GLOBALS['spec']['send_results']??[]))
        return json_decode(json_encode($GLOBALS['spec']['send_results'][$ordinal]));
    if (array_key_exists('send_result',$GLOBALS['spec'])) return json_decode(json_encode($GLOBALS['spec']['send_result']));
    $chat=(int)($uid??$GLOBALS['from_id']);
    $next=(int)achbotProviderRow($GLOBALS['connection'],'SELECT COALESCE(MAX(message_id),100) AS n FROM payment_message_refs WHERE chat_id=?','i',[$chat])['n'];
    return (object)['ok'=>true,'result'=>(object)['message_id'=>(int)($GLOBALS['spec']['sent_ids'][$ordinal]??$GLOBALS['spec']['sent_id']??$next+count($GLOBALS['events'])),'chat'=>(object)['id'=>$chat]]];
}
function editText($id,$text,$keys=null,$mode=null){$GLOBALS['events'][]=['edit',$text,$keys,$mode,$id];
    fixtureTransportGate('edit');
    $ordinal=($GLOBALS['fixture_edit_ordinal']??0);$GLOBALS['fixture_edit_ordinal']=$ordinal+1;
    if (array_key_exists($ordinal,$GLOBALS['spec']['edit_results']??[]))
        return json_decode(json_encode($GLOBALS['spec']['edit_results'][$ordinal]));
    if (array_key_exists('edit_result',$GLOBALS['spec'])) return json_decode(json_encode($GLOBALS['spec']['edit_result']));
    return (object)['ok'=>true,'result'=>(object)['message_id'=>(int)$id,'chat'=>(object)['id'=>(int)$GLOBALS['from_id']]]];}
function bot($method,$data=[]){
    if ($method==='editMessageText') return editText($data['message_id'],$data['text'],$data['reply_markup']??null,$data['parse_mode']??null);
    if ($method==='editMessageReplyMarkup') {$GLOBALS['events'][]=['markup',$data['message_id'],$data['reply_markup']??null];
        if (array_key_exists('markup_result',$GLOBALS['spec'])) return json_decode(json_encode($GLOBALS['spec']['markup_result']));
        return (object)['ok'=>true,'result'=>(object)['message_id'=>(int)$data['message_id'],'chat'=>(object)['id'=>(int)$data['chat_id']]]];}
    throw new RuntimeException('unexpected fixture bot method '.$method);
}
function delMessage(...$a){if (($GLOBALS['spec']['op']??'')==='manual_checkout' || !empty($GLOBALS['spec']['record_delete'])) $GLOBALS['events'][]=['delete',...$a];
    fixtureTransportGate('delete');
    return array_key_exists('delete_result',$GLOBALS['spec'])?json_decode(json_encode($GLOBALS['spec']['delete_result'])):(object)['ok'=>true,'result'=>true];}
function sendPhoto($file,$text,$keys=null,$mode=null,$uid=null){$GLOBALS['events'][]=['photo',$text,$keys,$mode,$uid,$file];return (object)['ok'=>true,'result'=>(object)['message_id'=>333,'chat'=>(object)['id'=>(int)$uid]]];}
function sendToAllAdmins(...$a){}
function alert(...$a){$GLOBALS['events'][]=['alert',...$a];}
function answerCallbackQuery(...$a){$GLOBALS['events'][]=['ack',...$a];}
function sendAction(...$a){}
function achbotNotifyAdmins(...$a){$GLOBALS['events'][]=['notice'];return true;}
function fixtureSection($start,$end){
    $source=file_get_contents($GLOBALS['root'].'/bot.php');
    $a=strpos($source,$start);$b=strpos($source,$end,$a);
    if ($a===false || $b===false) throw new RuntimeException('fixture_source_boundary');
    return str_replace('__DIR__',var_export($GLOBALS['root'],true),substr($source,$a,$b-$a));
}
register_shutdown_function(static function(){
    global $events,$connection,$from_id;
    $u=achbotProviderRow($connection,'SELECT step,wallet,first_start FROM users WHERE userid=?','i',[$from_id]);
    $out=['events'=>$events,'user'=>$u];
    if (($GLOBALS['spec']['op']??'')==='browser_issue') {
        $out['http']=http_response_code()?:200;$out['page_bytes']=ob_get_level()>0?strlen(ob_get_clean()):0;
    }
    echo json_encode($out,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
});
if (!achbotAdminRequestAllowed($data,$text,(string)($userInfo['step']??''))) {achbotAdminDeny();return;}
switch($spec['op']){
case 'public':
    eval(fixtureSection("if (preg_match('/\\AshowMainButtonAns", "require __DIR__ . '/src/Agent/Rejected.php'"));
    break;
case 'delete_main':
    eval(fixtureSection("if(preg_match('/\\AdelMainButton", 'if($data == "addNewMainButton"'));
    break;
case 'cancel_idle':
    eval(fixtureSection("// Final ordinary-editor cancellation", "\n?>"));
    break;
case 'exemption':
    eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php','achbotHandleChannelExemption')));
    achbotHandleChannelExemption($data,$text,$userInfo);
    break;
case 'promotion_admin':
    require $root.'/src/Finance/Routes/PromotionAdministration.php';break;
case 'promotion_report':
    require_once $root.'/src/Finance/PromotionReports.php';
    $events[]=['report',achbotPromotionReport($connection,(int)$spec['rule'],...($spec['filter']??[]))];break;
case 'discount_admin':
    require_once $root.'/settings/jdf.php';
    require_once $root.'/src/Finance/Discounts.php';
    require $root.'/src/Finance/Routes/DiscountAdministration.php';
    break;
case 'plan_admin':
    function getPlanDetailsKeys($id){return json_encode(['inline_keyboard'=>[]]);}
    require $root.'/src/Plans/Administration.php';
    break;
case 'order_agent':
    require_once $root.'/src/Telegram/Conversation.php';
    function showOrderManagementPanel($order,$message){$GLOBALS['events'][]=['order_flag',(int)$order['id'],(int)$order['agent_bought']];}
    $src=file_get_contents($root.'/src/Subscription/OrderManagement.php');
    $start=strpos($src,"if (preg_match('/^toggleOrderAgent_");
    $end=strpos($src,'// This read-only action observes',$start);
    if ($start===false || $end===false) throw new RuntimeException('fixture_order_agent_boundary');
    eval(substr($src,$start,$end-$start));
    break;
case 'plan_category':
    require $root.'/src/Plans/Categories.php';break;
case 'addon_admin':
    require $root.'/src/Plans/Intervals.php';break;
case 'ticket':
    require_once $root.'/src/Support/Routes.php';
    achbotSupportRoute($connection,$from_id,$update,$userInfo,$cancelKey,$removeKeyboard);break;
case 'menu':
    $events[]=['menu',achbotMainMenuForContext($connection,$userInfo,$from_id,$admin,$botState)];break;
case 'profile':
    eval(fixtureSection('if($data=="myInfo"){', "if ((\$achbotV8Result = require __DIR__ . '/src/Finance/Routes/WalletTransfer.php')"));break;
case 'wallet_transfer':
    require $root.'/src/Finance/Routes/WalletTransfer.php';break;
case 'capacity':
    eval(fixtureSection('if($data=="availableServers2"', "if ((require __DIR__ . '/src/Agent/Applications.php'"));break;
case 'entry':
    require $root.'/src/Purchase/EntryAndBulk.php';break;
case 'trial_catalogue':
    require $root.'/src/Purchase/TrialCatalogue.php';break;
case 'catalogue':
    require $root.'/src/Purchase/Catalogue.php';break;
case 'standard':
    require $root.'/src/Purchase/SelectPlan.php';break;
case 'seed_order':
    // Disposable Native linkage fixture. Commercial cases exercise the actual
    // issue/fund boundary; no remote creation is simulated as a live result.
    $trial=(bool)($spec['trial']??false);$recorded=(bool)($spec['recorded']??false);$plan=$trial?14:7;
    $price=$trial?0:100;$remark=$recorded?'fixture-recorded':($trial?'fixture-trial':'fixture-linked');
    $remote=$recorded?12347:($trial?12346:12345);
    $connection->begin_transaction();
    $op=null;$oldPay=null;
    if ($recorded) {
        // Evidence shape produced by the retired paid CREATE writer, not
        // a new Wallet operation or fabricated payment settlement.
        $s=achbotProviderStatement($connection,"INSERT INTO pays(hash_id,user_id,type,plan_id,server_id,volume,day,price,request_date,state,agent_count)
            VALUES ('fixture-recorded-buy',?,'BUY_SUB',7,2,0,0,100,?,'approved',0)",'ii',[$from_id,time()]);
        $oldPay=$s->insert_id;$s->close();
    } elseif (!$trial) {
        $op=achbotServiceIssueLocked($connection,$from_id,'fixture','existing-order-'.$from_id,
            ['kind'=>'BUY','variant'=>'standard','price'=>$price,'server_id'=>2,'plan_id'=>$plan,'order_id'=>0,
                'quantity'=>1,'days'=>30,'volume'=>2,'remark'=>$remark,'uuid'=>'','naming_mode'=>'manual','explicit_name'=>true]);
        if (achbotServiceFundLocked($connection,$from_id,$op)!=='funded') throw new RuntimeException('fixture_fund');
    }
    $snap=achbotProviderSnapshot($connection,2,$plan);
    $json=json_encode($snap,JSON_THROW_ON_ERROR);
    $endpoint=$snap['endpoint_sha256'];$key='pg:'.$snap['instance_key'];
    $operation=str_repeat($recorded?'d':($trial?'c':'b'),32);$marker='achbot:v1:'.$operation;
    $created='2026-01-01T00:00:00Z';$expire=time()+86400;
    $entitlement=json_encode(['group_ids'=>[1],'data_limit'=>2147483648,'expire'=>$expire,'status'=>'active']);
    $s=achbotProviderStatement($connection,"INSERT INTO orders_list (userid,token,transid,fileid,server_id,remark,uuid,expire_date,link,amount,status,date) VALUES (?,'fixture','fixture',?,2,?,'fixture-uuid',?,'fixture',?,1,?)",'iisiis',[$from_id,$plan,$remark,$expire,$price,(string)time()]);
    $oid=$s->insert_id;$s->close();
    $s=achbotProviderStatement($connection,"INSERT INTO service_effects(pay_row_id,source_kind,source_ref,actor_userid,ordinal,operation_id,effect_kind,target_server_id,target_key,endpoint_sha256,plan_id,remote_username,requested_expire,requested_bytes,request_sha256,state,order_id,verified_at,provider_snapshot,provider_reference_id,provider_connection_id,provider_remote_user_id,provider_remote_created_at,provider_operation_marker,provider_entitlement_snapshot,provider_state,provider_verified_at) VALUES (?,?,?,?,1,?,'create',2,?,?,?, ?,?,2147483648,?,'local_recorded',?,NOW(),?,?,2,?,?,?,?,'linked',NOW())",
        'ississsisisisiisss',[$oldPay,$recorded?null:($trial?'free_trial':'service_operation'),$recorded?null:($trial?'trial:'.$from_id:(string)$op),$recorded?null:$from_id,$operation,$key,$endpoint,$plan,$remark,$expire,hash('sha256',$json),$oid,$json,$remote,$remote,$created,$marker,$entitlement]);
    $effect=$s->insert_id;$s->close();
    achbotProviderBindOrder($connection,['effect_id'=>(int)$effect,'remote_user_id'=>$remote,'remote_created_at'=>$created],(int)$oid);
    if (!$trial && !$recorded) {
        $s=achbotProviderStatement($connection,"UPDATE service_operations SET stage='completed',next_attempt_at=NULL WHERE id=?",'i',[$op]);$s->close();
    }
    $connection->commit();
    $events[]=['order',$oid];break;
case 'recorded_eligibility':
    require_once $root.'/src/Subscription/AccountDetails.php';
    $o=achbotProviderRow($connection,'SELECT * FROM orders_list WHERE id=?','i',[(int)$spec['order']]);
    $a=\AchBot\Subscription\AccountDetails\orderPlanActions($connection,$o);
    $connection->begin_transaction();
    try {
        $o=achbotProviderRow($connection,'SELECT * FROM orders_list WHERE id=? FOR UPDATE','i',[(int)$spec['order']]);
        $eligible=achbotOrderMayUsePaidPlan($connection,$o,true);
        $managed=[];
        foreach (['RENEW','ADD_TIME','ADD_VOLUME'] as $kind)
            $managed[]=achbotManagedServicePlan($connection,$o,$kind,$botState,true)!==null;
        $managed[]=achbotManagedServicePlan($connection,$o,'RENEW',$botState,true,true)!==null;
        $connection->rollback();
    } catch (Throwable $e) {$connection->rollback();throw $e;}
    $events[]=['eligibility',$eligible,$a['choose'],$a['paid']!==null,$managed];
    break;
case 'recorded_detail':
    require_once $root.'/settings/jdf.php';
    require_once $root.'/src/Subscription/AccountDetails.php';
    foreach (['buildSubscriptionPresentation','buildConfigMessage'] as $name)
        eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
    $o=achbotProviderRow($connection,'SELECT * FROM orders_list WHERE id=?','i',[(int)$spec['order']]);
    // Authenticated-read packet seam. No external request is made; render
    // and commercial/native SQL admission below are real current source.
    $remote=(object)['username'=>$o['remark'],'status'=>'active','expire'=>time()+86400,
        'data_limit'=>(int)($spec['quota']??2147483648),'used_traffic'=>10,
        'subscription_url'=>'https://sub.fixture.invalid/token','links'=>[],
        'provider_render_proof'=>['provider'=>'pasarguard','server_id'=>(int)$o['server_id'],'username'=>$o['remark']]];
    $detail=\AchBot\Subscription\AccountDetails\getOrderDetailKeys($from_id,(int)$o['id'],0,$remote);
    if ($detail!==null) $events[]=['edit',$detail['msg'],$detail['keyboard'],'HTML'];
    break;
case 'native_detail':
case 'native_auto_renew':
    if (!isset($spec['fixture_native_loopback'])) throw new RuntimeException('fixture_native_required');
    require_once $root.'/settings/jdf.php';
    require_once $root.'/src/Subscription/AccountDetails.php';
    foreach (['buildSubscriptionPresentation','buildConfigMessage','getOrderDetailKeys','getUserOrderDetailKeys'] as $name)
        eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
    if ($spec['op']==='native_detail') {
        $detail=getOrderDetailKeys($from_id,(int)$spec['order']);
        if ($detail!==null) $events[]=['edit',$detail['msg'],$detail['keyboard'],'HTML'];
    } else {
        $source=file_get_contents($root.'/config.php');
        $a=strpos($source,"if (preg_match('/^(toggleAutoRenew|adminToggleAutoRenew)");
        $b=$a===false?false:strpos($source,'// END create user and admin get order detail',$a);
        if ($a===false || $b===false) throw new RuntimeException('fixture_renew_consent_boundary');
        eval(str_replace('__DIR__',var_export($root,true),substr($source,$a,$b-$a)));
    }
    break;
case 'extensions':
    require $root.'/src/Finance/Routes/Extensions.php';break;
case 'topup':
    require_once $root.'/src/Finance/WalletStart.php';
    $events[]=['topup',startWalletPayment($connection,$botUrl,$from_id,
        100000,(string)$userInfo['step'],(int)$update->update_id,$message_id)];
    break;
case 'wallet_bonus_recovery_fixture':
    require_once $root.'/src/Finance/WalletPromotions.php';
    require_once $root.'/src/Finance/PaymentCredit.php';
    $events[]=['recovered',achbotWalletTopupRecoverBatch($connection,9001,45)];break;
case 'wallet_gift':
    require $root.'/src/Finance/Routes/WalletGift.php';break;
case 'wallet_recharge':
    require $root.'/src/Finance/Routes/WalletRecharge.php';break;
case 'manual_checkout':
    require $root.'/src/Finance/Routes/ManualCheckout.php';break;
case 'manual_claim':
    $pay=achbotProviderRow($connection,'SELECT * FROM pays WHERE id=?','i',[(int)$spec['pay']]);
    $events[]=['claim',achbotManualClaim($connection,$pay,$spec['method'],$from_id,$spec['network']??null,$spec['mode']??'standard')];
    break;
case 'discount_issue_fixture':
    require_once $root.'/src/Finance/ManualReceipt.php';
    try {
        $events[]=['issue',achbotManualReceiptIssue($connection,(int)$spec['pay'],$from_id,
            $spec['method']??'bank_transfer',null,$spec['network']??null,$botState,$spec['mode']??'standard',$spec['hash'])['status']];
    } catch (DomainException $e) {$events[]=['denied',$e->getMessage()];}
    catch (AchbotProviderStorageException|mysqli_sql_exception $e) {
        $errno=$e instanceof AchbotProviderStorageException?$e->sqlErrno:(int)$e->getCode();
        if (!in_array($errno,[1205,1213,1020],true)) throw $e;
        $events[]=['contention',$errno];
    }
    break;
case 'legacy_discount_receipt_fixture':
    // Reconstruct only the sealed pre-journal shape, not a legacy writer.
    require_once $root.'/src/Finance/ManualReceipt.php';
    $id=(int)$spec['pay'];
    $connection->begin_transaction();
    achbotCheckoutPayLocked($connection,$id,$from_id);
    $st=achbotProviderStatement($connection,'UPDATE pays SET price=80 WHERE id=?','i',[$id]);$st->close();
    $p=achbotProviderRow($connection,'SELECT * FROM pays WHERE id=? FOR UPDATE','i',[$id]);
    $q=achbotCheckoutDraftRequestLocked($connection,$p,$botState);
    $st=achbotProviderStatement($connection,"UPDATE pays SET checkout_draft_context=JSON_SET(checkout_draft_context,'$.discount_applied',JSON_EXTRACT('true','$')) WHERE id=?",'i',[$id]);$st->close();
    $p=achbotProviderRow($connection,'SELECT * FROM pays WHERE id=? FOR UPDATE','i',[$id]);
    $q['policy']['checkout']['fingerprint']=achbotCheckoutDraftFingerprint($p);
    $op=achbotServiceIssueLocked($connection,$from_id,'checkout',(string)$id,$q);
    $st=achbotProviderStatement($connection,'UPDATE pays SET checkout_operation_id=? WHERE id=?','ii',[$op,$id]);$st->close();
    $connection->commit();
    $events[]=['legacy_issue',achbotManualReceiptIssue($connection,$id,$from_id,'bank_transfer',$op)['status']];
    break;
case 'discount_expire_fixture':
    $events[]=['expire',achbotPayUxExpireInvoice($connection,(int)$spec['pay'],(int)$spec['clock'])];break;
case 'discount_evidence_fixture':
    require_once $root.'/src/Finance/ReceiptNotices.php';
    $pay=achbotProviderRow($connection,'SELECT * FROM pays WHERE id=?','i',[(int)$spec['pay']]);
    $events[]=['admit',achbotManualAdmitReceipt($connection,$pay,$spec['method']??'bank_transfer',$from_id,
        'fixture_discount_receipt','fixture',json_encode(['inline_keyboard'=>[[['text'=>'approve','callback_data'=>achbotManualApprovalCallbackData($pay)]]]]),$spec['mode']??'standard')];break;
case 'discount_refund_fixture':
    require_once $root.'/src/Services/Resolution.php';
    $id=(int)$spec['operation'];
    $plan=achbotServiceResolutionPreview($connection,$id,9001,9001);
    $events[]=['refund',achbotServiceResolve($connection,$id,9001,9001,'refunded',achbotServiceResolutionToken($plan,9001,'refunded'))];break;
case 'settle_fixture':
    require_once $root.'/src/Finance/FundingCheckout.php';
    $events[]=['settle',achbotCheckoutSettleReceipt($connection,(int)$spec['pay'],$from_id,'manual',[],9001,9001)];
    break;
case 'dispatch_fixture':
    require_once $root.'/src/Finance/FollowupOutbox.php';
    $events[]=['dispatch',achbotFollowupDispatchOne($connection,(int)$spec['intent'])];
    break;
case 'staff_notice':
    require_once $root.'/src/Finance/ApiPayments.php';
    $events[]=['staff_notice',achbotApiPaymentNotice($connection,(int)$spec['pay'])];break;
case 'catalogue_back':
    $events[]=['catalogue_back',achbotPayUxNavigateBack($connection,$from_id,$message_id,'fixture catalogue',json_encode(['inline_keyboard'=>[]]))];break;
case 'projection':
    $events[]=['projection',achbotPayUxSyncMessages($connection,(int)$spec['pay'])];break;
case 'payment_status':
    require $root.'/src/Finance/Routes/PrePayment.php';break;
case 'renew':
    require $root.'/src/Finance/Routes/RenewalCheckout.php';break;
case 'discount':
    require $root.'/src/Finance/Routes/DiscountEntry.php';break;
case 'browser_issue':
    // Actual public checkout controller, no external merchant transport.
    // The SOAP seam records the exact reserved amount and returns a
    // deterministic synthetic authority, never a live provider request.
    if (class_exists('SoapClient',false)) throw new RuntimeException('fixture_real_soap_must_not_load');
    class SoapClient {
        function __construct($wsdl,$opts) {
            if ($wsdl!=='https://www.zarinpal.com/pg/services/WebGate/wsdl')
                throw new RuntimeException('fixture_browser_merchant_endpoint');
        }
        function PaymentRequest($args) {
            $db=$GLOBALS['connection'];
            if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']!==0)
                throw new RuntimeException('fixture_browser_merchant_in_transaction');
            $GLOBALS['events'][]=['merchant',(int)$args['Amount']];
            fixtureTransportGate('merchant');
            return (object)['Status'=>100,'Authority'=>'fixture-browser-'.$GLOBALS['spec']['pay']];
        }
    }
    $_GET=['zarinpal'=>'','hash_id'=>$spec['hash']];
    ob_start();
    require $root.'/pay/checkout.php';break;
case 'selector_recover':
    require_once $root.'/src/Purchase/CheckoutPresentation.php';
    $events[]=['recover',achbotRenderNewCheckoutDraft($connection,(int)$spec['pay'],$from_id,$botState,$botUrl)];
    break;
case 'wallet':
    try {$events[]=['wallet',achbotCheckoutWallet($connection,$spec['hash'],$from_id, $botState)];}
    catch (DomainException $e) {if (empty($spec['expect_denied'])) throw $e; $events[]=['denied',$e->getMessage()];}
    catch (mysqli_sql_exception $e) {
        // MariaDB snapshot isolation may refuse a locking CURRENT read of
        // a concurrently modified row (ER_CHECKREAD). Only that precise
        // refusal is accepted in the synchronized test, followed by a
        // fresh transaction that must observe the revoked policy.
        if (empty($spec['expect_conflict']) || (int)$e->getCode()!==1020) throw $e;
        $events[]=['snapshot_conflict',(int)$e->getCode()];
    }
    break;
case 'shortcut':
    // Actual current ban and membership/registration/phone/home source.
    eval(fixtureSection("if ((\$userInfo['step'] ?? null) ===", '$checkSpam = checkSpam();'));
    eval(fixtureSection('// "عضو شدم" is a navigation continuation', "if ((require __DIR__.'/src/Finance/Routes/ManualCheckout.php')"));
    break;
default:throw new RuntimeException('unknown fixture route');
}
'''
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--run-disposable',required=True,action='store_true')
    p.add_argument('--report',type=Path)
    args=p.parse_args();cases=[]
    with owned.owned_database(ROOT/'database/current-schema.sql') as (w,env):
        def sql(q):return sql_command(w,env,q,DB).strip()
        driver=w/'customer-routes.php';driver.write_text(DRIVER)
        event_sequence=iter(range(100001,200001))
        def run(op,**kw):
            if op in ('discount','discount_admin') and 'update_id' not in kw: kw['update_id']=next(event_sequence)
            # Discount callbacks must target the actual current selector
            # recorded by the prior acknowledged send, not a reused fake ID.
            if op=='discount' and kw.get('callback','').startswith(('dsc_','dsr_')) and 'message_id' not in kw:
                ref=kw['callback'][4:]
                assert all(c in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in ref)
                mid=sql(f"SELECT r.message_id FROM payment_message_refs r JOIN pays p ON p.id=r.pay_row_id WHERE p.hash_id='{ref}' AND p.user_id={int(kw.get('actor',2001))} AND r.purpose IN ('selector','replace_wait') AND r.retired_reason IS NULL ORDER BY r.id DESC LIMIT 1")
                if mid:kw['message_id']=int(mid)

            # Match the existing hosted fixture: never load the real SOAP
            # extension in the process that supplies the merchant double.
            # Other route tests retain their normal PHP configuration.
            php=['php']
            if op=='browser_issue':
                php+=['-n']+[arg for extension in ('mysqlnd','mysqli','mbstring','ctype','iconv','tokenizer')
                    for arg in ('-d','extension='+extension)]
            args=php+['-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**kw))]
            r=subprocess.run(args,env=env,capture_output=True,text=True,timeout=20)
            assert r.returncode==0,(op,kw,r.returncode,r.stdout[-1200:],r.stderr[-1600:])
            for line in r.stderr.splitlines():
                if op=='exemption' and kw.get('update_id')==499 and 'admin_channel_exemption_source_or_commit_unconfirmed' in line:
                    continue
                assert line.startswith('[AChBot] '),(op,line)
                diagnostic=json.loads(line[len('[AChBot] '):])
                assert (op=='discount_admin' and diagnostic['event']=='achbot.finance.discount_history_invalid'
                    and diagnostic.get('discount_id')==990 and diagnostic.get('reason')=='discount_history_invalid') or (op=='addon_admin' and diagnostic['event']=='achbot.addon.admin_scope_deferred') or (op=='addon_admin' and kw.get('expected_addon_conflict') and diagnostic['event']=='achbot.addon.admin_write_deferred' and diagnostic['reason']=='addon_admin_duplicate_scope') or (
                    op=='extensions' and diagnostic['event']=='achbot.addon.route_deferred' and
                    diagnostic.get('action') in ('day_list','day_quote','volume_list','volume_quote') and
                    isinstance(diagnostic.get('order_id'),int) and isinstance(diagnostic.get('server_id'),int)) or (op in ('manual_claim','manual_checkout') and diagnostic['event']=='achbot.finance.checkout_manual_admission_deferred') or (
                    op=='discount' and 'delete_result' in kw and
                    diagnostic['event']=='achbot.finance.checkout_selector_cleanup_deferred' and
                    diagnostic['reason']=='checkout_selector_cleanup_unconfirmed') or (
                    op=='discount' and 'typed_publication_fault' in kw and
                    diagnostic['event']=='achbot.finance.checkout_selector_deferred' and
                    diagnostic['reason']=='checkout_selector_unconfirmed') or (
                    op=='shortcut' and diagnostic['event']=='achbot.delivery.followup_result' and
                    diagnostic.get('operational_ref','').startswith('welcome:') and diagnostic.get('result')=='acknowledged'),(op,diagnostic)
            return json.loads(r.stdout)
        def callbacks(r):
            out=[]
            for e in r['events']:
                if e[0] in ('send','edit') and len(e)>2 and e[2]:
                    out.extend(b.get('callback_data','') for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row)
                if e[0]=='menu':
                    out.extend(b.get('callback_data','') for row in json.loads(e[1])['inline_keyboard'] for b in row)
            return out
        def state(**kw):
            s=dict(sellState='on',walletState='on',remark='digits',agencyState='on',agencyPlanDiscount='off',plandelkhahState='on',gbPrice=10,dayPrice=20,individualExistence='on',renewAccountState='on',increaseTimeState='on',increaseVolumeState='on')
            s.update(kw);sql("UPDATE setting SET value='"+json.dumps(s)+"' WHERE type='BOT_STATES'")
        sql("INSERT INTO setting(id,type,value) VALUES (1,'BOT_STATES','{}'),(2,'PAYMENT_KEYS','{\"bankAccount\":\"fixture-bank\",\"holderName\":\"fixture-holder\",\"private\":\"PRIVATE_SYNTHETIC\"}'),(3,'MAIN_BUTTONSVisible','Public answer'),(4,'XMAIN_BUTTONSBad','PRIVATE_SYNTHETIC'),(5,'MAINXBUTTONSBad','PRIVATE_SYNTHETIC'),(6,'main_buttonsBad','PRIVATE_SYNTHETIC'),(7,'TICKETS_CATEGORY','Ticket'),(8,'tickets_category','PRIVATE_SYNTHETIC'),(9,'MAIN_BUTTONSDelete','Public second'),(10,'TICKETS_CATEGORY','Ticket second')")
        state()
        for uid,admin,agent in [(2001,0,0),(2002,0,1),(2003,1,0),(2004,1,0)]:
            sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000',{admin},{agent},'{{\"normal\":0}}','sent')")
        sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_2003','operator'),('ADMIN_ROLE_2004','support')")
        for id in (2,4,5,6,7,8,999):
            r=run('public',callback=f'showMainButtonAns{id}')
            assert not r['events'],r
        assert run('public',callback='showMainButtonAns3')['events'][0][1]=='Public answer'
        assert 'showMainButtonAns3' in callbacks(run('menu'))
        assert not any(f'showMainButtonAns{i}' in callbacks(run('menu')) for i in (2,4,5,6,7,8))
        cases.append('actual_public_content_namespace_exact_and_no_private_values')
        for actor in (2001,2003,2004):
            for id in (1,2,4,5,6,7,8,10):
                run('delete_main',actor=actor,callback=f'delMainButton{id}')
                assert sql(f'SELECT COUNT(*) FROM setting WHERE id={id}')=='1'
            for id in (1,2,3,4,5,6,8,9):
                run('ticket',actor=actor,callback=f'delTicketCat_{id}')
                assert sql(f'SELECT COUNT(*) FROM setting WHERE id={id}')=='1'
        for actor in (2001,2004):
            run('delete_main',actor=actor,callback='delMainButton9')
            run('ticket',actor=actor,callback='delTicketCat_10')
            assert sql('SELECT COUNT(*) FROM setting WHERE id IN (9,10)')=='2'
        run('delete_main',actor=2003,callback='delMainButton9')
        run('ticket',actor=2003,callback='delTicketCat_10')
        assert sql('SELECT COUNT(*) FROM setting WHERE id IN (9,10)')=='0'
        cases.append('actual_content_deletion_scope_and_staff_capability')
        # An actual invalid manually edited scope must remain repairable in
        # the ordinary admin list, with working creation and same-value save.
        for kind,table,menu,add,prefix in [
            ('Volume','increase_plan','volumePlanSettings','addNewVolumePlan','changeVolumePlanPrice'),
            ('Day','increase_day','dayPlanSettings','addNewDayPlan','changeDayPlanPrice')]:
            sql(f"INSERT INTO {table}(id,volume,price,server_id,group_ids) VALUES(51,5,30000,NULL,NULL),(52,50,250000,18,'bad-json')")
            r=run('addon_admin',actor=9001,callback=menu,update_id=201)
            c=callbacks(r)
            assert add in c and any(k.startswith(prefix+'51_') for k in c),r
            repair=next(k for k in c if k.startswith('addonEditScope'+kind+'52_'))
            r=run('addon_admin',actor=9001,callback=repair,update_id=202)
            assert r['user']['step']=='addon:scope',r
            select=next(k for k in callbacks(r) if k.startswith('addonScopeGlobal_'))
            r=run('addon_admin',actor=9001,callback=select,update_id=203)
            assert r['user']['step']=='none' and sql(f"SELECT CONCAT(server_id IS NULL,':',group_ids IS NULL,':',scope_hash=SHA2('G',256)) FROM {table} WHERE id=52")=='1:1:1',r
            sql(f"UPDATE {table} SET volume=51,price=260000 WHERE id=52")
            r=run('addon_admin',actor=9001,callback=menu,update_id=204)
            price=next(k for k in callbacks(r) if k.startswith(prefix+'52_'))
            r=run('addon_admin',actor=9001,callback=price,update_id=205)
            assert r['user']['step']==price,r
            r=run('addon_admin',actor=9001,text='260000',update_id=206)
            assert r['user']['step']=='none' and sql(f'SELECT price FROM {table} WHERE id=52')=='260000',r
            r=run('addon_admin',actor=9001,callback=add,update_id=207)
            r=run('addon_admin',actor=9001,callback=next(k for k in callbacks(r) if k.startswith('addonScopeGlobal_')),update_id=208)
            r=run('addon_admin',actor=9001,text='20-90000',update_id=209)
            assert r['user']['step']=='none' and sql(f"SELECT COUNT(*) FROM {table} WHERE volume=20 AND price=90000")=='1',r
            sql(f"INSERT INTO {table}(id,volume,price,server_id,group_ids) VALUES(81,30,700000,3,NULL),(82,20,480000,3,NULL),(83,20,90000,11,NULL)")
            unit_prefix='change'+kind+'Plan'+kind
            r=run('addon_admin',actor=9001,callback=menu,update_id=210)
            unit=next(k for k in callbacks(r) if k.startswith(unit_prefix+'81_'))
            r=run('addon_admin',actor=9001,callback=unit,update_id=211)
            assert r['user']['step']==unit,r
            r=run('addon_admin',actor=9001,text='20',update_id=212,expected_addon_conflict=True)
            assert r['user']['step']==unit and sql(f"SELECT volume FROM {table} WHERE id=81")=='30',r
            duplicate_notice=subprocess.check_output(['php','-r','require "messages/loader.php"; echo achbotMessage("addon_scopes.duplicate_scope");'],cwd=ROOT,text=True)
            assert r['events'][0][0]=='send' and r['events'][0][1]==duplicate_notice,r
            assert json.loads(r['events'][0][2]).get('keyboard'),r
            r=run('addon_admin',actor=9001,text='30',update_id=213)
            assert r['user']['step']=='none' and sql(f"SELECT volume FROM {table} WHERE id=81")=='30',r
            r=run('addon_admin',actor=9001,callback=menu,update_id=214)
            unit=next(k for k in callbacks(r) if k.startswith(unit_prefix+'83_'))
            run('addon_admin',actor=9001,callback=unit,update_id=215)
            r=run('addon_admin',actor=9001,text='30',update_id=216)
            assert r['user']['step']=='none' and sql(f"SELECT volume FROM {table} WHERE id=83")=='30',r
            sql(f'DELETE FROM {table}')
        cases.append('actual_addon_admin_repair_direct_edit_noop_and_create')
        cases.append('actual_addon_admin_day_volume_edit_exact_scope_conflict_and_distinct_scope')
        # Two administrators may open category creation independently. Neither
        # draft creates or deletes shared catalogue rows; typed submission
        # consumes only its own locked step, exactly once.
        sql("UPDATE setting SET value='manager' WHERE type='ADMIN_ROLE_2003'")
        sql("INSERT INTO server_categories(id,title,parent,active) VALUES (100,'Preserved inactive',0,0)")
        for actor in (9001,2003):
            r=run('plan_category',actor=actor,callback='addNewCategory')
            assert r['user']['step']=='addNewCategory',r
        assert sql("SELECT COUNT(*) FROM server_categories")=='1'
        for invalid in ('','x'*51):
            r=run('plan_category',actor=9001,text=invalid)
            assert r['user']['step']=='addNewCategory' and r['events'][0][0]=='send',r
            assert sql("SELECT COUNT(*) FROM server_categories")=='1'
        run('plan_category',actor=9001,callback='wizwizch',text='not typed')
        assert sql("SELECT COUNT(*) FROM server_categories")=='1'
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(run,'plan_category',actor=actor,text=title) for actor,title in ((9001,'First category'),(2003,'Second category'))]
            for f in futures:
                r=f.result();assert r['user']['step']=='none',r
        assert sql("SELECT COUNT(*) FROM server_categories WHERE active=1 AND title IN ('First category','Second category')")=='2'
        assert sql("SELECT COUNT(*) FROM server_categories WHERE id=100 AND active=0")=='1'
        run('plan_category',actor=9001,text='First category')
        assert sql("SELECT COUNT(*) FROM server_categories WHERE title='First category'")=='1'
        run('plan_category',actor=2003,callback='addNewCategory')
        sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_2003'")
        run('plan_category',actor=2003,text='Revoked category')
        assert sql("SELECT COUNT(*) FROM server_categories WHERE title='Revoked category'")=='0'
        sql("UPDATE users SET step='none' WHERE userid=2003")
        cid=int(sql("SELECT id FROM server_categories WHERE title='First category'"))
        run('plan_category',actor=9001,callback=f'wizwizcategoryedit{cid}_0x')
        assert sql("SELECT step FROM users WHERE userid=9001")=='none'
        run('plan_category',actor=9001,callback=f'wizwizcategoryedit{cid}_0')
        run('plan_category',actor=9001,text='Invalid group',chat_type='group')
        assert sql(f"SELECT title FROM server_categories WHERE id={cid}")=='First category'
        run('plan_category',actor=9001,text='Renamed category')
        assert sql(f"SELECT title FROM server_categories WHERE id={cid}")=='Renamed category'
        assert sql("SELECT step FROM users WHERE userid=9001")=='none'
        sql("DELETE FROM server_categories WHERE id>=100")
        cases.append('actual_category_actor_owned_drafts_concurrent_submit_and_revocation')
        # Real discount editor: private typed input, atomic commit, terminal keyboard.
        sql("INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,can_use,is_active) VALUES (990,'audit_discount','percent',10,0,20,1,1)")
        r=run('discount_admin',actor=9001,callback='editD_990_amount')
        assert r['user']['step']=='editDiscountAmount990',r
        r=run('discount_admin',actor=9001,callback='wizwizch',text='25')
        assert sql('SELECT amount FROM discounts WHERE id=990')=='10',r
        r=run('discount_admin',actor=9001,text='25',chat_type='group')
        assert sql('SELECT amount FROM discounts WHERE id=990')=='10',r
        r=run('discount_admin',actor=9001,text='invalid')
        assert r['user']['step']=='editDiscountAmount990',r
        r=run('discount_admin',actor=9001,text='25%')
        assert r['user']['step']=='none' and sql('SELECT amount FROM discounts WHERE id=990')=='25',r
        assert any(e[0]=='send' and e[2] and json.loads(e[2]).get('remove_keyboard') for e in r['events']),r
        assert 'promoEdit_coupon_990' in callbacks(r) and 'editD_990_amount' not in callbacks(r),r
        run('discount_admin',actor=9001,text='25%')
        assert sql('SELECT amount FROM discounts WHERE id=990')=='25'
        # An invalid historical object must not be interpreted as a list,
        # erased, or cause the real admin detail view to crash.
        malformed=json.dumps({'0':2001},separators=(',',':'))
        sql("UPDATE discounts SET used_by='"+malformed+"' WHERE id=990")
        r=run('discount_admin',actor=9001,callback='editDiscount990')
        assert 'promoEdit_coupon_990' in callbacks(r) and 'editD_990_amount' not in callbacks(r),r
        assert sql("SELECT used_by FROM discounts WHERE id=990")==malformed
        cases.append('discount_malformed_historical_admin_view_preserves_evidence')
        # Concurrent creation with the same code across two authorized editors.
        draft='addDiscountMaxDiscount'+json.dumps(dict(hash_id='audit_concurrent',type='percent',amount=10,date=0,count=20,can_use=1,audience_type='all',target_type='all',min_price=0),separators=(',',':'))
        sql("UPDATE users SET step='"+draft+"',temp='{"+chr(34)+"update"+chr(34)+":1,"+chr(34)+"opened_at"+chr(34)+":1700000000}' WHERE userid IN (9001,2003)")
        with ThreadPoolExecutor(max_workers=2) as pool:
            runs=[pool.submit(run,'discount_admin',actor=actor,text='0') for actor in (9001,2003)]
            rr=[f.result() for f in runs]
        assert sql("SELECT COUNT(*) FROM discounts WHERE hash_id='audit_concurrent'")=='1',rr
        assert sum(x['user']['step']=='none' for x in rr)==1,rr
        sql("DELETE FROM discounts WHERE id=990 OR hash_id='audit_concurrent'; UPDATE users SET step='none',temp=NULL WHERE userid IN (9001,2003)")
        cases.append('discount_admin_current_editor_atomic_commit_and_single_code')
        # Classified transient Home is an edit, retained Home is a new menu.
        r=run('shortcut',actor=2001,callback='navHome')
        assert any(e[0]=='edit' for e in r['events']) and not any(e[0]=='send' for e in r['events']),r
        r=run('shortcut',actor=2001,callback='mainMenu')
        assert any(e[0]=='send' for e in r['events']) and not any(e[0]=='edit' for e in r['events']),r
        r=run('shortcut',actor=2001,callback='navHome',unproven_button=True)
        assert any(e[0]=='send' for e in r['events']) and not any(e[0]=='edit' for e in r['events']),r
        cases.append('disposable_home_reuses_screen_retained_home_preserves_record')
        r=run('exemption',actor=9001,callback='addExemptUser',update_id=500,message_id=50)
        assert r['user']['step'].startswith('achbotExempt:500:50:'),r
        assert any(e[0]=='send' and e[2] and json.loads(e[2]).get('keyboard') for e in r['events']),r
        cancel=subprocess.check_output(['php','-r','require "messages/loader.php";echo achbotMessage("legacy_buttons.cancel");'],cwd=ROOT,text=True)
        before=sql("SELECT value FROM setting WHERE type='EXEMPTED_USERS'")
        old=run('exemption',actor=9001,text=cancel,update_id=499,message_id=49)
        assert old['user']['step']==r['user']['step'] and not old['events'],old
        done=run('exemption',actor=9001,text=cancel,update_id=501,message_id=51)
        assert done['user']['step']=='none' and len(done['events'])==2,done
        assert sql("SELECT value FROM setting WHERE type='EXEMPTED_USERS'")==before
        assert any(e[0]=='send' and e[2] and json.loads(e[2]).get('remove_keyboard') for e in done['events']),done
        cases.append('exemption_cancel_consumes_current_nonce_without_policy_change')
        # Real supported Native catalogue and intentionally non-saleable controls.
        sql("INSERT INTO server_categories(id,title,parent,active) VALUES (1,'Category',0,1),(2,'Inactive category',0,0)")
        for sid,active,server_state,capacity in [(2,1,1,100),(3,0,1,10),(4,1,2,10),(5,1,1,0),(6,1,1,10)]:
            sql(f"INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES ({sid},'Server {sid}','{capacity}','fixture','',{active},{server_state}); INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled) VALUES ({sid},'https://fixture.invalid','pasarguard','fixture','fixture',{sid},REPEAT('a',32),'5.5.1',1)")
        for pid,sid,cat,active,groups in [(7,2,1,1,'[1]'),(8,2,1,0,'[1]'),(9,3,1,1,'[1]'),(10,4,1,1,'[1]'),(11,5,1,1,'[1]'),(12,6,1,1,'[]'),(13,6,2,1,'[1]')]:
            sql(f"INSERT INTO server_plans(id,catid,server_id,title,days,volume,price,descr,active,date,provider_group_ids) VALUES ({pid},{cat},{sid},'Plan {pid}',30,2,100,'description',{active},'fixture','{groups}')")
        r=run('capacity',callback='availableServers2')
        body=json.dumps(r,ensure_ascii=False)
        assert 'Plan 7' in body and all(f'Plan {i}' not in body for i in range(8,14)),r
        assert [c for c in callbacks(run('entry',callback='buySubscription')) if c.startswith('selectServer')]==['selectServer2_none']
        assert [c for c in callbacks(run('catalogue',callback='selectCategory1_2_none')) if c.startswith('selectPlan')]==['selectPlan7_1_none']
        assert 'availableServers' not in callbacks(run('menu'))
        cases.append('actual_capacity_entry_catalogue_share_current_native_saleability')
        # Use precisely the same prompt in single purchase and staff bulk routes.
        for staff,customer,expected in [
            ('createAccServer2','selectServer2_none','createAccCategory1_2'),
            ('createAccCategory1_2','selectCategory1_2_none','createAccPlan7')]:
            staff_result=run('entry',actor=9001,callback=staff)
            customer_result=run('catalogue',callback=customer)
            assert expected in callbacks(staff_result),staff_result
            assert [e[1] for e in staff_result['events'] if e[0]=='edit']==[e[1] for e in customer_result['events'] if e[0]=='edit'],(staff_result,customer_result)
        cases.append('staff_bulk_and_customer_single_catalogue_prompts_identical')
        # All references, even inactive plans, prevent category deletion.
        sql("INSERT INTO server_categories(id,title,parent,active) VALUES (90,'Referenced',0,1),(91,'Empty',0,1)")
        sql("UPDATE server_plans SET catid=90 WHERE id=8")
        r=run('plan_category',actor=9001,callback='wizwizcategorydelete90_0')
        assert r['events'][0][0]=='send' and catalog_message('admin_settings.management.category_referenced').strip() in r['events'][0][1],r
        assert sql("SELECT COUNT(*) FROM server_categories WHERE id=90")=='1'
        run('plan_category',actor=9001,callback='wizwizcategorydelete91_0')
        assert sql("SELECT COUNT(*) FROM server_categories WHERE id=91")=='0'
        sql("UPDATE server_plans SET catid=1 WHERE id=8")
        run('plan_category',actor=9001,callback='wizwizcategorydelete90_0')
        assert sql("SELECT COUNT(*) FROM server_categories WHERE id=90")=='0'
        cases.append('actual_category_delete_preserves_inactive_plan_references')

        # The original card is created by the actual SelectPlan/custom routes;
        # the emitted discount button is then consumed by the real route.
        def latest(uid):
            return sql(f'SELECT id,hash_id,price,agent_count FROM pays WHERE user_id={uid} ORDER BY id DESC LIMIT 1').split('\t')
        def redeem(uid,r,code,mode,back,amount,quantity=1,zero=False,expect_stale=False,**configuration):
            pid,h,oldprice,count=latest(uid)
            assert 'dsc_'+h in callbacks(r),r
            r=run('discount',actor=uid,callback='dsc_'+h)
            assert r['user']['step']=='discountCheckout_'+pid,r
            sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{code}','percent',{100 if zero else 20},0,2,-1)")
            old_mid=int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='selector' AND retired_reason IS NULL"))
            r=run('discount',actor=uid,text=code,record_delete=True,**configuration)
            assert [e[0] for e in r['events']]==['send','send','delete'],r
            assert json.loads(r['events'][0][2]).get('remove_keyboard') is True
            assert r['events'][-1][1:]==[old_mid,uid] and json.loads(r['events'][1][2]).get('inline_keyboard'),r
            assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={old_mid}")=='quote_replaced'
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='selector' AND retired_reason IS NULL AND message_id<>{old_mid}")=='1'
            old_hash=h
            h=latest(uid)[1]
            assert h!=old_hash
            cb=callbacks(r)
            assert 'pw_'+h in cb and (('dc_'+h if back=='mainMenu' else back) in cb),r
            assert int(latest(uid)[2])==amount and max(1,int(count))==quantity,(r,latest(uid))
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
            # An old selector cannot reopen or authorize the changed quote.
            rr=run('discount',actor=uid,callback='dsc_'+old_hash)
            assert rr['user']['step']=='none' and sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2',rr
            if expect_stale:
                wallet=sql(f'SELECT wallet FROM users WHERE userid={uid}')
                before=tuple(sql(f'SELECT COUNT(*) FROM {table}') for table in ('service_operations','wallet_entries','payment_attempts','discount_redemptions','service_effects'))
                assert run('wallet',actor=uid,hash=h,expect_denied=True)['events'][0]==['denied','discount_quote_changed']
                assert tuple(sql(f'SELECT COUNT(*) FROM {table}') for table in ('service_operations','wallet_entries','payment_attempts','discount_redemptions','service_effects'))==before
                assert sql(f'SELECT wallet FROM users WHERE userid={uid}')==wallet
                assert latest(uid)[1:3]==[h,str(amount)]
                return r
            funded=run('wallet',actor=uid,hash=h)['events'][0][1]
            assert funded['status']=='funded',funded
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='1'
            assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={funded['operation']}")=='consumed'
            before=sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{funded['operation']}'")
            progress=run('projection',actor=uid,pay=int(pid))
            assert any(e[0]=='edit' and catalog_message('payment.payment_lifecycle.progress_pending').strip() in e[1] for e in progress['events']),progress
            assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{funded['operation']}'")==before
            quote=json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={funded['operation']}"))['request']
            assert quote['price']==amount and quote['plan_id']==7 and quote['quantity']==quantity,quote
            if mode=='custom': assert quote['days']==3 and quote['volume']==2 and quote['remark']=='custom12345',quote
            return r
        original=run('standard',callback='selectPlan7_1_none')
        original_id=latest(2001)[0]
        sql('UPDATE server_plans SET price=250 WHERE id=7')
        redeem(2001,original,'standard','standard','selectCategory1_2_none',80,expect_stale=True)
        original_context=json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={original_id}"))
        assert (original_context['days'],original_context['volume'])==(30,2),original_context
        sql('UPDATE server_plans SET days=31,volume=3 WHERE id=7')
        fresh=run('standard',callback='selectPlan7_1_none')
        fresh_id,_,price,_=latest(2001)
        fresh_context=json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={fresh_id}"))
        assert fresh_id!=original_id and int(price)==250 and (fresh_context['days'],fresh_context['volume'])==(31,3),(fresh,fresh_context)
        sql('UPDATE server_plans SET price=100,days=30,volume=2 WHERE id=7')
        cases.append('direct_standard_plan_edits_apply_to_fresh_quotes_preserve_original')
        redeem(2002,run('standard',actor=2002,callback='selectPlan7_1_one'),'agentone','standard','selectCategory1_2_one',80)
        before_bulk=sql('SELECT COUNT(*) FROM pays')
        run('standard',actor=2002,callback='selectPlan7_1_much')
        run('standard',actor=2002,text='2147483648')
        assert sql('SELECT COUNT(*) FROM pays')==before_bulk
        run('standard',actor=2002,callback='selectPlan7_1_much')
        run('standard',actor=2002,text='2147483647')
        assert sql('SELECT COUNT(*) FROM pays')==before_bulk
        cases.append('actual_bulk_quantity_and_amount_fit_storage_without_coercion')
        r=run('standard',actor=2002,callback='selectPlan7_1_much')
        assert r['user']['step']=='selectPlan7_1_much',r
        r=redeem(2002,run('standard',actor=2002,text='3'),'agentbulk','standard','selectCategory1_2_much',240,3)
        assert '3' in json.dumps(r,ensure_ascii=False),r
        cases.append('actual_standard_agent_single_and_bulk_discount_to_wallet_admission')
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_none' WHERE userid=2001")
        redeem(2001,run('catalogue',text='custom12345'),'custom','custom','mainMenu',64)
        cases.append('actual_custom_discount_uses_original_plan_units_and_name')
        redeem(2001,run('standard',callback='selectPlan7_1_none'),'zero','standard','selectCategory1_2_none',0,zero=True)
        cases.append('actual_full_discount_zero_price_wallet_admission_and_no_replay')
        r=run('standard',callback='selectPlan7_1_none');pid,h,_,_=latest(2001)
        run('discount',callback='dsc_'+h)
        r=run('discount',text='missing-code')
        assert 'pw_'+h in callbacks(r) and latest(2001)[2]=='100',r
        r=run('standard',callback='selectPlan7_1_none');pid,h,_,_=latest(2001)
        run('discount',callback='dsc_'+h)
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('stale','percent',20,0,2,-1)")
        sql('UPDATE server_info SET state=0 WHERE id=2')
        r=run('discount',text='stale')
        assert not callbacks(r) and latest(2001)[2]=='100' and sql("SELECT expire_count FROM discounts WHERE hash_id='stale'")=='2',r
        sql('UPDATE server_info SET state=1 WHERE id=2')
        cases.append('actual_invalid_discount_preserves_card_and_stale_target_consumes_nothing')
        # No external transport: actual manual issuance, terminal expiry,
        # admitted receipt and settlement against the original operation.
        state(cartToCartState='on')
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('lifecycle','percent',20,0,1,1)")
        def applied(uid,code):
            run('standard',actor=uid,callback='selectPlan7_1_none')
            pid,old,_,_=latest(uid)
            run('discount',actor=uid,callback='dsc_'+old)
            r=run('discount',actor=uid,text=code)
            h=latest(uid)[1]
            assert h!=old and 'pw_'+h in callbacks(r),r
            return int(pid),old,h
        a,old,ha=applied(2001,'lifecycle')
        b,_,hb=applied(2002,'lifecycle')
        def issue(pid,uid,h,**kw):
            return run('discount_issue_fixture',actor=uid,pay=pid,hash=h,**kw)['events'][0]
        assert issue(a,2001,old)==['denied','discount_quote_changed']
        assert sql("SELECT COUNT(*) FROM discount_redemptions r JOIN discounts d ON d.id=r.discount_id WHERE d.hash_id='lifecycle'")=='0'
        assert issue(a,2001,ha)==['issue','issued']
        ruleid=int(sql("SELECT id FROM discounts WHERE hash_id='lifecycle'"))
        sql(f"UPDATE discounts SET is_active=0,amount=99 WHERE id={ruleid}")
        assert issue(a,2001,ha)==['issue','issued']
        sql(f"UPDATE discounts SET is_active=1,amount=20 WHERE id={ruleid}")
        run('discount_admin',actor=9001,callback=f'editD_{ruleid}_count')
        rr=run('discount_admin',actor=9001,text='0')
        assert sql(f"SELECT expire_count FROM discounts WHERE id={ruleid}")=='1',rr
        assert sql(f"SELECT COUNT(*) FROM discount_allowance_adjustments WHERE discount_id={ruleid}")=='0'
        rr=run('discount_admin',actor=9001,text='2')
        assert sql(f"SELECT expire_count FROM discounts WHERE id={ruleid}")=='2',rr
        assert sql(f"SELECT CONCAT(kind,':',amount,':',previous_remaining) FROM discount_allowance_adjustments WHERE discount_id={ruleid}")=='remaining_edit:2:1'
        run('discount_admin',actor=9001,callback=f'editD_{ruleid}_count')
        run('discount_admin',actor=9001,text='1')
        assert issue(b,2002,hb)==['denied','discount_quote_changed']
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='lifecycle'")=='1'
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={a})")=='held'
        clock=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={a}"))+3600
        assert run('discount_expire_fixture',pay=a,clock=clock)['events'][0]==['expire',True]
        assert run('discount_expire_fixture',pay=a,clock=clock)['events'][0]==['expire',False]
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={a})")=='released'
        assert issue(b,2002,hb)==['issue','issued']
        assert run('discount_evidence_fixture',actor=2002,pay=b)['events'][0]==['admit',True]
        rr=run('settle_fixture',actor=2002,pay=b)['events'][0][1]
        assert rr['funding']=='funded',rr
        assert run('settle_fixture',actor=2002,pay=b)['events'][0][1]['credit']['replayed']
        op=rr['operation']
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op}")=='consumed'
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='lifecycle'")=='0'
        # No Native execution occurred; original terminal full refund is
        # sufficient positive no-delivery evidence, not merely a timeout.
        r=run('discount_admin',actor=9001,callback=f'delDiscountConfirm{ruleid}')
        confirm=next(c for c in callbacks(r) if c.startswith(f'delDiscount{ruleid}_'))
        run('discount_admin',actor=9001,callback=confirm)
        assert sql(f"SELECT archived_at IS NOT NULL AND is_active=0 FROM discounts WHERE id={ruleid}")=='1'
        rr=run('discount_refund_fixture',operation=op)['events'][0][1]
        assert rr['status']=='refunded' and rr['retained']==0,rr
        assert run('settle_fixture',actor=2002,pay=b)['events'][0][1]['credit']['replayed']
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op}")=='restored'
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='lifecycle'")=='1'
        cases.append('discount_actual_hold_expiry_settlement_replay_and_full_unfulfilled_restore')
        # Invalid replacement retains the exact previous quote; removing the
        # applied code recovers the original base and invalidates old buttons.
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('lifecycle','percent',20,0,1,1)")
        a,old,ha=applied(2001,'lifecycle')
        run('discount',actor=2001,callback='dsc_'+ha)
        rr=run('discount',actor=2001,text='missing-replacement')
        assert latest(2001)[1]==ha and latest(2001)[2]=='80',rr
        rr=run('discount',actor=2001,callback='dsr_'+ha)
        current=latest(2001)[1]
        assert current!=ha and latest(2001)[2]=='100' and 'pw_'+current in callbacks(rr),rr
        assert run('wallet',hash=ha,expect_denied=True)['events'][0][0]=='denied'
        cases.append('discount_invalid_replacement_remove_and_old_quote_denial')
        # Archived navigation, including empty vs populated and pagination,
        # has exactly one parent Back. Active list retains archive + panel.
        # Use actual archived rows (the lifecycle test already archived one).
        def archive_navigation():
            result=run('discount_admin',actor=9001,callback='discount_codes_archived')
            c=callbacks(result)
            assert c.count('discount_codes')==1 and 'managePanel' not in c and 'discount_codes_archived' not in c,result
            active=callbacks(run('discount_admin',actor=9001,callback='discount_codes'))
            assert active.count('promoHome')==1 and active.count('discount_codes_archived')==1,active
            return c
        assert any(c.startswith('editDiscount') for c in archive_navigation())
        # Temporarily restore the fixture's archived rows in the transaction
        # state only; preserve original fixture history for later cases.
        archived=sql("SELECT id FROM discounts WHERE archived_at IS NOT NULL ORDER BY id").splitlines()
        assert archived
        sql("UPDATE discounts SET archived_at=NULL WHERE archived_at IS NOT NULL")
        assert not any(c.startswith('editDiscount') for c in archive_navigation())
        sql("UPDATE discounts SET archived_at=NOW() WHERE id IN ("+','.join(archived)+")")
        for i in range(21):
            sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use,archived_at) VALUES ('navfixture{i}','percent',20,0,1,1,NOW())")
        c=archive_navigation();assert 'discount_codes_archived_2' in c,c
        c=callbacks(run('discount_admin',actor=9001,callback='discount_codes_archived_2'))
        assert c.count('discount_codes')==1 and 'managePanel' not in c and 'discount_codes_archived_1' in c,c
        sql("DELETE FROM discounts WHERE hash_id LIKE 'navfixture%'")
        cases.append('discount_archive_single_parent_back_empty_populated_and_paginated')
        # Actual replacement, exact source ownership, and error outcomes.
        def selector(uid,pid):
            return int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND chat_id={uid} AND purpose IN ('selector','replace_wait') AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('selector-fixture','percent',20,0,-1,-1)")
        pid,_,h=applied(2001,'selector-fixture')
        mid=selector(2001,pid)
        # A different actor or an unregistered, unproven callback is inert.
        for spec in ({'actor':2002,'message_id':mid},{'actor':2001,'message_id':99999,'unproven_button':True}):
            r=run('discount',callback='dsr_'+h,**spec)
            assert latest(2001)[1]==h and all(e[0]=='alert' for e in r['events']),r
        # Two exact old selector refs simulate cards created by v0.12.6.
        duplicate=mid+10000
        sql(f"INSERT INTO payment_message_refs(pay_row_id,chat_id,message_id,purpose) VALUES ({pid},2001,{duplicate},'selector')")
        r=run('discount',actor=2001,callback='dsr_'+h,message_id=mid,record_delete=True)
        current=latest(2001)[1]
        assert current!=h and latest(2001)[2]=='100'
        assert [e[0] for e in r['events']]==['edit','delete'] and r['events'][0][-1]==mid and r['events'][1][1:]==[duplicate,2001],r
        assert 'pw_'+current in callbacks(r) and 'dsr_'+h not in callbacks(r)
        assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE chat_id=2001 AND message_id={duplicate}")=='quote_replaced'
        assert selector(2001,pid)==mid
        # Replay of the stale hash can refresh the same card, never change
        # its current hash/price or open an editor / send another selector.
        r=run('discount',actor=2001,callback='dsr_'+h,message_id=mid,record_delete=True)
        assert latest(2001)[1]==current and [e[0] for e in r['events']]==['alert','edit'],r
        assert run('wallet',hash=h,expect_denied=True)['events'][0][0]=='denied'
        cases.append('discount_remove_edits_same_owned_selector_and_retires_duplicates')
        def rejected(description,code=400):
            return dict(ok=False,error_code=code,description=description)
        for label,outcome,delete,expect in [
            ('missing',rejected('Bad Request: message to edit not found'),None,['edit','send']),
            ('uneditable',rejected("Bad Request: message can't be edited"),dict(ok=True,result=True),['edit','delete','send']),
            ('delete_unknown',rejected("Bad Request: message can't be edited"),{'ok':False},['edit','delete','alert']),
            ('rate_limit',rejected('Too Many Requests: retry after 30',429),None,['edit','alert']),
            ('ambiguous',{'ok':True},None,['edit','alert']),
        ]:
            pid,_,h=applied(2001,'selector-fixture')
            mid=selector(2001,pid)
            opts={'edit_result':outcome,'record_delete':True}
            if delete is not None:opts['delete_result']=delete
            r=run('discount',callback='dsr_'+h,message_id=mid,**opts)
            assert [e[0] for e in r['events']]==expect,(label,r)
            current=latest(2001)[1]
            assert current!=h and latest(2001)[2]=='100'
            if 'send' in expect:
                assert selector(2001,pid)!=mid and 'pw_'+current in callbacks(r),r
                assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='1'
            else:
                assert selector(2001,pid)==mid
                # A later explicit retry recovers the committed presentation
                # without executing the old coupon removal again.
                r=run('discount',callback='dsr_'+h,message_id=mid)
                assert [e[0] for e in r['events']]==['alert','edit'] and latest(2001)[1]==current,r
        cases.append('discount_remove_replacement_requires_definite_old_target_loss')
        # Opening a code editor must retain the still-valid original
        # selector. Invalid typed input reuses it and does not send another card.
        pid,_,h=applied(2001,'selector-fixture')
        mid=selector(2001,pid)
        r=run('discount',callback='dsc_'+h,message_id=mid,record_delete=True)
        assert [e[0] for e in r['events']]==['send'] and selector(2001,pid)==mid,r
        r=run('discount',text='missing-replacement')
        assert [e[0] for e in r['events']]==['send','edit'] and r['events'][-1][-1]==mid,r
        assert latest(2001)[1]==h and latest(2001)[2]=='80'
        cases.append('discount_change_preserves_live_selector_until_result')

        def duplicate_selector(pid,mid):
            duplicate=int(sql('SELECT MAX(message_id)+10000 FROM payment_message_refs WHERE chat_id=2001'))
            sql(f"INSERT INTO payment_message_refs(pay_row_id,chat_id,message_id,purpose) VALUES ({pid},2001,{duplicate},'selector')")
            return duplicate
        # Preferred target lost: a second registered target is tried before
        # any new send, even when the preferred card required deletion.
        for failure in ('missing','uneditable'):
            pid,_,h=applied(2001,'selector-fixture')
            mid=selector(2001,pid);other=duplicate_selector(pid,mid)
            first=rejected('Bad Request: message to edit not found' if failure=='missing' else "Bad Request: message can't be edited")
            r=run('discount',callback='dsr_'+h,message_id=mid,record_delete=True,edit_results=[first])
            assert [e[0] for e in r['events']]==(['edit','edit'] if failure=='missing' else ['edit','delete','edit']),r
            assert r['events'][-1][-1]==other and selector(2001,pid)==other,r
            assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid}")==('message_missing' if failure=='missing' else 'quote_replaced')
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='1'
            assert 'pw_'+latest(2001)[1] in callbacks(r) and latest(2001)[1]!=h
        # A failed redundant delete must not switch the canonical current
        # card to the stale duplicate on a later click.
        pid,_,h=applied(2001,'selector-fixture')
        mid=selector(2001,pid);other=duplicate_selector(pid,mid)
        r=run('discount',callback='dsr_'+h,message_id=mid,record_delete=True,delete_result={'ok':False})
        current=latest(2001)[1]
        assert [e[0] for e in r['events']]==['edit','delete'] and r['events'][0][-1]==mid,r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='2'
        r=run('discount',callback='dsr_'+h,message_id=other,record_delete=True)
        assert [e[0] for e in r['events']]==['alert','edit','delete'] and r['events'][1][-1]==mid,r
        assert r['events'][2][1]==other and latest(2001)[1]==current and selector(2001,pid)==mid
        # Unknown or rate limited preferred edit must not walk to the
        # second known target or send a replacement.
        for outcome in ({'ok':True},rejected('Too Many Requests',429)):
            pid,_,h=applied(2001,'selector-fixture')
            mid=selector(2001,pid);other=duplicate_selector(pid,mid)
            r=run('discount',callback='dsr_'+h,message_id=mid,edit_results=[outcome],record_delete=True)
            assert [e[0] for e in r['events']]==['edit','alert'],r
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='2'
            current=latest(2001)[1]
            r=run('discount',callback='dsr_'+h,message_id=other,record_delete=True)
            assert [e[0] for e in r['events']]==['alert','edit','delete'] and r['events'][1][-1]==mid,r
            assert r['events'][2][1]==other and selector(2001,pid)==mid and latest(2001)[1]==current
        cases.append('discount_reuses_all_registered_targets_and_preserves_canonical_after_cleanup_failure')

        # All old targets definitely lost. An unknown replacement send
        # pins a dispatch marker on the real tombstone, not a fake message.
        pid,_,h=applied(2001,'selector-fixture')
        mid=selector(2001,pid);other=duplicate_selector(pid,mid)
        missing=rejected('Bad Request: message to edit not found')
        r=run('discount',callback='dsr_'+h,message_id=mid,edit_results=[missing,missing],send_result={'ok':True})
        current=latest(2001)[1]
        assert [e[0] for e in r['events']]==['edit','edit','send','alert'],r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait' AND retired_reason='message_missing'")=='1'
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='0'
        for stale in (mid,other):
            r=run('discount',callback='dsr_'+h,message_id=stale,record_delete=True)
            assert [e[0] for e in r['events']]==['alert'],r
        assert run('selector_recover',pay=int(pid))['events']==[['recover',False]]
        delivered=int(sql('SELECT MAX(message_id)+10000 FROM payment_message_refs WHERE chat_id=2001'))
        assert not callbacks(run('discount',callback='dsc_'+current,message_id=delivered,unproven_button=True))
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='1'
        r=run('discount',callback='dsc_'+current,message_id=delivered)
        assert r['user']['step']=='discountCheckout_'+str(pid) and [e[0] for e in r['events']]==['send'],r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='0'
        r=run('discount',text='missing-replacement')
        assert [e[0] for e in r['events']]==['send','edit'] and r['events'][-1][-1]==delivered,r
        assert latest(2001)[1]==current and selector(2001,pid)==delivered
        cases.append('discount_unknown_replacement_send_restart_fence_and_exact_callback_recovery')

        # A successful typed result must be the last actionable message.
        # Reuse the exact original lease and durable replacement marker
        # instead of sending a second active selector beside a stale card.
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('selector-change','percent',50,0,-1,-1)")
        pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
        other=duplicate_selector(pid,mid)
        run('discount',callback='dsc_'+h,message_id=mid)
        r=run('discount',text='selector-change',record_delete=True)
        current=latest(2001)[1]
        assert [e[0] for e in r['events']]==['send','send','delete','delete'],r
        assert set(e[1] for e in r['events'] if e[0]=='delete')=={mid,other}
        assert json.loads(r['events'][0][2]).get('remove_keyboard') is True and 'pw_'+current in callbacks(r)
        assert current!=h and latest(2001)[2]=='50'
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='1'
        assert selector(2001,pid) not in (mid,other)
        old=selector(2001,pid)
        run('discount',callback='dsc_'+current,message_id=old)
        r=run('discount',text='selector-change',record_delete=True)
        assert [e[0] for e in r['events']]==['send','send','delete'] and r['events'][-1][1:]==[old,2001],r
        assert selector(2001,pid)!=old and latest(2001)[1]==current and latest(2001)[2]=='50'
        # No new usage or admission is caused by presentation.
        assert sql(f"SELECT COUNT(*) FROM service_operations WHERE command_kind='checkout' AND command_ref='{pid}'")=='0'
        cases.append('discount_typed_success_appends_new_card_retires_all_old_selectors')

        # New card ACK precedes all cleanup; unknown/rejected deletion
        # cannot initiate a duplicate send. A stale old click refreshes
        # the canonical NEW card and can reconcile the exact old target.
        for failure in ({'ok':True},rejected('Too Many Requests',429),rejected("Bad Request: message can't be deleted")):
            pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
            run('discount',callback='dsc_'+h,message_id=mid)
            r=run('discount',text='selector-change',record_delete=True,delete_result=failure,typed_publication_fault=True)
            current=latest(2001)[1];new=selector(2001,pid)
            assert current!=h and latest(2001)[2]=='50'
            assert [e[0] for e in r['events']]==['send','send','delete'] and new!=mid,r
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='2'
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='0'
            r=run('discount',callback='dsc_'+h,message_id=mid,record_delete=True)
            assert [e[0] for e in r['events']]==['alert','edit','delete'] and r['events'][1][-1]==new and 'pw_'+current in callbacks(r),r
            assert latest(2001)[1]==current and selector(2001,pid)==new
        cases.append('discount_typed_delete_unknown_or_rejected_retains_exact_recovery_target')

        # Changed code AND valid no-op: a rejected replacement must retain
        # the exact old card; edit it in place (no additional message).
        # A rejected edit still leaves the production discount button as
        # a real customer recovery path for the same pay/hash/amount.
        for code in ('selector-change','selector-fixture'):
            for edit_fails in (False,True):
                pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
                run('discount',callback='dsc_'+h,message_id=mid)
                amount='50' if code=='selector-change' else '80'
                opts={'edit_result':{'ok':True}} if edit_fails else {}
                r=run('discount',text=code,record_delete=True,
                    send_results=[{'ok':True,'result':{'chat':{'id':2001},'message_id':mid+1}},rejected('Forbidden',403)],
                    typed_publication_fault=True,**opts)
                current=latest(2001)[1]
                assert (current!=h)==(code=='selector-change') and latest(2001)[2]==amount
                assert [e[0] for e in r['events']]==['send','send','edit'],r
                assert selector(2001,pid)==mid and sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='0'
                if edit_fails:
                    # A same-hash no-op already has the correct original
                    # payment actions. A changed hash refreshes from the
                    # actual old discount callback, not a test-only helper.
                    if current!=h:
                        r=run('discount',callback='dsc_'+h,message_id=mid,record_delete=True)
                        assert [e[0] for e in r['events']]==['alert','edit'] and 'pw_'+current in callbacks(r),r
                    else:
                        r=run('discount',callback='dsc_'+current,message_id=mid)
                        assert r['user']['step']=='discountCheckout_'+str(pid),r
                        r=run('discount',text='missing-replacement')
                        assert [e[0] for e in r['events']]==['send','edit'] and 'pw_'+current in callbacks(r),r
                else:assert 'pw_'+current in callbacks(r),r
                assert latest(2001)[1:3]==[current,amount] and selector(2001,pid)==mid
                assert sql(f"SELECT COUNT(*) FROM service_operations WHERE command_kind='checkout' AND command_ref='{pid}'")=='0'
        cases.append('discount_typed_definite_send_rejection_retains_actual_same_draft_recovery')
        pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
        run('discount',callback='dsc_'+h,message_id=mid)
        r=run('discount',text='selector-change',record_delete=True,
            send_results=[{'ok':True,'result':{'chat':{'id':2001},'message_id':mid+1}},rejected('Too Many Requests',429)],
            typed_publication_fault=True)
        current=latest(2001)[1]
        assert [e[0] for e in r['events']]==['send','send'] and selector(2001,pid)==mid,r
        assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='0'
        r=run('discount',callback='dsc_'+h,message_id=mid)
        assert [e[0] for e in r['events']]==['alert','edit'] and 'pw_'+current in callbacks(r),r
        assert latest(2001)[1:3]==[current,'50'] and selector(2001,pid)==mid
        cases.append('discount_typed_rate_limit_preserves_actual_selector_without_immediate_transport')

        # Unknown ACK: old card remains usable, but old clicks including a
        # same-hash no-op never clear the replacement claim. The actual
        # delivered current-hash callback is the proof of a newer card.
        for code in ('selector-change','selector-fixture'):
            pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
            run('discount',callback='dsc_'+h,message_id=mid)
            r=run('discount',text=code,record_delete=True,
                send_results=[{'ok':True,'result':{'chat':{'id':2001},'message_id':mid+1}},{'ok':True}],typed_publication_fault=True)
            current=latest(2001)[1];amount=latest(2001)[2]
            assert [e[0] for e in r['events']]==['send','send'] and selector(2001,pid)==mid,r
            assert (current!=h)==(code=='selector-change')
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait' AND retired_reason IS NULL")=='1'
            r=run('discount',callback='dsc_'+h,message_id=mid,record_delete=True)
            if h!=current:
                assert [e[0] for e in r['events']]==['alert','edit'] and 'pw_'+current in callbacks(r),r
                r=run('discount',callback='dsc_'+current,message_id=mid)
            assert r['user']['step']=='discountCheckout_'+str(pid),r
            r=run('discount',text=code,record_delete=True)
            assert [e[0] for e in r['events']]==['send','edit'] and selector(2001,pid)==mid,r
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='1'
            delivered=int(sql('SELECT MAX(message_id)+10000 FROM payment_message_refs WHERE chat_id=2001'))
            run('discount',callback='dsc_'+current,message_id=delivered,unproven_button=True)
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='1'
            r=run('discount',callback='dsc_'+current,message_id=delivered,record_delete=True)
            assert r['user']['step']=='discountCheckout_'+str(pid) and selector(2001,pid)==delivered,r
            assert [e[0] for e in r['events']]==['delete','send'] and r['events'][0][1:]==[mid,2001],r
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='replace_wait'")=='0'
            assert latest(2001)[1:3]==[current,amount]
            run('discount',text='missing-replacement')
        cases.append('discount_typed_send_uncertainty_uses_existing_durable_replacement_fence')

        # Actual browser controller interleaved with actual discount route
        # using separate PHP/SQL sessions. The merchant double is local.
        before_keys=sql("SELECT value FROM setting WHERE type='PAYMENT_KEYS'")
        browser_keys=json.loads(before_keys)|{'zarinpal':'fixture-merchant'}
        sql("UPDATE setting SET value='"+json.dumps(browser_keys)+"' WHERE type='PAYMENT_KEYS'")
        state(cartToCartState='on',zarinpal='on')
        def browser(pid,h,**opts):
            return run('browser_issue',pay=int(pid),hash=h,**opts)
        def facts(pid):
            return sql(f"SELECT p.hash_id,p.price,COALESCE(p.checkout_operation_id,0),COALESCE(a.id,0),COALESCE(a.stage,''),COALESCE(a.local_amount_toman,0) FROM pays p LEFT JOIN payment_attempts a ON a.pay_row_id=p.id WHERE p.id={pid}").split('\t')
        def wait_gate(key,job):
            path=w/('gate_'+key+'.ready')
            until=time.monotonic()+10
            while not path.exists() and time.monotonic()<until:
                if job.done():raise AssertionError(('gate did not reach transport',key,job.result()))
                time.sleep(.02)
            assert path.exists(),key
        def release_gate(key):
            (w/('gate_'+key+'.go')).write_text('go')
        def assert_browser_projection(pid,mid,h,price,result):
            assert result['http']==302 and ['merchant',price] in result['events'],result
            f=facts(pid)
            assert f[:2]==[h,str(price)] and int(f[2])>0 and int(f[3])>0 and f[4:] == ['pending',str(price)],f
            assert sql(f"SELECT purpose,COALESCE(retired_reason,'active') FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid}")=='status\tactive'
            assert any(e[0]=='edit' and e[-1]==mid for e in result['events']),result
            assert sql(f"SELECT COUNT(*) FROM service_operations WHERE command_kind='checkout' AND command_ref='{pid}'")=='1'
            return f
        # Admission wins while merchant HTTP is still outstanding. A coupon
        # callback must not open/delete/overwrite the admitted selector.
        pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
        with ThreadPoolExecutor(max_workers=2) as pool:
            job=pool.submit(browser,pid,h,transport_gate='merchant',gate_id='admission_first',gate_pay=int(pid))
            try:
                wait_gate('admission_first',job)
                f=facts(pid);assert f[4]=='creating' and f[1]=='80' and int(f[2])>0
                r=run('discount',callback='dsc_'+h,message_id=mid,record_delete=True)
                assert not any(e[0] in ('send','delete') for e in r['events']) and r['user']['step']=='none',r
                assert facts(pid)==f
            finally:release_gate('admission_first')
            result=job.result()
        f=assert_browser_projection(pid,mid,h,80,result)
        again=browser(pid,h)
        assert again['http']==302 and not any(e[0]=='merchant' for e in again['events']) and facts(pid)==f,again
        cases.append('discount_browser_admission_first_original_receipt_and_projection')

        # Prompt opening keeps the original payment selector. Browser
        # admission overlapping the prompt transport must defer, then
        # reopen the original link and promote that exact selector.
        pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
        with ThreadPoolExecutor(max_workers=2) as pool:
            job=pool.submit(run,'discount',callback='dsc_'+h,message_id=mid,record_delete=True,
                transport_gate='send',gate_id='prompt_first',gate_pay=int(pid),update_id=next(event_sequence))
            try:
                wait_gate('prompt_first',job)
                busy=browser(pid,h)
                assert busy['http']!=302 and not busy['events'] and facts(pid)[2:]==['0','0','','0'],busy
            finally:release_gate('prompt_first')
            r=job.result()
        assert [e[0] for e in r['events']]==['send'] and selector(2001,pid)==mid,r
        f=assert_browser_projection(pid,mid,h,80,browser(pid,h))
        r=run('discount',text='missing-replacement')
        assert facts(pid)==f and not callbacks(r),r
        cases.append('discount_browser_prompt_first_preserves_exact_projection')

        # Edit, replacement send and redundant deletion each overlap first
        # browser admission of the newly committed hash. A busy browser may
        # retry only the same quote; no reservation or HTTP occurs early.
        for stage in ('edit','send','delete'):
            pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
            opts={}
            if stage=='send':opts['edit_results']=[missing]
            if stage=='delete':other=duplicate_selector(pid,mid)
            key='selector_'+stage
            with ThreadPoolExecutor(max_workers=2) as pool:
                job=pool.submit(run,'discount',callback='dsr_'+h,message_id=mid,record_delete=True,
                    transport_gate=stage,gate_id=key,gate_pay=int(pid),update_id=next(event_sequence),**opts)
                try:
                    wait_gate(key,job)
                    current=facts(pid)[0]
                    assert current!=h and facts(pid)[1:]==['100','0','0','','0']
                    busy=browser(pid,current)
                    assert busy['http']!=302 and not busy['events'] and facts(pid)[2:]==['0','0','','0'],busy
                    assert browser(pid,h)['http']!=302
                finally:release_gate(key)
                rr=job.result()
            active=selector(2001,pid)
            assert active==mid if stage!='send' else active!=mid
            if stage=='delete':
                assert sql(f"SELECT retired_reason FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={other}")=='quote_replaced'
            f=assert_browser_projection(pid,active,current,100,browser(pid,current))
            assert sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL")=='1'
            assert facts(pid)==f
        cases.append('discount_browser_admission_overlaps_edit_send_and_redundant_cleanup')
        for stage in ('delete','send'):
            pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
            run('discount',callback='dsc_'+h,message_id=mid)
            key='typed_selector_'+stage
            with ThreadPoolExecutor(max_workers=2) as pool:
                job=pool.submit(run,'discount',text='selector-change',record_delete=True,
                    transport_gate=stage,gate_send_ordinal=1,gate_id=key,gate_pay=pid,update_id=next(event_sequence))
                try:
                    wait_gate(key,job)
                    current=facts(pid)[0]
                    assert current!=h and facts(pid)[1:]==['50','0','0','','0']
                    busy=browser(pid,current)
                    assert busy['http']!=302 and not busy['events'] and facts(pid)[2:]==['0','0','','0'],busy
                    assert browser(pid,h)['http']!=302
                finally:release_gate(key)
                rr=job.result()
            active=selector(2001,pid)
            assert [e[0] for e in rr['events']]==['send','send','delete'] and active!=mid,rr
            assert_browser_projection(pid,active,current,50,browser(pid,current))
        cases.append('discount_browser_admission_overlaps_typed_selector_replacement')
        # Browser can admit the new quote even if Telegram's replacement ACK
        # was lost. The known original card must become its real status;
        # a subsequently delivered replacement callback projects that same
        # original admission and cannot reopen or delete it.
        for code in ('selector-change','selector-fixture'):
            pid,_,h=applied(2001,'selector-fixture');mid=selector(2001,pid)
            run('discount',callback='dsc_'+h,message_id=mid)
            r=run('discount',text=code,record_delete=True,
                send_results=[{'ok':True,'result':{'chat':{'id':2001},'message_id':mid+1}},{'ok':True}],typed_publication_fault=True)
            current=latest(2001)[1];price=int(latest(2001)[2])
            assert [e[0] for e in r['events']]==['send','send'] and selector(2001,pid)==mid,r
            assert sql(f"SELECT purpose FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid}")=='replace_wait'
            f=assert_browser_projection(pid,mid,current,price,browser(pid,current))
            delivered=int(sql('SELECT MAX(message_id)+10000 FROM payment_message_refs WHERE chat_id=2001'))
            r=run('discount',callback='dsc_'+current,message_id=delivered,record_delete=True)
            assert r['user']['step']=='none' and not any(e[0] in ('send','delete') for e in r['events']),r
            assert sql(f"SELECT purpose,COALESCE(retired_reason,'active') FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={delivered}")=='status\tactive'
            assert facts(pid)==f and sql(f"SELECT COUNT(*) FROM service_operations WHERE command_kind='checkout' AND command_ref='{pid}'")=='1'
        cases.append('discount_browser_admission_after_typed_unknown_ack_preserves_original_projection')
        sql("UPDATE setting SET value='"+before_keys+"' WHERE type='PAYMENT_KEYS'")
        state(cartToCartState='on')

        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('presentation-only','percent',20,0,1,1)")
        pa,_,ha=applied(2001,'presentation-only')
        mid=int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pa} AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))
        r=run('manual_checkout',callback='pm_b_'+ha,message_id=mid,update_id=next(event_sequence))
        assert 'rs_'+ha in callbacks(r),r
        r=run('manual_checkout',callback='rs_'+ha,message_id=mid,sent_id=mid+1,update_id=next(event_sequence))
        prompt=r['user']['step'].split(':')
        assert len(prompt)>=3,prompt
        cancel='rcg_'+prompt[2]
        # The fixture assigns the actual acknowledged prompt ID.
        r=run('manual_checkout',callback=cancel,message_id=int(prompt[-1]),update_id=next(event_sequence))
        assert r['user']['step']=='none',r
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={pa})")=='held'
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='presentation-only'")=='1'
        cases.append('discount_presentation_cancel_does_not_release_hold')


        # Both customers can quote the last slot, but only one original invoice may hold it.
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('lastslot','percent',20,0,1,1)")
        pa,_,ha=applied(2001,'lastslot')
        pb,_,hb=applied(2002,'lastslot')
        with ThreadPoolExecutor(max_workers=2) as pool:
            left=pool.submit(issue,pa,2001,ha)
            right=pool.submit(issue,pb,2002,hb)
            results=[left.result(),right.result()]
        assert results.count(['issue','issued'])==1,results
        for i,(pid,uid,h) in enumerate([(pa,2001,ha),(pb,2002,hb)]):
            if results[i]!=['issue','issued']:
                assert results[i][0] in ('denied','contention'),results
                assert issue(pid,uid,h)==['denied','discount_quote_changed']
        assert sql("SELECT COUNT(*) FROM discount_redemptions r JOIN discounts d ON d.id=r.discount_id WHERE d.hash_id='lastslot' AND r.state='held'")=='1'
        cases.append('discount_concurrent_last_slot_one_original_hold')
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('admin-overlap','percent',20,0,3,1)")
        overlap=int(sql("SELECT id FROM discounts WHERE hash_id='admin-overlap'"))
        pa,_,ha=applied(2001,'admin-overlap')
        pb,_,hb=applied(2002,'admin-overlap')
        assert issue(pa,2001,ha)==['issue','issued']
        run('discount_admin',actor=9001,callback=f'editD_{overlap}_count')
        with ThreadPoolExecutor(max_workers=2) as pool:
            hjob=pool.submit(issue,pb,2002,hb)
            ejob=pool.submit(run,'discount_admin',actor=9001,text='2')
            held=hjob.result();ejob.result()
        if held[0]=='contention':held=issue(pb,2002,hb)
        assert held==['issue','issued'],held
        assert sql(f"SELECT expire_count FROM discounts WHERE id={overlap}")=='2'
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={overlap} AND state='held'")=='2'
        assert run('discount_evidence_fixture',actor=2002,pay=pb)['events'][0]==['admit',True]
        clock=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={pa}"))+3600
        with ThreadPoolExecutor(max_workers=2) as pool:
            x=pool.submit(run,'discount_expire_fixture',pay=pa,clock=clock)
            y=pool.submit(run,'settle_fixture',actor=2002,pay=pb)
            assert x.result()['events'][0]==['expire',True]
            assert y.result()['events'][0][1]['funding']=='funded'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={overlap}")=='1'
        assert sql(f"SELECT GROUP_CONCAT(state ORDER BY state) FROM discount_redemptions WHERE discount_id={overlap}")=='consumed,released'
        cases.append('discount_admin_edit_overlaps_hold_then_concurrent_consume_release')


        # Historical entries remain intact. A duplicate Telegram delivery cannot
        # grant the same additional allowance twice; zero is not unlimited.
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use,used_by) VALUES ('historicgrant','percent',20,0,4,1,'[2001]')")
        rid=int(sql("SELECT id FROM discounts WHERE hash_id='historicgrant'"))
        run('standard',callback='selectPlan7_1_none')
        pid,h,_,_=latest(2001)
        run('discount',callback='dsc_'+h)
        run('discount',text='historicgrant')
        assert latest(2001)[1]==h and latest(2001)[2]=='100'
        opening=next(event_sequence);event=next(event_sequence)
        op=dict(actor=9001,callback=f'editDGrantUser{rid}',update_id=opening,callback_id='grant-opening-one')
        typed=dict(actor=9001,text='2001 1',update_id=event,message_id=event)
        run('discount_admin',**op)
        # Deliberately discard the successful response (commit ACK loss
        # at the caller); the database is the only authoritative outcome.
        run('discount_admin',**typed)
        assert sql("SELECT step FROM users WHERE userid=9001")=='none'
        run('discount_admin',**typed)
        # Replay in independent later processes; no wall-clock value is
        # part of the journal source. Simulate a later processing timestamp
        # on a still-active editor in a separate case below.
        rr=run('discount_admin',**op)
        assert rr['user']['step']=='none',rr
        run('discount_admin',**typed)
        assert sql(f"SELECT COUNT(*) FROM discount_allowance_adjustments WHERE discount_id={rid} AND kind='user_grant'")=='1'
        assert sql(f"SELECT used_by FROM discounts WHERE id={rid}")=='[2001]'
        pid,old,h=applied(2001,'historicgrant')
        before=sql("SELECT wallet FROM users WHERE userid=2001")
        sql("UPDATE users SET wallet=0 WHERE userid=2001")
        r=run('wallet',hash=h)['events'][0][1]
        assert r['status']=='insufficient_funds',r
        assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={rid}")=='0'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='4'
        sql(f"UPDATE users SET wallet={before} WHERE userid=2001")
        cases.append('discount_historical_allowance_grant_replay_and_insufficient_wallet_rollback')
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use,used_by) VALUES ('admin-replay','percent',20,0,4,1,'[2001]')")
        rid2=int(sql("SELECT id FROM discounts WHERE hash_id='admin-replay'"))
        def adjustments():
            return sql(f"SELECT kind,amount,COALESCE(previous_remaining,-2),source_ref,input_ref FROM discount_allowance_adjustments WHERE discount_id={rid2} ORDER BY id").splitlines()
        def open_admin(field,**kw):
            cb=f'editDGrantUser{rid2}' if field=='grant' else f'editD_{rid2}_{field}'
            return run('discount_admin',actor=kw.pop('actor',9001),callback=cb,**kw)
        opening2=next(event_sequence);input2=next(event_sequence)
        assert open_admin('grant',update_id=opening2,callback_id='distinct-grant-1')['user']['step']==f'grantDiscountUser{rid2}'
        # Change local processing time of the editor without changing the
        # original event identity (simulates processing in a later process).
        sql("UPDATE users SET temp=JSON_SET(temp,'$.opened_at',UNIX_TIMESTAMP()-10) WHERE userid=9001")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:run('discount_admin',actor=9001,text='2001 2',update_id=input2,message_id=input2),range(2)))
        assert len(adjustments())==1 and adjustments()[0].split('\t')[:3]==['user_grant','2','-2'],results
        original=adjustments()
        assert open_admin('grant',update_id=opening2,callback_id='distinct-grant-1')['user']['step']=='none'
        run('discount_admin',actor=9001,text='2001 2',update_id=input2,message_id=input2)
        assert adjustments()==original
        # New callback generation after an update-ID reset; an earlier
        # consumed input has a higher ID but cannot belong to this editor.
        assert open_admin('grant',update_id=5,callback_id='distinct-grant-2')['user']['step']==f'grantDiscountUser{rid2}'
        r=run('discount_admin',actor=9001,text='2001 2',update_id=input2,message_id=input2)
        assert adjustments()==original and r['user']['step']==f'grantDiscountUser{rid2}',r
        r=run('discount_admin',actor=9001,text='2001 3',update_id=6,message_id=input2+1000000)
        assert r['user']['step']=='none' and len(adjustments())==2 and adjustments()[1].split('\t')[:3]==['user_grant','3','-2']
        assert sql(f"SELECT used_by FROM discounts WHERE id={rid2}")=='[2001]'
        # Consumed opening must not displace an unrelated newer editor.
        r=open_admin('amount',callback_id='other-editor')
        before_editor=sql("SELECT step,temp FROM users WHERE userid=9001")
        r=open_admin('grant',update_id=next(event_sequence),callback_id='distinct-grant-1')
        assert sql("SELECT step,temp FROM users WHERE userid=9001")==before_editor
        run('discount_admin',actor=9001,text='20%')
        # A delegated editor loses authority before a write.
        open_admin('grant',actor=2003)
        sql("UPDATE setting SET value='support' WHERE type='ADMIN_ROLE_2003'")
        run('discount_admin',actor=2003,text='2001 1')
        assert len(adjustments())==2
        sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_2003'; UPDATE users SET step='none',temp=NULL WHERE userid=2003")
        cases.append('discount_admin_exact_open_and_input_replay_concurrency_rollover_and_revocation')
        # Replay an old count edit after a distinct committed edit and after
        # actual consumption. It must not overwrite the current remaining.
        count_open=next(event_sequence);count_input=next(event_sequence)
        open_admin('count',update_id=count_open,callback_id='count-one')
        run('discount_admin',actor=9001,text='6',update_id=count_input,message_id=count_input)
        open_admin('count',callback_id='count-two')
        run('discount_admin',actor=9001,text='5')
        cp,_,ch=applied(2001,'admin-replay')
        assert run('wallet',hash=ch)['events'][0][1]['status']=='funded'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid2}")=='4'
        before=adjustments()
        open_admin('count',update_id=count_open,callback_id='count-one')
        run('discount_admin',actor=9001,text='6',update_id=count_input,message_id=count_input)
        assert adjustments()==before and sql(f"SELECT expire_count FROM discounts WHERE id={rid2}")=='4'
        cases.append('discount_admin_remaining_edit_replay_after_intervening_consumption')
        # A consumed count input must never become a fixed-amount edit to
        # another rule, including after a Telegram update-ID reset.
        other=int(sql("SELECT id FROM discounts WHERE hash_id='historicgrant'"))
        r=run('discount_admin',actor=9001,callback=f'editD_{other}_amount',update_id=5,callback_id='other-rule-rollover')
        assert r['user']['step']==f'editDiscountAmount{other}',r
        r=run('discount_admin',actor=9001,text='6',update_id=count_input,message_id=count_input)
        assert r['user']['step']==f'editDiscountAmount{other}',r
        assert sql(f"SELECT CONCAT(type,':',amount) FROM discounts WHERE id={other}")=='percent:20'
        run('discount_admin',actor=9001,text='20%',update_id=6,message_id=count_input+2000000)
        assert sql(f"SELECT CONCAT(type,':',amount) FROM discounts WHERE id={other}")=='percent:20'
        cases.append('discount_admin_consumed_input_cannot_modify_other_rule')

        # Actual rendered toggle token is single-use even after ABA;
        # archive confirmation is owned by the precise warning generation.
        def toggle():
            rr=run('discount_admin',actor=9001,callback='discount_codes')
            return next(c for c in callbacks(rr) if c.startswith(f'toggleDiscount{rid2}_'))
        first=toggle()
        run('discount_admin',actor=9001,callback=first)
        second=toggle()
        assert first!=second and sql(f"SELECT is_active FROM discounts WHERE id={rid2}")=='0'
        run('discount_admin',actor=9001,callback=second)
        run('discount_admin',actor=9001,callback=first)
        assert sql(f"SELECT is_active FROM discounts WHERE id={rid2}")=='1'
        def archive():
            rr=run('discount_admin',actor=9001,callback=f'delDiscountConfirm{rid2}')
            return next(c for c in callbacks(rr) if c.startswith(f'delDiscount{rid2}_'))
        stale=archive()
        run('discount_admin',actor=9001,callback='discount_codes')
        run('discount_admin',actor=9001,callback=stale)
        assert sql(f"SELECT archived_at IS NULL FROM discounts WHERE id={rid2}")=='1'
        current=archive()
        assert current!=stale
        run('discount_admin',actor=9001,callback=stale)
        assert sql(f"SELECT archived_at IS NULL FROM discounts WHERE id={rid2}")=='1'
        run('discount_admin',actor=9001,callback=current)
        assert sql(f"SELECT archived_at IS NOT NULL AND is_active=0 FROM discounts WHERE id={rid2}")=='1'
        cases.append('discount_admin_toggle_aba_and_archive_confirmation_ownership')

        state()

        for method in ('walletState','zarinpal','cartToCartState'):
            state(walletState='off',**{method:'on'}) if method!='walletState' else state()
            assert 'selectServer2_none' in callbacks(run('shortcut',text='/buy')),method
            assert 'selectServer2_none' in callbacks(run('entry',callback='buySubscription')),method
        state(gatewayAudience={'wallet':'agents'})
        assert 'selectServer2_none' in callbacks(run('shortcut',text='/buy'))
        assert 'selectServer2_none' in callbacks(run('entry',callback='buySubscription'))
        assert 'agentOneBuy' in callbacks(run('shortcut',actor=2002,text='/buy'))
        state(requirePhone='on')
        r=run('shortcut',text='/buy')
        assert 'selectServer2_none' not in callbacks(r) and 'request_contact' in json.dumps(r),r
        state()
        assert run('shortcut',text='/mysubs')['events'], 'owner scoped empty subscriptions'
        oid=run('seed_order')['events'][0][1]
        assert f'orderDetails{oid}' in callbacks(run('shortcut',text='/mysubs'))
        assert f'orderDetails{oid}' not in callbacks(run('shortcut',actor=2002,text='/mysubs'))
        r=run('renew',callback=f'renewAccount{oid}')
        redeem(2001,r,'renew','renew','mainMenu',80)
        cases.append('actual_owned_renewal_discount_and_subscription_shortcut')
        # Same owner can prepare unrelated purchase and renewal quotes, but
        # the serialized per-user allowance must reject the second hold.
        state(cartToCartState='on')
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('sameuser-slot','percent',20,0,3,1)")
        pa,_,ha=applied(2001,'sameuser-slot')
        run('renew',callback=f'renewAccount{oid}')
        pb,old,_,_=latest(2001);pb=int(pb)
        run('discount',callback='dsc_'+old)
        rr=run('discount',text='sameuser-slot')
        hb=latest(2001)[1];assert hb!=old and 'pw_'+hb in callbacks(rr),rr
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(issue,pa,2001,ha),pool.submit(issue,pb,2001,hb,mode='renew')]
            results=[j.result() for j in jobs]
        assert results.count(['issue','issued'])==1,results
        for i,(pid,h,mode) in enumerate([(pa,ha,'standard'),(pb,hb,'renew')]):
            if results[i]!=['issue','issued']:
                assert results[i][0] in ('denied','contention'),results
                assert issue(pid,2001,h,mode=mode)==['denied','discount_quote_changed']
        assert sql("SELECT COUNT(*) FROM discount_redemptions r JOIN discounts d ON d.id=r.discount_id WHERE d.hash_id='sameuser-slot' AND r.state='held'")=='1'
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='sameuser-slot'")=='3'
        for pid in (pa,pb):
            if sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='1':
                clock=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={pid}"))+3600
                assert run('discount_expire_fixture',pay=pid,clock=clock)['events'][0]==['expire',True]
        cases.append('discount_concurrent_same_user_allowance_across_distinct_families')
        state()

        # Deny new commands for an actual trial even if its template or
        # historical amount/agent flag changes. No provider call is permitted.
        sql("INSERT INTO server_plans(id,catid,server_id,title,days,volume,price,descr,active,date,provider_group_ids) SELECT 14,catid,server_id,'Trial fixture',days,volume,0,descr,active,date,provider_group_ids FROM server_plans WHERE id=7")
        trial=run('seed_order',trial=True)['events'][0][1]
        before=sql("SELECT COUNT(*) FROM pays")
        for phase in (0,1):
            if phase:
                sql(f"UPDATE orders_list SET amount=100,agent_bought=1 WHERE id={trial}; UPDATE server_plans SET price=100 WHERE id=14")
            for route,callback in [('renew',f'renewAccountAsk{trial}'),('renew',f'renewAccount{trial}'),('extensions',f'increaseADay{trial}'),('extensions',f'increaseAVolume{trial}')]:
                r=run(route,callback=callback)
                assert not callbacks(r),r
                assert sql("SELECT COUNT(*) FROM pays")==before
        sql(f"UPDATE orders_list SET amount=0,agent_bought=0 WHERE id={trial}; UPDATE server_plans SET price=0,active=0 WHERE id=14")
        for flag,route,callback in [('renewAccountState','renew',f'renewAccount{oid}'),('increaseTimeState','extensions',f'increaseADay{oid}'),('increaseVolumeState','extensions',f'increaseAVolume{oid}'),('sellState','renew',f'renewAccount{oid}')]:
            state(**{flag:'off'})
            r=run(route,callback=callback)
            assert not callbacks(r) and sql("SELECT COUNT(*) FROM pays")==before,(flag,r)
        state()
        r=run('renew',callback=f'renewAccount{oid}')
        pid,h,*_=latest(2001)
        assert 'pw_'+h in callbacks(r),r
        state(renewAccountState='off')
        before_wallet=sql("SELECT wallet FROM users WHERE userid=2001")
        before_ops=sql("SELECT COUNT(*) FROM service_operations")
        r=run('wallet',hash=h,expect_denied=True)
        assert any(e[0]=='denied' for e in r['events']),r
        assert sql("SELECT wallet FROM users WHERE userid=2001")==before_wallet and sql("SELECT COUNT(*) FROM service_operations")==before_ops
        state()
        cases.append('managed_trial_policy_and_revoked_draft_denied_before_effect')


        assert 'selectServer2_none' not in callbacks(run('shortcut',text='/buy',forced='@fixture',member=False))
        assert 'haveJoined/start buy' in callbacks(run('shortcut',text='/buy',forced='@fixture',member=False))
        assert 'selectServer2_none' in callbacks(run('shortcut',callback='haveJoined/start buy',forced='@fixture',member=True))
        for callback,expected in [('shortcutBuy','selectServer2_none'),('shortcutMySubs',f'orderDetails{oid}')]:
            r=run('shortcut',callback=callback,record_delete=True)
            assert expected in callbacks(r) and not any(e[0] in ('edit','delete') for e in r['events']),r
        assert 'haveJoined/start buy' in callbacks(run('shortcut',callback='shortcutBuy',forced='@fixture',member=False))
        assert 'agentOneBuy' in callbacks(run('shortcut',actor=2002,callback='shortcutBuy'))
        state(sellState='off')
        assert 'selectServer2_none' not in callbacks(run('shortcut',callback='shortcutBuy'))
        state()
        cases.append('wallet_credit_shortcuts_preserve_evidence_and_current_entry_guards')
        state(botState='off')
        assert 'selectServer2_none' not in callbacks(run('shortcut',text='/buy'))
        state()
        sql("UPDATE users SET step='banned' WHERE userid=2001")
        assert 'selectServer2_none' not in callbacks(run('shortcut',text='/buy'))
        sql("UPDATE users SET step='none' WHERE userid=2001")
        r=run('shortcut',actor=2019,text='/start buy')
        assert r['user'] and 'selectServer2_none' in callbacks(r),r
        def removed(r):
            return any(e[0]=='send' and e[2] and json.loads(e[2]).get('remove_keyboard') is True for e in r['events'])
        sql("UPDATE users SET step='none' WHERE userid=2001")
        cancel=subprocess.check_output(['php','-r',"require 'messages/loader.php';echo achbotMessage('legacy_buttons.cancel');"],cwd=ROOT,text=True)
        r=run('cancel_idle',actor=2001,text=cancel)
        assert removed(r) and r['user']['step']=='none',r
        canceled=subprocess.check_output(['php','-r',"require 'messages/loader.php';echo achbotMessage('legacy_messages.operation_canceled');"],cwd=ROOT,text=True)
        assert not any(canceled in str(e[1]) for e in r['events'] if e[0]=='send'),r
        sql("UPDATE users SET step='wizwizplanname7' WHERE userid=9001")
        r=run('plan_admin',actor=9001,text='Fixture changed plan')
        assert removed(r) and r['user']['step']=='none' and sql('SELECT title FROM server_plans WHERE id=7')=='Fixture changed plan',r
        sql("UPDATE users SET step='wizwizplanrial7' WHERE userid=9001")
        r=run('plan_admin',actor=9001,text='invalid price')
        assert not removed(r) and r['user']['step']=='wizwizplanrial7',r
        r=run('plan_admin',actor=9001,text='100')
        assert removed(r) and r['user']['step']=='none' and sql('SELECT price FROM server_plans WHERE id=7')=='100',r
        sql("UPDATE server_plans SET title='Plan 7',price=100 WHERE id=7")
        cases.append('terminal_reply_keyboard_removed_and_idle_cancel_not_false_success')
        cases.append('actual_shortcuts_and_callback_share_purchase_methods_and_entry_gates')
        # Trial-only category and server, with an explicit custom purpose.
        sql("INSERT INTO server_categories(id,title,parent,active) VALUES (3,'Trial category',0,1)")
        sql("INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (8,'Trial server','10','fixture','',1,1); INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled) VALUES (8,'https://fixture.invalid','pasarguard','fixture','fixture',8,REPEAT('b',32),'5.5.1',1)")
        sql("INSERT INTO server_plans(id,catid,server_id,title,days,volume,price,descr,active,date,provider_group_ids) VALUES (80,3,8,'Trial only',1,1,0,'description',1,'fixture','[1]'),(81,1,2,'Mixed trial',1,1,0,'description',1,'fixture','[1]'),(82,3,2,'Only trial category',1,1,0,'description',1,'fixture','[1]')")
        state(plandelkhahState='off',testAccount='on')
        assert 'selectServer8_none' not in callbacks(run('entry',callback='buySubscription'))
        assert 'selectCategory3_2_none' not in callbacks(run('catalogue',callback='selectServer2_none'))
        assert 'selectPlan81_1_none' not in callbacks(run('catalogue',callback='selectCategory1_2_none'))
        assert 'freeTrial80_normal' in callbacks(run('trial_catalogue',callback='getTestAccount'))
        assert 'freeTrial81_normal' in callbacks(run('trial_catalogue',callback='getTestAccount'))
        assert 'freeTrial7_normal' not in callbacks(run('trial_catalogue',callback='getTestAccount'))
        assert 'Trial only' not in json.dumps(run('capacity',callback='availableServers2'))
        before=sql('SELECT COUNT(*) FROM pays')
        run('standard',callback='selectPlan80_3_none')
        assert sql('SELECT COUNT(*) FROM pays')==before
        state(plandelkhahState='on')
        assert 'selectServer8_none' not in callbacks(run('entry',callback='buySubscription'))
        assert 'selectCategory3_2_none' not in callbacks(run('catalogue',callback='selectServer2_none'))
        assert 'selectCustomPlan3_8_none' not in callbacks(run('catalogue',callback='selectCategory3_8_none'))
        assert 'selectCustomePlan80_3_none' not in callbacks(run('catalogue',callback='selectCustomPlan3_8_none'))
        mixed=callbacks(run('catalogue',callback='selectCustomPlan1_2_none'))
        assert 'selectCustomePlan7_1_none' in mixed and 'selectCustomePlan81_1_none' not in mixed,mixed
        assert 'selectServer8_much' not in callbacks(run('entry',actor=2002,callback='agentMuchBuy'))
        stock=run('capacity',callback='availableServers2')
        assert stock['events'][0][1]==catalog_message('bot.bot.process_callback_query.message.e8f25aae49'),stock
        rows=json.loads(stock['events'][0][2])['inline_keyboard']
        assert len(rows[0])==3 and rows[1][1]['text']=='Plan 7' and rows[1][2]['text']=='Server 2',rows
        assert 'Trial only' not in json.dumps(stock) and 'Mixed trial' not in json.dumps(stock),stock
        menu=run('menu')
        assert any(b['text']==catalog_message('legacy_buttons.individual_existence') and b.get('callback_data')=='availableServers2' for row in json.loads(menu['events'][0][1])['inline_keyboard'] for b in row),menu
        assert 'availableServers' not in callbacks(menu)
        state(individualExistence='off')
        assert 'availableServers2' not in callbacks(run('menu'))
        assert not run('capacity',callback='availableServers2')['events']
        state(remark='manual')
        sql("UPDATE users SET step='none' WHERE userid IN (2001,2002)")
        assert run('standard',callback='selectPlan80_3_none')['user']['step']=='none'
        assert run('standard',actor=2002,callback='selectPlan81_1_much')['user']['step']=='none'
        assert run('catalogue',callback='selectCustomePlan81_1_none')['user']['step']=='none'
        sql("UPDATE users SET step='enterCustomPlanName81_1_2_3_none' WHERE userid=2001")
        run('catalogue',text='custom12345')
        assert sql('SELECT COUNT(*) FROM pays')==before
        state()
        sql("UPDATE users SET step='none' WHERE userid=2001")
        cases.append('actual_trial_only_and_mixed_catalogue_purpose_and_custom_gate')
        # A previously displayed commercial quote must not buy a plan which
        # has since become a dedicated trial. Neither path may reserve funds.
        for mode in ('standard','custom'):
            if mode=='custom':
                sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_none' WHERE userid=2001")
                r=run('catalogue',text='custom12345')
            else:
                r=run('standard',callback='selectPlan7_1_none')
            _,h,_,_=latest(2001)
            assert 'pw_'+h in callbacks(r),r
            queries=['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM service_effects','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet,freetrial FROM users WHERE userid=2001','SELECT COUNT(*) FROM orders_list']
            snapshot=tuple(sql(q) for q in queries)
            sql('UPDATE server_plans SET price=0 WHERE id=7')
            denied=run('wallet',hash=h,expect_denied=True)
            assert denied['events'][0]==['denied','service_plan_unavailable'],denied
            assert tuple(sql(q) for q in queries)==snapshot
            sql('UPDATE server_plans SET price=100 WHERE id=7')
        cases.append('actual_trial_conversion_refuses_existing_unfunded_standard_and_custom_drafts')

        # Configured zero-price agent and primary owner use exact service
        # command, not trial entitlement or a fabricated monetary debit.
        state(walletState='off')
        sql("UPDATE users SET discount_percent='{\"normal\":100}' WHERE userid=2002")
        # No monetary method is enabled. Authorized zero standard and
        # custom offers remain selectable throughout the catalogue.
        assert 'selectServer2_none' in callbacks(run('entry',callback='buySubscription'))
        assert 'selectServer2_one' in callbacks(run('entry',actor=2002,callback='agentOneBuy'))
        assert 'selectServer2_much' in callbacks(run('entry',actor=2002,callback='agentMuchBuy'))
        assert 'selectServer2_none' in callbacks(run('entry',actor=9001,callback='buySubscription'))
        assert 'selectCategory1_2_one' in callbacks(run('catalogue',actor=2002,callback='selectServer2_one'))
        cb=callbacks(run('catalogue',actor=2002,callback='selectCategory1_2_one'))
        assert 'selectPlan7_1_one' in cb and 'selectCustomPlan1_2_one' in cb,cb
        assert 'selectPlan7_1_none' in callbacks(run('catalogue',callback='selectCategory1_2_none'))
        cases.append('zero_commercial_catalogue_without_any_monetary_method')
        def free_checkout(uid,r,count):
            pid,h,price,qty=latest(uid)
            assert int(price)==0 and max(1,int(qty))==count,r
            assert 'pw_'+h in callbacks(r),r
            assert not any(x.startswith('freeTrial') for x in callbacks(r)),r
            before=sql(f'SELECT wallet,freetrial FROM users WHERE userid={uid}')
            debit_count=sql('SELECT COUNT(*) FROM wallet_entries')
            funded=run('wallet',actor=uid,hash=h)['events'][0][1]
            assert funded['status']=='funded',funded
            quote=json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={funded['operation']}"))['request']
            assert quote['price']==0 and quote['quantity']==count and quote['plan_id']==7,quote
            assert sql(f'SELECT debit_entry_id IS NULL FROM service_operations WHERE id={funded["operation"]}')=='1'
            assert sql('SELECT COUNT(*) FROM wallet_entries')==debit_count
            assert sql(f'SELECT wallet,freetrial FROM users WHERE userid={uid}')==before
            assert run('wallet',actor=uid,hash=h)['events'][0][1]['status']=='already_funded'
        free_checkout(2002,run('standard',actor=2002,callback='selectPlan7_1_one'),1)
        free_checkout(2002,run('standard',actor=2002,callback='selectPlan7_1_none'),1)
        run('standard',actor=2002,callback='selectPlan7_1_much')
        free_checkout(2002,run('standard',actor=2002,text='3'),3)
        free_checkout(9001,run('standard',actor=9001,callback='selectPlan7_1_none'),1)
        cases.append('actual_zero_agent_single_bulk_and_primary_commercial_no_money_or_trial')
        # An originally authorized zero commercial draft is not a grant after
        # its configured agency entitlement changes before reservation.
        r=run('standard',actor=2002,callback='selectPlan7_1_one')
        _,h,price,_=latest(2002)
        assert int(price)==0 and 'pw_'+h in callbacks(r),r
        before=tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM service_effects','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet,freetrial FROM users WHERE userid=2002'])
        for value in [50,"100junk"]:
            sql("UPDATE users SET discount_percent='"+json.dumps({'normal':value})+"' WHERE userid=2002")
            denied=run('wallet',actor=2002,hash=h,expect_denied=True)
            assert denied['events'][0]==['denied','checkout_zero_commercial_changed'],denied
            assert before==tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM service_effects','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet,freetrial FROM users WHERE userid=2002'])
        cases.append('zero_commercial_current_agency_authorization_rechecked_before_reservation')
        # A committed revocation wins before the actual reservation even
        # when the original draft is valid and the callback is already waiting.
        # Hold the real affected row, prove lock contention, then COMMIT.
        changes=[
            ("UPDATE users SET is_agent=0 WHERE userid=2002",
             "UPDATE users SET is_agent=1 WHERE userid=2002"),
            ("UPDATE server_plans SET price=0 WHERE id=7",
             "UPDATE server_plans SET price=100 WHERE id=7"),
            ("UPDATE setting SET value=JSON_SET(value,'$.agencyState','off') WHERE type='BOT_STATES'",
             "UPDATE setting SET value=JSON_SET(value,'$.agencyState','on') WHERE type='BOT_STATES'"),
        ]
        sql("""UPDATE users SET discount_percent='{"normal":100}' WHERE userid=2002""")
        client=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--batch','--skip-column-names','--unbuffered',DB]
        for index,(revoke,restore) in enumerate(changes):
            holder=subprocess.Popen(client,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                holder.stdin.write("START TRANSACTION; "+revoke+"; SELECT 'locked';\n");holder.stdin.flush()
                assert holder.stdout.readline().strip()=='locked'
                with ThreadPoolExecutor(max_workers=1) as pool:
                    waiting=pool.submit(run,'wallet',actor=2002,hash=h,expect_denied=True,expect_conflict=True)
                    try:
                        end=time.monotonic()+5
                        while time.monotonic()<end:
                            processes=sql("SHOW FULL PROCESSLIST")
                            expected=('idx_users_userid_v1','category_active','LOCK IN SHARE MODE')[index]
                            if any(expected in line and ('FOR UPDATE' in line or 'LOCK IN SHARE MODE' in line)
                                   for line in processes.splitlines()):break
                            assert not waiting.done(),waiting.result()
                            time.sleep(.05)
                        else:raise AssertionError(('reservation_did_not_reach_locked_query',index,processes))
                    finally:
                        holder.stdin.write("COMMIT;\n");holder.stdin.flush()
                    denied=waiting.result(timeout=15)
                    assert denied['events'][0] in (['denied','checkout_zero_commercial_changed'],['snapshot_conflict',1020]),denied
                    assert before==tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM service_effects','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet,freetrial FROM users WHERE userid=2002'])
                    fresh=run('wallet',actor=2002,hash=h,expect_denied=True)
                    assert fresh['events'][0]==['denied','checkout_zero_commercial_changed'],fresh
                assert before==tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM service_effects','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet,freetrial FROM users WHERE userid=2002'])
            finally:
                holder.stdin.close()
                holder.wait(timeout=5)
                sql(restore)
        cases.append('zero_commercial_synchronized_role_plan_policy_revocation_before_reservation')
        # The custom wizard shares the price calculator and the original
        # monetary method gate. Raw zero must be proven from configured
        # rates or the current agency entitlement; redeemed discounts are
        # separately authorized before consumption.
        state()
        sql("""UPDATE users SET discount_percent='{"normal":100}' WHERE userid=2002""")
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_one' WHERE userid=2002")
        r=run('catalogue',actor=2002,text='agencyzero12345')
        pid,h,price,_=latest(2002)
        assert int(price)==0 and 'pw_'+h in callbacks(r),r
        assert json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={pid}"))['zero_custom']=='agency'
        state(agencyState='off')
        denied=run('wallet',actor=2002,hash=h,expect_denied=True)
        assert denied['events'][0]==['denied','checkout_zero_custom_changed'],denied
        state()
        sql("""UPDATE users SET discount_percent='{"normal":50}' WHERE userid=2002""")
        denied=run('wallet',actor=2002,hash=h,expect_denied=True)
        assert denied['events'][0]==['denied','checkout_zero_custom_changed'],denied
        sql("""UPDATE users SET discount_percent='{"normal":100}' WHERE userid=2002""")
        before=sql("SELECT wallet,freetrial FROM users WHERE userid=2002")
        ledger=sql("SELECT COUNT(*) FROM wallet_entries")
        funded=run('wallet',actor=2002,hash=h)['events'][0][1]
        assert funded['status']=='funded',funded
        assert sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={funded['operation']}")=='1'
        assert sql("SELECT wallet,freetrial FROM users WHERE userid=2002")==before
        assert sql("SELECT COUNT(*) FROM wallet_entries")==ledger
        state(gbPrice=0,dayPrice=0)
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_none' WHERE userid=2001")
        r=run('catalogue',text='configzero12345')
        pid,h,price,_=latest(2001)
        assert int(price)==0 and 'pw_'+h in callbacks(r),r
        assert json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={pid}"))['zero_custom']=='configured_rates'
        state(gbPrice=1,dayPrice=0)
        denied=run('wallet',hash=h,expect_denied=True)
        assert denied['events'][0]==['denied','checkout_zero_custom_changed'],denied
        state(gbPrice=0,dayPrice=0,walletState='off')
        assert 'selectServer2_none' in callbacks(run('entry',callback='buySubscription'))
        assert 'selectCustomPlan1_2_none' in callbacks(run('catalogue',callback='selectCategory1_2_none'))
        assert 'selectPlan7_1_none' in callbacks(run('catalogue',callback='selectCategory1_2_none'))
        funded=run('wallet',hash=h)['events'][0][1]
        assert funded['status']=='funded',funded
        assert sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={funded['operation']}")=='1'
        assert run('wallet',hash=h)['events'][0][1]['status']=='already_funded'
        state()
        sql("UPDATE users SET step='selectCustomPlanGB7_1_none' WHERE userid=2001")
        assert run('catalogue',text='1e2')['user']['step']=='selectCustomPlanGB7_1_none'
        assert run('catalogue',text='2')['user']['step']=='selectCustomPlanDay7_1_2_none'
        assert run('catalogue',text='3')['user']['step']=='enterCustomPlanName7_1_2_3_none'
        cases.append('zero_custom_configured_rates_and_agency_without_monetary_methods')
        state(testAccount='on',renewAutoState='on')
        r=run('standard',callback='selectPlan7_1_none')
        pid,h,price,_=latest(2001)
        assert int(price)>0 and 'pw_'+h in callbacks(r),r
        before=tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet FROM users WHERE userid=2001'])
        sql('UPDATE server_plans SET active=1,price=0 WHERE id=14')
        state(sellState='off',testAccount='on',renewAutoState='on')
        denied=run('wallet',hash=h,expect_denied=True)
        assert denied['events'][0]==['denied','checkout_sales_disabled'],denied
        assert tuple(sql(q) for q in ['SELECT COUNT(*) FROM service_operations','SELECT COUNT(*) FROM wallet_entries','SELECT ucount FROM server_info WHERE id=2','SELECT wallet FROM users WHERE userid=2001'])==before
        assert 'buySubscription' not in callbacks(run('menu'))
        assert 'getTestAccount' in callbacks(run('menu'))
        assert 'freeTrial14_normal' in callbacks(run('trial_catalogue',callback='getTestAccount'))
        state(sellState='off',testAccount='off',renewAutoState='on')
        assert 'getTestAccount' not in callbacks(run('menu'))
        assert 'buySubscription' in callbacks(run('menu',actor=9001))
        for actor in (2001,2002,2003,2004):
            assert not set(callbacks(run('menu',actor=actor))) & {'buySubscription','agentOneBuy','agentMuchBuy'}
            assert 'increaseMyWallet' in callbacks(run('menu',actor=actor))
            assert not any(x.startswith('selectServer') for x in callbacks(run('entry',actor=actor,callback='buySubscription')))
            assert not any(x.startswith('selectServer') for x in callbacks(run('shortcut',actor=actor,text='/buy')))
            assert not callbacks(run('catalogue',actor=actor,callback='selectCategory1_2_none'))
        assert 'selectServer2_none' in callbacks(run('entry',actor=9001,callback='buySubscription'))
        cases.append('sales_closure_denies_unissued_positive_quote_preserves_independent_trial_switch')
        # The original valid code is consumed atomically even when all
        # monetary methods are disabled after the positive draft was issued.
        state()
        run('standard',callback='selectPlan7_1_none')
        pid,h,price,_=latest(2001)
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('nomoneyfull','percent',100,0,1,-1)")
        state(walletState='off')
        mid=selector(2001,pid)
        run('discount',callback='dsc_'+h)
        r=run('discount',text='nomoneyfull',record_delete=True)
        h=latest(2001)[1]
        assert 'pw_'+h in callbacks(r),r
        assert [e[0] for e in r['events']]==['send','send','delete'] and r['events'][-1][1:]==[mid,2001] and selector(2001,pid)!=mid,r
        assert any(b.get('text')==catalog_message('purchase.select_plan.button.8719396e1e') for e in r['events'] if e[0]=='send' and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row),r
        assert sql(f"SELECT price FROM pays WHERE id={pid}")=='0'
        before=sql("SELECT COUNT(*) FROM wallet_entries")
        op=run('wallet',hash=h)['events'][0][1]
        assert op['status']=='funded' and sql("SELECT COUNT(*) FROM wallet_entries")==before
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
        cases.append('full_discount_zero_confirmation_without_wallet_or_gateway')
        # Fresh discount discovery works for each existing commercial route
        # with all monetary methods off, or an ineligible method audience.
        no_method_notice='⚠️ هیچ روش پرداختی برای مبلغ فعلی در دسترس نیست. کد تخفیف در صورتی قابل استفاده است که مبلغ نهایی صفر شود یا یکی از روش\u200cهای پرداخت برای مبلغ جدید در دسترس باشد.'
        def buttons(r):
            return [b for e in r['events'] if e[0] in ('send','edit') and len(e)>2 and e[2]
                for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row]
        def no_money_card(r,pid):
            cb=callbacks(r)
            assert 'dsc_'+sql(f'SELECT hash_id FROM pays WHERE id={pid}') in cb,r
            assert not any(b.get('url') or b.get('callback_data','').startswith(('payBuyWith','payCustomWith','payRenewWith','pm_','mcm_')) for b in buttons(r)),r
            assert sum(no_method_notice in e[1] for e in r['events'] if e[0] in ('send','edit'))==1,r
        def reject_partial(uid,r,tag,discount_type='percent',amount=20,maximum=None,stale_state=None,stale_keys=None,**configuration):
            pid,h,price,_=latest(uid)
            no_money_card(r,pid)
            run('discount',actor=uid,callback='dsc_'+h)
            max_value='NULL' if maximum is None else str(maximum)
            sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use,max_discount) VALUES ('{tag}','{discount_type}',{amount},0,2,-1,{max_value})")
            queries=[f"SELECT * FROM pays WHERE id={pid}",f"SELECT * FROM discounts WHERE hash_id='{tag}'",
                'SELECT COUNT(*) FROM wallet_entries','SELECT COUNT(*) FROM service_operations',
                'SELECT COUNT(*) FROM payment_attempts','SELECT id,ucount FROM server_info ORDER BY id']
            # Message tracking may change after rendering; compare actual
            # immutable draft/discount and financial fields instead.
            queries[0]=f"SELECT price,checkout_draft_context,state,checkout_operation_id FROM pays WHERE id={pid}"
            snapshot=tuple(sql(q) for q in queries)
            extra=dict(configuration)
            if stale_state is not None:extra['stale_state']=stale_state
            if stale_keys is not None:extra['stale_keys']=stale_keys
            rr=run('discount',actor=uid,text=tag,**extra)
            no_money_card(rr,pid)
            assert not any(e[0]=='notice' for e in rr['events']),rr
            assert tuple(sql(q) for q in queries)==snapshot,(tag,rr)
            assert rr['user']['step']=='none',rr
            return rr
        state(walletState='off')
        sql("UPDATE users SET discount_percent='{\"normal\":0}' WHERE userid=2002")
        for uid,mode,back,quantity,tag in [(2001,'standard','selectCategory1_2_none',1,'freshordinary'),
                (2002,'standard','selectCategory1_2_one',1,'freshagent'),
                (2002,'standard','selectCategory1_2_much',3,'freshbulk'),
                (2001,'custom','mainMenu',1,'freshcustom'),
                (2002,'custom','mainMenu',1,'freshagentcustom')]:
            if mode=='custom':
                role='one' if uid==2002 else 'none'
                assert 'selectCustomPlan1_2_'+role in callbacks(run('catalogue',actor=uid,callback='selectCategory1_2_'+role))
                run('catalogue',actor=uid,callback='selectCustomePlan7_1_'+role)
                run('catalogue',actor=uid,text='2')
                run('catalogue',actor=uid,text='3')
                r=run('catalogue',actor=uid,text='custom12345')
            elif quantity>1:
                run('standard',actor=uid,callback='selectPlan7_1_much')
                r=run('standard',actor=uid,text=str(quantity))
            else:
                r=run('standard',actor=uid,callback='selectPlan7_1_'+('one' if uid==2002 else 'none'))
            pid,h,price,_=latest(uid)
            assert int(price)>0,(tag,r)
            before=sql(f"SELECT wallet,freetrial FROM users WHERE userid={uid}")
            ledger=sql("SELECT COUNT(*) FROM wallet_entries")
            r=reject_partial(uid,r,tag+'partial','amount',1)
            r=reject_partial(uid,r,tag+'capped','percent',100,1)
            r=redeem(uid,r,tag+'full',mode,back,0,quantity,True)
            assert sql(f"SELECT wallet,freetrial FROM users WHERE userid={uid}")==before
            assert sql("SELECT COUNT(*) FROM wallet_entries")==ledger
            assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
            assert run('wallet',actor=uid,hash=latest(uid)[1])['events'][0][1]['status']=='already_funded'
        cases.append('fresh_ordinary_agent_bulk_custom_discount_only_routes_atomic_partial_refusal')
        # A configured but audience-denied method is not available.
        state(gatewayAudience={'wallet':'agents'})
        r=run('standard',callback='selectPlan7_1_none')
        r=reject_partial(2001,r,'audiencedeniedpartial',stale_state={'gatewayAudience':{'wallet':'all'}})
        redeem(2001,r,'audiencedeniedfull','standard','selectCategory1_2_none',0,zero=True)
        # A stale request's enabled gateway flag cannot consume a positive
        # discount after the current policy was switched off.
        state(walletState='off')
        r=run('standard',callback='selectPlan7_1_none')
        r=reject_partial(2001,r,'staleflagpartial',stale_state={'walletState':'on'})
        redeem(2001,r,'staleflagfull','standard','selectCategory1_2_none',0,zero=True)
        # A configured flag without its actual credential does not count.
        state(walletState='off',zarinpal='on')
        r=run('standard',callback='selectPlan7_1_none')
        r=reject_partial(2001,r,'missingmerchantpartial',stale_keys={'zarinpal':'fixture-removed'})
        redeem(2001,r,'missingmerchantfull','standard','selectCategory1_2_none',0,zero=True)
        cases.append('current_audience_flag_and_credential_not_stale_request_snapshot')
        state(walletState='off')
        # Existing service renewal also supports discount-only checkout.
        r=run('renew',callback=f'renewAccount{oid}')
        pid,h,price,_=latest(2001)
        assert int(price)>0 and 'dsc_'+h in callbacks(r),r
        assert 'pw_'+h not in callbacks(r),r
        r=reject_partial(2001,r,'nomoneyrenewpartial')
        before=sql("SELECT COUNT(*) FROM wallet_entries")
        before_wallet=sql("SELECT wallet FROM users WHERE userid=2001")
        mid=selector(2001,pid)
        r=redeem(2001,r,'nomoneyrenew','renew','mainMenu',0,zero=True)
        assert [e[0] for e in r['events']]==['send','send','delete'] and r['events'][-1][1:]==[mid,2001],r
        assert any(b.get('text')==catalog_message('renewal.free_confirmation.renew') for e in r['events'] if e[0]=='send' and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row),r
        assert sql("SELECT COUNT(*) FROM wallet_entries")==before
        assert sql("SELECT wallet FROM users WHERE userid=2001")==before_wallet
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={pid}")=='0'
        h=latest(2001)[1]
        op=run('wallet',hash=h)['events'][0][1]
        assert op['status']=='already_funded' and sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={op['operation']}")=='1'
        cases.append('fresh_renewal_full_discount_without_monetary_methods')
        state()

        # Active representative pricing must not depend on route or historical
        # classification. Assert the actual persisted user checkout drafts.
        sql("UPDATE users SET step='none',discount_percent='{\"normal\":25,\"plans\":{\"7\":40},\"servers\":{\"2\":30}}' WHERE userid=2002")
        for plan_scope,percent in [('off',30),('on',40)]:
            state(agencyPlanDiscount=plan_scope)
            for route in ('none','one'):
                r=run('standard',actor=2002,callback=f'selectPlan7_1_{route}')
                assert int(latest(2002)[2])==100-percent,(route,r,latest(2002))
                sql(f"UPDATE users SET step='enterCustomPlanName7_1_2_3_{route}' WHERE userid=2002")
                r=run('catalogue',actor=2002,text='uniform12345')
                assert int(latest(2002)[2])==2*(10-10*percent//100)+3*(20-20*percent//100),(route,r)
            run('standard',actor=2002,callback='selectPlan7_1_much')
            run('standard',actor=2002,text='3')
            assert int(latest(2002)[2])==300-3*percent
        state(agencyState='off')
        run('standard',actor=2002,callback='selectPlan7_1_none')
        assert int(latest(2002)[2])==100
        before=sql("SELECT COUNT(*) FROM pays")
        run('standard',actor=2002,callback='selectPlan7_1_one')
        assert sql("SELECT COUNT(*) FROM pays")==before
        state()
        sql("UPDATE users SET is_agent=1,discount_percent='{\"normal\":25}' WHERE userid=2001")
        for old_flag in (0,1):
            sql(f"UPDATE orders_list SET agent_bought={old_flag} WHERE id={oid}")
            r=run('renew',callback=f'renewAccount{oid}')
            assert int(latest(2001)[2])==75,r
        sql("UPDATE users SET is_agent=0 WHERE userid=2001")
        r=run('renew',callback=f'renewAccount{oid}')
        assert int(latest(2001)[2])==100,r
        cases.append('actual_current_agency_discount_standard_bulk_custom_and_renewal')
        base_keys={'bankAccount':'fixture-bank','holderName':'fixture-holder','private':'PRIVATE_SYNTHETIC'}
        methods=[
            ('walletState','wallet',{},'pw_'),
            ('cartToCartState','bank_transfer',{},'pm_b_'),
            ('giftCardState','gift_card',{'giftCardUrl':'https://fixture.invalid/gift'},'pm_g_'),
            ('manualUsdtState','manual_usdt',{'manualUsdtWalletBEP20':'0x'+'a'*40,'manualUsdtRateToman':'1000'},'mcm_'),
            ('manualUsdtState','manual_trx',{'manualTrxWallet':'T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb','manualTrxRateToman':'1000'},'mcm_'),
            ('zarinpal','zarinpal',{'zarinpal':'fixture-merchant'},'zarinpal'),
            ('nextpay','nextpay',{'nextpay':'fixture-merchant'},'nextpay'),
            ('nowPaymentOther','nowpayments',{'nowpayment':'fixture-merchant','manualUsdtRateToman':'1000'},'nowpayment'),
        ]
        for flag,method,keys,_ in methods[1:5]:
            code='manual-discount-'+method
            sql("UPDATE setting SET value='"+json.dumps(base_keys|keys)+"' WHERE type='PAYMENT_KEYS'")
            state(**{flag:'on'})
            sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{code}','percent',20,0,1,1)")
            pid,_,h=applied(2001,code)
            network={'manual_usdt':'BEP20','manual_trx':'TRON'}.get(method)
            assert issue(pid,2001,h,method=method,network=network)==['issue','issued']
            assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={pid})")=='held'
            assert run('discount_evidence_fixture',pay=pid,method=method)['events'][0]==['admit',True]
            assert run('settle_fixture',pay=pid)['events'][0][1]['funding']=='funded'
            assert run('settle_fixture',pay=pid)['events'][0][1]['credit']['replayed']
            assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={pid})")=='consumed'
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='0'
            cases.append('discount_manual_'+method+'_shared_journal')
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state()
        for index,(flag,method,keys,prefix) in enumerate(methods):
            sql("UPDATE setting SET value='"+json.dumps(base_keys|keys)+"' WHERE type='PAYMENT_KEYS'")
            state(**({'walletState':'off',flag:'on'} if flag!='walletState' else {'walletState':'on'}))
            r=run('standard',callback='selectPlan7_1_none')
            pid,h,price,_=latest(2001)
            def method_visible(r):
                if method in ('zarinpal','nextpay','nowpayments'):
                    return any('?'+prefix+'&hash_id='+h in b.get('url','') for b in buttons(r))
                return prefix+h in callbacks(r)
            assert method_visible(r), (method,r)
            state(**({'walletState':'off',flag:'on'} if flag!='walletState' else {'walletState':'on'}),
                gatewayMaxAmountToman={method:80})
            r=run('standard',callback='selectPlan7_1_none')
            pid,h,price,_=latest(2001)
            assert int(price)==100 and not method_visible(r),(method,r)
            no_money_card(r,pid)
            code='methodpositive'+str(index)
            sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{code}','percent',20,0,2,-1)")
            run('discount',callback='dsc_'+h)
            rr=run('discount',text=code)
            h=latest(2001)[1]
            assert method_visible(rr) and latest(2001)[2]=='80',(method,rr)
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
            assert not any(no_method_notice in e[1] for e in rr['events'] if e[0] in ('send','edit')),rr
        # TRX-only configuration must not become usable via the USDT audience.
        state(walletState='off',manualUsdtState='on',gatewayAudience={'manual_trx':'off','manual_usdt':'all'})
        sql("UPDATE setting SET value='"+json.dumps(base_keys|methods[4][2])+"' WHERE type='PAYMENT_KEYS'")
        r=run('standard',callback='selectPlan7_1_none')
        r=reject_partial(2001,r,'trxaudiencepartial')
        redeem(2001,r,'trxaudiencefull','standard','selectCategory1_2_none',0,zero=True)
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state()
        cases.append('all_eight_configured_methods_positive_discount_and_crypto_audience_exactness')
        cases.append('all_eight_method_caps_and_final_discount_inclusive_boundary')
        state(gatewayMaxAmountToman={'wallet':100})
        run('standard',actor=2002,callback='selectPlan7_1_much')
        r=run('standard',actor=2002,text='3')
        pid,h,price,_=latest(2002)
        assert int(price)>100 and 'pw_'+h not in callbacks(r),r
        state(gatewayMaxAmountToman={'wallet':100})
        r=run('standard',callback='selectPlan7_1_none');pid,h,price,_=latest(2001)
        assert 'pw_'+h in callbacks(r) and int(price)==100,r
        state(gatewayMaxAmountToman={'wallet':99},gatewayAudience={'wallet':'off'},
            gatewayRuleExemptUsers={'wallet':[2001]})
        before=tuple(sql(q) for q in ('SELECT COUNT(*) FROM service_operations',
            'SELECT COUNT(*) FROM wallet_entries','SELECT wallet FROM users WHERE userid=2001'))
        rr=run('wallet',hash=h,expect_denied=True,stale_state={'gatewayMaxAmountToman':{'wallet':0}})
        assert rr['events']==[['denied','checkout_method_unavailable']],rr
        assert tuple(sql(q) for q in ('SELECT COUNT(*) FROM service_operations',
            'SELECT COUNT(*) FROM wallet_entries','SELECT wallet FROM users WHERE userid=2001'))==before
        assert sql(f'SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}')=='1'
        state(gatewayMaxAmountToman={'wallet':100},gatewayAudience={'wallet':'off'},
            gatewayRuleExemptUsers={'wallet':[2001]})
        assert run('wallet',hash=h)['events'][0][1]['status']=='funded'
        state()
        cases.append('bulk_total_and_locked_wallet_cap_with_exemption_and_stale_request')
        # A nonqualifying audience gets an independent monetary alternative
        # after discounts, not an arbitrary grant from the cached keyboard.
        fallback={'gatewayAmountMode':{'wallet':'fallback'},
                  'gatewayMaxAmountToman':{'wallet':80},'gatewayAudience':{'wallet':'off'}}
        state(**fallback)
        r=run('standard',callback='selectPlan7_1_none')
        pid,h,price,_=latest(2001)
        assert int(price)==100 and 'pw_'+h not in callbacks(r),r
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('fallbackroute20','percent',20,0,2,-1)")
        run('discount',callback='dsc_'+h)
        rr=run('discount',text='fallbackroute20')
        h=latest(2001)[1]
        assert latest(2001)[2]=='80' and 'pw_'+h in callbacks(rr),rr
        state(**{**fallback,'gatewayMaxAmountToman':{'wallet':79}})
        before=tuple(sql(q) for q in ('SELECT COUNT(*) FROM service_operations',
            'SELECT COUNT(*) FROM wallet_entries','SELECT wallet FROM users WHERE userid=2001'))
        rr=run('wallet',hash=h,expect_denied=True,stale_state=fallback)
        assert rr['events']==[['denied','checkout_method_unavailable']],rr
        assert tuple(sql(q) for q in ('SELECT COUNT(*) FROM service_operations',
            'SELECT COUNT(*) FROM wallet_entries','SELECT wallet FROM users WHERE userid=2001'))==before
        state(**fallback)
        assert run('wallet',hash=h)['events'][0][1]['status']=='funded'
        # An eligible audience has no amount ceiling in fallback mode.
        state(**{**fallback,'gatewayAudience':{'wallet':'all'}})
        r=run('standard',callback='selectPlan7_1_none')
        pid,h,price,_=latest(2001)
        assert int(price)==100 and 'pw_'+h in callbacks(r),r
        # The entire bulk total, not each item, must pass the alternative.
        state(**{**fallback,'gatewayMaxAmountToman':{'wallet':100}})
        run('standard',actor=2002,callback='selectPlan7_1_much')
        r=run('standard',actor=2002,text='3')
        pid,h,price,_=latest(2002)
        assert int(price)>100 and 'pw_'+h not in callbacks(r),r
        state()
        cases.append('fallback_actual_discount_bulk_total_and_locked_wallet_admission')
        # Invalid destination types are unavailable, never an implicit
        # string conversion into a bank recipient or crypto destination.
        state(walletState='off',cartToCartState='on',giftCardState='on',manualUsdtState='on')
        invalid_keys=base_keys|{'bankAccount':['invalid'],'holderName':['invalid'],
            'giftCardUrl':['invalid'],'manualUsdtWalletBEP20':['invalid'],
            'manualTrxWallet':['invalid'],'manualUsdtRateToman':'1000','manualTrxRateToman':'1000'}
        sql("UPDATE setting SET value='"+json.dumps(invalid_keys)+"' WHERE type='PAYMENT_KEYS'")
        r=run('standard',callback='selectPlan7_1_none')
        r=reject_partial(2001,r,'malformedmethodpartial')
        redeem(2001,r,'malformedmethodfull','standard','selectCategory1_2_none',0,zero=True)
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state()
        cases.append('malformed_payment_destinations_do_not_block_free_or_consume_partial_discount')
        # Wallet recharge uses the same local admission checks, but its own
        # NOWPayments flag and no Wallet self-payment.
        def assert_topup_methods(expected,**configuration):
            before=int(sql("SELECT COUNT(*) FROM pays"))
            sql(f"UPDATE users SET step='achbotWalletTopup:amount:100000:81:{int(time.time())}' WHERE userid=2001")
            rr=run('topup',**configuration)
            assert ['topup','created'] in rr['events'],rr
            assert int(sql("SELECT COUNT(*) FROM pays"))==before+1,rr
            pid,h,price,_=latest(2001)
            assert price=='100000',rr
            sends=[e for e in rr['events'] if e[0]=='send']
            assert len(sends)==1 and sends[0][3]=='HTML' and '100,000' in sends[0][1],rr
            actual=set()
            for b in buttons(rr):
                cb=b.get('callback_data','');url=b.get('url','')
                if cb=='dc_'+h:continue
                elif cb=='pm_b_'+h:actual.add('bank_transfer')
                elif cb=='pm_g_'+h:actual.add('gift_card')
                elif cb=='mcm_'+h:actual.add('crypto')
                else:
                    urls={f'https://fixture.invalid/pay/checkout.php?{flag}&hash_id={h}':m
                        for flag,m in [('nowpayment','nowpayments'),('zarinpal','zarinpal'),('nextpay','nextpay')]}
                    assert url in urls,(b,rr)
                    actual.add(urls[url])
            assert actual==expected and 'dc_'+h in callbacks(rr),(expected,actual,rr)
            if not expected:
                assert any('هیچ روش پرداختی' in e[1] for e in rr['events'] if e[0]=='send'),rr
            assert not any(x.startswith('dsc_') for x in callbacks(rr)),rr
        for flag,method,keys,_ in methods:
            sql("UPDATE setting SET value='"+json.dumps(base_keys|keys)+"' WHERE type='PAYMENT_KEYS'")
            state(walletState='off',**{flag:'on'}) if flag!='walletState' else state()
            expected={'crypto' if method in ('manual_usdt','manual_trx') else method}
            if method=='nowpayments':
                assert_topup_methods(set())
                state(walletState='off',nowPaymentWallet='on')
                assert_topup_methods(expected)
            else:
                assert_topup_methods(set() if method=='wallet' else expected)
        cases.append('configured_methods_shared_by_independent_topup_no_wallet_self_payment')
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state(walletState='off',cartToCartState='on',gatewayMaxAmountToman={'bank_transfer':99999})
        assert_topup_methods(set())
        state(walletState='off',cartToCartState='on',gatewayMaxAmountToman={'bank_transfer':'100000'})
        assert_topup_methods({'bank_transfer'})
        pid,h,_,_=latest(2001)
        # The random transfer amount is not the cap input.
        state(walletState='off',cartToCartState='on',gatewayMaxAmountToman={'bank_transfer':99999})
        before=sql('SELECT COUNT(*) FROM payment_attempts')
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup',
            stale_state={'gatewayMaxAmountToman':{'bank_transfer':0}})
        assert ['claim',False] in rr['events'] and sql('SELECT COUNT(*) FROM payment_attempts')==before,rr
        state(walletState='off',cartToCartState='on',gatewayMaxAmountToman={'bank_transfer':100000})
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup')
        assert ['claim',True] in rr['events'],rr
        issued=sql(f'SELECT quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}')
        state(walletState='off',cartToCartState='on',gatewayMaxAmountToman={'bank_transfer':1})
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup')
        assert ['claim',True] in rr['events'] and sql(f'SELECT quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}')==issued,rr
        cases.append('topup_manual_cap_uses_invoice_amount_and_preserves_admitted_receipt')
        alternative={'walletState':'off','cartToCartState':'on',
                     'gatewayAudience':{'bank_transfer':'off'},
                     'gatewayAmountMode':{'bank_transfer':'fallback'},
                     'gatewayMaxAmountToman':{'bank_transfer':100000}}
        state(**alternative)
        assert_topup_methods({'bank_transfer'})
        pid,h,_,_=latest(2001)
        state(**{**alternative,'gatewayMaxAmountToman':{'bank_transfer':99999}})
        before=sql('SELECT COUNT(*) FROM payment_attempts')
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup',stale_state=alternative)
        assert ['claim',False] in rr['events'] and sql('SELECT COUNT(*) FROM payment_attempts')==before,rr
        state(**alternative)
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup')
        assert ['claim',True] in rr['events'],rr
        issued=sql(f'SELECT quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}')
        state(**{**alternative,'gatewayMaxAmountToman':{'bank_transfer':1}})
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup')
        assert ['claim',True] in rr['events'] and sql(f'SELECT quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}')==issued,rr
        assert_topup_methods(set())
        cases.append('fallback_actual_topup_manual_admission_and_original_receipt')
        # A malformed list must hide bank transfer and deny definitive
        # admission even when a valid keyboard/request snapshot offers it.
        # Assert no new financial commitment, including at the OR boundary.
        for mode in ('cap','fallback'):
            for limit in (99999,100000,100001):
                valid={**alternative,'gatewayAudience':{'bank_transfer':'all'},
                       'gatewayAmountMode':{'bank_transfer':mode},
                       'gatewayMaxAmountToman':{'bank_transfer':limit}}
                # Produce a fresh original draft with a genuinely offered method.
                state(**{**valid,'gatewayMaxAmountToman':{'bank_transfer':100001}})
                assert_topup_methods({'bank_transfer'})
                pid,h,_,_=latest(2001)
                corrupt={**valid,'gatewayAudience':['off'],
                         'gatewayRuleExemptUsers':{'bank_transfer':[2001]}}
                state(**corrupt)
                def financial_snapshot():
                    return tuple(sql(q) for q in (
                        'SELECT COUNT(*) FROM payment_attempts',
                        'SELECT COUNT(*) FROM service_operations',
                        'SELECT COUNT(*) FROM wallet_entries',
                        'SELECT wallet FROM users WHERE userid=2001',
                        f'SELECT state,checkout_operation_id IS NULL FROM pays WHERE id={pid}'))
                before=financial_snapshot()
                rr=run('manual_claim',pay=int(pid),method='bank_transfer',mode='topup',
                       stale_state=valid)
                assert ['claim',False] in rr['events'] and financial_snapshot()==before,rr
                assert sql(f'SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}')=='1'
                assert_topup_methods(set(),stale_state=valid)
        cases.append('malformed_active_legacy_map_actual_topup_display_and_admission_no_commitment')
        state(walletState='off',zarinpal='on',nextpay='on',nowPaymentOther='on',nowPaymentWallet='on')
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        assert_topup_methods(set(),stale_keys={'zarinpal':'stale','nextpay':'stale','nowpayment':'stale','manualUsdtRateToman':'1000'})
        state(walletState='off',nowPaymentOther='on',nowPaymentWallet='on')
        sql("UPDATE setting SET value='"+json.dumps(base_keys|methods[-1][2])+"' WHERE type='PAYMENT_KEYS'")
        assert_topup_methods(set(),ipn_secret='')
        assert_topup_methods(set(),settlement_policy={'outcome_currency':'usdttrc20','minimum_outcome_per_usd':'0'})
        assert_topup_methods({'nowpayments'},settlement_policy={'outcome_currency':'usdttrc20','minimum_outcome_per_usd':'0.8'})
        sql("UPDATE setting SET value='"+json.dumps(base_keys|{'nowpayment':'fixture-merchant','manualUsdtRateToman':'1000000000'})+"' WHERE type='PAYMENT_KEYS'")
        assert_topup_methods(set())
        for index,denied,allowed in [(4,'manual_trx','manual_usdt'),(3,'manual_usdt','manual_trx')]:
            sql("UPDATE setting SET value='"+json.dumps(base_keys|methods[index][2])+"' WHERE type='PAYMENT_KEYS'")
            state(walletState='off',manualUsdtState='on',gatewayAudience={denied:'off',allowed:'all'})
            assert_topup_methods(set())
        cases.append('topup_invalid_config_audience_and_quote_unavailable')

        # Explicit null, malformed nested types, invalid asset/rate and zero
        # rate must all behave exactly like the existing hosted quote validator.
        # No partial code consumption or financial state change on rejection.
        state(walletState='off',nowPaymentOther='on')
        sql("UPDATE setting SET value='"+json.dumps(base_keys|methods[-1][2])+"' WHERE type='PAYMENT_KEYS'")
        policies=[None,{}, {'outcome_currency':['usdttrc20'],'minimum_outcome_per_usd':'0.8'},
            {'outcome_currency':'usdttrc20','minimum_outcome_per_usd':['0.8']},
            {'outcome_currency':'!','minimum_outcome_per_usd':'0.8'},
            {'outcome_currency':'usdttrc20','minimum_outcome_per_usd':'0'}]
        for i,policy in enumerate(policies):
            r=run('standard',callback='selectPlan7_1_none',settlement_policy=policy)
            r=reject_partial(2001,r,'npinvalid'+str(i),settlement_policy=policy)
            if i==0:
                redeem(2001,r,'npinvalidfull','standard','selectCategory1_2_none',0,zero=True,settlement_policy=policy)
        for i,config in enumerate([{}, {'settlement_policy':{'outcome_currency':'USDTTRC20','minimum_outcome_per_usd':'0.8'}}]):
            r=run('standard',callback='selectPlan7_1_none',**config)
            pid,h,_,_=latest(2001)
            assert any('?nowpayment&hash_id='+h in b.get('url','') for b in buttons(r)),r
            code='npvalid'+str(i)
            sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{code}','percent',20,0,2,-1)")
            run('discount',callback='dsc_'+h)
            rr=run('discount',text=code,**config)
            h=latest(2001)[1]
            assert latest(2001)[2]=='80' and any('?nowpayment&hash_id='+h in b.get('url','') for b in buttons(rr)),rr
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
        # Valid initial configuration may become invalid before redemption.
        # Re-evaluate the residual quote at consumption, not only at preview.
        r=run('standard',callback='selectPlan7_1_none')
        pid,h,_,_=latest(2001)
        run('discount',callback='dsc_'+h)
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('npchanged','percent',20,0,2,-1)")
        before=sql(f"SELECT price,checkout_draft_context FROM pays WHERE id={pid}")
        rr=run('discount',text='npchanged',settlement_policy=None)
        no_money_card(rr,pid)
        assert sql(f"SELECT price,checkout_draft_context FROM pays WHERE id={pid}")==before
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='npchanged'")=='2'
        cases.append('nowpayments_local_policy_quote_validation_atomic_discount_and_zero')
        # Compare all method rows against established callback order and
        # exact mode-specific labels, including positive volume price.
        # Current crypto submenus and real issuance must ignore stale
        # request snapshots. An original receipt must keep its destination.
        state(walletState='off',manualUsdtState='on',cartToCartState='on')
        crypto_keys=base_keys|{'manualUsdtWalletBEP20':'0x'+'a'*40,
            'manualUsdtWalletERC20':'0x'+'b'*40,'manualUsdtRateToman':'1000',
            'manualTrxWallet':'T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb','manualTrxRateToman':'1000'}
        sql("UPDATE setting SET value='"+json.dumps(crypto_keys)+"' WHERE type='PAYMENT_KEYS'")
        r=run('standard',callback='selectPlan7_1_none');pid,h,_,_=latest(2001)
        state(walletState='off',manualUsdtState='on',gatewayAudience={'manual_trx':'off'})
        mid=int(sql(f'SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL ORDER BY id DESC LIMIT 1'))
        rr=run('manual_checkout',callback='mcm_'+h,message_id=mid,stale_state={'manualUsdtState':'off'},stale_keys={'manualUsdtWalletBEP20':'invalid','manualUsdtWalletERC20':'invalid'})
        assert callbacks(rr)==['mc_b_'+h,'mc_e_'+h,'dc_'+h],rr
        before=sql("SELECT COUNT(*) FROM payment_attempts")
        rr=run('manual_claim',pay=int(pid),method='manual_trx',network='TRON')
        assert ['claim',False] in rr['events'] and sql("SELECT COUNT(*) FROM payment_attempts")==before,rr
        rr=run('manual_claim',pay=int(pid),method='manual_usdt',network='BEP20',
            stale_keys={'manualUsdtWalletBEP20':'0x'+'c'*40,'manualUsdtRateToman':'10000'})
        assert ['claim',True] in rr['events'],rr
        issued=sql(f"SELECT checkout_url,quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}").split('\t')
        assert json.loads(issued[0])['wallet']=='0x'+'a'*40 and float(issued[1])==0.1 and len(issued[2])==64,issued
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state(walletState='off',manualUsdtState='off')
        rr=run('manual_checkout',callback='mcm_'+h,message_id=mid)
        assert 'rs_'+h in callbacks(rr) and not any(cb.startswith('mc_') for cb in callbacks(rr)),rr
        assert sql(f"SELECT purpose FROM payment_message_refs WHERE pay_row_id={pid} AND message_id={mid}")=='invoice'
        assert not any(e[0]=='send' for e in rr['events']),rr
        rr=run('manual_checkout',callback='mc_e_'+h,message_id=mid)
        assert not any(e[0] in ('send','edit','delete') for e in rr['events']),rr
        rr=run('manual_claim',pay=int(pid),method='manual_usdt',network='BEP20')
        assert ['claim',True] in rr['events'],rr
        assert sql(f"SELECT checkout_url,quote_amount,wallet_invoice_sha256 FROM payment_attempts WHERE pay_row_id={pid}").split('\t')==issued
        # Newly configured method can disappear between menu and claim.
        state(walletState='off',cartToCartState='on')
        r=run('standard',callback='selectPlan7_1_none');pid,h,_,_=latest(2001)
        sql("UPDATE setting SET value='{}' WHERE type='PAYMENT_KEYS'")
        before=sql("SELECT COUNT(*) FROM payment_attempts")
        rr=run('manual_claim',pay=int(pid),method='bank_transfer',stale_keys=base_keys)
        assert ['claim',False] in rr['events'],rr
        assert sql("SELECT COUNT(*) FROM payment_attempts")==before
        assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={pid}")=='1'
        cases.append('actual_crypto_submenu_and_manual_issuance_current_config_original_receipt')
        # A previously displayed renewal link must use current local
        # credentials; stale request policy cannot open a new merchant.
        state(walletState='off',nextpay='on')
        sql("UPDATE setting SET value='"+json.dumps(base_keys|{'nextpay':'fixture-merchant'})+"' WHERE type='PAYMENT_KEYS'")
        r=run('renew',callback=f'renewAccount{oid}');pid,h,_,_=latest(2001)
        assert any('?nextpay&hash_id='+h in b.get('url','') for b in buttons(r)),r
        assert not any(cb.startswith('renewPay_') for cb in callbacks(r)),r
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        rr=run('renew',callback=f'renewAccount{oid}',stale_keys={'nextpay':'stale'})
        assert not any('?nextpay&hash_id=' in b.get('url','') for b in buttons(rr)),rr
        pid,h,_,_=latest(2001)
        cases.append('actual_renewal_hosted_navigation_current_method_configuration')
        # Actual current-schema checkout draft, without any issuance/claim.
        sql(f"UPDATE pays SET draft_expires_at=UNIX_TIMESTAMP()-1 WHERE id={pid}")
        before=sql(f"SELECT state,COALESCE(checkout_operation_id,0),COALESCE(payid,'') FROM pays WHERE id={pid}")
        mid=int(sql(f'SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND retired_reason IS NULL ORDER BY id DESC LIMIT 1'))
        r=run('payment_status',callback='ps_'+h,message_id=mid)
        edits=[e for e in r['events'] if e[0]=='edit']
        assert len(edits)==1 and catalog_message('payment.payment_lifecycle.draft_closed').strip() in edits[0][1],r
        assert callbacks(r)==['mainMenu'],r
        assert sql(f"SELECT state,COALESCE(checkout_operation_id,0),COALESCE(payid,'') FROM pays WHERE id={pid}")==before
        r=run('payment_status',actor=2002,callback='ps_'+h)
        assert not any(e[0]=='edit' for e in r['events']),r
        # A contradictory original provider locator must retain recovery.
        sql(f"UPDATE pays SET payid='fixture-unknown-provider' WHERE id={pid}")
        r=run('payment_status',callback='ps_'+h,message_id=mid)
        assert 'ps_'+h in callbacks(r),r
        assert not any(catalog_message('payment.payment_lifecycle.draft_closed').strip() in e[1] for e in r['events'] if e[0]=='edit'),r
        cases.append('expired_unadmitted_current_draft_only_home_and_uncertain_retains_recovery')
        # Same numeric identity in two distinct namespaces must not cross-mutate.
        sql("INSERT INTO orders_list(id,userid,token,transid,fileid,server_id,remark,expire_date,link,amount,status,date,agent_bought) VALUES(2001,2002,'fixture','fixture',7,2,'collision-fixture',2000000000,'fixture',100,1,'fixture',0)")
        role=sql("SELECT is_agent FROM users WHERE userid=2001")
        for actor,cb in ((2001,'toggleOrderAgent_2001_1'),(2004,'toggleOrderAgent_2001_1'),(9001,'toggleAgent_2001')):
            run('order_agent',actor=actor,callback=cb)
            assert sql("SELECT agent_bought FROM orders_list WHERE id=2001")=='0'
        for _ in range(2):
            r=run('order_agent',actor=9001,callback='toggleOrderAgent_2001_1')
            assert ['order_flag',2001,1] in r['events'],r
        assert sql("SELECT agent_bought FROM orders_list WHERE id=2001")=='1'
        assert sql("SELECT is_agent FROM users WHERE userid=2001")==role
        cases.append('order_agent_callback_namespace_and_idempotent_desired_state')
        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state(cartToCartState='on')
        sql("INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use,used_by) VALUES ('legacy-issued','percent',20,0,2,1,'[2001]')")
        run('standard',callback='selectPlan7_1_none')
        pid,h,_,_=latest(2001);pid=int(pid)
        assert run('legacy_discount_receipt_fixture',pay=pid)['events'][0]==['legacy_issue','issued']
        assert sql(f"SELECT JSON_TYPE(JSON_EXTRACT(checkout_draft_context,'$.discount_applied')) FROM pays WHERE id={pid}")=='BOOLEAN'
        assert issue(pid,2001,h)==['issue','issued']
        assert run('discount_evidence_fixture',pay=pid)['events'][0]==['admit',True]
        r=run('settle_fixture',pay=pid)['events'][0][1]
        assert r['funding']=='funded',r
        assert run('settle_fixture',pay=pid)['events'][0][1]['credit']['replayed']
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE service_operation_id={r['operation']}")=='0'
        assert sql("SELECT CONCAT(expire_count,':',used_by) FROM discounts WHERE hash_id='legacy-issued'")=='2:[2001]'
        cases.append('discount_legacy_issued_receipt_without_facts_no_duplicate_accounting')



        sql("UPDATE setting SET value='"+json.dumps(base_keys)+"' WHERE type='PAYMENT_KEYS'")
        state()








        # The old writer's completed payment-bound CREATE is still an
        # active commercial subscription, not an executable old payment.
        state(renewAutoState='on')
        recorded=run('seed_order',recorded=True)['events'][0][1]
        effect,original_pay=map(int,sql(f"SELECT id,pay_row_id FROM service_effects WHERE order_id={recorded}").split('\t'))
        def eligible():
            return run('recorded_eligibility',order=recorded)['events'][0]
        yes=['eligibility',True,True,True,[True,True,True,True]]
        no=['eligibility',False,False,False,[False,False,False,False]]
        for terminal in ('approved','paid','auto_cart_approved','paid_with_wallet'):
            sql(f"UPDATE pays SET state='{terminal}' WHERE id={original_pay}")
            assert eligible()==yes,terminal
        buttons=callbacks(run('recorded_detail',order=recorded))
        assert all(f'{prefix}{recorded}' in buttons for prefix in
            ('renewAccountAsk','toggleAutoRenew','increaseADay','increaseAVolume','changePlan_')),buttons
        assert not callbacks(run('recorded_detail',order=recorded,actor=2002))
        # An original bulk line with zero allocated amount and a changed
        # current plan/agent mode remains a valid commercial origin.
        sql(f"UPDATE pays SET agent_count=3,price=1,volume=5,day=30 WHERE id={original_pay}; UPDATE service_effects SET ordinal=3 WHERE id={effect}; UPDATE orders_list SET fileid=8,amount=0,agent_bought=1 WHERE id={recorded}")
        assert eligible()==yes
        for table,ident,field,bad,good in (
            ('pays',original_pay,'state',"'pending'","'paid_with_wallet'"),
            ('pays',original_pay,'state',"'declined'","'paid_with_wallet'"),
            ('pays',original_pay,'user_id','2002','2001'),
            ('pays',original_pay,'type',"'INCREASE_WALLET'","'BUY_SUB'"),
            ('pays',original_pay,'plan_id','8','7'),
            ('pays',original_pay,'server_id','4','2'),
            ('pays',original_pay,'agent_count','2','3'),
            ('service_effects',effect,'source_ref',"'unexpected'","NULL"),
            ('service_effects',effect,'actor_userid','2001','NULL'),
            ('service_effects',effect,'effect_kind',"'replacement'","'create'"),
            ('service_effects',effect,'state',"'verified'","'local_recorded'"),
            ('service_effects',effect,'provider_operation_marker',"'achbot:v1:"+'e'*32+"'","'achbot:v1:"+'d'*32+"'"),
            ('service_effects',effect,'pay_row_id','NULL',str(original_pay)),
        ):
            sql(f"UPDATE {table} SET {field}={bad} WHERE id={ident}")
            assert eligible()==no,(table,field,bad,eligible())
            before=sql("SELECT COUNT(*) FROM pays")
            assert not callbacks(run('renew',callback=f'renewAccountAsk{recorded}'))
            assert sql("SELECT COUNT(*) FROM pays")==before
            sql(f"UPDATE {table} SET {field}={good} WHERE id={ident}")
            assert eligible()==yes,(table,field)
        # Trial origin cannot be reclassified from a nonzero amount.
        sql(f"UPDATE service_effects SET source_kind='free_trial',source_ref='fixture-trial-old',actor_userid=2001,pay_row_id=NULL WHERE id={effect}")
        assert eligible()==no
        sql(f"UPDATE service_effects SET source_kind=NULL,source_ref=NULL,actor_userid=NULL,pay_row_id={original_pay} WHERE id={effect}")
        assert eligible()==yes
        state(renewAutoState='on',sellState='off')
        assert eligible()==['eligibility',True,True,True,[False,False,False,True]]
        state(renewAutoState='on')
        assert not callbacks(run('renew',actor=2002,callback=f'renewAccountAsk{recorded}'))
        assert f'confirmChangePlan_{recorded}_7' in callbacks(run('extensions',callback=f'changePlan_{recorded}'))
        cases.append('recorded_paid_create_exact_origin_all_terminal_states_and_negative_controls')
        # Existing unlimited volume is supported by the common renewal
        # engine. Manual/auto/consent must not disagree about its plan.
        sql("UPDATE server_plans SET volume=0,days=30,price=125,active=0 WHERE id=8")
        assert eligible()==yes
        buttons=callbacks(run('recorded_detail',order=recorded,quota=0))
        assert f'renewAccountAsk{recorded}' in buttons and f'toggleAutoRenew{recorded}' in buttons
        assert f'increaseADay{recorded}' in buttons and f'increaseAVolume{recorded}' not in buttons,buttons
        # Real renewal confirmation, draft, wallet admission, and replay.
        before=sql(f"SELECT * FROM pays WHERE id={original_pay}")
        original_effect=sql(f"SELECT * FROM service_effects WHERE id={effect}")
        assert f'renewAccount{recorded}' in callbacks(run('renew',callback=f'renewAccountAsk{recorded}'))
        r=run('renew',callback=f'renewAccount{recorded}')
        pid,h,price,_=latest(2001)
        assert price=='125' and 'pw_'+h in callbacks(r),r
        assert sql(f"SELECT JSON_VALUE(checkout_draft_context,'$.volume') FROM pays WHERE id={pid}")=='0'
        balance=int(sql("SELECT wallet FROM users WHERE userid=2001"))
        funded=run('wallet',hash=h)['events'][0][1]
        assert funded['status']=='funded',funded
        op=funded['operation']
        assert sql(f"SELECT kind,subject_order_id,JSON_VALUE(quote_payload,'$.request.volume') FROM service_operations WHERE id={op}")==f'RENEW\t{recorded}\t0'
        assert int(sql("SELECT wallet FROM users WHERE userid=2001"))==balance-125
        assert run('wallet',hash=h)['events'][0][1]['status']=='already_funded'
        assert int(sql("SELECT wallet FROM users WHERE userid=2001"))==balance-125
        assert sql(f"SELECT * FROM pays WHERE id={original_pay}")==before
        assert sql(f"SELECT * FROM service_effects WHERE id={effect}")==original_effect
        cases.append('recorded_paid_create_actual_detail_unlimited_renewal_and_single_wallet_funding')

    result={'status':'PASS','complete':True,'cases':len(cases),'scenarios':cases,'external_requests':0,'production_mutations':0}
    if args.report:args.report.write_text(json.dumps(result))
    print(json.dumps(result))
if __name__=='__main__':main()
