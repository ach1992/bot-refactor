<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/CheckoutPolicy.php';
require_once __DIR__.'/PromotionGuidedEditor.php';
require_once __DIR__.'/../Database/SettingsDocument.php';
require_once __DIR__.'/GatewayRuleAdmin.php';
require_once __DIR__.'/../Presentation/AdminRich.php';
require_once __DIR__.'/PaymentPolicyExemptions.php';
use AchBot\Presentation\AdminRich as Rich;

/** Source-owned typed leaf editor metadata. All generic navigation and
 * validation uses the registered metadata, not method/requirement names. */
function achbotMethodPolicyEditorEveryone(): array {
    return ['label'=>achbotMessage('method_policy.everyone'),'fields'=>[]];
}
function achbotMethodPolicyEditorNobody(): array {
    return ['label'=>achbotMessage('method_policy.nobody'),'fields'=>[]];
}
function achbotMethodPolicyEditorCustomer(): array {
    return ['label'=>achbotMessage('method_policy.customer'),'audience'=>true,
        'summary'=>static fn($args)=>achbotPromoGuideNodeLabel($args,true)];
}
function achbotMethodPolicyEditorAmount(): array {
    return ['label'=>achbotMessage('method_policy.amount'),'fields'=>[
        'operator'=>['label'=>achbotMessage('payment.promotions.guide_operator'),'choices'=>achbotPromoGuideOps()],
        'amount'=>['label'=>achbotMessage('method_policy.amount'),'int'=>0]]];
}
function achbotMethodPolicyEditorHistory(): array {
    return ['label'=>achbotMessage('method_policy.history_count'),'fields'=>[
        'metric'=>['label'=>achbotMessage('method_policy.history_count'),'choices'=>achbotPaymentHistoryLabels()],
        'operator'=>['label'=>achbotMessage('payment.promotions.guide_operator'),'choices'=>achbotPromoGuideOps()],
        'count'=>['label'=>achbotMessage('method_policy.history_count'),'int'=>0],
        'days'=>['label'=>achbotMessage('method_policy.history_window').' ('.achbotMessage('method_policy.days').')','int'=>0,'max'=>intdiv(PHP_INT_MAX,86400)],
        'direction'=>['label'=>achbotMessage('method_policy.history_window'),'choices'=>[
            'older'=>achbotMessage('method_policy.older'),'recent'=>achbotMessage('method_policy.recent')]]]];
}
function achbotMethodPolicyRouteLabels(): array {
    return ['buy'=>achbotMessage('method_policy.buy'),'renew'=>achbotMessage('method_policy.renew'),
        'volume'=>achbotMessage('method_policy.volume'),'day'=>achbotMessage('method_policy.day'),'topup'=>achbotMessage('method_policy.topup')];
}
function achbotMethodPolicyEditorRoute(): array {
    return ['label'=>achbotMessage('method_policy.route'),'fields'=>[
        'value'=>['label'=>achbotMessage('method_policy.route'),'choices'=>achbotMethodPolicyRouteLabels()]]];
}
function achbotMethodPolicyEditorPhone(): array {
    return ['label'=>achbotMessage('method_policy.phone'),'fields'=>[
        'mode'=>['label'=>achbotMessage('method_policy.phone'),'choices'=>[
            'mobile'=>achbotMessage('phone_admin.mode_mobile'),'iran_mobile'=>achbotMessage('phone_admin.mode_iran_mobile')]]]];
}
function achbotMethodPolicyEditors(array $definitions): array {
    $editors=[];
    foreach ($definitions as $kind=>$definition) {
        if (!is_callable($definition['editor']??null)) continue;
        $editors[$kind]=($definition['editor'])()+['type'=>$definition['type']];
    }
    return $editors;
}
function achbotMethodPolicyEditorLabel(array $node,array $editors): string {
    if (in_array($node['kind'],['all','any'],true))
        return achbotPromoGuideNodeLabel($node);
    $meta=$editors[$node['kind']];
    if (isset($meta['summary'])) return ($meta['summary'])($node['args']);
    $values=[];
    foreach ($meta['fields']??[] as $key=>$field) {
        $value=$node['args'][$key];
        if ($key==='direction' && ($node['args']['days']??null)===0) continue;
        if ($key==='days') $values[]=$value===0?achbotMessage('phone_admin.all_history'):$value.' '.achbotMessage('method_policy.days');
        else $values[]=isset($field['choices'])?$field['choices'][$value]:(string)$value;
    }
    return $meta['label'].($values?' — '.implode(' | ',$values):'');
}
function achbotMethodPolicyEditorSectionHelp(string $section): string {
    return Rich\label(match($section){
        'access'=>'payment_access_logic','mandatory'=>'payment_constraint_logic'});
}
function achbotMethodPolicyEditorTypeHelp(string $kind): string {
    return match($kind){
        'amount'=>achbotMessage('method_policy.help_amount'),
        'history_count'=>achbotMessage('method_policy.help_history'),
        'route'=>achbotMessage('method_policy.help_route'),
        'phone'=>achbotMessage('method_policy.help_phone'),
        'customer'=>achbotMessage('payment.promotions.group_scope_help'),
        default=>achbotMessage('method_policy.help_choose_type')
    };
}
function achbotMethodPolicyEditorSections(): array {
    return ['mandatory'=>achbotMessage('method_policy.constraints'),
        'access'=>achbotMessage('method_policy.access')];
}
function achbotMethodPolicyEditorHashes(array $policy): array {
    return array_map('achbotMethodPolicyFingerprint',$policy);
}
function achbotMethodPolicyEditorNew(string $method,array $policy): array {
    return ['method'=>$method,'baseline'=>achbotMethodPolicyEditorHashes($policy),'draft'=>$policy,
        'screen'=>'home','path'=>[],'page'=>0,'ready'=>false,'token'=>bin2hex(random_bytes(8))];
}
function achbotMethodPolicyEditorPathLabel(array $item,array $editors): string {
    return ($item['enabled']?'✅ ':'⬜ ').($item['name']!==''?$item['name']:achbotMethodPolicyEditorLabel($item['expression'],$editors));
}
function achbotMethodPolicyEditorDirty(array $e): bool {
    return achbotMethodPolicyEditorHashes($e['draft'])!==$e['baseline'];
}
function &achbotMethodPolicyEditorRoot(array &$e): array {
    if (!empty($e['stages'])) return achbotConditionTreeStagedRoot($e);
    if (isset($e['pending_rule'])) return $e['pending_rule']['expression'];
    $section=$e['section'];$i=$e['entry'];
    if (!isset($e['draft'][$section][$i])) throw new DomainException('payment_policy_editor_stale');
    return $e['draft'][$section][$i]['expression'];
}
function achbotMethodPolicyEditorStore(array &$e,array $node,int $now): void {
    $node=achbotMethodPolicyNode($node,achbotMethodPolicyDefinitions($now));
    $root=&achbotMethodPolicyEditorRoot($e);$path=$e['path'];
    if (($e['operation']??'replace')==='add') {
        achbotConditionTreeAppendChild($root,$path,$node);
    } else achbotConditionTreeReplace($root,$path,$node);
    $e['screen']='tree';$e['ready']=false;
    unset($e['form'],$e['audience'],$e['operation'],$e['leaf_return']);
}
/** Named construction is not a policy entry yet. Empty trees exist only
 * in transient working state, never as an enabled/paused semantic rule. */
function achbotMethodPolicyEditorBeginRule(array &$e,string $name): void {
    $e['pending_rule']=achbotMethodPolicyPath(bin2hex(random_bytes(8)),['kind'=>'all','conditions'=>[]],false);
    $e['pending_rule']['name']=$name;
    $e['path']=[];$e['parent_pages']=[];$e['stages']=[];$e['page']=0;$e['screen']='tree';
}
function achbotMethodPolicyEditorSectionReturn(array &$e): void {
    $e['screen']='section';$e['page']=$e['section_page']??0;
    unset($e['pending_rule'],$e['entry'],$e['path'],$e['parent_pages'],$e['stages'],$e['form'],$e['audience'],$e['operation'],$e['leaf_return']);
}
function achbotMethodPolicyEditorConfirmTree(array &$e,int $now): void {
    if ($e['path']) throw new DomainException('payment_policy_editor_stale');
    $root=&achbotMethodPolicyEditorRoot($e);
    $node=achbotMethodPolicyNode($root,achbotMethodPolicyDefinitions($now));
    unset($root);
    if (!empty($e['stages'])) {
        achbotConditionTreeEndStage($e,'page');
        $parent=&achbotMethodPolicyEditorRoot($e);
        achbotConditionTreeAppendChild($parent,$e['path'],$node);
    } elseif (isset($e['pending_rule'])) {
        // A single real condition retains the existing simple-path shape,
        // including recognition by the ordinary numeric-ID exemption UI.
        $rule=$e['pending_rule'];
        $rule['expression']=achbotMethodPolicyGroup($node['kind'],$node['conditions']);
        $e['draft'][$e['section']][]=$rule;
        achbotMethodPolicyEditorSectionReturn($e);
    } else throw new DomainException('payment_policy_editor_stale');
    $e['ready']=false;
}
/** Editor-specific temporary state never becomes the policy document.
 * Invalid intermediate empty groups cannot pass preview/save validation. */
function achbotMethodPolicyEditorFormAdvance(array &$e,array $editors,int $now): void {
    $form=$e['form'];$fields=$editors[$form['kind']]['fields'];
    $keys=array_keys($fields);
    if (empty($form['single_edit']) && $form['index']<count($keys)) {$e['screen']='form';return;}
    $node=achbotMethodPolicyLeaf($form['kind'],$form['args']);
    achbotMethodPolicyEditorStore($e,$node,$now);
}
function achbotMethodPolicyEditorStartLeaf(array &$e,string $kind,array $editors,int $now): void {
    $meta=$editors[$kind]??null;
    if (!$meta)
        throw new DomainException('payment_policy_editor_leaf');
    if ($meta['audience']??false) {
        $definition=['kind'=>'all','conditions'=>[]];
        if ($e['operation']==='replace') {
            $root=&achbotMethodPolicyEditorRoot($e);
            $current=achbotConditionTreeNode($root,$e['path']);
            if ($current['kind']==='customer') $definition=$current['args'];
        }
        $e['audience']=['draft'=>['mode'=>'segment','id'=>null,'title'=>'','definition'=>$definition],
            'guide'=>['screen'=>'tree','section'=>'scope','field'=>'definition','path'=>[]],
            'callback_prefix'=>'gr|p|','token'=>$e['token'],'numeric_user_ids'=>true];
        $e['screen']='audience';
        return;
    }
    $e['form']=['kind'=>$kind,'index'=>0,'args'=>[]];
    achbotMethodPolicyEditorFormAdvance($e,$editors,$now);
}
function achbotMethodPolicyEditorReturnsToDetail(array $e): bool {
    if (($e['mode']??null)==='saved_test') return $e['screen']==='test_input';
    if (($e['mode']??null)!=='exemption') return $e['screen']==='home' && !achbotMethodPolicyEditorDirty($e);
    return achbotMethodPolicyExemptionBackTarget($e)==='detail';
}
function achbotMethodPolicyEditorBack(array &$e): void {
    $screen=$e['screen'];
    if ($screen==='tree' && $e['path']) {achbotConditionTreeLeave($e,'page');return;}
    if ($screen==='tree' && !empty($e['stages'])) {achbotConditionTreeEndStage($e,'page');return;}
    if (in_array($screen,['tree','new_name'],true)) {achbotMethodPolicyEditorSectionReturn($e);return;}
    if ($screen==='group_choice') {$e['screen']='tree';return;}
    if ($screen==='discard_confirm') {$e['screen']=$e['discard_from'];unset($e['discard_from']);return;}
    if ($screen==='test_result') {$e['screen']='test_route';$e['page']=0;return;}
    if ($screen==='test_route') {$e['screen']='test_input';return;}
    if (in_array($screen,['section','preview','test_input'],true)) {
        $e['screen']='home';$e['page']=0;$e['ready']=false;return;
    }
    if ($screen==='form' && !empty($e['form']['single_edit'])) {
        unset($e['form']);$e['screen']='fields';return;
    }
    if ($screen==='form' && ($e['form']['index']??0)>0) {
        $e['form']['index']--;return;
    }
    if (in_array($screen,['form','audience'],true)) {
        $e['screen']=$e['leaf_return']??'types';unset($e['form'],$e['audience']);
        if ($e['screen']==='tree') unset($e['operation'],$e['leaf_return']);
        return;
    }
    if (in_array($screen,['types','name','fields'],true)) {
        $e['screen']='tree';unset($e['form'],$e['audience'],$e['operation'],$e['leaf_return']);return;
    }
    throw new DomainException('payment_policy_editor_stale');
}
function achbotMethodPolicyEditorAction(mysqli $db,array &$e,string $action,int $now,array $editors): void {
    $screen=$e['screen'];$sections=achbotMethodPolicyEditorSections();
    if (($e['mode']??null)==='exemption') {achbotMethodPolicyExemptionAction($e,$action,$now);return;}
    if ($action==='back') {achbotMethodPolicyEditorBack($e);return;}
    if ($action==='discard' && in_array($screen,['home','preview'],true) && achbotMethodPolicyEditorDirty($e)) {
        $e['discard_from']=$screen;$e['screen']='discard_confirm';return;
    }
    if ($screen==='home') {
        if (str_starts_with($action,'section_') && isset($sections[substr($action,8)])) {
            $e['section']=substr($action,8);$e['screen']='section';$e['page']=0;return;
        }
        if ($action==='preview') {
            $e['draft']=achbotMethodPolicyMethod($e['draft'],achbotMethodPolicyDefinitions($now));
            $e['screen']='preview';$e['ready']=true;$e['page']=0;return;
        }
        if ($action==='test') {$e['screen']='test_input';return;}
    }
    if (in_array($screen,['home','section','tree','preview','test_result'],true) && preg_match('/\Apage_([0-9]+)\z/D',$action,$m)) {
        $e['page']=achbotPromotionInputInt($m[1]);return;
    }
    if ($screen==='section') {
        if ($action==='add') {
            $e['section_page']=$e['page'];$e['screen']='new_name';return;
        }
        if (preg_match('/\Aentry_([0-9]+)\z/D',$action,$m) && isset($e['draft'][$e['section']][(int)$m[1]])) {
            $e['entry']=(int)$m[1];$e['path']=[];$e['section_page']=$e['page'];$e['parent_pages']=[];$e['stages']=[];$e['screen']='tree';$e['page']=0;return;
        }
    }
    if ($screen==='tree') {
        if ($action==='confirm_tree') {achbotMethodPolicyEditorConfirmTree($e,$now);return;}
        $root=&achbotMethodPolicyEditorRoot($e);$path=$e['path'];$node=achbotConditionTreeNode($root,$path);
        $stageRoot=!$path && (!empty($e['stages']) || isset($e['pending_rule']));
        if (preg_match('/\Achild_([0-9]+)\z/D',$action,$m) && isset($node['conditions'][(int)$m[1]])) {
            achbotConditionTreeEnter($e,$node,(int)$m[1],'page');return;
        }
        if ($action==='toggle' && !$path && empty($e['stages'])) {
            if (isset($e['pending_rule'])) $item=&$e['pending_rule'];
            else $item=&$e['draft'][$e['section']][$e['entry']];
            $item['enabled']=!$item['enabled'];
        } elseif ($action==='name' && !$path && empty($e['stages'])) {$e['screen']='name';return;}
        elseif ($action==='remove' && !$stageRoot) {
            if (!$path) {
                array_splice($e['draft'][$e['section']],$e['entry'],1);
                $e['section_page']=min($e['section_page']??0,intdiv(max(0,count($e['draft'][$e['section']])-1),10));
                achbotMethodPolicyEditorSectionReturn($e);
            }
            else {$i=array_pop($path);$p=achbotConditionTreeNode($root,$path);$p=achbotConditionTreeRemoveChild($p,$i);
                achbotConditionTreeReplace($root,$path,$p);$e['path']=$path;
                $previous=!empty($e['parent_pages'])?array_pop($e['parent_pages']):0;
                $e['page']=min($previous,intdiv(max(0,count($p['conditions'])-1),10));}
        } elseif ($action==='combination' || in_array($action,['group_all','group_any'],true)) {
            $node=$action==='combination'?achbotConditionTreeToggleCombination($node):
                achbotConditionTreeMakeGroup($node,substr($action,6));
            achbotConditionTreeReplace($root,$path,$node);
        } elseif ($action==='subgroup' && isset($node['conditions'])) {
            $e['screen']='group_choice';return;
        } elseif ($action==='edit_leaf' && !isset($node['conditions'])) {
            $e['operation']='replace';$e['leaf_return']='tree';
            if ($editors[$node['kind']]['audience']??false) achbotMethodPolicyEditorStartLeaf($e,$node['kind'],$editors,$now);
            elseif (!empty($editors[$node['kind']]['fields'])) $e['screen']='fields';
            else throw new DomainException('payment_policy_editor_leaf');
            return;
        } elseif ($action==='add_leaf' || ($action==='replace_leaf' && !$stageRoot)) {
            if ($action==='add_leaf' && !isset($node['conditions'])) throw new DomainException('payment_policy_editor_stale');
            $e['operation']=$action==='add_leaf'?'add':'replace';$e['leaf_return']='types';$e['screen']='types';return;
        } else throw new DomainException('payment_policy_editor_stale');
        $e['ready']=false;return;
    }
    if ($screen==='group_choice' && in_array($action,['newgroup_all','newgroup_any'],true)) {
        $root=&achbotMethodPolicyEditorRoot($e);$node=achbotConditionTreeNode($root,$e['path']);
        if (!isset($node['conditions'])) throw new DomainException('payment_policy_editor_stale');
        achbotConditionTreeBeginStage($e,['kind'=>substr($action,9),'conditions'=>[]],null,'page');
        $e['screen']='tree';return;
    }
    if ($screen==='fields' && str_starts_with($action,'edit_field_')) {
        $root=&achbotMethodPolicyEditorRoot($e);$node=achbotConditionTreeNode($root,$e['path']);
        $fields=$editors[$node['kind']]['fields']??[];
        $index=array_search(substr($action,11),array_keys($fields),true);
        if ($index===false) throw new DomainException('payment_policy_editor_leaf');
        $e['operation']='replace';$e['form']=['kind'=>$node['kind'],'index'=>$index,'args'=>$node['args'],'single_edit'=>true];
        $e['screen']='form';return;
    }
    if ($screen==='types' && str_starts_with($action,'type_')) {
        achbotMethodPolicyEditorStartLeaf($e,substr($action,5),$editors,$now);return;
    }
    if ($screen==='form' && str_starts_with($action,'choice_')) {
        $form=&$e['form'];$fields=$editors[$form['kind']]['fields'];$key=array_keys($fields)[$form['index']];
        $choices=$fields[$key]['choices']??[];$value=substr($action,7);
        if (!isset($choices[$value])) throw new DomainException('payment_policy_editor_choice');
        $form['args'][$key]=$value;$form['index']++;achbotMethodPolicyEditorFormAdvance($e,$editors,$now);return;
    }
    if ($screen==='audience' && str_starts_with($action,'aud_')) {
        $a=&$e['audience'];$tail=substr($action,4);
        if ($tail==='return' && $a['guide']['screen']==='tree' && !$a['guide']['path'] && empty($a['guide']['stages'])) {
            achbotAudienceCompile($a['draft']['definition'],$now);
            achbotMethodPolicyEditorStore($e,achbotMethodPolicyFromAudience($a['draft']['definition']),$now);return;
        }
        achbotPromoGuideAction($db,$a,$tail,$now);return;
    }
    if ($screen==='test_route' && str_starts_with($action,'route_') && isset(achbotMethodPolicyRouteLabels()[substr($action,6)])) {
        $e['test']['route']=substr($action,6);$e['screen']='test_result';$e['page']=0;return;
    }
    throw new DomainException('payment_policy_editor_stale');
}
function achbotMethodPolicyEditorInput(array &$e,string $text,int $now,array $editors): void {
    if (($e['mode']??null)==='exemption') {achbotMethodPolicyExemptionInput($e,$text,$now);return;}
    if ($e['screen']==='new_name') {
        $name=trim($text);
        if ($name==='' || !mb_check_encoding($name,'UTF-8')) throw new InvalidArgumentException('promotion_title');
        achbotMethodPolicyEditorBeginRule($e,$name);return;
    }
    if ($e['screen']==='name') {
        if (isset($e['pending_rule'])) {
            $name=trim($text);
            if ($name==='' || !mb_check_encoding($name,'UTF-8')) throw new InvalidArgumentException('promotion_title');
            $e['pending_rule']['name']=$name;
        } else $e['draft'][$e['section']][$e['entry']]['name']=trim($text);
        $e['screen']='tree';$e['ready']=false;return;
    }
    if ($e['screen']==='test_input') {
        $values=preg_split('/\s+/u',trim(\AchBot\Presentation\Text\copiedNumericRuns(achbotPromoGuideDigits($text))));
        if (count($values)!==2) throw new InvalidArgumentException('payment_policy_test_input');
        // Match the read-only evaluator's nonnegative amount domain.
        // This is not payment admission: zero can exercise an exact cap.
        $e['test']=['actor'=>achbotPromotionInputInt($values[0],1),'amount'=>achbotPromotionInputInt($values[1],0)];
        $e['screen']='test_route';return;
    }
    if ($e['screen']==='audience') {achbotPromoGuideInput($e['audience'],$text,$now);return;}
    if ($e['screen']!=='form') throw new DomainException('payment_policy_editor_stale');
    $form=&$e['form'];$fields=$editors[$form['kind']]['fields'];$key=array_keys($fields)[$form['index']];
    if (!array_key_exists('int',$fields[$key])) throw new DomainException('payment_policy_editor_stale');
    $digits=achbotPromoGuideDigits($text);
    if ($form['kind']==='amount' && $key==='amount' && preg_match('/\A[0-9]{1,3}(?:[,\x{066C}][0-9]{3})+\z/uD',$digits))
        $digits=str_replace([',',"\u{066C}"],'',$digits);
    $form['args'][$key]=achbotPromotionInputInt($digits,$fields[$key]['int'],$fields[$key]['max']??PHP_INT_MAX);
    $form['index']++;achbotMethodPolicyEditorFormAdvance($e,$editors,$now);
}

function achbotMethodPolicyEditorRow(array $e,string $label,string $action): array {
    return [achbotPromotionButton(achbotPromotionEditorLabel($label,64),'gr|p|'.$e['token'].'_'.$action)];
}
function achbotMethodPolicyEditorLines(mysqli $db,array $node,array $editors,string $prefix='',?array &$details=null): array {
    if ($node['kind']==='customer')
        return achbotAudienceProjectionLines($db,$node['args'],$prefix,true,true,$details);
    $kind=$node['kind'];
    $label=match($kind) {
        'all','any'=>achbotPromoGuideGroupMeaning($kind),
        default=>achbotMethodPolicyEditorLabel($node,$editors)
    };
    $lines=[Rich\conditionPrefix($prefix).$label];
    foreach (achbotConditionTreeChildren($node,$prefix) as $coordinate=>$child)
        array_push($lines,...achbotMethodPolicyEditorLines($db,$child,$editors,$coordinate,$details));
    return $lines;
}
/** Sections express different policy quantifiers. Path names/statuses are
 * separate from their expressions, including unnamed paths. Page only the
 * rendered facts; never change or cap the draft, its tree or membership. */
function achbotMethodPolicyEditorPreview(mysqli $db,array $draft,array $editors,array $frame=[],bool $fullIds=true): array {
    $sections=[];$allDetails=[];
    foreach (achbotMethodPolicyEditorSections() as $section=>$label) {
        $logic=achbotMethodPolicyEditorSectionHelp($section);
        $intro=[Rich\heading($label),Rich\paragraph($logic)];
        $active=array_filter($draft[$section],static fn($p)=>$p['enabled']);
        $items=[];
        if ($section==='access' && !$active)
            $items[]=['intro'=>[],'lines'=>[achbotMessage('method_policy.paths_denied')]];
        elseif (!$draft[$section])
            $items[]=['intro'=>[],'lines'=>[achbotMessage('method_policy.no_items')]];
        foreach ($draft[$section] as $i=>$entry) {
            $node=$entry['expression'];
            $status=achbotMessage(!$entry['enabled']?'method_policy.paused':'method_policy.enabled');
            $details=$fullIds?[]:null;
            $lines=achbotMethodPolicyEditorLines($db,$node,$editors,'',$details);
            foreach ($details??[] as $detail) $allDetails[]=['label'=>$label.' — '.($i+1).' — '.$detail['label'],'ids'=>$detail['ids']];
            if ($entry['name']!=='') array_unshift($lines,$entry['name']);
            $items[]=['intro'=>[Rich\heading(($i+1).' — '.$status,4)],'lines'=>$lines];
        }
        $sections[]=['intro'=>$intro,'items'=>$items];
    }
    // Account for the current frame, page indicator and optional refresh notice.
    $budget=[...$frame,Rich\pageIndicatorReserve(),Rich\paragraph(achbotMessage('method_policy.prompt_refreshed'))];
    $pages=Rich\textPages($sections,$budget);
    foreach (achbotAudienceIdDetailSections($allDetails) as $detail)
        array_push($pages,...Rich\textPages([['intro'=>[Rich\heading($detail['heading'])],'items'=>$detail['items']]],$budget));
    return $pages;
}
/** Explain individual conditions independently using the same definitions
 * and memoized facts as the overall policy result. Never execute a proof. */
function achbotMethodPolicyTestLines(array $node,array $definitions,array $context,array $editors,array $labels,string $prefix=''): array {
    $result=achbotMethodPolicyEvaluateNode($node,$definitions,$context);
    $lines=[Rich\conditionPrefix($prefix).achbotMethodPolicyEditorLabel($node,$editors).' — '.$labels[$result['status']]];
    foreach (achbotConditionTreeChildren($node,$prefix) as $coordinate=>$child)
        array_push($lines,...achbotMethodPolicyTestLines($child,$definitions,$context,$editors,$labels,$coordinate));
    return $lines;
}
function achbotMethodPolicyEditorTest(mysqli $db,array $state,array $e,int $now): array {
    $test=$e['test'];$context=achbotMethodPolicyContext($db,$test['actor'],$test['amount'],$test['route'],$now,false);
    $definitions=achbotMethodPolicyDefinitions($now);
    $proposed=($e['mode']??null)==='saved_test'?null:achbotMethodPolicyMethod($e['draft'],$definitions);
    $type=$test['route']==='topup'?'INCREASE_WALLET':'BUY_SUB';
    $flag=achbotPayUxMethodFlag($e['method'],$type);
    $def=achbotCheckoutMethodDefinition($e['method']);
    $available=$flag!==null && ($state[$flag]??null)==='on' && ($test['route']!=='topup' || $def['topup']);
    $saved=achbotMethodPolicyCurrent($state,$now)['methods'][$e['method']];
    $labels=['ALLOW'=>achbotMessage('method_policy.test_allow'),'DENY'=>achbotMessage('method_policy.test_deny'),
        'NEEDS_ACTION'=>achbotMessage('method_policy.test_action'),'DEFERRED'=>achbotMessage('method_policy.test_deferred')];
    $sections=[];$summary=[];$editors=achbotMethodPolicyEditors($definitions);
    foreach ($proposed===null?[$saved]:[$saved,$proposed] as $i=>$p) {
        $d=$context===null?achbotMethodPolicyDecision('DEFERRED','identity_unavailable'):
            (!$available?achbotMethodPolicyDecision('DENY','method_disabled'):achbotMethodPolicyEvaluate($p,$definitions,$context));
        $reason=match($d['reason']) {
            'identity_unavailable'=>achbotMessage('method_policy.reason_identity'),
            'method_disabled'=>achbotMessage('method_policy.reason_disabled'),
            'no_access_path','nobody'=>achbotMessage('method_policy.reason_no_path'),
            'mandatory_fact_unavailable','alternative_fact_unavailable'=>achbotMessage('method_policy.test_deferred'),
            default=>$d['status']==='DENY' && isset($definitions[$d['reason']])?
                achbotMethodPolicyEditors($definitions)[$d['reason']]['label']:$labels[$d['status']]
        };
        $heading=$i===0?achbotMessage('method_policy.test_current'):achbotMessage('method_policy.test_draft');
        $lines=[$labels[$d['status']].($reason!==$labels[$d['status']]?" — ".$reason:'')];
        foreach ($d['actions'] as $action)
            $lines[]=achbotMethodPolicyEditorLabel(achbotMethodPolicyLeaf($action['kind'],$action['args']),$editors);
        $summary[]=['intro'=>[Rich\heading($heading,4)],'lines'=>$lines];
        $items=[];
        if ($context!==null) {
            foreach (achbotMethodPolicyEditorSections() as $section=>$name) {
                $lines=[];
                foreach ($p[$section] as $index=>$entry) {
                    $node=$entry['expression'];
                    $lines[]=($index+1).' — '.($entry['name']!==''?$entry['name']:achbotMethodPolicyEditorLabel($node,$editors)).
                        ' — '.achbotMessage($entry['enabled']?'method_policy.enabled':'method_policy.paused');
                    if (!$entry['enabled']) continue;
                    array_push($lines,...achbotMethodPolicyTestLines($node,$definitions,$context,$editors,$labels,($index+1).'. '));
                }
                if (!$lines) $lines[] = achbotMessage('method_policy.no_items');
                $items[]=['intro'=>[Rich\heading($name,4)],'lines'=>$lines];
            }
        }
        if ($items) $sections[]=['intro'=>[Rich\heading($heading)],'items'=>$items];
    }
    return [['intro'=>[Rich\heading(achbotMessage('method_policy.test_overall'))],'items'=>$summary],...$sections];
}
function achbotMethodPolicyEditorView(mysqli $db,array $state,array $e,int $now,array $editors): array {
    $rows=[];$rich=null;$screen=$e['screen'];$draft=$e['draft']??null;$sections=achbotMethodPolicyEditorSections();
    if (($e['mode']??null)==='exemption' && $screen!=='preview') return achbotMethodPolicyExemptionView($e,$editors);
    $label=achbotPayUxAudienceMethods()[$e['method']];
    $caption=achbotMessage(($e['mode']??null)==='saved_test'?'method_policy.test_current':'method_policy.draft');
    $title='';
    $add=static function(string $label,string $action) use(&$rows,$e): void {$rows[]=achbotMethodPolicyEditorRow($e,$label,$action);};
    $nav=static function(int $page,int $pages) use($add): void {
        if ($page>0) $add('‹ '.achbotMessage('payment.promotions.first'),'page_'.($page-1));
        if ($page+1<$pages) $add(achbotMessage('payment.promotions.next').' ›','page_'.($page+1));
    };
    if ($screen==='home') {
        $facts=[[Rich\label('availability'),strip_tags(achbotGatewayAdminMethodFlags($e['method'],$state))]];
        foreach ($sections as $key=>$name) {
            $n=count($draft[$key]);
            $active=count(array_filter($draft[$key],static fn($path)=>$path['enabled']));
            $facts[]=[$name,achbotMessage('method_policy.enabled').': '.$active.' | '.achbotMessage('method_policy.paused').': '.($n-$active)];
            $add($name.' ('.$n.')','section_'.$key);
        }
        $frame=[Rich\heading($label,1),Rich\paragraph(achbotMessage('method_policy.draft')),
            Rich\paragraph(achbotMessage('method_policy.help_home')),
            Rich\paragraph(Rich\label('payment_count')),Rich\facts($facts)];
        $rich=Rich\document($frame);
        $add(achbotMessage('method_policy.test'),'test');
        $add(achbotMessage('method_policy.preview'),'preview');
        if (achbotMethodPolicyEditorDirty($e)) $add(achbotMessage('method_policy.discard'),'discard');
        else $add(achbotMessage('payment.customer_groups.back'),'back');
    } elseif ($screen==='discard_confirm') {
        $title=achbotMessage('method_policy.discard_confirm');
        $add(achbotMessage('method_policy.discard'),'discard_confirm');
    } elseif ($screen==='section') {
        $title.="\n\n".$sections[$e['section']]."\n".achbotMethodPolicyEditorSectionHelp($e['section']);
        $items=$draft[$e['section']];$pages=max(1,(int)ceil(count($items)/10));$page=min($e['page'],$pages-1);
        foreach (array_slice($items,$page*10,10,true) as $i=>$item) {
            $name=achbotMethodPolicyEditorPathLabel($item,$editors);
            $title.="\n".($i+1).' — '.achbotPromotionLiteralExcerpt($name,160).' — '.achbotPromotionLiteralExcerpt(achbotMethodPolicyEditorLabel($item['expression'],$editors),160);
            $add($name,'entry_'.$i);
        }
        if (!$items) $title.="\n".achbotMessage('method_policy.no_items');
        $nav($page,$pages);
        $add(match($e['section']){
            'access'=>achbotMessage('method_policy.new_path'),
            'mandatory'=>achbotMessage('method_policy.new_constraint')},'add');
    } elseif ($screen==='tree') {
        $copy=$e;$root=&achbotMethodPolicyEditorRoot($copy);$node=achbotConditionTreeNode($root,$e['path']);
        $summary=$node['kind']==='customer' && $node['args']['kind']==='users'
            ?achbotPaymentSelectedUserSummary($node['args']['ids'])
            :achbotMethodPolicyEditorLabel($node,$editors);
        $title.="\n\n".$sections[$e['section']]."\n".achbotMethodPolicyEditorSectionHelp($e['section']);
        if ($e['path']) $title.="\n".achbotMessage('payment.promotions.condition_path',['path'=>\AchBot\Presentation\Text\isolateLtr(implode('.',array_map(static fn($i)=>$i+1,$e['path'])))]);
        $title.="\n".$summary;
        $stageRoot=!$e['path'] && (!empty($e['stages']) || isset($e['pending_rule']));
        if (!$e['path'] && empty($e['stages'])) {
            $item=$e['pending_rule']??$draft[$e['section']][$e['entry']];
            if ($item['name']!=='') $title.="\n".achbotPromotionLiteralExcerpt($item['name'],512);
            $title.="\n".($item['enabled']?achbotMessage('method_policy.enabled'):achbotMessage('method_policy.paused'));
            if (!$stageRoot || !empty($node['conditions'])) {
                $add(($item['enabled']?achbotMessage('method_policy.pause'):achbotMessage('method_policy.enable')),'toggle');
                $add(achbotMessage('method_policy.rename'),'name');
            }
        }
        if (isset($node['conditions'])) {
            $title.="\n".achbotPromoGuideGroupMeaning($node['kind'])."\n".achbotMessage('method_policy.group_intro');
            if (!$node['conditions']) $title.="\n".achbotMessage('payment.promotions.group_empty_help');
            $pages=max(1,(int)ceil(count($node['conditions'])/10));$page=min($e['page'],$pages-1);
            foreach (array_slice($node['conditions'],$page*10,10,true) as $i=>$child) {
                $title.="\n".($i+1).' — '.achbotPromotionLiteralExcerpt(achbotMethodPolicyEditorLabel($child,$editors),160);
                $add(achbotMessage('payment.promotions.edit_condition_number',['number'=>$i+1]),'child_'.$i);
            }
            $nav($page,$pages);
            $add(achbotMessage('payment.promotions.guide_add_condition'),'add_leaf');
            $add(achbotMessage('payment.promotions.guide_add_group'),'subgroup');
        }
        if (!isset($node['conditions']) && (!empty($editors[$node['kind']]['fields']) || ($editors[$node['kind']]['audience']??false)))
            $add(achbotMessage('payment.promotions.edit_value'),'edit_leaf');
        if (!$stageRoot) $add(achbotMessage(isset($node['conditions'])?'method_policy.replace_group':'payment.promotions.change_condition_type'),'replace_leaf');
        if (!isset($node['conditions'])) $title.="\n".achbotMessage('payment.promotions.convert_group_help');
        if (isset($node['conditions'])) $add(achbotConditionTreeCombinationLabel($node),'combination');
        else foreach (achbotConditionTreeGroupChoices() as $kind=>$name) $add($name,'group_'.$kind);
        if ($stageRoot) {
            if (!empty($node['conditions'])) $add(achbotMessage(!empty($e['stages'])?'payment.customer_groups.group_confirm':
                ($e['section']==='access'?'method_policy.confirm_path':'method_policy.confirm_constraint')),'confirm_tree');
        } else $add(achbotMessage(!$e['path']?'method_policy.remove_path':'method_policy.remove'),'remove');
    } elseif ($screen==='group_choice') {
        $title=achbotMessage('payment.promotions.choose_group_help');
        foreach (achbotConditionTreeGroupChoices() as $kind=>$name) {
            $title.="\n\n".$name.': '.achbotPromoGuideGroupMeaning($kind);
            $add($name,'newgroup_'.$kind);
        }
    } elseif ($screen==='fields') {
        $copy=$e;$root=&achbotMethodPolicyEditorRoot($copy);$node=achbotConditionTreeNode($root,$e['path']);
        $title.="\n\n".achbotMethodPolicyEditorLabel($node,$editors);
        foreach ($editors[$node['kind']]['fields'] as $key=>$field) {
            $value=$node['args'][$key];
            $shown=isset($field['choices'])?$field['choices'][$value]:(string)$value;
            $add($field['label'].': '.$shown,'edit_field_'.$key);
        }
    } elseif ($screen==='types') {
        $title.="\n\n".achbotMessage('method_policy.choose_type')."\n".achbotMessage('method_policy.help_choose_type');
        foreach ($editors as $kind=>$meta)
            $add($meta['label'],'type_'.$kind);
    } elseif ($screen==='form') {
        $form=$e['form'];$fields=$editors[$form['kind']]['fields'];$field=$fields[array_keys($fields)[$form['index']]];
        $title.="\n\n".$field['label']."\n".achbotMethodPolicyEditorTypeHelp($form['kind']);
        if (!empty($form['single_edit'])) {
            $value=$form['args'][array_keys($fields)[$form['index']]];
            $title.="\n".achbotMessage('payment.promotions.current_value',['value'=>isset($field['choices'])?$field['choices'][$value]:(string)$value]);
        }
        if (isset($field['choices'])) foreach ($field['choices'] as $key=>$name) $add($name,'choice_'.$key);
        else $title.="\n".achbotMessage('method_policy.input');
    } elseif (in_array($screen,['name','new_name'],true)) $title.="\n\n".achbotMessage('method_policy.name_input');
    elseif ($screen==='audience') {
        $a=$e['audience'];$a['token']=$e['token'];
        [$body,$markup]=achbotPromoGuideView($db,$a);
        $rows=json_decode($markup,true,512,JSON_THROW_ON_ERROR)['inline_keyboard'];
        $prefix='gr|p|'.$e['token'].'_';
        foreach ($rows as &$row) foreach ($row as &$button)
            if (str_starts_with($button['callback_data']??'',$prefix))
                $button['callback_data']=$prefix.'aud_'.substr($button['callback_data'],strlen($prefix));
        unset($row,$button);
        // The root audience guide has one Done to apply into the payment
        // draft; the additional Back discards only this leaf-edit operation.
        if ($a['guide']['screen']==='tree' && !$a['guide']['path'] && empty($a['guide']['stages']))
            $rows[]=achbotMethodPolicyEditorRow($e,achbotMessage('payment.customer_groups.back'),'back');
        return [$body,achbotGatewayAdminMarkup($rows)];
    } elseif ($screen==='preview') {
        $frame=[Rich\heading($label,1),Rich\paragraph(achbotMessage('method_policy.draft'))];
        $pages=achbotMethodPolicyEditorPreview($db,$draft,$editors,$frame);
        if (($e['mode']??null)==='exemption') $pages=[...achbotMethodPolicyExemptionDeltaPages($e,$frame,$editors),...$pages];
        $page=min($e['page'],count($pages)-1);
        $rich=Rich\document([...$frame,
            Rich\paragraph(achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>count($pages)])),...$pages[$page]]);
        $detailHeading=achbotMessage('payment.promotions.full_user_ids');
        if ($page>0) $add('‹ '.achbotMessage('payment.promotions.first'),'page_'.($page-1));
        if ($page+1<count($pages)) {
            $detail=($pages[$page+1][0]['text']??null)===$detailHeading && ($pages[$page][0]['text']??null)!==$detailHeading;
            $add($detail?$detailHeading:achbotMessage('payment.promotions.next').' ›','page_'.($page+1));
        }
        $add(achbotMessage('method_policy.save'),'save');
        if (achbotMethodPolicyEditorDirty($e)) $add(achbotMessage('method_policy.discard'),'discard');
    } elseif ($screen==='test_input') $title.="\n\n".achbotMessage('method_policy.test_input');
    elseif ($screen==='test_route') {
        $title=achbotMessage('method_policy.route');
        foreach (achbotMethodPolicyRouteLabels() as $key=>$name) $add($name,'route_'.$key);
    }
    elseif ($screen==='test_result') {
        $frame=[Rich\heading($label.' — '.achbotMessage('method_policy.test'),1),
            Rich\paragraph(achbotMessage('payment.promotions.check_subject',['id'=>$e['test']['actor']])),
            Rich\paragraph(achbotMessage('method_policy.amount').': '.number_format($e['test']['amount'])),
            Rich\paragraph(achbotMessage('method_policy.route').': '.achbotMethodPolicyRouteLabels()[$e['test']['route']]),
            Rich\paragraph(achbotMessage('method_policy.test_scope')),Rich\paragraph(achbotMessage('method_policy.test_individual'))];
        $pages=Rich\textPages(achbotMethodPolicyEditorTest($db,$state,$e,$now),[...$frame,Rich\pageIndicatorReserve(),
            Rich\paragraph(achbotMessage('method_policy.prompt_refreshed'))]);
        $page=min($e['page'],count($pages)-1);
        $rich=Rich\document([...$frame,
            Rich\paragraph(achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>count($pages)])),...$pages[$page]]);
        $nav($page,count($pages));
    }
    else throw new DomainException('payment_policy_editor_stale');
    if ($screen!=='home') $add(achbotMessage('payment.customer_groups.back'),'back');
    return [$rich??Rich\document([Rich\heading($label,1),Rich\paragraph($caption),Rich\paragraph(ltrim($title))]),achbotGatewayAdminMarkup($rows)];
}

/** Three-way merge by independent policy sections. A merged meaning must
 * be previewed again, not silently committed under the old preview. */
function achbotMethodPolicyEditorRebase(array &$e,array $current): bool {
    $hashes=achbotMethodPolicyEditorHashes($current);
    if ($hashes===$e['baseline']) return false;
    $draftHashes=achbotMethodPolicyEditorHashes($e['draft']);$merged=$e['draft'];
    foreach ($hashes as $section=>$hash) {
        if ($hash===$e['baseline'][$section]) continue;
        if ($draftHashes[$section]!==$e['baseline'][$section] && $draftHashes[$section]!==$hash)
            throw new DomainException('payment_policy_editor_overlap');
        $merged[$section]=$current[$section];
    }
    $e['baseline']=$hashes;$e['draft']=$merged;$e['page']=0;
    // A disjoint mandatory edit changes the overall preview, not the quick
    // access edit. Require a fresh token and a fresh explicit Save.
    if (($e['mode']??null)==='exemption') achbotMethodPolicyExemptionRebased($e,$current);
    else {$e['ready']=false;$e['screen']='home';}
    return true;
}
