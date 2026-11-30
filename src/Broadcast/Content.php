<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Telegram/Response.php';
require_once __DIR__.'/../Telegram/Presentation.php';

/** The same exact content transport for dispatch and private operator
 * preview. Only dispatch owns recipient claims, tracking links and ACK
 * evidence. The preview supplies no recipient keyboard. */
function achbotBroadcastSendContent(array $job,int $recipient,?string $keys=null): mixed {
    if ($job['type']==='text') return sendMessage($job['text_html'],$keys,'HTML',$recipient);
    if ($job['type']==='forwardall') return forwardmessage($recipient,$job['chat_id'],$job['message_id']);
    $media=match($job['type']) {
        'music'=>'audio','video'=>'video','voice'=>'voice','photo'=>'photo',
        default=>'document'
    };
    return bot('send'.ucfirst($media),[
        'chat_id'=>$recipient,$media=>$job['file_id'],'caption'=>$job['text_html'],
        'parse_mode'=>'HTML','reply_markup'=>$keys
    ]);
}

/** A positive identity-bound ACK is required before publishing approval
 * controls. No recipient evidence, tracking token or retry on unknown ACK. */
function achbotBroadcastPresentContent(array $job,int $actor): bool {
    try {
        $res=achbotBroadcastSendContent($job,$actor);
        return \AchBot\Telegram\Response\acknowledgedMessageIdentity($res,(string)$actor)!==null;
    } catch (Throwable $e) {
        error_log('achbot_broadcast_preview_content_unconfirmed actor='.$actor.' class='.get_class($e));
        return false;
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
