<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Telegram/Response.php';
require_once __DIR__.'/../Telegram/Presentation.php';
require_once __DIR__.'/Buttons.php';

function achbotBroadcastCopyCandidate(array $candidate): array {
    if (!in_array($candidate['kind']??null,['text','document','music','video','voice','photo','copyall'],true) ||
        !is_string($candidate['text']??null) || !is_string($candidate['html']??null))
        throw new DomainException('broadcast_copy_unavailable');
    return $candidate;
}
function achbotBroadcastCopyAvailable(array $job): bool {
    if ($job['type']!=='forwardall' || !is_string($job['copy_origin']??null)) return false;
    try {achbotBroadcastCopyCandidate(json_decode($job['copy_origin'],true,32,JSON_THROW_ON_ERROR));return true;}
    catch (Throwable $e) {return false;}
}
function achbotBroadcastIsCopy(array $job): bool {
    if ($job['type']==='forwardall') return false;
    return ($job['copy_origin']??null)==='{"mode":"copy"}';
}
function achbotBroadcastConvertCopyLocked(mysqli $db,int $actor,int $primary,int $id,string $revision): void {
    $job=achbotBroadcastExpectedDraftLocked($db,$actor,$primary,$id,$revision);
    if (!achbotBroadcastCopyAvailable($job)) throw new DomainException('broadcast_copy_unavailable');
    $copy=achbotBroadcastCopyCandidate(json_decode($job['copy_origin'],true,32,JSON_THROW_ON_ERROR));
    achbotBroadcastQuery($db,'UPDATE send_list SET type=?,text=?,text_html=?,copy_origin=?,draft_revision=? WHERE id=? AND state=0',
        [$copy['kind'],$copy['text'],$copy['html'],'{"mode":"copy"}',bin2hex(random_bytes(16)),$id]);
    if ($db->affected_rows!==1 || $db->warning_count!==0) throw new RuntimeException('broadcast_copy_write');
}
/** copyMessage returns MessageId, not Message. Its explicit target and
 * native positive integer ACK are the exact protocol evidence. Never
 * infer an ACK from a missing/ambiguous response or replay an unknown. */
function achbotBroadcastContentOutcome(array $job,$res,int $recipient): array {
    if (!achbotBroadcastIsCopy($job)) return \AchBot\Telegram\Response\messageDeliveryOutcome($res,(string)$recipient);
    $out=\AchBot\Telegram\Response\deliveryOutcome($res);
    $mid=$res->result->message_id??null;
    if ($out['result']==='acknowledged') {
        if (!is_int($mid) || $mid<=0 || isset($res->error_code) ||
            (isset($res->result->chat) && ($res->result->chat->id??null)!==$recipient))
            return ['result'=>'unknown','code'=>null,'retry_after'=>null,'ack'=>null];
        return $out+['ack'=>['chat_id'=>$recipient,'message_id'=>$mid]];
    }
    return $out+['ack'=>null];
}

/** The same exact content transport for dispatch and private operator
 * preview. Only dispatch owns recipient claims, tracking links and ACK
 * evidence. The preview uses the same layout without attribution tokens. */
function achbotBroadcastFormattingRejected($res): bool {
    if (\AchBot\Telegram\Response\deliveryOutcome($res)['code']!==400) return false;
    $description=strtolower((string)((array)$res)['description']);
    return str_contains($description,"can't parse entities") || str_contains($description,'custom emoji') ||
        str_contains($description,'custom_emoji') || str_contains($description,'unsupported start tag');
}

function achbotBroadcastSendContent(array $job,int $recipient,?string $keys=null,?string &$fidelity=null): mixed {
    $fidelity=null;
    if ($job['type']==='forwardall') return forwardmessage($recipient,$job['chat_id'],$job['message_id']);
    if (achbotBroadcastIsCopy($job))
        return bot('copyMessage',['chat_id'=>$recipient,'from_chat_id'=>(int)$job['chat_id'],
            'message_id'=>(int)$job['message_id'],'reply_markup'=>$keys]);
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
        $fidelity=null;
        $res=achbotBroadcastSendContent($job,$actor,achbotBroadcastButtonMarkup($job,(string)($GLOBALS['botUsername']??'')),$fidelity);
        $ack=achbotBroadcastContentOutcome($job,$res,$actor)['ack']??null;
        return $ack===null?null:$ack+['fidelity'=>$fidelity];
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
        $payload=['type'=>'forwardall','text'=>$preview,'chat'=>$message->chat->id,'message'=>$message->message_id];
        // Never reconstruct a protected source. Native copy is an explicit
        // alternative for an actual received, non-protected source only.
        if (($message->has_protected_content??false)!==true &&
            !isset($message->paid_media) && !isset($message->invoice) &&
            !isset($message->giveaway) && !isset($message->giveaway_winners) && !isset($message->widget)) {
            $kind=is_string($message->text??null)?'text':'copyall';
            foreach (['document'=>'document','audio'=>'music','photo'=>'photo','voice'=>'voice','video'=>'video','animation'=>'document'] as $field=>$type)
                if (isset($message->$field)) {$kind=$type;break;}
            $text=(string)($message->text??$message->caption??'');
            $payload['copy_origin']=['kind'=>$kind,'text'=>$text,
                'html'=>\AchBot\Telegram\Presentation\incomingHtml($text,(array)($message->entities??$message->caption_entities??[]))];
        }
        return $payload;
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

/** Validate captured input once, for both working and persisted content. */
function achbotBroadcastContentFields(array $payload): array {
    $type=$payload['type']??null;$text=$payload['text']??null;$html=$payload['html']??null;
    $file=$payload['file']??null;$chat=$payload['chat']??null;$message=$payload['message']??null;
    $copy=$type==='forwardall'?($payload['copy_origin']??null):null;
    if ($copy!==null) achbotBroadcastCopyCandidate($copy);
    if (!in_array($type,['text','forwardall','document','music','video','voice','photo'],true) || !is_string($text) ||
        ($type==='forwardall' && (!is_int($chat) || $chat===0 || !is_int($message) || $message<=0)) ||
        ($type!=='forwardall' && !is_string($html)) ||
        ($type==='text' && (trim($text)==='' || mb_strlen($text,'UTF-8')>4096)) ||
        (!in_array($type,['forwardall','text'],true) && (!is_string($file) || $file==='' || strlen($file)>500 || mb_strlen($text,'UTF-8')>1024)))
        throw new DomainException('broadcast_content_invalid');
    return ['type'=>$type,'text'=>$text,'text_html'=>$type==='forwardall'?null:$html,
        'file_id'=>in_array($type,['text','forwardall'],true)?null:$file,
        'chat_id'=>$type==='forwardall'?$chat:null,'message_id'=>$type==='forwardall'?$message:null,
        'copy_origin'=>$copy===null?null:achbotBroadcastSnapshotJson($copy)];
}
