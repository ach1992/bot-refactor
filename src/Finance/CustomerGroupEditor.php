<?php
declare(strict_types=1);

if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionGuidedEditor.php';
require_once __DIR__.'/PromotionDrafts.php';

/** Telegram-only working state. The only persisted business drafts are the
 * snapshots explicitly saved through PromotionDrafts. All effective writes
 * use the same actor transaction and revision-bound draft/segment owners. */
function achbotGroupWorking(array $draft,?array $saved=null,?array $nav=null,string $screen='home'): array {
    $e=['group_session'=>true,'token'=>bin2hex(random_bytes(8)),'screen'=>$screen,
        'field'=>null,'stages'=>[],'page'=>0]+achbotPromotionWorkingState($draft,$saved);
    if ($nav!==null) $e['nav']=$nav;
    return $e;
}
function achbotGroupDraft(array $record, bool $similar=false): array {
    return ['mode'=>'segment','id'=>$similar?null:$record['id'],'revision'=>$similar?null:$record['revision'],
        'title'=>$similar?'':$record['title'],'definition'=>achbotSegmentSourceDefinition($record)];
}
function achbotGroupSaveLocked(mysqli $db,int $actor,int $primary,array $e): void {
    $draft=$e['draft'];
    achbotPromotionEditorApply($draft,'title',$draft['title'],time());
    achbotAudienceValidate($draft['definition'],time());
    achbotPromotionWorkingSaveLocked($db,$actor,$primary,$e);
}
function achbotGroupPreview(mysqli $db,int $actor,int $primary,array $e,int $now): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
        throw new RuntimeException('group_preview_begin');
    try {
        $facts=achbotPromotionWorkingFacts($db,$actor,$primary,$e,'apply',$now,false);
        $stats=achbotAudienceSetComparison($db,$facts['previous']['definition']??null,$e['draft']['definition'],$now);
        $projection=achbotGroupProjectionHash($db,$e['draft']['definition']);
        if (!$db->commit()) throw new RuntimeException('group_preview_commit');
        return ['token'=>$facts['token'],'stats'=>$stats,'content'=>achbotPromotionWorkingHash($e['draft']),'projection'=>$projection];
    } catch (Throwable $error) {$db->rollback();throw $error;}
}
function achbotGroupConfirmLocked(mysqli $db,int $actor,int $primary,array $e,int $now): int {
    if (!isset($e['preview']['token']) || !hash_equals($e['preview']['content'],achbotPromotionWorkingHash($e['draft'])))
        throw new DomainException('promotion_preview_stale');
    achbotGroupVerifyProjection($db,$e);
    // The saved snapshot (if any) and final completion receipt change only
    // inside the caller's actor transaction. Failure rolls both back.
    achbotGroupSaveLocked($db,$actor,$primary,$e);
    return achbotPromotionDraftApplyLocked($db,$actor,$primary,$e['working_key'],'apply',$e['preview']['token'],$now);
}
function achbotGroupRow(array $e,string $label,string $action): array {
    return [achbotPromotionButton(achbotPromotionEditorLabel($label,64),'promoSG_'.$e['token'].'_'.$action)];
}
function achbotGroupBack(array $e): array {
    return achbotGroupRow($e,achbotMessage('payment.customer_groups.back'),'back');
}
function achbotGroupHtml(string $text): string {
    return htmlspecialchars($text,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
}
function achbotGroupViewText(string $title,array $lines,array $rows): array {
    $text=$title.($lines?"\n\n".implode("\n",$lines):'');
    return [achbotGroupHtml(achbotPromotionLiteralExcerpt($text,4096)),achbotPromotionKeyboard($rows)];
}
function achbotGroupMetrics(): array {
    return ['age'=>[achbotMessage('payment.customer_groups.age'),achbotMessage('payment.customer_groups.age_help')],
        'wallet'=>[achbotMessage('payment.customer_groups.wallet'),achbotMessage('payment.customer_groups.wallet_help')],
        'net'=>[achbotMessage('payment.customer_groups.net'),achbotMessage('payment.customer_groups.net_help')],
        'topup'=>[achbotMessage('payment.customer_groups.topup'),achbotMessage('payment.customer_groups.topup_help')],
        'buy'=>[achbotMessage('payment.customer_groups.buy'),achbotMessage('payment.customer_groups.buy_help')],
        'renew'=>[achbotMessage('payment.customer_groups.renew'),achbotMessage('payment.customer_groups.renew_help')],
        'volume'=>[achbotMessage('payment.customer_groups.volume'),achbotMessage('payment.customer_groups.volume_help')],
        'time'=>[achbotMessage('payment.customer_groups.time'),achbotMessage('payment.customer_groups.time_help')]];
}
function achbotGroupOperators(): array {
    return ['at_least'=>achbotMessage('payment.promotions.guide_at_least'),
        'at_most'=>achbotMessage('payment.promotions.guide_at_most'),'exactly'=>achbotMessage('payment.customer_groups.exactly')];
}
function achbotGroupStatuses(): array {
    return ['stored'=>achbotMessage('payment.customer_groups.stored'),'no_stored'=>achbotMessage('payment.customer_groups.no_stored'),'valid'=>achbotMessage('payment.customer_groups.valid'),'no_valid'=>achbotMessage('payment.customer_groups.no_valid'),
        'expired'=>achbotMessage('payment.customer_groups.expired'),'expired_without_valid'=>achbotMessage('payment.customer_groups.expired_without_valid'),'expiring'=>achbotMessage('payment.customer_groups.expiring')];
}
function achbotGroupScopeLabels(): array {
    return ['servers'=>achbotMessage('payment.customer_groups.servers'),'categories'=>achbotMessage('payment.customer_groups.categories'),'plans'=>achbotMessage('payment.customer_groups.plans')];
}
function achbotGroupValuePrompt(string $metric,string $operator): string {
    $p=['operator'=>achbotGroupOperators()[$operator]];
    return match($metric) {
        'age'=>achbotMessage('payment.customer_groups.age_input',$p),'wallet'=>achbotMessage('payment.customer_groups.wallet_input',$p),'net'=>achbotMessage('payment.customer_groups.net_input',$p),
        'topup'=>achbotMessage('payment.customer_groups.topup_input',$p),'buy'=>achbotMessage('payment.customer_groups.buy_input',$p),'renew'=>achbotMessage('payment.customer_groups.renew_input',$p),
        'volume'=>achbotMessage('payment.customer_groups.volume_input',$p),'time'=>achbotMessage('payment.customer_groups.time_input',$p)
    };
}
function achbotGroupPeriodLabel(array $leaf): string {
    return empty($leaf['days'])?achbotMessage('payment.customer_groups.all_history'):achbotMessage('payment.customer_groups.recent_days',['days'=>$leaf['days']]);
}
function achbotGroupNumber(int $n): string {return number_format($n,0,'.',',');}
function achbotGroupPersianDigits(int $n): string {
    return strtr((string)$n,array_combine(str_split('0123456789'),preg_split('//u',"\u{06F0}\u{06F1}\u{06F2}\u{06F3}\u{06F4}\u{06F5}\u{06F6}\u{06F7}\u{06F8}\u{06F9}",-1,PREG_SPLIT_NO_EMPTY)));
}
function achbotGroupLeafLabel(array $node): string {
    if (isset($node['negated'])) {
        $positive=$node;unset($positive['negated']);
        return achbotConditionTreeNegationSummary(achbotGroupLeafLabel($positive),$node);
    }
    $kind=$node['kind'];
    if ($kind==='stage_ack') return achbotMessage('payment.campaigns.stage_ack',['stage'=>$node['stage']]);
    if ($kind==='campaign_unused') return achbotMessage('payment.campaigns.stage_unused');
    if ($kind==='campaign_eligible') return achbotMessage('payment.campaigns.stage_eligible');
    if ($kind==='stage_no_success') {
        $labels=achbotPaymentHistoryLabels();
        return achbotMessage('payment.campaigns.stage_no_success_label',['stage'=>$node['stage'],
            'operations'=>implode(' / ',array_map(static fn($m)=>$labels[$m],$node['metrics']))]);
    }
    if (achbotAudienceRichConditionKind($kind)) return achbotRichConditionLabel($node);
    $metric=achbotPromoGuideMetricForNode($node);
    if ($kind==='trial_received') return achbotMessage('payment.customer_groups.trial_line');
    if ($kind==='abandoned_buy') return achbotMessage('payment.customer_groups.abandoned_line',['period'=>achbotGroupPeriodLabel($node)]);
    if ($kind==='agent') return $node['value']?achbotMessage('payment.customer_groups.agents'):achbotMessage('payment.customer_groups.regular');
    if ($kind==='everyone') return achbotMessage('payment.promotions.guide_everyone');
    if ($kind==='users') return achbotMessage('payment.customer_groups.users').' — '.achbotMessage('payment.customer_groups.selected_count',['count'=>achbotGroupNumber(count($node['ids']))]);
    if ($kind==='referred') return isset($node['referrer'])?
        achbotMessage('payment.customer_groups.referrer_label',['id'=>\AchBot\Presentation\Text\isolateLtr((string)$node['referrer'])]):achbotMessage('payment.customer_groups.referral_any');
    if ($kind==='subscription') {
        $label=achbotGroupStatuses()[$node['status']];
        if (isset($node['days'])) $label.=' — '.achbotMessage('payment.promotions.preview_future_days',['days'=>$node['days']]);
        foreach ($node['scope']??[] as $f=>$ids) $label.=' — '.achbotPromoGuideScopeLabel($f).': '.count($ids);
        return $label;
    }
    if (in_array($kind,['all','any'],true)) return achbotPromoGuideGroupMeaning($kind).' ('.count($node['conditions']).')';
    $value=achbotGroupNumber($node[achbotPromoGuideLeafValueKey($node)]);
    $unit=in_array($kind,['wallet','net_spend'],true)?achbotMessage('labels.currency_toman_suffix'):($kind==='registered'?achbotMessage('payment.customer_groups.days_suffix'):'');
    $label=achbotGroupMetrics()[$metric][0].' — '.achbotGroupOperators()[$node['operator']].' '.$value.$unit;
    if (achbotPromoGuideLeafHasWindow($node)) $label.=' — '.achbotGroupPeriodLabel($node);
    return $label;
}
function achbotGroupTreeLines(array $node,string $prefix=''): array {
    if ($prefix==='' && $node===['kind'=>'everyone']) return [achbotMessage('payment.customer_groups.default')];
    $lines=[\AchBot\Presentation\AdminRich\conditionPrefix($prefix).achbotGroupLeafLabel($node)];
    foreach (achbotConditionTreeChildren($node,$prefix) as $coordinate=>$child)
        array_push($lines,...achbotGroupTreeLines($child,$coordinate));
    return $lines;
}
function achbotGroupDefinitionSections(mysqli $db,array $definition,string $heading,array $prefix=[],array $suffix=[]): array {
    $details=[];
    $lines=achbotAudienceProjectionLines($db,$definition,'',true,false,$details,
        static fn(array $node,string $path)=>$path===''&&$node===['kind'=>'everyone']?
            achbotMessage('payment.customer_groups.default'):achbotGroupLeafLabel($node));
    return array_merge([['heading'=>$heading,'lines'=>array_merge($prefix,$lines,$suffix)]],achbotAudienceIdDetailSections($details));
}
function achbotGroupProjectionHash(mysqli $db,array $definition): string {
    return hash('sha256',achbotServiceJson(achbotGroupDefinitionSections($db,$definition,'')));
}
function achbotGroupVerifyProjection(mysqli $db,array $e): void {
    if (!isset($e['preview']['projection']) ||
        !hash_equals($e['preview']['projection'],achbotGroupProjectionHash($db,$e['draft']['definition'])))
        throw new DomainException('promotion_preview_stale');
}
/** Single leaves remain intact until an actual edit. Root "everyone" is
 * the implicit empty tree; a nested explicit everyone is an ordinary leaf. */
function achbotGroupTree(array $e): array {
    if ($e['stages']) return achbotConditionTreeStagedRoot($e);
    $node=$e['draft']['definition'];
    if (isset($node['conditions'])) return $node;
    return ['kind'=>'all','conditions'=>$node===['kind'=>'everyone']?[]:[$node]];
}
function achbotGroupStoreTree(array &$e,array $node): void {
    if ($e['stages']) {$root=&achbotConditionTreeStagedRoot($e);$root=$node;}
    else {
        $previous=$e['draft']['definition'];
        if (!$node['conditions']) $e['draft']['definition']=['kind'=>'everyone'];
        elseif (!isset($previous['conditions']) && count($node['conditions'])===1 && $node['kind']==='all' && !isset($node['negated']) && $node['conditions'][0]!==['kind'=>'everyone'])
            $e['draft']['definition']=$node['conditions'][0];
        else $e['draft']['definition']=$node;
    }
}
function achbotGroupValidateWorking(array $e,array $leaf,int $now): void {
    if (isset($e['campaign_stage_parent'])) {
        require_once __DIR__.'/../Broadcast/CampaignStages.php';
        $deps=[];$refs=[];achbotCampaignStageCondition($GLOBALS['connection'],$leaf,$now,false,$deps,$refs);
    } else achbotAudienceValidate($leaf,$now);
}
function achbotGroupCommitLeaf(array &$e,array $leaf,int $now): void {
    achbotGroupValidateWorking($e,$leaf,$now);
    $node=achbotGroupTree($e);$index=$e['form']['index']??null;
    if ($index!==null && isset($node['conditions'][$index]['negated']) && !isset($leaf['conditions']))
        $leaf['negated']=true;
    $node=achbotConditionTreePutChild($node,$index,$leaf);
    achbotGroupStoreTree($e,$node);$e['screen']='tree';unset($e['form']);
}
function achbotGroupForm(array &$e,?int $index,string $screen='metrics'): void {
    $node=$index===null?null:(achbotGroupTree($e)['conditions'][$index]??null);
    if ($index!==null && $node===null) throw new DomainException('promotion_editor_stale');
    $e['form']=['index'=>$index,'original'=>$node];$e['screen']=$screen;
}
function achbotGroupOpenMetric(array &$e,string $metric,int $now): void {
    $f=&$e['form'];$f['metric']=$metric;unset($f['direct']);
    if ($metric==='users') {
        $f['ids']=($f['original']['kind']??null)==='users'?$f['original']['ids']:[];$e['screen']='users';
    } elseif ($metric==='referred') $e['screen']='referral';
    elseif ($metric==='subscription') $e['screen']='statuses';
    elseif ($metric==='abandoned') {$f['leaf']=['kind'=>'abandoned_buy'];$e['screen']='period';}
    elseif (($leaf=achbotPromoGuideMetricLeaf($metric))!==null) achbotGroupCommitLeaf($e,$leaf,$now);
    elseif (isset(achbotGroupMetrics()[$metric])) $e['screen']='operator';
    else throw new DomainException('promotion_editor_stale');
}
function achbotGroupListReset(array &$f,string $query=''): void {
    $f['query']=$query;$f['after']=0;$f['history']=[];
}
function achbotGroupToggle(array $ids,int $id): array {
    if (in_array($id,$ids,true)) return array_values(array_filter($ids,static fn($v)=>$v!==$id));
    $ids[]=$id;return $ids;
}
function achbotGroupListAction(array &$f,string $action): bool {
    if (preg_match('/^page_([0-9]+)$/D',$action,$m)) {
        $f['history'][]=$f['after']??0;$f['after']=achbotPromotionInputInt($m[1]);return true;
    }
    if ($action==='previous_page' && !empty($f['history'])) {$f['after']=array_pop($f['history']);return true;}
    return false;
}
function achbotGroupListNav(array $e,array $f,array $found,bool $more,array &$rows): void {
    if (!empty($f['history'])) $rows[]=achbotGroupRow($e,achbotMessage('payment.customer_groups.previous_page'),'previous_page');
    if ($more && $found) $rows[]=achbotGroupRow($e,achbotMessage('payment.promotions.next'),'page_'.end($found)['id']);
}
function achbotGroupInputScreen(string $screen): bool {
    return in_array($screen,['name','value','custom_days','expiry_days','referrer_input','users_input',
        'users_search','scope_search','check_input','members_search','draft_search','rich_fact_input'],true);
}
function achbotGroupFormOrigin(array $f): string {return $f['index']===null?'tree':'condition';}
function achbotGroupMetricParent(string $metric): string {
    return match($metric) {'wallet','net','topup'=>'finance','buy','renew','volume','time'=>'activity',
        'users','referred'=>'customer_type',default=>'metrics'};
}
function achbotGroupBackAction(array &$e): void {
    $screen=$e['screen'];$f=&$e['form'];
    switch ($screen) {
        case 'name': $e['screen']='home';break;
        case 'tree':
            if ($e['stages']) {$stage=achbotConditionTreeEndStage($e,'page');
                if ($stage['index']!==null) achbotGroupForm($e,$stage['index'],'condition');}
            else $e['screen']='home';
            break;
        case 'condition': $e['screen']='tree';unset($e['form']);break;
        case 'remove': $e['screen']='condition';break;
        case 'stage_success_metrics': $e['screen']='stage_ack_select';break;
        case 'stage_ack_select': $e['screen']='metrics';break;
        case 'metrics': $e['screen']=achbotGroupFormOrigin($f);if ($f['index']===null) unset($e['form']);break;
        case 'customer_type':case 'finance':case 'activity': $e['screen']='metrics';break;
        case 'statuses': $e['screen']=!empty($f['direct'])?'condition':'metrics';break;
        case 'operator': $e['screen']=!empty($f['direct'])?'condition':achbotGroupMetricParent($f['metric']);break;
        case 'value': $e['screen']=!empty($f['direct'])?'condition':'operator';break;
        case 'period': $e['screen']=!empty($f['direct'])?'condition':($f['metric']==='abandoned'?'metrics':'value');break;
        case 'custom_days': $e['screen']='period';break;
        case 'expiry_days': $e['screen']=($f['direct']??null)==='expiry'?'condition':'statuses';break;
        case 'referral': $e['screen']=!empty($f['direct'])?'condition':'customer_type';break;
        case 'referrer_input': $e['screen']='referral';break;
        case 'scope': $e['screen']=($f['direct']??null)==='scope'?'condition':($f['leaf']['status']==='expiring'?'expiry_days':'statuses');break;
        case 'scope_list': $e['screen']='scope';break;
        case 'scope_search': $e['screen']='scope_list';break;
        case 'users': $e['screen']=!empty($f['direct'])?'condition':'customer_type';break;
        case 'users_input':case 'users_list': $e['screen']='users';break;
        case 'users_search': $e['screen']=$f['search_return']??'users';break;
        case 'check_input':case 'check_result': $e['screen']=$e['check_return']??'home';break;
        case 'members_search': $e['screen']='members';break;
        case 'members': $e['screen']=$e['members_return']??'preview';break;
        case 'preview': $e['screen']='home';unset($e['preview']);break;
        case 'draft_search': $e['screen']='draft_list';break;
        case 'draft_detail': $e['screen']='draft_list';break;
        case 'draft_delete': $e['screen']='draft_detail';break;
        default: throw new DomainException('promotion_editor_stale');
    }
    if ($f===null) unset($e['form']);
}
function achbotGroupWorkingAction(mysqli $db,array &$e,string $action,int $now): void {
    $screen=$e['screen'];$f=&$e['form'];
    if (in_array($screen,['rich_fact','rich_fact_input'],true)) {
        $result=achbotRichConditionAction($db,$f['rich'],$action,$now);
        if ($result==='commit') achbotGroupCommitLeaf($e,$f['rich']['leaf'],$now);
        elseif ($result==='cancel') {$e['screen']=$f['rich_return'];unset($f['rich'],$f['rich_return']);}
        else $e['screen']=achbotRichConditionInputStep($f['rich'])?'rich_fact_input':'rich_fact';
        return;
    }
    if ($action==='back') {achbotGroupBackAction($e);return;}
    if ($screen==='home') {
        if ($action==='name') $e['screen']='name';
        elseif ($action==='conditions') {$e['screen']='tree';$e['page']=0;}
        elseif ($action==='check') {$e['screen']='check_input';$e['check_return']='home';}
        else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='tree') {
        $node=achbotGroupTree($e);
        if ($action==='add') achbotGroupForm($e,null);
        elseif ($action==='subgroup' && $node['conditions']) {
            achbotConditionTreeBeginStage($e,['kind'=>'all','conditions'=>[]],null,'page');
        } elseif ($action==='combination' && ($node['conditions']||$e['stages'])) {
            achbotGroupStoreTree($e,achbotConditionTreeToggleCombination($node));
        } elseif ($action==='negation' && $node['conditions']) {
            achbotGroupStoreTree($e,achbotConditionTreeToggleNegation($node));
        } elseif ($action==='group_confirm' && $e['stages']) {
            achbotGroupValidateWorking($e,$node,$now);$stage=achbotConditionTreeEndStage($e,'page');
            $e['form']=['index'=>$stage['index']];achbotGroupCommitLeaf($e,$node,$now);
        } elseif (preg_match('/^condition_([0-9]+)$/D',$action,$m)) {
            $index=achbotPromotionInputInt($m[1]);$child=$node['conditions'][$index]??null;
            if ($child===null) throw new DomainException('promotion_editor_stale');
            achbotGroupForm($e,$index,'condition');
        } elseif (preg_match('/^treepage_([0-9]+)$/D',$action,$m)) $e['page']=achbotPromotionInputInt($m[1]);
        else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='condition') {
        $leaf=$f['original'];$metric=achbotPromoGuideMetricForNode($leaf);
        if ($action==='type') {$e['screen']='metrics';unset($f['direct']);}
        elseif ($action==='negation') {
            $node=achbotConditionTreePutChild(achbotGroupTree($e),$f['index'],achbotConditionTreeToggleNegation($leaf));
            achbotGroupStoreTree($e,$node);$f['original']=$node['conditions'][$f['index']];
        } elseif ($action==='remove') $e['screen']='remove';
        elseif ($action==='edit_rich'&&achbotAudienceRichConditionKind($leaf['kind'])) {
            $f['rich']=achbotRichConditionStart($leaf['kind'],$leaf);$f['rich_return']='condition';$e['screen']='rich_fact';
        }
        elseif ($action==='nested' && isset($leaf['conditions'])) {
            achbotConditionTreeBeginStage($e,$leaf,$f['index'],'page');$e['screen']='tree';unset($e['form']);
        } elseif ($action==='operator' && isset($leaf['operator'])) {
            $f['metric']=$metric;$f['direct']='operator';$e['screen']='operator';
        } elseif ($action==='value' && achbotPromoGuideLeafValueKey($leaf)!==null) {
            $f['metric']=$metric;$f['operator']=$leaf['operator'];$f['direct']='value';$e['screen']='value';
        } elseif ($action==='window' && achbotPromoGuideLeafHasWindow($leaf)) {
            $f['metric']=$metric;$f['leaf']=$leaf;$f['direct']='window';$e['screen']='period';
        } elseif ($action==='selection' && in_array($leaf['kind'],['users','referred'],true)) {
            achbotGroupOpenMetric($e,$leaf['kind'],$now);$f['direct']='selection';
        } elseif ($action==='scope' && $leaf['kind']==='subscription') {
            $f['metric']='subscription';$f['leaf']=$leaf;$f['direct']='scope';$e['screen']='scope';
        } elseif ($action==='status' && $leaf['kind']==='subscription') {
            $f['metric']='subscription';$f['direct']='status';$e['screen']='statuses';
        } elseif ($action==='expiry' && $leaf['kind']==='subscription' && $leaf['status']==='expiring') {
            $f['leaf']=$leaf;$f['direct']='expiry';$e['screen']='expiry_days';
        } else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='remove' && $action==='confirm_remove') {
        $node=achbotConditionTreeRemoveChild(achbotGroupTree($e),$f['index']);achbotGroupStoreTree($e,$node);
        $e['page']=min($e['page'],intdiv(max(0,count($node['conditions'])-1),20)*20);
        $e['screen']='tree';unset($e['form']);
    } elseif ($screen==='stage_ack_select' && isset($e['campaign_stage_parent'])) {
        if (preg_match('/^stage_ack_page_([0-9]+)$/D',$action,$m)) $e['ack_page']=(int)$m[1];
        elseif (preg_match('/^stage_ack_([0-9]+)$/D',$action,$m) && isset(($prior=achbotCampaignStagePrior($e))[(int)$m[1]])) {
            $key=$prior[(int)$m[1]]['key'];
            if (($e['stage_fact']??'stage_ack')==='stage_no_success') {
                $f['stage_key']=$key;$f['metrics']=array_keys(achbotServiceHistoryTypes());$e['screen']='stage_success_metrics';
            } else achbotGroupCommitLeaf($e,['kind'=>'stage_ack','stage'=>$key],$now);
        }
        else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='stage_success_metrics' && isset($e['campaign_stage_parent'])) {
        if (preg_match('/^stage_metric_(buy|renew|volume|time)$/D',$action,$m)) {
            $f['metrics']=in_array($m[1],$f['metrics'],true)?array_values(array_diff($f['metrics'],[$m[1]])):[...$f['metrics'],$m[1]];
        } elseif ($action==='stage_metrics_confirm' && $f['metrics'])
            achbotGroupCommitLeaf($e,['kind'=>'stage_no_success','stage'=>$f['stage_key'],'metrics'=>$f['metrics']],$now);
        else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='metrics') {
        if (isset($e['campaign_stage_parent']) && in_array($action,['stage_ack','stage_no_success'],true)) {$e['screen']='stage_ack_select';$e['ack_page']=0;$e['stage_fact']=$action;}
        elseif (isset($e['campaign_stage_parent']) && in_array($action,['campaign_unused','campaign_eligible'],true)) achbotGroupCommitLeaf($e,['kind'=>$action],$now);
        elseif (in_array($action,['customer_type','finance','activity'],true)) $e['screen']=$action;
        elseif (achbotAudienceRichConditionKind($action)&&$action!=='activity') {
            $f['rich']=achbotRichConditionStart($action);$f['rich_return']='metrics';$e['screen']='rich_fact';
        }
        elseif (in_array($action,['age','subscription','trial','abandoned'],true)) achbotGroupOpenMetric($e,$action,$now);
        else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='activity'&&$action==='rich_activity') {
        $f['rich']=achbotRichConditionStart('activity');$f['rich_return']='activity';$e['screen']='rich_fact';
    } elseif (in_array($screen,['customer_type','finance','activity'],true)) {
        $allowed=match($screen){'customer_type'=>['everyone','nonagents','agents','users','referred'],
            'finance'=>['wallet','net','topup'],'activity'=>['buy','renew','volume','time']};
        if (!in_array($action,$allowed,true)) throw new DomainException('promotion_editor_stale');
        achbotGroupOpenMetric($e,$action,$now);
    } elseif ($screen==='referral') {
        if ($action==='any_referrer') achbotGroupCommitLeaf($e,['kind'=>'referred'],$now);
        elseif ($action==='specific_referrer') $e['screen']='referrer_input';
        else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='operator' && isset(achbotGroupOperators()[$action])) {
        if (($f['direct']??null)==='operator') {
            $leaf=$f['original'];$leaf['operator']=$action;achbotGroupCommitLeaf($e,$leaf,$now);
        } else {$f['operator']=$action;$e['screen']='value';}
    } elseif ($screen==='period') {
        if ($action==='custom') $e['screen']='custom_days';
        elseif ($action==='all' || in_array($action,['days_7','days_30','days_90','days_180','days_365'],true)) {
            $leaf=$f['leaf'];if ($action==='all') {if (array_key_exists('days',$leaf)) $leaf['days']=0;}else $leaf['days']=(int)substr($action,5);
            achbotGroupCommitLeaf($e,$leaf,$now);
        } else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='statuses' && isset(achbotGroupStatuses()[$action])) {
        $f['leaf']=['kind'=>'subscription','status'=>$action];
        if (($f['original']['kind']??null)==='subscription' && isset($f['original']['scope']))
            $f['leaf']['scope']=$f['original']['scope'];
        $e['screen']=$action==='expiring'?'expiry_days':'scope';
    } elseif ($screen==='scope') {
        if ($action==='confirm') achbotGroupCommitLeaf($e,$f['leaf'],$now);
        elseif (isset(achbotGroupScopeLabels()[$action])) {
            $f['scope_field']=$action;$f['scope_ids']=$f['leaf']['scope'][$action]??[];$f['selected']=false;achbotGroupListReset($f);
            $e['screen']='scope_list';
        } else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='scope_list') {
        if ($action==='all') {$f['scope_ids']=[];$f['selected']=false;achbotGroupListReset($f);}
        elseif ($action==='selected_scope') {$f['selected']=empty($f['selected']);achbotGroupListReset($f);}
        elseif ($action==='search') $e['screen']='scope_search';
        elseif ($action==='confirm') {
            $field=$f['scope_field'];if ($f['scope_ids']) $f['leaf']['scope'][$field]=achbotAudienceIds($f['scope_ids']);
            else unset($f['leaf']['scope'][$field]);
            if (empty($f['leaf']['scope'])) unset($f['leaf']['scope']);
            $e['screen']='scope';
        } elseif (preg_match('/^toggle_([1-9][0-9]*)$/D',$action,$m)) {
            $id=achbotPromotionInputInt($m[1],1);
            [$table,$key,,$where]=achbotPromoGuideListSpec($f['scope_field']);
            if (!in_array($id,$f['scope_ids'],true) && !achbotProviderRow($db,"SELECT $key FROM $table WHERE $key=? AND ($where)",'i',[$id]))
                throw new DomainException('promotion_target_unavailable');
            $f['scope_ids']=achbotGroupToggle($f['scope_ids'],$id);
            if (!empty($f['selected'])) achbotGroupListReset($f,$f['query']);
        } elseif (!achbotGroupListAction($f,$action)) throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='users') {
        if (in_array($action,['numeric_add','numeric_remove','numeric_replace'],true)) {
            $f['input']=$action;$e['screen']='users_input';
        } elseif ($action==='selected') {
            $f['selected']=true;achbotGroupListReset($f);$e['screen']='users_list';
        } elseif ($action==='search') {$f['search_return']='users';$f['selected']=false;$e['screen']='users_search';}
        elseif ($action==='confirm') achbotGroupCommitLeaf($e,['kind'=>'users','ids'=>achbotAudienceIds($f['ids'])],$now);
        else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='users_list') {
        if ($action==='search') {$f['search_return']='users_list';$e['screen']='users_search';}
        elseif (preg_match('/^toggle_([1-9][0-9]*)$/D',$action,$m)) {
            $id=achbotPromotionInputInt($m[1],1);
            if (!in_array($id,$f['ids'],true) && (!empty($f['selected']) ||
                !achbotProviderRow($db,'SELECT userid FROM users WHERE userid=?','i',[$id])))
                throw new DomainException('promotion_target_unavailable');
            $f['ids']=achbotGroupToggle($f['ids'],$id);
            if (!empty($f['selected'])) achbotGroupListReset($f,$f['query']);
        } elseif (!achbotGroupListAction($f,$action)) throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='check_result' && $action==='again') $e['screen']='check_input';
    else throw new DomainException('promotion_editor_stale');
}
function achbotGroupWorkingInput(array &$e,string $text,int $now): void {
    $screen=$e['screen'];$f=&$e['form'];$v=achbotPromoGuideDigits($text);
    if ($screen==='rich_fact_input') {
        achbotRichConditionInput($f['rich'],$text,$now);$e['screen']=achbotRichConditionInputStep($f['rich'])?'rich_fact_input':'rich_fact';
    } elseif ($screen==='name') {
        $e['draft']=achbotPromotionEditorApply($e['draft'],'title',$text,$now);$e['screen']='home';
    } elseif ($screen==='value') {
        $value=achbotPromotionInputInt($v,$f['metric']==='wallet'?-2147483648:0);
        if (($f['direct']??null)==='value') {
            $leaf=$f['original'];$leaf[achbotPromoGuideLeafValueKey($leaf)]=$value;achbotGroupCommitLeaf($e,$leaf,$now);
        } else {
            $leaf=achbotPromoGuideTypedLeaf($f['metric'],$f['operator'],$value);achbotAudienceValidate($leaf,$now);
            if (achbotPromoGuideLeafHasWindow($leaf)) {$f['leaf']=$leaf;$e['screen']='period';}
            else achbotGroupCommitLeaf($e,$leaf,$now);
        }
    } elseif ($screen==='custom_days') {
        $leaf=$f['leaf'];$leaf['days']=achbotPromotionInputInt($v,1,intdiv(PHP_INT_MAX,86400));achbotGroupCommitLeaf($e,$leaf,$now);
    } elseif ($screen==='expiry_days') {
        $f['leaf']['days']=achbotPromotionInputInt($v,1,intdiv(PHP_INT_MAX,86400));
        if (($f['direct']??null)==='expiry') achbotGroupCommitLeaf($e,$f['leaf'],$now);else $e['screen']='scope';
    } elseif ($screen==='referrer_input') {
        achbotGroupCommitLeaf($e,['kind'=>'referred','referrer'=>achbotPromotionInputInt(\AchBot\Presentation\Text\copiedNumericRuns($v),1)],$now);
    } elseif ($screen==='users_input') {
        $f['ids']=achbotPromoGuideParseUserSelection($f['ids'],$f['input'],$v);$e['screen']='users';
    } elseif (in_array($screen,['users_search','scope_search'],true)) {
        $query=trim($text);if ($query==='' || !mb_check_encoding($query,'UTF-8')) throw new InvalidArgumentException('promotion_search');
        achbotGroupListReset($f,$query);$e['screen']=$screen==='users_search'?'users_list':'scope_list';
    } elseif ($screen==='check_input') {
        $e['check_uid']=achbotPromotionInputInt(\AchBot\Presentation\Text\copiedNumericRuns($v),1);$e['screen']='check_result';$e['check_page']=0;
    } else throw new DomainException('promotion_editor_stale');
}

/** Presentation adapter: all controls have the current actor-session token.
 * Long condition projections use the existing rich-text paginator. */
function achbotGroupRichView(array $e,array $sections,array $rows): array {
    return achbotPromotionContentView(achbotPromotionRichPreviewPages($sections),$rows,$e['content_page']??0,
        static fn($label,$page)=>achbotGroupRow($e,$label,'contentpage_'.$page));
}
function achbotGroupCheckLines(mysqli $db,?int $row,array $node,int $now,string $prefix=''): array {
    $match=$row===null?null:achbotAudienceMatchFact($db,$row,$node,$now);
    $result=achbotMessage(match($match){true=>'payment.customer_groups.check_yes',false=>'payment.customer_groups.check_no',null=>'payment.customer_groups.check_unknown'});
    $lines=[];
    if ($prefix==='') $lines[]=achbotMessage('payment.promotions.check_overall',['result'=>$result]);
    $lines[]=\AchBot\Presentation\AdminRich\conditionPrefix($prefix).achbotGroupLeafLabel($node).' — '.$result;
    foreach ($node['conditions']??[] as $i=>$child) array_push($lines,...achbotGroupCheckLines($db,$row,$child,$now,$prefix.($i+1).'. '));
    return $lines;
}
function achbotGroupCheckSections(mysqli $db,array $e,int $now): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
        throw new RuntimeException('group_check_begin');
    try {
        $q=achbotProviderStatement($db,'SELECT id FROM users WHERE userid=? LIMIT 2','i',[$e['check_uid']]);
        $ids=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
        $row=count($ids)===1?(int)$ids[0]['id']:null;
        $draft=$e['draft'];
        $summary=[achbotMessage('payment.promotions.check_subject',['id'=>$e['check_uid']])];
        if ($row===null) $summary[]=achbotMessage('payment.promotions.check_identity_unknown');
        $sections=[['heading'=>achbotMessage('payment.customer_groups.check_title'),'lines'=>$summary]];
        $saved=$draft['id']===null?null:achbotSegmentAdminRecord($db,$draft['id'],$now);
        if ($draft['id']!==null && !$saved) throw new DomainException('promotion_missing');
        if ($saved!==null && $saved['definition']!==$draft['definition'] && empty($e['read_only']))
            $sections[]=['heading'=>achbotMessage('payment.promotions.check_current'),'lines'=>achbotGroupCheckLines($db,$row,$saved['definition'],$now)];
        $node=!empty($e['read_only'])?$saved['definition']:$draft['definition'];
        $sections[]=['heading'=>achbotMessage(!empty($e['read_only'])?'payment.promotions.check_current':'payment.promotions.check_proposed'),
            'lines'=>achbotGroupCheckLines($db,$row,$node,$now)];
        if (!$db->commit()) throw new RuntimeException('group_check_commit');
        return $sections;
    } catch (Throwable $error) {$db->rollback();throw $error;}
}
function achbotGroupMembersPage(mysqli $db,array $e,int $now): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
        throw new RuntimeException('group_members_begin');
    try {
        $f=$e['members']??[];$draft=$e['draft'];
        if (!empty($e['read_only'])) {
            $saved=achbotSegmentAdminRecord($db,$draft['id'],$now);
            if (!$saved) throw new DomainException('promotion_missing');
            $draft=achbotGroupDraft($saved);
        }
        $page=achbotAudienceEligiblePage($db,$draft['definition'],$now,$f['after']??0,$f['query']??'');
        if (!$db->commit()) throw new RuntimeException('group_members_commit');
        return $page;
    } catch (Throwable $error) {$db->rollback();throw $error;}
}
function achbotGroupDraftType(array $d): string {
    $new=($d['id']??$d['subject_id']??null)===null;
    if (($d['mode']??null)==='reward') return achbotMessage('payment.promotions.service_rewards');
    if (in_array($d['mode']??null,['gift','topup'],true)) return achbotMessage($new?'payment.promotions.wallet_draft_new':'payment.promotions.wallet_draft_edit');
    if (($d['mode']??null)==='coupon') return achbotMessage($new?'payment.coupons.draft_new':'payment.coupons.draft_edit');
    if (($d['mode']??null)==='broadcast') return achbotMessage($new?'broadcast.composer.draft_new':'broadcast.composer.draft_edit');
    return achbotMessage(($d['mode']??'segment')==='campaign'?
        ($new?'payment.campaigns.draft_new':'payment.campaigns.draft_edit'):
        ($new?'payment.customer_groups.draft_new':'payment.customer_groups.draft_edit'));
}
function achbotPromotionDraftsView(mysqli $db,int $actor,int $primary,string|array|null $after=null,?string $notice=null): array {
    $items=achbotPromotionDraftList($db,$actor,$primary,$after);$rows=[];
    $more=count($items)>20;if ($more) array_pop($items);
    foreach ($items as $item) {
        $kind=match($item['mode']) {
            'campaign'=>achbotMessage('payment.promotions.campaigns'),
            'coupon'=>achbotMessage('payment.promotions.coupons'),
            'gift'=>achbotMessage('payment.promotions.wallet_gifts'),
            'topup'=>achbotMessage('payment.promotions.wallet_topups'),
            'reward'=>achbotMessage('payment.promotions.service_rewards'),
            'segment'=>achbotMessage('payment.promotions.groups'),
            'broadcast'=>achbotMessage('broadcast.auto.ads')
        };
        $name=$item['title']!==''?$item['title']:achbotMessage('payment.promotions.draft_untitled');
        $rows[]=[achbotPromotionButton(achbotPromotionEditorLabel($kind.' — '.$name,64),
            'promoResume_'.$item['draft_key'])];
    }
    if ($more) $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.next'),'promoDrafts_'.end($items)['draft_key'])];
    if ($after!==null) $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.first'),'promoDrafts_0')];
    $rows[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoHome')];
    return [($notice===null?'':$notice."\n\n").achbotMessage('payment.promotions.drafts'),achbotPromotionKeyboard($rows)];
}
/** Preserve the general promotion draft list's original sort position
 * across a broadcast detail, discard or completed admission. */
function achbotPromotionGeneralDraftState(mysqli $db,int $actor,int $primary,array $page): array {
    while ($page['after']!==null && !achbotPromotionDraftList($db,$actor,$primary,$page['after']))
        $page['after']=$page['history']?array_pop($page['history']):null;
    return ['token'=>bin2hex(random_bytes(8)),'draft'=>['mode'=>'browse'],'field'=>null,
        'general_draft_page'=>$page];
}
function achbotPromotionGeneralDraftPage(mysqli $db,int $actor,int $primary,?string $key,?array $previous): array {
    if ($key===null) return ['after'=>null,'history'=>[]];
    if (($previous['after']['draft_key']??null)===$key) return $previous;
    $cursor=achbotPromotionDraftRead($db,$actor,$primary,$key);
    if (!$cursor || $cursor['state']!=='open') throw new DomainException('promotion_draft_stale');
    $page=$previous??['after'=>null,'history'=>[]];
    $page['history'][]=$page['after'];
    $page['after']=array_intersect_key($cursor,array_flip(['draft_key','updated_at']));
    return $page;
}
function achbotGroupDraftBrowse(?array $row=null,string $mode='segment'): array {
    if (!in_array($mode,['segment','campaign','coupon','gift','topup','reward','broadcast'],true)) throw new InvalidArgumentException('promotion_draft_identity');
    $e=['group_session'=>true,'draft_browse'=>true,'token'=>bin2hex(random_bytes(8)),'screen'=>$row?'draft_detail':'draft_list',
        'draft'=>['mode'=>$mode],'field'=>null,'query'=>'','after'=>null,'history'=>[]];
    if ($row!==null) {$e['selected_key']=$row['draft_key'];$e['selected_revision']=$row['revision'];}
    return $e;
}
/** Restore a browser, not its now-consumed selection. If its last page
 * disappeared, walk back to the nearest populated page without losing search. */
function achbotGroupDraftListState(mysqli $db,int $actor,int $primary,array $e): array {
    $e['screen']='draft_list';$e['field']=null;$e['token']=bin2hex(random_bytes(8));
    unset($e['selected_key'],$e['selected_revision']);
    while ($e['after']!==null) {
        if (is_array($e['after']) &&
            achbotPromotionDraftList($db,$actor,$primary,$e['after'],$e['draft']['mode'],$e['query'])) break;
        $e['after']=$e['history']?array_pop($e['history']):null;
    }
    return $e;
}
function achbotGroupDraftSelected(mysqli $db,int $actor,int $primary,array $e): array {
    $row=achbotPromotionDraftRead($db,$actor,$primary,$e['selected_key']);
    if (!$row || $row['mode']!==$e['draft']['mode'] || $row['state']!=='open' || !hash_equals($row['revision'],$e['selected_revision']))
        throw new DomainException('promotion_draft_stale');
    return $row;
}
function achbotGroupView(mysqli $db,array $e,int $actor,int $primary,int $now): array {
    $screen=$e['screen'];$f=$e['form']??[];$d=$e['draft'];$rows=[];$lines=[];$title='';
    $add=static function(string $label,string $action) use($e,&$rows):void {$rows[]=achbotGroupRow($e,$label,$action);};
    if (in_array($screen,['rich_fact','rich_fact_input'],true)) {
        [$title,$lines,$actions]=achbotRichConditionView($db,$f['rich'],$now);
        foreach ($actions as $a) $add($a[0],$a[1]);
        return achbotGroupViewText($title,$lines,$rows);
    }
    if ($screen==='home') {
        if (isset($e['campaign_stage_parent'])) {
            require_once __DIR__.'/../Broadcast/CampaignStageRoutes.php';
            $add(achbotMessage('payment.customer_groups.conditions'),'conditions');
            $add(achbotMessage('payment.campaigns.stage_apply_conditions'),'stage_conditions_apply');$rows[]=achbotGroupBack($e);
            return achbotGroupRichView($e,[['heading'=>achbotMessage('payment.customer_groups.conditions'),'lines'=>achbotCampaignStageConditionLabel($d['definition'],$e['campaign_stage_parent']['campaign_parent']['draft']['stages']??[])]],$rows);
        }
        $new=$d['id']===null;
        $add(achbotMessage('payment.customer_groups.name_change'),'name');$add(achbotMessage('payment.customer_groups.conditions'),'conditions');$add(achbotMessage('payment.customer_groups.check'),'check');
        $add(achbotMessage($new?'payment.customer_groups.create_preview':'payment.customer_groups.edit_preview'),'preview');
        $add(achbotMessage('payment.customer_groups.save_draft'),'save');$rows[]=achbotGroupBack($e);
        return achbotGroupRichView($e,achbotGroupDefinitionSections($db,$d['definition'],achbotMessage($new?'payment.customer_groups.new_title':'payment.customer_groups.edit_title'),[$d['title']]),$rows);
    } elseif ($screen==='name') {
        $title=isset($e['similar_name'])?achbotMessage('payment.customer_groups.similar_prompt',['name'=>$e['similar_name']]):achbotMessage('payment.customer_groups.name_prompt');
    } elseif ($screen==='tree') {
        $node=achbotGroupTree($e);$nested=!empty($e['stages']);$children=$node['conditions'];
        $title=achbotMessage($nested?'payment.customer_groups.group_title':'payment.customer_groups.conditions');
        $lines[]=$children?achbotConditionTreeNegationSummary(achbotPromoGuideGroupMeaning($node['kind']),$node):achbotMessage($nested?'payment.customer_groups.group_empty':'payment.customer_groups.empty_root');
        $offset=$e['page'];
        foreach (array_slice($children,$offset,20,true) as $i=>$child) {
            $lines[]=\AchBot\Presentation\AdminRich\conditionPrefix(($i+1).'. ').(isset($e['campaign_stage_parent'])?implode(' / ',achbotCampaignStageConditionLabel($child,$e['campaign_stage_parent']['campaign_parent']['draft']['stages']??[])):achbotGroupLeafLabel($child));
            $add(achbotMessage('payment.customer_groups.condition_number',['number'=>$i+1]),'condition_'.$i);
        }
        if ($offset>0) $add(achbotMessage('payment.customer_groups.previous_page'),'treepage_'.max(0,$offset-20));
        if ($offset+20<count($children)) $add(achbotMessage('payment.promotions.next'),'treepage_'.($offset+20));
        $add(achbotMessage('payment.customer_groups.add_condition'),'add');
        if ($children) $add(achbotMessage('payment.customer_groups.add_group'),'subgroup');
        if ($children||$nested) $add(achbotConditionTreeCombinationLabel($node),'combination');
        if ($children) $add(achbotConditionTreeNegationLabel($node),'negation');
        if ($nested&&$children) $add(achbotMessage('payment.customer_groups.group_confirm'),'group_confirm');
    } elseif ($screen==='condition'||$screen==='remove') {
        $leaf=$f['original'];$title=achbotMessage('payment.customer_groups.condition');$lines=isset($e['campaign_stage_parent'])?achbotCampaignStageConditionLabel($leaf,$e['campaign_stage_parent']['campaign_parent']['draft']['stages']??[]):achbotGroupTreeLines($leaf);
        if ($screen==='remove') {$lines[]=achbotMessage('payment.customer_groups.remove_confirm');$add(achbotMessage('payment.customer_groups.remove_confirm_button'),'confirm_remove');}
        else {
            $add(achbotMessage('payment.customer_groups.change_type'),'type');
            if (isset($leaf['conditions'])) $add(achbotMessage('payment.customer_groups.group_title'),'nested');
            if (achbotAudienceRichConditionKind($leaf['kind'])) $add(achbotMessage('payment.promotions.rich_edit'),'edit_rich');
            elseif (isset($leaf['operator'])) $add(achbotMessage('payment.customer_groups.change_operator'),'operator');
            if (achbotPromoGuideLeafValueKey($leaf)!==null)
                $add(achbotMessage($leaf['kind']==='history'&&$leaf['metric']==='buy'?'payment.customer_groups.change_buy':'payment.customer_groups.change_value'),'value');
            if (achbotPromoGuideLeafHasWindow($leaf)) $add(achbotMessage('payment.customer_groups.change_window'),'window');
            if (in_array($leaf['kind'],['users','referred'],true)) $add(achbotMessage('payment.promotions.edit_selection'),'selection');
            if ($leaf['kind']==='subscription') {
                $add(achbotMessage('payment.customer_groups.subscription'),'status');
                if ($leaf['status']==='expiring') $add(achbotMessage('payment.customer_groups.change_value'),'expiry');
                $add(achbotMessage('payment.customer_groups.scope_edit'),'scope');
            }
            $add(achbotConditionTreeNegationLabel($leaf),'negation');
            $add(achbotMessage('payment.customer_groups.remove_condition'),'remove');
        }
    } elseif ($screen==='stage_ack_select' && isset($e['campaign_stage_parent'])) {
        $title=achbotMessage('payment.campaigns.stage_choose_prior');$prior=achbotCampaignStagePrior($e);
        $page=min($e['ack_page']??0,max(0,intdiv(count($prior)-1,10)));
        foreach (array_slice($prior,$page*10,10,true) as $i=>$s) $add(achbotCampaignStageLabel($s,$i),'stage_ack_'.$i);
        if ($page>0) $add('‹ '.$page,'stage_ack_page_'.($page-1));
        if (($page+1)*10<count($prior)) $add(($page+2).' ›','stage_ack_page_'.($page+1));
    } elseif ($screen==='stage_success_metrics' && isset($e['campaign_stage_parent'])) {
        $title=achbotMessage('payment.campaigns.stage_success_operations');
        $lines[]=achbotMessage('payment.campaigns.stage_success_help');
        foreach (array_intersect_key(achbotPaymentHistoryLabels(),achbotServiceHistoryTypes()) as $metric=>$label)
            $add((in_array($metric,$f['metrics'],true)?'✅ ':'▫️ ').$label,'stage_metric_'.$metric);
        if ($f['metrics']) $add(achbotMessage('payment.customer_groups.confirm_condition'),'stage_metrics_confirm');
    } elseif ($screen==='metrics') {
        $title=achbotMessage('payment.customer_groups.add_condition');
        if (isset($e['campaign_stage_parent'])) {
            if (achbotCampaignStagePrior($e)) {
                $add(achbotMessage('payment.campaigns.stage_choose_prior'),'stage_ack');
                $add(achbotMessage('payment.campaigns.stage_no_success'),'stage_no_success');
            }
            $add(achbotMessage('payment.campaigns.stage_unused'),'campaign_unused');
            $add(achbotMessage('payment.campaigns.stage_eligible'),'campaign_eligible');
        }$lines=[achbotMessage('payment.customer_groups.metric_help')];
        foreach (['customer_type'=>achbotMessage('payment.customer_groups.customer_type'),'age'=>achbotMessage('payment.customer_groups.age'),'finance'=>achbotMessage('payment.customer_groups.finance'),'activity'=>achbotMessage('payment.customer_groups.activity'),
            'subscription'=>achbotMessage('payment.customer_groups.subscription'),'trial'=>achbotMessage('payment.customer_groups.trial'),'abandoned'=>achbotMessage('payment.customer_groups.abandoned')]+array_diff_key(achbotRichConditionKinds(),['activity'=>true]) as $key=>$label) $add($label,$key);
    } elseif ($screen==='customer_type') {
        $title=achbotMessage('payment.customer_groups.customer_type');
        foreach (['everyone'=>achbotMessage('payment.promotions.guide_everyone'),'nonagents'=>achbotMessage('payment.customer_groups.regular'),'agents'=>achbotMessage('payment.customer_groups.agents'),
            'users'=>achbotMessage('payment.customer_groups.users'),'referred'=>achbotMessage('payment.customer_groups.referrals')] as $key=>$label) $add($label,$key);
    } elseif ($screen==='finance'||$screen==='activity') {
        $title=achbotMessage($screen==='finance'?'payment.customer_groups.finance':'payment.customer_groups.activity');
        $lines[] = achbotMessage($screen==='finance'?'payment.customer_groups.finance_help':'payment.customer_groups.activity_help');
        foreach ($screen==='finance'?['wallet','net','topup']:['buy','renew','volume','time'] as $key) $add(achbotGroupMetrics()[$key][0],$key);
        if ($screen==='activity') $add(achbotRichConditionKinds()['activity'],'rich_activity');
    } elseif ($screen==='operator') {
        [$title,$help]=achbotGroupMetrics()[$f['metric']];$lines[]=$help;
        foreach (achbotGroupOperators() as $key=>$label) $add($label,$key);
    } elseif ($screen==='value') {
        $title=achbotGroupValuePrompt($f['metric'],$f['operator']);
    } elseif ($screen==='period') {
        $title=achbotMessage('payment.customer_groups.window');$lines[]=$f['metric']==='abandoned'?achbotMessage('payment.customer_groups.abandoned_help'):achbotGroupLeafLabel($f['leaf']);
        $add(achbotMessage('payment.customer_groups.all_history'),'all');
        foreach ([7,30,90,180,365] as $days) $add(achbotMessage('payment.customer_groups.recent_days',['days'=>achbotGroupPersianDigits($days)]),'days_'.$days);
        $add(achbotMessage('payment.customer_groups.custom_days'),'custom');
    } elseif ($screen==='custom_days') $title=achbotMessage('payment.customer_groups.days_prompt');
    elseif ($screen==='referral') {
        $title=achbotMessage('payment.customer_groups.referral_title');$add(achbotMessage('payment.customer_groups.referral_any'),'any_referrer');$add(achbotMessage('payment.customer_groups.referral_specific'),'specific_referrer');
    } elseif ($screen==='referrer_input') $title=achbotMessage('payment.customer_groups.referral_prompt');
    elseif ($screen==='statuses') {
        $title=achbotMessage('payment.customer_groups.subscription');foreach (achbotGroupStatuses() as $key=>$label) $add($label,$key);
    } elseif ($screen==='expiry_days') $title=achbotMessage('payment.customer_groups.expiry_prompt');
    elseif ($screen==='scope') {
        $title=achbotMessage('payment.customer_groups.scope');$lines[] = achbotGroupLeafLabel($f['leaf']);
        foreach (achbotGroupScopeLabels() as $key=>$label) {
            $lines[]=$label.': '.achbotPromoGuideScopeName($db,$key,$f['leaf']['scope'][$key]??null);$add($label,$key);
        }
        $add(achbotMessage('payment.customer_groups.confirm_condition'),'confirm');
    } elseif ($screen==='scope_list') {
        $title=achbotGroupScopeLabels()[$f['scope_field']];
        $add(($f['scope_ids']?'▫️ ':'✅ ').achbotMessage('payment.promotions.all'),'all');
        $found=achbotPromoGuideList($db,$f['scope_field'],$f['after'],$f['query'],!empty($f['selected'])?$f['scope_ids']:null);
        $more=count($found)>20;if ($more) array_pop($found);
        foreach ($found as $item) $add((in_array((int)$item['id'],$f['scope_ids'],true)?'✅ ':'▫️ ').$item['label'],'toggle_'.$item['id']);
        achbotGroupListNav($e,$f,$found,$more,$rows);
        if ($f['scope_ids']||!empty($f['selected'])) $add(achbotMessage(!empty($f['selected'])?'payment.promotions.all':'payment.promotions.show_selected_choices'),'selected_scope');
        $add(achbotMessage('payment.customer_groups.search'),'search');$add(achbotMessage('payment.customer_groups.confirm_selection'),'confirm');
    } elseif ($screen==='scope_search') $title=achbotMessage('payment.promotions.search');
    elseif ($screen==='users') {
        $title=achbotMessage('payment.customer_groups.users');$lines[]=achbotMessage('payment.customer_groups.selected_count',['count'=>achbotGroupNumber(count($f['ids']))]);
        $add(achbotMessage('payment.customer_groups.user_add'),'numeric_add');
        if ($f['ids']) {$add(achbotMessage('payment.customer_groups.user_remove'),'numeric_remove');$add(achbotMessage('payment.customer_groups.user_replace'),'numeric_replace');$add(achbotMessage('payment.customer_groups.user_selected'),'selected');}
        $add(achbotMessage('payment.customer_groups.user_search'),'search');if ($f['ids']) $add(achbotMessage('payment.customer_groups.confirm_selection'),'confirm');
    } elseif ($screen==='users_input') {
        $title=achbotMessage(match($f['input']){'numeric_add'=>'payment.customer_groups.user_add_prompt',
            'numeric_remove'=>'payment.customer_groups.user_remove_prompt','numeric_replace'=>'payment.customer_groups.user_replace_prompt'});
    } elseif ($screen==='users_search'||$screen==='members_search') $title=achbotMessage('payment.customer_groups.user_search_prompt');
    elseif ($screen==='users_list') {
        $title=achbotMessage('payment.customer_groups.users');
        if (!empty($f['selected'])) {
            $selection=achbotPromoGuideSelectedPage($db,'users',$f['after'],$f['query'],$f['ids'],true);
            $found=$selection['items'];$more=count($found)>20;if ($more) array_pop($found);
            $lines[]=achbotMessage('payment.customer_groups.selected_count',['count'=>achbotGroupNumber(count($f['ids']))]);
            if ($f['query']!=='') $lines[]=achbotMessage('payment.customer_groups.result_count',['count'=>achbotGroupNumber($selection['count'])]);
        } else {
            $p=achbotAudienceEligiblePage($db,['kind'=>'everyone'],$now,$f['after'],$f['query']);
            $found=array_map(static fn($id)=>['id'=>$id],$p['ids']);$more=$p['more'];
            $lines[]=achbotMessage('payment.customer_groups.result_count',['count'=>achbotGroupNumber($p['count'])]);
        }
        if (!$found) $lines[]=achbotMessage('payment.customer_groups.no_customer');
        foreach ($found as $item) $add((!empty($f['selected'])?'❌ ':(in_array((int)$item['id'],$f['ids'],true)?'✅ ':'➕ ')).$item['id'],'toggle_'.$item['id']);
        achbotGroupListNav($e,$f,$found,$more,$rows);
        $add(achbotMessage('payment.customer_groups.search_again'),'search');
    } elseif ($screen==='check_input') $title=achbotMessage('payment.customer_groups.check_prompt');
    elseif ($screen==='check_result') {
        $add(achbotMessage('payment.customer_groups.check_again'),'again');$rows[]=achbotGroupBack($e);
        return achbotGroupRichView($e,achbotGroupCheckSections($db,$e,$now),$rows);
    } elseif ($screen==='preview') {
        $new=$d['id']===null;$stats=$e['preview']['stats']??null;
        $title=achbotMessage($new?'payment.customer_groups.preview_new':'payment.customer_groups.preview_edit');
        $lines=[$d['title']];
        if ($stats===null) $lines[]=achbotMessage('payment.customer_groups.count_unavailable');
        else {
            achbotGroupVerifyProjection($db,$e);
            if ($new) $lines[]=achbotMessage('payment.customer_groups.members_count',['count'=>achbotGroupNumber($stats['proposed_count'])]);
            else {
                $lines[]=achbotMessage('payment.customer_groups.current_count',['count'=>achbotGroupNumber($stats['previous_count'])]);
                $lines[]=achbotMessage('payment.customer_groups.proposed_count',['count'=>achbotGroupNumber($stats['proposed_count'])]);
                $lines[]=achbotMessage('payment.customer_groups.added_count',['count'=>achbotGroupNumber($stats['added'])]);
                $lines[]=achbotMessage('payment.customer_groups.removed_count',['count'=>achbotGroupNumber($stats['removed'])]);
            }
            if ($stats['previous_unknown']||$stats['proposed_unknown']) {
                $lines[]=$new?achbotMessage('payment.customer_groups.unknown_count',['count'=>achbotGroupNumber($stats['proposed_unknown'])]):
                    achbotMessage('payment.customer_groups.unknown_before_after',['before'=>achbotGroupNumber($stats['previous_unknown']),'after'=>achbotGroupNumber($stats['proposed_unknown'])]);
                $lines[]=achbotMessage('payment.customer_groups.unknown_note');
            }
            $add(achbotMessage($new?'payment.customer_groups.confirm_create':'payment.customer_groups.confirm_edit'),'confirm');
            $add(achbotMessage('payment.customer_groups.members'),'members');
        }
        $lines[]=achbotMessage('payment.customer_groups.dynamic');$rows[]=achbotGroupBack($e);
        return achbotGroupRichView($e,achbotGroupDefinitionSections($db,$d['definition'],$title,$lines),$rows);
    } elseif ($screen==='members') {
        $title=achbotMessage('payment.customer_groups.members');$page=achbotGroupMembersPage($db,$e,$now);
        $lines=[$d['title'],achbotMessage('payment.customer_groups.members_count',['count'=>achbotGroupNumber($page['count'])])];
        if (!$page['ids']) $lines[]=$page['count']===0 && empty($e['members']['query'])?achbotMessage('payment.customer_groups.members_empty'):achbotMessage('payment.customer_groups.no_customer');
        $found=array_map(static fn($id)=>['id'=>$id],$page['ids']);
        foreach ($found as $item) $add((string)$item['id'],'member_'.$item['id']);
        achbotGroupListNav($e,$e['members'],$found,$page['more'],$rows);$add(achbotMessage('payment.customer_groups.user_search'),'search');
    } elseif ($screen==='draft_list') {
        $title=achbotMessage(match($d['mode']){'broadcast'=>'broadcast.auto.drafts','coupon'=>'payment.coupons.draft_list','campaign'=>'payment.campaigns.draft_list','gift'=>'payment.promotions.wallet_gift_drafts','topup'=>'payment.promotions.wallet_topup_drafts','reward'=>'payment.promotions.reward_drafts',default=>'payment.customer_groups.draft_list'});
        $items=achbotPromotionDraftList($db,$actor,$primary,$e['after'],$d['mode'],$e['query']);
        $lines[]=achbotMessage('payment.customer_groups.draft_count',['count'=>achbotGroupNumber(achbotPromotionDraftCount($db,$actor,$primary,$d['mode'],$e['query']))]);
        $more=count($items)>20;if ($more) array_pop($items);
        if (in_array($d['mode'],['campaign','coupon','gift','topup','reward','broadcast'],true) && !$items) $lines[]=achbotMessage(empty($e['query'])?'payment.campaigns.draft_empty':'payment.campaigns.draft_no_match');
        foreach ($items as $item) $add(achbotGroupDraftType($item).' — '.(in_array($item['mode'],['coupon','gift'],true)?$item['code'].' — ':'').($item['title']!==''?$item['title']:achbotMessage('payment.promotions.draft_untitled')),'draft_'.$item['draft_key']);
        if (!empty($e['history'])) $add(achbotMessage('payment.customer_groups.previous_page'),'previous_page');
        if ($more) $add(achbotMessage('payment.promotions.next'),'next_'.end($items)['draft_key']);
        $add(achbotMessage('payment.customer_groups.search'),'search');
    } elseif ($screen==='draft_search') $title=achbotMessage('payment.customer_groups.search');
    elseif ($screen==='draft_detail'||$screen==='draft_delete') {
        $row=achbotGroupDraftSelected($db,$actor,$primary,$e);$title=achbotMessage(match($d['mode']){'broadcast'=>'broadcast.composer.draft_detail','coupon'=>'payment.coupons.draft_detail','campaign'=>'payment.campaigns.draft_detail','gift'=>'payment.promotions.wallet_gift_drafts','topup'=>'payment.promotions.wallet_topup_drafts','reward'=>'payment.promotions.reward_drafts',default=>'payment.customer_groups.draft_detail'});
        $lines=[...(in_array($d['mode'],['coupon','gift'],true)?[$row['draft']['code']]:[]),$row['draft']['title'],achbotMessage('payment.customer_groups.draft_type',['type'=>achbotGroupDraftType($row['draft'])]),achbotMessage('payment.customer_groups.draft_time',['time'=>$row['updated_at']])];
        if ($screen==='draft_delete') {$lines[]=achbotMessage($d['mode']==='coupon'?'payment.coupons.draft_delete_confirm':($d['mode']==='campaign'?'payment.campaigns.draft_delete_confirm':'payment.customer_groups.draft_delete_confirm'));$add(achbotMessage('payment.customer_groups.draft_delete_button'),'delete_confirm');}
        else {$add(achbotMessage('payment.customer_groups.draft_resume'),'resume');$add(achbotMessage('payment.customer_groups.draft_delete'),'delete');}
    } else throw new DomainException('promotion_editor_stale');
    $rows[]=achbotGroupBack($e);
    if (in_array($screen,['tree','condition','remove','scope'],true)) return achbotGroupRichView($e,[['heading'=>$title,'lines'=>$lines]],$rows);
    return achbotGroupViewText($title,$lines,$rows);
}


function achbotGroupSavedDetailView(mysqli $db,int $id,int $page,?int $capturedCount,?string $tag,?array $nav): array {
    $now=time();$s=achbotSegmentAdminRecord($db,$id,$now);
    if (!$s) throw new DomainException('promotion_missing');
    $count=$capturedCount;
    if ($tag===null) {
        try {$count=achbotAudienceCount($db,$s['resolved_definition']??$s['definition'],$now);}
        catch (mysqli_sql_exception|RuntimeException $error) {
            error_log('achbot_group_count_deferred class='.get_class($error));$count=null;
        }
    }
    $lines=[$s['title'],achbotMessage('payment.customer_groups.status',['status'=>achbotPromotionStatusLabel($s['archived']?'archived':'active')]),
        $count===null?achbotMessage('payment.customer_groups.count_unknown'):
            achbotMessage('payment.customer_groups.members_count',['count'=>achbotGroupNumber($count)]),
        achbotMessage('payment.customer_groups.dynamic')];
    $rows=[
        [achbotPromotionButton(achbotMessage('payment.customer_groups.members'),'promoGroupMembers_'.$id)],
        [achbotPromotionButton(achbotMessage('payment.customer_groups.check'),'promoGroupCheck_'.$id)]
    ];
    if (!$s['archived']) $rows[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.edit'),'promoEdit_segment_'.$id)];
    $rows[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.similar'),'promoGroupSimilar_'.$id)];
    $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.dependencies'),'promoDep_'.$id.'_0')];
    $rows[]=[achbotPromotionButton(achbotMessage($s['archived']?'payment.customer_groups.restore':'payment.customer_groups.archive'),
        'promoAsk_segment_'.($s['archived']?'restore':'archive').'_'.$id.'_'.substr($s['revision'],0,24))];
    $rows[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.back'),$nav!==null?'promoBack_'.$nav['token']:($s['archived']?'promoArchive_segment_0':'promoList_segment_0'))];
    return achbotPromotionRichPreviewView(achbotPromotionRichPreviewPages(achbotGroupDefinitionSections($db,$s['definition'],achbotMessage('payment.customer_groups.detail'),$lines)),
        $rows,$s['revision'],'promoV_s_'.$id.'_',$count,$page,$tag);
}
