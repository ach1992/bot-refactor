<?php
/**
 * Current-source, network-free acceptance for opt-in Telegram presentation.
 * No production token, account, database or Telegram API operation is used.
 */
require_once __DIR__ . '/../src/Telegram/Presentation.php';

use function AchBot\Telegram\Presentation\prepare;
use function AchBot\Telegram\Presentation\dispatch;
use function AchBot\Telegram\Presentation\decoratedMarkup;

$cases = 0;
function requireSame($expected, $actual, string $why): void {
    global $cases;
    $cases++;
    if ($expected !== $actual) {
        throw new RuntimeException($why . ' expected=' .
            json_encode($expected,JSON_UNESCAPED_UNICODE) . ' actual=' .
            json_encode($actual,JSON_UNESCAPED_UNICODE));
    }
}
function presentationPolicy(bool $premium=true, bool $style=true): array {
    return [
        'premium_emoji_enabled' => $premium,
        'premium_emoji_ids' => [
            '✅' => '1234567890123456789',
            '🧑‍💻' => '9876543210123456789',
            '❌' => '1234567890',
        ],
        'button_styles_enabled' => $style,
        'button_styles' => [
            'callback_data' => ['confirm'=>'success','delete'=>'danger'],
            'reply_text' => ['📞 ارسال شماره'=>'primary'],
        ],
    ];
}

$keys = json_encode([
    'inline_keyboard' => [[
        ['text'=>'✅ تأیید','callback_data'=>'confirm'],
        ['text'=>'🧑‍💻 ارتباط','callback_data'=>'contact'],
        ['text'=>'❌ حذف','callback_data'=>'delete'],
    ]],
], JSON_UNESCAPED_UNICODE);
$base = [
    'chat_id'=>123,'text'=>'✅ <b>انجام شد</b>','parse_mode'=>'HTML',
    'reply_markup'=>$keys
];

unset($GLOBALS['achbotTelegramPresentation']);
requireSame($base, prepare('sendMessage',$base),'default identity for message');
requireSame(['reply_markup'=>$keys],prepare('editMessageReplyMarkup',['reply_markup'=>$keys]),
    'default identity for keyboard edit');
requireSame(['text'=>'*✅ bold*','parse_mode'=>'Markdown'],prepare('sendMessage',
    ['text'=>'*✅ bold*','parse_mode'=>'Markdown']),'old Markdown remains unchanged');
$wire = [];
$ok = (object)['ok'=>true,'result'=>(object)['message_id'=>100]];
requireSame($ok, dispatch('sendMessage',$base,static function ($value) use (&$wire,$ok) {
    $wire[]=$value;
    return $ok;
}),'disabled output unchanged');
requireSame([$base],$wire,'disabled exactly one unchanged wire call');

$GLOBALS['achbotTelegramPresentation']=presentationPolicy();
$expected = $base;
$expected['text']='<tg-emoji emoji-id="1234567890123456789">✅</tg-emoji> <b>انجام شد</b>';
$expectedKeys=json_decode($keys,true);
$expectedKeys['inline_keyboard'][0][0]['text']='تأیید';
$expectedKeys['inline_keyboard'][0][0]['style']='success';
$expectedKeys['inline_keyboard'][0][0]['icon_custom_emoji_id']='1234567890123456789';
$expectedKeys['inline_keyboard'][0][1]['text']='ارتباط';
$expectedKeys['inline_keyboard'][0][1]['icon_custom_emoji_id']='9876543210123456789';
$expectedKeys['inline_keyboard'][0][2]['text']='حذف';
$expectedKeys['inline_keyboard'][0][2]['style']='danger';
$expectedKeys['inline_keyboard'][0][2]['icon_custom_emoji_id']='1234567890';
$decorated=prepare('sendMessage',$base);
requireSame($expected['text'],$decorated['text'],'HTML mapped by grapheme');
requireSame($expectedKeys,json_decode($decorated['reply_markup'],true),'inline actions/style/id');
requireSame($base['chat_id'],$decorated['chat_id'],'recipient unchanged');

$complex='✅ <code>✅</code> <pre>✅</pre> <a href="https://example.invalid/?x=✅&amp;y=3">✅</a> <tg-emoji emoji-id="9">✅</tg-emoji> <i>🧑‍💻</i> &amp; &#9989;';
$converted=prepare('sendMessage',['text'=>$complex,'parse_mode'=>'HTML'])['text'];
requireSame(
    '<tg-emoji emoji-id="1234567890123456789">✅</tg-emoji> '.
    '<code>✅</code> <pre>✅</pre> <a href="https://example.invalid/?x=✅&amp;y=3">✅</a> '.
    '<tg-emoji emoji-id="9">✅</tg-emoji> '.
    '<i><tg-emoji emoji-id="9876543210123456789">🧑‍💻</tg-emoji></i> &amp; &#9989;',
    $converted,'preserve code, pre, link, existing custom emoji and entities');
// Do not turn a literal, automatically linked URL into custom emoji tags.
// This also covers URL query strings with encoded ampersands, Telegram links,
// and an emoji adjacent to (but outside) the URL.
$urlInput='✅ https://example.invalid/sub/✅?x=1&amp;y=🧑‍💻 ✅';
requireSame(
    '<tg-emoji emoji-id="1234567890123456789">✅</tg-emoji> '.
    'https://example.invalid/sub/✅?x=1&amp;y=🧑‍💻 '.
    '<tg-emoji emoji-id="1234567890123456789">✅</tg-emoji>',
    prepare('sendMessage',['text'=>$urlInput,'parse_mode'=>'HTML'])['text'],
    'bare URL with encoded query and Unicode glyphs untouched');
requireSame(
    ['text'=>'https://example.invalid/✅','parse_mode'=>'HTML'],
    prepare('sendMessage',['text'=>'https://example.invalid/✅','parse_mode'=>'HTML']),
    'no decoration-only URL should leave payload byte-identical');
requireSame(
    'tg://resolve?domain=✅ <tg-emoji emoji-id="1234567890123456789">✅</tg-emoji>',
    prepare('sendMessage',['text'=>'tg://resolve?domain=✅ ✅','parse_mode'=>'HTML'])['text'],
    'Telegram URL untouched, following emoji converted');
requireSame(
    'vless://user@server.invalid:443?security=tls#✅ '.
    '<tg-emoji emoji-id="1234567890123456789">✅</tg-emoji>',
    prepare('sendMessage',['text'=>'vless://user@server.invalid:443?security=tls#✅ ✅',
        'parse_mode'=>'HTML'])['text'],
    'VPN configuration URI and fragment emoji remain copyable');
requireSame(
    'ss://secret@server.invalid:443#🧑‍💻 '.
    '<tg-emoji emoji-id="1234567890123456789">✅</tg-emoji>',
    prepare('sendMessage',['text'=>'ss://secret@server.invalid:443#🧑‍💻 ✅',
        'parse_mode'=>'HTML'])['text'],
    'generic scheme URI not rewritten');
requireSame(
    'www.example.invalid/✅ <tg-emoji emoji-id="1234567890123456789">✅</tg-emoji>',
    prepare('sendMessage',['text'=>'www.example.invalid/✅ ✅','parse_mode'=>'HTML'])['text'],
    'bare www URL untouched');
requireSame(
    '<tg-emoji emoji-id="1234567890123456789">✅</tg-emoji> '.
    'https://example.invalid/?x=✅&amp;y=🧑‍💻 '.
    '<tg-emoji emoji-id="1234567890123456789">✅</tg-emoji>',
    prepare('sendMessage',['text'=>'✅ https://example.invalid/?x=✅&y=🧑‍💻 ✅'])['text'],
    'plain input URL remains copyable after HTML escaping');

$literal='A < B & C ✅ "quoted"';
requireSame([
    'text'=>'A &lt; B &amp; C <tg-emoji emoji-id="1234567890123456789">✅</tg-emoji> &quot;quoted&quot;',
    'parse_mode'=>'HTML'
],prepare('sendMessage',['text'=>$literal]),'plain to safely escaped HTML');
requireSame([
    'caption'=>'&lt;x&gt; <tg-emoji emoji-id="1234567890123456789">✅</tg-emoji>',
    'parse_mode'=>'HTML'
],prepare('sendPhoto',['caption'=>'<x> ✅']),'plain media caption safety');
foreach (['sendPhoto','sendDocument','sendVideo','sendAudio','sendVoice',
          'sendAnimation','editMessageCaption'] as $method) {
    requireSame('<tg-emoji emoji-id="1234567890123456789">✅</tg-emoji>',
        prepare($method,['caption'=>'✅','parse_mode'=>'HTML'])['caption'],
        'caption method: '.$method);
}
requireSame(['text'=>'*✅*','parse_mode'=>'Markdown'],prepare('sendMessage',
    ['text'=>'*✅*','parse_mode'=>'Markdown']),'legacy Markdown untouched');
requireSame(['text'=>'*✅*','parse_mode'=>'MarkdownV2'],prepare('sendMessage',
    ['text'=>'*✅*','parse_mode'=>'MarkdownV2']),'MarkdownV2 untouched');
requireSame(['text'=>'✅','entities'=>[]],prepare('sendMessage',
    ['text'=>'✅','entities'=>[]]),'explicit entities untouched');
requireSame(['text'=>'✅'],prepare('answerCallbackQuery',
    ['text'=>'✅']),'callback alert remains literal');

$reply = ['keyboard'=>[[['text'=>'📞 ارسال شماره','request_contact'=>true]],
                        [['text'=>'✅ انجام']]],'resize_keyboard'=>true];
$decoratedReply=prepare('sendMessage',['text'=>'Hello',
    'reply_markup'=>json_encode($reply,JSON_UNESCAPED_UNICODE)])['reply_markup'];
$actualReply=json_decode($decoratedReply,true);
requireSame('📞 ارسال شماره',$actualReply['keyboard'][0][0]['text'],
    'reply message text stable for input routing');
requireSame(true,$actualReply['keyboard'][0][0]['request_contact'],
    'reply special action stable');
requireSame('primary',$actualReply['keyboard'][0][0]['style'],
    'reply style configured');
requireSame(false,isset($actualReply['keyboard'][1][0]['icon_custom_emoji_id']),
    'reply input never substituted automatically');
requireSame($reply['resize_keyboard'],$actualReply['resize_keyboard'],'reply layout');
requireSame(['remove_keyboard'=>true],decoratedMarkup(['remove_keyboard'=>true],
    presentationPolicy(),presentationPolicy()['premium_emoji_ids']),
    'remove keyboard unchanged');

$GLOBALS['achbotTelegramPresentation']=presentationPolicy(false,false);
requireSame($base,prepare('sendMessage',$base),'explicit inactive identity');
$GLOBALS['achbotTelegramPresentation']=presentationPolicy(true,false);
requireSame(true,prepare('sendMessage',$base)['text'] !== $base['text'],
    'premium independent of style switch');

$GLOBALS['achbotTelegramPresentation']=presentationPolicy();
$GLOBALS['achbotTelegramPresentation']['premium_emoji_ids']['✅']='invalid';
$invalid=prepare('sendMessage',['text'=>'✅','parse_mode'=>'HTML']);
requireSame(['text'=>'✅','parse_mode'=>'HTML'],$invalid,'reject invalid custom emoji id');

$GLOBALS['achbotTelegramPresentation']=presentationPolicy();
$sent=[];
$rejected=(object)['ok'=>false,'error_code'=>400,
    'description'=>'Bad Request: cannot use custom emoji'];
$send = static function (array $payload) use (&$sent,$rejected,$ok) {
    $sent[]=$payload;
    return count($sent)===1 ? $rejected : $ok;
};
requireSame($ok,dispatch('sendMessage',$base,$send),'known 400 recovered');
requireSame(2,count($sent),'one rejection => one fallback send');
requireSame($base,$sent[1],'retry uses exact original payload');
foreach ([
    null,
    (object)['ok'=>false,'error_code'=>429,'description'=>'Too Many Requests'],
    (object)['ok'=>false,'error_code'=>500,'description'=>'Server Error'],
    (object)['ok'=>false,'error_code'=>400,'description'=>'chat not found'],
    (object)['ok'=>true,'result'=>(object)['message_id'=>11]],
] as $response) {
    $calls=0;
    $returned=dispatch('sendMessage',$base,static function ($payload) use (&$calls,$response) {
        $calls++;return $response;
    });
    requireSame($response,$returned,'preserve ambiguous/ordinary response');
    requireSame(1,$calls,'do not duplicate ambiguous send');
}
$objects=[(object)['ok'=>false,'error_code'=>400,'description'=>"can't parse entities"],
          ['ok'=>false,'error_code'=>400,'description'=>'CUSTOM_EMOJI_INVALID']];
foreach($objects as $response) {
    $calls=0;
    dispatch('sendMessage',$base,static function ($payload) use (&$calls,$response,$ok) {
        $calls++;return $calls===1?$response:$ok;
    });
    requireSame(2,$calls,'known formatting rejection original retry');
}
// Generic message and media helpers share the same explicit rejection proof.
require_once dirname(__DIR__).'/src/Telegram/Messages.php';
foreach ([null,(object)['ok'=>false,'description'=>"can't parse entities"],
    (object)['ok'=>false,'error_code'=>'400','description'=>"can't parse entities"],
    (object)['ok'=>false,'error_code'=>500,'description'=>"can't parse entities"]] as $unknown) {
    foreach (['sendMessage','sendPhoto'] as $method) {
        $calls=0;$send=static function ($name,$payload) use (&$calls,$unknown) {$calls++;return $unknown;};
        $fn='\\AchBot\\Telegram\\Messages\\'.$method;
        $result=$method==='sendMessage'?$fn($send,1001,'<b>hello</b>'):$fn($send,1001,'photo','<b>hello</b>');
        requireSame($unknown,$result,'unknown response preserved');
        requireSame(1,$calls,'unknown text/media response never retried');
    }
    requireSame(false,\AchBot\Telegram\Presentation\rejectedDecoration($unknown),'unknown presentation rejection not certified');
}
foreach (['sendMessage','sendPhoto'] as $method) {
    $wire=[];$send=static function ($name,$payload) use (&$wire,$ok) {
        $wire[]=$payload;return count($wire)===1?(object)['ok'=>false,'error_code'=>400,'description'=>"can't parse entities"]:$ok;
    };
    $fn='\\AchBot\\Telegram\\Messages\\'.$method;
    requireSame($ok,$method==='sendMessage'?$fn($send,1001,'<b>hello</b>'):$fn($send,1001,'photo','<b>hello</b>'),'known rejection permits one original fallback');
    requireSame(2,count($wire),'one fallback only');
    requireSame(false,isset($wire[1]['parse_mode']),'known rejection fallback literal');
}
// The two migrated fixed Markdown-code prompts have identical visible text,
// line breaks, and literal copyable code contents in HTML. Message catalog
// keys remain stable; no dynamic input or callback text is involved.
require_once __DIR__ . '/../messages/loader.php';
$legacyCodePrompts = [
    'subscription.order_management.manageorderdatabase.message.e16b131103' => [
        'markdown'=>'✏️ لطفا `remark` مربوط به سفارش را وارد کنید:',
        'html'=>'✏️ لطفا <code>remark</code> مربوط به سفارش را وارد کنید:',
    ],
    'subscription.sub_link_settings.message.9f2715dc7c' => [
        'markdown'=>"🔗 لطفاً لینک‌های کمکی اشتراک سرور را وارد کنید.\n".
            "📌 لینک‌ها را با کاما (,) از هم جدا کنید.\n\n".
            "مثال:\n`https://sub1.domain.com,https://sub2.domain.com`",
        'html'=>"🔗 لطفاً لینک‌های کمکی اشتراک سرور را وارد کنید.\n".
            "📌 لینک‌ها را با کاما (,) از هم جدا کنید.\n\n".
            "مثال:\n<code>https://sub1.domain.com,https://sub2.domain.com</code>",
    ],
];
foreach ($legacyCodePrompts as $key=>$pair) {
    $candidate = achbotMessage($key);
    requireSame($pair['html'],$candidate,'exact migrated HTML template: '.$key);
    requireSame(str_replace('`','',$pair['markdown']),strip_tags($candidate),
        'identical visible text and copyable content: '.$key);
}
// The new durable manifest is the existing renderer's real message
// boundaries, including the last-text-only keyboard and original mode.
require_once dirname(__DIR__).'/src/Subscription/Delivery.php';
require_once dirname(__DIR__).'/src/Telegram/Response.php';
$caption=str_repeat('<code>'.str_repeat('x',1200).'</code> &amp; ',6);
$oldParts=\AchBot\Subscription\Presentation\messageParts($caption);
requireSame(true,count($oldParts)>1,'multipart fixture is actually split');
$keys='{"inline_keyboard":[]}';
$packet=['kind'=>'qr','qr'=>'https://fixture.invalid/sub/1','caption'=>$caption,'keys'=>$keys];
$parts=achbotSubscriptionDeliveryParts($packet);
requireSame(['kind'=>'qr','qr'=>$packet['qr'],'caption'=>null],array_shift($parts),'QR original payload');
requireSame($oldParts,array_column($parts,'text'),'frozen HTML parts preserve exact prior boundaries');
foreach ($parts as $i=>$part) {
    requireSame('HTML',$part['mode'],'original parse mode');
    requireSame($i===count($parts)-1?$keys:null,$part['keys'],'last text keyboard only');
}
$packet['qr']='';
requireSame($parts,achbotSubscriptionDeliveryParts($packet),'no QR if no link');
requireSame([['kind'=>'text','text'=>'a < b','keys'=>null,'mode'=>null]],
    achbotSubscriptionDeliveryParts(['kind'=>'text','text'=>'a < b','mode'=>'plain']),'plain historical notice');
requireSame([['kind'=>'text','text'=>'<b>a</b>','keys'=>null,'mode'=>'HTML']],
    achbotSubscriptionDeliveryParts(['kind'=>'text','text'=>'<b>a</b>','mode'=>'HTML']),'HTML historical notice');
$rate=(object)['ok'=>false,'error_code'=>429,'description'=>'Too Many Requests','parameters'=>(object)['retry_after'=>35]];
requireSame($rate,\AchBot\Telegram\Response\deliveryTransportResponse($rate,429,0),'matching HTTP/API rate limit');
foreach ([$rate,(object)['ok'=>true],(object)['ok'=>false,'error_code'=>400,'description'=>"can't parse entities"]] as $response) {
    requireSame(null,\AchBot\Telegram\Response\deliveryTransportResponse($response,500,0),'5xx is always uncertain');
    requireSame(null,\AchBot\Telegram\Response\deliveryTransportResponse($response,429,28),'transport error is uncertain');
}

// Canonical HTML admission from actual Telegram UTF-16 entities; raw values
// remain copyable and invalid entity metadata falls back to literal input.
use function AchBot\Telegram\Presentation\inputHtml;
use function AchBot\Telegram\Presentation\incomingHtml;
requireSame('🔥 <b>سلام</b> &amp; &lt;tag&gt;', inputHtml('🔥 سلام & <tag>',
    [['type'=>'bold','offset'=>3,'length'=>4]]),'UTF16 RTL entity and raw escape');
requireSame('<b><i>سلام</i></b>',inputHtml('سلام',[
    ['type'=>'bold','offset'=>0,'length'=>4],['type'=>'italic','offset'=>0,'length'=>4]]),'nested entities');
requireSame(null,inputHtml('🔥x',[['type'=>'bold','offset'=>1,'length'=>1]]),'invalid surrogate offset');
requireSame(null,inputHtml('abc',[['type'=>'text_link','offset'=>0,'length'=>3,'url'=>'javascript:alert(1)']]),'unsafe link');
requireSame('abc',incomingHtml('abc',[['type'=>'text_link','offset'=>0,'length'=>3,'url'=>'javascript:alert(1)']]),'literal fallback');
requireSame('<a href="https://example.invalid/?x=1&amp;y=2">link</a>',inputHtml('link',[
    ['type'=>'text_link','offset'=>0,'length'=>4,'url'=>'https://example.invalid/?x=1&y=2']]),'link attributes');
requireSame('<pre><code class="language-php">a &lt; b</code></pre>',inputHtml('a < b',[
    ['type'=>'pre','offset'=>0,'length'=>5,'language'=>'php']]),'code language');
requireSame('<blockquote expandable>abc</blockquote>',inputHtml('abc',[
    ['type'=>'expandable_blockquote','offset'=>0,'length'=>3]]),'expandable quote');
requireSame('<a href="tg://user?id=123">name</a>',inputHtml('name',[
    ['type'=>'text_mention','offset'=>0,'length'=>4,'user'=>(object)['id'=>123]]]),'mention');
requireSame('<tg-emoji emoji-id="123456789">🔥</tg-emoji>',inputHtml('🔥',[
    ['type'=>'custom_emoji','offset'=>0,'length'=>2,'custom_emoji_id'=>'123456789']]),'custom emoji');
requireSame(str_repeat('&lt;',4096),inputHtml(str_repeat('<',4096)),'no arbitrary template limit in shared renderer');
requireSame('',inputHtml(''),'empty media caption');
requireSame('&lt;b&gt;raw&lt;/b&gt; _ * &#039;',incomingHtml("<b>raw</b> _ * '"),'free text is not markup');

// Rich Messages share the actual transport and explicit recipient/target
// helpers. Ordinary messages keep their legacy payload and fallback rules.
$rich=['html'=>'<table><tr><td>✅ &lt;آمار&gt;</td></tr></table>','is_rtl'=>true];
$richKeys=['inline_keyboard'=>[[['text'=>'✅ تأیید','callback_data'=>'confirm']]]];
$nativeWire=[];
$nativeRequest=static function($method,$data)use(&$nativeWire,$ok){
    $nativeWire[]=[$method,\AchBot\Telegram\Transport\richWirePayload($data)];
    return $ok;
};
requireSame($ok,\AchBot\Telegram\Messages\sendRichMessage($nativeRequest,1001,$rich,$richKeys,1002,
    ['reply_parameters'=>['message_id'=>88],'chat_id'=>9999]),'rich send returns original ACK');
[$method,$payload]=$nativeWire[0];
requireSame('sendRichMessage',$method,'native method');
requireSame(1002,$payload['chat_id'],'explicit recipient cannot be overridden');
requireSame($rich,json_decode($payload['rich_message'],true),'native rich JSON preserves table and RTL');
requireSame($richKeys,json_decode($payload['reply_markup'],true),'native keyboard');
requireSame(['message_id'=>88],json_decode($payload['reply_parameters'],true),'native reply parameters');
parse_str(http_build_query($payload,'','&'),$form);
requireSame($rich,json_decode($form['rich_message'],true),'form contains one JSON parameter');
requireSame(false,array_key_exists('text',$payload)||array_key_exists('parse_mode',$payload),'not ordinary text');
$markdown=['markdown'=>'## Summary','is_rtl'=>false];
requireSame($ok,\AchBot\Telegram\Messages\editRichMessage($nativeRequest,1001,77,$markdown,$richKeys,1002,
    ['message_id'=>999]),'rich edit returns original ACK');
[$method,$payload]=$nativeWire[1];
requireSame('editMessageText',$method,'native rich edit method');
requireSame(77,$payload['message_id'],'exact edit target');
requireSame(1002,$payload['chat_id'],'exact edit recipient');
requireSame($markdown,json_decode($payload['rich_message'],true),'markdown survives unchanged');
$blocks=['blocks'=>[['type'=>'divider']]];
$draft=\AchBot\Telegram\Transport\richWirePayload(['chat_id'=>1002,'draft_id'=>1,'rich_message'=>$blocks]);
requireSame($blocks,json_decode($draft['rich_message'],true),'explicit blocks and draft');
$encoded=json_encode($rich,JSON_THROW_ON_ERROR);
requireSame($encoded,\AchBot\Telegram\Transport\richWirePayload(['rich_message'=>$encoded])['rich_message'],'already serialized JSON unchanged');
foreach ([[],['html'=>'a','markdown'=>'b']] as $invalid) {
    $rejected=false;
    try {\AchBot\Telegram\Transport\richWirePayload(['rich_message'=>$invalid]);}
    catch (InvalidArgumentException $e) {$rejected=$e->getMessage()==='telegram_rich_content_requires_one_format';}
    requireSame(true,$rejected,'native exclusive format contract');
}
if (class_exists(CURLFile::class)) {
    $upload=new CURLFile(__FILE__);
    $withMedia=['html'=>'<img src="tg://photo?id=fixture">','media'=>[['id'=>'fixture','media'=>['type'=>'photo','media'=>'attach://photo']]]];
    $multipart=\AchBot\Telegram\Transport\richWirePayload(['rich_message'=>$withMedia,'photo'=>$upload]);
    requireSame($upload,$multipart['photo'],'multipart attachment preserved');
    requireSame($withMedia,json_decode($multipart['rich_message'],true),'media reference preserved');
}

$optional=\AchBot\Telegram\Transport\richWirePayload([
    'rich_message'=>['html'=>'<p>fixture</p>','is_rtl'=>false],
    'reply_markup'=>null,'protect_content'=>true,'disable_notification'=>false,
    'message_thread_id'=>0,
]);
requireSame(false,array_key_exists('reply_markup',$optional),'omit unspecified native optional field');
requireSame(0,$optional['disable_notification'],'preserve explicit false on both wire paths');
requireSame(1,$optional['protect_content'],'preserve explicit true');
requireSame(0,$optional['message_thread_id'],'explicit zero is not omitted');
requireSame(false,json_decode($optional['rich_message'],true)['is_rtl'],'native inner JSON boolean unchanged');
$ordinary=['text'=>'plain','reply_markup'=>$richKeys];
requireSame($ordinary,\AchBot\Telegram\Transport\richWirePayload($ordinary),'ordinary serialization unchanged');

// Existing general callers can opt into the native array format without
// another message pipeline; reply/recipient/edit ownership is unchanged.
$nativeWire=[];
requireSame($ok,\AchBot\Telegram\Messages\sendMessage($nativeRequest,1001,$rich,$richKeys,'HTML',1002,88),'general send accepts rich content');
requireSame('sendRichMessage',$nativeWire[0][0],'general native dispatch');
requireSame($rich,json_decode($nativeWire[0][1]['rich_message'],true),'general rich body');
requireSame(['message_id'=>88],json_decode($nativeWire[0][1]['reply_parameters'],true),'general rich reply');
requireSame(false,array_key_exists('parse_mode',$nativeWire[0][1]),'legacy parse mode does not leak');
requireSame($ok,\AchBot\Telegram\Messages\editText($nativeRequest,1001,77,$rich,$richKeys,'HTML',1002),'general edit accepts rich content');
requireSame('editMessageText',$nativeWire[1][0],'general rich edit method');
requireSame(77,$nativeWire[1][1]['message_id'],'general exact target');
requireSame(false,array_key_exists('text',$nativeWire[1][1]),'rich edit has no competing ordinary body');
requireSame($ok,\AchBot\Telegram\Messages\sendRichMessageDraft($nativeRequest,1001,71,$blocks,1002,
    ['can_stop'=>true,'draft_id'=>99]),'native draft wrapper');
requireSame('sendRichMessageDraft',$nativeWire[2][0],'native draft method');
requireSame(71,$nativeWire[2][1]['draft_id'],'native draft identity');
requireSame(1,$nativeWire[2][1]['can_stop'],'native optional draft controls');
if (class_exists(CURLStringFile::class)) {
    $memoryUpload=new CURLStringFile('synthetic bytes','fixture.txt','text/plain');
    $payload=\AchBot\Telegram\Transport\richWirePayload(['rich_message'=>$rich,'file'=>$memoryUpload]);
    requireSame($memoryUpload,$payload['file'],'native in-memory attachment remains an upload');
    requireSame(true,\AchBot\Telegram\Transport\isUpload($memoryUpload),'native in-memory attachment selects multipart');
}

// Verify actual structured body locations, not lookalike callback_data keys
// or strings. Existing markup-only callers retain their retirement contract.
require_once dirname(__DIR__).'/src/Telegram/Conversation.php';
$button=['type'=>'button','button'=>['text'=>'QA','callback_data'=>'qa-action']];
$bodyCases=[
    [['type'=>'buttons','buttons'=>[$button['button']]]],
    [['type'=>'paragraph','text'=>['literal',['type'=>'bold','text'=>[$button]]]]],
    [['type'=>'table','cells'=>[[['text'=>$button]]]]],
    [['type'=>'details','summary'=>'Summary','blocks'=>[['type'=>'list','items'=>[
        ['label'=>'1','blocks'=>[['type'=>'blockquote','blocks'=>[['type'=>'paragraph','text'=>$button]]]]]
    ]]]]],
    [['type'=>'photo','caption'=>['text'=>$button]]],
    [['type'=>'table','cells'=>[],'caption'=>$button]],
    [['type'=>'pullquote','text'=>'Quote','credit'=>$button]],
    [['type'=>'expandable_blockquote','blocks'=>[],'credit'=>$button]],
    [['type'=>'collage','blocks'=>[],'caption'=>['text'=>'Caption','credit'=>$button]]],
    [['type'=>'details','summary'=>$button,'blocks'=>[]]],
];
$oldToken=$GLOBALS['botToken']??null;$GLOBALS['botToken']='7000000001:synthetic-only';
$baseUpdate=['callback_query'=>['data'=>'qa-action','from'=>['id'=>1001,'is_bot'=>false],
    'message'=>['message_id'=>77,'from'=>['id'=>7000000001,'is_bot'=>true],
        'chat'=>['id'=>1001,'type'=>'private']]]];
foreach ($bodyCases as $body) {
    $frame=$baseUpdate;
    $frame['callback_query']['message']['rich_message']=['blocks'=>$body,'is_rtl'=>true];
    $frame=json_decode(json_encode($frame,JSON_THROW_ON_ERROR));
    requireSame(true,\AchBot\Telegram\Conversation\verifiedCallback($frame,1001,77,true),'actual typed rich callback');
    requireSame(false,\AchBot\Telegram\Conversation\verifiedCallback($frame,1001,77),'existing markup-only proof unchanged');
    requireSame(false,\AchBot\Telegram\Conversation\verifiedCallback($frame,1002,77,true),'foreign rich actor denied');
    requireSame(false,\AchBot\Telegram\Conversation\verifiedCallback($frame,1001,78,true),'foreign rich message denied');
    $frame->callback_query->message->from->id=9999;
    requireSame(false,\AchBot\Telegram\Conversation\verifiedCallback($frame,1001,77,true),'foreign rich bot denied');
}
foreach ([
    [['type'=>'paragraph','text'=>'qa-action','callback_data'=>'qa-action']],
    [['type'=>'unknown','text'=>$button]],
    [['type'=>'paragraph','text'=>['type'=>'bold','callback_data'=>'qa-action']]],
    [['type'=>'buttons','buttons'=>[['text'=>'QA','disabled'=>[],'callback_data'=>'qa-action']]]],
    [['type'=>'photo','photo'=>['callback_data'=>'qa-action']]],
    [['type'=>'table','cells'=>[[['text'=>'qa-action','callback_data'=>'qa-action']]]]],
    [['type'=>'paragraph','text'=>'Text','credit'=>$button]],
    [['type'=>'details','summary'=>'Summary','blocks'=>[],'credit'=>$button]],
    [['type'=>'collage','blocks'=>[],'credit'=>$button]],
    [['type'=>'paragraph','text'=>['type'=>'custom_emoji','custom_emoji_id'=>'123','alternative_text'=>'X','text'=>$button]]],
    [['type'=>'buttons','buttons'=>[['text'=>'QA','url'=>'https://example.invalid','callback_data'=>'qa-action']]]],
] as $invalid) {
    $frame=$baseUpdate;
    $frame['callback_query']['message']['rich_message']=['blocks'=>$invalid];
    $frame=json_decode(json_encode($frame,JSON_THROW_ON_ERROR));
    requireSame(false,\AchBot\Telegram\Conversation\verifiedCallback($frame,1001,77,true),'lookalike body data never proves callback');
}
$frame=$baseUpdate;
$frame['callback_query']['message']['reply_markup']=['inline_keyboard'=>[[$button['button']]]];
$frame=json_decode(json_encode($frame,JSON_THROW_ON_ERROR));
requireSame(true,\AchBot\Telegram\Conversation\verifiedCallback($frame,1001,77),'ordinary inline ownership remains valid');
if ($oldToken===null) unset($GLOBALS['botToken']); else $GLOBALS['botToken']=$oldToken;
requireSame('🎁 ورود کد هدیه',achbotMessage('wallet_promotion.gift_menu'),'Owner-approved wallet gift entry label');
$previousPolicy=$GLOBALS['achbotTelegramPresentation']??null;
$GLOBALS['achbotTelegramPresentation']=presentationPolicy();
$payload=['chat_id'=>1002,'rich_message'=>$encoded,'reply_markup'=>json_encode($richKeys,JSON_THROW_ON_ERROR)];
$richDecorated=prepare('sendRichMessage',$payload);
requireSame($encoded,$richDecorated['rich_message'],'rich content not rewritten by regular HTML decoration');
requireSame('success',json_decode($richDecorated['reply_markup'],true)['inline_keyboard'][0][0]['style'],'shared keyboard decoration');
foreach ([null,(object)['ok'=>false,'error_code'=>429,'description'=>'Too Many Requests'],
          (object)['ok'=>false,'error_code'=>500,'description'=>'unknown']] as $unknown) {
    $calls=[];
    requireSame($unknown,dispatch('sendRichMessage',$payload,static function($value)use(&$calls,$unknown){
        $calls[]=$value;return $unknown;
    }),'rich uncertain response unchanged');
    requireSame(1,count($calls),'rich uncertainty never repeats');
}
$calls=[];
requireSame($ok,dispatch('sendRichMessage',$payload,static function($value)use(&$calls,$ok){
    $calls[]=$value;
    return count($calls)===1?(object)['ok'=>false,'error_code'=>400,'description'=>'button style invalid']:$ok;
}),'known optional decoration rejection');
requireSame([$richDecorated,$payload],$calls,'only original rich payload can be retried');
if ($previousPolicy===null) unset($GLOBALS['achbotTelegramPresentation']);
else $GLOBALS['achbotTelegramPresentation']=$previousPolicy;

// Exercise the actual staff projections without an installed bot or database.
require_once __DIR__.'/../src/Finance/PaymentPolicyEditor.php';
require_once __DIR__.'/../src/Broadcast/Storage.php';

$headers=['Value','Metric'];
foreach ([array_map(static fn($n)=>[(string)$n,'row-'.$n],range(1,510)),
    array_map(static fn($n)=>[(string)$n,str_repeat('آ',320).'<b>&-'.$n],range(1,130))] as $facts) {
    $pages=\AchBot\Presentation\AdminRich\tablePages('Fixture',$headers,$facts);
    requireSame(true,count($pages)>1,'staff list crosses native page boundary');
    $actual=[];
    foreach ($pages as $page) {
        requireSame(true,$page['is_rtl'],'staff list RTL');
        requireSame(true,$page['skip_entity_detection'],'staff list literal content');
        requireSame('Fixture',$page['blocks'][0]['text'],'staff list repeated heading');
        $rows=$page['blocks'][1]['cells'];
        requireSame($headers,array_column(array_shift($rows),'text'),'staff list repeated header');
        foreach ($rows as $row) {
            $actual[]=array_column($row,'text');
        }
    }
    requireSame($facts,$actual,'staff list pagination retains every ordered literal fact');
}
$ids=[8001,8013,8002,8004,8003,8005,8006,8007,8008,8009,8010,8011];
$leaf=['kind'=>'customer','args'=>['kind'=>'users','ids'=>$ids]];
$entries=[];
foreach (range(1,140) as $n) {
    $entries[]=['enabled'=>$n%2===1,'name'=>'Path-'.$n.' <b>& '.str_repeat('آ',170),'expression'=>$leaf];
}
$draft=['mandatory'=>[],'access'=>$entries];
$before=$draft;
$pages=achbotMethodPolicyEditorPreview(new mysqli(),$draft,[]);
requireSame(true,count($pages)>1,'payment policy preview crosses native page boundary');
requireSame($before,$draft,'payment projection never changes stored draft');
$actual=[];$names=[];$statuses=[];$summaries=[];
foreach ($pages as $page) {
    requireSame(true,\AchBot\Presentation\AdminRich\fits(...\AchBot\Presentation\AdminRich\cost($page)),'policy native budget');
    foreach ($page as $block) {
        if ($block['type']==='heading' && $block['size']===4) $statuses[$block['text']]=true;
        if ($block['type']!=='paragraph') continue;
        if (str_starts_with($block['text'],'Path-')) $names[]=$block['text'];
        if ($block['text']===achbotPaymentSelectedUserSummary($ids)) $summaries[]=$block['text'];
    }
}
requireSame(array_column($entries,'name'),$names,'all names retained in order and literal');
requireSame(count($entries),count($summaries),'all selected-ID summaries retained');
foreach ($entries as $i=>$entry)
    requireSame(true,isset($statuses[($i+1).' — '.achbotMessage($entry['enabled']?'method_policy.enabled':'method_policy.paused')]),'path identity and status retained');
// A complete multi-path exemption delta can exceed one native page.
$baseline=['mandatory'=>[],'access'=>[]];$after=[];$expectedRuns=[];
$separator=achbotMessage('payment.promotions.guide_separator');
foreach (range(1,140) as $n) {
    $oldIds=range(100000+$n*100,100011+$n*100);
    $newIds=range(200000+$n*100,200011+$n*100);
    $path=['id'=>'delta-'.$n,'name'=>'Delta-'.$n,'enabled'=>$n%2===0,
        'expression'=>['kind'=>'customer','args'=>['kind'=>'users','ids'=>$oldIds]]];
    $baseline['access'][]=$path;
    $path['enabled']=!$path['enabled'];$path['expression']['args']['ids']=$newIds;
    $after[]=$path;
    foreach ([$newIds,$oldIds] as $set) foreach (array_chunk($set,10) as $chunk)
        $expectedRuns[]=\AchBot\Presentation\Text\isolateLtr(implode($separator,$chunk));
}
$exemption=achbotMethodPolicyExemptionNew('wallet',$baseline,'list');
$exemption['draft']['access']=$after;
$unchanged=$exemption;
$changes=achbotMethodPolicyExemptionDeltas($exemption);
requireSame(140,count($changes),'complete delta keyed by path identity');
$frame=[\AchBot\Presentation\AdminRich\heading('Fixture')];
$deltaPages=achbotMethodPolicyExemptionDeltaPages($exemption,$frame,[]);
requireSame(true,count($deltaPages)>1,'multi-path delta paginates');
$actualRuns=[];$contexts=[];
foreach ($deltaPages as $page) {
    requireSame(true,\AchBot\Presentation\AdminRich\fits(...\AchBot\Presentation\AdminRich\cost([...$frame,...$page])),'delta page budget');
    foreach ($page as $block) {
        if ($block['type']!=='paragraph') continue;
        $text=$block['text'];
        if (str_starts_with($text,"\u{2066}")) $actualRuns[]=$text;
        if (str_contains($text,'Delta-')) $contexts[$text]=true;
    }
}
requireSame($expectedRuns,$actualRuns,'all added and removed IDs retained in complete delta');
requireSame(140,count($contexts),'each changed path has distinct before/after context');
requireSame($unchanged,$exemption,'delta projection never mutates editor');
$tree=['kind'=>'all','conditions'=>[$leaf,['kind'=>'any','conditions'=>[$leaf,$leaf]]]];
requireSame(array_replace($tree,['kind'=>'any']),achbotConditionTreeToggleCombination($tree),'shared group toggle preserves all children');
requireSame($tree,achbotConditionTreeToggleCombination(achbotConditionTreeToggleCombination($tree)),'shared group toggle round trip');
requireSame(achbotMessage('payment.customer_groups.group_all'),achbotConditionTreeCombinationLabel($tree),'shared current group label');
requireSame(achbotMessage('payment.customer_groups.group_any'),achbotConditionTreeCombinationLabel(achbotConditionTreeToggleCombination($tree)),'shared alternate group label');
foreach (['all','any'] as $kind) {
    requireSame(['kind'=>$kind,'conditions'=>[$leaf]],achbotConditionTreeMakeGroup($leaf,$kind),'explicit leaf conversion preserves existing condition');
    requireSame(['kind'=>$kind,'conditions'=>[]],achbotConditionTreeMakeGroup(['kind'=>'everyone'],$kind,true),'promotion placeholder group retains domain semantics');
}
requireSame(['all','any'],array_keys(achbotConditionTreeGroupChoices()),'both initial group choices exist');
$lines=achbotMethodPolicyEditorLines(new mysqli(),$tree,[]);
requireSame(achbotMessage('payment.promotions.group_all_help'),$lines[0],'root AND');
requireSame("\u{2066}2\u{2069} — ".achbotMessage('payment.promotions.group_any_help'),$lines[3],'nested OR');
requireSame("\u{2002}\u{2066}2.1\u{2069} — ".achbotMessage('payment.promotions.guide_users'),$lines[4],'nested stable coordinate and indent');
requireSame(achbotPaymentSelectedUserSummary($ids),$lines[5],'nested compact selected IDs');
$literalRun="\u{2066}8013، 8002\u{2069}";
requireSame($literalRun,\AchBot\Presentation\Text\isolateLtr('8013، 8002'),'complete numeric run is isolated');
requireSame("8013، 8002\n8001",\AchBot\Presentation\Text\copiedNumericRuns($literalRun."\n8001"),'copied ID run preserves order');
foreach (["12\u{2066}34\u{2069}56","\u{2066}12\u{2069}34","12\u{2066}34\u{2069}","\u{2066}12"] as $bad)
    requireSame($bad,\AchBot\Presentation\Text\copiedNumericRuns($bad),'malformed directional control does not concatenate IDs');

foreach ([0,1,15,16,49,50,497,498] as $n) {
    $rows=array_fill(0,$n,['12','ID']);
    $p=\AchBot\Presentation\AdminRich\tablePages('Fixture',$headers,$rows);
    requireSame($n===0?0:($n<=497?1:2),count($p),'native table row boundary '.$n);
    foreach ($p as $v) requireSame(true,\AchBot\Presentation\AdminRich\fits(...\AchBot\Presentation\AdminRich\cost($v['blocks'])),'table native budget');
}
// Mixed structured facts and paragraphs share the same budget and
// continuation heading; the table is not repeated or silently split.
$fact=\AchBot\Presentation\AdminRich\facts([['Fact','<literal> &']],'right');
$section=\AchBot\Presentation\AdminRich\heading('Mixed section');
$frame=[\AchBot\Presentation\AdminRich\pageIndicatorReserve()];
$mixed=\AchBot\Presentation\AdminRich\textPages([['intro'=>[$section],
    'items'=>[['intro'=>[],'lines'=>array_fill(0,497,'line')],
        ['intro'=>[],'blocks'=>[$fact]],['intro'=>[],'lines'=>['after']]]]],$frame);
requireSame(2,count($mixed),'mixed pagination respects reserved units');
requireSame([$section,$fact,\AchBot\Presentation\AdminRich\paragraph('after')],$mixed[1],'mixed continuation preserves native table and text order');
foreach ($mixed as $page) requireSame(true,\AchBot\Presentation\AdminRich\fits(...\AchBot\Presentation\AdminRich\cost([...$page,...$frame])),'mixed page budget');
$literal=str_repeat('آ🧪<>&',10000);
$pages=\AchBot\Presentation\AdminRich\textPages([['intro'=>[\AchBot\Presentation\AdminRich\heading('Section')],
    'items'=>[['intro'=>[\AchBot\Presentation\AdminRich\heading('Item')],'lines'=>[$literal]]]]]);
$joined='';
foreach ($pages as $p) {
    requireSame(true,\AchBot\Presentation\AdminRich\fits(...\AchBot\Presentation\AdminRich\cost($p)),'text native budget');
    requireSame('Section',$p[0]['text'],'continuation section');
    requireSame('Item',$p[1]['text'],'continuation item');
    foreach (array_slice($p,2) as $block) $joined.=$block['text'];
}
requireSame($literal,$joined,'native continuation retains every code point');
requireSame("2026-12-07\n03:40:12",\AchBot\Presentation\AdminRich\dateTime('2026-12-07 03:40:12'),'date and clock stable');
requireSame('—',\AchBot\Presentation\AdminRich\dateTime('—'),'unknown date stays unknown');

$guide=achbotPromotionReportFilterGuide();
requireSame(true,$guide['is_rtl'],'filter guide RTL');
requireSame(true,$guide['skip_entity_detection'],'filter guide literal content');
requireSame(['type'=>'code','text'=>'last=30'],$guide['blocks'][3]['cells'][1][1]['text'],'filter guide native code cell');
$report=achbotBroadcastOutcomeBlocks(['total'=>null,'downgraded'=>2,'counts'=>[
    'acknowledged'=>12,'pending'=>3,'sending'=>1,'deferred'=>2,'rejected'=>4,
    'unknown'=>5,'skipped'=>6,'cancelled'=>7]]);
requireSame(achbotMessage('broadcast.routes.outcome_total_unknown'),$report[1]['cells'][1][0]['text'],'legacy delivery total not invented');
requireSame(achbotMessage('broadcast.routes.outcome_legacy_note'),$report[3]['text'],'legacy uncertainty retained');
requireSame(achbotMessage('broadcast.routes.outcome_downgraded',['count'=>'2']),$report[4]['text'],'downgraded evidence retained');

echo json_encode(['status'=>'PASS','cases'=>$cases,'pass'=>true,
    'scope'=>'isolated-presentation-no-network','default_unchanged'=>true],
    JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR),"\n";
