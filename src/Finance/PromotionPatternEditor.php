<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
use AchBot\Presentation\AdminRich as Rich;

function achbotPromoPatternRowState(string $metric,?array $row=null,?array $history=null,?int $index=null): array {
    $n=['screen'=>'pattern_row_edit','section'=>'benefits','field'=>'pattern','pattern_metric'=>$metric,
        'row'=>$row??['effects'=>[]]];
    if ($history!==null) $n['pattern_history']=$history;
    if ($index!==null) $n['pattern_index']=$index;
    return $n;
}
function achbotPromoPatternHome(): array {return ['screen'=>'pattern','section'=>'benefits','field'=>'pattern'];}
function achbotPromoPatternFormFields(string $mode): array {
    $keys=['money'=>achbotMessage(match($mode){'reward'=>'payment.promotions.reward_amount','topup'=>'payment.promotions.wallet_bonus_amount',default=>'payment.promotions.money'})];
    if (!in_array($mode,['topup','reward'],true))
        $keys+=['days'=>achbotMessage('payment.promotions.days'),'volume'=>achbotMessage('payment.promotions.volume')];
    return $keys;
}
function achbotPromoPatternCommitRow(array &$d,array $n,array $row): void {
    $p=$d['config']['benefit_pattern']??['kind'=>'tiers','metric'=>$n['pattern_metric'],'tiers'=>[]];
    if ($p['metric']!==$n['pattern_metric']) throw new DomainException('promotion_editor_stale');
    if (isset($n['pattern_history'])&&$p['metric']==='history'&&!isset($p['history'])) $p['history']=$n['pattern_history'];
    if (isset($n['pattern_index'])) {
        if (!isset($p['tiers'][$n['pattern_index']])) throw new DomainException('promotion_editor_stale');
        $p['tiers'][$n['pattern_index']]=$row;
    } else $p['tiers'][]=$row;
    usort($p['tiers'],static fn($a,$b)=>$a['threshold']<=>$b['threshold']);
    achbotBenefitPatternValidate($p,$d['mode'],$d['config']['routes']??[]);
    $d['config']['benefit_pattern']=$p;
}
function achbotPromoPatternSetGuide(array &$e,array $n,bool $write=false): bool {
    $e['guide']=$n;$e['field']=$n['screen']==='input'?'guide':null;return $write;
}
function achbotPromoPatternView(array $e): array {
    $d=$e['draft'];$n=$e['guide'];$screen=$n['screen'];$rows=[];
    if ($screen==='pattern') {
        $p=$d['config']['benefit_pattern']??null;
        $title=achbotMessage('payment.promotions.pattern_semantics');
        if ($p===null && !empty($n['presets'])) {
            $title=achbotMessage('payment.promotions.pattern_presets_help');
            foreach (achbotPromotionPatternPresets($d) as $name=>$preset)
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_preset_'.$name),'pattern_preset_'.$name);
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'pattern_presets_back');
            return [$title,achbotPromotionKeyboard($rows)];
        } elseif ($p===null) {
            if (achbotPromotionPatternPresets($d))
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_presets'),'pattern_presets');
            foreach (achbotBenefitPatternMetrics($d['mode']) as $metric) if ($metric!=='history')
                $rows[]=achbotPromoGuideRow($e,achbotBenefitPatternMetricLabel($metric),'pattern_metric_'.$metric);
            foreach (achbotPromoGuideHistoryScopes($d['mode']) as $kind=>$label)
                $rows[]=achbotPromoGuideRow($e,$label,'pattern_history_'.$kind);
        } else {
            $title.="\n".achbotBenefitPatternSummary($d)."\n".achbotMessage('payment.promotions.pattern_maximum').': '.(isset($p['maximum'])?achbotBenefitPatternThresholdLabel($p['maximum'],$p['metric']):achbotMessage('payment.promotions.pattern_final'));
            if ($p['metric']==='history') {
                $title.="\n".achbotRichBenefitHistoryLabel($p['history']);
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_history_edit'),'pattern_history_edit');
            }
            $cadence=$p['cadence']['kind']??null;
            if (achbotBenefitCandidateSupported($p,$d['mode'])) {
                $title.="\n".achbotMessage(!empty($p['candidate'])?'payment.promotions.pattern_candidate_on':'payment.promotions.pattern_candidate_off');
                if (!in_array($cadence,['every','milestones'],true))
                    $rows[]=achbotPromoGuideRow($e,achbotMessage(!empty($p['candidate'])?'payment.promotions.pattern_candidate_disable':'payment.promotions.pattern_candidate_enable'),'pattern_candidate');
            }
            $rows[]=achbotPromoGuideRow($e,($cadence===null?'✓ ':'').achbotMessage('payment.promotions.pattern_cadence_each'),'pattern_each');
            $rows[]=achbotPromoGuideRow($e,($cadence==='once'?'✓ ':'').achbotMessage('payment.promotions.pattern_cadence_once'),'pattern_once');
            if (!empty($p['candidate'])) {
                $h=$p['history'];$leaf=$h['kind']==='activity'?$h:$h['value'];
                if (in_array($leaf['measure'],['count','streak'],true))
                    $rows[]=achbotPromoGuideRow($e,($cadence==='every'?'✓ ':'').achbotMessage('payment.promotions.pattern_cadence_every'),'pattern_every');
                $rows[]=achbotPromoGuideRow($e,($cadence==='milestones'?'✓ ':'').achbotMessage('payment.promotions.pattern_cadence_milestones'),'pattern_milestones');
            }
            if ($cadence!==null) {
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_cycle_set'),'pattern_cycle');
                if (isset($p['cadence']['cycle'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_cycle_lifetime'),'pattern_lifetime');
            }
            $from=$n['after']??0;
            $pageRows=array_slice($p['tiers'],$from,12,true);
            foreach ($pageRows as $i=>$tier) {
                $threshold=achbotBenefitPatternThresholdLabel($tier['threshold'],$p['metric']);
                $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.pattern_edit_threshold',['threshold'=>$threshold]),achbotPromoGuideCallback($e,'pattern_edit_'.$i)),
                    achbotPromotionButton(achbotMessage('payment.promotions.pattern_remove_row'),achbotPromoGuideCallback($e,'pattern_remove_'.$i))];
            }
            $blocks=[Rich\heading(achbotMessage('payment.promotions.benefit_pattern'),1),Rich\paragraph($title)];
            if (!empty($n['preset_changes'])) $blocks[]=Rich\paragraph(implode("\n",$n['preset_changes']));
            if ($pageRows) $blocks[]=achbotBenefitPatternTable($p,$pageRows);
            if ($from>0) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.previous_page'),'pattern_page_'.max(0,$from-12));
            if ($from+12<count($p['tiers'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.next'),'pattern_page_'.($from+12));
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_add'),'pattern_add');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_maximum'),'pattern_max');
            if (isset($p['maximum'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_final'),'pattern_unlimited');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_simple'),'pattern_clear');
        }
        $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'return');
        return [isset($blocks)?Rich\document($blocks):$title,achbotPromotionKeyboard($rows)];
    }

    $fields=achbotPromoPatternFormFields($d['mode']);$blocks=[];
    $add=static function(string $label,string $action)use($e,&$rows):void{$rows[]=achbotPromoGuideRow($e,$label,$action);};
    if ($screen==='pattern_row_edit') {
        $row=$n['row'];$metric=$n['pattern_metric'];
        $blocks[] = Rich\heading(achbotMessage('payment.promotions.pattern_row_edit'),1);
        if ($metric==='history') $blocks[]=Rich\paragraph(achbotRichBenefitHistoryLabel($n['pattern_history']??$d['config']['benefit_pattern']['history']));
        $facts=[[achbotBenefitPatternMetricLabel($metric),isset($row['threshold'])?achbotBenefitPatternThresholdLabel($row['threshold'],$metric):achbotMessage('payment.promotions.guide_unset')]];
        $add(achbotMessage('payment.promotions.pattern_threshold'),'pattern_threshold');
        foreach ($fields as $f=>$label) {
            $facts[]=[$label,isset($row['effects'][$f])?achbotBenefitPatternEffectLabel($row['effects'][$f],$f):achbotMessage('payment.promotions.guide_unset')];
            $add($label,'pattern_effect_'.$f);
        }
        $blocks[]=Rich\facts($facts,'right');
        if (isset($row['threshold'])&&$row['effects']) $add(achbotMessage('payment.promotions.pattern_save_row'),'pattern_save_row');
        else $blocks[]=Rich\paragraph(achbotMessage('payment.promotions.pattern_row_missing'));
        $add(achbotMessage('payment.promotions.pattern_compact'),'pattern_compact');
    } elseif ($screen==='pattern_effect') {
        $f=$n['effect_field'];$effect=$n['row']['effects'][$f]??null;
        $blocks[] = Rich\heading($fields[$f],1);
        $blocks[]=Rich\paragraph($effect===null?achbotMessage('payment.promotions.guide_unset'):achbotBenefitPatternEffectLabel($effect,$f));
        $add(achbotMessage('payment.promotions.guide_fixed'),'pattern_type_fixed');
        $add(achbotMessage('payment.promotions.guide_percent'),'pattern_type_percent');
        if ($f!=='money') $add(achbotMessage('payment.promotions.guide_multiplier'),'pattern_type_multiplier');
        if ($effect!==null) {
            $add(achbotMessage('payment.promotions.guide_cap'),'pattern_effect_cap');
            if (isset($effect['cap'])) $add(achbotMessage('payment.promotions.guide_no_cap'),'pattern_effect_uncap');
            $add(achbotMessage('payment.promotions.pattern_no_effect'),'pattern_effect_clear');
        }
        $add(achbotMessage('payment.customer_groups.back'),'pattern_form_back');
        return [Rich\document($blocks),achbotPromotionKeyboard($rows)];
    } elseif ($screen==='pattern_cycle_form') {
        $c=$n['cycle'];$blocks[]=Rich\heading(achbotMessage('payment.promotions.pattern_cycle_set'),1);
        $blocks[]=Rich\paragraph(achbotMessage('payment.promotions.pattern_cycle_help'));
        $blocks[]=Rich\facts([
            [achbotMessage('payment.promotions.start'),isset($c['anchor'])?(new DateTimeImmutable('@'.$c['anchor']))->setTimezone(new DateTimeZone('Asia/Tehran'))->format('Y-m-d H:i'):achbotMessage('payment.promotions.guide_unset')],
            [achbotMessage('broadcast.composer.duration'),isset($c['seconds'])?achbotPromotionDurationLabel($c['seconds']):achbotMessage('payment.promotions.guide_unset')]
        ],'right');
        $add(achbotMessage('payment.promotions.pattern_cycle_anchor'),'pattern_cycle_anchor');
        $add(achbotMessage('payment.promotions.guide_duration_days'),'pattern_cycle_days');
        $add(achbotMessage('payment.promotions.guide_hours'),'pattern_cycle_hours');
        if (isset($c['anchor'],$c['seconds'])) $add(achbotMessage('payment.promotions.pattern_save_cycle'),'pattern_save_cycle');
        $add(achbotMessage('payment.promotions.pattern_compact'),'pattern_compact_cycle');
    } else throw new DomainException('promotion_editor_stale');
    $add(achbotMessage('payment.customer_groups.back'),'pattern_back');
    return [Rich\document($blocks),achbotPromotionKeyboard($rows)];
}
function achbotPromoPatternInputView(array $e): array {
    $d=$e['draft'];$n=$e['guide'];$choice=$n['choice'];$rows=[];
    $back='pattern_back';
    if (in_array($choice,['pattern_row','pattern_max','pattern_threshold'],true)) {
            $title=achbotBenefitPatternMetricLabel($n['pattern_metric'])."\n".achbotMessage($choice==='pattern_threshold'?'payment.promotions.pattern_threshold_prompt':($n['choice']==='pattern_max'?'payment.promotions.pattern_maximum_input':(match($d['mode']){'topup'=>'payment.promotions.pattern_topup_input','reward'=>'payment.promotions.pattern_reward_input',default=>'payment.promotions.pattern_row_input'})));
            if ($n['pattern_metric']==='history') {
                $basis=$n['pattern_history']??$d['config']['benefit_pattern']['history'];
                $title.="\n".achbotRichBenefitHistoryLabel($basis);
            }
            if (in_array($n['pattern_metric'],['days','volume'],true)) $title.="\n".achbotMessage('payment.promotions.pattern_native_input');
            if ($choice==='pattern_row'&&isset($n['pattern_index'])) $title.="\n".achbotBenefitPatternRowLabel($d['config']['benefit_pattern']['tiers'][$n['pattern_index']],$n['pattern_metric']);
        } elseif (in_array($n['choice'],['pattern_every','pattern_cycle'],true)) $title=achbotMessage($n['choice']==='pattern_every'?'payment.promotions.pattern_every_input':'payment.promotions.pattern_cycle_input');
    elseif ($choice==='pattern_effect_value') {
        $title=achbotPromoPatternFormFields($d['mode'])[$n['effect_field']]."\n".achbotMessage(match($n['effect_type']){
            'fixed'=>$n['effect_field']==='money'?'payment.promotions.pattern_money_fixed_prompt':'payment.promotions.pattern_fixed_prompt','percent'=>'payment.promotions.pattern_percent_prompt','multiplier'=>'payment.promotions.pattern_multiplier_prompt'});
    } elseif ($choice==='pattern_effect_cap') $title=achbotPromoPatternFormFields($d['mode'])[$n['effect_field']]."\n".achbotMessage($n['effect_field']==='money'?'payment.promotions.pattern_money_cap_prompt':'payment.promotions.pattern_cap_prompt');
    elseif ($choice==='pattern_cycle_anchor') $title=achbotMessage('payment.promotions.guide_date_input');
    elseif ($choice==='pattern_cycle_duration') $title=achbotMessage('payment.promotions.pattern_duration_prompt',['unit'=>achbotMessage($n['cycle_unit']==='d'?'payment.promotions.guide_duration_days':'payment.promotions.guide_hours')]);
    else throw new DomainException('promotion_editor_stale');
    if (in_array($choice,['pattern_threshold','pattern_effect_value','pattern_effect_cap','pattern_cycle_anchor','pattern_cycle_duration'],true)) $back='pattern_input_back';
    if (($choice==='pattern_row'&&isset($n['row']))||($choice==='pattern_cycle'&&isset($n['cycle'])))
        $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_guided'),'pattern_input_back');
    $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),$back);
    return [htmlspecialchars($title,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8'),achbotPromotionKeyboard($rows)];
}

/** Returns null when the general guide owns the action. All changes are
 * in its existing revision-bound working state, never a new durable editor. */
function achbotPromoPatternAction(array &$e,string $action,int $now): ?bool {
    $d=&$e['draft'];$n=$e['guide']??[];$screen=$n['screen']??'home';$write=false;
    if ($screen==='pattern_row_edit') {
        if ($action==='pattern_threshold') {$n['screen']='input';$n['choice']='pattern_threshold';}
        elseif (str_starts_with($action,'pattern_effect_')&&isset(achbotPromoPatternFormFields($d['mode'])[substr($action,15)])) {
            $n['screen']='pattern_effect';$n['effect_field']=substr($action,15);
        } elseif ($action==='pattern_save_row'&&isset($n['row']['threshold'])&&$n['row']['effects']) {
            achbotPromoPatternCommitRow($d,$n,$n['row']);$n=achbotPromoPatternHome();$write=true;
        } elseif ($action==='pattern_compact') {$n['screen']='input';$n['choice']='pattern_row';}
        elseif ($action==='pattern_back') $n=achbotPromoPatternHome();
        else throw new DomainException('promotion_editor_stale');
        return achbotPromoPatternSetGuide($e,$n,$write);
    }
    if ($screen==='pattern_effect') {
        $f=$n['effect_field'];
        if ($action==='pattern_form_back') $n['screen']='pattern_row_edit';
        elseif ($action==='pattern_effect_clear') {unset($n['row']['effects'][$f]);$n['screen']='pattern_row_edit';}
        elseif ($action==='pattern_effect_uncap'&&isset($n['row']['effects'][$f])) {unset($n['row']['effects'][$f]['cap']);$n['screen']='pattern_row_edit';}
        elseif ($action==='pattern_effect_cap'&&isset($n['row']['effects'][$f])) {$n['screen']='input';$n['choice']='pattern_effect_cap';}
        elseif (preg_match('/^pattern_type_(fixed|percent|multiplier)$/D',$action,$m)&&($f!=='money'||$m[1]!=='multiplier')) {
            $n['screen']='input';$n['choice']='pattern_effect_value';$n['effect_type']=$m[1];
        } else throw new DomainException('promotion_editor_stale');
        return achbotPromoPatternSetGuide($e,$n);
    }
    if ($screen==='pattern_cycle_form') {
        if ($action==='pattern_back') $n=achbotPromoPatternHome();
        elseif ($action==='pattern_save_cycle'&&isset($n['cycle']['anchor'],$n['cycle']['seconds'])) {
            if ($n['cycle']['seconds']>PHP_INT_MAX-$n['cycle']['anchor']) throw new InvalidArgumentException('benefit_pattern_cycle');
            $p=$d['config']['benefit_pattern'];$p['cadence']['cycle']=$n['cycle'];
            achbotBenefitPatternValidate($p,$d['mode'],$d['config']['routes']??[]);
            $d['config']['benefit_pattern']=$p;$n=achbotPromoPatternHome();$write=true;
        } elseif ($action==='pattern_compact_cycle') {$n['screen']='input';$n['choice']='pattern_cycle';}
        elseif ($action==='pattern_cycle_anchor') {$n['screen']='input';$n['choice']='pattern_cycle_anchor';}
        elseif (in_array($action,['pattern_cycle_days','pattern_cycle_hours'],true)) {
            $n['screen']='input';$n['choice']='pattern_cycle_duration';$n['cycle_unit']=$action==='pattern_cycle_days'?'d':'h';
        } else throw new DomainException('promotion_editor_stale');
        return achbotPromoPatternSetGuide($e,$n,$write);
    }
    if ($screen==='input'&&$action==='pattern_input_back'&&str_starts_with($n['choice'],'pattern_')) {
        $n['screen']=match($n['choice']){
            'pattern_row','pattern_threshold'=>'pattern_row_edit',
            'pattern_effect_value','pattern_effect_cap'=>'pattern_effect',
            'pattern_cycle','pattern_cycle_anchor','pattern_cycle_duration'=>'pattern_cycle_form',
            default=>throw new DomainException('promotion_editor_stale')};
        unset($n['choice']);return achbotPromoPatternSetGuide($e,$n);
    }
    if ($screen==='pattern' && str_starts_with($action,'pattern_')) {
        $p=$d['config']['benefit_pattern']??null;
        if ($p===null&&$action==='pattern_presets'&&empty($n['presets'])&&achbotPromotionPatternPresets($d)) $n['presets']=true;
        elseif ($p===null&&$action==='pattern_presets_back'&&!empty($n['presets'])) unset($n['presets']);
        elseif ($p===null&&!empty($n['presets'])&&preg_match('/^pattern_preset_([a-z_]+)$/D',$action,$m)) {
            $before=$d;
            $d=achbotPromotionApplyPatternPreset($d,$m[1],$now);
            $changes=[achbotMessage('payment.promotions.pattern_preset_applied')];
            if (($before['config']['routes']??null)!==($d['config']['routes']??null)) {
                $labels=achbotPromoGuideRoutes();
                $changes[]=achbotMessage('payment.promotions.routes').': '.implode(achbotMessage('payment.promotions.guide_separator'),array_map(static fn($r)=>$labels[$r],$d['config']['routes']));
            }
            if (($before['config']['subject_conditions']??null)!==($d['config']['subject_conditions']??null))
                $changes[]=achbotMessage('payment.promotions.commercial_subject').': '.achbotPromoGuideNodeLabel($d['config']['subject_conditions']);
            $n['preset_changes']=$changes;
            unset($n['presets']);$n['after']=0;$write=true;
        } elseif ($p===null&&empty($n['presets'])&&str_starts_with($action,'pattern_history_')&&isset(achbotPromoGuideHistoryScopes($d['mode'])[substr($action,16)])) {
            $kind=substr($action,16);
            $n=['screen'=>'rich_fact','section'=>'benefits','field'=>'pattern',
                'rich'=>achbotRichBenefitHistoryStart($d['mode'],$kind),'rich_return'=>'pattern'];
        } elseif ($p===null && empty($n['presets']) && preg_match('/^pattern_metric_([a-z]+)$/D',$action,$m)&&$m[1]!=='history'&&in_array($m[1],achbotBenefitPatternMetrics($d['mode']),true))
            $n=achbotPromoPatternRowState($m[1]);
        elseif ($p!==null) {
            if (in_array($action,['pattern_candidate','pattern_each','pattern_once','pattern_milestones','pattern_lifetime'],true)) {
                $cycle=$p['cadence']['cycle']??null;
                if ($action==='pattern_candidate') {
                    if (!achbotBenefitCandidateSupported($p,$d['mode'])||in_array($p['cadence']['kind']??null,['every','milestones'],true)) throw new DomainException('promotion_editor_stale');
                    if (!empty($p['candidate'])) unset($p['candidate']); else $p['candidate']=true;
                } elseif ($action==='pattern_each') unset($p['cadence']);
                elseif ($action==='pattern_lifetime') {
                    if (!isset($p['cadence']['cycle'])) throw new DomainException('promotion_editor_stale');
                    unset($p['cadence']['cycle']);
                } else {
                    $p['cadence']=['kind'=>$action==='pattern_once'?'once':'milestones'];
                    if ($cycle!==null) $p['cadence']['cycle']=$cycle;
                }
                achbotBenefitPatternValidate($p,$d['mode'],$d['config']['routes']??[]);
                $d['config']['benefit_pattern']=$p;$write=true;
            } elseif (in_array($action,['pattern_every','pattern_cycle'],true)) {
                if ($action==='pattern_cycle'&&!isset($p['cadence'])) throw new DomainException('promotion_editor_stale');
                $n=$action==='pattern_cycle'?['screen'=>'pattern_cycle_form','section'=>'benefits','field'=>'pattern','cycle'=>$p['cadence']['cycle']??[]]:['screen'=>'input','section'=>'benefits','field'=>'pattern','choice'=>$action];
            } elseif ($action==='pattern_history_edit'&&$p['metric']==='history') {
                $n=['screen'=>'rich_fact','section'=>'benefits','field'=>'pattern',
                    'rich'=>achbotRichBenefitHistoryStart($d['mode'],$p['history']['kind'],$p['history']),'rich_return'=>'pattern'];
            } elseif ($action==='pattern_add'||$action==='pattern_max')
                $n=$action==='pattern_add'?achbotPromoPatternRowState($p['metric']):['screen'=>'input','section'=>'benefits','field'=>'pattern','choice'=>'pattern_max','pattern_metric'=>$p['metric']];
            elseif (preg_match('/^pattern_(edit|remove)_([0-9]+)$/D',$action,$m) && isset($p['tiers'][$i=achbotPromotionInputInt($m[2])])) {
                if ($m[1]==='edit') $n=achbotPromoPatternRowState($p['metric'],$p['tiers'][$i],null,$i);
                else {
                    array_splice($p['tiers'],$i,1);
                    if ($p['tiers']) {$d['config']['benefit_pattern']=$p;}else unset($d['config']['benefit_pattern']);
                    $n['after']=0;$write=true;
                }
            } elseif ($action==='pattern_clear') {unset($d['config']['benefit_pattern']);$n['after']=0;$write=true;}
            elseif ($action==='pattern_unlimited') {unset($p['maximum']);$d['config']['benefit_pattern']=$p;$write=true;}
            elseif (preg_match('/^pattern_page_([0-9]+)$/D',$action,$m)) $n['after']=achbotPromotionInputInt($m[1],0,count($p['tiers'])-1);
            else throw new DomainException('promotion_editor_stale');
        } else throw new DomainException('promotion_editor_stale');
        $e['guide']=$n;$e['field']=$n['screen']==='input'?'guide':null;return $write;
    }
    if ($screen==='input'&&in_array($n['choice']??null,['pattern_row','pattern_max','pattern_every','pattern_cycle'],true)&&$action==='pattern_back') {
        $e['guide']=['screen'=>'pattern','section'=>'benefits','field'=>'pattern'];$e['field']=null;return false;
    }
    return null;
}

function achbotPromoPatternInput(array &$e,string $v,int $now): ?bool {
    $d=&$e['draft'];$n=$e['guide'];$choice=$n['choice'];
    if ($choice==='pattern_threshold') {
        $n['row']['threshold']=achbotBenefitPatternThresholdInput($v,$n['pattern_metric']);$n['screen']='pattern_row_edit';
        unset($n['choice']);return achbotPromoPatternSetGuide($e,$n);
    }
    if (in_array($choice,['pattern_effect_value','pattern_effect_cap'],true)) {
        $f=$n['effect_field'];$old=$n['row']['effects'][$f]??null;
        if ($choice==='pattern_effect_cap') {
            if ($old===null) throw new DomainException('promotion_editor_stale');
            $cap=achbotPromotionInputInt($v,0,$f==='money'?2147483647:PHP_INT_MAX);
            if ($cap===0) unset($old['cap']);else $old['cap']=$cap;
            $n['row']['effects'][$f]=$old;
        } else {
            if ($n['effect_type']==='fixed') achbotPromotionInputInt($v,1);
            $value=$v.match($n['effect_type']){'fixed'=>'','percent'=>'%','multiplier'=>'x'};
            $effect=$f==='money'?achbotBenefitPatternMoneyInput($value,$d['mode']):achbotPromotionInputUnit($value);
            if ($effect===null) throw new InvalidArgumentException('benefit_pattern_effects');
            if (isset($old['cap'])) $effect['cap']=$old['cap'];
            $n['row']['effects'][$f]=$effect;
        }
        $n['screen']='pattern_row_edit';unset($n['choice']);return achbotPromoPatternSetGuide($e,$n);
    }
    if (in_array($choice,['pattern_cycle_anchor','pattern_cycle_duration'],true)) {
        if ($choice==='pattern_cycle_anchor') $n['cycle']['anchor']=achbotPromotionInputTime($v,$now);
        else {
            $unit=$n['cycle_unit'];$scale=$unit==='d'?86400:3600;
            $n['cycle']['seconds']=achbotPromotionInputInt($v,1,intdiv(PHP_INT_MAX,$scale))*$scale;
        }
        $n['screen']='pattern_cycle_form';unset($n['choice']);return achbotPromoPatternSetGuide($e,$n);
    }
    if (in_array($choice,['pattern_every','pattern_cycle'],true)) {
        $p=$d['config']['benefit_pattern']??null;
        if ($p===null) throw new DomainException('promotion_editor_stale');
        if ($choice==='pattern_every') {
            $cycle=$p['cadence']['cycle']??null;
            $p['cadence']=['kind'=>'every','interval'=>achbotPromotionInputInt($v,1)];
            if ($cycle!==null) $p['cadence']['cycle']=$cycle;
        } else {
            if (!isset($p['cadence'])) throw new DomainException('promotion_editor_stale');
            $parts=array_map('trim',explode('|',$v));
            if (count($parts)!==2||!preg_match('/^[1-9][0-9]*[hd]$/D',$parts[1])) throw new InvalidArgumentException('benefit_pattern_cycle');
            $anchor=achbotPromotionInputTime($parts[0],$now);
            $p['cadence']['cycle']=['anchor'=>$anchor,'seconds'=>achbotPromotionInputEnd($parts[1],$anchor,$now)-$anchor];
        }
        achbotBenefitPatternValidate($p,$d['mode'],$d['config']['routes']??[]);
        $d['config']['benefit_pattern']=$p;$e['guide']=['screen'=>'pattern','section'=>'benefits','field'=>'pattern'];$e['field']=null;return true;
    }
    if (in_array($choice,['pattern_row','pattern_max'],true)) {
        if ($choice==='pattern_row') {
            achbotPromoPatternCommitRow($d,$n,achbotBenefitPatternRowInput($v,$n['pattern_metric'],$d['mode']));
            return achbotPromoPatternSetGuide($e,achbotPromoPatternHome(),true);
        }
        $p=$d['config']['benefit_pattern']??['kind'=>'tiers','metric'=>$n['pattern_metric'],'tiers'=>[]];
        if ($p['metric']!==$n['pattern_metric']) throw new DomainException('promotion_editor_stale');
        if (isset($n['pattern_history'])&&$p['metric']==='history'&&!isset($p['history'])) $p['history']=$n['pattern_history'];
        $p['maximum']=achbotBenefitPatternThresholdInput($v,$p['metric']);
        achbotBenefitPatternValidate($p,$d['mode'],$d['config']['routes']??[]);
        $d['config']['benefit_pattern']=$p;$e['guide']=['screen'=>'pattern','section'=>'benefits','field'=>'pattern'];$e['field']=null;return true;
    }
    return null;
}
