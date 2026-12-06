<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Admin/Access.php';
require_once __DIR__.'/../../messages/loader.php';

/** Shared gateway availability presentation and current private authorization.
 * Policy editing itself belongs exclusively to PaymentPolicyAdmin/Editor. */
function achbotGatewayAdminMarkup(array $rows): string {
    return json_encode(['inline_keyboard'=>$rows],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}
function achbotGatewayAdminMethodFlags(string $method,array $state): string {
    require_once __DIR__.'/ReceiptMethods.php';
    $flags=achbotCheckoutMethodDefinition($method)['flags']??[];
    $names=[];
    foreach ($flags as $route=>$flag) {
        $names[$flag]=match($route) {
            'topup'=>achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.c7cf334c78'),
            'service'=>achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.452e2203fa'),
            default=>achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.a3fa2a3ffc')
        };
    }
    $labels=[];
    foreach ($names as $key=>$label) {
        $labels[]=$label.': '.(($state[$key]??'off')==='on'?\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.be9fd3bd1b'):\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.841b8cb341'));
    }
    return implode(\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.11735aabd3'),$labels);
}
function achbotGatewayAdminCanView($update,int $actor,int $chat,int $message,
                                   int $primary,string $data): bool {
    global $connection;
    try {
        if ($actor<=0 || $primary<=0 || $actor!==$chat || $message<=0 ||
            !function_exists('achbotWebhookIngressAuthenticated') ||
            !achbotWebhookIngressAuthenticated()) return false;
        if (!function_exists('achbotDirectGiftWebhook'))
            require_once __DIR__.'/../Subscription/DirectGift.php';
        achbotDirectGiftWebhook($update,$actor,$chat,$message,$data,'callback');
        $stmt=$connection->prepare('SELECT id,isAdmin,step FROM users WHERE userid=? LIMIT 2');
        if (!$stmt) return false;
        $stmt->bind_param('i',$actor);
        if (!$stmt->execute()) return false;
        $rows=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
        $capability=($data==='gatewayAudienceSettings' || str_starts_with($data,'gr|'))
            ? 'gateway_rules' : 'gateways';
        return count($rows)===1 && $rows[0]['step']!=='banned' &&
            ($actor===$primary || (int)$rows[0]['isAdmin']===1) &&
            achbotAdminCan($capability,$actor);
    } catch (Throwable $ignored) { return false;}
}
