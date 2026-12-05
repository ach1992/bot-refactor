<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PhoneAssurance.php';
require_once __DIR__.'/GatewayRuleAdmin.php';
require_once __DIR__.'/PromotionGuidedEditor.php';
require_once __DIR__.'/../Telegram/Conversation.php';

/** Explicit configured policy only; existing gateway access fields survive. */
function achbotPhoneAdminPut(array $state,string $method,array $policy,int $now): array {
    $doc=achbotPhoneAssuranceDocument($state,$now);
    $doc['methods'][$method]=$policy;
    $state['gatewayPhoneAssurance']=achbotPhoneAssuranceDecode($doc,$now);
    return $state;
}
function achbotPhoneAdminTag(array $policy): string {
    return substr(achbotPhoneAssuranceFingerprint($policy),0,15);
}
function achbotPhoneAdminModeAction(string $data): ?array {
    if (!preg_match('/\Agr\|pm\|([a-z_]+)\|(off|mobile|iran_mobile)\|([a-f0-9]{15})\z/D',$data,$m) ||
        !isset(achbotPayUxAudienceMethods()[$m[1]])) return null;
    return [$m[1],$m[2],$m[3]];
}
function achbotPhoneAdminEditor(array $row): ?array {
    if (($row['step']??'')!=='phoneRuleEdit' || !\AchBot\Telegram\Conversation\editorOpeningGeneration($row)) return null;
    $e=json_decode((string)($row['temp']??''),true);
    if (!is_array($e) || !isset(achbotPayUxAudienceMethods()[$e['method']??'']) ||
        !in_array($e['kind']??null,['condition','ids'],true) ||
        !in_array($e['policy_mode']??null,achbotPhoneModes(),true) ||
        !is_string($e['token']??null) || !preg_match('/\A[a-f0-9]{16}\z/D',$e['token']) ||
        !is_string($e['baseline']??null) || !preg_match('/\A[a-f0-9]{64}\z/D',$e['baseline'])) return null;
    return $e;
}
/** Both preview and commit project the same complete proposed policy.
 * The untouched exemption dimension is captured at editor opening and the
 * original baseline fingerprint must still match at commit. */
function achbotPhoneAdminProposedPolicy(array $e): array {
    return ['mode'=>$e['policy_mode'],
        'exemption'=>($e['kind']==='condition' && ($e['clear']??false))?null:$e['draft']['definition'],
        'exempt_users'=>$e['ids']];
}
/** Called only within the original locked settings writer. Commit a single
 * selected method, with current actor, source watermark, and draft CAS. */
function achbotPhoneAdminMutate(mysqli $db,array $state,string $data,array $row,$update): array {
    $now=time();
    if ($mode=achbotPhoneAdminModeAction($data)) {
        [$method,$value,$tag]=$mode;
        $policy=achbotPhoneAssurancePolicy($state,$method,$now);
        if (!hash_equals(achbotPhoneAdminTag($policy),$tag)) throw new DomainException('phone_policy_changed');
        $policy['mode']=$value;
        // Selecting a current mode leaves any phone editor belonging to
        // the same actor, within the same settings/actor transaction.
        if (($row['step']??null)==='phoneRuleEdit')
            \AchBot\Telegram\Conversation\writeEditorLocked($db,$row,'none',null,$update);
        return achbotPhoneAdminPut($state,$method,$policy,$now);
    }
    if (!preg_match('/\Agr\|ps\|([a-f0-9]{16})\z/D',$data,$m)) throw new DomainException('phone_policy_action');
    $e=achbotPhoneAdminEditor($row);
    if (!$e || !hash_equals($e['token'],$m[1]) || !($e['ready']??false) ||
        !\AchBot\Telegram\Conversation\editorAcceptsUpdate($row,(int)$row['userid'],$update))
        throw new DomainException('phone_policy_editor_changed');
    $method=$e['method'];$policy=achbotPhoneAssurancePolicy($state,$method,$now);
    if (!hash_equals($e['baseline'],achbotPhoneAssuranceFingerprint($policy))) throw new DomainException('phone_policy_changed');
    $state=achbotPhoneAdminPut($state,$method,achbotPhoneAdminProposedPolicy($e),$now);
    \AchBot\Telegram\Conversation\writeEditorLocked($db,$row,'none',null,$update);
    return $state;
}
function achbotPhoneAdminButton(string $label,string $data): array {
    return [achbotPromotionButton($label,$data)];
}

function achbotPhoneAdminPages(mysqli $db,?array $condition,array $ids): array {
    $lines=$condition===null?[achbotMessage('phone_admin.no_condition')]:
        array_merge([achbotMessage('phone_admin.condition')],achbotAudienceProjectionLines($db,$condition));
    $lines[]='';$lines[]=achbotMessage('phone_admin.ids').' ('.count($ids).')';
    if ($ids) array_push($lines,...achbotAudienceProjectionIds($db,'users',$ids));
    $pages=[];$page='';
    foreach ($lines as $line) {
        // Split long literal names as well; never lose their trailing bytes.
        foreach (mb_str_split($line,1000,'UTF-8')?:[''] as $part) {
            if ($page!=='' && mb_strlen($page)+mb_strlen($part)+1>3000) {$pages[]=$page;$page='';}
            $page.=($page===''?'':"\n").$part;
        }
    }
    $pages[]=$page;
    return $pages;
}
function achbotPhoneAdminView(mysqli $db,string $method,array $policy,int $page=0): array {
    $pages=achbotPhoneAdminPages($db,$policy['exemption'],$policy['exempt_users']);
    $page=max(0,min($page,count($pages)-1));
    $text=['is_rtl'=>true,'skip_entity_detection'=>true,'blocks'=>[
        ['type'=>'heading','size'=>1,'text'=>achbotMessage('phone_admin.title').' — '.achbotPayUxAudienceMethods()[$method]],
        ['type'=>'paragraph','text'=>achbotMessage('phone_admin.mode',['mode'=>achbotPhoneModeLabel($policy['mode'])])],
        ['type'=>'paragraph','text'=>$pages[$page]]
    ]];
    $tag=achbotPhoneAdminTag($policy);$rows=[];
    foreach (achbotPhoneModes() as $mode) $rows[]=achbotPhoneAdminButton(($mode===$policy['mode']?'✅ ':'⬜ ').achbotPhoneModeLabel($mode),'gr|pm|'.$method.'|'.$mode.'|'.$tag);
    if (count($pages)>1) {
        $text['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>count($pages)])];
        $nav=[];
        if ($page>0) $nav[]=achbotPromotionButton(achbotMessage('payment.promotions.first'),'gr|ph|'.$method.'|0');
        if ($page>0) $nav[]=achbotPromotionButton('‹','gr|ph|'.$method.'|'.($page-1));
        if ($page+1<count($pages)) $nav[]=achbotPromotionButton('›','gr|ph|'.$method.'|'.($page+1));
        $rows[]=$nav;
    }
    $rows[]=achbotPhoneAdminButton(achbotMessage('phone_admin.edit_condition'),'gr|pe|'.$method.'|'.$tag);
    $rows[]=achbotPhoneAdminButton(achbotMessage('phone_admin.edit_ids'),'gr|pi|'.$method.'|'.$tag);
    $rows[]=achbotPhoneAdminButton(achbotMessage('legacy_buttons.back_button'),'gr|m|'.$method);
    return [$text,achbotGatewayAdminMarkup($rows)];
}
function achbotPhoneAdminDraftView(mysqli $db,array $e): array {
    $token=$e['token'];
    if ($e['kind']==='condition' && !($e['ready']??false)) {
        [$body,$keys]=achbotPromoGuideView($db,$e);
        $rows=json_decode($keys,true,512,JSON_THROW_ON_ERROR)['inline_keyboard'];
        if (($e['guide']['screen']??'')==='tree' && empty($e['guide']['path'])) {
            $rows[]=achbotPhoneAdminButton(achbotMessage('phone_admin.clear_condition'),'gr|pg|'.$token.'_clear_condition');
            $rows[]=achbotPhoneAdminButton(achbotMessage('legacy_buttons.back_button'),'gr|pg|'.$token.'_discard');
        }
        return [$body,achbotGatewayAdminMarkup($rows)];
    }
    $policy=achbotPhoneAdminProposedPolicy($e);
    $pages=achbotPhoneAdminPages($db,$policy['exemption'],$policy['exempt_users']);
    $page=max(0,min($e['page']??0,count($pages)-1));
    $text=['is_rtl'=>true,'skip_entity_detection'=>true,'blocks'=>[
        ['type'=>'heading','size'=>1,'text'=>achbotMessage($e['kind']==='ids'?'phone_admin.ids_title':'phone_admin.draft').' — '.achbotPayUxAudienceMethods()[$e['method']]],
        ['type'=>'paragraph','text'=>achbotMessage('phone_admin.mode',['mode'=>achbotPhoneModeLabel($policy['mode'])])],
        ['type'=>'paragraph','text'=>$pages[$page]]
    ]];
    $rows=[];
    if (count($pages)>1) {
        $text['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>count($pages)])];
        if ($page>0) $rows[]=achbotPhoneAdminButton('‹','gr|pg|'.$token.'_preview_'.($page-1));
        if ($page+1<count($pages)) $rows[]=achbotPhoneAdminButton('›','gr|pg|'.$token.'_preview_'.($page+1));
    }
    if ($e['kind']==='ids') {
        $text['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.ids_prompt')];
        $text['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.ids_format')];
        $text['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.ids_example_add')];
        $text['blocks'][]=['type'=>'pre','text'=>'123456789 987654321'];
        $text['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.ids_example_remove')];
        $text['blocks'][]=['type'=>'pre','text'=>'-123456789'];
        $text['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.ids_scope')];
        $text['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.ids_unsaved')];
    } else $rows[]=achbotPhoneAdminButton(achbotMessage('phone_admin.edit_condition'),'gr|pg|'.$token.'_edit_condition');
    if ($e['ready']??false) $rows[]=achbotPhoneAdminButton(achbotMessage('phone_admin.save'),'gr|ps|'.$token);
    $rows[]=achbotPhoneAdminButton(achbotMessage('legacy_buttons.back_button'),'gr|pg|'.$token.'_discard');
    return [$text,achbotGatewayAdminMarkup($rows)];
}
function achbotPhoneAdminTransition(mysqli $db,int $actor,int $primary,array $row,$update,?array $e): bool {
    if (!is_int($update->update_id??null) || $update->update_id<=0) return false;
    if ($e!==null) {$e['update']=$update->update_id;$e['opened_at']=time();}
    return \AchBot\Telegram\Conversation\transitionEditor($db,$actor,$row,$e===null?'none':'phoneRuleEdit',
        $e===null?null:json_encode($e,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE),
        static function(mysqli $db) use($actor,$primary): void {
            if (!achbotAdminCanLocked($db,$actor,$primary,'gateway_rules')) throw new DomainException('phone_policy_forbidden');
        },$update)!==null;
}
function achbotPhoneAdminEmit(array $view,int $actor,?int $message): ?int {
    if ($message!==null) return \AchBot\Telegram\Conversation\replaceTransient($actor,$message,$view[0],$view[1]);
    return \AchBot\Telegram\Conversation\acknowledgedMessage(sendMessage($view[0],$view[1],'HTML',$actor),$actor);
}

/** Reuse exact temp CAS under the actor projection lease for disposable
 * presentation facts. Never overwrite a concurrently consumed revision. */
function achbotPhoneAdminPresentationCAS(mysqli $db,int $actor,int $rowId,array $row,array $next): bool {
    if (!\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,$actor)) return false;
    $temp=json_encode($next,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
    $q=achbotProviderStatement($db,'UPDATE users SET temp=? WHERE id=? AND userid=? AND BINARY step=BINARY ? AND BINARY temp=BINARY ?',
        'siiss',[$temp,$rowId,$actor,$row['step'],$row['temp']]);
    $ok=$q->affected_rows===1;$q->close();
    return $ok;
}
function achbotPhoneAdminPresentationRow(mysqli $db,int $actor,int $rowId,array $e): ?array {
    if (!\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,$actor))
        throw new LogicException('phone_projection_lease_missing');
    $row=achbotProviderRow($db,'SELECT step,temp FROM users WHERE id=? AND userid=?','ii',[$rowId,$actor]);
    $current=$row?achbotPhoneAdminEditor($row):null;
    if (!$current || !hash_equals($e['token'],$current['token'])) return null;
    return [$row,$current];
}

/** Retain the last established disposable target independently of the
 * current token. Only an exact ACK plus CAS establishes the new rendering. */
function achbotPhoneAdminEmitDraft(mysqli $db,int $actor,int $rowId,array $e,?int $message,?int $previous): ?int {
    $snapshot=achbotPhoneAdminPresentationRow($db,$actor,$rowId,$e);
    if (!$snapshot) return null;
    [$row,$current]=$snapshot;
    $bind=static function(int $id) use($db,$actor,$rowId,$row,$current):bool {
        $current['prompt']=$id;
        $current['prompt_token']=$current['token'];
        return achbotPhoneAdminPresentationCAS($db,$actor,$rowId,$row,$current);
    };
    [$body,$keys]=achbotPhoneAdminDraftView($db,$e);
    if ($message!==null)
        $id=\AchBot\Telegram\Conversation\replaceTransientResult($actor,$message,$body,$keys,bind:$bind)['message_id'];
    else {
        $id=\AchBot\Telegram\Conversation\acknowledgedMessage(sendMessage($body,$keys,'HTML',$actor),$actor);
        if ($id!==null && !$bind($id)) $id=null;
    }
    if ($id!==null && $previous!==null && $previous!==$message && $previous!==$id)
        \AchBot\Telegram\Conversation\retireTransientControls($actor,$previous);
    return $id;
}

/** Mark ownership before I/O so a lost reply cannot erase cleanup. A
 * confirmed rejection of a NEW keyboard discharges that obligation; an
 * existing owned keyboard still needs removal. */
function achbotPhoneAdminOpenIdKeyboard(mysqli $db,int $actor,int $rowId,array $e): void {
    $snapshot=achbotPhoneAdminPresentationRow($db,$actor,$rowId,$e);
    if (!$snapshot) return;
    [$row,$current]=$snapshot;
    $alreadyOwned=$current['reply_keyboard_owned']??false;
    if (!$alreadyOwned) {
        $current['reply_keyboard_owned']=true;
        if (!achbotPhoneAdminPresentationCAS($db,$actor,$rowId,$row,$current)) return;
        $row['temp']=json_encode($current,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
    }
    global $cancelKey;
    try {$res=sendMessage(achbotMessage('phone_admin.ids_prompt'),$cancelKey,'HTML',$actor);}
    catch (Throwable $ignored) {$res=null;}
    $outcome=\AchBot\Telegram\Response\messageDeliveryOutcome($res,(string)$actor);
    if (!$alreadyOwned && $outcome['result']==='rejected') {
        $current['reply_keyboard_owned']=false;
        achbotPhoneAdminPresentationCAS($db,$actor,$rowId,$row,$current);
    }
}

/** Navigate away only after the current draft was actually consumed. */
function achbotPhoneAdminRetirePrevious(array $row,int $actor,?int $target): void {
    $prompt=\AchBot\Telegram\Conversation\phoneAdminPrompt($row);
    if ($prompt!==null && $prompt!==$target)
        \AchBot\Telegram\Conversation\retireTransientControls($actor,$prompt);
}

/** Only remove an owned keyboard. A failed/unknown removal leaves the
 * current disposable revision responsible for later authorized cleanup. */
function achbotPhoneAdminRemoveIdKeyboard(array $row,int $actor,string $feedback): bool {
    if (!\AchBot\Telegram\Conversation\phoneAdminOwnsIdKeyboard($row)) return true;
    try {$res=\AchBot\Telegram\Conversation\sendReplyKeyboardRemoval($feedback,$actor);}
    catch (Throwable $ignored) {$res=null;}
    return \AchBot\Telegram\Conversation\acknowledgedMessage($res,$actor)!==null;
}
function achbotPhoneAdminClearDraftKeyboard(mysqli $db,int $actor,int $rowId,array $e,string $feedback): void {
    $snapshot=achbotPhoneAdminPresentationRow($db,$actor,$rowId,$e);
    if (!$snapshot) return;
    [$row,$current]=$snapshot;
    if (!\AchBot\Telegram\Conversation\phoneAdminOwnsIdKeyboard($row)) return;
    if (achbotPhoneAdminRemoveIdKeyboard($row,$actor,$feedback)) {
        $current['reply_keyboard_owned']=false;
        achbotPhoneAdminPresentationCAS($db,$actor,$rowId,$row,$current);
    }
}

/** Owner-bound editor; guided and advanced input reuse the typed promotion
 * engine. Draft changes do not mutate BOT_STATES until explicit save. */
function achbotPhoneAdminRoute(mysqli $db,int $actor,int $primary,array $row,$update,string $data): bool {
    $active=($row['step']??null)==='phoneRuleEdit';
    $reserved=preg_match('/\Agr\|p(?:h|m|e|i|g|s)\|/D',$data)===1;
    if (!$active && !$reserved) return false;
    $cb=isset($update->callback_query);$frame=\AchBot\Telegram\Conversation\source($update,$actor,$cb);
    if (!$frame || !achbotAdminCan('gateway_rules',$actor)) return true;
    if ($cb && !\AchBot\Telegram\Conversation\verifiedCallback($update,$actor,$frame->message_id)) return true;
    if ($active && !\AchBot\Telegram\Conversation\editorAcceptsUpdate($row,$actor,$update)) return true;
    try {
        $state=achbotGatewayAdminCurrent();
        if ($state===null) throw new DomainException('phone_policy_unavailable');
        $now=time();$e=$active?achbotPhoneAdminEditor($row):null;
        $previous=\AchBot\Telegram\Conversation\phoneAdminPrompt($row);$message=$cb?(int)$frame->message_id:$previous;
        $cancelled=achbotMessage('legacy_messages.operation_canceled');
        $openingIds=false;
        if ($cb && ($mode=achbotPhoneAdminModeAction($data))) {
            if (!achbotAdminGatewayChange($update,$actor,$actor,$message,$primary,'phone',$data))
                throw new DomainException('phone_policy_changed');
            achbotPhoneAdminRemoveIdKeyboard($row,$actor,$cancelled);
            achbotPhoneAdminRetirePrevious($row,$actor,$message);
            $state=achbotGatewayAdminCurrent();
            achbotPhoneAdminEmit(achbotPhoneAdminView($db,$mode[0],achbotPhoneAssurancePolicy($state,$mode[0],$now)),$actor,$message);return true;
        }
        if ($cb && preg_match('/\Agr\|ph\|([a-z_]+)(?:\|([0-9]+))?\z/D',$data,$m)) {
            if ($active && !achbotPhoneAdminTransition($db,$actor,$primary,$row,$update,null)) return true;
            achbotPhoneAdminRemoveIdKeyboard($row,$actor,$cancelled);
            achbotPhoneAdminRetirePrevious($row,$actor,$message);
            achbotPhoneAdminEmit(achbotPhoneAdminView($db,$m[1],achbotPhoneAssurancePolicy($state,$m[1],$now),(int)($m[2]??0)),$actor,$message);return true;
        }
        if ($cb && preg_match('/\Agr\|p([ei])\|([a-z_]+)\|([a-f0-9]{15})\z/D',$data,$m)) {
            $policy=achbotPhoneAssurancePolicy($state,$m[2],$now);
            if (!hash_equals(achbotPhoneAdminTag($policy),$m[3])) throw new DomainException('phone_policy_changed');
            $e=['method'=>$m[2],'kind'=>$m[1]==='i'?'ids':'condition','token'=>bin2hex(random_bytes(8)),
                'baseline'=>achbotPhoneAssuranceFingerprint($policy),'policy_mode'=>$policy['mode'],'ready'=>false,'callback_prefix'=>'gr|pg|',
                'draft'=>['mode'=>'segment','id'=>null,'title'=>'','definition'=>$policy['exemption']??($m[1]==='i'?null:['kind'=>'all','conditions'=>[]])],
                'guide'=>['screen'=>'tree','section'=>'scope','field'=>'definition','path'=>[]],
                'ids'=>$policy['exempt_users']];
            $openingIds=$e['kind']==='ids';
        } elseif ($cb && preg_match('/\Agr\|ps\|([a-f0-9]{16})\z/D',$data,$m)) {
            if (!$e || !hash_equals($e['token'],$m[1]) || !achbotAdminGatewayChange($update,$actor,$actor,$message,$primary,'phone',$data))
                throw new DomainException('phone_policy_changed');
            achbotPhoneAdminRemoveIdKeyboard($row,$actor,$cancelled);
            achbotPhoneAdminRetirePrevious($row,$actor,$message);
            $state=achbotGatewayAdminCurrent();
            achbotPhoneAdminEmit(achbotPhoneAdminView($db,$e['method'],achbotPhoneAssurancePolicy($state,$e['method'],$now)),$actor,$message);return true;
        } elseif ($e && $cb && preg_match('/\Agr\|pg\|([a-f0-9]{16})_([a-z0-9_]+)\z/D',$data,$m)) {
            if (!hash_equals($e['token'],$m[1])) return true;
            $action=$m[2];
            if ($action==='discard') {
                if (achbotPhoneAdminTransition($db,$actor,$primary,$row,$update,null)) {
                    achbotPhoneAdminRemoveIdKeyboard($row,$actor,$cancelled);
                    achbotPhoneAdminRetirePrevious($row,$actor,$message);
                    achbotPhoneAdminEmit(achbotPhoneAdminView($db,$e['method'],achbotPhoneAssurancePolicy($state,$e['method'],$now)),$actor,$message);
                }
                return true;
            }
            if (preg_match('/\Apreview_([0-9]+)\z/D',$action,$p) && (($e['ready']??false) || $e['kind']==='ids')) $e['page']=(int)$p[1];
            elseif ($e['kind']==='condition') {
                if ($action==='edit_condition' && ($e['ready']??false)) {
                    $e['ready']=false;$e['clear']=false;
                } elseif (in_array($action,['return','clear_condition'],true) && ($e['guide']['screen']??'')==='tree' && empty($e['guide']['path']) && !$e['ready']) {
                    $e['clear']=$action==='clear_condition';
                    if (!$e['clear']) achbotAudienceCompile($e['draft']['definition'],$now);
                    $e['ready']=true;$e['page']=0;
                } elseif (!$e['ready'] && !in_array($action,['home','return'],true)) achbotPromoGuideAction($db,$e,$action,$now);
                else return true;
            } else return true;
        } elseif ($e && !$cb && is_string($frame->text??null)) {
            if ($frame->text===achbotMessage('legacy_buttons.cancel')) {
                if (achbotPhoneAdminTransition($db,$actor,$primary,$row,$update,null)) {
                    achbotPhoneAdminRemoveIdKeyboard($row,$actor,$cancelled);
                    achbotPhoneAdminRetirePrevious($row,$actor,$message);
                    achbotPhoneAdminEmit(achbotPhoneAdminView($db,$e['method'],achbotPhoneAssurancePolicy($state,$e['method'],$now)),$actor,$message);
                }
                return true;
            }
            if ($e['kind']==='ids') {
                $changes=achbotGatewayExemptChanges(\AchBot\Presentation\Text\decimalDigits($frame->text));
                if (!$changes) throw new InvalidArgumentException('phone_exempt_ids');
                $ids=array_fill_keys($e['ids'],true);
                foreach ($changes as $change) {
                    if ($change['remove']) unset($ids[$change['id']]);else $ids[$change['id']]=true;
                }
                $e['ids']=array_map('intval',array_keys($ids));$e['ready']=true;$e['page']=0;
            } elseif (!$e['ready'] && ($e['guide']['screen']??'')==='input') achbotPromoGuideInput($e,$frame->text,$now);
            else return true;
        } elseif ($active && !$reserved && $cb) {
            if (!achbotPhoneAdminTransition($db,$actor,$primary,$row,$update,null)) return true;
            achbotPhoneAdminRemoveIdKeyboard($row,$actor,$cancelled);
            achbotPhoneAdminRetirePrevious($row,$actor,$message);
            return false;
        } else return true;
        // Every committed revision has its own token; an uncertain edit
        // does not erase the prior acknowledged disposable-card identity.
        if ($previous!==null) {
            $e['prompt']=$previous;
            $prior=achbotPhoneAdminEditor($row);
            $e['prompt_token']=$prior['prompt_token']??$prior['token']??null;
        }
        $e['reply_keyboard_owned']=\AchBot\Telegram\Conversation\phoneAdminOwnsIdKeyboard($row);
        $e['token']=bin2hex(random_bytes(8));
        if (achbotPhoneAdminTransition($db,$actor,$primary,$row,$update,$e)) {
            if (!$openingIds && ($e['kind']!=='ids' || ($e['ready']??false)))
                achbotPhoneAdminClearDraftKeyboard($db,$actor,(int)$row['id'],$e,
                    $e['kind']==='ids'?achbotMessage('phone_admin.ids_unsaved'):$cancelled);
            $shown=achbotPhoneAdminEmitDraft($db,$actor,(int)$row['id'],$e,$message,$previous);
            if ($openingIds && $shown!==null)
                achbotPhoneAdminOpenIdKeyboard($db,$actor,(int)$row['id'],$e);
        }
        return true;
    } catch (Throwable $error) {
        if (!($error instanceof DomainException || $error instanceof InvalidArgumentException))
            achbotDiagnosticEvent('achbot.finance.phone_admin_deferred',['actor_id'=>$actor]+achbotDiagnosticLocalFailure($error),'warning');
        if ($cb) answerCallbackQuery($update->callback_query->id??'',achbotMessage('phone_admin.invalid'),true);
        else sendMessage(achbotMessage('phone_admin.invalid'),null,'HTML',$actor);
        return true;
    }
}
