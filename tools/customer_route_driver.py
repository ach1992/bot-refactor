"""Shared source-real customer-route fixture, independent of scenario suites."""
from pathlib import Path
import database_fixture as owned
from source_fixture import write_extracted_driver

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

if (isset($spec['callback_markup']) && isset($update->callback_query))
    $update->callback_query->message->reply_markup=json_decode($spec['callback_markup'],false,512,JSON_THROW_ON_ERROR);
if (isset($spec['source_bot_id']) && isset($update->callback_query))
    $update->callback_query->message->from->id=(int)$spec['source_bot_id'];
if (!empty($spec['unproven_button']) && isset($update->callback_query)) unset($update->callback_query->message->reply_markup);
if (($spec['op']??'')==='broadcast' && isset($update->message)) {
    foreach (($spec['broadcast_message']??[]) as $k=>$v) $update->message->$k=json_decode(json_encode($v));
}
if (isset($spec['photo']) && isset($update->message)) $update->message->photo=[(object)['file_id'=>$spec['photo']]];
if (isset($spec['contact']) && isset($update->message)) $update->message->contact=(object)$spec['contact'];
// Exercise the same scoped pre-route refresh as authenticated bootstrap.
require_once $root.'/src/Telegram/Conversation.php';
$userInfo=\AchBot\Telegram\Conversation\guardBroadcastProjection($connection,$from_id,$userInfo,$update);
$fixtureStaleProjection=$userInfo===null;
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
/** Simulate a changed committed temp snapshot at the transport boundary.
 * This is confined to the disposable phone-admin recording fixture; the
 * real editor's exact CAS must not adopt/retire a message after this drift. */
function fixturePhoneProjectionCAS(string $action,int $ordinal): void {
    $spec=$GLOBALS['spec'];
    if (($spec['op']??null)!=='method_policy_admin' ||
        ($spec['fixture_phone_cas_drift']??null)!==[$action,$ordinal]) return;
    $q=achbotProviderStatement($GLOBALS['connection'],"UPDATE users SET temp=JSON_SET(temp,'$.fixture_cas_drift',1)
        WHERE userid=? AND step='paymentPolicyEdit'",'i',[$GLOBALS['from_id']]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1) throw new RuntimeException('fixture_phone_projection_drift');
}
function sendMessage($text,$keys=null,$mode=null,$uid=null,$replyTo=null){
    if (($GLOBALS['spec']['op']??'')==='broadcast') $GLOBALS['events'][]=['reply_to',$replyTo];
    $GLOBALS['events'][]=['send',$text,$keys,$mode];
    $ordinal=($GLOBALS['fixture_send_ordinal']??0);
    $GLOBALS['fixture_send_ordinal']=$ordinal+1;
    fixturePhoneProjectionCAS('send',$ordinal);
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
    fixturePhoneProjectionCAS('edit',$ordinal);
    if (array_key_exists($ordinal,$GLOBALS['spec']['edit_results']??[]))
        return json_decode(json_encode($GLOBALS['spec']['edit_results'][$ordinal]));
    if (array_key_exists('edit_result',$GLOBALS['spec'])) return json_decode(json_encode($GLOBALS['spec']['edit_result']));
    return (object)['ok'=>true,'result'=>(object)['message_id'=>(int)$id,'chat'=>(object)['id'=>(int)$GLOBALS['from_id']]]];}
function forwardmessage($to,$from,$id){return bot('forwardMessage',['chat_id'=>$to,'from_chat_id'=>$from,'message_id'=>$id]);}
function bot($method,$data=[]){
    if (($GLOBALS['spec']['op']??'')==='broadcast' && in_array($method,['sendMessage','sendPhoto','sendDocument','sendAudio','sendVideo','sendVoice','forwardMessage','copyMessage'],true)) {
        $GLOBALS['events'][]=['transport',$method,$data];
        if (array_key_exists('content_result',$GLOBALS['spec'])) return json_decode(json_encode($GLOBALS['spec']['content_result']));
        return (object)['ok'=>true,'result'=>(object)['message_id'=>501,'chat'=>(object)['id'=>(int)$data['chat_id']]]];
    }
    if ($method==='getChat' && in_array($GLOBALS['spec']['op'],['recorded_detail','extensions'],true))
        return (object)['ok'=>true,'result'=>(object)['id'=>(int)$data['chat_id'],'first_name'=>'Fixture owner']];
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
    $source=file_get_contents($GLOBALS['root'].'/botRuntime.php');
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
if ($fixtureStaleProjection) return;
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
case 'user_access':
    eval(fixtureSection('// Channel-exemption settings are admin-only', 'if (achbotHandleChannelExemption('));
    break;
case 'exemption':
    eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php','achbotHandleChannelExemption')));
    achbotHandleChannelExemption($data,$text,$userInfo);
    break;
case 'broadcast':
    foreach (['groupFa','stateFa'] as $name)
        eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
    if ((require $root.'/src/Broadcast/Routes.php') === null) return;
    require $root.'/src/Finance/Routes/PromotionAdministration.php';break;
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
    if (str_starts_with($data,'wizwizplanacclist')) {
        require_once $root.'/settings/jdf.php';
        foreach (['getServerConfigById','buildSubscriptionPresentation'] as $name)
            eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
    }
    foreach (['achbotSupportsPanel','getPlanDetailsKeys'] as $name)
        eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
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
case 'method_policy_admin':
    require_once $root.'/src/Finance/PaymentPolicyAdmin.php';
    foreach (['achbotMutateBotStates','achbotGatewayToggleFields','achbotAdminGatewayChange'] as $name)
        eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
    if (!empty($spec['fixture_locked_policy_save'])) {
        // Exercise the actual current writer, including raw document
        // validation under its setting/actor locks, not a cached state.
        $events[]=['locked_save',achbotAdminGatewayChange($update,$from_id,$from_id,$message_id,$admin,'policy',$data)];
    } elseif (isset($spec['fixture_settings_update'])) {
        $field=$spec['fixture_settings_update'];
        if (!in_array($field,['fixture_unrelated_edit','cartToCartState'],true))
            throw new LogicException('fixture_setting_field');
        $events[]=['settings_write',achbotMutateBotStates(static function(array $state) use($field): array {
            $state[$field]=$field==='cartToCartState'?'off':'updated';
            return $state;
        })];
    } elseif (!empty($spec['fixture_policy_read'])) {
        $connection->begin_transaction();
        try {
            $current=achbotPayUxCurrentStatesLocked($connection);
            $options=achbotCheckoutPaymentOptionsLocked($connection,2001,'BUY_SUB',100);
            $events[]=['policy_read',achbotCheckoutPolicyDecisionLocked($connection,2001,'BUY_SUB',100,$current,'bank_transfer',time())['status'],
                isset($options['bank_transfer']),isset($options['wallet']),$current['fixture_unrelated_edit']??null];
            try {
                achbotMethodPolicyCurrent(achbotMethodPolicyAdminCurrent($connection),time());
                $events[]=['admin_read',true];
            } catch (InvalidArgumentException $error) {$events[]=['admin_read',false,$error->getMessage()];}
        } finally {$connection->rollback();}
    } elseif (!empty($spec['fixture_direct_policy_save'])) {
        // Exercise the definitive locked Save owner independently of
        // positive source-readback recovery at the outer route.
        $connection->begin_transaction();
        try {
            $locked=\AchBot\Telegram\Conversation\lockEditor($connection,$from_id,$userInfo);
            achbotMethodPolicyAdminSaveLocked($connection,$botState,$data,$locked,$update);
            $events[]=['save_accepted'];
        } catch (DomainException $error) {$events[]=['save_denied',$error->getMessage()];}
        finally {$connection->rollback();}
    } else achbotMethodPolicyAdminRoute($connection,$from_id,$admin,$userInfo,$update,$data);
    break;
case 'phone':
    require $root.'/src/Finance/Routes/PhoneAssurance.php';break;
case 'profile':
    eval(fixtureSection('if($data=="myInfo"){', "if ((\$achbotV8Result = require __DIR__ . '/src/Finance/Routes/WalletTransfer.php')"));break;
case 'agent_info':
    require_once $root.'/settings/jdf.php';
    eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php','getAgentKeys')));
    $events[]=['agent_info',getAgentKeys()];break;
case 'subscription_list':
    require $root.'/src/Subscription/CustomerRoutes.php';break;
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
    $s=achbotProviderStatement($connection,"INSERT INTO orders_list (userid,token,fileid,server_id,remark,uuid,expire_date,link,amount,status,date) VALUES (?,'fixture',?,2,?,'fixture-uuid',?,'fixture',?,1,?)",'iisiis',[$from_id,$plan,$remark,$expire,$price,(string)time()]);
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
    $detail=($spec['admin_view']??false)?
        \AchBot\Subscription\AccountDetails\getUserOrderDetailKeys((int)$o['id'],0,$remote):
        \AchBot\Subscription\AccountDetails\getOrderDetailKeys($from_id,(int)$o['id'],0,$remote);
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
    if (str_starts_with($data,'changePlanBack_')) {
        require_once $root.'/settings/jdf.php';
        foreach (['buildSubscriptionPresentation','buildConfigMessage'] as $name)
            eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
    }
    require $root.'/src/Finance/Routes/Extensions.php';break;
case 'owned_detail_presentation':
    require_once $root.'/src/Subscription/AccountDetails.php';
    $payload=['msg'=>$spec['body'],'keyboard'=>$spec['keys']];
    $events[]=['result',\AchBot\Subscription\AccountDetails\showMessage($payload,$message_id,true)];
    break;
case 'topup':
    require_once $root.'/src/Finance/WalletStart.php';
    $events[]=['topup',startWalletPayment($connection,$botUrl,$from_id,
        100000,(string)$userInfo['step'],(int)$update->update_id,$message_id)];
    break;
case 'historical_checkout':
    require_once $root.'/src/Finance/CheckoutAdmission.php';
    $p=achbotProviderRow($connection,'SELECT * FROM pays WHERE id=?','i',[(int)$spec['pay']]);
    $events[]=['historical_checkout',achbotCheckoutHistoricalContext($p)];break;
case 'historical_checkout_retention':
    require_once $root.'/src/Finance/DraftRetention.php';
    $id=(int)$spec['pay'];$p=achbotProviderRow($connection,'SELECT * FROM pays WHERE id=?','i',[$id]);
    if (!achbotPayUxExpireDraft($connection,$id,(int)$p['draft_expires_at']+1)) throw new RuntimeException('fixture_checkout_expire');
    $cutoff=time()+86400;$preview=achbotDraftRetentionPreview($connection,$id,$cutoff);
    $lease=achbotOriginalDispatchLeaseBegin($connection,$id);
    if ($lease!=='owned') throw new RuntimeException('fixture_checkout_retention_lease');
    try {
        $connection->begin_transaction();
        $actual=achbotDraftRetentionCompactLocked($connection,$id,$cutoff);
        $connection->commit();
    } catch (Throwable $e) {$connection->rollback();throw $e;}
    finally {achbotOriginalDispatchLeaseEnd($connection,$id,$lease);}
    $events[]=['historical_checkout_retention',$preview,$actual,achbotDraftRetentionPreview($connection,$id,$cutoff)];break;
case 'retention_status_fixture':
    require_once $root.'/src/Finance/PaymentMessages.php';
    [$pay,$attempt]=achbotPayUxProjectionSource($connection,(int)$spec['pay']);
    $events[]=['status',achbotPayUxProjection($connection,$pay,$attempt,'status')];break;
case 'retention_fixture':
    require_once $root.'/src/Storage/Maintenance.php';
    $start=achbotStorageBeginPreview($connection,9001,9001,'delivery');
    if ($start['status']!=='previewing') throw new RuntimeException('fixture_retention_preview');
    $token=$start['request']['token'];
    $drain=static function() use ($connection,$token) {
        for ($i=0;$i<1000;$i++) {
            $r=achbotStorageSlice($connection,9001,100);
            if (in_array($r['status'],['ready','done'],true)) return achbotStorageRequest($connection,$token);
            if ($r['status']!=='progress') throw new RuntimeException('fixture_retention_slice_'.$r['status']);
        }
        throw new RuntimeException('fixture_retention_incomplete');
    };
    $preview=$drain();
    $q=achbotStorageControl($connection,9001,9001,$token,(int)$preview['control_version'],'confirm');
    if ($q['status']!=='queued') throw new RuntimeException('fixture_retention_confirm');
    $events[]=['retention',$preview,$drain()];break;
case 'wallet_bonus_recovery_fixture':
    require_once $root.'/src/Finance/WalletPromotions.php';
    require_once $root.'/src/Finance/PaymentCredit.php';
    $events[]=['recovered',achbotWalletTopupRecoverBatch($connection,9001,(int)($spec['limit']??45))];break;
case 'wallet_gift':
    require $root.'/src/Finance/Routes/WalletGift.php';break;
case 'wallet_promotion_policy_fixture':
    // Evaluate the real locked policy at an explicit test clock; no clock
    // change, simulated evaluator or persisted financial mutation.
    require_once $root.'/src/Finance/WalletPromotions.php';
    $connection->begin_transaction();
    try {
        achbotWalletLockOwnerLocked($connection,$from_id);
        $rule=achbotPromotionAdminRule($connection,(int)$spec['rule'],$spec['mode'],true);
        if (!$rule) throw new RuntimeException('fixture_promotion_missing');
        $fact=achbotWalletPromotionEvaluateLocked($connection,$rule,$from_id,
            $spec['mode']==='gift'?0:100000,(int)$spec['clock']);
        $events[]=['eligible',$fact!==null];
        if (!empty($spec['evidence'])) {
            $revisions=[];
            foreach ($spec['evidence'] as $id) {
                $source=achbotProviderRow($connection,'SELECT * FROM customer_segments WHERE id=?','i',[$id]);
                $revisions[]=['id'=>$id,'revision'=>achbotSegmentSnapshot($source,(int)$spec['clock'])['revision']];
            }
            $events[]=['fact',$fact,$revisions];
        }
    } finally {$connection->rollback();}
    break;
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
            $spec['method']??'bank_transfer',$spec['network']??null,$spec['mode']??'standard',$spec['hash'])['status']];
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
    require_once $root.'/tools/admitted_receipt_fixture.php';
    $events[]=['legacy_issue',fixtureManualReceiptIssue($connection,$id,$from_id,'bank_transfer',$op)['status']];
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
case 'phone_hosted_denied':
    require_once $root.'/src/Finance/HostedReceipt.php';
    try {
        achbotHostedReceiptIssue($connection,(int)$spec['pay'],$from_id,$spec['method'],$botUrl,
            'Synthetic guarded checkout',$nowpaymentsIpnSecret,$spec['hash']);
        throw new RuntimeException('phone_hosted_guard_not_enforced');
    } catch (DomainException $e) {$events[]=['denied',$e->getMessage()];}
    break;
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
    $method=$spec['hosted_method']??'zarinpal';
    if (!in_array($method,['zarinpal','nowpayments','nextpay'],true))
        throw new RuntimeException('fixture_browser_method');
    if ($method!=='zarinpal') {
        // PHP removes disabled functions from its symbol table. Reuse the
        // real cURL option constants, but record the wire locally instead
        // of configuring/executing any network transport.
        foreach (['curl_setopt_array','curl_exec','curl_errno','curl_getinfo'] as $fn)
            if (function_exists($fn)) throw new RuntimeException('fixture_real_curl_must_not_execute');
        function curl_setopt_array($handle,$options) {
            $GLOBALS['fixture_hosted_options']=$options;
            return true;
        }
        function curl_exec($handle) {
            $spec=$GLOBALS['spec'];$db=$GLOBALS['connection'];
            if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS tx')['tx']!==0)
                throw new RuntimeException('fixture_browser_merchant_in_transaction');
            $options=$GLOBALS['fixture_hosted_options'];$method=$spec['hosted_method'];
            if (($options[CURLOPT_POST]??null)!==true || ($options[CURLOPT_FOLLOWLOCATION]??null)!==false)
                throw new RuntimeException('fixture_browser_request_options');
            $ref='fixture-browser-'.$spec['pay'];
            if ($method==='nextpay') {
                if ($options[CURLOPT_URL]!=='https://nextpay.org/nx/gateway/token')
                    throw new RuntimeException('fixture_browser_merchant_endpoint');
                parse_str($options[CURLOPT_POSTFIELDS],$request);
                $GLOBALS['events'][]=['merchant','nextpay',(int)$request['amount'],(int)$request['order_id'],
                    $request['currency'],$request['callback_uri']];
                return json_encode(['code'=>-1,'trans_id'=>$ref],JSON_THROW_ON_ERROR);
            }
            if ($method!=='nowpayments' || $options[CURLOPT_URL]!=='https://api.nowpayments.io/v1/invoice')
                throw new RuntimeException('fixture_browser_merchant_endpoint');
            $request=json_decode($options[CURLOPT_POSTFIELDS],true,32,JSON_THROW_ON_ERROR);
            $GLOBALS['events'][]=['merchant','nowpayments',$request['price_amount'],$request['price_currency'],
                $request['order_id'],$request['success_url']];
            return json_encode(['id'=>$ref,'invoice_url'=>'https://nowpayments.io/payment/?iid='.$ref],JSON_THROW_ON_ERROR);
        }
        function curl_errno($handle) {return 0;}
        function curl_getinfo($handle,$option) {
            if ($option!==CURLINFO_HTTP_CODE) throw new RuntimeException('fixture_browser_curl_info');
            return 200;
        }
    }
    $_GET=[($method==='nowpayments'?'nowpayment':$method)=>'','hash_id'=>$spec['hash']];
    ob_start();
    require $root.'/pay/checkout.php';break;
case 'selector_recover':
    require_once $root.'/src/Purchase/CheckoutPresentation.php';
    $events[]=['recover',achbotRenderNewCheckoutDraft($connection,(int)$spec['pay'],$from_id,$botState,$botUrl)];
    break;
case 'wallet':
    try {$events[]=['wallet',achbotCheckoutWallet($connection,$spec['hash'],$from_id, $botState)];}
    catch (DomainException $e) {if (empty($spec['expect_denied'])) throw $e; $events[]=['denied',$e->getMessage()];}
    catch (mysqli_sql_exception|AchbotProviderStorageException $e) {
        // MariaDB snapshot isolation may refuse a locking CURRENT read of
        // a concurrently modified row (ER_CHECKREAD). Only that precise
        // refusal is accepted in the synchronized test, followed by a
        // fresh transaction that must observe the revoked policy.
        $errno=$e instanceof AchbotProviderStorageException?$e->sqlErrno:(int)$e->getCode();
        if (empty($spec['expect_conflict']) || $errno!==1020) throw $e;
        $events[]=['snapshot_conflict',$errno];
    }
    break;
case 'shortcut':
    // Actual current ban and membership/registration/home source.
    eval(fixtureSection("if ((\$userInfo['step'] ?? null) ===", '$checkSpam = checkSpam();'));
    eval(fixtureSection('// "عضو شدم" is a navigation continuation', "if ((require __DIR__.'/src/Finance/Routes/ManualCheckout.php')"));
    break;
default:throw new RuntimeException('unknown fixture route');
}
'''

def write_route_driver(path, source=DRIVER):
    return write_extracted_driver(path, source, ROOT, {
        'config.php': ['setUser', 'getMainKeys', 'getMainMenuButtonsKeys',
                       'getCategoriesKeys', 'RandomString', 'achbotHandleChannelExemption',
                       'getAgentKeys', 'getServerConfigById',
                       'buildSubscriptionPresentation', 'buildConfigMessage',
                       'getOrderDetailKeys', 'getUserOrderDetailKeys', 'getPlanDetailsKeys', 'achbotSupportsPanel',
                       'achbotMutateBotStates', 'achbotGatewayToggleFields', 'achbotAdminGatewayChange', 'groupFa', 'stateFa'],
        'bot.php': ['achbotWebhookIngressAuthenticated'],
    })
