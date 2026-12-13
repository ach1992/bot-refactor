<?php
declare(strict_types=1);
namespace AchBot\Telegram\Conversation;
require_once __DIR__.'/Response.php';

/** A signed private update identifies the actual actor and conversation.
 * Never treat callback message text as a new human-authored message. */
function source($update,int $actor,bool $callback): ?object {
    if ($actor<=0 || !is_object($update)) return null;
    if ($callback) {
        if (isset($update->message)) return null;
        $frame=$update->callback_query??null;
        $message=$frame->message??null;$sender=$frame->from??null;
        if (!is_string($frame->data??null)) return null;
    } else {
        if (isset($update->callback_query)) return null;
        $message=$update->message??null;$sender=$message->from??null;
    }
    if (!is_object($message) || !is_object($sender) ||
        ($sender->is_bot??false)===true || ($sender->id??null)!==$actor ||
        ($message->chat->type??null)!=='private' ||
        ($message->chat->id??null)!==$actor ||
        !is_int($message->message_id??null) || $message->message_id<=0) return null;
    return $message;
}

/** A Telegram callback does not by itself establish that its data still
 * exists on the bot's message. Recover unknown registrations only when
 * the actual bot identity and the exact original keyboard prove it. */
function verifiedCallback($update,int $actor,int $message,bool $richContent=false): bool {
    $source=source($update,$actor,true);
    $botId=explode(':',(string)($GLOBALS['botToken']??''),2)[0];
    if (!$source || $source->message_id!==$message || preg_match('/\A[0-9]+\z/D',$botId)!==1 ||
        ($source->from->is_bot??false)!==true || (string)($source->from->id??'')!==$botId) return false;
    $action=$update->callback_query->data;
    foreach ($source->reply_markup->inline_keyboard??[] as $buttons) foreach ($buttons as $button)
        if (($button->callback_data??null)===$action) return true;
    // Body buttons survive markup-only retirement. A Rich Message route
    // explicitly owns that content/control lifecycle before enabling proof.
    if (!$richContent) return false;
    require_once __DIR__.'/Markup.php';
    return \AchBot\Telegram\Markup\richMessageHasCallback($source->rich_message??null,$action);
}

/** Recognize the existing explicit Home/shortcut actions before an ordinary
 * configuration editor can consume them as a credential or field value. */
function homeRequested($update,int $actor): bool {
    $callback=isset($update->callback_query);
    $message=source($update,$actor,$callback);
    if (!$message) return false;
    if ($callback) {
        $data=$update->callback_query->data;
        if (in_array($data,['mainMenu','navHome','evidenceHome'],true) ||
            preg_match('/^ph_[A-Za-z0-9_-]{1,50}$/D',$data)) return true;
    } else {
        $text=$message->text??null;
        if (is_string($text) && (preg_match('~^/[Ss]tart(?:@[A-Za-z0-9_]{1,32})?(?:\s|$)~D',$text) ||
            $text===\achbotMessage('legacy_buttons.back_to_main'))) return true;
    }
    require_once __DIR__.'/UserProfile.php';
    return \achbotCustomerShortcut($update,$actor)!==null;
}

/** Only a complete, exact acknowledged Telegram response identifies a
 * disposable new message. Missing response data is not proof of delivery. */
function acknowledgedMessage($response,int $actor): ?int {
    if ($actor<=0) return null;
    return \AchBot\Telegram\Response\acknowledgedMessageIdentity($response,(string)$actor)['message_id']??null;
}

/** Edit the exact caller-classified transient text screen. Unknown outcome,
 * no-op and rate-limit responses do not trigger another send. */
function replaceTransient(int $actor,int $message,string|array $text,string $keys,bool $retireRejectedControls=false): ?int {
    return replaceTransientResult($actor,$message,$text,$keys,$retireRejectedControls)['message_id'];
}

/** Preserve the original edit outcome even when replacement delivery is
 * unknown. Ownership-sensitive callers must distinguish proven nonapplication
 * from uncertainty; other callers retain the existing nullable-ID contract.
 * @return array{message_id:?int,edit_outcome:array}
 */
function replaceTransientResult(int $actor,int $message,string|array $text,string $keys,bool $retireRejectedControls=false,?callable $bind=null): array {
    try {$result=\editText($message,$text,$keys,'HTML',$actor);} catch (\Throwable $ignored) {$result=null;}
    $outcome=\AchBot\Telegram\Response\messageDeliveryOutcome($result,(string)$actor,$message);
    $report=['message_id'=>null,'edit_outcome'=>$outcome];
    if ($outcome['result']==='acknowledged') {
        if ($bind!==null && !$bind($message)) return $report;
        $report['message_id']=$message;
        return $report;
    }
    // Only the caller retiring an exact owned original may opt into this
    // cleanup. Never clear an ambiguously edited message: it may be Home.
    $clear=$retireRejectedControls && $outcome['result']==='rejected' && $outcome['code']===400 &&
        ($outcome['reason']??null)!=='followup_edit_target_missing';
    $id=null;
    if (canReplaceRejectedEdit($result)) {
        try {$replacement=\sendMessage($text,$keys,'HTML',$actor);} catch (\Throwable $ignored) {$replacement=null;}
        $id=acknowledgedMessage($replacement,$actor);
        if ($id===$message) return $report;
        if (\AchBot\Telegram\Response\deliveryOutcome($replacement)['code']===429) return $report;
        if ($id!==null) {
            // A bound editor must own the replacement before any old-target
            // retirement. A valid Telegram ACK alone is not that ownership.
            if ($bind!==null && !$bind($id)) return $report;
            try {$deleted=\delMessage($message,$actor);} catch (\Throwable $ignored) {$deleted=null;}
            $deletion=\AchBot\Telegram\Response\deliveryOutcome($deleted);
            if (($deletion['result']==='acknowledged' && ($deleted->result??null)===true) ||
                ($deletion['code']===400 && str_contains(strtolower((string)$deleted->description),'message to delete not found')) ||
                $deletion['code']===429) {
                $report['message_id']=$id;
                return $report;
            }
        }
    }
    if ($clear) {
        try {\bot('editMessageReplyMarkup',['chat_id'=>$actor,'message_id'=>$message,'reply_markup'=>\inlineKeyboard([])]);}
        catch (\Throwable $ignored) {}
    }
    $report['message_id']=$id;
    return $report;
}

/** Only target-specific rejection warrants a new transient screen.
 * A malformed text/markup, 429, or ambiguous transport cannot. */
function canReplaceRejectedEdit($response): bool {
    return \AchBot\Telegram\Response\editTargetFailure($response)!==null;
}

function referralSettingEditor(string $step): ?array {
    if (preg_match('/^(editInviteAmount|editInviteBannerText)_([1-9][0-9]*)$/D',$step,$m)!==1) return null;
    return ['action'=>$m[1],'source'=>(int)$m[2]];
}
/** Current receipt steps carry the opening sequence independently of the
 * prompt ACK. The installed four-field format remains readable. */
function receiptEditor(string $step): ?array {
    if (!preg_match('/\Areceipt:([A-Za-z0-9_-]{1,50}):([a-f0-9]{16}):(?:(\d+):(\d+):)?([0-9]+)\z/D',$step,$m)) return null;
    return ['hash'=>$m[1],'generation'=>$m[2],'prompt'=>(int)$m[5],
        'update'=>(int)$m[3],'opened_at'=>(int)$m[4]];
}

/** The editor generation records the authenticated opening update and its
 * local admission time. A delayed older update may see the NEW actor row,
 * so a row CAS alone does not establish input ownership. */
function editorOpeningGeneration(array $cached): ?array {
    $step=(string)($cached['step']??'');
    if (preg_match('/\AachbotWalletGift(?:Opening)?:([1-9][0-9]*):([1-9][0-9]*):([1-9][0-9]*)\z/D',$step,$gift))
        return ['update'=>(int)$gift[1],'opened_at'=>(int)$gift[2]];
    $receipt=receiptEditor($step);
    if ($receipt && $receipt['update']>0 && $receipt['opened_at']>0)
        return ['update'=>$receipt['update'],'opened_at'=>$receipt['opened_at']];
    if (preg_match('/\A(?:phoneCheckout|phoneProfile|phoneRuleEdit|paymentPolicyEdit|promoEdit|broadcastCompose|discountCheckout_[1-9][0-9]*|discountArchive[1-9][0-9]*|grantDiscountUser[1-9][0-9]*)\z/D',$step)) {
        $token=json_decode((string)($cached['temp']??''),true);
        if (is_int($token['update']??null) && $token['update']>0 &&
            is_int($token['opened_at']??null) && $token['opened_at']>0)
            return ['update'=>$token['update'],'opened_at'=>$token['opened_at']];
    }
    if (isBroadcastNavigationStep($step)) {
        $token=json_decode((string)($cached['temp']??''),true);
        if (is_array($token) && is_array($token['broadcast_origin']??null) &&
            is_int($token['update']??null) && $token['update']>0 &&
            is_int($token['opened_at']??null) && $token['opened_at']>0 &&
            (!isset($token['prompt']) || (is_int($token['prompt']) && $token['prompt']>0))) {
            $generation=['update'=>$token['update'],'opened_at'=>$token['opened_at']];
            if (isset($token['prompt'])) $generation['prompt']=$token['prompt'];
            return $generation;
        }
    }
    if (!referralSettingEditor($step) && $step!=='stats_exclusions_input' && !preg_match('/\AautoRenewThreshold_(?:hours|volume)\z/D',$step) && !preg_match('/\AstorageInput_[adsvib]_(?:-|[a-f0-9]{32})\z/D',$step) && !preg_match('/\A(?:broadcastCleanupDate_[12]|broadcastAutoInput_(?:date|period|grace|cooldown|track|attribute)_[1-9][0-9]*_[a-f0-9]{16}|broadcastCtaInput_[1-9][0-9]*_[a-f0-9]{16}_[0-9]+_(?:buy|subs|wallet|referral|url|label|link)|bc_edit_[1-9][0-9]*(?:_(?:buy|none))?|s2a_msg_[1-9][0-9]*(?:_[a-f0-9]{16})?|broadcastDraftTitle_[1-9][0-9]*_[a-f0-9]{16}|s2a_title_(?:all|has|none|agents|seg_[1-9][0-9]*))\z/D',$step)) return null;
    $pattern=isBroadcastInlineEditor($step)?'/^([1-9][0-9]*):([1-9][0-9]*)(?::([1-9][0-9]*))?$/D':'/^([1-9][0-9]*):([1-9][0-9]*)$/D';
    if (preg_match($pattern,(string)($cached['temp']??''),$m)!==1) return null;
    $generation=['update'=>(int)$m[1],'opened_at'=>(int)$m[2]];
    if (isset($m[3])) $generation['prompt']=(int)$m[3];
    return $generation;
}
function isBroadcastNavigationStep(string $step): bool {
    return preg_match('/\A(?:broadcastBrowse\z|broadcastListSearch\z|broadcastAutoInput_|broadcastCtaInput_|broadcastDraftTitle_|s2a_title_|s2a_msg_|bc_edit_)/D',$step)===1;
}
function isBroadcastInlineEditor(string $step): bool {
    return preg_match('/\A(?:storageInput_|broadcastCleanupDate_[12]|broadcastAutoInput_|broadcastCtaInput_|broadcastDraftTitle_|s2a_title_|s2a_msg_)/D',$step)===1;
}

/** A callback can open an inline Broadcast editor, or navigate away from
 * the same source card while another request opens it. Use the actual
 * source keyboard to include those sibling actions, not every staff action.
 */
function broadcastProjectionEntry(string $action): bool {
    return str_starts_with($action,'gr|p') || str_starts_with($action,'pv_') || $action==='phone_profile' || isBroadcastInlineEditor($action) || str_starts_with($action,'st|e|') ||
        preg_match('/\A(?:chooseSendGroup_|broadcastDraftContent_|broadcastCtaOpen_|broadcastRootMarketing\z|broadcastStart\z|broadcastAutoEdit_|broadcastAutoCopy_|broadcastCopyDispatch_|broadcastAutoRule_|broadcastAutoList_|broadcastAutoArchived_|broadcastRuleContent_|broadcastViewContent_|broadcastAutoDrafts_|broadcastDraftReturn_|broadcastW_|broadcastListSearch_|broadcastHistory_|broadcastCurrent_|broadcastDispatch_|broadcastMarketingList_|promoDO_|promoDepReturn_)/D',$action)===1;
}

function broadcastProjectionApplies(array $row,int $actor,$update): bool {
    $cb=isset($update->callback_query);
    $frame=source($update,$actor,$cb);
    if (!$frame) return false;
    if (in_array($row['step']??null,['phoneCheckout','phoneProfile','phoneRuleEdit','paymentPolicyEdit','broadcastBrowse','broadcastCompose','broadcastListSearch'],true) || isBroadcastInlineEditor((string)($row['step']??''))) return true;
    if (!$cb) return false;
    if (broadcastProjectionEntry($update->callback_query->data)) return true;
    if (!verifiedCallback($update,$actor,$frame->message_id)) return false;
    foreach ($frame->reply_markup->inline_keyboard??[] as $buttons)
        foreach ($buttons as $button)
            if (is_string($button->callback_data??null) && broadcastProjectionEntry($button->callback_data)) return true;
    return false;
}

/** Shared actor-editor presentation serialization (originally Broadcast),
 * not a business authorization
 * or row lock. Use the installation's existing DB lock-wait policy. */
function broadcastProjectionLeaseName(\mysqli $db,int $actor): string {
    require_once __DIR__.'/../Panel/ProviderStorage.php';
    $schema=\achbotProviderRow($db,'SELECT DATABASE() AS db')['db']??null;
    if ($actor<=0 || !is_string($schema) || $schema==='') throw new \LogicException('broadcast_projection_identity');
    return 'achbot-bcp-'.substr(hash('sha256',$schema),0,24).'-'.$actor;
}
function ownsBroadcastProjection(\mysqli $db,int $actor): bool {
    $name=broadcastProjectionLeaseName($db,$actor);
    return (int)(\achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS owned','s',[$name])['owned']??0)===1;
}

/** Admit every authoritative actor snapshot before it can drive an
 * authenticated webhook route: initial bootstrap and later registration
 * or subsequent registration reads. Include openings and all updates that can
 * consume the active inline editor (Home/Back/Cancel and typed input).
 * Refresh under the existing session lease, never a row transaction.
 * Re-admission by the owning session does not acquire another lock
 * reference or register another shutdown release. Independent actors
 * and unrelated messages with no editor/entry remain independent.
 */
function guardBroadcastProjection(\mysqli $db,int $actor,array $row,$update): ?array {
    if (!broadcastProjectionApplies($row,$actor,$update)) return $row;
    $owned=ownsBroadcastProjection($db,$actor);
    if ((int)(\achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']??1)!==0)
        throw new \LogicException('broadcast_projection_requires_autocommit');
    if (!$owned) {
        $name=broadcastProjectionLeaseName($db,$actor);
        $held=\achbotProviderRow($db,'SELECT GET_LOCK(?,@@session.lock_wait_timeout) AS acquired','s',[$name]);
        if ((int)($held['acquired']??0)!==1) throw new \RuntimeException('broadcast_projection_unavailable');
        // PHP request shutdown also covers legacy route return/exit. The
        // nonpersistent DB session releases the lease on connection loss.
        register_shutdown_function(static function()use($db,$name,$actor):void {
            try {\achbotProviderRow($db,'SELECT RELEASE_LOCK(?) AS released','s',[$name]);}
            catch (\Throwable $e) {error_log('achbot_broadcast_projection_release_unconfirmed actor='.$actor.' class='.get_class($e));}
        });
    }
    $current=\achbotProviderRow($db,'SELECT * FROM users WHERE userid=?','i',[$actor])??[];
    $prompt=broadcastEditorPrompt($current);
    if ($prompt!==null && isset($update->callback_query) &&
        ($update->callback_query->message->message_id??null)===$prompt &&
        !editorAcceptsUpdate($current,$actor,$update)) {
        // A delayed callback must not repaint the newer bound prompt,
        // including through a stale-editor validation/error screen.
        return null;
    }
    return $current;
}

/** The same webhook failure/stale-admission contract at bootstrap and
 * after local registration writes have returned to autocommit. */
function adoptWebhookActorSnapshot(\mysqli $db,int $actor,array $row,$update): ?array {
    try {return guardBroadcastProjection($db,$actor,$row,$update);}
    catch (\Throwable $e) {
        error_log('achbot_broadcast_projection_unavailable actor='.$actor.' class='.get_class($e));
        http_response_code(503);
        return null;
    }
}

function broadcastEditorPrompt(array $row): ?int {
    if (!isBroadcastInlineEditor((string)($row['step']??''))) return null;
    return editorOpeningGeneration($row)['prompt']??null;
}
/** Only an exact bot-owned transient message, never arbitrary historical
 * evidence, is supplied by the owning route. Do not retry ambiguous edits. */
function retireTransientControls(int $actor,int $message): void {
    if ($actor<=0 || $message<=0) return;
    try {
        $res=\bot('editMessageReplyMarkup',['chat_id'=>$actor,'message_id'=>$message,'reply_markup'=>'{"inline_keyboard":[]}']);
        $outcome=\AchBot\Telegram\Response\messageDeliveryOutcome($res,(string)$actor,$message);
        if ($outcome['result']!=='acknowledged' && ($outcome['reason']??null)!=='followup_edit_target_missing')
            error_log('achbot_transient_controls_unconfirmed actor='.$actor.' message_id='.$message);
    } catch (\Throwable $e) {error_log('achbot_transient_controls_unconfirmed actor='.$actor.' message_id='.$message.' class='.get_class($e));}
}
function updateAfterOpening(array $generation,$updateId,$eventTime): bool {
    if (!is_int($updateId) || $updateId<=0) return false;
    if ($updateId>$generation['update']) return true;
    // Telegram may restart update IDs after a week without updates; a queued
    // opening update can be delivered up to 24 hours late. A lower ID can
    // therefore be new after that minimum interval, not an editor expiry.
    // For typed input use Telegram's own message date, not processing time.
    // https://core.telegram.org/bots/api#update
    return is_int($eventTime) && $eventTime >= $generation['opened_at'] + (7-1)*86400;
}
/**
 * Only generation-bearing editors require a newer authenticated event.
 * Other editors retain their existing ownership rules; a malformed
 * generation can still be abandoned but cannot authorize a protected save.
 */
function editorAcceptsUpdate(array $row,int $actor,$update): bool {
    $generation=editorOpeningGeneration($row);
    if ($generation===null) return true;
    $callback=isset($update->callback_query);
    $message=source($update,$actor,$callback);
    return $message!==null &&
        updateAfterOpening($generation,$update->update_id??null,$callback?time():($message->date??null));
}

/** A dedicated route which has already authenticated its callback source
 * may use the same generation decision while holding its own actor lock. */
function editorAcceptsSequence(array $row,$updateId,$eventTime): bool {
    $generation=editorOpeningGeneration($row);
    return $generation===null || updateAfterOpening($generation,$updateId,$eventTime);
}

/** Shared editor ownership for ordinary local draft transitions. The actor
 * row is also the serialization boundary of stronger financial/Native
 * editors. Their protected states remain owned by their dedicated routes. */
function lockEditor(\mysqli $db,int $actor,array $cached): array {
    if ($actor<=0 || (int)($cached['id']??0)<=0 ||
        (int)($cached['userid']??0)!==$actor || !is_string($cached['step']??null))
        throw new \DomainException('conversation_actor_unverified');
    require_once __DIR__.'/../Panel/ProviderStorage.php';
    $s=\achbotProviderStatement($db,'SELECT * FROM users FORCE INDEX (idx_users_userid_v1) WHERE userid=? LIMIT 2 FOR UPDATE','i',[$actor]);
    $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
    $row=$rows[0]??[];
    if (count($rows)!==1 || (int)$row['id']!==(int)$cached['id'] ||
        $row['step']!==$cached['step'] ||
        (array_key_exists('temp',$cached) && $row['temp']!==$cached['temp']) ||
        $row['step']==='banned' || str_starts_with($row['step'],'achbotDirectGift') ||
        str_starts_with($row['step'],'achbotExempt:'))
        throw new \DomainException('conversation_editor_changed');
    return $row;
}
function writeEditorLocked(\mysqli $db,array $row,string $step,?string $temp,$update=null): void {
    if (!editorAcceptsUpdate($row,(int)$row['userid'],$update))
        throw new \DomainException('conversation_editor_update_stale');
    if ($row['step']===$step && $row['temp']===$temp) return;
    $s=\achbotProviderStatement($db,
        'UPDATE users SET step=?,temp=? WHERE id=? AND userid=? AND BINARY step=BINARY ?',
        'ssiis',[$step,$temp,(int)$row['id'],(int)$row['userid'],$row['step']]);
    $changed=$s->affected_rows;$s->close();
    if ($changed!==1) throw new \RuntimeException('conversation_editor_write_unconfirmed');
}
/** No Telegram request within this transaction. No old-message probe, no
 * durable journal for disposable UI. Return the consumed row on success. */
function transitionEditor(\mysqli $db,int $actor,array $cached,string $next='none',string|\Closure|null $temp=null,?callable $mutate=null,$update=null): ?array {
    $started=false;
    try {
        $status=$db->query('SELECT @@in_transaction AS active');
        if (!$status || (int)($status->fetch_assoc()['active']??1)!==0) return null;
        if (!$db->begin_transaction()) throw new \RuntimeException('conversation_begin');
        $started=true;
        $row=lockEditor($db,$actor,$cached);
        if (!editorAcceptsUpdate($row,$actor,$update)) throw new \DomainException('conversation_editor_update_stale');
        if ($mutate!==null) $mutate($db,$row);
        // A local mutation can determine the next subject (e.g. a new rule ID).
        // Resolve that state under the same actor transaction, not a second update.
        writeEditorLocked($db,$row,$next,$temp instanceof \Closure?$temp():$temp,$update);
        if (!$db->commit()) throw new \RuntimeException('conversation_commit');
        $started=false;
        return $row;
    } catch (\Throwable $e) {
        if ($started) try {$db->rollback();} catch (\Throwable $ignored) {}
        if (!($e instanceof \DomainException))
            error_log('achbot_conversation_transition_unconfirmed actor='.$actor.' class='.get_class($e));
        return null;
    }
}

function phoneAdminPrompt(array $row): ?int {
    if (!in_array($row['step']??'',['phoneRuleEdit','paymentPolicyEdit'],true)) return null;
    $editor=json_decode((string)($row['temp']??''),true);
    $prompt=$editor['prompt']??null;
    return is_int($prompt) && $prompt>0?$prompt:null;
}

/** Reply-keyboard ownership is independent of the ready/inline revision.
 * A sent or possibly sent cancel keyboard remains owned until exact
 * removal acknowledgement. Older active drafts retain their prior cleanup
 * behavior; new drafts record this ownership explicitly. */
function phoneAdminOwnsIdKeyboard(array $row): bool {
    if (($row['step']??'')!=='phoneRuleEdit') return false;
    $editor=json_decode((string)($row['temp']??''),true);
    if (isset($editor['reply_keyboard_owned'])) return $editor['reply_keyboard_owned']===true;
    return ($editor['kind']??null)==='ids' && !($editor['ready']??false);
}

/** A committed top-up is not an active amount editor. The stored prompt
 * of a cancelled receipt/amount editor is disposable, unlike an invoice,
 * a shared menu entry or the customer's authored input. */
function abandonedEditorPresentation(array $row,int $actor): string {
    $step=(string)($row['step']??'');
    if (in_array($step,['','none','broadcastBrowse'],true) || str_starts_with($step,'achbotWalletTopup:committed:')) return 'idle';
    if ($step==='broadcastCompose') {
        $editor=json_decode((string)($row['temp']??''),true);
        $prompt=$editor['preview_message']??null;
        if (is_int($prompt) && $prompt>0) retireTransientControls($actor,$prompt);
        return 'inline';
    }
    if ($step==='phoneRuleEdit' || $step==='paymentPolicyEdit') {
        $prompt=phoneAdminPrompt($row);
        if ($prompt!==null) retireTransientControls($actor,$prompt);
        return phoneAdminOwnsIdKeyboard($row)?'reply':'inline';
    }
    if (str_starts_with($step,'achbotWalletGift:') || str_starts_with($step,'achbotWalletGiftOpening:')) return 'inline';
    $broadcastPrompt=broadcastEditorPrompt($row);
    if ($broadcastPrompt!==null) {
        retireTransientControls($actor,$broadcastPrompt);
        return 'inline';
    }
    $prompt=0;$inline=false;
    if (str_starts_with($step,'receipt:')) {
        require_once __DIR__.'/../Finance/ManualCheckoutPresentation.php';
        $receipt=\achbotReceiptStep($step);
        $prompt=(int)($receipt['prompt']??0);$inline=$receipt!==null;
    } elseif (preg_match('/\AachbotWalletTopup:(choose|amount):[1-9][0-9]*:([1-9][0-9]*):[1-9][0-9]*\z/D',$step,$m)) {
        $prompt=(int)$m[2];$inline=$m[1]==='choose';
    }
    if ($prompt>0) try {\delMessage($prompt,$actor);} catch (\Throwable $ignored) {}
    return $inline?'inline':'reply';
}

/** Completion feedback is a new message, not an edit: Telegram only accepts
 * ReplyKeyboardRemove on a send. The next inline menu remains independent.
 * Never send this for validation failures or unrelated asynchronous notices. */
function removeReplyKeyboard(string $text,?int $actor=null): void {
    try {sendReplyKeyboardRemoval($text,$actor);}
    catch (\Throwable $e) {error_log('achbot_reply_keyboard_cleanup_deferred class='.get_class($e));}
}

/** An ownership-sensitive editor may inspect exact destination ACK before
 * discharging its obligation. Ordinary callers retain the void contract. */
function sendReplyKeyboardRemoval(string $text,?int $actor=null) {
    return \sendMessage($text,json_encode(['remove_keyboard'=>true],JSON_THROW_ON_ERROR),'HTML',$actor);
}

/** A caller with a real typed input or private button may transition a
 * disposable editor. It must not accidentally use a callback's old text. */
function transitionFromUpdate(\mysqli $db,int $actor,array $cached,$update,
    string $next='none',?string $temp=null): ?array {
    if (!source($update,$actor,isset($update->callback_query))) return null;
    return transitionEditor($db,$actor,$cached,$next,$temp,update:$update);
}
