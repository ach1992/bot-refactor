<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/CheckoutAdmission.php';
require_once __DIR__.'/ReceiptHelpers.php';
require_once __DIR__.'/../Telegram/Conversation.php';

/** Compare one current actor step, never replace an unrelated newer step.
 * This is a navigation claim only, not a payment or receipt decision. */
function achbotReceiptStepChange(mysqli $db,int $actor,string $expected,string $next,$update=null): bool {
    if ($actor<=0 || $expected==='banned' || str_starts_with($expected,'achbotDirectGift') ||
        str_starts_with($expected,'achbotExempt:')) return false;
    $begun=false;
    try {
        if (!$db->begin_transaction()) return false;
        $begun=true;
        $s=$db->prepare('SELECT id,step,temp FROM users FORCE INDEX (idx_users_userid_v1) WHERE userid=? LIMIT 2 FOR UPDATE');
        $s->bind_param('i',$actor);$s->execute();
        $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
        $samePromptGeneration=$expected===$next ||
            (achbotReceiptStep($expected)!==null && achbotReceiptStep($next)!==null &&
             substr($expected,0,strrpos($expected,':'))===substr($next,0,strrpos($next,':')));
        if (count($rows)!==1 || $rows[0]['step']!==$expected ||
            (!$samePromptGeneration || $update!==null) &&
                !\AchBot\Telegram\Conversation\editorAcceptsUpdate($rows[0],$actor,$update)) {
            $db->rollback();return false;
        }
        if ($expected!==$next) {
            $s=$db->prepare('UPDATE users SET step=? WHERE id=? AND userid=? AND step=?');
            $id=(int)$rows[0]['id'];$s->bind_param('siis',$next,$id,$actor,$expected);
            $ok=$s->execute() && $s->affected_rows===1;$s->close();
            if (!$ok) throw new RuntimeException('receipt_step_changed');
        }
        if (!$db->commit()) throw new RuntimeException('receipt_step_commit_unknown');
        return true;
    } catch (Throwable $error) {
        if ($begun) try {$db->rollback();}catch(Throwable $ignored){}
        error_log('achbot_receipt_step_deferred actor='.$actor);
        return false;
    }
}

function achbotReceiptStep(string $step): ?array {
    return \AchBot\Telegram\Conversation\receiptEditor($step);
}

/** Close the exact unsubmitted receipt interaction, not the invoice or its
 * financial evidence. The owner lock also orders against receipt admission.
 * The lease orders against old clicks and the common message projector. */
function achbotReceiptCancel(mysqli $db,int $payId,int $actor,array $cached,$update,
    ?int $sourceMessage=null,?int $recoveredPrompt=null): bool {
    $done=achbotPayUxWithLease($db,$payId,static function() use ($db,$payId,$actor,$cached,$update,$sourceMessage,$recoveredPrompt): bool {
        $begun=false;
        try {
            if (!$db->begin_transaction()) return false;
            $begun=true;
            $editor=\AchBot\Telegram\Conversation\lockEditor($db,$actor,$cached);
            [$pay,$attempt]=achbotCreditInvoiceLocked($db,$payId,$actor);
            $receipt=achbotReceiptStep((string)$editor['step']);
            $eligible=achbotManualReceiptEligible($pay,$attempt,(string)$attempt['provider']);
            // An issued Wallet top-up may still own its committed selector
            // marker. Permit only the exact same persisted invoice.
            $committedTopup=$pay['type']==='INCREASE_WALLET' &&
                preg_match('/\AachbotWalletTopup:committed:[1-9][0-9]*:([1-9][0-9]*):[1-9][0-9]*\z/D',
                    (string)$editor['step'],$topup)===1 && (int)$topup[1]===$payId;

            if (($receipt && $receipt['hash']!==$pay['hash_id']) ||
                (!$receipt && ((!in_array($editor['step'],['','none'],true) && !$committedTopup) || !$eligible))) {
                $db->rollback();return false;
            }
            if ($sourceMessage!==null) {
                // Explicit invoice Cancel before opening an editor. Never
                // interpret a retained status/Home or a foreign source as it.
                $ref=achbotPayUxRef($db,$payId,$actor,$sourceMessage);
                if (!$ref && !achbotPayUxReceiptCancelled($db,$payId) &&
                    \AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$sourceMessage) &&
                    achbotPayUxRegister($db,$payId,$actor,$sourceMessage,'invoice'))
                    $ref=achbotPayUxRef($db,$payId,$actor,$sourceMessage);
                if (!$ref || $ref['purpose']!=='invoice' || $ref['retired_reason']!==null) {
                    $db->rollback();return false;
                }
            }
            // If an external settlement already closed this exact editor's
            // invoice, navigation is still possible without retiring evidence.
            if ($eligible && !achbotPayUxCancelInstructionsLocked($db,$payId,$actor)) {
                $db->rollback();return false;
            }
            $prompt=(int)($receipt['prompt']??0);
            if ($prompt===0 && $recoveredPrompt!==null) $prompt=$recoveredPrompt;
            $marker=null;
            if ($eligible) {
                $marker=achbotPayUxReceiptCancellation($db,$payId);
                $event=$update->update_id??null;
                if (!$marker || !is_int($event) || !achbotPayUxClaimRecoveryRequest($db,$marker,$event))
                    throw new DomainException('receipt_cancel_sequence_unverified');
                // The exact unsubmitted prompt cannot be repurposed by a
                // shared Home screen. Persist it before attempting the edit.
                if ($prompt>0 && !achbotPayUxRegister($db,$payId,$actor,$prompt,'recover_edit')) {
                    // No ownership proof for this target: retain revocation
                    // and use the separately authorized notice path instead.
                    error_log('achbot_receipt_cancel_target_unconfirmed pay_id='.$payId);
                    $prompt=0;
                }
            }
            \AchBot\Telegram\Conversation\writeEditorLocked($db,$editor,'none',null,$update);
            if (!$db->commit()) throw new RuntimeException('receipt_cancel_commit_unconfirmed');
            $begun=false;
        } catch (Throwable $error) {
            if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
            if (!($error instanceof DomainException))
                error_log('achbot_receipt_cancel_deferred pay_id='.$payId.' class='.get_class($error));
            return false;
        }
        // Logical revocation is already committed even if Telegram fails.
        try {
            if (isset($update->callback_query)) answerCallbackQuery((string)($GLOBALS['callbackId']??''));
            if ($eligible) {
                if ($prompt>0) {
                    $ref=achbotPayUxRef($db,$payId,$actor,$prompt);
                    if ($ref && achbotPayUxRecoveryEdit($db,$pay,$ref,$marker)==='retired')
                        achbotPayUxSendRecoveryNotice($db,$pay,$marker);
                } else achbotPayUxSendRecoveryNotice($db,$pay,$marker);
                sendMessage(achbotCurrentMessage('reached_main_menu'),getMainKeys(),'HTML',$actor);
            } else {
                $body=achbotMessage('legacy_messages.operation_canceled')."\n\n".achbotCurrentMessage('reached_main_menu');
                if ($prompt>0) \AchBot\Telegram\Conversation\replaceTransient($actor,$prompt,$body,getMainKeys());
                else sendMessage($body,getMainKeys(),'HTML',$actor);
            }
        } catch (Throwable $error) {
            error_log('achbot_receipt_cancel_presentation_deferred pay_id='.$payId.' class='.get_class($error));
        }
        // Retain exact targets for the existing bounded projection sweep.
        achbotPayUxSyncMessages($db,$payId);
        return true;
    },false);
    if (!$done) alert(achbotMessage('payment.checkout.alert.1a885aaca4'),true);
    return $done;
}

/** Explicit navigation may abandon an active editor, or the invoice's
 * own Cancel. Return null for ordinary navigation on retained evidence.
 * A stale payment-specific button cannot clear an unrelated editor. */
function achbotReceiptCancelNavigation(mysqli $db,int $actor,array $cached,$update,?string $paymentHash=null): ?bool {
    try { return achbotReceiptCancelNavigationChecked($db,$actor,$cached,$update,$paymentHash); }
    catch (Throwable $error) {
        error_log('achbot_receipt_cancel_navigation_deferred actor='.$actor.' class='.get_class($error));
        return false;
    }
}
function achbotReceiptCancelNavigationChecked(mysqli $db,int $actor,array $cached,$update,?string $paymentHash): ?bool {
    $receipt=achbotReceiptStep((string)($cached['step']??''));
    $pay=null;$source=null;$ref=null;
    if ($paymentHash!==null) {
        if ($receipt && $receipt['hash']!==$paymentHash) return false;
        $pay=achbotPayUxOwnedReference($db,$paymentHash,$actor);
        if (!$pay) return $receipt?false:null;
        $source=\AchBot\Telegram\Conversation\source($update,$actor,true);
        if (!$source) return false;
        $ref=achbotPayUxRef($db,(int)$pay['id'],$actor,$source->message_id);
        if (achbotPayUxReceiptCancelled($db,(int)$pay['id']) &&
            (!$ref || in_array($ref['purpose'],['cancelled','cancel_keys'],true))) return false;
    }
    if ($receipt) {
        $pay=$pay??achbotPayUxOwnedReference($db,$receipt['hash'],$actor);
        if (!$pay) return false;
        return achbotReceiptCancel($db,(int)$pay['id'],$actor,$cached,$update);
    }
    if ($paymentHash===null || !$pay || !$source) return null;
    if ($ref && ($ref['purpose']!=='invoice' || $ref['retired_reason']!==null)) return null;
    if (!$ref) {
        if (!\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$source->message_id)) return null;
        $receiptAction=false;
        foreach ($source->reply_markup->inline_keyboard??[] as $row) foreach ($row as $button) {
            if (($button->callback_data??null)==='ps_'.$paymentHash) return null;
            if (($button->callback_data??null)==='rs_'.$paymentHash) $receiptAction=true;
        }
        if (!$receiptAction) return null;
    }
    $facts=achbotPayUxProjectionSource($db,(int)$pay['id']);
    if (!$facts || !$facts[1] || !empty($facts[0]['projection_unknown']) ||
        !achbotManualReceiptEligible($facts[0],$facts[1],(string)$facts[1]['provider'])) return null;
    if (achbotPayUxReceiptCancelled($db,(int)$pay['id'])) return false;
    return achbotReceiptCancel($db,(int)$pay['id'],$actor,$cached,$update,$source->message_id);
}

/** Issue once through the financial coordinator, then convert the positively
 * identified selector in place. Replays reconcile the same invoice instead
 * of issuing another Telegram send. */
function achbotManualPresentInvoice(mysqli $db,array $pay,int $actor,string $method,?string $network,int $source): void {
    $id=(int)$pay['id'];$expectedHash=(string)$pay['hash_id'];
    $done=achbotPayUxWithLease($db,$id,static function() use ($db,$actor,$method,$network,$source,$id,$expectedHash): bool {
        $ref=achbotPayUxRef($db,$id,$actor,$source);
        if ($ref && in_array($ref['purpose'],['invoice','status'],true) && $ref['retired_reason']===null) {
            achbotPayUxSyncMessages($db,$id);return true;
        }
        $ref=achbotPayUxSelectorRef($db,$id,$actor,$source,$GLOBALS['update']??null);
        if (!$ref) return false;
        $facts=achbotPayUxProjectionSource($db,$id);
        if (!$facts) return false;
        [$current,$attempt]=$facts;
        if (!hash_equals($expectedHash,(string)$current['hash_id'])) throw new DomainException('discount_quote_changed');
        if ($attempt!==null || (int)($current['checkout_operation_id']??0)>0 ||
            achbotPayUxState($current,$attempt)!=='awaiting_payment') {
            achbotPayUxSyncMessages($db,$id);return true;
        }
        $mode=achbotCheckoutMode($current);
        if ($mode===null || !achbotManualClaim($db,$current,$method,$actor,$network,$mode)) return false;
        $facts=achbotPayUxProjectionSource($db,$id);
        if (!$facts) return false;
        [$current,$attempt]=$facts;
        if (!$attempt || $attempt['provider']!==$method) return false;
        // Other selectors (discount redraw, etc.) are not new invoices.
        $existing=achbotProviderRow($db,"SELECT id FROM payment_message_refs
            WHERE pay_row_id=? AND purpose='invoice' AND retired_reason IS NULL LIMIT 1",'i',[$id]);
        $purpose=$existing?'status':'invoice';
        $projection=achbotPayUxProjection($db,$current,$attempt,$purpose);
        if ($projection===null || !achbotPayUxChangePurpose($db,$ref,$purpose)) return false;
        $ref['purpose']=$purpose;$ref['synced_digest']=null;
        [$body,$keys,$markup]=$projection;
        $result=achbotPayUxApplyProjection($db,$ref,$body,$keys,$markup);
        $shown=in_array($result,['acknowledged','unchanged'],true);
        if ($result==='retired' && $purpose==='invoice') {
            // An explicit click may replace a definitely unavailable target
            // once. The old identity was retired before the send, so a lost
            // send ACK or concurrent replay cannot issue another replacement.
            $sent=sendMessage($body,$keys,'HTML',$actor);
            if (achbotPayUxTrackMessage($db,$id,$actor,$sent,'invoice')) {
                $shown=true;delMessage($source,$actor);
            }
        }
        $expected=(string)($GLOBALS['userInfo']['step']??'none');
        $old=achbotReceiptStep($expected);
        if ($shown && $old!==null && achbotReceiptStepChange($db,$actor,$expected,'none',$GLOBALS['update']??null) && $old['prompt']>0)
            delMessage($old['prompt'],$actor);
        return true;
    },false);
    if ($done) answerCallbackQuery((string)($GLOBALS['callbackId']??''));
    else alert(achbotMessage('payment.checkout.alert.1a885aaca4'),true);
}

function achbotReceiptOpenPrompt(mysqli $db,array $pay,int $actor,string $expected,$update): void {
    if (!is_int($update->update_id??null) || $update->update_id<=0 ||
        !achbotReceiptStepChange($db,$actor,$expected,$expected,$update)) return;
    $mode=achbotCheckoutMode($pay);$method=achbotManualSelectedMethod($db,$pay);
    if ($mode===null || $method===null || !achbotManualReceiptAllowed($db,$pay,$method,$actor,$mode)) {
        alert(achbotMessage('payment.checkout.alert.d06bc731eb'),true);return;
    }
    $guard=duplicateReceiptGuard($db,$pay,time());
    if ($guard!==null) {alert($guard,true);return;}
    if (!achbotPayUxStartManualReceipt($db,(int)$pay['id'],$method,$actor,$mode)) {
        alert(achbotMessage('payment.checkout.alert.560f05f822'),true);return;
    }
    answerCallbackQuery((string)($GLOBALS['callbackId']??''));
    $previous=achbotReceiptStep($expected);
    if (($previous['hash']??null)===$pay['hash_id'] && $previous['prompt']>0) {
        achbotReceiptPromptUpdate($db,$pay,$actor,$expected,achbotManualEvidencePrompt($db,$pay,$method));
        return;
    }
    $openingId=$update->update_id;
    $generation=bin2hex(random_bytes(8));
    $opening='receipt:'.$pay['hash_id'].':'.$generation.':'.$openingId.':'.time().':';
    if (!achbotReceiptStepChange($db,$actor,$expected,$opening.'0',$update)) return;
    $sent=sendMessage(achbotManualEvidencePrompt($db,$pay,$method),kbOnlyCancel($generation),'HTML',$actor);
    $message=\AchBot\Telegram\Conversation\acknowledgedMessage($sent,$actor);
    if ($message===null) return; // retain original receipt recovery; no blind send
    if (!achbotReceiptStepChange($db,$actor,$opening.'0',$opening.$message)) {
        delMessage($message,$actor);return;
    }
    if (($previous['prompt']??0)>0 && $previous['prompt']!==$message)
        delMessage($previous['prompt'],$actor);
}

/** Reuse one owned prompt; only a definite rejected edit permits a replacement.
 * A new prompt ID is recorded by CAS before retiring the old one. */
function achbotReceiptPromptUpdate(mysqli $db,array $pay,int $actor,string $expected,string $body): void {
    $step=achbotReceiptStep($expected);
    if ($step===null || $step['hash']!==$pay['hash_id'] ||
        !achbotReceiptStepChange($db,$actor,$expected,$expected)) return;
    $keys=kbOnlyCancel($step['generation']);
    if ($step['prompt']>0) {
        $edited=editText($step['prompt'],$body,$keys,'HTML',$actor);
        if (\AchBot\Telegram\Response\isSuccessful($edited) ||
            \AchBot\Telegram\Response\isEditNoop($edited)) return;
        if (!\AchBot\Telegram\Conversation\canReplaceRejectedEdit($edited)) return;
    } else return; // An unacknowledged send must not be retried automatically.
    $id=\AchBot\Telegram\Conversation\acknowledgedMessage(sendMessage($body,$keys,'HTML',$actor),$actor);
    if ($id===null) return;
    $next=substr($expected,0,strrpos($expected,':')+1).$id;
    if (achbotReceiptStepChange($db,$actor,$expected,$next)) delMessage($step['prompt'],$actor);
    else delMessage($id,$actor);
}

/** Reply below the actual input, retaining the previous recovery prompt
 * until the new response has an exact Telegram acknowledgement. */
function achbotReceiptInputFeedback(mysqli $db,array $pay,int $actor,string $expected,string $body): void {
    $step=achbotReceiptStep($expected);
    if (!$step || $step['hash']!==$pay['hash_id'] ||
        !achbotReceiptStepChange($db,$actor,$expected,$expected)) return;
    $id=\AchBot\Telegram\Conversation\acknowledgedMessage(sendMessage($body,kbOnlyCancel($step['generation']),'HTML',$actor),$actor);
    if ($id===null) return;
    $next=substr($expected,0,strrpos($expected,':')+1).$id;
    if (achbotReceiptStepChange($db,$actor,$expected,$next)) {
        if ($step['prompt']>0 && $step['prompt']!==$id) try {delMessage($step['prompt'],$actor);} catch (Throwable $ignored) {}
    } else try {delMessage($id,$actor);} catch (Throwable $ignored) {}
}

/** All mode-specific report facts originate in the immutable service quote.
 * Template tokens are replaced once, including HTML-escaped user values. */
function achbotReceiptStaffCaption(mysqli $db,array $pay,string $mode,string $method,array $actor): ?string {
    $q=$mode==='topup'?null:achbotManualOriginalServiceQuote($db,$pay,(int)$pay['user_id'],$mode);
    if ($mode!=='topup' && $q===null) return null;
    $bulk=$mode==='standard' && (int)$pay['agent_count']>0;
    $template=match($mode) {
        'standard'=>$bulk?achbotMessage('legacy_messages.buy_new_much_account_request'):achbotMessage('legacy_messages.buy_new_account_request'),
        'custom'=>achbotMessage('legacy_messages.buy_custom_account_request'),
        'renew'=>achbotMessage('legacy_messages.renew_account_request_message'),
        'day','volume'=>achbotMessage('legacy_messages.increase_account_request_message'),
        'topup'=>achbotMessage('legacy_messages.increase_wallet_request_message')
    };
    $type=match($mode) {
        'day'=>achbotMessage('renewal.extensions.text.9699c34220'),
        'volume'=>achbotMessage('renewal.extensions.text.4123904480'),
        default=>achbotManualLabel($method)
    };
    $remark=$mode==='standard'?($q['labels']['category'].' '.$q['labels']['plan']):($q['remark']??'');
    $values=['TYPE'=>$type,'USER-ID'=>$pay['user_id'],'USERNAME'=>$actor['username']??'',
        'NAME'=>$actor['name']??'','PRICE'=>number_format((int)$pay['price']),
        'REMARK'=>$remark,'VOLUME'=>$q===null?'':achbotUnitLabel($q['volume'],'volume',true),
        'DAYS'=>$q===null?'':achbotUnitLabel($q['days'],'days'),
        'ACCOUNT-COUNT'=>$pay['agent_count'],'SERVERNAME'=>$q['labels']['server']??'',
        'INCREASE'=>$mode==='day'?($q['days']??''):($q['volume']??'')];
    return strtr(achbotManualCaption($db,$pay,$template),
        array_map(static fn($v)=>htmlspecialchars((string)$v,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8'),$values));
}

/** One submission path for all receipt methods and modes. Human evidence
 * is never deleted. Admission, original evidence and independent notice
 * packets commit before any Telegram transport. */
function achbotReceiptSubmit(mysqli $db,array $pay,int $actor,array $profile,string $expected,object $update): void {
    $step=achbotReceiptStep($expected);
    if (!$step || ($step['update']===0 && $step['prompt']===0) ||
        !achbotReceiptStepChange($db,$actor,$expected,$expected,$update)) return;
    if ($step['prompt']>0 && (int)$update->message->message_id<=$step['prompt']) return;
    $mode=achbotCheckoutMode($pay);$method=achbotManualSelectedMethod($db,$pay);
    if ($mode===null || $method===null || !achbotManualReceiptAllowed($db,$pay,$method,$actor,$mode)) {
        if (achbotReceiptStepChange($db,$actor,$expected,'none',$update))
            sendMessage(achbotMessage('payment.checkout.alert.882596d0f1'),null,'HTML',$actor);
        return;
    }
    $evidence=achbotManualEvidenceInput($update,$db,$pay,$method);
    if ($evidence===null) {
        achbotReceiptInputFeedback($db,$pay,$actor,$expected,achbotManualEvidencePrompt($db,$pay,$method,true));return;
    }
    $caption=achbotReceiptStaffCaption($db,$pay,$mode,$method,$profile);
    if ($caption===null) {sendMessage(achbotMessage('payment.checkout.alert.882596d0f1'),null,'HTML',$actor);return;}
    $screen=achbotManualGiftSubmissionPreflight($db,$pay,$method,$evidence);
    if (!$screen['accepted']) {
        achbotReceiptInputFeedback($db,$pay,$actor,$expected,achbotManualGiftRetryMessage((string)$screen['reason']));return;
    }
    if (achbotManualTypedGift($db,$pay,$method) && !achbotManualGiftReviewFits($caption,$evidence,$screen)) {
        achbotReceiptInputFeedback($db,$pay,$actor,$expected,achbotMessage('payment.api_payment.code_too_long'));return;
    }
    require_once __DIR__.'/ReceiptNotices.php';
    $hash=(string)$pay['hash_id'];
    $keys=buildAdminKeyboardWithStats($db,achbotManualApprovalCallbackData($pay),'declineAction_'.$hash,$hash,$actor);
    if (!achbotManualAdmitReceipt($db,$pay,$method,$actor,$evidence,$caption,$keys,
        $mode,$expected,$screen,$update)) {
        sendMessage(achbotMessage('payment.checkout.alert.795c4bddb8'),null,'HTML',$actor);return;
    }
    $id=(int)$pay['id'];
    if (($step['prompt']??0)>0) {
        try {delMessage($step['prompt'],$actor);} catch (Throwable $ignored) {}
    }
    try {
        achbotFollowupDispatchPending($db,$id,'receipt_admitted',8.0);
    } catch (Throwable $e) {
        achbotDiagnosticEvent('achbot.finance.receipt_notice_deferred',['pay_id'=>$id]+achbotDiagnosticLocalFailure($e),'warning');
    } finally {
        require_once __DIR__.'/ApiPayments.php';
        $api=achbotApiPaymentContext($db,$hash);
        if ($api && !achbotApiPaymentTerminal($api['pay'])) achbotApiPaymentCheck($db,$id);
    }
}
