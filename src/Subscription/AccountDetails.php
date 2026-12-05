<?php
/** Shared native order details and guarded customer/administrator actions. */
namespace AchBot\Subscription\AccountDetails;
require_once __DIR__ . '/../../messages/loader.php'; // ACHBOT_TEXT_CATALOG
require_once __DIR__.'/../Purchase/OrderWrites.php';
require_once __DIR__.'/../Panel/ProviderStorage.php';
require_once __DIR__.'/Presentation.php';
require_once __DIR__.'/../Telegram/Response.php';


if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}

/** Execute the shared order read without changing raw ID binding. */
function readOrderStatement($connection, $id, $userId = null) {
    if ($userId === null) {
        $stmt = $connection->prepare("SELECT * FROM `orders_list` WHERE `id`=?");
        $stmt->bind_param("i", $id);
    } else {
        $stmt = $connection->prepare("SELECT * FROM `orders_list` WHERE `userid`=? AND `id`=?");
        $stmt->bind_param("ii", $userId, $id);
    }

    $stmt->execute();
    return $stmt;
}

function findOrder($id, $userId = null) {
    global $connection;
    $stmt = readOrderStatement($connection, $id, $userId);
    $res = $stmt->get_result();
    $stmt->close();

    return $res->num_rows ? $res->fetch_assoc() : null;
}

/** Direct route reads retain fetch-before-close and SQL failure behavior. */
function readOrderRow($connection, $id) {
    $stmt = readOrderStatement($connection, $id);
    $order = $stmt->get_result()->fetch_assoc();
    $stmt->close();
    return $order;
}

function getPlanFullName($fid, $fallbackId) {
    global $connection;

    $stmt = $connection->prepare("SELECT * FROM server_plans WHERE id=?");
    $stmt->bind_param("i", $fid);
    $stmt->execute();
    $plan = $stmt->get_result()->fetch_assoc();
    $stmt->close();

    if (!$plan) return (string)$fallbackId;

    $stmt = $connection->prepare("SELECT title FROM server_categories WHERE id=?");
    $stmt->bind_param("i", $plan['catid']);
    $stmt->execute();
    $cat = $stmt->get_result()->fetch_assoc();
    $stmt->close();

    return ($cat ? $cat['title'] . " " : "") . $plan['title'];
}


function getServerConfigById($server_id, $db = null) {
    global $connection;

    $stmt = ($db ?? $connection)->prepare("SELECT * FROM server_config WHERE id=?");
    $stmt->bind_param("i", $server_id);
    $stmt->execute();
    $config = $stmt->get_result()->fetch_assoc();
    $stmt->close();

    return $config;
}


function getOrderTrafficInfo($serverType, $server_id, $remark, ?object $provenRemote=null) {
    require_once __DIR__.'/../Panel/ServiceLifecycle.php';
    $result = [
        'found'=>false,'enable'=>false,
        'leftgb'=>\achbotMessage('subscription.account_details.get_order_traffic_info.text.f07ac0638d'),
        'netType'=>null,'security'=>null,'uncertain'=>true,'status'=>null,
        'expire'=>null,'actionable'=>false,
    ];
    if (!achbotSupportsProviderType($serverType)) return $result;
    $observed=$provenRemote===null?achbotServiceObserve((int)$server_id,(string)$remark):
        achbotServiceObservation($provenRemote,(string)$remark);
    if (!$observed['verified']) return $result;
    $result['found']=true;$result['uncertain']=false;
    $result['enable']=$observed['enabled'];$result['status']=$observed['status'];
    $result['expire']=$observed['expire'];
    $result['actionable']=in_array($observed['status'],['active','disabled','expired','limited'],true);
    $result['leftgb']=$observed['remaining']===null?
        \achbotMessage('subscription.account_deletion.no_dont_delete.text.5e6ee5eaa1'):
        \achbotMessage('subscription.account_details.remaining_traffic',[
            'remaining_gib'=>round($observed['remaining']/1073741824,2)]);
    return $result;
}


function getOrderStatusText(array $traffic,string $serverType): string {
    if (($traffic['uncertain']??true)===true || ($traffic['found']??false)!==true)
        return \achbotMessage('subscription.account_details.get_order_status_text.label.ff02acf7a2');
    return match($traffic['status']??null) {
        'active'=>\achbotMessage('legacy_buttons.active'),
        'disabled'=>\achbotMessage('legacy_buttons.deactive'),
        'expired'=>\achbotMessage('subscription.account_details.get_order_status_text.text.63ef396546'),
        'limited'=>\achbotMessage('subscription.account_details.get_order_status_text.text.e9216d0d0c'),
        'on_hold'=>\achbotMessage('subscription.account_details.status_on_hold'),
        default=>\achbotMessage('subscription.account_details.get_order_status_text.label.ff02acf7a2')
    };
}

/** Resolve the current actor from persisted roles before disclosing account secrets. */
function currentOrderDetailActor(): ?array {
    global $connection, $from_id;
    $actor=(int)($from_id??0);
    if (!($connection instanceof \mysqli) || $actor<=0) return null;
    try {
        $stmt=$connection->prepare('SELECT id,userid,isAdmin,step FROM users WHERE userid=? LIMIT 2');
        $stmt->bind_param('i',$actor);$stmt->execute();
        $rows=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
        if (count($rows)!==1 || (string)$rows[0]['step']==='banned') return null;
        return $rows[0];
    } catch (\Throwable $error) {return null;}
}
function canReadAdminOrderDetails(): bool {
    global $admin;
    $actor=currentOrderDetailActor();
    return $actor!==null && ((int)$actor['userid']===(int)($admin??0) || (int)$actor['isAdmin']===1);
}

/** Missing/malformed origin evidence is not a free-trial inference. */
function orderPlanActions(\mysqli $db,array $order): array {
    try {
        $mayChoose=(int)($order['status']??0)===1 &&
            achbotServerCommerceAvailable($db,(int)$order['server_id'],false) &&
            achbotOrderMayUsePaidPlan($db,$order);
        $paid=$mayChoose?achbotValidPlanForOrder($db,$order,(int)$order['fileid'],false,false,true,true):null;
        return ['certain'=>true,'choose'=>$mayChoose,'paid'=>$paid];
    } catch (\Throwable $error) {
        error_log('achbot_order_plan_actions_unverified order_id='.(int)($order['id']??0));
        return ['certain'=>false,'choose'=>false,'paid'=>null];
    }
}

/** Snapshot duration; use only verified provider facts, never round upward. */
function remainingTimeLabel(array $traffic,int $now): string {
    if (($traffic['uncertain']??true) || !($traffic['found']??false))
        return \achbotMessage('subscription.account_details.remaining_unknown');
    if (($traffic['status']??null)==='on_hold')
        return \achbotMessage('subscription.account_details.status_on_hold');
    if (($traffic['status']??null)==='expired')
        return \achbotMessage('subscription.account_details.remaining_expired');
    $expiry=$traffic['expire']??null;
    if ($expiry===null)
        return \achbotMessage('subscription.account_deletion.no_dont_delete.text.5e6ee5eaa1');
    $seconds=$expiry-$now;
    if ($seconds<=0) return \achbotMessage('subscription.account_details.remaining_expired');
    if ($seconds>=86400) return \achbotMessage('subscription.account_details.remaining_days',['count'=>intdiv($seconds,86400)]);
    if ($seconds>=3600) return \achbotMessage('subscription.account_details.remaining_hours',['count'=>intdiv($seconds,3600)]);
    if ($seconds>=60) return \achbotMessage('subscription.account_details.remaining_minutes',['count'=>intdiv($seconds,60)]);
    return \achbotMessage('subscription.account_details.remaining_subminute');
}

function orderDetailMetadataRow(string $value,string $label): array {
    return [
        ['text'=>$value,'callback_data'=>'wizwizch'],
        ['text'=>$label,'callback_data'=>'wizwizch'],
    ];
}

/** Read-only observation and mutation admission are intentionally separate.
 * The caller authorizes the audience before calling this shared presentation.
 */
function prepareOrderDetail(\mysqli $db,array $order,array $botState,?object $provenRemote,array $facts,bool $customerView): ?array {
    $server_id=$order['server_id'];
    $remark=$order['remark'];
    $planActions=orderPlanActions($db,$order);

    $server      = getServerConfigById($server_id);
    $serverType  = $server['type'] ?? '';
    // A successful Native GET is independent from the permission to START
    // another Native write. A pending PasarGuard mutation must never hide
    // live status/links/QR; it must still fence new renewal/addon/revoke/
    // toggle/delete/plan-change buttons until its original claim is settled.
    $mutationEligible=\achbotSupportsOrder($db,(int)$order['id'],
            null,(int)$order['userid']);

    if ($provenRemote!==null && !achbotProviderRenderProofValid($provenRemote,$order,$serverType)) return null;
    $renderRemote=$provenRemote??(achbotSupportsProviderType($serverType)?
        achbotProviderRenderPacket($db,(int)$server_id,(string)$remark):null);
    $traffic = getOrderTrafficInfo($serverType, $server_id, $remark,$renderRemote);

    $found      = $traffic['found'] ?? false;
    $enableBool = $traffic['enable'] ?? false;
    $leftgb     = $traffic['leftgb'] ?? \achbotMessage('subscription.account_details.get_order_traffic_info.text.f07ac0638d');

    $uncertain=($traffic['uncertain']??true)===true;
    $actionable=($traffic['actionable']??false)===true;
    $expire_date=$uncertain?\achbotMessage('subscription.account_details.get_order_traffic_info.text.f07ac0638d'):
        ($traffic['expire']===null?\achbotMessage('subscription.account_deletion.no_dont_delete.text.5e6ee5eaa1'):jdate('Y-m-d H:i',$traffic['expire'],'','Asia/Tehran','en'));
    $canToggle=in_array($traffic['status']??null,['active','disabled'],true);
    $canExtendTime=!$uncertain && $traffic['expire']!==null;
    // Use the verified total allowance, not the finite remaining balance.
    $canExtendVolume=$canExtendTime && (int)($renderRemote->data_limit??0)>0;
    $enableText=getOrderStatusText($traffic,$serverType);

    $presentation=$uncertain?['config_html'=>'','subscription_html'=>'','backup_html'=>'','notice_html'=>'']:
        achbotOrderPresentation($db,$order,$server,$botState,$renderRemote);
    $remaining_time=remainingTimeLabel($traffic,time());
    if (!$customerView) {
        $facts[]=[\achbotMessage('legacy_buttons.expire_date'),$expire_date];
        $facts[]=[\achbotMessage('legacy_buttons.volume_left'),$leftgb];
    }
    $factHtml=implode("\n",array_map(
        static fn(array $fact): string=>'<b>'.\AchBot\Subscription\Presentation\escape($fact[0]).'</b> '.
            \AchBot\Subscription\Presentation\escape($fact[1]),$facts));
    // Read the order's actual service and its current plan/category separately.
    // Historical/imported orders may lack catalogue rows; show unknown, not a guessed name.
    $identity=\achbotProviderRow($db,'SELECT si.title AS server_title,p.title AS plan_title,c.title AS category_title
        FROM (SELECT ? AS sid,? AS pid) AS identity
        LEFT JOIN server_info si ON si.id=identity.sid
        LEFT JOIN server_plans p ON p.id=identity.pid
        LEFT JOIN server_categories c ON c.id=p.catid','ii',[(int)$order['server_id'],(int)$order['fileid']]);
    $unknown=\achbotMessage('purchase.catalogue.context_unknown');
    $name=trim((string)($identity['plan_title']??''));
    $planHtml=\achbotMessageHtml('purchase.catalogue.context_service',['service'=>trim((string)($identity['server_title']??''))!==''?$identity['server_title']:$unknown])."\n".
        \achbotMessageHtml('purchase.catalogue.context_category',['category'=>trim((string)($identity['category_title']??''))!==''?$identity['category_title']:$unknown])."\n".
        '<b>'.\AchBot\Subscription\Presentation\escape(\achbotMessage('legacy_buttons.plan_name')).'</b> '.
        \AchBot\Subscription\Presentation\escape($name!==''?$identity['plan_title']:$unknown);
    // Guidance is shown only if the existing change-plan action is present.
    $canChangePlan=!$uncertain && $actionable && $mutationEligible &&
        (!$customerView || ($planActions['choose'] && (canReadAdminOrderDetails() ||
            ($botState['changePlanState']??'on')==='on')));
    if ($canChangePlan)
        $planHtml.="\n".\achbotMessage('subscription.presentation.config_message.text.359fef2e2b');
    $msg = \AchBot\Subscription\Presentation\fitMessage($presentation,
        static function(array $p) use ($enableText,$remark,$serverType,$uncertain,$planActions,$factHtml,$planHtml): string {
            $msg=buildConfigMessage($enableText,$remark,$p['config_html'],$p['subscription_html'],$p['backup_html'],$serverType);
            if ($p['notice_html']!=='') $msg.="\n\n".$p['notice_html'];
            if ($uncertain && !str_contains($msg,$enableText)) $msg.="\n\n".$enableText;
            if (!$planActions['certain']) $msg.="\n\n".\achbotMessage('subscription.account_details.get_order_status_text.label.ff02acf7a2');
            return ($factHtml!==''?$factHtml."\n\n":'').rtrim($msg)."\n\n".$planHtml;
        });

    return compact('planActions','mutationEligible','found','enableBool','leftgb',
        'uncertain','actionable','expire_date','remaining_time','canToggle','canExtendTime',
        'canExtendVolume','presentation','msg');
}

/** Existing consent can be withdrawn even when new consent cannot be offered. */
function orderAutoRenewRow(array $order,array $detail,array $botState,string $callback): ?array {
    $autoRenew=$order['autoRenew']??"off";
    if ((int)($order['status']??0)===1 && ($autoRenew==='on' ||
        (!$detail['uncertain'] && $detail['actionable'] && $detail['mutationEligible'] &&
            $detail['planActions']['paid']!==null && ($botState['renewAutoState']??"off")=="on"))) {
        return [[
            'text'=>($autoRenew=="on" ? \achbotMessage('subscription.account_details.get_user_order_detail_keys.text.ed76444585') : \achbotMessage('subscription.account_details.get_user_order_detail_keys.text.fb6d00ad8d')),
            'callback_data'=>$callback
        ]];
    }
    return null;
}

function getUserOrderDetailKeys($id, $offset = 0, ?object $provenRemote=null){
    global $botState, $botUrl;
    if (!canReadAdminOrderDetails()) return null;
    $order = findOrder($id);
    if (!$order) return null;

    $userId      = $order['userid'];
    $firstName   = bot('getChat',['chat_id'=>$userId])->result->first_name ?? " ";

    $date        = jdate("Y-m-d H:i", $order['date']);

    $server_id   = $order['server_id'];
    $agentBought = $order['agent_bought'];
    $facts=[
        [\achbotMessage('subscription.account_details.get_user_order_detail_keys.button.d35e1b4661'),$userId],
        [\achbotMessage('labels.customer_name'),$firstName],
        [\achbotMessage('subscription.account_details.get_user_order_detail_keys.button.1c7f597d4f'),
            $agentBought?\achbotMessage('labels.confirm_yes'):\achbotMessage('subscription.account_deletion.button.5f5c4c72bd')],
        [\achbotMessage('legacy_buttons.buy_date'),$date],
    ];
    $detail=prepareOrderDetail($GLOBALS['connection'],$order,$botState,$provenRemote,$facts,false);
    if ($detail===null) return null;
    ['mutationEligible'=>$mutationEligible,'enableBool'=>$enableBool,
     'uncertain'=>$uncertain,'actionable'=>$actionable,
     'canToggle'=>$canToggle,'msg'=>$msg]=$detail;

    // ---- Admin Keyboard ----
    $keyboard = [];

    // Admin always sees transfer, even when there is no eligible destination
    // or the remote panel is temporarily unavailable. The callback gives a
    // reason and rechecks current group/order/authority, never a silent hide.
    $servicePlanActions = [];
    if (canReadAdminOrderDetails()) $servicePlanActions[] = [
        'text'=>\achbotMessage('subscription.account_details.get_order_detail_keys.button.5c38085697'),
        'callback_data'=>"switchLocation{$id}_{$server_id}_0_0"
    ];
    if (!$uncertain && $actionable && $mutationEligible) $servicePlanActions[] = [
        'text' => \achbotMessage('legacy_buttons.change_plan'), 'callback_data' => "changePlan_{$id}"
    ];
    if ($servicePlanActions) $keyboard[] = $servicePlanActions;

    $autoRenewRow=orderAutoRenewRow($order,$detail,$botState,"adminToggleAutoRenew{$order['id']}");
    if ($autoRenewRow!==null) $keyboard[]=$autoRenewRow;

    // State change and destructive deletion are distinct controls.
    if (!$uncertain && $actionable && $mutationEligible) {
        if ($canToggle) $keyboard[]=[[
            'text'=>($enableBool?\achbotMessage('legacy_buttons.disable_config'):\achbotMessage('legacy_buttons.enable_config')),
            'callback_data'=>"changeUserConfigState".$order['id']
        ]];
        $keyboard[]=[[
            'text'=>\achbotMessage('legacy_buttons.delete_config'),
            'callback_data'=>"delUserConfig".$order['id']
        ]];
    }

    $keyboard[] = [[
        'text' => \achbotMessage('legacy_buttons.back_button'),
        'callback_data' => "managePanel"
    ]];

    return [
        "keyboard" => json_encode(['inline_keyboard' => $keyboard]),
        "msg"      => $msg
    ];
}


function getOrderDetailKeys($from_id, $id, $offset = 0, ?object $provenRemote=null){
    global $botState, $botUrl, $userInfo;
    $actor=currentOrderDetailActor();
    if ($actor===null || ((int)$actor['userid']!==(int)$from_id && !canReadAdminOrderDetails())) return null;
    $order = findOrder($id, $from_id);
    if (!$order) return null;


    $server_id   = $order['server_id'];
    $agentBought = $order['agent_bought'];
    $detail=prepareOrderDetail($GLOBALS['connection'],$order,$botState,$provenRemote,[],true);
    if ($detail===null) return null;
    ['planActions'=>$planActions,'mutationEligible'=>$mutationEligible,'found'=>$found,
     'enableBool'=>$enableBool,
     'actionable'=>$actionable,'canToggle'=>$canToggle,
     'canExtendTime'=>$canExtendTime,'canExtendVolume'=>$canExtendVolume,
     'presentation'=>$presentation,'msg'=>$msg]=$detail;

    // ---- User Keyboard ----
    $keyboard = [
        orderDetailMetadataRow($detail['remaining_time'],\achbotMessage('subscription.account_details.remaining_time')),
        orderDetailMetadataRow($detail['leftgb'],\achbotMessage('legacy_buttons.volume_left')),
    ];

    $autoRenewRow=orderAutoRenewRow($order,$detail,$botState,"toggleAutoRenew{$id}");
    if ($autoRenewRow!==null) $keyboard[]=$autoRenewRow;

    // Administrator transfer is available independently of panel health and
    // legacy BOT_STATES switches, including when no target can be offered.
    if (canReadAdminOrderDetails()) $keyboard[] = [[
        'text'=>\achbotMessage('subscription.account_details.get_order_detail_keys.button.5c38085697'),
        'callback_data'=>"switchLocation{$id}_{$server_id}_0_0"
    ]];

    // Read-only refresh and QR remain visible while the original Native
    // mutation is held; only the effect-producing buttons are conditional.
    if ($found && $actionable) {
        $temp = [];

        if ($mutationEligible &&
            achbotManagedServicePolicyAllows('RENEW',$botState) &&
            $planActions['paid']!==null
        ) {
            $temp[] = ['text' => \achbotMessage('legacy_buttons.renew_config'), 'callback_data' => "renewAccountAsk{$id}"];
        }

        if (!empty($temp)) {
            $keyboard[] = $temp;
        }
    }

    // ---- User Actions
    if ($found && $actionable) {

        $flatButtons = [];

        if (
            achbotManagedServicePolicyAllows('ADD_VOLUME',$botState) &&
            $canExtendVolume &&
            $mutationEligible && $planActions['paid']!==null
        ) {
            $flatButtons[] = ['text' => \achbotMessage('legacy_buttons.increase_config_volume'), 'callback_data' => "increaseAVolume{$id}"];
        }

        if (
            achbotManagedServicePolicyAllows('ADD_TIME',$botState) &&
            $canExtendTime &&
            $mutationEligible && $planActions['paid']!==null
        ) {
            $flatButtons[] = ['text' => \achbotMessage('legacy_buttons.increase_config_days'), 'callback_data' => "increaseADay{$id}"];
        }

        if ($mutationEligible && ($botState['renewConfigLinkState'] ?? "off") == "on")
            $flatButtons[] = ['text' => \achbotMessage('legacy_buttons.renew_connection_link'), 'callback_data' => "changAccountConnectionLink{$id}"];

        if (($botState['updateConfigLinkState'] ?? "off") == "on")
            $flatButtons[] = ['text' => \achbotMessage('legacy_buttons.update_config_connection'), 'callback_data' => "updateConfigConnectionLink{$id}"];

        if ($mutationEligible && $planActions['choose'] && (canReadAdminOrderDetails() ||
            ($botState['changePlanState'] ?? 'on')==='on'))
            $flatButtons[] = ['text' => \achbotMessage('legacy_buttons.change_plan'), 'callback_data' => "changePlan_{$id}"];

        if (($botState['qrConfigState'] ?? "off") == "on" && !empty($presentation['qr_config_links']))
            $flatButtons[] = ['text' => \achbotMessage('legacy_buttons.qr_config'), 'callback_data' => "showQrConfig{$id}"];

        if (($botState['qrSubState'] ?? "off") == "on" && !empty($presentation['qr_subscription_url']))
            $flatButtons[] = ['text' => \achbotMessage('legacy_buttons.qr_sub'), 'callback_data' => "showQrSub{$id}"];

        // همکار enable/disable
        if ($mutationEligible && $canToggle && $agentBought == true && !empty($userInfo['is_agent']) && (int)$userInfo['is_agent'] == 1) {
            $flatButtons[] = [
                'text' => ($enableBool ? \achbotMessage('legacy_buttons.disable_config') : \achbotMessage('legacy_buttons.enable_config')),
                'callback_data' => "agentChangeUserConfigState{$id}"
            ];
        }

        foreach (array_chunk($flatButtons,2) as $row) $keyboard[]=$row;

        if ($mutationEligible) $keyboard[]=[[
            'text'=>\achbotMessage('legacy_buttons.delete_config'),
            'callback_data'=>"deleteMyConfig{$id}"
        ]];
    }

    $keyboard[] = [[
        'text' => \achbotMessage('legacy_buttons.back_button'),
        'callback_data' => ($agentBought == true ? "changeAgentOrder1" : "changeOrdersPage1")
    ]];

    return [
        "keyboard" => json_encode(['inline_keyboard' => $keyboard]),
        "msg"      => $msg
    ];
}


/** A requested detail view is not a new financial or Native operation.
 * Replace a definitively unavailable edit target once; preserve the old
 * record, and never repeat an ambiguous send or edit as a new send. */
function showMessage(array $payload, ?int $messageId = null, bool $ownedTransient = false): bool {
    $parts=\AchBot\Subscription\Presentation\messageParts($payload['msg']);
    $recipient=(int)($GLOBALS['from_id']??0);
    if ($recipient<=0) return false;
    // Only a caller that proved the exact disposable navigation source may
    // retire it. Financial evidence and ordinary read-only callers retain
    // their established behavior.
    if ($ownedTransient && $messageId!==null) {
        require_once __DIR__.'/../Telegram/Conversation.php';
        if (count($parts)===1)
            return \AchBot\Telegram\Conversation\replaceTransient(
                $recipient,$messageId,$parts[0],$payload['keyboard'])!==null;
    }
    // A multipart detail is one new complete view, never a replacement
    // of only its first old part followed by duplicate continuations.
    $previous=$ownedTransient?$messageId:null;
    $replacementIds=[];
    if (count($parts)>1) $messageId=null;
    foreach ($parts as $index=>$part) {
        $keys=$index===count($parts)-1?$payload['keyboard']:json_encode(['inline_keyboard'=>[]]);
        $target=$index===0?$messageId:null;
        try {
            $response=$target!==null
                ? \editText($target,$part,$keys,'HTML',$recipient)
                : \sendMessage($part,$keys,'HTML',$recipient);
            if ($target!==null && \AchBot\Telegram\Response\editTargetFailure($response)!==null) {
                $target=null;
                $response=\sendMessage($part,$keys,'HTML',$recipient);
            }
            $result=\AchBot\Telegram\Response\messageDeliveryOutcome($response,(string)$recipient,$target);
            if ($result['result']!=='acknowledged') {
                error_log('achbot_subscription_view_unconfirmed part='.($index+1).
                    ' result='.$result['result']);
                return false;
            }
            if ($previous!==null) {
                $id=$result['ack']['message_id'];
                if ($id===$previous || isset($replacementIds[$id])) return false;
                $replacementIds[$id]=true;
            }
        } catch (\Throwable $error) {
            error_log('achbot_subscription_view_unconfirmed part='.($index+1).
                ' class='.get_class($error));
            return false;
        }
    }
    // The selector is retired only after the entire replacement view is
    // acknowledged. A partial/ambiguous multipart send leaves it intact.
    if ($previous!==null) {
        try {$deleted=\delMessage($previous,$recipient);} catch (\Throwable $ignored) {$deleted=null;}
        $outcome=\AchBot\Telegram\Response\deliveryOutcome($deleted);
        if (!(($outcome['result']==='acknowledged' && ($deleted->result??null)===true) ||
            ($outcome['code']===400 && str_contains(strtolower((string)$deleted->description),'message to delete not found'))) &&
            $outcome['code']!==429)
            \AchBot\Telegram\Conversation\retireTransientControls($recipient,$previous);
    }
    return true;
}
