<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

require_once __DIR__.'/PaymentMethodFacts.php';

/** Shared working-form adapter. The condition remains private to the editor
 * until explicit confirmation; existing group/guide owners save the tree. */
function achbotRichConditionKinds(): array {
    return ['activity'=>achbotMessage('payment.promotions.rich_activity'),
        'subscription_count'=>achbotMessage('payment.promotions.rich_subscription_count'),
        'promotion_use'=>achbotMessage('payment.promotions.rich_promotion_use'),
        'broadcast_delivery'=>achbotMessage('payment.promotions.rich_broadcast_delivery'),
        'segment_ref'=>achbotMessage('payment.promotions.groups')];
}
function achbotRichConditionHelp(string $kind): string {
    return match($kind) {
        'activity'=>achbotMessage('payment.promotions.rich_help_activity'),
        'subscription_count'=>achbotMessage('payment.promotions.rich_help_subscription_count'),
        'promotion_use'=>achbotMessage('payment.promotions.rich_help_promotion_use'),
        'broadcast_delivery'=>achbotMessage('payment.promotions.rich_help_broadcast_delivery'),
        'segment_ref'=>achbotMessage('payment.promotions.rich_help_group_ref')
    };
}
function achbotRichConditionMeasures(): array {
    return ['count'=>achbotMessage('payment.promotions.rich_measure_count'),
        'quantity'=>achbotMessage('payment.promotions.rich_measure_quantity'),
        'sum'=>achbotMessage('payment.promotions.rich_measure_sum'),
        'mean'=>achbotMessage('payment.promotions.rich_measure_mean'),
        'first_age'=>achbotMessage('payment.promotions.rich_measure_first_age'),
        'last_age'=>achbotMessage('payment.promotions.rich_measure_last_age'),
        'first_time'=>achbotMessage('payment.promotions.rich_measure_first_time'),
        'last_time'=>achbotMessage('payment.promotions.rich_measure_last_time'),
        'last_gap'=>achbotMessage('payment.promotions.rich_measure_last_gap'),
        'mean_gap'=>achbotMessage('payment.promotions.rich_measure_mean_gap'),
        'median_gap'=>achbotMessage('payment.promotions.rich_measure_median_gap')];
}
function achbotRichConditionMetrics(): array {
    return array_intersect_key(achbotPromoGuideMetrics(),array_fill_keys(['buy','renew','volume','time','topup'],true))+
        ['credited_topup'=>achbotMessage('payment.promotions.rich_metric_credited_topup'),
         'credited_payment'=>achbotMessage('payment.promotions.rich_metric_credited_payment'),
         'success_buy'=>achbotMessage('payment.promotions.rich_metric_success_buy'),
         'success_manual_renew'=>achbotMessage('payment.promotions.rich_metric_success_manual_renew'),
         'success_auto_renew'=>achbotMessage('payment.promotions.rich_metric_success_auto_renew'),
         'success_volume'=>achbotMessage('payment.promotions.rich_metric_success_volume'),
         'success_time'=>achbotMessage('payment.promotions.rich_metric_success_time')];
}
function achbotRichConditionStatuses(string $kind): array {
    if ($kind==='subscription_count') return array_intersect_key(achbotPromoGuideStatuses(),array_fill_keys(['stored','valid','expired','expiring'],true));
    return ['consumed'=>achbotMessage('payment.promotions.rich_status_consumed'),
        'ever_consumed'=>achbotMessage('payment.promotions.rich_status_ever_consumed'),
        'restored'=>achbotMessage('payment.promotions.rich_status_restored')];
}
function achbotRichConditionOps(): array {return achbotPromoGuideOps()+['between'=>achbotMessage('payment.promotions.rich_between')];}
function achbotRichConditionStart(string $kind,?array $existing=null): array {
    if (!achbotAudienceRichConditionKind($kind)) throw new InvalidArgumentException('audience_kind');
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
        'first_age','last_age','last_gap','mean_gap','median_gap'=>achbotMessage('payment.promotions.rich_seconds',['value'=>(string)$v]),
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
    if (!in_array($n['kind'],['subscription_count','segment_ref'],true)) {
        $p=$n['period']??null;
        $s.=' — '.($p===null?achbotMessage('phone_admin.all_history'):
            ($p['kind']==='rolling'?achbotMessage('payment.promotions.rich_rolling_label',['value'=>(string)$p['seconds']]):
                achbotRichConditionDate($p['from']).' / '.achbotRichConditionDate($p['to'])));
    }
    foreach (['rules','broadcasts','segments'] as $k) if (isset($n[$k])) $s.=' — '.achbotPromoGuideScopeLabel($k).': '.count($n[$k]);
    foreach ($n['scope']??[] as $k=>$ids) $s.=' — '.achbotPromoGuideScopeLabel($k).': '.count($ids);
    foreach ($n['payment']??[] as $field=>$ids) {
        $options=achbotPaymentScopeOptions($field,achbotRichPaymentScopeReceiptOnly($n));
        $s.=' — '.achbotRichPaymentScopeLabel($field).': '.implode(' / ',array_map(static fn($id)=>$options[$id]??$id,$ids));
    }
    return $s;
}
function achbotRichConditionListIds(array $n,string $field): array {
    return in_array($field,['rules','broadcasts','segments'],true)?($n[$field]??[]):($n['scope'][$field]??[]);
}
function achbotRichConditionListFields(array $n): array {
    return match($n['kind']){
        'activity'=>array_intersect(['topup','credited_topup','credited_payment'],$n['metrics']??[])&&empty($n['scope'])?[]:['servers','categories','plans'],
        'subscription_count'=>['servers','categories','plans'],
        'promotion_use'=>['rules'],'broadcast_delivery'=>['broadcasts'],'segment_ref'=>['segments']};
}
function achbotRichConditionListSet(array &$n,string $field,array $ids): void {
    if (!in_array($field,achbotRichConditionListFields($n),true)) throw new DomainException('promotion_editor_stale');
    if (in_array($field,['rules','broadcasts','segments'],true)) {if ($ids) $n[$field]=$ids;else unset($n[$field]);}
    else {if ($ids) $n['scope'][$field]=$ids;else unset($n['scope'][$field]);if (empty($n['scope'])) unset($n['scope']);}
}
function achbotRichPaymentScopeLabel(string $field): string {
    return match($field) {
        'methods'=>achbotMessage('payment.promotions.rich_payment_methods'),
        'networks'=>achbotMessage('payment.promotions.rich_payment_networks'),
        'origins'=>achbotMessage('payment.promotions.rich_payment_origins')
    };
}
/** The common callback envelope uses lowercase ASCII actions. Resolve a
 * selected token back to the registry's original case-preserving ID. */
function achbotRichPaymentScopeActions(string $field,bool $receiptOnly=true): array {
    $out=[];
    foreach (achbotPaymentScopeOptions($field,$receiptOnly) as $id=>$label) {
        $token=strtolower($id);
        if (!preg_match('/^[a-z0-9_]+$/D',$token)||isset($out[$token]))
            throw new LogicException('payment_scope_action_identity');
        $out[$token]=['id'=>$id,'label'=>$label];
    }
    return $out;
}
function achbotRichPaymentScopeToggle(string $field,array $ids,string $token,bool $receiptOnly=true): array {
    $choice=achbotRichPaymentScopeActions($field,$receiptOnly)[$token]??null;
    if ($choice===null) throw new DomainException('promotion_editor_stale');
    $id=$choice['id'];
    return in_array($id,$ids,true)?array_values(array_diff($ids,[$id])):[...$ids,$id];
}
function achbotRichPaymentScopeReceiptOnly(array $n): bool {
    // Retain previously authored Wallet/origin selections so they can be
    // explicitly corrected after changing the metric, not silently dropped.
    return achbotActivityPaymentScopeMode($n['metrics']??[])!=='service' &&
        !isset($n['payment']['origins']) && !in_array('wallet',$n['payment']['methods']??[],true);
}
function achbotRichPaymentScopeFields(array $n): array {
    if ($n['kind']!=='activity') return [];
    $mode=achbotActivityPaymentScopeMode($n['metrics']??[]);
    if ($mode===null&&!isset($n['payment'])) return [];
    return achbotRichPaymentScopeReceiptOnly($n)?['methods','networks']:['methods','networks','origins'];
}
function achbotRichConditionListReset(array &$f): void {$f['after']=0;$f['history']=[];}
function achbotRichConditionReady(array $n,int $now): bool {
    try {
        if ($n['kind']==='segment_ref') {
            if (empty($n['segments'])) return false;
            achbotAudienceValidate($n,$now);return true;
        }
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
        $lines[]=achbotRichConditionLabel($n);$lines[]=achbotRichConditionHelp($n['kind']);
        if ($n['kind']==='activity') {
            $add(achbotMessage('payment.promotions.rich_choose_measure'),'rich_measure');
            $add(achbotMessage('payment.promotions.rich_choose_metrics'),'rich_metrics');
        }
        if (in_array($n['kind'],['subscription_count','promotion_use'],true)) $add(achbotMessage('payment.promotions.rich_choose_status'),'rich_status');
        if (($n['status']??null)==='expiring') $add(achbotMessage('payment.promotions.rich_expiry'),'rich_expiry');
        if ($n['kind']!=='segment_ref') $add(achbotMessage('payment.promotions.rich_choose_operator'),'rich_operator');
        if (isset($n['operator']) && ($n['kind']!=='activity'||isset($n['measure']))) $add(achbotMessage('payment.promotions.rich_choose_value'),'rich_value');
        if (!in_array($n['kind'],['subscription_count','segment_ref'],true)) $add(achbotMessage('payment.promotions.rich_choose_period'),'rich_period');
        foreach (achbotRichConditionListFields($n) as $k) $add(achbotPromoGuideScopeLabel($k).' ('.count(achbotRichConditionListIds($n,$k)).')','rich_list_'.$k);
        foreach (achbotRichPaymentScopeFields($n) as $k) $add(achbotRichPaymentScopeLabel($k).' ('.count($n['payment'][$k]??[]).')','rich_payment_'.$k);
        if (achbotRichConditionReady($n,$now)) $add(achbotMessage('payment.customer_groups.group_confirm'),'rich_confirm');
        else $lines[]=achbotMessage('payment.promotions.rich_incomplete');
    } elseif (in_array($step,['measure','metrics','status','operator'],true)) {
        $lines[]=match($step) {
            'measure'=>achbotMessage('payment.promotions.rich_choose_measure'),
            'metrics'=>achbotMessage('payment.promotions.rich_choose_metrics'),
            'status'=>achbotMessage('payment.promotions.rich_choose_status'),
            'operator'=>achbotMessage('payment.promotions.rich_choose_operator')
        };
        $choices=match($step){'measure'=>achbotRichConditionMeasures(),'metrics'=>achbotRichConditionMetrics(),
            'status'=>achbotRichConditionStatuses($n['kind']),'operator'=>achbotRichConditionOps()};
        foreach ($choices as $k=>$label) {
            $selected=$step==='metrics'?in_array($k,$n['metrics']??[],true):($n[$step]??null)===$k;
            $add(($selected?'✓ ':'').$label,'rich_pick_'.$k);
        }
        if ($step==='metrics') $add(achbotMessage('payment.promotions.rich_done'),'rich_done');
    } elseif ($step==='payment_scope') {
        $field=$f['payment_field'];$selected=$n['payment'][$field]??[];
        $lines[]=achbotRichPaymentScopeLabel($field);
        $lines[]=achbotMessage('payment.promotions.rich_payment_scope_help');
        foreach (achbotRichPaymentScopeActions($field,achbotRichPaymentScopeReceiptOnly($n)) as $token=>$choice)
            $add((in_array($choice['id'],$selected,true)?'✓ ':'').$choice['label'],'rich_payment_toggle_'.$token);
        $add(achbotMessage('payment.promotions.rich_done'),'rich_done');
    } elseif ($step==='period') {
        $add(achbotMessage('phone_admin.all_history'),'rich_all');
        $add(achbotMessage('payment.promotions.rich_rolling'),'rich_rolling');
        $add(achbotMessage('payment.promotions.rich_absolute'),'rich_absolute');
    } elseif ($step==='list') {
        $field=$f['list'];$ids=achbotRichConditionListIds($n,$field);$query=$f['query']??'';
        $lines[]=achbotPromoGuideScopeLabel($field).': '.count($ids);
        $found=achbotPromoGuideList($db,$field,$f['after'],$query,!empty($f['selected'])?$ids:null,
            empty($f['selected'])&&in_array($field,['servers','categories','plans'],true));
        $more=count($found)>20;if ($more) array_pop($found);
        foreach ($found as $r) $add((in_array((int)$r['id'],$ids,true)?'✓ ':'').$r['label'],'rich_toggle_'.$r['id']);
        if ($more&&$found) $add(achbotMessage('payment.promotions.next'),'rich_page_'.end($found)['id']);
        if ($f['history']) $add(achbotMessage('payment.customer_groups.previous_page'),'rich_prev');
        $add(achbotMessage(!empty($f['selected'])?'payment.promotions.rich_show_all':'payment.promotions.rich_show_selected'),'rich_selected');
        $add(achbotMessage('payment.promotions.rich_search'),'rich_search');
        $add(achbotMessage('payment.promotions.rich_ids'),'rich_ids');
        $add(achbotMessage('payment.promotions.rich_done'),'rich_done');
    } else {
        $lines[]=$step==='value'?match($n['measure']??'count'){
            'first_time','last_time'=>achbotMessage('payment.promotions.rich_date_input'),
            'first_age','last_age','last_gap','mean_gap','median_gap'=>achbotMessage('payment.promotions.rich_duration_input'),
            default=>achbotMessage('payment.promotions.rich_number_input')
        }:match($step){
            'rolling'=>achbotMessage('payment.promotions.rich_rolling_input'),
            'absolute'=>achbotMessage('payment.promotions.rich_absolute_input'),
            'expiry'=>achbotMessage('payment.promotions.rich_expiry_input'),
            'search'=>achbotMessage('payment.promotions.rich_search_input'),
            'ids'=>achbotMessage('payment.promotions.rich_ids_input')
        };
        if ($step==='value'&&($n['operator']??null)==='between') $lines[]=achbotMessage('payment.promotions.rich_two_values');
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
        if (preg_match('/^rich_payment_(methods|networks|origins)$/D',$action,$m)&&in_array($m[1],achbotRichPaymentScopeFields($n),true)) {
            $f['step']='payment_scope';$f['payment_field']=$m[1];return 'stay';
        }
        if (preg_match('/^rich_list_(servers|categories|plans|rules|broadcasts|segments)$/D',$action,$m)&&in_array($m[1],achbotRichConditionListFields($n),true)) {
            $f['step']='list';$f['list']=$m[1];$f['query']='';$f['selected']=false;achbotRichConditionListReset($f);return 'stay';
        }
        $next=substr($action,5);
        $allowed=$n['kind']==='segment_ref'?[]:['operator'];
        if (isset($n['operator'])&&($n['kind']!=='activity'||isset($n['measure']))) $allowed[]='value';
        if ($n['kind']==='activity') array_push($allowed,'measure','metrics');
        if (in_array($n['kind'],['subscription_count','promotion_use'],true)) $allowed[]='status';
        if (($n['status']??null)==='expiring') $allowed[]='expiry';
        if (!in_array($n['kind'],['subscription_count','segment_ref'],true)) $allowed[]='period';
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
    } elseif ($step==='payment_scope') {
        $field=$f['payment_field'];
        if ($action==='rich_done') {$f['step']='home';unset($f['payment_field']);return 'stay';}
        $prefix='rich_payment_toggle_';
        if (str_starts_with($action,$prefix)) {
            $ids=achbotRichPaymentScopeToggle($field,$n['payment'][$field]??[],substr($action,strlen($prefix)),achbotRichPaymentScopeReceiptOnly($n));
            if ($ids) $n['payment'][$field]=$ids;else unset($n['payment'][$field]);
            if (empty($n['payment'])) unset($n['payment']);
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
