<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Shared working-form adapter. The condition remains private to the editor
 * until explicit confirmation; existing group/guide owners save the tree. */
function achbotRichConditionText(string $key,array $args=[]): string {
    return achbotMessage('payment.promotions.rich_'.$key,$args);
}
function achbotRichConditionKinds(): array {
    $out=[];foreach (['activity','subscription_count','promotion_use','broadcast_delivery'] as $kind)
        $out[$kind]=achbotRichConditionText($kind);
    return $out;
}
function achbotRichConditionMeasures(): array {
    $out=[];foreach (achbotAudienceActivityMeasures() as $m) $out[$m]=achbotRichConditionText('measure_'.$m);
    return $out;
}
function achbotRichConditionMetrics(): array {
    return array_intersect_key(achbotPromoGuideMetrics(),array_fill_keys(['buy','renew','volume','time','topup'],true));
}
function achbotRichConditionStatuses(string $kind): array {
    if ($kind==='subscription_count') return array_intersect_key(achbotPromoGuideStatuses(),array_fill_keys(['stored','valid','expired','expiring'],true));
    $out=[];foreach (['consumed','ever_consumed','restored'] as $s) $out[$s]=achbotRichConditionText('status_'.$s);
    return $out;
}
function achbotRichConditionOps(): array {return achbotPromoGuideOps()+['between'=>achbotRichConditionText('between')];}
function achbotRichConditionStart(string $kind,?array $existing=null): array {
    if (!achbotAudienceRichFactKind($kind)) throw new InvalidArgumentException('audience_kind');
    $leaf=($existing['kind']??null)===$kind?$existing:['kind'=>$kind];
    unset($leaf['negated']);
    return ['leaf'=>$leaf,'step'=>'home'];
}
function achbotRichConditionInputStep(array $f): bool {
    return in_array($f['step'],['value','rolling','absolute','expiry','search','ids'],true);
}
function achbotRichConditionDate(int $ts): string {
    return (new DateTimeImmutable('@'.$ts))->setTimezone(new DateTimeZone('Asia/Tehran'))->format('Y-m-d H:i:s');
}
function achbotRichConditionValueLabel(array $n,int $v): string {
    return match($n['measure']??'count') {
        'first_time','last_time'=>achbotRichConditionDate($v),
        'first_age','last_age','last_gap','mean_gap','median_gap'=>achbotRichConditionText('seconds',['value'=>(string)$v]),
        'sum','mean'=>number_format($v,0,'.',',').achbotMessage('labels.currency_toman_suffix'),
        default=>number_format($v,0,'.',',')
    };
}
function achbotRichConditionLabel(array $n): string {
    $s=achbotRichConditionKinds()[$n['kind']];
    if (isset($n['measure'])) $s.=' — '.achbotRichConditionMeasures()[$n['measure']];
    if (isset($n['metrics'])) {
        $labels=achbotRichConditionMetrics();
        $s.=' — '.implode(' / ',array_map(static fn($m)=>$labels[$m],$n['metrics']));
    }
    if (isset($n['status'])) $s.=' — '.achbotRichConditionStatuses($n['kind'])[$n['status']];
    if (isset($n['days'])) $s.=' — '.achbotMessage('payment.promotions.preview_future_days',['days'=>$n['days']]);
    if (isset($n['operator'],$n['value'])) {
        $s.=' — '.achbotRichConditionOps()[$n['operator']].' '.achbotRichConditionValueLabel($n,$n['value']);
        if (isset($n['upper'])) $s.=' / '.achbotRichConditionValueLabel($n,$n['upper']);
    }
    if ($n['kind']!=='subscription_count') {
        $p=$n['period']??null;
        $s.=' — '.($p===null?achbotMessage('phone_admin.all_history'):
            ($p['kind']==='rolling'?achbotRichConditionText('rolling_label',['value'=>(string)$p['seconds']]):
                achbotRichConditionDate($p['from']).' / '.achbotRichConditionDate($p['to'])));
    }
    foreach (['rules','broadcasts'] as $k) if (isset($n[$k])) $s.=' — '.achbotPromoGuideScopeLabel($k).': '.count($n[$k]);
    foreach ($n['scope']??[] as $k=>$ids) $s.=' — '.achbotPromoGuideScopeLabel($k).': '.count($ids);
    return $s;
}
function achbotRichConditionListIds(array $n,string $field): array {
    return in_array($field,['rules','broadcasts'],true)?($n[$field]??[]):($n['scope'][$field]??[]);
}
function achbotRichConditionListFields(array $n): array {
    return match($n['kind']){
        'activity'=>in_array('topup',$n['metrics']??[],true)&&empty($n['scope'])?[]:['servers','categories','plans'],
        'subscription_count'=>['servers','categories','plans'],
        'promotion_use'=>['rules'],'broadcast_delivery'=>['broadcasts']};
}
function achbotRichConditionListSet(array &$n,string $field,array $ids): void {
    if (!in_array($field,achbotRichConditionListFields($n),true)) throw new DomainException('promotion_editor_stale');
    if (in_array($field,['rules','broadcasts'],true)) {if ($ids) $n[$field]=$ids;else unset($n[$field]);}
    else {if ($ids) $n['scope'][$field]=$ids;else unset($n['scope'][$field]);if (empty($n['scope'])) unset($n['scope']);}
}
function achbotRichConditionListReset(array &$f): void {$f['after']=0;$f['history']=[];}
function achbotRichConditionReady(array $n,int $now): bool {
    try {
        if (!isset($n['operator'],$n['value'])) return false;
        if ($n['kind']==='activity' && !isset($n['metrics'],$n['measure'])) return false;
        if ($n['kind']==='subscription_count' && !isset($n['status'])) return false;
        if ($n['kind']==='promotion_use' && !isset($n['status'],$n['rules'])) return false;
        if ($n['kind']==='broadcast_delivery' && !isset($n['broadcasts'])) return false;
        achbotAudienceValidate($n,$now);return true;
    } catch (InvalidArgumentException $e) {return false;}
}
function achbotRichConditionView(mysqli $db,array $f,int $now): array {
    $n=$f['leaf'];$step=$f['step'];$title=achbotRichConditionKinds()[$n['kind']];$lines=[];$rows=[];
    $add=static function(string $label,string $action)use(&$rows):void{$rows[]=[$label,$action];};
    if ($step==='home') {
        $lines[]=achbotRichConditionLabel($n);$lines[]=achbotRichConditionText('help_'.$n['kind']);
        if ($n['kind']==='activity') {
            $add(achbotRichConditionText('choose_measure'),'rich_measure');
            $add(achbotRichConditionText('choose_metrics'),'rich_metrics');
        }
        if (in_array($n['kind'],['subscription_count','promotion_use'],true)) $add(achbotRichConditionText('choose_status'),'rich_status');
        if (($n['status']??null)==='expiring') $add(achbotRichConditionText('expiry'),'rich_expiry');
        $add(achbotRichConditionText('choose_operator'),'rich_operator');
        if (isset($n['operator']) && ($n['kind']!=='activity'||isset($n['measure']))) $add(achbotRichConditionText('choose_value'),'rich_value');
        if ($n['kind']!=='subscription_count') $add(achbotRichConditionText('choose_period'),'rich_period');
        foreach (achbotRichConditionListFields($n) as $k) $add(achbotPromoGuideScopeLabel($k).' ('.count(achbotRichConditionListIds($n,$k)).')','rich_list_'.$k);
        if (achbotRichConditionReady($n,$now)) $add(achbotMessage('payment.customer_groups.group_confirm'),'rich_confirm');
        else $lines[]=achbotRichConditionText('incomplete');
    } elseif (in_array($step,['measure','metrics','status','operator'],true)) {
        $lines[]=achbotRichConditionText('choose_'.$step);
        $choices=match($step){'measure'=>achbotRichConditionMeasures(),'metrics'=>achbotRichConditionMetrics(),
            'status'=>achbotRichConditionStatuses($n['kind']),'operator'=>achbotRichConditionOps()};
        foreach ($choices as $k=>$label) {
            $selected=$step==='metrics'?in_array($k,$n['metrics']??[],true):($n[$step]??null)===$k;
            $add(($selected?'✓ ':'').$label,'rich_pick_'.$k);
        }
        if ($step==='metrics') $add(achbotRichConditionText('done'),'rich_done');
    } elseif ($step==='period') {
        $add(achbotMessage('phone_admin.all_history'),'rich_all');
        $add(achbotRichConditionText('rolling'),'rich_rolling');
        $add(achbotRichConditionText('absolute'),'rich_absolute');
    } elseif ($step==='list') {
        $field=$f['list'];$ids=achbotRichConditionListIds($n,$field);$query=$f['query']??'';
        $lines[]=achbotPromoGuideScopeLabel($field).': '.count($ids);
        $found=achbotPromoGuideList($db,$field,$f['after'],$query,!empty($f['selected'])?$ids:null,
            empty($f['selected'])&&in_array($field,['servers','categories','plans'],true));
        $more=count($found)>20;if ($more) array_pop($found);
        foreach ($found as $r) $add((in_array((int)$r['id'],$ids,true)?'✓ ':'').$r['label'],'rich_toggle_'.$r['id']);
        if ($more&&$found) $add(achbotMessage('payment.promotions.next'),'rich_page_'.end($found)['id']);
        if ($f['history']) $add(achbotMessage('payment.customer_groups.previous_page'),'rich_prev');
        $add(achbotRichConditionText(!empty($f['selected'])?'show_all':'show_selected'),'rich_selected');
        $add(achbotRichConditionText('search'),'rich_search');
        $add(achbotRichConditionText('ids'),'rich_ids');
        $add(achbotRichConditionText('done'),'rich_done');
    } else {
        $key=$step==='value'?match($n['measure']??'count'){
            'first_time','last_time'=>'date_input','first_age','last_age','last_gap','mean_gap','median_gap'=>'duration_input',default=>'number_input'}:$step.'_input';
        $lines[]=achbotRichConditionText($key);
        if ($step==='value'&&($n['operator']??null)==='between') $lines[]=achbotRichConditionText('two_values');
    }
    $add(achbotMessage('payment.customer_groups.back'),'rich_back');
    return [$title,$lines,$rows];
}
/** Returns true only at explicit condition confirmation. A Back from the
 * form home returns to the owner without committing the working leaf. */
function achbotRichConditionAction(mysqli $db,array &$f,string $action,int $now): string {
    $n=&$f['leaf'];$step=$f['step'];
    if ($action==='rich_back') {
        if ($step==='home') return 'cancel';
        $f['step']=in_array($step,['search','ids'],true)?'list':(in_array($step,['rolling','absolute'],true)?'period':'home');
        return 'stay';
    }
    if ($step==='home') {
        if ($action==='rich_confirm') {achbotAudienceValidate($n,$now);return 'commit';}
        if (preg_match('/^rich_list_(servers|categories|plans|rules|broadcasts)$/D',$action,$m)&&in_array($m[1],achbotRichConditionListFields($n),true)) {
            $f['step']='list';$f['list']=$m[1];$f['query']='';$f['selected']=false;achbotRichConditionListReset($f);return 'stay';
        }
        $next=substr($action,5);
        $allowed=['operator'];
        if (isset($n['operator'])&&($n['kind']!=='activity'||isset($n['measure']))) $allowed[]='value';
        if ($n['kind']==='activity') array_push($allowed,'measure','metrics');
        if (in_array($n['kind'],['subscription_count','promotion_use'],true)) $allowed[]='status';
        if (($n['status']??null)==='expiring') $allowed[]='expiry';
        if ($n['kind']!=='subscription_count') $allowed[]='period';
        if (str_starts_with($action,'rich_')&&in_array($next,$allowed,true)) {$f['step']=$next;return 'stay';}
    } elseif (in_array($step,['measure','metrics','status','operator'],true)) {
        if ($step==='metrics'&&$action==='rich_done') {$f['step']='home';return 'stay';}
        $choices=match($step){'measure'=>achbotRichConditionMeasures(),'metrics'=>achbotRichConditionMetrics(),
            'status'=>achbotRichConditionStatuses($n['kind']),'operator'=>achbotRichConditionOps()};
        $k=substr($action,10);
        if (str_starts_with($action,'rich_pick_')&&isset($choices[$k])) {
            if ($step==='metrics') {
                $ids=$n['metrics']??[];$n['metrics']=in_array($k,$ids,true)?array_values(array_diff($ids,[$k])):[...$ids,$k];
                if (!$n['metrics']) unset($n['metrics']);
                // Retain scope choices for explicit correction, not silent broadening.
            } else {
                if ($step==='measure'&&($n['measure']??null)!==$k) unset($n['value'],$n['upper']);
                if ($step==='operator'&&($n['operator']??null)!==$k) unset($n['value'],$n['upper']);
                if ($step==='status'&&$k!=='expiring') unset($n['days']);
                $n[$step]=$k;$f['step']='home';
            }
            return 'stay';
        }
    } elseif ($step==='period') {
        if ($action==='rich_all') {unset($n['period']);$f['step']='home';return 'stay';}
        if (in_array($action,['rich_rolling','rich_absolute'],true)) {$f['step']=substr($action,5);return 'stay';}
    } elseif ($step==='list') {
        $field=$f['list'];$ids=achbotRichConditionListIds($n,$field);
        if ($action==='rich_done') {$f['step']='home';return 'stay';}
        if ($action==='rich_search'||$action==='rich_ids') {$f['step']=substr($action,5);return 'stay';}
        if ($action==='rich_selected') {$f['selected']=empty($f['selected']);$f['query']='';achbotRichConditionListReset($f);return 'stay';}
        if ($action==='rich_prev'&&$f['history']) {$f['after']=array_pop($f['history']);return 'stay';}
        if (preg_match('/^rich_page_([0-9]+)$/D',$action,$m)) {$f['history'][]=$f['after'];$f['after']=achbotPromotionInputInt($m[1]);return 'stay';}
        if (preg_match('/^rich_toggle_([0-9]+)$/D',$action,$m)) {
            $id=achbotPromotionInputInt($m[1],1);
            if (!in_array($id,$ids,true)) {
                [$table,$key,,$where]=achbotPromoGuideListSpec($field);
                if (in_array($field,['servers','categories','plans'],true)) $where='1=1';
                if (!achbotProviderRow($db,"SELECT $key FROM $table WHERE $key=? AND ($where)",'i',[$id]))
                    throw new DomainException('promotion_target_unavailable');
                $ids[]=$id;
            } else $ids=array_values(array_diff($ids,[$id]));
            achbotRichConditionListSet($n,$field,$ids);return 'stay';
        }
    }
    throw new DomainException('promotion_editor_stale');
}
function achbotRichConditionDuration(string $v,int $min=0): int {
    if (!preg_match('/^([0-9]+)([dhms])?$/D',$v,$m)) throw new InvalidArgumentException('audience_activity_period');
    $factor=match($m[2]??'d'){'d'=>86400,'h'=>3600,'m'=>60,'s'=>1};
    return achbotPromotionInputInt($m[1],$min,intdiv(PHP_INT_MAX,$factor))*$factor;
}
function achbotRichConditionInput(array &$f,string $text,int $now): void {
    $n=&$f['leaf'];$step=$f['step'];$v=trim(achbotPromoGuideDigits($text));
    if ($step==='search') {
        if ($v===''||!mb_check_encoding($v,'UTF-8')) throw new InvalidArgumentException('promotion_search');
        $f['query']=$v;achbotRichConditionListReset($f);$f['step']='list';return;
    }
    if ($step==='ids') {
        $ids=achbotPromoGuideParseUserSelection(achbotRichConditionListIds($n,$f['list']),'numeric_replace',$v);
        achbotRichConditionListSet($n,$f['list'],$ids);achbotRichConditionListReset($f);$f['step']='list';return;
    }
    if ($step==='value'||$step==='absolute') {
        $parts=preg_split('/\R/u',$v);$two=$step==='absolute'||$n['operator']==='between';
        if (count($parts)!==($two?2:1)) throw new InvalidArgumentException('audience_activity_range');
        $parse=static fn($p)=>match($step==='absolute'?'first_time':($n['measure']??'count')){
            'first_time','last_time'=>achbotPromotionInputTime(trim($p),$now),
            'first_age','last_age','last_gap','mean_gap','median_gap'=>achbotRichConditionDuration(trim($p)),
            default=>achbotPromotionInputInt(trim($p))};
        $a=$parse($parts[0]);$b=$two?$parse($parts[1]):null;
        if ($two&&$b<$a) throw new InvalidArgumentException('audience_activity_range');
        if ($step==='absolute') $n['period']=['kind'=>'absolute','from'=>$a,'to'=>$b];
        else {$n['value']=$a;if ($two) $n['upper']=$b;else unset($n['upper']);}
    } elseif ($step==='rolling') $n['period']=['kind'=>'rolling','seconds'=>achbotRichConditionDuration($v,1)];
    elseif ($step==='expiry') $n['days']=achbotPromotionInputInt($v,1,intdiv(PHP_INT_MAX,86400));
    else throw new DomainException('promotion_editor_stale');
    $f['step']='home';
}
