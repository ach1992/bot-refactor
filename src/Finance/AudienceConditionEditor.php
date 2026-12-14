<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

require_once __DIR__.'/PaymentMethodFacts.php';

/** Shared working-form adapter. The condition remains private to the editor
 * until explicit confirmation; existing group/guide owners save the tree. */
function achbotRichConditionKinds(): array {
    return ['activity'=>achbotMessage('payment.promotions.rich_activity'),
        'subscription_count'=>achbotMessage('payment.promotions.rich_subscription_count'),
        'service_lifecycle'=>achbotMessage('payment.promotions.rich_service_lifecycle'),
        'payment_lifecycle'=>achbotMessage('payment.promotions.rich_payment_lifecycle'),
        'promotion_use'=>achbotMessage('payment.promotions.rich_promotion_use'),
        'broadcast_delivery'=>achbotMessage('payment.promotions.rich_broadcast_delivery'),
        'segment_ref'=>achbotMessage('payment.promotions.groups')];
}
function achbotRichConditionHelp(string $kind): string {
    return match($kind) {
        'activity'=>achbotMessage('payment.promotions.rich_help_activity'),
        'subscription_count'=>achbotMessage('payment.promotions.rich_help_subscription_count'),
        'service_lifecycle'=>achbotMessage('payment.promotions.rich_help_service_lifecycle'),
        'payment_lifecycle'=>achbotMessage('payment.promotions.rich_help_payment_lifecycle'),
        'promotion_use'=>achbotMessage('payment.promotions.rich_help_promotion_use'),
        'broadcast_delivery'=>achbotMessage('payment.promotions.rich_help_broadcast_delivery'),
        'segment_ref'=>achbotMessage('payment.promotions.rich_help_group_ref')
    };
}
function achbotRichConditionMeasures(): array {
    return ['count'=>achbotMessage('payment.promotions.rich_measure_count'),
        'streak'=>achbotMessage('payment.promotions.rich_measure_streak'),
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
function achbotRichLifecycleBases(): array {
    return ['current'=>achbotMessage('payment.promotions.rich_lifecycle_current'),
        'event'=>achbotMessage('payment.promotions.rich_lifecycle_event')];
}
function achbotRichLifecycleRoutes(string $kind): array {
    $labels=achbotPromoGuideMetrics()+['auto_renew'=>achbotMessage('payment.promotions.guide_auto_renew')];
    return array_intersect_key($labels,achbotAudienceLifecycleRoutes($kind));
}
function achbotRichLifecyclePeriodAvailable(array $n): bool {
    return !in_array($n['kind'],['subscription_count','segment_ref'],true)&&
        (!achbotAudienceLifecycleKind($n['kind'])||($n['basis']??null)==='event');
}
function achbotRichConditionStatuses(string $kind,?string $basis=null): array {
    if (achbotAudienceLifecycleKind($kind)) {
        $labels=[
            'awaiting_funds'=>achbotMessage('payment.promotions.rich_lifecycle_awaiting_funds'),
            'funded'=>achbotMessage('payment.promotions.rich_lifecycle_funded'),
            'prepared'=>achbotMessage('payment.promotions.rich_lifecycle_prepared'),
            'dispatching'=>achbotMessage('payment.promotions.rich_lifecycle_dispatching'),
            'applied'=>achbotMessage('payment.promotions.rich_lifecycle_applied'),
            'completed'=>achbotMessage('payment.promotions.rich_lifecycle_completed'),
            'cancelled'=>achbotMessage('payment.promotions.rich_lifecycle_cancelled'),
            'unresolved'=>achbotMessage('payment.promotions.rich_lifecycle_unresolved'),
            'resolved'=>achbotMessage('payment.promotions.rich_lifecycle_resolved'),
            'closed'=>achbotMessage('payment.promotions.rich_lifecycle_closed'),
            'refunded'=>achbotMessage('payment.promotions.rich_lifecycle_refunded'),
            'partial_retained'=>achbotMessage('payment.promotions.rich_lifecycle_partial_retained'),
            'failure_recorded'=>achbotMessage('payment.promotions.rich_lifecycle_failure_recorded'),
            'admitted'=>achbotMessage('payment.promotions.rich_lifecycle_admitted'),
            'awaiting_payment'=>achbotMessage('payment.promotions.rich_lifecycle_awaiting_payment'),
            'awaiting_receipt'=>achbotMessage('payment.promotions.rich_lifecycle_awaiting_receipt'),
            'receipt_review'=>achbotMessage('payment.promotions.rich_lifecycle_receipt_review'),
            'receipt_uncertain'=>achbotMessage('payment.promotions.rich_lifecycle_receipt_uncertain'),
            'receipt_invalid'=>achbotMessage('payment.promotions.rich_lifecycle_receipt_invalid'),
            'hosted_waiting'=>achbotMessage('payment.promotions.rich_lifecycle_hosted_waiting'),
            'hosted_confirming'=>achbotMessage('payment.promotions.rich_lifecycle_hosted_confirming'),
            'needs_review'=>achbotMessage('payment.promotions.rich_lifecycle_needs_review'),
            'draft_closed'=>achbotMessage('payment.promotions.rich_lifecycle_draft_closed'),
            'service_superseded'=>achbotMessage('payment.promotions.rich_lifecycle_service_superseded'),
            'expired'=>achbotMessage('payment.promotions.rich_lifecycle_expired'),
            'declined'=>achbotMessage('payment.promotions.rich_lifecycle_declined'),
            'provider_failed_observed'=>achbotMessage('payment.promotions.rich_lifecycle_provider_failed_observed'),
            'provider_partial_observed'=>achbotMessage('payment.promotions.rich_lifecycle_provider_partial_observed'),
            'provider_refund_observed'=>achbotMessage('payment.promotions.rich_lifecycle_provider_refund_observed'),
            'verified'=>achbotMessage('payment.promotions.rich_lifecycle_verified'),
            'credited'=>achbotMessage('payment.promotions.rich_lifecycle_credited'),
            'issued'=>achbotMessage('payment.promotions.rich_lifecycle_issued'),
            'receipt_started'=>achbotMessage('payment.promotions.rich_lifecycle_receipt_started'),
        ];
        return array_intersect_key($labels,array_fill_keys(achbotAudienceLifecycleStatuses($kind,$basis??''),true));
    }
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
function achbotRichSubjectActivityStart(?array $existing=null,string $kind='subject_activity'): array {
    if (($existing['kind']??$kind)==='subject_topup_activity')
        return achbotRichConditionStart('activity',$existing['value']??['kind'=>'activity','metrics'=>['credited_topup'],'measure'=>'count'])
            +['subject_topup_activity'=>true];
    return achbotRichConditionStart('activity',$existing['value']??null)+['subject_activity'=>true,
        'identity'=>$existing['identity']??'reference','admission'=>$existing['admission']??null,
        'continuous'=>$existing['continuous']??false,'reset_on_end'=>$existing['reset_on_end']??false];
}
function achbotRichConditionResult(array $f): array {
    if (!empty($f['subject_topup_activity'])) return ['kind'=>'subject_topup_activity','value'=>$f['leaf']];
    if (empty($f['subject_activity'])) return $f['leaf'];
    return ['kind'=>'subject_activity','value'=>$f['leaf'],'identity'=>$f['identity']]+
        ($f['admission']!==null?['admission'=>$f['admission']]:[])+($f['continuous']?['continuous'=>true]:[])+
        (!empty($f['reset_on_end'])?['reset_on_end'=>true]:[]);
}
/** Reuse the existing verified activity form to author a numerical
 * benefit basis. No redundant comparison/threshold is written. */
function achbotRichBenefitHistoryStart(string $mode,string $kind,?array $existing=null): array {
    $form=$kind==='activity'?achbotRichConditionStart('activity',$existing):achbotRichSubjectActivityStart($existing,$kind);
    return $form+['benefit_history'=>$mode];
}
function achbotRichBenefitHistoryLabel(array $history): string {
    return $history['kind']==='activity'?achbotRichConditionLabel($history):achbotRichSubjectActivityLabel($history);
}
function achbotRichBenefitHistoryChoices(array $f,string $step,array $choices): array {
    if (!isset($f['benefit_history'])) return $choices;
    return match($step) {
        'measure'=>array_intersect_key($choices,array_fill_keys(['count','quantity','sum','streak'],true)),
        'metrics'=>array_intersect_key($choices,achbotServiceSuccessMetrics()+['credited_topup'=>true,'credited_payment'=>true]),
        default=>$choices
    };
}
function achbotRichSubjectIdentityLabel(string $identity): string {
    return achbotMessage($identity==='reference'?'payment.promotions.rich_same_reference':'payment.promotions.rich_same_physical');
}
function achbotRichSubjectAdmissionLabel(?array $n): string {
    return $n===null?achbotMessage('payment.promotions.rich_any_admission'):achbotPromoGuideNodeLabel($n);
}
function achbotRichSubjectActivityLabel(array $n): string {
    if ($n['kind']==='subject_topup_activity') return achbotRichConditionLabel($n['value']).' — '.achbotMessage('payment.promotions.rich_subject_topup_activity');
    return achbotRichConditionLabel($n['value']).' — '.achbotRichSubjectIdentityLabel($n['identity']).
        (isset($n['admission'])?' — '.achbotRichSubjectAdmissionLabel($n['admission']):'').
        (!empty($n['continuous'])?' — '.achbotMessage('payment.promotions.rich_since_success_consent'):'').
        (!empty($n['reset_on_end'])?' — '.achbotMessage('payment.promotions.rich_reset_on_end'):'');
}
function achbotRichConditionInputStep(array $f): bool {
    return in_array($f['step'],['value','rolling','absolute','expiry','search','ids','gap','calendar_tz','calendar_hours'],true);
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
function achbotRichCalendarWeekdays(): array {
    return [1=>achbotMessage('payment.promotions.rich_monday'),2=>achbotMessage('payment.promotions.rich_tuesday'),
        3=>achbotMessage('payment.promotions.rich_wednesday'),4=>achbotMessage('payment.promotions.rich_thursday'),
        5=>achbotMessage('payment.promotions.rich_friday'),6=>achbotMessage('payment.promotions.rich_saturday'),
        7=>achbotMessage('payment.promotions.rich_sunday')];
}
function achbotRichCalendarClock(int $seconds): string {
    return sprintf('%02d:%02d:%02d',intdiv($seconds,3600),intdiv($seconds%3600,60),$seconds%60);
}
function achbotRichCalendarLabel(array $c): string {
    $days=achbotRichCalendarWeekdays();
    return ($c['timezone']??achbotMessage('payment.promotions.rich_incomplete')).' / '.
        (isset($c['weekdays'])?implode(' / ',array_map(static fn($d)=>$days[$d],$c['weekdays'])):achbotMessage('payment.promotions.rich_all_weekdays')).
        ' / '.(isset($c['start'])?achbotRichCalendarClock($c['start']).' – '.achbotRichCalendarClock($c['end']):achbotMessage('payment.promotions.rich_all_hours'));
}
function achbotRichCalendarTimeInput(string $v): array {
    if (!preg_match('/^([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?\s*-\s*([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?$/D',$v,$m))
        throw new InvalidArgumentException('audience_activity_hours');
    $seconds=static function(int $h,int $m,int $s): int {
        if ($h>24||$m>59||$s>59||($h===24&&($m!==0||$s!==0))) throw new InvalidArgumentException('audience_activity_hours');
        return $h*3600+$m*60+$s;
    };
    $start=$seconds((int)$m[1],(int)$m[2],(int)($m[3]??0));
    $end=$seconds((int)$m[4],(int)$m[5],(int)($m[6]??0));
    if ($start===86400||$start===$end) throw new InvalidArgumentException('audience_activity_hours');
    return ['start'=>$start,'end'=>$end];
}
function achbotRichBreakMetricsChoices(array $f): array {
    $n=$f['leaf'];
    $allowed=achbotServiceSuccessMetrics();
    if (!empty($f['subject_activity'])) unset($allowed['success_buy']);
    $choices=array_diff_key($allowed,array_fill_keys($n['metrics']??[],true))+
        array_intersect_key($allowed,array_fill_keys($n['break_metrics']??[],true));
    return array_intersect_key(achbotRichConditionMetrics(),$choices);
}
function achbotRichBreakMetricsAvailable(array $f): bool {
    $n=$f['leaf'];
    return !empty($n['break_metrics'])||
        (($n['measure']??null)==='streak'&&achbotActivityPaymentScopeMode($n['metrics']??[])==='service'&&
            (bool)achbotRichBreakMetricsChoices($f));
}
function achbotRichConditionLabel(array $n): string {
    $s=achbotRichConditionKinds()[$n['kind']];
    if (isset($n['measure'])) $s.=' — '.achbotRichConditionMeasures()[$n['measure']];
    if (isset($n['metrics'])) {
        $labels=achbotRichConditionMetrics();
        $s.=' — '.implode(' / ',array_map(static fn($m)=>$labels[$m],$n['metrics']));
    }
    if (isset($n['break_metrics'])) {
        $labels=achbotRichConditionMetrics();
        $s.=' — '.achbotMessage('payment.promotions.rich_break_metrics').': '.implode(' / ',array_map(static fn($m)=>$labels[$m],$n['break_metrics']));
    }
    if (isset($n['basis'])) $s.=' — '.achbotRichLifecycleBases()[$n['basis']];
    if (isset($n['status'])) $s.=' — '.achbotRichConditionStatuses($n['kind'],$n['basis']??null)[$n['status']];
    if (isset($n['routes'])) {
        $labels=achbotRichLifecycleRoutes($n['kind']);
        $s.=' — '.implode(' / ',array_map(static fn($route)=>$labels[$route],$n['routes']));
    }
    if (isset($n['days'])) $s.=' — '.achbotMessage('payment.promotions.preview_future_days',['days'=>$n['days']]);
    if (isset($n['operator'],$n['value'])) {
        $s.=' — '.achbotRichConditionOps()[$n['operator']].' '.achbotRichConditionValueLabel($n,$n['value']);
        if (isset($n['upper'])) $s.=' / '.achbotRichConditionValueLabel($n,$n['upper']);
    }
    if (achbotRichLifecyclePeriodAvailable($n)) {
        $p=$n['period']??null;
        $s.=' — '.($p===null?achbotMessage('phone_admin.all_history'):
            ($p['kind']==='rolling'?achbotMessage('payment.promotions.rich_rolling_label',['value'=>(string)$p['seconds']]):
                achbotRichConditionDate($p['from']).' / '.achbotRichConditionDate($p['to'])));
    }
    if (isset($n['calendar'])) $s.=' — '.achbotMessage('payment.promotions.rich_calendar').': '.achbotRichCalendarLabel($n['calendar']);
    if (isset($n['max_gap_seconds'])) $s.=' — '.achbotMessage('payment.promotions.rich_gap').': '.achbotMessage('payment.promotions.rich_seconds',['value'=>(string)$n['max_gap_seconds']]);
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
        'subscription_count','service_lifecycle','payment_lifecycle'=>['servers','categories','plans'],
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
    if ($n['kind']==='payment_lifecycle') return ['methods','networks'];
    if ($n['kind']!=='activity') return [];
    $mode=achbotActivityPaymentScopeMode($n['metrics']??[]);
    if ($mode===null&&!isset($n['payment'])) return [];
    return achbotRichPaymentScopeReceiptOnly($n)?['methods','networks']:['methods','networks','origins'];
}
function achbotRichConditionListReset(array &$f): void {$f['after']=0;$f['history']=[];}
function achbotRichConditionReady(array $n,int $now,?array $f=null): bool {
    try {
        if (isset($f['benefit_history'])) {
            if (!isset($n['metrics'],$n['measure'])) return false;
            achbotBenefitHistoryNode(achbotRichConditionResult($f),$f['benefit_history']);return true;
        }
        if ($n['kind']==='segment_ref') {
            if (empty($n['segments'])) return false;
            achbotAudienceValidate($n,$now);return true;
        }
        if (!isset($n['operator'],$n['value'])) return false;
        if ($n['kind']==='activity' && !isset($n['metrics'],$n['measure'])) return false;
        if ($n['kind']==='subscription_count' && !isset($n['status'])) return false;
        if (achbotAudienceLifecycleKind($n['kind'])&&!isset($n['basis'],$n['status'])) return false;
        if ($n['kind']==='promotion_use' && !isset($n['status'],$n['rules'])) return false;
        if ($n['kind']==='broadcast_delivery' && !isset($n['broadcasts'])) return false;
        if (!empty($f['subject_activity'])||!empty($f['subject_topup_activity'])) achbotCommercialConditionValidate(achbotRichConditionResult($f),'subject');
        else achbotAudienceValidate($n,$now);
        return true;
    } catch (InvalidArgumentException $e) {return false;}
}
function achbotRichConditionView(mysqli $db,array $f,int $now): array {
    $n=$f['leaf'];$step=$f['step'];$title=achbotRichConditionKinds()[$n['kind']];$lines=[];$rows=[];
    $add=static function(string $label,string $action)use(&$rows):void{$rows[]=[$label,$action];};
    if ($step==='home') {
        $lines[]=(!empty($f['subject_activity'])||!empty($f['subject_topup_activity']))?achbotRichSubjectActivityLabel(achbotRichConditionResult($f)):achbotRichConditionLabel($n);
        $lines[]=isset($f['benefit_history'])?achbotMessage('payment.promotions.pattern_history_help'):achbotRichConditionHelp($n['kind']);
        if (!empty($f['subject_activity'])) {
            $lines[]=achbotMessage('payment.promotions.rich_subject_history_help');
            $add(achbotMessage('payment.promotions.rich_subject_history_identity'),'rich_subject_identity');
            $add(achbotMessage('payment.promotions.rich_subject_history_admission'),'rich_subject_admission');
            if ($f['identity']==='reference'||$f['continuous'])
                $add(($f['continuous']?'✓ ':'').achbotMessage('payment.promotions.rich_since_success_consent'),'rich_subject_continuous');
            if (($n['measure']??null)==='streak'||!empty($f['reset_on_end'])) {
                $lines[]=achbotMessage('payment.promotions.rich_reset_on_end_help');
                $add((!empty($f['reset_on_end'])?'✓ ':'').achbotMessage('payment.promotions.rich_reset_on_end'),'rich_subject_reset_on_end');
            }
        }
        if (!empty($f['subject_topup_activity'])) $lines[]=achbotMessage('payment.promotions.rich_subject_topup_help');
        if ($n['kind']==='activity') {
            $add(achbotMessage('payment.promotions.rich_choose_measure'),'rich_measure');
            if (empty($f['subject_topup_activity'])) $add(achbotMessage('payment.promotions.rich_choose_metrics'),'rich_metrics');
            if (achbotActivityPaymentScopeMode($n['metrics']??[])!==null||isset($n['calendar']))
                $add(achbotMessage('payment.promotions.rich_calendar'),'rich_calendar');
            if (($n['measure']??null)==='streak'||isset($n['max_gap_seconds']))
                $add(achbotMessage('payment.promotions.rich_gap'),'rich_gap');
            if (($n['measure']??null)==='streak') $lines[]=achbotMessage('payment.promotions.rich_streak_help');
            if (achbotRichBreakMetricsAvailable($f)) $add(achbotMessage('payment.promotions.rich_break_metrics'),'rich_break_metrics');
        }
        if (achbotAudienceLifecycleKind($n['kind'])) {
            $add(achbotMessage('payment.promotions.rich_lifecycle_basis'),'rich_basis');
            $add(achbotMessage('payment.promotions.rich_lifecycle_routes'),'rich_routes');
        }
        if (in_array($n['kind'],['subscription_count','promotion_use'],true)||
            (achbotAudienceLifecycleKind($n['kind'])&&isset($n['basis'])))
            $add(achbotMessage('payment.promotions.rich_choose_status'),'rich_status');
        if (($n['status']??null)==='expiring') $add(achbotMessage('payment.promotions.rich_expiry'),'rich_expiry');
        if (!isset($f['benefit_history'])&&$n['kind']!=='segment_ref') $add(achbotMessage('payment.promotions.rich_choose_operator'),'rich_operator');
        if (!isset($f['benefit_history'])&&isset($n['operator']) && ($n['kind']!=='activity'||isset($n['measure']))) $add(achbotMessage('payment.promotions.rich_choose_value'),'rich_value');
        if (achbotRichLifecyclePeriodAvailable($n)) $add(achbotMessage('payment.promotions.rich_choose_period'),'rich_period');
        foreach (achbotRichConditionListFields($n) as $k) $add(achbotPromoGuideScopeLabel($k).' ('.count(achbotRichConditionListIds($n,$k)).')','rich_list_'.$k);
        foreach (achbotRichPaymentScopeFields($n) as $k) $add(achbotRichPaymentScopeLabel($k).' ('.count($n['payment'][$k]??[]).')','rich_payment_'.$k);
        if (achbotRichConditionReady($n,$now,$f)) $add(achbotMessage('payment.customer_groups.group_confirm'),'rich_confirm');
        else $lines[]=achbotMessage('payment.promotions.rich_incomplete');
    } elseif (in_array($step,['measure','metrics','break_metrics','basis','routes','status','operator'],true)) {
        $lines[]=match($step) {
            'measure'=>achbotMessage('payment.promotions.rich_choose_measure'),
            'metrics'=>achbotMessage('payment.promotions.rich_choose_metrics'),
            'break_metrics'=>achbotMessage('payment.promotions.rich_break_metrics_help'),
            'basis'=>achbotMessage('payment.promotions.rich_lifecycle_basis'),
            'routes'=>achbotMessage('payment.promotions.rich_lifecycle_routes_help'),
            'status'=>achbotMessage('payment.promotions.rich_choose_status'),
            'operator'=>achbotMessage('payment.promotions.rich_choose_operator')
        };
        $choices=match($step){'measure'=>achbotRichConditionMeasures(),'metrics'=>achbotRichConditionMetrics(),
            'break_metrics'=>achbotRichBreakMetricsChoices($f),
            'basis'=>achbotRichLifecycleBases(),'routes'=>achbotRichLifecycleRoutes($n['kind']),
            'status'=>achbotRichConditionStatuses($n['kind'],$n['basis']??null),'operator'=>achbotRichConditionOps()};
        if (!empty($f['subject_activity'])&&$step==='metrics')
            $choices=array_intersect_key($choices,array_diff_key(achbotServiceSuccessMetrics(),['success_buy'=>true]));
        if (!empty($f['subject_topup_activity'])&&$step==='measure') unset($choices['quantity']);
        $choices=achbotRichBenefitHistoryChoices($f,$step,$choices);
        foreach ($choices as $k=>$label) {
            $selected=in_array($step,['metrics','break_metrics','routes'],true)?in_array($k,$n[$step]??[],true):($n[$step]??null)===$k;
            $add(($selected?'✓ ':'').$label,'rich_pick_'.$k);
        }
        if (in_array($step,['metrics','break_metrics','routes'],true)) $add(achbotMessage('payment.promotions.rich_done'),'rich_done');
    } elseif ($step==='subject_identity') {
        foreach (['reference','physical'] as $identity)
            $add(($f['identity']===$identity?'✓ ':'').achbotRichSubjectIdentityLabel($identity),'rich_subject_'.$identity);
    } elseif ($step==='subject_admission') {
        $lines[]=achbotRichSubjectAdmissionLabel($f['admission']);
        $add(achbotMessage('payment.promotions.rich_any_admission'),'rich_subject_any');
        $add(achbotMessage('payment.promotions.commercial_before_end'),'rich_subject_before_end');
        $add(achbotMessage('payment.promotions.commercial_ended'),'rich_subject_ended');
    } elseif ($step==='calendar') {
        $c=$f['calendar'];
        $lines[]=achbotRichCalendarLabel($c);
        $lines[]=achbotMessage('payment.promotions.rich_calendar_help');
        $add(achbotMessage('payment.promotions.rich_calendar_tz'),'rich_calendar_tz');
        foreach (achbotRichCalendarWeekdays() as $day=>$label)
            $add((in_array($day,$c['weekdays']??[],true)?'✓ ':'').$label,'rich_calendar_day_'.$day);
        $add(achbotMessage('payment.promotions.rich_calendar_hours'),'rich_calendar_hours');
        if (isset($c['start'])) $add(achbotMessage('payment.promotions.rich_all_hours'),'rich_calendar_all_hours');
        if (isset($c['timezone'])) $add(achbotMessage('payment.promotions.rich_done'),'rich_calendar_done');
        $add(achbotMessage('payment.promotions.rich_clear_calendar'),'rich_calendar_clear');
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
            'ids'=>achbotMessage('payment.promotions.rich_ids_input'),
            'gap'=>achbotMessage('payment.promotions.rich_gap_input'),
            'calendar_tz'=>achbotMessage('payment.promotions.rich_calendar_tz_input'),
            'calendar_hours'=>achbotMessage('payment.promotions.rich_calendar_hours_input')
        };
        if ($step==='gap'&&isset($n['max_gap_seconds'])) $add(achbotMessage('payment.promotions.rich_clear_gap'),'rich_gap_clear');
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
        if ($step==='calendar') unset($f['calendar']);
        $f['step']=match($step){'search','ids'=>'list','rolling','absolute'=>'period',
            'calendar_tz','calendar_hours'=>'calendar',default=>'home'};
        return 'stay';
    }
    if ($step==='home') {
        if ($action==='rich_confirm') {
            if (isset($f['benefit_history'])) achbotBenefitHistoryNode(achbotRichConditionResult($f),$f['benefit_history']);
            elseif (!empty($f['subject_activity'])||!empty($f['subject_topup_activity'])) achbotCommercialConditionValidate(achbotRichConditionResult($f),'subject');
            else achbotAudienceValidate($n,$now);
            return 'commit';
        }
        if (!empty($f['subject_activity'])) {
            if (in_array($action,['rich_subject_identity','rich_subject_admission'],true)) {$f['step']=substr($action,5);return 'stay';}
            if ($action==='rich_subject_continuous'&&($f['identity']==='reference'||$f['continuous'])) {
                $f['continuous']=!$f['continuous'];return 'stay';
            }
            if ($action==='rich_subject_reset_on_end'&&(($n['measure']??null)==='streak'||!empty($f['reset_on_end']))) {
                $f['reset_on_end']=empty($f['reset_on_end']);return 'stay';
            }
        }
        if ($n['kind']==='activity'&&$action==='rich_calendar'&&
            (achbotActivityPaymentScopeMode($n['metrics']??[])!==null||isset($n['calendar']))) {
            $f['calendar']=$n['calendar']??[];$f['step']='calendar';return 'stay';
        }
        if (preg_match('/^rich_payment_(methods|networks|origins)$/D',$action,$m)&&in_array($m[1],achbotRichPaymentScopeFields($n),true)) {
            $f['step']='payment_scope';$f['payment_field']=$m[1];return 'stay';
        }
        if (preg_match('/^rich_list_(servers|categories|plans|rules|broadcasts|segments)$/D',$action,$m)&&in_array($m[1],achbotRichConditionListFields($n),true)) {
            $f['step']='list';$f['list']=$m[1];$f['query']='';$f['selected']=false;achbotRichConditionListReset($f);return 'stay';
        }
        $next=substr($action,5);
        $allowed=$n['kind']==='segment_ref'||isset($f['benefit_history'])?[]:['operator'];
        if (!isset($f['benefit_history'])&&isset($n['operator'])&&($n['kind']!=='activity'||isset($n['measure']))) $allowed[]='value';
        if ($n['kind']==='activity') {
            $allowed[]='measure';
            if (empty($f['subject_topup_activity'])) $allowed[]='metrics';
            if (achbotRichBreakMetricsAvailable($f)) $allowed[]='break_metrics';
            if (($n['measure']??null)==='streak'||isset($n['max_gap_seconds'])) $allowed[]='gap';
        }
        if (achbotAudienceLifecycleKind($n['kind'])) {
            $allowed[]='basis';$allowed[]='routes';
        }
        if (in_array($n['kind'],['subscription_count','promotion_use'],true)||
            (achbotAudienceLifecycleKind($n['kind'])&&isset($n['basis']))) $allowed[]='status';
        if (($n['status']??null)==='expiring') $allowed[]='expiry';
        if (achbotRichLifecyclePeriodAvailable($n)) $allowed[]='period';
        if (str_starts_with($action,'rich_')&&in_array($next,$allowed,true)) {$f['step']=$next;return 'stay';}
    } elseif (in_array($step,['measure','metrics','break_metrics','basis','routes','status','operator'],true)) {
        if (in_array($step,['metrics','break_metrics','routes'],true)&&$action==='rich_done') {$f['step']='home';return 'stay';}
        $choices=match($step){'measure'=>achbotRichConditionMeasures(),'metrics'=>achbotRichConditionMetrics(),
            'break_metrics'=>achbotRichBreakMetricsChoices($f),
            'basis'=>achbotRichLifecycleBases(),'routes'=>achbotRichLifecycleRoutes($n['kind']),
            'status'=>achbotRichConditionStatuses($n['kind'],$n['basis']??null),'operator'=>achbotRichConditionOps()};
        if (!empty($f['subject_activity'])&&$step==='metrics')
            $choices=array_intersect_key($choices,array_diff_key(achbotServiceSuccessMetrics(),['success_buy'=>true]));
        if (!empty($f['subject_topup_activity'])&&$step==='measure') unset($choices['quantity']);
        $choices=achbotRichBenefitHistoryChoices($f,$step,$choices);
        $k=substr($action,10);
        if (str_starts_with($action,'rich_pick_')&&isset($choices[$k])) {
            if (in_array($step,['metrics','break_metrics','routes'],true)) {
                $ids=$n[$step]??[];$n[$step]=in_array($k,$ids,true)?array_values(array_diff($ids,[$k])):[...$ids,$k];
                if (!$n[$step]) unset($n[$step]);
                // Retain scope choices for explicit correction, not silent broadening.
            } else {
                if ($step==='measure'&&($n['measure']??null)!==$k) unset($n['value'],$n['upper']);
                if ($step==='operator'&&($n['operator']??null)!==$k) unset($n['value'],$n['upper']);
                if ($step==='status'&&$k!=='expiring') unset($n['days']);
                // Changing the observation basis explicitly invalidates the
                // former status and any historical time filter.
                if ($step==='basis'&&($n['basis']??null)!==$k) unset($n['status'],$n['period'],$n['value'],$n['upper']);
                $n[$step]=$k;$f['step']='home';
            }
            return 'stay';
        }
    } elseif ($step==='subject_identity'&&!empty($f['subject_activity'])&&in_array($action,['rich_subject_reference','rich_subject_physical'],true)) {
        $f['identity']=substr($action,13);$f['step']='home';return 'stay';
    } elseif ($step==='subject_admission'&&!empty($f['subject_activity'])&&in_array($action,['rich_subject_any','rich_subject_before_end','rich_subject_ended'],true)) {
        $f['admission']=$action==='rich_subject_any'?null:['kind'=>'subject_'.substr($action,13),'value'=>true];
        $f['step']='home';return 'stay';
    } elseif ($step==='calendar') {
        $c=&$f['calendar'];
        if ($action==='rich_calendar_done') {
            achbotAudienceCalendarValidate($c);
            if (isset($c['weekdays'])||isset($c['start'])) $n['calendar']=$c;
            else unset($n['calendar']);
            unset($f['calendar']);$f['step']='home';return 'stay';
        }
        if ($action==='rich_calendar_clear') {unset($n['calendar'],$f['calendar']);$f['step']='home';return 'stay';}
        if ($action==='rich_calendar_all_hours') {unset($c['start'],$c['end']);return 'stay';}
        if (in_array($action,['rich_calendar_tz','rich_calendar_hours'],true)) {$f['step']=substr($action,5);return 'stay';}
        if (preg_match('/^rich_calendar_day_([1-7])$/D',$action,$m)) {
            $day=(int)$m[1];$days=$c['weekdays']??[];
            $days=in_array($day,$days,true)?array_values(array_diff($days,[$day])):[...$days,$day];
            if ($days) {sort($days);$c['weekdays']=$days;} else unset($c['weekdays']);
            return 'stay';
        }
    } elseif ($step==='gap'&&$action==='rich_gap_clear') {
        unset($n['max_gap_seconds']);$f['step']='home';return 'stay';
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
    if ($step==='calendar_tz'||$step==='calendar_hours') {
        if ($step==='calendar_tz') {achbotAudienceCalendarZone($v);$f['calendar']['timezone']=$v;}
        else $f['calendar']=array_replace($f['calendar'],achbotRichCalendarTimeInput($v));
        $f['step']='calendar';return;
    }
    if ($step==='gap') {
        $n['max_gap_seconds']=achbotAudienceInt(achbotRichConditionDuration($v,1),1,intdiv(PHP_INT_MAX,1000000));
        $f['step']='home';return;
    }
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
