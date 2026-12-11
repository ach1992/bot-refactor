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
    $e['mode']='exemption';$e['exemption']=['intent'=>$intent];
    $paths=achbotMethodPolicyExemptionPaths($policy);
    if (count($paths)>1) $e['screen']='exempt_select';
    else achbotMethodPolicyExemptionChoose($e,$paths?array_key_first($paths):null);
    return $e;
}
function achbotMethodPolicyExemptionChoose(array &$e,?int $index): void {
    $paths=achbotMethodPolicyExemptionPaths($e['draft']);
    if ($index!==null && !isset($paths[$index])) throw new DomainException('payment_policy_editor_stale');
    $origin=$index===null?null:$paths[$index];
    $id=$origin['id']??'access_exempt_users';
    if ($origin===null && in_array($id,array_column($e['draft']['access'],'id'),true))
        $id=bin2hex(random_bytes(8));
    $intent=$e['exemption']['intent'];
    $e['exemption']=['intent'=>$intent,'id'=>$id,'index'=>$index??count($e['draft']['access']),
        'origin'=>$origin,'activate'=>false,'query'=>[]];
    $e['screen']=$intent==='list'?'exempt_list':
        ($origin!==null && !$origin['enabled']?'exempt_paused':'exempt_add_input');
    $e['page']=0;$e['ready']=false;
}
function achbotMethodPolicyExemptionCurrent(array $e): ?array {
    $id=$e['exemption']['id']??null;
    foreach (achbotMethodPolicyExemptionPaths($e['draft']) as $p) if ($p['id']===$id) return $p;
    return null;
}
function achbotMethodPolicyExemptionChanged(array $e): bool {
    return achbotMethodPolicyEditorHashes($e['draft'])!==$e['baseline'];
}
function achbotMethodPolicyExemptionPreview(array &$e,int $now): void {
    if (!achbotMethodPolicyExemptionChanged($e)) {
        $e['exemption']['no_change']=true;
        $e['screen']=$e['exemption']['intent']==='list'?'exempt_list':'exempt_add_input';
        $e['ready']=false;return;
    }
    $e['draft']=achbotMethodPolicyMethod($e['draft'],achbotMethodPolicyDefinitions($now));
    $e['screen']='preview';$e['page']=0;$e['ready']=true;
}
function achbotMethodPolicyExemptionInput(array &$e,string $text,int $now): void {
    $screen=$e['screen'];$x=&$e['exemption'];
    $current=achbotMethodPolicyExemptionCurrent($e);
    $ids=$current['expression']['args']['ids']??[];
    $value=achbotPromoGuideDigits($text);
    if ($screen==='exempt_search') {
        $x['query']=achbotPromoGuideParseUserSelection([],'numeric_add',$value);
        $e['screen']='exempt_list';$e['page']=0;return;
    }
    if (!in_array($screen,['exempt_add_input','exempt_remove_input'],true))
        throw new DomainException('payment_policy_editor_stale');
    $new=achbotPromoGuideParseUserSelection($ids,$screen==='exempt_add_input'?'numeric_add':'numeric_remove',$value);
    // No silent reactivation of a paused path.
    if ($screen==='exempt_add_input' && $current!==null && !$current['enabled'] && !$x['activate'])
        throw new DomainException('payment_policy_editor_stale');
    $paths=&$e['draft']['access'];
    $index=array_search($x['id'],array_column($paths,'id'),true);
    if ($index!==false && $current===null) throw new DomainException('payment_policy_editor_stale');
    if (!$new) {
        if ($index!==false) array_splice($paths,$index,1);
    } else {
        $rule=$current??$x['origin']??achbotMethodPolicyPath($x['id'],
            achbotMethodPolicyFromAudience(['kind'=>'users','ids'=>$new]));
        if ($x['activate']) $rule['enabled']=true;
        $rule['expression']=achbotMethodPolicyFromAudience(['kind'=>'users','ids'=>$new]);
        if ($index===false) array_splice($paths,min($x['index'],count($paths)),0,[$rule]);
        else $paths[$index]=$rule;
    }
    $x['query']=[];unset($x['no_change']);
    achbotMethodPolicyExemptionPreview($e,$now);
}
function achbotMethodPolicyExemptionAction(array &$e,string $action,int $now): void {
    $screen=$e['screen'];$x=&$e['exemption'];
    if ($action==='back') {
        if ($screen==='preview') {
            $e['screen']=$x['intent']==='list'?'exempt_list':'exempt_add_input';$e['page']=0;$e['ready']=false;return;
        }
        if (in_array($screen,['exempt_search','exempt_remove_input'],true) ||
            ($screen==='exempt_add_input' && $x['intent']==='list')) {
            $e['screen']='exempt_list';$e['page']=0;return;
        }
        if (achbotMethodPolicyExemptionChanged($e)) {achbotMethodPolicyExemptionPreview($e,$now);return;}
        throw new DomainException('payment_policy_editor_stale');
    }
    if (in_array($screen,['exempt_select','exempt_list','preview'],true) &&
        preg_match('/\Apage_([0-9]+)\z/D',$action,$m)) {
        $e['page']=achbotPromotionInputInt($m[1]);return;
    }
    if ($screen==='exempt_select' && preg_match('/\Aexempt_path_([0-9]+)\z/D',$action,$m)) {
        achbotMethodPolicyExemptionChoose($e,achbotPromotionInputInt($m[1]));return;
    }
    if ($screen==='exempt_paused' && $action==='exempt_enable') {
        $x['activate']=true;$e['screen']='exempt_add_input';return;
    }
    if ($screen==='exempt_paused' && $action==='exempt_new') {
        // Choose a new independent path, preserving the paused original.
        $intent=$x['intent'];$x['intent']='add';achbotMethodPolicyExemptionChoose($e,null);
        $e['exemption']['intent']=$intent;return;
    }
    if ($screen==='exempt_list') {
        unset($x['no_change']);
        $current=achbotMethodPolicyExemptionCurrent($e);
        if ($action==='exempt_add_input') {
            $e['screen']=$current!==null && !$current['enabled']?'exempt_paused':'exempt_add_input';return;
        }
        if ($action==='exempt_remove_input' && $current!==null) {$e['screen']='exempt_remove_input';return;}
        if ($action==='exempt_search' && $current!==null) {$e['screen']='exempt_search';return;}
        if ($action==='exempt_clear_search') {$x['query']=[];$e['page']=0;return;}
        if ($action==='preview') {achbotMethodPolicyExemptionPreview($e,$now);return;}
    }
    throw new DomainException('payment_policy_editor_stale');
}
function achbotMethodPolicyExemptionDeltaPages(array $e,array $frame): array {
    $origin=$e['exemption']['origin'];$current=achbotMethodPolicyExemptionCurrent($e);
    $before=$origin['expression']['args']['ids']??[];$after=$current['expression']['args']['ids']??[];
    $added=array_values(array_diff($after,$before));$removed=array_values(array_diff($before,$after));
    $items=[];
    foreach ([[achbotMessage('method_policy.exempt_added'),$added],[achbotMessage('method_policy.exempt_removed'),$removed]] as [$label,$ids]) {
        $lines=array_map(static fn($chunk)=>\AchBot\Presentation\Text\isolateLtr(implode(achbotMessage('payment.promotions.guide_separator'),$chunk)),array_chunk($ids,10));
        $items[]=['intro'=>[Rich\heading($label.': '.count($ids),4)],
            'lines'=>$lines?:[achbotMessage('method_policy.no_items')]];
    }
    $status=static fn(?array $path)=>$path===null?achbotMessage('method_policy.no_items'):
        achbotMessage($path['enabled']?'method_policy.enabled':'method_policy.paused');
    $items[]=['intro'=>[Rich\heading(achbotMessage('method_policy.exempt_status'),4)],
        'lines'=>[$status($origin).' ← '.$status($current)]];
    return Rich\textPages([['intro'=>[Rich\heading(achbotMessage('method_policy.exempt_change'))],'items'=>$items]],
        [...$frame,Rich\pageIndicatorReserve(),Rich\paragraph(achbotMessage('method_policy.prompt_refreshed'))]);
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
        foreach (array_slice($paths,$page*10,10,true) as $index=>$p) {
            $label=achbotMethodPolicyEditorPathLabel($p,$editors);
            $blocks[]=Rich\paragraph(achbotPromotionLiteralExcerpt($label,512).' — '.count($p['expression']['args']['ids']));
            $add($label,'exempt_path_'.$index);
        }
        $nav($page,$pages);
    } elseif ($screen==='exempt_paused') {
        $blocks[]=Rich\paragraph(achbotMessage('method_policy.exempt_paused'));
        $add(achbotMessage('method_policy.exempt_enable'),'exempt_enable');
        $add(achbotMessage('method_policy.exempt_new'),'exempt_new');
    } else {
        $current=achbotMethodPolicyExemptionCurrent($e);
        $ids=$current['expression']['args']['ids']??[];
        if ($current!==null) $blocks[]=Rich\paragraph(achbotPromotionLiteralExcerpt(achbotMethodPolicyEditorPathLabel($current,$editors),512));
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
