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
        ['type'=>'heading','size'=>1,'text'=>achbotMessage('phone_admin.title').' · '.achbotPayUxAudienceMethods()[$method]],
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
        if (($e['guide']['screen']??'')==='tree' && empty($e['guide']['path']))
            $rows[]=achbotPhoneAdminButton(achbotMessage('phone_admin.clear_condition'),'gr|pg|'.$token.'_clear_condition');
        $rows[]=achbotPhoneAdminButton(achbotMessage('legacy_buttons.back_button'),'gr|pg|'.$token.'_discard');
        return [$body,achbotGatewayAdminMarkup($rows)];
    }
    $policy=achbotPhoneAdminProposedPolicy($e);
    $pages=achbotPhoneAdminPages($db,$policy['exemption'],$policy['exempt_users']);
    $page=max(0,min($e['page']??0,count($pages)-1));
    $text=['is_rtl'=>true,'skip_entity_detection'=>true,'blocks'=>[
        ['type'=>'heading','size'=>1,'text'=>achbotMessage('phone_admin.draft').' · '.achbotPayUxAudienceMethods()[$e['method']]],
        ['type'=>'paragraph','text'=>achbotMessage('phone_admin.mode',['mode'=>achbotPhoneModeLabel($policy['mode'])])],
        ['type'=>'paragraph','text'=>$pages[$page]]
    ]];
    $rows=[];
    if (count($pages)>1) {
        $text['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>count($pages)])];
        if ($page>0) $rows[]=achbotPhoneAdminButton('‹','gr|pg|'.$token.'_preview_'.($page-1));
        if ($page+1<count($pages)) $rows[]=achbotPhoneAdminButton('›','gr|pg|'.$token.'_preview_'.($page+1));
    }
    if ($e['kind']==='ids') $text['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.ids_prompt')];
    else $rows[]=achbotPhoneAdminButton(achbotMessage('phone_admin.edit_condition'),'gr|pg|'.$token.'_edit_condition');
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
function achbotPhoneAdminEmit(array $view,int $actor,?int $message): void {
    if ($message!==null) \AchBot\Telegram\Conversation\replaceTransient($actor,$message,$view[0],$view[1]);
    else sendMessage($view[0],$view[1],'HTML',$actor);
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
        $message=$cb?(int)$frame->message_id:null;
        if ($cb && ($mode=achbotPhoneAdminModeAction($data))) {
            if (!achbotAdminGatewayChange($update,$actor,$actor,$message,$primary,'phone',$data))
                throw new DomainException('phone_policy_changed');
            $state=achbotGatewayAdminCurrent();
            achbotPhoneAdminEmit(achbotPhoneAdminView($db,$mode[0],achbotPhoneAssurancePolicy($state,$mode[0],$now)),$actor,$message);return true;
        }
        if ($cb && preg_match('/\Agr\|ph\|([a-z_]+)(?:\|([0-9]+))?\z/D',$data,$m)) {
            if ($active && !achbotPhoneAdminTransition($db,$actor,$primary,$row,$update,null)) return true;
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
        } elseif ($cb && preg_match('/\Agr\|ps\|([a-f0-9]{16})\z/D',$data,$m)) {
            if (!$e || !hash_equals($e['token'],$m[1]) || !achbotAdminGatewayChange($update,$actor,$actor,$message,$primary,'phone',$data))
                throw new DomainException('phone_policy_changed');
            $state=achbotGatewayAdminCurrent();
            achbotPhoneAdminEmit(achbotPhoneAdminView($db,$e['method'],achbotPhoneAssurancePolicy($state,$e['method'],$now)),$actor,$message);return true;
        } elseif ($e && $cb && preg_match('/\Agr\|pg\|([a-f0-9]{16})_([a-z0-9_]+)\z/D',$data,$m)) {
            if (!hash_equals($e['token'],$m[1])) return true;
            $action=$m[2];
            if ($action==='discard') {
                if (achbotPhoneAdminTransition($db,$actor,$primary,$row,$update,null))
                    achbotPhoneAdminEmit(achbotPhoneAdminView($db,$e['method'],achbotPhoneAssurancePolicy($state,$e['method'],$now)),$actor,$message);
                return true;
            }
            if (preg_match('/\Apreview_([0-9]+)\z/D',$action,$p) && ($e['ready']??false)) $e['page']=(int)$p[1];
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
                if (achbotPhoneAdminTransition($db,$actor,$primary,$row,$update,null))
                    achbotPhoneAdminEmit(achbotPhoneAdminView($db,$e['method'],achbotPhoneAssurancePolicy($state,$e['method'],$now)),$actor,null);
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
            return !achbotPhoneAdminTransition($db,$actor,$primary,$row,$update,null);
        } else return true;
        // Each rendered revision has its own token, so late clicks cannot
        // silently edit a different tree node or commit a newer draft.
        $e['token']=bin2hex(random_bytes(8));
        if (achbotPhoneAdminTransition($db,$actor,$primary,$row,$update,$e))
            achbotPhoneAdminEmit(achbotPhoneAdminDraftView($db,$e),$actor,$message);
        return true;
    } catch (Throwable $error) {
        if (!($error instanceof DomainException || $error instanceof InvalidArgumentException))
            achbotDiagnosticEvent('achbot.finance.phone_admin_deferred',['actor_id'=>$actor]+achbotDiagnosticLocalFailure($error),'warning');
        if ($cb) answerCallbackQuery($update->callback_query->id??'',achbotMessage('phone_admin.invalid'),true);
        else sendMessage(achbotMessage('phone_admin.invalid'),null,'HTML',$actor);
        return true;
    }
}
