<?php
/**
 * AchBot presentation helpers. No bootstrap, database or network effects.
 * Legacy coercions, strings and edge behavior are intentional in V1.
 */
namespace AchBot\Telegram\Markup;
require_once __DIR__ . '/../../messages/loader.php'; // ACHBOT_TEXT_CATALOG


function normalize($key){
    if ($key === null) return null;
    if (is_array($key)) return json_encode($key, JSON_UNESCAPED_UNICODE);
    return $key;
}

function inlineKeyboard(array $rows): string {
    return json_encode(['inline_keyboard' => $rows], JSON_UNESCAPED_UNICODE);
}


/** Native body callbacks are identified by their typed RichText/RichBlock
 * position, never by a recursive search for arbitrary callback_data keys.
 * The caller still verifies the authenticated sender, bot, chat and message
 * and owns authorization, current business state and content retirement.
 */
function richButtonHasCallback(mixed $button,string $action): bool {
    if (!is_object($button) || ($button->callback_data??null)!==$action) return false;
    // The native contract has exactly one action. Ambiguous/malformed
    // received button objects cannot establish a callback identity.
    foreach (['url','web_app','login_url','switch_inline_query',
        'switch_inline_query_current_chat','switch_inline_query_chosen_chat',
        'copy_text','disabled'] as $other)
        if (isset($button->$other)) return false;
    return true;
}

function richTextHasCallback(mixed $text,string $action): bool {
    if (is_array($text)) {
        foreach ($text as $part) if (richTextHasCallback($part,$action)) return true;
        return false;
    }
    if (!is_object($text)) return false;
    if (($text->type??null)==='button') return richButtonHasCallback($text->button??null,$action);
    if (in_array($text->type??null,[
        'bold','italic','underline','strikethrough','spoiler','date_time',
        'text_mention','subscript','superscript','marked','code',
        'url','email_address','phone_number','bank_card_number','ton_address',
        'mention','hashtag','cashtag','bot_command','anchor_link','reference','reference_link',
    ],true)) return richTextHasCallback($text->text??null,$action);
    return false;
}

function richBlocksHaveCallback(mixed $blocks,string $action): bool {
    if (!is_array($blocks)) return false;
    foreach ($blocks as $block) {
        if (!is_object($block)) continue;
        $type=$block->type??null;
        if ($type==='buttons') {
            foreach (is_array($block->buttons??null)?$block->buttons:[] as $button)
                if (richButtonHasCallback($button,$action)) return true;
        } elseif ($type==='table') {
            foreach (is_array($block->cells??null)?$block->cells:[] as $row)
                foreach (is_array($row)?$row:[] as $cell)
                    if (richTextHasCallback($cell->text??null,$action)) return true;
            if (richTextHasCallback($block->caption??null,$action)) return true;
        } elseif ($type==='list') {
            foreach (is_array($block->items??null)?$block->items:[] as $item)
                if (richBlocksHaveCallback($item->blocks??null,$action)) return true;
        } elseif (in_array($type,['details','blockquote','expandable_blockquote','collage','slideshow'],true)) {
            if ($type==='details' && richTextHasCallback($block->summary??null,$action)) return true;
            if (richBlocksHaveCallback($block->blocks??null,$action)) return true;
        } elseif (in_array($type,['paragraph','heading','pre','footer','pullquote'],true)) {
            if (richTextHasCallback($block->text??null,$action)) return true;
        }
        // Only quotation blocks have a top-level RichText credit.
        if (in_array($type,['blockquote','expandable_blockquote','pullquote'],true) &&
            richTextHasCallback($block->credit??null,$action)) return true;
        if (in_array($type,['collage','slideshow','map','animation','audio','document','photo','video','voice_note'],true)) {
            $caption=$block->caption??null;
            if (richTextHasCallback($caption->text??null,$action) ||
                richTextHasCallback($caption->credit??null,$action)) return true;
        }
    }
    return false;
}

function richMessageHasCallback(mixed $rich,string $action): bool {
    return is_object($rich) && richBlocksHaveCallback($rich->blocks??null,$action);
}
