<?php
/** Pure routing checks. No credentials, network or database. */
declare(strict_types=1);
require_once dirname(__DIR__).'/src/Telegram/Messages.php';

use function AchBot\Telegram\Transport\endpointSettings;
use function AchBot\Telegram\Transport\endpointUrl;
use function AchBot\Telegram\Transport\webhookSourceAllowed;
use function AchBot\Telegram\Messages\getFileUrl;
use AchBot\Telegram\Messages\CallbackAnswerFallback;

$cases=0;
function requireEndpoint(bool $result,string $why): void {
    global $cases;
    if (!$result) throw new RuntimeException($why);
    ++$cases;
}
function invalidEndpoint(mixed $config): void {
    $GLOBALS['achbotTelegramTransport']=$config;
    try {
        endpointSettings();
        throw new RuntimeException('invalid_configuration_accepted');
    } catch (InvalidArgumentException $e) {
        requireEndpoint(str_starts_with($e->getMessage(),'telegram_'),'unsafe_error');
    }
}
$token='123:synthetic';
unset($GLOBALS['achbotTelegramTransport']);
$default=endpointSettings();
requireEndpoint(endpointUrl($token,'sendMessage')==='https://api.telegram.org/bot123:synthetic/sendMessage','hosted_default');
requireEndpoint(endpointUrl($token,'documents/one.txt',true)==='https://api.telegram.org/file/bot123:synthetic/documents/one.txt','hosted_file');
foreach ($default['webhook_source_cidrs'] as $cidr) {
    requireEndpoint(webhookSourceAllowed(explode('/',$cidr)[0]),'default_range_missing');
}
requireEndpoint(webhookSourceAllowed('149.154.175.255'),'default_upper_edge');
foreach (['149.154.176.0','149.154.159.255','127.0.0.1','::1','invalid','',null] as $source)
    requireEndpoint(!webhookSourceAllowed($source),'default_untrusted_source');
$GLOBALS['achbotTelegramTransport']=[
    'api_base_url'=>'http://127.0.0.1:18790/proxy/',
    'webhook_source_cidrs'=>['127.0.0.1','10.8.4.0/23','2001:db8:1::/65','::1'],
];
requireEndpoint(endpointUrl($token,'sendDocument')==='http://127.0.0.1:18790/proxy/bot123:synthetic/sendDocument','custom_method');
$request=static function($method,$data) {
    if ($method!=='getFile'||$data!==['file_id'=>'synthetic']) throw new RuntimeException('file_request_changed');
    return (object)['ok'=>true,'result'=>(object)['file_path'=>'photos/p.jpg']];
};
requireEndpoint(getFileUrl($request,$token,'synthetic')==='http://127.0.0.1:18790/proxy/file/bot123:synthetic/photos/p.jpg','custom_file');
requireEndpoint(getFileUrl(static fn()=>null,$token,'synthetic')===null,'missing_file');
foreach (['127.0.0.1','10.8.4.0','10.8.5.255','2001:db8:1::','2001:db8:1:0:7fff:ffff:ffff:ffff','::1'] as $source)
    requireEndpoint(webhookSourceAllowed($source),'custom_source_mismatch');
foreach (['127.0.0.2','10.8.3.255','10.8.6.0','2001:db8:1:0:8000::','149.154.160.0','::ffff:127.0.0.1'] as $source)
    requireEndpoint(!webhookSourceAllowed($source),'custom_source_not_exclusive');
$GLOBALS['achbotTelegramTransport']=['test_network'=>true];
requireEndpoint(endpointUrl($token,'getMe')==='https://api.telegram.org/bot123:synthetic/test/getMe','test_method');
requireEndpoint(endpointUrl($token,'photos/p.jpg',true)==='https://api.telegram.org/file/bot123:synthetic/test/photos/p.jpg','test_file');
$GLOBALS['achbotTelegramTransport']=['api_base_url'=>'http://[::1]:18790','webhook_source_cidrs'=>[]];
requireEndpoint(endpointUrl($token,'getMe')==='http://[::1]:18790/bot123:synthetic/getMe','ipv6_endpoint');
requireEndpoint(!webhookSourceAllowed('::1'),'empty_sources_do_not_bypass');
foreach (['',false,null,123,'ftp://test.example','http://','http://user:pw@test.example',
          'https://test.example?a=b','https://test.example#frag',"https://test.example/a\nb",
          'http://test.example\\another'] as $base)
    invalidEndpoint(['api_base_url'=>$base]);
foreach ([null,'true',1] as $value) invalidEndpoint(['test_network'=>$value]);
foreach ([null,'127.0.0.1',['invalid'],['127.0.0.1/33'],['::1/129'],['127.0.0.1/-1'],['127.0.0.1/'],['::1/1/2'],['a'=>'::1'],[123],['127.0.0.1','invalid']] as $rules)
    invalidEndpoint(['webhook_source_cidrs'=>$rules]);
invalidEndpoint(null);
invalidEndpoint(['api_base_ur1'=>'http://127.0.0.1']);
unset($GLOBALS['achbotTelegramTransport']);
requireEndpoint(endpointSettings()===$default,'installation_state_leaked');
// Ordinary callback navigation, explicit alerts, failed/ambiguous explicit
// answers and fatal requests must not produce competing answers.
$answers=[];
$send=static function($method,$payload) use (&$answers) {
    $answers[]=[$method,$payload];
    return (object)['ok'=>true];
};
$ack=CallbackAnswerFallback::forId('fixture-query');
requireEndpoint($ack!==null,'callback_ack_context');
$ack->observe('editMessageText',['callback_query_id'=>'fixture-query']);
$ack->finish($send);
$ack->finish($send);
requireEndpoint($answers===[['answerCallbackQuery',[
    'callback_query_id'=>'fixture-query','text'=>'','show_alert'=>false]]],
    'callback_navigation_empty_answer_once');
foreach (['alert','unknown_explicit_result'] as $name) {
    $answers=[];$ack=CallbackAnswerFallback::forId('fixture-query');
    $ack->observe('answerCallbackQuery',['callback_query_id'=>'fixture-query']);
    $ack->finish($send);
    requireEndpoint($answers===[],'callback_preserves_'.$name);
}
$answers=[];$ack=CallbackAnswerFallback::forId('fixture-query');
$ack->observe('answerCallbackQuery',['callback_query_id'=>'unrelated-query']);
$ack->finish($send,['type'=>E_WARNING]);
requireEndpoint(count($answers)===1,'callback_unrelated_answer_does_not_consume');
$answers=[];$ack=CallbackAnswerFallback::forId('fixture-query');
$ack->finish($send,['type'=>E_ERROR]);
requireEndpoint($answers===[],'callback_fatal_no_fallback');
foreach ([null,'',123,false,[]] as $bad)
    requireEndpoint(CallbackAnswerFallback::forId($bad)===null,'callback_invalid_id');
echo json_encode(['status'=>'PASS','cases'=>$cases,'network_requests'=>0]);
