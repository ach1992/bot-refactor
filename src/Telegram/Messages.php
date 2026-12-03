<?php
/**
 * AchBot Telegram boundary. Dependencies and request context are explicit.
 * Preserve legacy payloads, transport policies, return values and diagnostics.
 */
namespace AchBot\Telegram\Messages;

use CURLFile;

require_once __DIR__ . '/Response.php';
require_once __DIR__ . '/Markup.php';
require_once __DIR__ . '/Transport.php';

function sendMessage(callable $request, $from_id, $txt, $key = null, $parse ="HTML", $ci= null, $msg = null){
    if (is_array($txt)) {
        $options=$msg===null?[]:['reply_parameters'=>['message_id'=>$msg]];
        return sendRichMessage($request,$from_id,$txt,$key,$ci,$options);
    }
    $ci = $ci ?? $from_id;

    $payload = [
        'chat_id' => $ci,
        'text' => $txt,
        'reply_to_message_id' => $msg,
        'reply_markup' => \AchBot\Telegram\Markup\normalize($key),
    ];

    if ($parse !== null) {
        $payload['parse_mode'] = $parse;
    }

    $res = $request('sendMessage', $payload);

    if ($parse !== null && \AchBot\Telegram\Response\deliveryOutcome($res)['code'] === 400) {
        if (str_contains(((array)$res)['description'], "can't parse entities")) {
            unset($payload['parse_mode']);
            $res = $request('sendMessage', $payload);
        }
    }

    return $res;
}

/** Explicit native Rich Messages use the existing request/response boundary.
 * Extra options are native Bot API fields (including multipart CURLFile
 * attachments). The caller owns the content and exact recipient/target.
 */
function sendRichMessage(callable $request,$from_id,array $rich,$key=null,$ci=null,array $options=[]) {
    return $request('sendRichMessage',[
        'chat_id'=>$ci??$from_id,
        'rich_message'=>$rich,
        'reply_markup'=>\AchBot\Telegram\Markup\normalize($key),
    ]+$options);
}

function editRichMessage(callable $request,$from_id,$msgId,array $rich,$key=null,$ci=null,array $options=[]) {
    return $request('editMessageText',[
        'chat_id'=>$ci??$from_id,
        'message_id'=>$msgId,
        'rich_message'=>$rich,
        'reply_markup'=>\AchBot\Telegram\Markup\normalize($key),
    ]+$options);
}

/** A draft is a temporary native preview; its ACK is not a sent Message. */
function sendRichMessageDraft(callable $request,$from_id,$draftId,array $rich,$ci=null,array $options=[]) {
    return $request('sendRichMessageDraft',[
        'chat_id'=>$ci??$from_id,'draft_id'=>$draftId,'rich_message'=>$rich,
    ]+$options);
}

function sendDocument(callable $fileRequest, $from_id, $filePath, $caption = "", $ci = null){
    $response=sendDocumentResult($fileRequest,$from_id,$filePath,$caption,$ci);
    return is_array($response) && isset($response['ok']) && $response['ok'] === true;
}

function sendDocumentResult(callable $fileRequest,$from_id,$filePath,$caption="",$ci=null) {
    $ci = $ci ?? $from_id;
    if (!file_exists($filePath)) return false;
    return $fileRequest('sendDocument', [
        'chat_id' => $ci,
        'caption' => $caption,
        'document' => new CURLFile(realpath($filePath))
    ]);
}

function answerCallbackQuery(callable $request, $callbackId, $text = "", $show_alert = false) {
    if (!is_string($callbackId) || $callbackId==='') return null;
    return $request('answerCallbackQuery',[
        'callback_query_id'=>$callbackId,
        'text'=>$text,
        'show_alert'=>$show_alert
    ]);
}

/**
 * Request-local acknowledgement for authenticated Telegram callbacks.
 * Existing explicit answers (including alerts and uncertain attempts) own
 * their result. An ordinary edit/send route needs an empty answer only if
 * it finished without attempting one. This is never settlement evidence.
 */
final class CallbackAnswerFallback {
    private bool $attempted = false;

    private function __construct(private readonly string $id) {}

    public static function forId(mixed $id): ?self {
        return is_string($id) && $id !== '' ? new self($id) : null;
    }

    public function observe(mixed $method, mixed $payload): void {
        if ($method === 'answerCallbackQuery' && is_array($payload) &&
            ($payload['callback_query_id'] ?? null) === $this->id)
            $this->attempted = true;
    }

    public function finish(callable $request, ?array $lastError = null): void {
        if ($this->attempted || in_array($lastError['type'] ?? null,
            [E_ERROR,E_PARSE,E_CORE_ERROR,E_COMPILE_ERROR,E_USER_ERROR,E_RECOVERABLE_ERROR],true))
            return;
        // An ambiguous response cannot justify a repeated answer.
        $this->attempted = true;
        try {
            $result = answerCallbackQuery($request,$this->id);
            if (\AchBot\Telegram\Response\deliveryOutcome($result)['result'] !== 'acknowledged')
                error_log('achbot_callback_answer_unconfirmed');
        } catch (\Throwable $ignored) {
            error_log('achbot_callback_answer_unconfirmed');
        }
    }
}

function editKeys(callable $request, $from_id, $message_id, $keys = null, $msgId = null, $ci = null){
    $ci = $ci??$from_id;
    $msgId = $msgId??$message_id;

    return $request('editMessageReplyMarkup',[
		'chat_id' => $ci,
		'message_id' => $msgId,
		'reply_markup' => $keys
    ]);
}

function editText(callable $request, $from_id, $msgId, $txt, $key = null, $parse = 'HTML', $ci = null) {
    if (is_array($txt)) return editRichMessage($request,$from_id,$msgId,$txt,$key,$ci);
    $ci = $ci??$from_id;

    return $request('editMessageText', [
        'chat_id' => $ci,
        'message_id' => $msgId,
        'text' => $txt,
        'parse_mode' => $parse,
        'reply_markup' =>  $key
    ]);
}

function deleteMessage(callable $request, $from_id, $message_id, $msg = null, $chat_id = null){
    $msg = $msg??$message_id;
    $chat_id = $chat_id??$from_id;

    return $request('deleteMessage',[
        'chat_id'=>$chat_id,
        'message_id'=>$msg
        ]);
}

function sendAction(callable $request, $from_id, $action, $ci= null){
    $ci = $ci??$from_id;

    return $request('sendChatAction',[
        'chat_id'=>$ci,
        'action'=>$action
    ]);
}

function forwardMessage(callable $request, $tochatId, $fromchatId, $message_id){
    return $request('forwardMessage',[
        'chat_id'=>$tochatId,
        'from_chat_id'=>$fromchatId,
        'message_id'=>$message_id
    ]);
}

function pinOne(callable $request, $chatId, $messageId){
    return $request('pinChatMessage', [
        'chat_id' => $chatId,
        'message_id' => $messageId,
        'disable_notification' => true
    ]);
}

function unpinOne(callable $request, $chatId, $messageId){
    // Telegram's omitted message_id unpins the latest pinned message,
    // potentially an unrelated one. Never broaden the exact target.
    return $request('unpinChatMessage', [
        'chat_id' => $chatId,
        'message_id' => $messageId
    ]);
}

function deleteOne(callable $request, $chatId, $messageId){
    return $request('deleteMessage', [
        'chat_id' => $chatId,
        'message_id' => $messageId
    ]);
}

function sendPhoto(callable $request, $from_id, $photo, $caption = null, $keyboard = null, $parse = "HTML", $ci = null, $replyTo = null){
    $ci = $ci ?? $from_id;

    $data = [
        'chat_id' => $ci,
        'caption' => $caption,
        'reply_markup' => \AchBot\Telegram\Markup\normalize($keyboard),
        'photo' => $photo,
        'parse_mode' => $parse
    ];

    if($replyTo != null){
        $data['reply_to_message_id'] = $replyTo;
        $data['allow_sending_without_reply'] = true;
    }

    $res = $request('sendPhoto', $data);

    if ($parse !== null && \AchBot\Telegram\Response\deliveryOutcome($res)['code'] === 400) {
        if (str_contains(((array)$res)['description'], "can't parse entities")) {
            unset($data['parse_mode']);
            $res = $request('sendPhoto', $data);
        }
    }

    return $res;
}

function getFileUrl(callable $request, $botToken, $fileid){

    $r = $request('getFile', [
        'file_id' => $fileid
    ]);

    if(!$r || !isset($r->ok) || $r->ok !== true) return null;

    $filePath = $r->result->file_path ?? null;
    if(!$filePath) return null;

    return \AchBot\Telegram\Transport\endpointUrl($botToken,$filePath,true);
}

function alert(callable $request, $callbackId, $txt, $type = false, $callid = null){
    return answerCallbackQuery($request,$callid??$callbackId,$txt,$type);
}
