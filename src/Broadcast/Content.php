<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Telegram/Response.php';
require_once __DIR__.'/../Telegram/Presentation.php';

/** The same exact content transport for dispatch and private operator
 * preview. Only dispatch owns recipient claims, tracking links and ACK
 * evidence. The preview supplies no recipient keyboard. */
function achbotBroadcastFormattingRejected($res): bool {
    if (\AchBot\Telegram\Response\deliveryOutcome($res)['code']!==400) return false;
    $description=strtolower((string)((array)$res)['description']);
    return str_contains($description,"can't parse entities") || str_contains($description,'custom emoji') ||
        str_contains($description,'custom_emoji') || str_contains($description,'unsupported start tag');
}

function achbotBroadcastSendContent(array $job,int $recipient,?string $keys=null,?string &$fidelity=null): mixed {
    $fidelity=null;
    if ($job['type']==='forwardall') return forwardmessage($recipient,$job['chat_id'],$job['message_id']);
    $media=match($job['type']) {
        'text'=>null,'music'=>'audio','video'=>'video','voice'=>'voice','photo'=>'photo',
        default=>'document'
    };
    $field=$media===null?'text':'caption';
    $method=$media===null?'sendMessage':'send'.ucfirst($media);
    $html=(string)$job['text_html'];
    $payload=['chat_id'=>$recipient,$field=>$html,'parse_mode'=>'HTML','reply_markup'=>$keys];
    if ($media!==null) $payload[$media]=$job['file_id'];
    $res=bot($method,$payload);
    if (!achbotBroadcastFormattingRejected($res)) return $res;
    $ordinary=preg_replace('~<tg-emoji emoji-id="[1-9][0-9]*">|</tg-emoji>~','',$html);
    if (is_string($ordinary) && $ordinary!==$html) {
        $payload[$field]=$ordinary;
        $res=bot($method,$payload);
        $fidelity='emoji';
        if (!achbotBroadcastFormattingRejected($res)) return $res;
    }
    $payload[$field]=is_string($job['text']??null)?$job['text']:html_entity_decode(strip_tags($html),ENT_QUOTES|ENT_HTML5,'UTF-8');
    unset($payload['parse_mode']);
    $fidelity='plain';
    return bot($method,$payload);
}

/** A positive identity-bound ACK is required before publishing approval
 * controls. No recipient evidence, tracking token or retry on unknown ACK. */
function achbotBroadcastPresentContent(array $job,int $actor): ?array {
    try {
        $res=achbotBroadcastSendContent($job,$actor);
        return \AchBot\Telegram\Response\acknowledgedMessageIdentity($res,(string)$actor);
    } catch (Throwable $e) {
        error_log('achbot_broadcast_preview_content_unconfirmed actor='.$actor.' class='.get_class($e));
        return null;
    }
}


/** Telegram adapter only: preserve the supported content shapes and entity
 * rendering used by the original broadcast composer. */
function achbotBroadcastIncomingPayload(object $message): array {
    if (\AchBot\Telegram\Response\isForwardedMessage($message)) {
        $preview=trim((string)($message->text??$message->caption??''));
        if (mb_strlen($preview,'UTF-8')>300)
            $preview=mb_substr($preview,0,300,'UTF-8').achbotMessage('broadcast.routes.broadcast_start.text.b4935894c8');
        return ['type'=>'forwardall','text'=>$preview,'chat'=>$message->chat->id,'message'=>$message->message_id];
    }
    $file=null;$type=null;
    foreach (['document'=>'document','audio'=>'music','photo'=>'photo','voice'=>'voice','video'=>'video'] as $field=>$kind) {
        $value=$message->$field??null;
        if ($field==='photo' && is_array($value)) $value=$value[2]??$value[1]??$value[0]??null;
        if (is_string($value->file_id??null)) {$file=$value->file_id;$type=$kind;break;}
    }
    if ($file!==null) {
        $caption=(string)($message->caption??'');
        return ['type'=>$type,'text'=>$caption,'file'=>$file,'html'=>\AchBot\Telegram\Presentation\incomingHtml($caption,(array)($message->caption_entities??[]))];
    }
    if (!is_string($message->text??null)) throw new DomainException('broadcast_content_invalid');
    return ['type'=>'text','text'=>$message->text,'html'=>\AchBot\Telegram\Presentation\incomingHtml($message->text,(array)($message->entities??[]))];
}
