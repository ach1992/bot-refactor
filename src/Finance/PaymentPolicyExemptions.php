<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
use AchBot\Presentation\AdminRich as Rich;

/** Quick access exemptions are ordinary independently enabled users paths.
 * Never reinterpret a compound expression or bypass a mandatory rule. */
function achbotMethodPolicyExemptionPaths(array $policy): array {
    return array_filter($policy['access'],static fn($p)=>$p['expression']['kind']==='customer' &&
        ($p['expression']['args']['kind']??null)==='users');
}
function achbotMethodPolicyExemptionNew(string $method,array $policy,string $intent): array {
    $e=achbotMethodPolicyEditorNew($method,$policy);
    $e['mode']='exemption';
    $paths=achbotMethodPolicyExemptionPaths($policy);
    // The immutable saved simple-path projection is used only for the
    // complete draft delta. Selection and form intent cannot replace it.
    $e['exemption']=['intent'=>$intent,'baseline_paths'=>$paths,'id'=>null,'query'=>[]];
    if (count($paths)>1) $e['screen']='exempt_select';
    else achbotMethodPolicyExemptionChoose($e,$paths?array_key_first($paths):null);
    return $e;
}
function achbotMethodPolicyExemptionEntry(array $policy,?string $id): ?array {
    if ($id===null) return null;
    foreach (achbotMethodPolicyExemptionPaths($policy) as $index=>$p)
        if ($p['id']===$id) return ['index'=>$index,'path'=>$p];
    return null;
}
function achbotMethodPolicyExemptionCurrent(array $e): ?array {
    return achbotMethodPolicyExemptionEntry($e['draft'],$e['exemption']['id'])['path']??null;
}
function achbotMethodPolicyExemptionBeginAdd(array &$e): void {
    $x=&$e['exemption'];unset($x['add'],$x['no_change']);
    $current=achbotMethodPolicyExemptionCurrent($e);
    if ($current!==null && !$current['enabled']) {$e['screen']='exempt_paused';return;}
    $x['add']=['id'=>$current['id']??null,'activate'=>false];
    $e['screen']='exempt_add_input';
}
function achbotMethodPolicyExemptionChoose(array &$e,?int $index): void {
    $paths=achbotMethodPolicyExemptionPaths($e['draft']);
    if ($index!==null && !isset($paths[$index])) throw new DomainException('payment_policy_editor_stale');
    $x=&$e['exemption'];
    if (($e['screen']??null)==='exempt_select') $x['selection_page']=$e['page'];
    $x['id']=$index===null?null:$paths[$index]['id'];$x['query']=[];
    unset($x['add'],$x['no_change']);
    $e['page']=0;$e['ready']=false;
    if ($x['intent']==='list') $e['screen']='exempt_list';
    else achbotMethodPolicyExemptionBeginAdd($e);
}
function achbotMethodPolicyExemptionChanged(array $e): bool {
    return achbotMethodPolicyEditorHashes($e['draft'])!==$e['baseline'];
}
function achbotMethodPolicyExemptionResume(array &$e): void {
    $x=&$e['exemption'];unset($x['add'],$x['no_change']);
    if (achbotMethodPolicyExemptionCurrent($e)===null) $x['id']=null;
    $e['page']=0;$e['ready']=false;
    if ($x['intent']==='list') $e['screen']='exempt_list';
    else achbotMethodPolicyExemptionBeginAdd($e);
}
function achbotMethodPolicyExemptionPreview(array &$e,int $now): void {
    unset($e['exemption']['add']);
    if (!achbotMethodPolicyExemptionChanged($e)) {
        achbotMethodPolicyExemptionResume($e);
        $e['exemption']['no_change']=true;
        return;
    }
    $e['draft']=achbotMethodPolicyMethod($e['draft'],achbotMethodPolicyDefinitions($now));
    $e['screen']='preview';$e['page']=0;$e['ready']=true;
}
function achbotMethodPolicyExemptionNewId(array $e): string {
    // Deleting a path ends that identity within this draft. Adding later
    // creates a new active path, not a resurrection of its paused origin.
    $ids=array_merge(array_column($e['draft']['access'],'id'),array_column($e['exemption']['baseline_paths'],'id'));
    $id='access_exempt_users';
    while (in_array($id,$ids,true)) $id=bin2hex(random_bytes(8));
    return $id;
}
function achbotMethodPolicyExemptionInput(array &$e,string $text,int $now): void {
    $screen=$e['screen'];$x=&$e['exemption'];
    $value=achbotPromoGuideDigits($text);
    if ($screen==='exempt_search') {
        $x['query']=achbotPromoGuideParseUserSelection([],'numeric_add',$value);
        $e['screen']='exempt_list';$e['page']=0;return;
    }
    if (!in_array($screen,['exempt_add_input','exempt_remove_input'],true))
        throw new DomainException('payment_policy_editor_stale');
    $adding=$screen==='exempt_add_input';
    $activate=false;
    if ($adding) {
        $form=$x['add']??null;
        if (!is_array($form)) throw new DomainException('payment_policy_editor_stale');
        $id=$form['id'];$activate=$form['activate'];
        // A confirmed activation is bound to this exact add form/target.
        if ($id!==null && $id!==$x['id']) throw new DomainException('payment_policy_editor_stale');
    } else $id=$x['id'];
    $entry=achbotMethodPolicyExemptionEntry($e['draft'],$id);
    $current=$entry['path']??null;
    if (($id!==null && $current===null) || (!$adding && $current===null) ||
        ($adding && $current!==null && !$current['enabled'] && !$activate))
        throw new DomainException('payment_policy_editor_stale');
    $ids=$current['expression']['args']['ids']??[];
    $new=achbotPromoGuideParseUserSelection($ids,$adding?'numeric_add':'numeric_remove',$value);
    $paths=&$e['draft']['access'];
    if (!$new) {
        if ($entry!==null) array_splice($paths,$entry['index'],1);
        $x['id']=null;
    } else {
        $rule=$current??achbotMethodPolicyPath(achbotMethodPolicyExemptionNewId($e),
            achbotMethodPolicyFromAudience(['kind'=>'users','ids'=>$new]));
        if ($adding && $activate) $rule['enabled']=true;
        $rule['expression']=achbotMethodPolicyFromAudience(['kind'=>'users','ids'=>$new]);
        if ($entry===null) $paths[]=$rule;
        else $paths[$entry['index']]=$rule;
        $x['id']=$rule['id'];
    }
    $x['query']=[];unset($x['add'],$x['no_change']);
    achbotMethodPolicyExemptionPreview($e,$now);
}
/** Resolve Back once, for both navigation and the admin's atomic exit.
 * Leaving an input never carries its activation choice to another form. */
function achbotMethodPolicyExemptionBackTarget(array $e): string {
    $screen=$e['screen'];$intent=$e['exemption']['intent'];
    if ($screen==='preview') return $intent==='list'?'exempt_list':'resume_add';
    if (in_array($screen,['exempt_search','exempt_remove_input'],true) ||
        ($intent==='list' && in_array($screen,['exempt_add_input','exempt_paused'],true)))
        return 'exempt_list';
    $paths=achbotMethodPolicyExemptionPaths($e['draft']);
    if (in_array($screen,['exempt_list','exempt_add_input','exempt_paused'],true) &&
        (count($paths)>1 || ($paths && $e['exemption']['id']===null))) return 'exempt_select';
    return achbotMethodPolicyExemptionChanged($e)?'preview':'detail';
}
function achbotMethodPolicyExemptionAction(array &$e,string $action,int $now): void {
    $screen=$e['screen'];$x=&$e['exemption'];
    if ($action==='back') {
        $target=achbotMethodPolicyExemptionBackTarget($e);
        unset($x['add'],$x['no_change']);$e['ready']=false;$e['page']=0;
        if ($target==='preview') achbotMethodPolicyExemptionPreview($e,$now);
        elseif ($target==='resume_add') achbotMethodPolicyExemptionResume($e);
        elseif ($target==='detail') throw new DomainException('payment_policy_editor_stale');
        else {
            $e['screen']=$target;
            if ($target==='exempt_select') $e['page']=min($x['selection_page']??0,
                intdiv(max(0,count(achbotMethodPolicyExemptionPaths($e['draft']))-1),10));
        }
        return;
    }
    if (in_array($screen,['exempt_select','exempt_list','preview'],true) &&
        preg_match('/\Apage_([0-9]+)\z/D',$action,$m)) {
        $e['page']=achbotPromotionInputInt($m[1]);return;
    }
    if ($screen==='exempt_select' && preg_match('/\Aexempt_path_([0-9]+)\z/D',$action,$m)) {
        achbotMethodPolicyExemptionChoose($e,achbotPromotionInputInt($m[1]));return;
    }
    if ($screen==='exempt_paused' && in_array($action,['exempt_enable','exempt_new'],true)) {
        $current=achbotMethodPolicyExemptionCurrent($e);
        if ($current===null || $current['enabled']) throw new DomainException('payment_policy_editor_stale');
        $x['add']=$action==='exempt_enable'?['id'=>$current['id'],'activate'=>true]:['id'=>null,'activate'=>false];
        $e['screen']='exempt_add_input';return;
    }
    if ($screen==='exempt_list') {
        unset($x['no_change']);
        $current=achbotMethodPolicyExemptionCurrent($e);
        if ($action==='exempt_add_input') {achbotMethodPolicyExemptionBeginAdd($e);return;}
        if ($action==='exempt_remove_input' && $current!==null) {$e['screen']='exempt_remove_input';return;}
        if ($action==='exempt_search' && $current!==null) {$e['screen']='exempt_search';return;}
        if ($action==='exempt_clear_search') {$x['query']=[];$e['page']=0;return;}
    }
    if (in_array($screen,['exempt_list','exempt_select'],true) && $action==='preview') {
        achbotMethodPolicyExemptionPreview($e,$now);return;
    }
    throw new DomainException('payment_policy_editor_stale');
}
/** On an accepted rebase, refresh the saved projection even for a
 * convergent access edit. A no-op is not a new confirmation. */
function achbotMethodPolicyExemptionRebased(array &$e,array $current): void {
    $x=&$e['exemption'];$x['baseline_paths']=achbotMethodPolicyExemptionPaths($current);
    $x['query']=[];unset($x['add'],$x['no_change']);
    if (achbotMethodPolicyExemptionCurrent($e)===null) $x['id']=null;
    if (!achbotMethodPolicyExemptionChanged($e)) {
        achbotMethodPolicyExemptionResume($e);$x['no_change']=true;
    } else {$e['ready']=true;$e['screen']='preview';}
}
function achbotMethodPolicyExemptionDeltas(array $e): array {
    $before=[];$after=[];
    foreach ($e['exemption']['baseline_paths'] as $index=>$path) $before[$path['id']]=['index'=>$index,'path'=>$path];
    foreach (achbotMethodPolicyExemptionPaths($e['draft']) as $index=>$path) $after[$path['id']]=['index'=>$index,'path'=>$path];
    $changes=[];
    foreach ($before+$after as $id=>$unused) {
        $old=$before[$id]??null;$new=$after[$id]??null;
        if (($old['path']??null)===($new['path']??null)) continue;
        $oldIds=$old['path']['expression']['args']['ids']??[];$newIds=$new['path']['expression']['args']['ids']??[];
        $changes[]=['before'=>$old,'after'=>$new,'added'=>array_values(array_diff($newIds,$oldIds)),
            'removed'=>array_values(array_diff($oldIds,$newIds))];
    }
    return $changes;
}
/** Coordinates match the displayed access section, including compound
 * paths. Prefix first so even truncated same-name buttons differ. */
function achbotMethodPolicyExemptionPathLabel(array $path,int $index,array $editors): string {
    return ($index+1).' — '.achbotMethodPolicyEditorPathLabel($path,$editors);
}
function achbotMethodPolicyExemptionDeltaPages(array $e,array $frame,array $editors): array {
    $sections=[];
    $status=static fn(?array $entry)=>$entry===null?achbotMessage('method_policy.no_items'):
        achbotMessage($entry['path']['enabled']?'method_policy.enabled':'method_policy.paused');
    $label=static fn(?array $entry)=>$entry===null?achbotMessage('method_policy.no_items'):
        achbotPromotionLiteralExcerpt(achbotMethodPolicyExemptionPathLabel($entry['path'],$entry['index'],$editors),160);
    foreach (achbotMethodPolicyExemptionDeltas($e) as $change) {
        $before=$change['before'];$after=$change['after'];
        $items=[['intro'=>[Rich\heading(achbotMessage('method_policy.exempt_status'),4)],
            'lines'=>[$status($before).' ← '.$status($after)]]];
        foreach ([[achbotMessage('method_policy.exempt_added'),$change['added']],
            [achbotMessage('method_policy.exempt_removed'),$change['removed']]] as [$title,$ids]) {
            $lines=array_map(static fn($chunk)=>\AchBot\Presentation\Text\isolateLtr(implode(achbotMessage('payment.promotions.guide_separator'),$chunk)),array_chunk($ids,10));
            $items[]=['intro'=>[Rich\heading($title.': '.count($ids),4)],
                'lines'=>$lines?:[achbotMessage('method_policy.no_items')]];
        }
        $sections[]=['intro'=>[Rich\heading(achbotMessage('method_policy.exempt_change')),
            Rich\paragraph($label($before).' ← '.$label($after))],'items'=>$items];
    }
    return Rich\textPages($sections,[...$frame,Rich\pageIndicatorReserve(),
        Rich\paragraph(achbotMessage('method_policy.prompt_refreshed'))]);
}
function achbotMethodPolicyExemptionView(array $e,array $editors): array {
    $rows=[];$x=$e['exemption'];$screen=$e['screen'];$page=$e['page'];
    $add=static function(string $label,string $action) use(&$rows,$e):void {
        $rows[]=achbotMethodPolicyEditorRow($e,$label,$action);
    };
    $blocks=[Rich\heading(achbotPayUxAudienceMethods()[$e['method']],1),
        Rich\heading(achbotMessage('method_policy.exempt_users')),
        Rich\paragraph(achbotMessage('method_policy.exempt_help'))];
    if (achbotMethodPolicyExemptionChanged($e)) $blocks[]=Rich\paragraph(achbotMessage('method_policy.draft'));
    if ($x['no_change']??false) $blocks[]=Rich\paragraph(achbotMessage('method_policy.exempt_no_change'));
    $nav=static function(int $page,int $pages) use($add):void {
        if ($page>0) $add('‹ '.achbotMessage('payment.promotions.first'),'page_'.($page-1));
        if ($page+1<$pages) $add(achbotMessage('payment.promotions.next').' ›','page_'.($page+1));
    };
    if ($screen==='exempt_select') {
        $paths=achbotMethodPolicyExemptionPaths($e['draft']);
        $pages=max(1,(int)ceil(count($paths)/10));$page=min($page,$pages-1);
        $blocks[]=Rich\paragraph(achbotMessage('method_policy.exempt_select'));
        $blocks[]=Rich\paragraph(achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>$pages]));
        foreach (array_slice($paths,$page*10,10,true) as $index=>$p) {
            $label=achbotMethodPolicyExemptionPathLabel($p,$index,$editors);
            $blocks[]=Rich\paragraph(achbotPromotionLiteralExcerpt($label,120)."\n".achbotPaymentSelectedUserSummary($p['expression']['args']['ids']));
            $add($label,'exempt_path_'.$index);
        }
        $nav($page,$pages);
        if (achbotMethodPolicyExemptionChanged($e)) $add(achbotMessage('method_policy.preview'),'preview');
    } elseif ($screen==='exempt_paused') {
        $entry=achbotMethodPolicyExemptionEntry($e['draft'],$x['id']);
        if ($entry===null) throw new DomainException('payment_policy_editor_stale');
        $blocks[]=Rich\paragraph(achbotPromotionLiteralExcerpt(achbotMethodPolicyExemptionPathLabel($entry['path'],$entry['index'],$editors),120));
        $blocks[]=Rich\paragraph(achbotPaymentSelectedUserSummary($entry['path']['expression']['args']['ids']));
        $blocks[]=Rich\paragraph(achbotMessage('method_policy.exempt_paused'));
        $add(achbotMessage('method_policy.exempt_enable'),'exempt_enable');
        $add(achbotMessage('method_policy.exempt_new'),'exempt_new');
    } else {
        $id=$screen==='exempt_add_input'?($x['add']['id']??null):$x['id'];
        $entry=achbotMethodPolicyExemptionEntry($e['draft'],$id);$current=$entry['path']??null;
        $ids=$current['expression']['args']['ids']??[];
        if ($current!==null) $blocks[]=Rich\paragraph(achbotPromotionLiteralExcerpt(achbotMethodPolicyExemptionPathLabel($current,$entry['index'],$editors),512));
        if ($screen==='exempt_list') {
            $shown=$x['query']?array_values(array_intersect($ids,$x['query'])):$ids;
            $pages=max(1,(int)ceil(count($shown)/20));$page=min($page,$pages-1);
            $blocks[]=Rich\paragraph(Rich\label('selected_count').': '.count($ids));
            $blocks[]=Rich\paragraph(achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>$pages]));
            foreach (array_slice($shown,$page*20,20) as $id)
                $blocks[]=Rich\paragraph(\AchBot\Presentation\Text\isolateLtr((string)$id));
            if (!$shown) $blocks[]=Rich\paragraph(achbotMessage('method_policy.no_items'));
            $nav($page,$pages);
            $add(achbotMessage('method_policy.exempt_add'),'exempt_add_input');
            if ($ids) {
                $add(achbotMessage('method_policy.exempt_search'),'exempt_search');
                if ($x['query']) $add(achbotMessage('method_policy.exempt_clear_search'),'exempt_clear_search');
                $add(achbotMessage('payment.promotions.remove_user_ids'),'exempt_remove_input');
            }
            if (achbotMethodPolicyExemptionChanged($e)) $add(achbotMessage('method_policy.preview'),'preview');
        } elseif (in_array($screen,['exempt_add_input','exempt_remove_input','exempt_search'],true)) {
            $prompt=match($screen) {
                'exempt_add_input'=>achbotMessage('method_policy.exempt_add_prompt'),
                'exempt_remove_input'=>achbotMessage('method_policy.exempt_remove_prompt'),
                'exempt_search'=>achbotMessage('method_policy.exempt_search_prompt')
            };
            $blocks[]=Rich\paragraph($prompt);
        } else throw new DomainException('payment_policy_editor_stale');
    }
    $add(achbotMessage('legacy_buttons.back_button'),'back');
    if (achbotMethodPolicyExemptionChanged($e)) $add(achbotMessage('method_policy.discard'),'discard');
    return [Rich\document($blocks),achbotGatewayAdminMarkup($rows)];
}
