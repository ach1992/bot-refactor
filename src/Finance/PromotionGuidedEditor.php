<?php
declare(strict_types=1);
require_once __DIR__.'/../Presentation/Text.php';
require_once __DIR__.'/../Presentation/ConditionTree.php';
require_once __DIR__.'/../Presentation/AdminRich.php';
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionEditor.php';
require_once __DIR__.'/AudienceConditionEditor.php';

/** Telegram navigation is ephemeral, the actual edited policy is still the
 * durable business draft. Use the same parser/typed evaluator and CAS for
 * every field, including optional advanced input. */
function achbotPromoGuideSections(array $d): array {
    if ($d['mode']==='coupon') {
        $sections=[];
        if ($d['id']===null) $sections['code']=[achbotMessage('payment.coupons.code_change'),['code']];
        return $sections+[
            'name'=>[achbotMessage('payment.coupons.name_change'),['title']],
            'copy'=>[achbotMessage('payment.campaigns.copy'),['publictitle','publicdescription']],
            'benefits'=>[achbotMessage('payment.coupons.benefits'),isset($d['config']['benefit_pattern'])?['pattern']:['money','volume','days','pattern']],
            'eligibility'=>[achbotMessage('payment.campaigns.eligibility'),['segments']],
            'subject'=>[achbotMessage('payment.promotions.commercial_subject'),['subject']],
            'transaction'=>[achbotMessage('payment.promotions.commercial_transaction'),['transaction']],
            'scope'=>[achbotMessage('payment.campaigns.scope'),['routes','servers','categories','plans','campaignlink']],
            'schedule'=>[achbotMessage('payment.coupons.schedule'),['start','end']],
            'limits'=>[achbotMessage('payment.coupons.limits'),['remaining','limit','subjectlimit','min','cap','stack']]
        ];
    }
    if (in_array($d['mode'],['campaign','reward'],true)) {
        $reward=$d['mode']==='reward';
        return [
            'name'=>[achbotMessage('payment.campaigns.name'),['title']],
            'copy'=>[achbotMessage('payment.campaigns.copy'),['publictitle','publicdescription']],
            'benefits'=>[achbotMessage($reward?'payment.promotions.reward_amount':'payment.campaigns.benefits'),
                [...(isset($d['config']['benefit_pattern'])?['pattern']:($reward?['money','pattern']:['money','volume','days','pattern'])),...($reward?['rewarddelivery']:[])]],
            'eligibility'=>[achbotMessage('payment.campaigns.eligibility'),['segments']],
            'subject'=>[achbotMessage('payment.promotions.commercial_subject'),['subject']],
            'transaction'=>[achbotMessage('payment.promotions.commercial_transaction'),['transaction']],
            'scope'=>[achbotMessage('payment.campaigns.scope'),['routes','servers','categories','plans',...($reward?['campaignlink']:[])]],
            'schedule'=>[achbotMessage('payment.campaigns.schedule'),['start','end']],
            'limits'=>[achbotMessage('payment.campaigns.limits'),['remaining','limit','subjectlimit','min','cap','priority','stack']]
        ];
    }
    if (in_array($d['mode'],['gift','topup'],true)) {
        $gift=$d['mode']==='gift';
        $sections=[];
        if ($gift && $d['id']===null) $sections['code']=[achbotMessage('payment.promotions.guide_gift_code'),['code']];
        return $sections+[
            'name'=>[achbotMessage('payment.campaigns.name'),['title']],
            'benefits'=>[achbotMessage($gift?'payment.promotions.wallet_benefits':'payment.promotions.wallet_topup_benefits'),$gift?['money']:(isset($d['config']['benefit_pattern'])?['pattern','min','cap']:['money','min','cap','pattern'])],
            'eligibility'=>[achbotMessage('payment.campaigns.eligibility'),['segments']]
        ]+($gift?[]:['transaction'=>[achbotMessage('payment.promotions.commercial_transaction'),['transaction']]])+[
            'scope'=>[achbotMessage('payment.campaigns.scope'),['campaignlink']],
            'schedule'=>[achbotMessage('payment.promotions.guide_schedule'),['start','end']],
            'limits'=>[achbotMessage($gift?'payment.promotions.wallet_limits':'payment.promotions.wallet_topup_limits'),$gift?['remaining','limit']:['remaining','limit','priority']]
        ];
    }
    $available=achbotPromotionEditorFields($d['mode'],in_array($d['mode'],['coupon','gift'],true) && $d['id']===null);
    $sections=[
        'identity'=>[achbotMessage('payment.promotions.guide_identity'),['title','code','publictitle','publicdescription']],
        'benefit'=>[achbotMessage(in_array($d['mode'],['gift','topup'],true)?'payment.promotions.wallet_benefits':'payment.promotions.guide_benefits'),['money','volume','days','min','cap']],
        'scope'=>[achbotMessage('payment.promotions.guide_scope'),['routes','servers','categories','plans','segments','audience','definition']],
        'schedule'=>[achbotMessage('payment.promotions.guide_schedule'),['start','end']],
        'limits'=>[achbotMessage(match($d['mode']){'gift'=>'payment.promotions.wallet_limits','topup'=>'payment.promotions.wallet_topup_limits',default=>'payment.promotions.guide_limits'}),['remaining','limit','priority','stack']]
    ];
    foreach ($sections as $key=>&$section) {
        $section[1]=array_values(array_intersect($section[1],array_keys($available)));
        if (!$section[1]) unset($sections[$key]);
    }
    unset($section);
    return $sections;
}
function achbotPromoGuideRoutes(bool $campaign=false): array {
    return ['standard'=>achbotMessage($campaign?'payment.campaigns.route_standard':'payment.promotions.guide_standard'),'custom'=>achbotMessage('payment.promotions.guide_custom'),
        'renew'=>achbotMessage($campaign?'payment.campaigns.route_renew':'payment.promotions.guide_renew'),'volume'=>achbotMessage('payment.promotions.guide_volume_route'),
        'day'=>achbotMessage('payment.promotions.guide_day_route'),'auto_renew'=>achbotMessage($campaign?'payment.campaigns.route_auto_renew':'payment.promotions.guide_auto_renew')];
}
function achbotPromoGuideListSpec(string $field): array {
    return match($field) {
        'servers'=>['server_info','id','title','active=1'],
        'categories'=>['server_categories','id','title','active=1'],
        'plans'=>['server_plans','id','title','active=1'],
        'segments'=>['customer_segments','id','title','archived_at IS NULL'],
        'campaignlink'=>['discounts','id',"COALESCE(NULLIF(title,''),hash_id)","rule_mode='campaign'"],
        'rules'=>['discounts','id',"CONCAT(COALESCE(NULLIF(title,''),hash_id),' #',id)",'1=1'],
        'broadcasts'=>['send_list','id',"CONCAT(COALESCE(title,''),' #',id)",'state IN (1,2,3,4) AND NOT (state=4 AND draft_revision IS NOT NULL AND audience_frozen_at IS NULL)'],
        'users'=>['users','userid',"CAST(userid AS CHAR)",'userid>0'],
        default=>throw new InvalidArgumentException('promotion_scope')
    };
}
function achbotPromoGuideScopeIds(array $d,string $field): ?array {
    if ($field==='campaignlink') return isset($d['config']['campaign_id'])?[$d['config']['campaign_id']]:null;
    return $field==='segments'?($d['config']['segments']??null):($d['config']['scope'][$field]??null);
}
function achbotPromoGuideScopeSet(array &$d,string $field,?array $ids): void {
    if ($ids!==null && $ids) $ids=achbotAudienceIds($ids);
    if ($field==='campaignlink') {
        if ($ids!==null&&count($ids)>1) throw new InvalidArgumentException('promotion_campaign_link');
        if (!$ids) unset($d['config']['campaign_id']);else $d['config']['campaign_id']=$ids[0];
    } elseif ($field==='segments') {
        if ($ids===null) unset($d['config']['segments']);else $d['config']['segments']=$ids;
    } else {
        if ($ids===null) unset($d['config']['scope'][$field]);else $d['config']['scope'][$field]=$ids;
        if (empty($d['config']['scope'])) unset($d['config']['scope']);
    }
}
/** Shared typed search specification: preserve numeric exact matching
 * (including retained missing selected IDs), literal text and RTL input. */
function achbotPromoGuideSearchSpec(string $field,string $query): array {
    [$table,$id,$name,$where]=achbotPromoGuideListSpec($field);
    $users=$field==='users';
    $search=$users?"CONCAT(COALESCE(name,''),' | ',COALESCE(username,''),' | ',userid)":$name;
    $digits=$users?\AchBot\Presentation\Text\copiedNumericRuns(achbotPromoGuideDigits($query)):$query;
    $numeric=$users && $query!=='' && preg_match('/^[0-9]+$/D',$digits);
    $pattern='%'.strtr($query,['!'=>'!!','%'=>'!%','_'=>'!_']).'%';
    return [$table,$id,$name,$where,$users,$search,$digits,$numeric,$pattern];
}

/** Selected identities remain the search domain. Only the new group view
 * requests the total matched count; older shared consumers keep early page
 * return and existing semantics. Text matches are counted independently of
 * the page cursor; exact numeric matches include retained absent IDs. */
function achbotPromoGuideSelectedPage(mysqli $db,string $field,int $after,string $query,array $only,bool $measure=false): array {
    [$table,$id,$name,$where,$users,$search,$digits,$numeric,$pattern]=achbotPromoGuideSearchSpec($field,$query);
    $text=$query!==''&&!$numeric;
    $ids=$only;
    if ($numeric) $ids=array_values(array_filter($ids,static fn($v)=>(string)$v===ltrim($digits,'0')));
    $count=$measure?($text?0:count($ids)):null;
    if (!$measure||!$text) $ids=array_values(array_filter($ids,static fn($v)=>$v>$after));
    sort($ids,SORT_NUMERIC);
    if (!$text) $ids=array_slice($ids,0,21);
    $out=[];
    foreach (array_chunk($ids,100) as $chunk) {
        $params=$chunk;$types=str_repeat('i',count($chunk));$queryFilter='';
        if ($text) {$queryFilter=" AND $search LIKE ? ESCAPE '!'";$params[]=$pattern;$types.='s';}
        $q=achbotProviderStatement($db,"SELECT $id AS id,$name AS label,($where) AS available FROM $table WHERE $id IN (".
            implode(',',array_fill(0,count($chunk),'?')).')'.$queryFilter,$types,$params);
        $found=[];
        try {foreach ($q->get_result()->fetch_all(MYSQLI_ASSOC) as $r) $found[(int)$r['id']]=$r;}
        finally {$q->close();}
        foreach ($chunk as $v) {
            if ($text && !isset($found[$v])) continue;
            if ($measure&&$text) ++$count;
            if ($v<=$after || count($out)>=21) continue;
            $available=isset($found[$v])?(int)$found[$v]['available']===1:null;
            $label=$users?(string)$v:achbotAudienceProjectionReferenceLine($v,$found[$v]['label']??null,$available,true);
            if ($users && $available!==true) $label.=' — '.achbotMessage('payment.promotions.customer_unavailable');
            $out[]=['id'=>$v,'label'=>$label];
            if (count($out)===21&&(!$measure||!$text)) return ['items'=>$out,'count'=>$count];
        }
    }
    return ['items'=>$out,'count'=>$count];
}
/** Return ID-only customer labels; the search predicate may still match
 * a name or handle. Selected-list queries retain missing identities and
 * fetch only enough matches for one display page by default. */
function achbotPromoGuideList(mysqli $db,string $field,int $after,string $query,?array $only,bool $historical=false): array {
    if ($only!==null && !$historical) return achbotPromoGuideSelectedPage($db,$field,$after,$query,$only)['items'];
    [$table,$id,$name,$where,$users,$search,$digits,$numeric,$pattern]=achbotPromoGuideSearchSpec($field,$query);
    if ($historical && !$users) $where='1=1';
    $types='i';$args=[$after];$where.=" AND $id>?";
    if ($query!=='') {
        if ($numeric) {
            $number=filter_var(ltrim($digits,'0'),FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]);
            if ($number===false) return [];
            $where.=" AND $id=?";$types.='i';$args[]=$number;
        }
        else {$where.=" AND $search LIKE ? ESCAPE '!'";$types.='s';$args[]=$pattern;}
    }
    if ($only!==null) {
        if (!$only) return [];
        $where.=" AND $id IN (".implode(',',array_fill(0,count($only),'?')).')';
        $types.=str_repeat('i',count($only));array_push($args,...$only);
    }
    $q=achbotProviderStatement($db,"SELECT ".($users?'DISTINCT ':'')."$id AS id,$name AS label FROM $table WHERE $where ORDER BY $id LIMIT 21",$types,$args);
    $r=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    // All and selected views use the same identity-bearing reference.
    // A title alone is ambiguous when plans/categories/groups share a name.
    // Customer choices remain numeric-only.
    if (!$users) foreach ($r as &$item)
        $item['label']=achbotAudienceProjectionReferenceLine((int)$item['id'],$item['label'],null,true);
    unset($item);
    return $r;
}
function achbotPromoGuideScopeName(mysqli $db,string $field,?array $ids): string {
    if ($ids===null) return achbotMessage('payment.promotions.all');
    if (!$ids) return achbotMessage('payment.promotions.guide_no_selection');
    if ($field==='users') return count($ids)===1?(string)$ids[0]:achbotMessage('payment.promotions.guide_selected_count',['count'=>count($ids)]);
    $r=achbotPromoGuideList($db,$field,0,'',array_slice($ids,0,4));
    return achbotMessage('payment.promotions.guide_selected_count',['count'=>count($ids)]).($r?': '.implode(achbotMessage('payment.promotions.guide_separator'),array_column($r,'label')):'');
}
/** Read-only projection of the retained required predicates. Named groups
 * are deliberately omitted: selecting no group does not remove these. */
function achbotPromoGuideWalletRequired(mysqli $db,array $d): ?array {
    $policy=achbotPromotionAudienceDefinition($db,$d,array_diff_key($d['config'],['segments'=>true]),time(),false,true);
    return $policy['required']??null;
}
function achbotPromoGuideValue(mysqli $db,array $d,string $f): string {
    if ($f==='campaignlink') {
        $id=$d['config']['campaign_id']??null;
        if ($id===null) return achbotMessage('payment.promotions.campaign_link_none');
        $row=achbotProviderRow($db,"SELECT title FROM discounts WHERE id=? AND rule_mode='campaign'",'i',[$id]);
        return achbotAudienceProjectionReferenceLine($id,$row['title']??null,$row!==null,true);
    }
    if ($f==='segments' && in_array($d['mode'],['gift','topup'],true) && achbotPromoGuideScopeIds($d,$f)===null)
        return achbotMessage('payment.promotions.wallet_no_group_condition');
    if (in_array($f,['servers','categories','plans','segments'],true)) return achbotPromoGuideScopeName($db,$f,achbotPromoGuideScopeIds($d,$f));
    if ($f==='routes') {
        $labels=achbotPromoGuideRoutes();return implode(achbotMessage('payment.promotions.guide_separator'),array_map(fn($r)=>$labels[$r]??$r,$d['config']['routes']))?:achbotMessage('payment.promotions.guide_no_selection');
    }
    if ($f==='stack') return achbotMessage($d['config']['stack']?'payment.promotions.guide_on':'payment.promotions.guide_off');
    if ($f==='title' && trim($d['title'])==='') return achbotMessage('payment.promotions.draft_untitled');
    if (in_array($f,['definition','audience'],true)) return achbotPromoGuideNodeLabel($f==='definition'?$d['definition']:($d['config']['audience']??['kind'=>'everyone']));
    if (achbotPromoGuideConditionDomain($f)!==null) return achbotPromoGuideNodeLabel($d['config'][$f.'_conditions']??['kind'=>'everyone']);
    return achbotPromotionEditorValue($d,$f);
}
function achbotPromoGuideCallback(array $e,string $tail): string {return ($e['callback_prefix']??'promoG_').$e['token'].'_'.$tail;}
function achbotPromoGuideRow(array $e,string $label,string $tail): array {return [achbotPromotionButton($label,achbotPromoGuideCallback($e,$tail))];}
function achbotPromoGuideNav(array $e): array {
    return [achbotPromoGuideRow($e,achbotMessage('payment.promotions.guide_overview'),'home')];
}
function achbotPromoGuideRoot(array $d,string $field,array $n): array {
    if (!empty($n['stages'])) return achbotConditionTreeStagedRoot($n);
    return $field==='definition'?$d['definition']:($d['config'][achbotPromoGuideConditionDomain($field)!==null?$field.'_conditions':'audience']??['kind'=>'everyone']);
}
function achbotPromoGuideNode(array $node,array $path): array {
    return achbotConditionTreeNode($node,$path);
}
function achbotPromoGuideReplace(array &$node,array $path,array $new): void {
    achbotConditionTreeReplace($node,$path,$new);
}
function achbotPromoGuideStoreRoot(array &$d,string $field,array $root,array &$n): void {
    if (!empty($n['stages'])) {$tree=&achbotConditionTreeStagedRoot($n);$tree=$root;return;}
    if ($field==='definition') $d['definition']=$root;
    else {
        $key=achbotPromoGuideConditionDomain($field)!==null?$field.'_conditions':'audience';
        if ($root===['kind'=>'everyone']) unset($d['config'][$key]);else $d['config'][$key]=$root;
    }
}
function achbotPromoGuideConditionDomain(?string $field,?array $draft=null): ?string {
    if ($field==='transaction' && ($draft['mode']??null)==='topup') return 'topup';
    return in_array($field,['subject','transaction'],true)?$field:null;
}
function achbotPromoGuideCommercialType(string $kind): ?string {
    foreach (['subject','transaction','topup'] as $domain) {
        $type=achbotCommercialConditionKinds($domain)[$kind]??null;
        if ($type!==null) return $type;
    }
    return null;
}
function achbotPromoGuideValidateNode(array $node,string $field,int $now,array $draft): void {
    $domain=achbotPromoGuideConditionDomain($field,$draft);
    if ($domain!==null) achbotCommercialConditionValidate($node,$domain);
    else achbotAudienceValidate($node,$now);
}
function achbotPromoGuideCommercialLabels(): array {
    return [
        'subject_ended'=>achbotMessage('payment.promotions.commercial_ended'),
        'subject_before_end'=>achbotMessage('payment.promotions.commercial_before_end'),
        'subject_time_unlimited'=>achbotMessage('payment.promotions.commercial_time_unlimited'),
        'subject_volume_unlimited'=>achbotMessage('payment.promotions.commercial_volume_unlimited'),
        'subject_remaining_time'=>achbotMessage('payment.promotions.commercial_remaining_time'),
        'subject_remaining_volume'=>achbotMessage('payment.promotions.commercial_remaining_volume'),
        'subject_time_percent'=>achbotMessage('payment.promotions.commercial_time_percent'),
        'subject_volume_percent'=>achbotMessage('payment.promotions.commercial_volume_percent'),
        'subject_auto_renew'=>achbotMessage('payment.promotions.commercial_auto_renew'),
        'subject_continuous'=>achbotMessage('payment.promotions.commercial_continuous'),
        'subject_consent_anchor'=>achbotMessage('payment.promotions.commercial_anchor'),
        'subject_activity'=>achbotMessage('payment.promotions.rich_subject_activity'),
        'subject_topup_activity'=>achbotMessage('payment.promotions.rich_subject_topup_activity'),
        'transaction_quantity'=>achbotMessage('payment.promotions.commercial_quantity'),
        'transaction_price'=>achbotMessage('payment.promotions.commercial_price'),
        'transaction_time'=>achbotMessage('payment.promotions.commercial_time'),
        'transaction_volume'=>achbotMessage('payment.promotions.commercial_volume'),
        'transaction_method'=>achbotMessage('payment.promotions.rich_payment_methods'),
        'transaction_network'=>achbotMessage('payment.promotions.rich_payment_networks')
    ];
}
function achbotPromoGuideCommercialValue(string $type,mixed $value): string {
    if (in_array($type,['methods','networks'],true)) {
        $options=achbotPaymentScopeOptions($type,false);
        return implode(' / ',array_map(static fn($id)=>$options[$id]??$id,$value));
    }
    return match($type) {
        'bool'=>achbotMessage($value?'payment.promotions.yes':'payment.promotions.no'),
        'seconds'=>achbotUnitLabel(achbotUnitEncode($value,'days'),'days',false,true),
        'bytes'=>achbotUnitLabel(achbotUnitEncode($value,'volume'),'volume',false,true),
        'percent'=>$value.'%',
        'instant'=>(new DateTimeImmutable('@'.$value))->setTimezone(new DateTimeZone('Asia/Tehran'))->format('Y-m-d H:i'),
        default=>(string)$value
    };
}
function achbotPromoGuideCommercialInput(string $metric,string $v,int $now): int {
    return match(achbotPromoGuideCommercialType($metric)) {
        'seconds'=>achbotRichConditionDuration($v),
        'bytes'=>preg_match('/^([0-9]+)[ ]*[bB]$/D',$v,$m)?achbotPromotionInputInt($m[1]):
            ($v==='0'?0:achbotPlanUnitInput($v,'volume')),
        'percent'=>achbotPromotionInputInt($v,0,100),
        'instant'=>achbotPromotionInputTime($v,$now),
        default=>achbotPromotionInputInt($v,0)
    };
}
function achbotPromoGuideMetrics(?string $domain=null): array {
    if ($domain!==null) return ['everyone'=>achbotMessage('payment.promotions.guide_everyone')]+
        array_intersect_key(achbotPromoGuideCommercialLabels(),achbotCommercialConditionKinds($domain));
    return ['everyone'=>achbotMessage('payment.promotions.guide_everyone'),'agents'=>achbotMessage('payment.promotions.guide_agents'),
        'nonagents'=>achbotMessage('payment.promotions.guide_nonagents'),'users'=>achbotMessage('payment.promotions.guide_users'),
        'age'=>achbotMessage('payment.promotions.guide_age'),'wallet'=>achbotMessage('payment.promotions.guide_wallet'),
        'buy'=>achbotMessage('payment.promotions.guide_buy'),'renew'=>achbotMessage('payment.promotions.guide_history_renew'),
        'volume'=>achbotMessage('payment.promotions.preview_volume_count'),'time'=>achbotMessage('payment.promotions.preview_time_count'),
        'topup'=>achbotMessage('payment.promotions.guide_topup'),'net'=>achbotMessage('payment.promotions.guide_net'),
        'trial'=>achbotMessage('payment.promotions.guide_trial'),'abandoned'=>achbotMessage('payment.promotions.guide_abandoned'),
        'referred'=>achbotMessage('payment.promotions.guide_referred'),'subscription'=>achbotMessage('payment.promotions.guide_subscription')]+achbotRichConditionKinds();
}
function achbotPromoGuideOps(): array {
    return ['at_least'=>achbotMessage('payment.promotions.guide_at_least'),'at_most'=>achbotMessage('payment.promotions.guide_at_most'),'exactly'=>achbotMessage('payment.promotions.guide_exactly')];
}
function achbotPromoGuideStatuses(): array {
    return ['stored'=>achbotMessage('payment.promotions.guide_stored'),'no_stored'=>achbotMessage('payment.promotions.guide_no_stored'),
        'valid'=>achbotMessage('payment.promotions.guide_valid'),'no_valid'=>achbotMessage('payment.promotions.guide_no_valid'),
        'expired'=>achbotMessage('payment.promotions.guide_expired'),'expired_without_valid'=>achbotMessage('payment.promotions.guide_expired_only'),
        'expiring'=>achbotMessage('payment.promotions.guide_expiring')];
}
function achbotPromoGuideNodeLabel(array $n,bool $exact=false): string {
    if (isset($n['negated'])) {
        $positive=$n;unset($positive['negated']);
        return achbotConditionTreeNegationSummary(achbotPromoGuideNodeLabel($positive,$exact),$n);
    }
    $m=achbotPromoGuideMetrics();$o=achbotPromoGuideOps();
    $kind=$n['kind'];
    if (in_array($kind,['subject_activity','subject_topup_activity'],true)) return achbotRichSubjectActivityLabel($n);
    if (($type=achbotPromoGuideCommercialType($kind))!==null) {
        $label=achbotPromoGuideCommercialLabels()[$kind];
        $value=achbotPromoGuideCommercialValue($type,$n['value']);
        if (isset($n['operator'])) {
            $op=achbotRichConditionOps()[$n['operator']];
            return $label.' — '.$op.' '.$value.(isset($n['upper'])?' – '.achbotPromoGuideCommercialValue($type,$n['upper']):'');
        }
        return $label.': '.$value;
    }
    if ($kind==='segment_frozen') return achbotPromoGuideNodeLabel($n['root'],$exact);
    if (achbotAudienceRichConditionKind($kind)) return achbotRichConditionLabel($n);
    if (in_array($kind,['all','any'],true)) return achbotMessage($kind==='all'?'payment.promotions.guide_all_conditions':'payment.promotions.guide_any_condition').' ('.count($n['conditions']).')';
    $k=match($kind){'agent'=>$n['value']?'agents':'nonagents','registered'=>'age','history'=>$n['metric'],'net_spend'=>'net','trial_received'=>'trial','abandoned_buy'=>'abandoned',default=>$kind};
    $s=$m[$k]??$kind;
    if ($kind==='history') {
        $s=match($k) {
            'volume'=>achbotMessage('payment.promotions.preview_volume_count'),
            'time'=>achbotMessage('payment.promotions.preview_time_count'),
            default=>$s
        };
    }
    if (isset($n['operator'])) $s.=' '.$o[$n['operator']].' '.($n['amount']??$n['count']??$n['days']);
    if ($kind==='subscription') $s.=' — '.achbotPromoGuideStatuses()[$n['status']];
    if (isset($n['days']) && $kind!=='registered' &&
        !($n['days']===0 && in_array($kind,['history','net_spend','abandoned_buy'],true))) $s.=' — '.achbotMessageHtml($kind==='subscription'?'payment.promotions.preview_future_days':'payment.promotions.guide_window_days',['days'=>$n['days']]);
    if ($kind==='users') $s.=' ('.count($n['ids']).')';
    if ($kind==='referred') $s.=' — '.(isset($n['referrer'])?achbotMessage('payment.promotions.specific_referrer',['id'=>\AchBot\Presentation\Text\isolateLtr((string)$n['referrer'])]):achbotMessage('payment.promotions.any_referrer'));
    if ($kind==='subscription' && !$exact) foreach ($n['scope']??[] as $field=>$ids)
        $s.=' — '.achbotPromoGuideScopeLabel($field).': '.count($ids);
    return strip_tags($s);
}
/** Exact reusable typed audience projection. All IDs are emitted, including
 * absent/inactive targets; names are literal text, never markup. The page
 * budget is a transport budget, not a configured policy limit. */
function achbotAudienceProjectionReferenceLine(int $id,?string $title,?bool $available=null,bool $exact=false): string {
    $label=$title??($exact?achbotMessage('payment.promotions.preview_missing_reference'):achbotMessage('payment.promotions.missing_target'));
    if ($title!==null && $available===false) $label.=' — '.achbotMessage('payment.promotions.preview_unavailable_reference');
    return \AchBot\Presentation\Text\namedReference($id,$label);
}
function achbotAudienceProjectionIds(mysqli $db,string $field,array $ids,bool $exact=false): array {
    if ($field==='users') return array_map('strval',$ids);
    [$table,$id,$name,$predicate]=achbotPromoGuideListSpec($field);
    $lines=[];
    foreach (array_chunk($ids,100) as $chunk) {
        $q=achbotProviderStatement($db,"SELECT $id AS id,$name AS label".($exact?",($predicate) AS available":"")." FROM $table WHERE $id IN (".implode(',',array_fill(0,count($chunk),'?')).')',
            str_repeat('i',count($chunk)),$chunk);
        $found=[];foreach ($q->get_result()->fetch_all(MYSQLI_ASSOC) as $row) $found[(int)$row['id']]=$row;$q->close();
        foreach ($chunk as $value) $lines[]=achbotAudienceProjectionReferenceLine($value,$found[$value]['label']??null,
            $exact && isset($found[$value])?(int)$found[$value]['available']===1:null,$exact);
    }
    return $lines;
}
/** Compact presentation does not change identity order or membership. */
function achbotPaymentSelectedUserSummary(array $ids,bool $count=true): string {
    $ids=array_values(array_unique($ids,SORT_REGULAR));
    $text=$count?\AchBot\Presentation\AdminRich\label('selected_count').': '.count($ids):'';
    if ($ids) $text.=($count?"\n":'').\AchBot\Presentation\AdminRich\label('last_ids').":\n".implode("\n",array_slice($ids,-10));
    return $text;
}
function achbotPromoGuideScopeLabel(string $field): string {
    return match($field){'servers'=>achbotMessage('payment.promotions.servers'),'plans'=>achbotMessage('payment.promotions.plans'),
        'categories'=>achbotMessage('payment.promotions.categories'),'rules'=>achbotMessage('payment.promotions.rich_promotions'),'broadcasts'=>achbotMessage('payment.promotions.rich_broadcasts'),default=>achbotMessage('payment.promotions.segments')};
}
function achbotPromoGuideGroupMeaning(string $kind): string {
    return $kind==='all'?achbotMessage('payment.promotions.group_all_help'):achbotMessage('payment.promotions.group_any_help');
}
function achbotAudienceProjectionLines(mysqli $db,array $node,string $prefix='',bool $operators=false,bool $compactUsers=false,?array &$details=null,?callable $labeler=null): array {
    if ($node['kind']==='segment_frozen') $node=$node['root'];
    $kind=$node['kind'];
    $indent=\AchBot\Presentation\AdminRich\conditionIndent($prefix);
    $lead=\AchBot\Presentation\AdminRich\conditionPrefix($prefix);
    $label=$lead.($labeler!==null?$labeler($node,$prefix):($kind==='users'?achbotConditionTreeNegationSummary(achbotMessage('payment.promotions.guide_users'),$node):achbotPromoGuideNodeLabel($node,true)));
    if ($labeler===null && in_array($kind,['all','any'],true)) $label.=' — '.achbotPromoGuideGroupMeaning($kind);
    if ($labeler===null && in_array($kind,['history','net_spend','abandoned_buy'],true) && empty($node['days'])) $label.=' — '.achbotMessage('phone_admin.all_history');
    if ($kind==='subscription') $label.=' — '.achbotMessage('phone_admin.local_subscription');
    $lines=[$label];
    if (in_array($kind,['all','any'],true) && !$node['conditions']) $lines[]=achbotMessage('payment.promotions.group_empty_help');
    foreach (achbotConditionTreeChildren($node,$prefix) as $coordinate=>$child)
        array_push($lines,...achbotAudienceProjectionLines($db,$child,$coordinate,$operators,$compactUsers,$details,$labeler));
    if ($kind==='users') {
        $ids=array_values($node['ids']);
        if ($compactUsers || $details!==null) {
            if ($ids) $lines[]=achbotPaymentSelectedUserSummary($ids);
            if ($details!==null && count($ids)>10) {
                $lines[]=achbotMessage('payment.promotions.full_ids_in_details');
                $details[]=['label'=>$label,'ids'=>$ids];
            }
        } else foreach (array_chunk($ids,10) as $chunk) $lines[]=\AchBot\Presentation\Text\isolateLtr(implode(achbotMessage('payment.promotions.guide_separator'),$chunk));
    }
    foreach (['rules','broadcasts','segments'] as $field) if (isset($node[$field])) {
        $lines[]=$indent.achbotPromoGuideScopeLabel($field);
        foreach (achbotAudienceProjectionIds($db,$field,$node[$field],$operators) as $line) $lines[]=$indent.'  '.$line;
    }
    if (!empty($node['scope'])) {
        $lines[]=$indent.achbotMessage('phone_admin.scope_and');
        foreach ($node['scope'] as $field=>$ids) {
            $lines[]=$indent.achbotPromoGuideScopeLabel($field);
            foreach (achbotAudienceProjectionIds($db,$field,$ids,$operators) as $line) $lines[]=$indent.'  '.$line;
        }
    }
    return $lines;
}
/** Extra pages use the existing Rich page budget, never a membership cap.
 * Keep labels scoped to the exact condition and before/after/group context. */
function achbotAudienceIdDetailSections(array $details,string $context=''): array {
    if (!$details) return [];
    $items=[];
    foreach ($details as $item) {
        $lines=[];
        foreach (array_chunk($item['ids'],10) as $chunk) $lines[]=\AchBot\Presentation\Text\isolateLtr(implode(achbotMessage('payment.promotions.guide_separator'),$chunk));
        $items[]=['intro'=>[\AchBot\Presentation\AdminRich\paragraph(($context!==''?$context.' — ':'').$item['label'])],'lines'=>$lines];
    }
    return [['heading'=>achbotMessage('payment.promotions.full_user_ids'),'items'=>$items,'id_details'=>true]];
}
function achbotPromoGuideLeafValueKey(array $node): ?string {
    if (($type=achbotPromoGuideCommercialType($node['kind']))!==null) return in_array($type,['bool','methods','networks','activity'],true)?null:'value';
    return match($node['kind']) {'wallet','net_spend'=>'amount','registered'=>'days','history'=>'count',default=>null};
}
function achbotPromoGuideLeafHasWindow(array $node): bool {
    return in_array($node['kind'],['history','net_spend','abandoned_buy'],true);
}
function achbotPromoGuideUserSelection(array &$n,array $node,string $metric): void {
    $n['tree_after']=$n['tree_after']??$n['after']??0;$n['screen']='leafscope';$n['list_field']='users';$n['list_purpose']=$metric==='users'?'users':'referrer';
    $n['single']=$metric==='referred';$n['leaf_ids']=$metric==='users'?($node['ids']??[]):
        (isset($node['referrer'])?[$node['referrer']]:[]);
    $n['after']=0;$n['query']='';$n['selected']=false;$n['page_history']=[];$n['user_list']=$metric==='users'?'summary':'all';
}
function achbotPromoGuideCheckResult(?bool $matched): string {
    return achbotMessage(match($matched){
        true=>'payment.promotions.check_matches',false=>'payment.promotions.check_not_matches',
        null=>'payment.promotions.check_unknown'});
}
function achbotPromoGuideCheckLines(mysqli $db,int $rowId,array $node,int $now,string $prefix='',?string &$overall=null): array {
    $lines=[];
    foreach (achbotAudienceConditionFacts($db,$rowId,$node,$now,$prefix) as $fact) {
        $result=achbotPromoGuideCheckResult($fact['matched']);
        if (!$lines) $overall=$result;
        $lines[]=\AchBot\Presentation\AdminRich\conditionPrefix($fact['prefix']).
            achbotPromoGuideNodeLabel($fact['node'],true).' — '.$result;
    }
    return $lines;
}
function achbotPromoGuideCheckFailure(string $reason): array {
    $result=achbotPromoGuideCheckResult(null);
    $explanation=achbotMessage(match($reason){
        'promotion_check_identity'=>'payment.promotions.check_identity_unknown',
        'promotion_group_unavailable'=>'payment.promotions.health_unavailable_group',
        'audience_empty_group'=>'payment.promotions.empty_group_error',
        default=>'payment.promotions.check_unknown'
    });
    return ['result'=>$result,'lines'=>[$explanation]];
}
/** Resolve and evaluate each version independently. A missing proposed
 * group or incomplete draft cannot erase an actual saved-rule result.
 * Use the shared policy resolver/evaluator, never a second matcher. */
function achbotPromoGuideCheckOutcome(mysqli $db,int $rowId,int $now,callable $resolve): array {
    $groups=[];
    try {
        $policy=$resolve();
        $groups=$policy['references']??[];
        if ($policy===null) throw new DomainException('promotion_check_definition_unavailable');
        if ($policy['definition']===null) throw new DomainException('promotion_group_unavailable');
        $result=null;$lines=achbotPromoGuideCheckLines($db,$rowId,$policy['definition'],$now,'',$result);
        $out=['result'=>$result,'lines'=>$lines];
    } catch (DomainException|InvalidArgumentException|JsonException $error) {
        $out=achbotPromoGuideCheckFailure($error->getMessage());
    }
    // Named group context remains inspectable even if one group makes the
    // overall definition unavailable. Individual results are not admission.
    if ($groups) {
        $out['lines'][]=achbotMessage('payment.promotions.segments');
        foreach ($groups as $group) {
            $label=achbotAudienceProjectionReferenceLine($group['id'],$group['title'],$group['available'],true);
            $matched=$group['available']?achbotAudienceMatchFact($db,$rowId,$group['definition'],$now):null;
            $out['lines'][]=$label.' — '.achbotPromoGuideCheckResult($matched);
        }
    }
    return $out;
}
function achbotPromoGuideCheckView(mysqli $db,array $e): array {
    $d=$e['draft'];$n=$e['guide'];$uid=$n['check_uid'];$now=time();
    $summary=[achbotMessage('payment.promotions.check_subject',['id'=>$uid]),achbotMessage('payment.promotions.check_scope')];
    $outcomes=[];$begun=false;
    try {
        if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
            !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
            !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
            throw new RuntimeException('promotion_check_begin');
        $begun=true;
        $identity=achbotProviderStatement($db,'SELECT id FROM users WHERE userid=? LIMIT 2','i',[$uid]);
        $identities=$identity->get_result()->fetch_all(MYSQLI_ASSOC);$identity->close();
        $resolvers=[];
        if ($d['mode']==='segment') {
            if ($d['id']!==null) $resolvers['current']=static function() use($db,$d,$now): array {
                $saved=achbotSegmentRead($db,$d['id'],$now);
                if ($saved===null) throw new DomainException('promotion_group_unavailable');
                return $saved;
            };
            $resolvers['proposed']=static fn()=>['definition'=>$d['definition']];
        } else {
            if ($d['id']!==null) $resolvers['current']=static function() use($db,$d,$now): ?array {
                $saved=achbotPromotionAdminRule($db,$d['id'],$d['mode']);
                return $saved===null?null:achbotPromotionAudienceDefinition($db,$saved,achbotPromotionRuleConfig($saved,$now),$now,false,true);
            };
            $resolvers['proposed']=static fn()=>achbotPromotionAudienceDefinition($db,
                ['audience_type'=>$d['audience_type']??'all','audience_user_id'=>$d['audience_user_id']??null],$d['config'],$now,false,true);
        }
        foreach ($resolvers as $key=>$resolve)
            $outcomes[$key]=count($identities)!==1?achbotPromoGuideCheckFailure('promotion_check_identity'):
                achbotPromoGuideCheckOutcome($db,(int)$identities[0]['id'],$now,$resolve);
        if (!$db->commit()) throw new RuntimeException('promotion_check_commit');
        $begun=false;
    } catch (Throwable $error) {
        if ($begun) $db->rollback();
        throw $error;
    }
    $sections=[];
    foreach ($outcomes as $key=>$outcome) {
        $heading=achbotMessage($key==='current'?'payment.promotions.check_current':'payment.promotions.check_proposed');
        $summary[]=$heading.' — '.achbotMessage('payment.promotions.check_overall',['result'=>$outcome['result']]);
        $sections[]=['heading'=>$heading,'lines'=>$outcome['lines']];
    }
    array_unshift($sections,['heading'=>achbotMessage('payment.promotions.check_audience'),'lines'=>$summary]);
    $pages=achbotPromotionRichPreviewPages($sections);
    $page=min($n['after']??0,count($pages)-1);$blocks=$pages[$page];$rows=[];
    if (count($pages)>1) {
        $blocks[]=\AchBot\Presentation\AdminRich\paragraph(achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>count($pages)]));
        if ($page>0) $rows[]=achbotPromoGuideRow($e,'‹ '.achbotMessage('payment.promotions.first'),'checkpage_'.($page-1));
        if ($page+1<count($pages)) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.next').' ›','checkpage_'.($page+1));
    }
    $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.check_again'),'check_user');
    $rows[]=achbotPromoGuideRow($e,achbotMessage('legacy_buttons.back_button'),'tree');
    return [\AchBot\Presentation\AdminRich\document($blocks),achbotPromotionKeyboard($rows)];
}
function achbotPromoGuideMetricHelp(string $metric): string {
    if (($type=achbotPromoGuideCommercialType($metric))!==null) {
        if ($metric==='subject_topup_activity') return achbotMessage('payment.promotions.rich_subject_topup_help');
        if ($metric==='subject_time_percent') return achbotMessage('payment.promotions.commercial_time_unknown');
        return match($type) {
            'seconds'=>achbotMessage('payment.promotions.commercial_seconds_help'),
            'bytes'=>achbotMessage('payment.promotions.commercial_bytes_help'),
            'percent'=>achbotMessage('payment.promotions.commercial_percent_help'),
            'instant'=>achbotMessage('payment.promotions.commercial_anchor_help'),
            'activity'=>achbotMessage('payment.promotions.rich_subject_history_help'),
            'bool'=>achbotMessage('payment.promotions.commercial_fact_help'),
            'methods','networks'=>achbotMessage('payment.promotions.commercial_payment_choice_help'),
            default=>achbotMessage('payment.promotions.commercial_number_help')
        };
    }
    if (achbotAudienceRichConditionKind($metric)) return achbotRichConditionHelp($metric);
    return match($metric) {
        'users'=>achbotMessage('payment.promotions.help_users'),
        'age'=>achbotMessage('payment.promotions.help_age'),
        'wallet'=>achbotMessage('payment.promotions.help_wallet'),
        'buy','renew','volume','time','topup'=>achbotMessage('payment.promotions.help_history'),
        'net'=>achbotMessage('payment.promotions.help_net'),
        'trial'=>achbotMessage('payment.promotions.help_trial'),
        'abandoned'=>achbotMessage('payment.promotions.help_abandoned'),
        'referred'=>achbotMessage('payment.promotions.help_referrer'),
        'subscription'=>achbotMessage('payment.promotions.help_subscription'),
        default=>achbotMessage('payment.promotions.help_customer_type')
    };
}
function achbotPromoGuideMetricForNode(array $node): string {
    return match($node['kind']){
        'registered'=>'age','net_spend'=>'net','history'=>$node['metric'],'trial_received'=>'trial',
        'abandoned_buy'=>'abandoned',default=>$node['kind']};
}
function achbotPromoGuideMetricCategories(bool $rich=true,?string $domain=null): array {
    if ($domain!==null) return ['commercial'=>[
        achbotMessage($domain==='subject'?'payment.promotions.commercial_subject':'payment.promotions.commercial_transaction'),
        array_keys(achbotPromoGuideMetrics($domain))]];
    $categories=[
        'identity'=>[achbotMessage('payment.promotions.metrics_identity'),['everyone','agents','nonagents','users','referred']],
        'membership'=>[achbotMessage('payment.promotions.metrics_membership'),['age']],
        'finance'=>[achbotMessage('payment.promotions.metrics_finance'),['wallet','net','topup']],
        'activity'=>[achbotMessage('payment.promotions.metrics_activity'),['buy','renew','volume','time']],
        'subscription'=>[achbotMessage('payment.promotions.metrics_subscription'),['subscription']],
        'other'=>[achbotMessage('payment.promotions.metrics_other'),['trial','abandoned']]
    ];
    if ($rich) {
        array_push($categories['activity'][1],'activity','service_lifecycle','payment_lifecycle');$categories['subscription'][1][]='subscription_count';
        $categories['promotions']=[achbotMessage('payment.promotions.rich_promotions'),['promotion_use']];
        $categories['broadcasts']=[achbotMessage('payment.promotions.rich_broadcasts'),['broadcast_delivery']];
        $categories['segments']=[achbotMessage('payment.promotions.groups'),['segment_ref']];
    }
    return $categories;
}
function achbotPromoGuideTreeBody(mysqli $db,array $node,array $path,int $from): string {
    $kind=$node['kind'];$title=$kind==='users'?achbotConditionTreeNegationSummary(achbotMessage('payment.promotions.guide_users'),$node):achbotPromoGuideNodeLabel($node);
    if ($path) $title=achbotMessage('payment.promotions.condition_path',['path'=>\AchBot\Presentation\Text\isolateLtr(implode('.',array_map(static fn($i)=>$i+1,$path)))])."\n".$title;
    $title.="\n".achbotMessage('payment.promotions.guide_draft_status');
    if (isset($node['conditions'])) {
        $title.="\n\n".achbotPromoGuideGroupMeaning($kind)."\n".achbotMessage('payment.promotions.change_group_help');
        if (!$node['conditions']) return $title."\n".achbotMessage('payment.promotions.group_empty_help');
        foreach (array_slice($node['conditions'],$from,20,true) as $i=>$child)
            $title.="\n".\AchBot\Presentation\AdminRich\conditionPrefix(($i+1).'. ').achbotPromotionLiteralExcerpt(achbotPromoGuideNodeLabel($child),120);
        return $title;
    }
    $title.="\n\n".achbotPromoGuideMetricHelp(achbotPromoGuideMetricForNode($node));
    if ($kind==='users') $title.="\n".achbotPaymentSelectedUserSummary($node['ids']);
    if (!empty($node['scope'])) {
        $title.="\n".achbotMessage('phone_admin.scope_and');
        foreach ($node['scope'] as $field=>$ids)
            $title.="\n".achbotPromoGuideScopeLabel($field).': '.achbotPromoGuideScopeName($db,$field,$ids);
    }
    return $title;
}
/** Full settings inspection is independent of activation validity. Keep
 * complete selected references and public literals in the same native
 * paginator used by approval/group projections. Only navigation lives here. */
function achbotPromoGuideCommercialFieldAction(array $d,string $field): string {
    return match($field) {
        'routes'=>achbotMessage('payment.campaigns.choose_routes'),
        'servers'=>achbotMessage('payment.campaigns.choose_servers'),
        'categories'=>achbotMessage('payment.campaigns.choose_categories'),
        'plans'=>achbotMessage('payment.campaigns.choose_plans'),
        'start'=>achbotMessage('payment.campaigns.set_start'),
        'end'=>achbotMessage('payment.campaigns.set_end'),
        'remaining'=>achbotMessage($d['id']===null?'payment.campaigns.set_quota_total':'payment.campaigns.set_quota_remaining'),
        'limit'=>achbotMessage('payment.campaigns.set_limit'),
        'subjectlimit'=>achbotMessage('payment.promotions.subject_limit'),
        'campaignlink'=>achbotMessage('payment.promotions.campaign_link'),
        'rewarddelivery'=>achbotMessage('payment.promotions.reward_delivery'),
        'min'=>achbotMessage($d['mode']==='topup'?'payment.promotions.wallet_min':'payment.campaigns.set_min'),
        'cap'=>achbotMessage($d['mode']==='topup'?'payment.promotions.wallet_cap':'payment.campaigns.set_cap'),
        'priority'=>achbotMessage($d['mode']==='topup'?'payment.promotions.priority':'payment.campaigns.set_priority'),
        'stack'=>achbotMessage($d['mode']==='coupon'?'payment.coupons.set_stack':'payment.campaigns.set_stack'),
        'publictitle'=>achbotMessage('payment.campaigns.set_publictitle'),
        'publicdescription'=>achbotMessage('payment.campaigns.set_publicdescription'),
        'pattern'=>achbotMessage('payment.promotions.benefit_pattern'),
        'money'=>achbotMessage(match($d['mode']){'gift'=>'payment.promotions.wallet_gift_amount','topup'=>'payment.promotions.wallet_bonus_amount','reward'=>'payment.promotions.reward_amount',default=>'payment.coupons.money'}),
        'volume'=>achbotMessage('payment.coupons.volume'),
        'days'=>achbotMessage('payment.coupons.days')
    };
}
function achbotPromoGuideCommercialCopyValue(array $d,string $field): string {
    return $d['config'][$field==='publictitle'?'public_title':'public_description']??achbotMessage('payment.campaigns.copy_unset');
}
function achbotPromoGuideCommercialAllLabel(string $field): string {
    return match($field) {
        'routes'=>achbotMessage('payment.campaigns.all_routes'),
        'servers'=>achbotMessage('payment.campaigns.all_servers'),
        'categories'=>achbotMessage('payment.campaigns.all_categories'),
        'plans'=>achbotMessage('payment.campaigns.all_plans'),
        'segments'=>achbotMessage('payment.campaigns.all_customers'),
        'campaignlink'=>achbotMessage('payment.promotions.campaign_link_none')
    };
}
function achbotPromoGuideCommercialRich(array $e,array $sections,array $rows): array {
    return achbotPromotionContentView(achbotPromotionRichPreviewPages($sections),$rows,$e['guide']['content_page']??0,
        static fn($label,$page)=>achbotPromoGuideRow($e,$label,'contentpage_'.$page));
}
function achbotPromoGuideCommercialSettings(mysqli $db,array $e,array $fields,array $section): array {
    $d=$e['draft'];$kind=$e['guide']['section'];[$heading,$fs]=$section;$coupon=$d['mode']==='coupon';
    $wallet=in_array($d['mode'],['gift','topup'],true);
    $help=match($kind) {
        'scope'=>[...(array_intersect($fs,['routes','servers','categories','plans'])?[achbotMessage('phone_admin.scope_and')]:[]),
            ...(in_array('campaignlink',$fs,true)?[achbotMessage('payment.promotions.campaign_link_help')]:[])],
        'schedule'=>[achbotMessage('payment.campaigns.schedule_help')],
        'limits'=>[achbotMessage(match($d['mode']){
            'gift'=>'payment.promotions.wallet_gift_quota_help',
            'topup'=>'payment.promotions.wallet_topup_quota_help',
            default=>'payment.campaigns.quota_help'
        }),
            ...(in_array('priority',$fs,true)?[achbotMessage($d['mode']==='topup'?'payment.promotions.wallet_priority_note':'payment.campaigns.priority_help')]:[]),
            ...(in_array('subjectlimit',$fs,true)?[achbotMessage('payment.promotions.subject_limit_help')]:[]),
            ...(in_array('stack',$fs,true)?[achbotMessage($coupon?'payment.coupons.stack_help':'payment.campaigns.stack_help')]:[])],
        'copy'=>[achbotMessage($coupon?'payment.coupons.copy_help':'payment.campaigns.copy_help')],
        'benefits'=>[]
    };
    $sections=[['heading'=>$kind==='scope'?achbotMessage('payment.campaigns.preview_scope'):$heading,'lines'=>$help]];
    $rows=[];
    if ($kind==='limits' && $d['id']!==null) {
        $quota=achbotDiscountQuotaFacts($db,$d['id']);
        $format=static fn(int $n):string=>$n===-1?achbotMessage('payment.promotions.none'):number_format($n);
        $sections[]=['heading'=>achbotMessage($wallet?'payment.promotions.wallet_current_quota':($coupon?'payment.coupons.quota_current':'payment.campaigns.quota_live')),'lines'=>$quota===null?
            [achbotMessage('payment.promotions.missing_target')]:[
                $fields['remaining'].': '.$format($quota['remaining']),
                achbotMessage('payment.campaigns.quota_reserved').': '.$format($quota['held']),
                achbotMessage('payment.campaigns.quota_available').': '.$format($quota['available']),
                $fields['limit'].': '.$format($quota['user_limit'])
            ]];
        $sections[]=['heading'=>achbotMessage($wallet?'payment.promotions.wallet_working_quota':($coupon?'payment.coupons.quota_working':'payment.campaigns.quota_working')),'lines'=>[
            $d['remaining_changed']?achbotMessage('payment.campaigns.quota_proposed').': '.$format($d['remaining']):
                achbotMessage('payment.campaigns.quota_unchanged')
        ]];
    }
    if ($kind==='benefits') {
        $facts=[];
        foreach ($fs as $f) {
            $rows[]=achbotPromoGuideRow($e,achbotPromoGuideCommercialFieldAction($d,$f),'field_'.$f);
            $v=achbotPromoGuideValue($db,$d,$f);
            if ($f==='money' && $d['mode']!=='topup' && $d['type']!=='percent' && $d['amount']>0) $v.=achbotMessage('labels.currency_toman_suffix');
            if ($f!=='pattern'||isset($d['config']['benefit_pattern'])) $facts[]=[$fields[$f],$v];
        }
        $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'home');
        $lines=isset($d['config']['benefit_pattern'])?achbotBenefitPatternLines($d['config']['benefit_pattern']):[];
        return achbotPromoGuideCommercialRich($e,[achbotPromotionSavedFactSection($heading,$facts,$lines)],$rows);
    }
    foreach ($fs as $f) {
        $rows[]=achbotPromoGuideRow($e,achbotPromoGuideCommercialFieldAction($d,$f),'field_'.$f);
        if ($f==='remaining' && $d['id']!==null) continue;
        if (in_array($f,['servers','categories','plans'],true)) {
            $ids=achbotPromoGuideScopeIds($d,$f);
            $lines=$ids===null?[achbotPromoGuideCommercialAllLabel($f)]:
                ($ids?array_merge([achbotMessage('payment.promotions.guide_selected_count',['count'=>count($ids)])],
                    achbotAudienceProjectionIds($db,$f,$ids,true)):[achbotMessage('payment.promotions.guide_no_selection')]);
        } elseif ($f==='routes') {
            $labels=achbotPromoGuideRoutes(true);
            $lines=array_map(static fn($route)=>$labels[$route],$d['config']['routes']);
        } elseif (in_array($f,['publictitle','publicdescription'],true)) $lines=[achbotPromoGuideCommercialCopyValue($d,$f)];
        else {
            $v=achbotPromoGuideValue($db,$d,$f);
            if (in_array($f,['min','cap'],true) && $d[$f]>0) $v=number_format($d[$f]).achbotMessage('labels.currency_toman_suffix');
            $lines=[$v];
        }
        $sections[]=$coupon && !in_array($f,['servers','categories','plans','routes','publictitle','publicdescription'],true)?
            achbotPromotionSavedFactSection($fields[$f],[[$fields[$f],$lines[0]]]):
            ['heading'=>$fields[$f],'lines'=>$lines];
    }
    $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'home');
    return achbotPromoGuideCommercialRich($e,$sections,$rows);
}
function achbotPromoGuideView(mysqli $db,array $e): array {
    $d=$e['draft'];$n=$e['guide']??['screen'=>'home'];$screen=$n['screen'];$rows=[];
    $coupon=$d['mode']==='coupon';$campaign=$d['mode']==='campaign';$wallet=in_array($d['mode'],['gift','topup'],true);$commercial=$coupon||$campaign||$wallet||$d['mode']==='reward';
    $routeLabels=achbotPromoGuideRoutes($commercial);if ($coupon) unset($routeLabels['auto_renew']);
    if ($commercial && array_key_exists('selection',$n)) {
        if ($n['field']==='routes') $d['config']['routes']=$n['selection'];
        else achbotPromoGuideScopeSet($d,$n['field'],$n['selection']);
    }
    $fields=achbotPromotionEditorFields($d['mode'],in_array($d['mode'],['coupon','gift'],true) && $d['id']===null);
    if ($commercial && $d['id']===null) $fields['remaining']=achbotMessage('payment.campaigns.quota_total');
    $sections=!empty($d['stage_only'])?[]:achbotPromoGuideSections($d);
    $title=achbotMessage('payment.promotions.editor');
    if ($screen==='rich_fact') {
        [$title,$lines,$actions]=achbotRichConditionView($db,$n['rich'],time());
        return [htmlspecialchars(achbotPromotionLiteralExcerpt($title."\n\n".implode("\n",$lines),4096),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8'),achbotPromotionKeyboard(array_map(static fn($a)=>achbotPromoGuideRow($e,achbotPromotionEditorLabel($a[0],64),$a[1]),$actions))];
    }
    if ($screen==='audience_check') return achbotPromoGuideCheckView($db,$e);
    if ($screen==='home') {
        $heading=match($d['mode']){'segment'=>achbotMessage('payment.promotions.groups'),'coupon'=>achbotMessage('payment.promotions.coupons'),'gift'=>achbotMessage('payment.promotions.wallet_gifts'),'topup'=>achbotMessage('payment.promotions.wallet_topups'),'reward'=>achbotMessage('payment.promotions.service_rewards'),default=>achbotMessage('payment.promotions.campaigns')};
        if ($campaign) $heading=achbotMessage($d['id']===null?'payment.campaigns.new_title':'payment.campaigns.edit_title');
        if ($coupon) $heading=achbotMessage($d['id']===null?'payment.coupons.new_title':'payment.coupons.edit_title');
        $rich=[\AchBot\Presentation\AdminRich\heading($heading.' — '.($d['title']?:achbotMessage('payment.promotions.draft_untitled')),1),
            \AchBot\Presentation\AdminRich\paragraph(achbotMessage(($coupon||$campaign)&&$d['id']===null?($coupon?'payment.coupons.creation_status':'payment.campaigns.activation_status'):'payment.promotions.guide_draft_status')),
            \AchBot\Presentation\AdminRich\paragraph($title)];
        if (!empty($d['stage_only'])) $rich[]=\AchBot\Presentation\AdminRich\paragraph(achbotMessage('payment.campaigns.stage_only_note'));
        if (!empty($d['copy_new'])) foreach (achbotPromotionCopyReviewLines($d,time()) as $line)
            $rich[]=\AchBot\Presentation\AdminRich\paragraph($line);
        if ($d['mode']!=='segment' && $d['id']!==null) {
            $current=achbotPromotionAdminRule($db,$d['id'],$d['mode']);
            if ($commercial && $current!==null) $rich[]=\AchBot\Presentation\AdminRich\paragraph(
                achbotPromotionHealthLabel(achbotPromotionAdminHealth($db,$current,time())));
            $rich[]=\AchBot\Presentation\AdminRich\paragraph($current!==null?
                \AchBot\Presentation\AdminRich\catalogLiteral(achbotPromotionCurrentRuleQuota($current,time())):
                achbotMessage('payment.promotions.missing_target'));
        }
        if (($coupon||$d['mode']==='gift') && $d['id']!==null) $rich[]=\AchBot\Presentation\AdminRich\facts([[achbotMessage($d['mode']==='gift'?'payment.promotions.guide_gift_code':'payment.promotions.guide_code'),$d['code']]],'right');
        foreach ($sections as $key=>[$label,$fs]) {
            $summary=[];
            foreach ($fs as $f) {
                // This is an editor overview, not the full approval projection.
                // Existing detailed preview remains complete and independently bound.
                $summary[]=[$fields[$f],achbotPromotionLiteralExcerpt(achbotPromoGuideValue($db,$d,$f),160)];
            }
            $rich[]=\AchBot\Presentation\AdminRich\heading($label);
            $rich[]=\AchBot\Presentation\AdminRich\facts($summary,'right');
            if ($wallet && $key==='eligibility' && achbotPromoGuideWalletRequired($db,$d)!==['kind'=>'everyone'])
                $rich[]=\AchBot\Presentation\AdminRich\paragraph(achbotMessage('payment.promotions.wallet_retained_conditions'));
            $rows[]=achbotPromoGuideRow($e,$label,'section_'.$key);
        }
        if ($campaign && !empty($e['commercial_session'])) {
            $rich[]=\AchBot\Presentation\AdminRich\heading(achbotMessage('payment.campaigns.stages'));
            $rich[]=\AchBot\Presentation\AdminRich\paragraph(achbotMessage('payment.campaigns.stage_count',['count'=>count($d['stages']??[])]));
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.campaigns.stages'),'section_stages');
        }
        $title=\AchBot\Presentation\AdminRich\document($rich);
        $prefix='promoE_'.$e['token'].'_';
        if ($commercial) {
            $rows[]=achbotPromoGuideRow($e,achbotMessage($wallet?'payment.promotions.preview':($coupon?($d['id']===null?'payment.coupons.preview_create':'payment.coupons.preview_edit'):($d['id']===null?'payment.campaigns.preview_create':'payment.campaigns.preview_edit'))),'preview');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.save_draft'),'save');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'exit');
            return [$title,achbotPromotionKeyboard($rows)];
        }
        $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.preview'),$prefix.'preview'),achbotPromotionButton(achbotMessage('payment.promotions.save'),$prefix.'save')];
        $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.draft_discard'),$prefix.'discard')];
        $rows[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoHome')];
    } elseif ($screen==='section') {
        [$title,$fs]=$sections[$n['section']];
        if ($commercial && (in_array($n['section'],['scope','schedule','limits','copy'],true)||(($coupon||$wallet)&&$n['section']==='benefits')))
            return achbotPromoGuideCommercialSettings($db,$e,$fields,$sections[$n['section']]);
        if ($n['section']==='scope' && !$commercial) $title.="\n\n".achbotMessage($d['mode']==='segment'?'payment.promotions.group_scope_help':'payment.promotions.commercial_scope_help');
        foreach ($fs as $f) $rows[]=achbotPromoGuideRow($e,achbotPromotionEditorLabel($fields[$f].': '.achbotPromoGuideValue($db,$d,$f),64),'field_'.$f);
        $rows=array_merge($rows,achbotPromoGuideNav($e));
    } elseif (in_array($screen,['scope','routes','leafscope'],true)) {
        $leaf=$screen==='leafscope';$f=$leaf?$n['list_field']:$n['field'];
        $ids=$leaf?($n['leaf_ids']??[]):null;
        $title=$leaf?($f==='users'?achbotPromoGuideMetrics()[($n['list_purpose']??'users')==='referrer'?'referred':'users']:achbotPromoGuideScopeLabel($f)):$fields[$f];
        $userList=$leaf && ($n['list_purpose']??null)==='users';
        $summary=$userList?achbotPaymentSelectedUserSummary($ids):
            ($leaf?achbotPromoGuideScopeName($db,$f,$ids):achbotPromoGuideValue($db,$d,$f));
        if ($leaf && !$ids && ($n['list_purpose']??'users')!=='users')
            $summary=achbotMessage(($n['list_purpose']??null)==='referrer'?'payment.promotions.any_referrer':'payment.promotions.all');
        if ($commercial && $f==='segments') {
            if (!$wallet && $ids===null && achbotPromoGuideScopeIds($d,$f)===null)
                $summary=achbotMessage('payment.campaigns.all_customers');
            $title.="\n".achbotMessage($wallet?'payment.promotions.wallet_named_group_help':'payment.campaigns.group_help');
        }
        if (!$leaf && $f==='campaignlink') $title.="\n".achbotMessage('payment.promotions.campaign_link_help');
        $title.="\n".htmlspecialchars($summary,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
        if ($userList) $title.="\n\n".achbotMessage('payment.promotions.help_users');
        if ($leaf && ($n['list_purpose']??null)==='users' && ($n['operation']??null)==='replace') {
            $old=achbotPromoGuideNode(achbotPromoGuideRoot($d,$n['field'],$n),$n['path']??[]);
            if ($old['kind']==='users') $title.="\n".achbotMessage('payment.promotions.selection_delta',[
                'added'=>count(array_diff($ids,$old['ids'])),'removed'=>count(array_diff($old['ids'],$ids))]);
        }
        if ($screen==='routes') {
            if ($commercial) $rows[]=achbotPromoGuideRow($e,(count($d['config']['routes'])===count($routeLabels)?'✅ ':'⬜ ').achbotPromoGuideCommercialAllLabel('routes'),'all');
            foreach ($routeLabels as $k=>$label) {
                if ($d['mode']==='coupon' && $k==='auto_renew') continue;
                $rows[]=achbotPromoGuideRow($e,(in_array($k,$d['config']['routes'],true)?'✅ ':'⬜ ').$label,'toggle_'.$k);
            }
        } else {
            $ids=$leaf?($n['leaf_ids']??[]):achbotPromoGuideScopeIds($d,$f);
            $summaryOnly=$userList && ($n['user_list']??'summary')==='summary';
            if ($userList) {
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.add_user_ids'),'numeric_add');
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.remove_user_ids'),'numeric_remove');
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.replace_user_ids'),'numeric_replace');
                if ($summaryOnly) {
                    $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.show_selected_choices').' ('.count($ids??[]).')','selected');
                    $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.browse_customers'),'browse_users');
                    $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.guide_search'),'search');
                }
            }
            if (!$summaryOnly) {
                $title.="\n".achbotMessage(!empty($n['selected'])?'payment.promotions.show_selected_choices':'payment.promotions.show_all_choices');
                if (($n['query']??'')!=='') $title.="\n".htmlspecialchars(achbotMessage('payment.promotions.search_results',['query'=>achbotPromotionLiteralExcerpt($n['query'],160)]),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
                $found=achbotPromoGuideList($db,$f,$n['after']??0,$n['query']??'',!empty($n['selected'])?($ids??[]):null);
                $more=count($found)>20;if ($more) array_pop($found);
                if (!$found) $title.="\n".achbotMessage('broadcast.auto.empty');
                foreach ($found as $item) {
                    $selected=$ids!==null && in_array((int)$item['id'],$ids,true);
                    $row=achbotPromoGuideRow($e,achbotPromotionEditorLabel(($selected?'✅ ':'⬜ ').$item['label'],64),'toggle_'.$item['id']);
                    if ($wallet && $f==='segments' && $selected)
                        $row[]=achbotPromotionButton(achbotMessage('payment.customer_groups.edit'),achbotPromoGuideCallback($e,'edit_group_'.$item['id']));
                    $rows[]=$row;
                }
                if ($more) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.next'),'page_'.end($found)['id']);
                if (!empty($n['page_history'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.previous_page'),'page_previous');
                if (($n['after']??0)>0) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.first'),'page_0');
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.guide_search'),'search');
                if (($n['query']??'')!=='') $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.clear_search'),'clear_search');
                if ($userList) $rows[]=achbotPromoGuideRow($e,achbotMessage('method_policy.edit_ids'),'numeric_ids');
                $rows[]=achbotPromoGuideRow($e,achbotMessage(!empty($n['selected'])?'payment.promotions.show_all_choices':'payment.promotions.show_selected_choices'),'selected');
                if ($userList) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.selection_summary'),'user_summary');
            }
        }
        if ($commercial && !$leaf) {
            $all=$screen==='routes'?count($d['config']['routes'])===count($routeLabels):achbotPromoGuideScopeIds($d,$f)===null;
            if ($screen!=='routes') $rows[]=achbotPromoGuideRow($e,($all?'✅ ':'⬜ ').
                ($wallet && $f==='segments'?achbotMessage('payment.promotions.wallet_no_group_condition'):achbotPromoGuideCommercialAllLabel($f)),'all');
            if ($f==='segments') $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.campaigns.new_group'),'create_group');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.campaigns.selection_confirm'),'confirm_selection');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'return');
            if ($wallet && $f==='segments') {
                // Keep the existing selection actions and use the shared
                // native paginator for potentially large retained predicates.
                [$heading,$summaryText]=explode("\n",achbotPromotionPreviewLiteral($title),2);
                $projection=[['heading'=>$heading,'lines'=>[$summaryText]]];
                $required=achbotPromoGuideWalletRequired($db,$d);
                if ($required!==['kind'=>'everyone']) {
                    $details=[];
                    $projection[]=['heading'=>achbotMessage('payment.promotions.wallet_retained_conditions'),
                        'lines'=>$required===null?[achbotMessage('payment.promotions.check_unknown')]:
                            achbotAudienceProjectionLines($db,$required,'',true,true,$details)];
                    array_push($projection,...achbotAudienceIdDetailSections($details));
                }
                return achbotPromoGuideCommercialRich($e,$projection,$rows);
            }
            return [$title,achbotPromotionKeyboard($rows)];
        }
        $rows[]=$leaf?[achbotPromotionButton(achbotMessage(match($n['list_purpose']??'users'){'users'=>'payment.promotions.clear_ids','referrer'=>'payment.promotions.any_referrer',default=>'payment.promotions.all'}),achbotPromoGuideCallback($e,'none'))]:[achbotPromotionButton(achbotMessage('payment.promotions.all'),achbotPromoGuideCallback($e,'all')),achbotPromotionButton(achbotMessage('payment.promotions.guide_no_selection'),achbotPromoGuideCallback($e,'none'))];
        $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.guide_done'),$leaf?'leafdone':'return');
        if ($leaf) $rows[]=achbotPromoGuideRow($e,achbotMessage('legacy_buttons.back_button'),
            in_array($n['list_purpose']??null,['users','referrer'],true)?'previous':'tree');
    } elseif ($screen==='pattern') {
        $p=$d['config']['benefit_pattern']??null;
        $title=achbotMessage('payment.promotions.benefit_pattern')."\n".achbotMessage('payment.promotions.pattern_semantics');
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
            $title.="\n".achbotBenefitPatternSummary($d)."\n".achbotMessage('payment.promotions.cap').': '.(isset($p['maximum'])?achbotBenefitPatternThresholdLabel($p['maximum'],$p['metric']):achbotMessage('payment.promotions.pattern_final'));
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
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_cadence_each'),'pattern_each');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_cadence_once'),'pattern_once');
            if (!empty($p['candidate'])) {
                $h=$p['history'];$leaf=$h['kind']==='activity'?$h:$h['value'];
                if (in_array($leaf['measure'],['count','streak'],true))
                    $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_cadence_every'),'pattern_every');
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_cadence_milestones'),'pattern_milestones');
            }
            if ($cadence!==null) {
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_cycle_set'),'pattern_cycle');
                if (isset($p['cadence']['cycle'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_cycle_lifetime'),'pattern_lifetime');
            }
            $from=$n['after']??0;
            foreach (array_slice($p['tiers'],$from,12,true) as $i=>$tier) {
                $rows[]=[achbotPromotionButton(achbotPromotionEditorLabel(achbotBenefitPatternRowLabel($tier,$p['metric']),64),achbotPromoGuideCallback($e,'pattern_edit_'.$i)),
                    achbotPromotionButton(achbotMessage('payment.promotions.pattern_remove_row'),achbotPromoGuideCallback($e,'pattern_remove_'.$i))];
            }
            if ($from>0) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.previous_page'),'pattern_page_'.max(0,$from-12));
            if ($from+12<count($p['tiers'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.next'),'pattern_page_'.($from+12));
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_add'),'pattern_add');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_maximum'),'pattern_max');
            if (isset($p['maximum'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_final'),'pattern_unlimited');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.pattern_simple'),'pattern_clear');
        }
        $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'return');
    } elseif ($screen==='choice') {
        $f=$n['field'];$title=$fields[$f]."\n";
        if ($f==='rewarddelivery') $title.=achbotMessage('payment.promotions.reward_delivery_help')."\n";
        if ($commercial && $f==='stack') $title.=achbotMessage($coupon?'payment.coupons.stack_help':'payment.campaigns.stack_help')."\n";
        $title.=htmlspecialchars(achbotPromotionLiteralExcerpt(achbotPromoGuideValue($db,$d,$f),achbotPromotionMessageRoom($title)),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
        $choices=match($f) {
            'stack'=>['yes'=>achbotMessage('payment.promotions.guide_on'),'no'=>achbotMessage('payment.promotions.guide_off')],
            'rewarddelivery'=>['full'=>achbotMessage('payment.promotions.reward_delivery_full'),'item'=>achbotMessage('payment.promotions.reward_delivery_item')],
            'money'=>['fixed'=>achbotMessage('payment.promotions.guide_fixed'),'percent'=>achbotMessage('payment.promotions.guide_percent'),'zero'=>achbotMessage('payment.promotions.guide_no_discount')],
            'days','volume'=>['fixed'=>achbotMessage('payment.promotions.guide_fixed'),'percent'=>achbotMessage('payment.promotions.guide_percent'),'multiplier'=>achbotMessage('payment.promotions.guide_multiplier'),'zero'=>achbotMessage('payment.promotions.guide_no_gift'),'unitcap'=>achbotMessage('payment.promotions.guide_cap'),'uncap'=>achbotMessage('payment.promotions.guide_no_cap')],
            'start'=>['now'=>achbotMessage($d['id']===null?'payment.promotions.start_on_activation':'payment.promotions.guide_now'),'exact'=>achbotMessage('payment.promotions.guide_exact_date')],
            'end'=>['exact'=>achbotMessage('payment.promotions.guide_exact_date'),'hours'=>achbotMessage('payment.promotions.guide_hours'),'days'=>achbotMessage('payment.promotions.guide_duration_days'),'unlimited'=>achbotMessage('payment.promotions.guide_no_expiry')],
            'remaining','limit','subjectlimit'=>['number'=>achbotMessage('payment.promotions.guide_number'),'unlimited'=>achbotMessage('payment.promotions.none')],
            'min','cap'=>['number'=>achbotMessage('payment.promotions.guide_number'),'zero'=>achbotMessage($f==='min'?'payment.promotions.guide_no_min':'payment.promotions.guide_no_cap')],
            'publictitle','publicdescription'=>['text'=>achbotMessage('payment.promotions.edit'),'clear'=>achbotMessage('payment.promotions.guide_clear')],
            default=>throw new LogicException('promotion_field')
        };
        if ($commercial && in_array($f,['start','end'],true)) {
            $title=($wallet?$fields[$f]:achbotMessage($coupon?($f==='start'?'payment.coupons.start_title':'payment.coupons.end_title'):($f==='start'?'payment.campaigns.start_title':'payment.campaigns.end_title')))."\n".
                htmlspecialchars(achbotPromoGuideValue($db,$d,$f),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8')."\n".
                achbotMessage('payment.campaigns.schedule_help');
            $choices=$f==='start'?['now'=>achbotMessage($d['id']===null?($coupon?'payment.coupons.start_creation':'payment.campaigns.start_activation'):'payment.promotions.guide_now'),
                'exact'=>achbotMessage('payment.campaigns.exact_date')]:
                ['hours'=>achbotMessage('payment.campaigns.end_hours'),'days'=>achbotMessage('payment.campaigns.end_days'),
                'exact'=>achbotMessage('payment.campaigns.exact_date'),'unlimited'=>achbotMessage('payment.campaigns.end_unlimited')];
        }
        if ($commercial && in_array($f,['publictitle','publicdescription'],true)) {
            $choices=['text'=>achbotMessage('payment.promotions.edit')];
            if (isset($d['config'][$f==='publictitle'?'public_title':'public_description']))
                $choices['clear']=achbotMessage('payment.promotions.guide_clear');
            foreach ($choices as $k=>$v) $rows[]=achbotPromoGuideRow($e,$v,'choose_'.$k);
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'return');
            return achbotPromoGuideCommercialRich($e,[['heading'=>$fields[$f],'lines'=>[
                achbotMessage($coupon?'payment.coupons.copy_help':'payment.campaigns.copy_help'),achbotPromoGuideCommercialCopyValue($d,$f)]]],$rows);
        }
        if ($f==='money' && in_array($d['mode'],['gift','topup','reward'],true)) {
            $choices=['fixed'=>achbotMessage('payment.promotions.wallet_fixed')];
            if ($d['mode']!=='gift') $choices['percent']=achbotMessage($d['mode']==='reward'?'payment.promotions.reward_percent':'payment.promotions.wallet_percent');
        }
        foreach ($choices as $k=>$v) $rows[]=achbotPromoGuideRow($e,$v,'choose_'.$k);
        $rows[]=achbotPromoGuideRow($e,achbotMessage($wallet?'payment.customer_groups.back':'legacy_buttons.back_button'),'return');
    } elseif ($screen==='tree') {
        $root=achbotPromoGuideRoot($d,$n['field'],$n);$path=$n['path']??[];$node=achbotPromoGuideNode($root,$path);
        $stageRoot=!$path && !empty($n['stages']);
        $title=htmlspecialchars(achbotPromoGuideTreeBody($db,$node,$path,$n['after']??0),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
        if (!isset($node['conditions']) && $node['kind']!=='everyone') $title.="\n".achbotMessage('payment.promotions.convert_group_help');
        if (in_array($node['kind'],['all','any'],true)) {
            $from=$n['after']??0;$children=$node['conditions'];
            foreach (array_slice($children,$from,20,true) as $i=>$child)
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.edit_condition_number',['number'=>$i+1]),'child_'.$i);
            if (count($children)>$from+20) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.next'),'treepage_'.($from+20));
            if ($from>0) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.previous_page'),'treepage_'.max(0,$from-20));
            if ($from>20) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.first'),'treepage_0');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.guide_add_condition'),'metric_add');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.guide_add_group'),'subgroup');
            if (!$stageRoot && $children) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.replace_group'),'metric_replace');
        } else {
            if (in_array($node['kind'],['users','referred'],true) ||
                in_array(achbotPromoGuideCommercialType($node['kind']),['methods','networks'],true))
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.edit_selection'),'edit_selection');
            if (in_array($node['kind'],['subject_activity','subject_topup_activity'],true)||achbotAudienceRichConditionKind($node['kind'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.rich_edit'),'edit_rich');
            elseif (isset($node['operator'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.edit_operator'),'edit_operator');
            if (achbotPromoGuideLeafValueKey($node)!==null || ($node['kind']==='subscription' && $node['status']==='expiring'))
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.edit_value'),'edit_value');
            if (achbotPromoGuideLeafHasWindow($node)) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.edit_window'),'edit_window');
            if ($node['kind']==='subscription') $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.edit_subscription_status'),'edit_status');
            $rows[]=achbotPromoGuideRow($e,achbotMessage($node['kind']==='everyone'?'payment.promotions.guide_add_condition':'payment.promotions.change_condition_type'),'metric_replace');
            if ($node['kind']==='subscription') foreach (['servers','categories','plans'] as $scope)
                $rows[]=achbotPromoGuideRow($e,match($scope){'servers'=>achbotMessage('payment.promotions.servers'),'categories'=>achbotMessage('payment.promotions.categories'),'plans'=>achbotMessage('payment.promotions.plans')},'nodescope_'.$scope);
        }
        if (isset($node['conditions'])) $rows[]=achbotPromoGuideRow($e,achbotConditionTreeCombinationLabel($node),'combination');
        else foreach (achbotConditionTreeGroupChoices() as $kind=>$label)
            $rows[]=achbotPromoGuideRow($e,$label,'group_'.$kind);
        if (empty($e['numeric_user_ids']) && (!isset($node['conditions']) || $node['conditions']))
            $rows[]=achbotPromoGuideRow($e,achbotConditionTreeNegationLabel($node),'negation');
        if ($path) {
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.guide_remove'),'remove');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('legacy_buttons.back_button'),'parent');
        } elseif ($stageRoot) {
            if (!empty($node['conditions'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.group_confirm'),'confirm_group');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'cancel_group');
        } else {
            if (empty($e['numeric_user_ids']) && achbotPromoGuideConditionDomain($n['field'],$d)===null) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.check_audience'),'check_user');
            $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.guide_advanced'),'advanced_'.$n['field']);
            if (!isset($node['conditions']) || $node['conditions'])
                $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.save_conditions'),'return');
        }
    } elseif ($screen==='group_choice') {
        $title=achbotMessage('payment.promotions.choose_group_help');
        foreach (achbotConditionTreeGroupChoices() as $kind=>$label) {
            $title.="\n\n".$label.': '.achbotPromoGuideGroupMeaning($kind);
            $rows[]=achbotPromoGuideRow($e,$label,'newgroup_'.$kind);
        }
        $rows[]=achbotPromoGuideRow($e,achbotMessage('legacy_buttons.back_button'),'tree');
    } elseif ($screen==='commercial_choice') {
        $field=achbotPromoGuideCommercialType($n['metric']);
        $title=achbotPromoGuideCommercialLabels()[$n['metric']]."\n\n".achbotMessage('payment.promotions.commercial_payment_choice_help');
        foreach (achbotRichPaymentScopeActions($field,achbotPromoGuideConditionDomain($n['field'],$d)==='topup') as $token=>$choice)
            $rows[]=achbotPromoGuideRow($e,(in_array($choice['id'],$n['choice_ids'],true)?'✓ ':'').$choice['label'],'commercial_toggle_'.$token);
        if ($n['choice_ids']) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.group_confirm'),'commercial_confirm');
        $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'previous');
    } elseif (in_array($screen,['metrics','operators','statuses','leafwindow'],true)) {
        $title=match($screen){'metrics'=>achbotMessage('payment.promotions.guide_add_condition'),'operators'=>achbotMessage('payment.promotions.guide_operator'),'statuses'=>achbotMessage('payment.promotions.guide_subscription'),default=>achbotMessage('payment.promotions.guide_window')};
        $choices=match($screen){'metrics'=>achbotPromoGuideMetrics(achbotPromoGuideConditionDomain($n['field'],$d)),'operators'=>achbotPromoGuideOps(),'statuses'=>achbotPromoGuideStatuses(),default=>['all'=>achbotMessage('payment.promotions.all'),'days'=>achbotMessage('payment.promotions.guide_duration_days')]};
        if ($screen==='metrics') {
            if (($n['operation']??null)==='replace' &&
                isset(achbotPromoGuideNode(achbotPromoGuideRoot($d,$n['field'],$n),$n['path'])['conditions'])) {
                $title=achbotMessage('payment.promotions.replace_group')."\n".achbotMessage('payment.promotions.replace_group_help');
            }
            $categories=achbotPromoGuideMetricCategories(empty($e['numeric_user_ids']),achbotPromoGuideConditionDomain($n['field'],$d));
            $category=$n['metric_category']??null;
            if ($category===null) {
                $title.="\n".achbotMessage('payment.promotions.choose_metric_help');
                foreach ($categories as $k=>[$label,$keys]) $rows[]=achbotPromoGuideRow($e,$label,'metric_category_'.$k);
            } else {
                $title.="\n".$categories[$category][0];
                foreach ($categories[$category][1] as $k) {
                    $title.="\n\n".$choices[$k].": ".achbotPromoGuideMetricHelp($k);
                    $rows[]=achbotPromoGuideRow($e,$choices[$k],'pick_'.$k);
                }
                $rows[]=achbotPromoGuideRow($e,achbotMessage('legacy_buttons.back_button'),'metric_categories');
            }
        } else {
            if ($screen==='operators') $title.="\n".achbotPromoGuideMetricHelp($n['metric']??achbotPromoGuideMetricForNode(achbotPromoGuideNode(achbotPromoGuideRoot($d,$n['field'],$n),$n['path'])));
            if ($screen==='statuses') $title.="\n".achbotMessage('payment.promotions.help_subscription_status');
            if ($screen==='leafwindow') $title.="\n".achbotMessage('payment.promotions.help_history_window');
            foreach ($choices as $k=>$v) $rows[]=achbotPromoGuideRow($e,$v,'pick_'.$k);
        }
        if ($screen!=='metrics' || !isset($n['metric_category'])) $rows[]=achbotPromoGuideRow($e,achbotMessage('legacy_buttons.back_button'),$screen==='metrics'?'tree':'previous');
    } elseif ($screen==='input') {
        $title=achbotMessage($n['choice']==='exact'?'payment.promotions.guide_date_input':
            (in_array($n['choice'],['text','advanced'],true)?'payment.promotions.guide_text_input':'payment.promotions.guide_numeric_input'));
        if ($n['choice']==='advanced' || ($n['choice']==='text' && $n['field']==='code')) $title=achbotPromotionEditorPrompt($n['field'],$d['mode']);
        if (in_array($n['choice'],['pattern_row','pattern_max'],true)) {
            $title=achbotBenefitPatternMetricLabel($n['pattern_metric'])."\n".achbotMessage($n['choice']==='pattern_max'?'payment.promotions.pattern_maximum_input':(in_array($d['mode'],['topup','reward'],true)?'payment.promotions.pattern_topup_input':'payment.promotions.pattern_row_input'));
            if ($n['pattern_metric']==='history') {
                $basis=$n['pattern_history']??$d['config']['benefit_pattern']['history'];
                $title.="\n".achbotRichBenefitHistoryLabel($basis);
            }
            if (in_array($n['pattern_metric'],['days','volume'],true)) $title.="\n".achbotMessage('payment.promotions.pattern_native_input');
            if (isset($n['pattern_index'])) $title.="\n".achbotBenefitPatternRowLabel($d['config']['benefit_pattern']['tiers'][$n['pattern_index']],$n['pattern_metric']);
        } elseif (in_array($n['choice'],['pattern_every','pattern_cycle'],true)) $title=achbotMessage($n['choice']==='pattern_every'?'payment.promotions.pattern_every_input':'payment.promotions.pattern_cycle_input');
        elseif ($n['choice']==='search') $title=achbotMessage(($n['list_field']??null)==='users'?'payment.promotions.search_customer_prompt':'payment.promotions.search_prompt');
        elseif ($n['choice']==='audience_check') $title=achbotMessage('payment.promotions.check_input');
        elseif (in_array($n['choice'],['numeric_ids','numeric_add','numeric_remove','numeric_replace'],true)) {
            $title=achbotMessage('method_policy.ids_prompt',['count'=>count($n['leaf_ids']??[])])."\n\n".
                ($n['choice']==='numeric_ids'?achbotMessage('phone_admin.ids_format')."\n".
                    achbotMessage('phone_admin.ids_example_add').' 123456 789012'."\n".
                    achbotMessage('phone_admin.ids_example_remove').' -123456':
                    match($n['choice']){
                        'numeric_add'=>achbotMessage('payment.promotions.numeric_add_prompt'),
                        'numeric_remove'=>achbotMessage('payment.promotions.numeric_remove_prompt'),
                        'numeric_replace'=>achbotMessage('payment.promotions.numeric_replace_prompt')
                    })."\n\n".
                achbotPaymentSelectedUserSummary($n['leaf_ids']??[],false);
        } elseif (in_array($n['choice'],['leafvalue','leafdays'],true)) {
            $metric=$n['metric']??null;
            $context=$metric!==null?(achbotPromoGuideMetrics(achbotPromoGuideConditionDomain($n['field'],$d))[$metric]??''):'';
            if (isset($n['operator'])) $context.=' — '.achbotRichConditionOps()[$n['operator']];
            $title=($context!==''?$context."\n":'').($n['choice']==='leafdays'?achbotMessage(($n['pending_leaf']['kind']??null)==='subscription'?'payment.promotions.help_future_days':'payment.promotions.help_past_days'):
                achbotPromoGuideMetricHelp($n['metric']))."\n".$title;
        } elseif ($n['choice']==='editvalue') {
            $node=achbotPromoGuideNode(achbotPromoGuideRoot($d,$n['field'],$n),$n['path']);
            $title=htmlspecialchars(achbotPromoGuideNodeLabel($node,true),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8')."\n".achbotPromoGuideMetricHelp(achbotPromoGuideMetricForNode($node))."\n".$title;
        }
        elseif (isset($fields[$n['field']]) && in_array($n['choice'],['fixed','percent','multiplier','unitcap','hours','days','number','exact','text'],true)) {
            $f=$n['field'];$choice=$n['choice'];
            // Keep the actual field and chosen representation visible when
            // the input prompt replaces the preceding card. Reuse the
            // catalog's unit/field labels; do not invent input limits.
            $context=match($choice) {
                'fixed'=>achbotMessage($f==='money'?'payment.promotions.wallet_fixed':'payment.promotions.guide_fixed'),
                'percent'=>achbotMessage($f==='money' && $d['mode']==='reward'?'payment.promotions.reward_percent':($f==='money' && $d['mode']==='topup'?'payment.promotions.wallet_percent':'payment.promotions.guide_percent')),
                'multiplier'=>achbotMessage('payment.promotions.guide_multiplier'),
                'unitcap'=>achbotMessage('payment.promotions.guide_cap'),
                'hours'=>achbotMessage('payment.promotions.guide_hours'),
                'days'=>achbotMessage('payment.promotions.guide_duration_days'),
                default=>''
            };
            if (in_array($choice,['hours','days'],true))
                $context.="\n".achbotMessage('payment.promotions.guide_relative_duration_help');
            if ($choice==='number' && (in_array($f,['min','cap','priority'],true) ||
                (in_array($f,['remaining','limit'],true) && in_array($d['mode'],['coupon','campaign'],true))))
                $title=achbotPromotionEditorPrompt($f,$d['mode']);
            if ($choice==='text' && $f!=='code') $title=achbotPromotionEditorPrompt($f,$d['mode']);
            $title=$fields[$f].($context!==''?"\n".$context:'')."\n".$title;
        }
        if (($coupon||$campaign) && $n['field']==='title') $title=achbotMessage($coupon?'payment.coupons.name_prompt':'payment.campaigns.name_prompt')."\n\n".achbotMessage($coupon?'payment.coupons.internal_name':'payment.campaigns.internal_name');
        if ($coupon && $n['field']==='code' && $n['choice']==='text')
            $title=achbotMessage('payment.coupons.code_prompt')."\n".achbotMessage('payment.promotions.guide_code_input');
        $back=match($n['choice']) {
            'pattern_row','pattern_max','pattern_every','pattern_cycle'=>'pattern_back',
            'search','numeric_ids','numeric_add','numeric_remove','numeric_replace'=>'searchback',
            'editvalue','audience_check'=>'tree',
            'advanced'=>'tree',
            'leafvalue','leafdays'=>'previous',
            default=>in_array($n['field'],['title','code','priority'],true)?'return':'previous'
        };
        $rows[]=achbotPromoGuideRow($e,achbotMessage($wallet?'payment.customer_groups.back':'legacy_buttons.back_button'),$back);
    } else throw new LogicException('promotion_guide_screen');
    return [$title,achbotPromotionKeyboard($rows)];
}

function achbotPromoGuideSetLeaf(array &$d,array &$n,array $leaf,int $now): void {
    achbotPromoGuideValidateNode($leaf,$n['field'],$now,$d);
    $root=achbotPromoGuideRoot($d,$n['field'],$n);$path=$n['path']??[];
    if (($n['operation']??'replace')==='add') {
        achbotConditionTreeAppendChild($root,$path,$leaf);
    } else {
        $previous=achbotPromoGuideNode($root,$path);
        if (isset($previous['negated'])) $leaf['negated']=true;
        achbotPromoGuideReplace($root,$path,$leaf);
    }
    achbotPromoGuideStoreRoot($d,$n['field'],$root,$n);
    $n=['screen'=>'tree','section'=>$n['section'],'field'=>$n['field'],'path'=>$path,'parent_pages'=>$n['parent_pages']??[],'after'=>($n['operation']??'replace')==='add'?($n['tree_after']??$n['after']??0):0]+array_intersect_key($n,['stages'=>true]);
}
function achbotPromoGuideMetricLeaf(string $metric): ?array {
    if (achbotPromoGuideCommercialType($metric)==='bool') return ['kind'=>$metric,'value'=>true];
    return match($metric) {
        'everyone'=>['kind'=>'everyone'],'agents'=>['kind'=>'agent','value'=>true],
        'nonagents'=>['kind'=>'agent','value'=>false],'trial'=>['kind'=>'trial_received'],
        'referred'=>['kind'=>'referred'],'abandoned'=>['kind'=>'abandoned_buy'],
        default=>null
    };
}
function achbotPromoGuideTypedLeaf(string $metric,string $op,int $v): array {
    if (achbotPromoGuideCommercialType($metric)!==null) return ['kind'=>$metric,'operator'=>$op,'value'=>$v];
    return match($metric) {
        'age'=>['kind'=>'registered','operator'=>$op,'days'=>$v],
        'wallet'=>['kind'=>'wallet','operator'=>$op,'amount'=>$v],
        'net'=>['kind'=>'net_spend','operator'=>$op,'amount'=>$v],
        default=>['kind'=>'history','metric'=>$metric,'operator'=>$op,'count'=>$v]
    };
}
function achbotPromoGuideDigits(string $value): string {
    return \AchBot\Presentation\Text\decimalDigits(trim($value));
}
function achbotPromoGuideHistoryScopes(string $mode): array {
    return ['activity'=>achbotMessage('payment.promotions.pattern_history_customer')]+
        ($mode==='topup'?[]:['subject_activity'=>achbotMessage('payment.promotions.pattern_history_subject'),
            'subject_topup_activity'=>achbotMessage('payment.promotions.pattern_history_anchor')]);
}
/** Returns whether business content changed; no write is performed here.
 * Caller commits the typed draft and navigation through the original
 * revision-bound actor/editor transaction, not an independent UI store. */
function achbotPromoGuideAction(mysqli $db,array &$e,string $action,int $now): bool {
    $d=&$e['draft'];$n=$e['guide']??['screen'=>'home'];$screen=$n['screen'];$write=false;
    $sections=achbotPromoGuideSections($d);$commercial=in_array($d['mode'],['coupon','campaign','gift','topup','reward'],true);
    if ($commercial && preg_match('/^contentpage_([0-9]+)$/D',$action,$m)) {
        if (!(($screen==='section' && in_array($n['section'],['scope','schedule','limits','copy','benefits'],true)) ||
            ($screen==='choice' && in_array($n['field'],['publictitle','publicdescription'],true)) ||
            ($screen==='scope' && $n['field']==='segments' && in_array($d['mode'],['gift','topup'],true))))
            throw new DomainException('promotion_editor_stale');
        $n['content_page']=achbotPromotionInputInt($m[1]);$e['guide']=$n;return false;
    }
    unset($n['content_page']);
    if ($screen==='pattern' && str_starts_with($action,'pattern_')) {
        $p=$d['config']['benefit_pattern']??null;
        if ($p===null&&$action==='pattern_presets'&&empty($n['presets'])&&achbotPromotionPatternPresets($d)) $n['presets']=true;
        elseif ($p===null&&$action==='pattern_presets_back'&&!empty($n['presets'])) unset($n['presets']);
        elseif ($p===null&&!empty($n['presets'])&&preg_match('/^pattern_preset_([a-z_]+)$/D',$action,$m)) {
            $d=achbotPromotionApplyPatternPreset($d,$m[1],$now);
            unset($n['presets']);$n['after']=0;$write=true;
        } elseif ($p===null&&empty($n['presets'])&&str_starts_with($action,'pattern_history_')&&isset(achbotPromoGuideHistoryScopes($d['mode'])[substr($action,16)])) {
            $kind=substr($action,16);
            $n=['screen'=>'rich_fact','section'=>'benefits','field'=>'pattern',
                'rich'=>achbotRichBenefitHistoryStart($d['mode'],$kind),'rich_return'=>'pattern'];
        } elseif ($p===null && empty($n['presets']) && preg_match('/^pattern_metric_([a-z]+)$/D',$action,$m)&&$m[1]!=='history'&&in_array($m[1],achbotBenefitPatternMetrics($d['mode']),true))
            $n=['screen'=>'input','section'=>'benefits','field'=>'pattern','choice'=>'pattern_row','pattern_metric'=>$m[1]];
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
                $n=['screen'=>'input','section'=>'benefits','field'=>'pattern','choice'=>$action];
            } elseif ($action==='pattern_history_edit'&&$p['metric']==='history') {
                $n=['screen'=>'rich_fact','section'=>'benefits','field'=>'pattern',
                    'rich'=>achbotRichBenefitHistoryStart($d['mode'],$p['history']['kind'],$p['history']),'rich_return'=>'pattern'];
            } elseif ($action==='pattern_add'||$action==='pattern_max')
                $n=['screen'=>'input','section'=>'benefits','field'=>'pattern','choice'=>$action==='pattern_add'?'pattern_row':'pattern_max','pattern_metric'=>$p['metric']];
            elseif (preg_match('/^pattern_(edit|remove)_([0-9]+)$/D',$action,$m) && isset($p['tiers'][$i=achbotPromotionInputInt($m[2])])) {
                if ($m[1]==='edit') $n=['screen'=>'input','section'=>'benefits','field'=>'pattern','choice'=>'pattern_row','pattern_metric'=>$p['metric'],'pattern_index'=>$i];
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
    if ($screen==='rich_fact') {
        if (!empty($e['numeric_user_ids'])) throw new DomainException('promotion_editor_stale');
        $result=achbotRichConditionAction($db,$n['rich'],$action,$now);
        if ($result==='commit'&&$n['field']==='pattern') {
            $basis=achbotRichConditionResult($n['rich']);
            $pattern=$d['config']['benefit_pattern']??null;
            $n=['screen'=>'pattern','section'=>'benefits','field'=>'pattern'];
            if ($pattern===null) $n=array_replace($n,['screen'=>'input','choice'=>'pattern_row','pattern_metric'=>'history','pattern_history'=>$basis]);
            else {
                if ($pattern['metric']!=='history') throw new DomainException('promotion_editor_stale');
                $pattern['history']=$basis;
                achbotBenefitPatternValidate($pattern,$d['mode'],$d['config']['routes']??[]);
                $d['config']['benefit_pattern']=$pattern;$write=true;
            }
        } elseif ($result==='commit') {achbotPromoGuideSetLeaf($d,$n,achbotRichConditionResult($n['rich']),$now);$write=true;}
        elseif ($result==='cancel') {$n['screen']=$n['rich_return'];unset($n['rich'],$n['rich_return']);}
        $e['guide']=$n;$e['field']=($n['screen']==='input'||($n['screen']==='rich_fact'&&achbotRichConditionInputStep($n['rich'])))?'guide':null;
        return $write&&empty($n['stages']);
    }
    if (in_array($d['mode'],['coupon','gift'],true) && $d['id']===null && $screen==='home' && $action==='section_code') {
        $n=['screen'=>'input','section'=>'code','field'=>'code','choice'=>'text'];
    } elseif ($commercial && $screen==='home' && in_array($action,['section_name','section_eligibility'],true)) {
        $n=$action==='section_name'?['screen'=>'input','section'=>'name','field'=>'title','choice'=>'text']:
            ['screen'=>'scope','section'=>'eligibility','field'=>'segments','after'=>0,'selection'=>achbotPromoGuideScopeIds($d,'segments')];
    } elseif ($commercial && $action==='return' && in_array($n['section']??null,['name','eligibility','code'],true)) $n=['screen'=>'home'];
    elseif ($commercial && $action==='confirm_selection' && in_array($screen,['scope','routes'],true) && array_key_exists('selection',$n)) {
        $ids=$n['selection'];if ($ids===[]&&$n['field']!=='campaignlink') throw new InvalidArgumentException('campaign_empty_selection');
        if ($screen==='routes') $d['config']['routes']=$ids;else achbotPromoGuideScopeSet($d,$n['field'],$ids);
        $n=$n['section']==='eligibility'?['screen'=>'home']:['screen'=>'section','section'=>$n['section']];$write=true;
    } elseif ($action==='searchback' && $screen==='input' && in_array($n['choice'],['search','numeric_ids','numeric_add','numeric_remove','numeric_replace'],true)) {$n['screen']=$n['return_screen'];unset($n['choice'],$n['return_screen']);}
    elseif ($action==='check_user' && in_array($screen,['tree','audience_check'],true) && empty($n['path']) && empty($e['numeric_user_ids']) && achbotPromoGuideConditionDomain($n['field'],$d)===null) {
        $n['screen']='input';$n['choice']='audience_check';
    }
    elseif ($screen==='audience_check' && preg_match('/^checkpage_([0-9]+)$/D',$action,$m)) $n['after']=achbotPromotionInputInt($m[1],0);
    elseif ($action==='home' && empty($n['stages'])) $n=['screen'=>'home'];
    elseif ($action==='return' && isset($n['section']) && empty($n['stages'])) $n=['screen'=>'section','section'=>$n['section']];
    elseif ($action==='tree' && isset($n['path'])) $n=['screen'=>'tree','section'=>$n['section'],'field'=>$n['field'],'path'=>$n['path'],'parent_pages'=>$n['parent_pages']??[],'after'=>$n['tree_after']??$n['after']??0]+array_intersect_key($n,['stages'=>true]);
    elseif ($action==='previous') {
        // Back changes navigation only. Preserve the original tree/path and
        // the pending parent choice; never commit a partially selected leaf.
        $base=array_intersect_key($n,array_flip(['section','field','path','operation','metric_category','parent_pages','after','tree_after','metric','operator','stages']));
        if (!empty($n['direct_edit']) && in_array($screen,['operators','statuses','leafscope','leafwindow','input','commercial_choice'],true)) {
            $n=array_intersect_key($base,array_flip(['section','field','path','parent_pages','after','tree_after','stages']))+['screen'=>'tree'];
            $n['after']=$n['tree_after']??$n['after']??0;unset($n['tree_after']);
        }
        elseif (in_array($screen,['operators','statuses','commercial_choice'],true) ||
            ($screen==='leafscope' && in_array($n['list_purpose']??null,['users','referrer'],true))) $n=$base+['screen'=>'metrics'];
        elseif ($screen==='leafwindow') {
            if (($n['pending_leaf']['kind']??null)==='abandoned_buy') $n=$base+['screen'=>'metrics'];
            else $n=$base+['screen'=>'input','choice'=>'leafvalue','metric'=>$n['metric'],'operator'=>$n['operator']];
        } elseif ($screen==='input' && $n['choice']==='leafvalue') $n=$base+['screen'=>achbotPromoGuideCommercialType($n['metric'])==='instant'?'metrics':'operators','metric'=>$n['metric']];
        elseif ($screen==='input' && $n['choice']==='leafdays') {
            if (($n['pending_leaf']['kind']??null)==='subscription') $n=$base+['screen'=>'statuses','metric'=>$n['metric']];
            else {$n['screen']='leafwindow';unset($n['choice']);}
        } elseif ($screen==='input' && !isset($n['path']) &&
            !in_array($n['choice'],['search','advanced'],true)) $n=['screen'=>'choice','section'=>$n['section'],'field'=>$n['field']];
        else throw new DomainException('promotion_editor_stale');
    }
    elseif ($screen==='home' && preg_match('/^section_([a-z]+)$/D',$action,$m) && isset($sections[$m[1]]))
        $n=['screen'=>'section','section'=>$m[1]];
    elseif ($screen==='section' && preg_match('/^field_([a-z]+)$/D',$action,$m) && in_array($m[1],$sections[$n['section']][1],true)) {
        $f=$m[1];$n['field']=$f;
        if ($f==='pattern') $n['screen']='pattern';
        elseif ($f==='stack' && $commercial) $n['screen']='choice';
        elseif ($f==='stack') {$d['config']['stack']=!$d['config']['stack'];$write=true;}
        elseif (in_array($f,['servers','plans','categories','segments','campaignlink'],true)) {$n['screen']='scope';$n['after']=0;}
        elseif ($f==='routes') $n['screen']='routes';
        elseif (in_array($f,['audience','definition','subject','transaction'],true)) {$n['screen']='tree';$n['path']=[];}
        elseif (in_array($f,['title','code','priority'],true)) {$n['screen']='input';$n['choice']=$f==='priority'?'number':'text';}
        else $n['screen']='choice';
        if ($commercial && in_array($n['screen'],['scope','routes'],true))
            $n['selection']=$f==='routes'?$d['config']['routes']:achbotPromoGuideScopeIds($d,$f);
    } elseif (in_array($screen,['scope','routes','leafscope'],true)) {
        $leaf=$screen==='leafscope';
        $f=$leaf?$n['list_field']:$n['field'];$routes=$screen==='routes';
        $pending=$commercial && array_key_exists('selection',$n);
        $ids=$pending?$n['selection']:($leaf?($n['leaf_ids']??[]):($routes?$d['config']['routes']:achbotPromoGuideScopeIds($d,$f)));
        if (preg_match('/^toggle_([a-z_0-9]+)$/D',$action,$m)) {
            $value=$routes?$m[1]:achbotPromotionInputInt($m[1],1);
            if ($routes) {
                $valid=achbotPromoGuideRoutes();if ($d['mode']==='coupon') unset($valid['auto_renew']);
                if (!isset($valid[$value])) throw new InvalidArgumentException('promotion_routes');
            } else {
                [$table,$key,,$where]=achbotPromoGuideListSpec($f);
                if (!achbotProviderRow($db,"SELECT $key FROM $table WHERE $key=? AND ($where)",'i',[$value]) &&
                    !in_array($value,$ids??[],true)) throw new DomainException('promotion_target_unavailable');
            }
            $ids=$ids??[];
            $ids=in_array($value,$ids,true)?array_values(array_filter($ids,fn($id)=>$id!==$value)):array_merge($ids,[$value]);
            if (($f==='campaignlink'||($leaf && ($n['single']??false))) && in_array($value,$ids,true)) $ids=[$value];
            if ($f==='campaignlink'&&!$ids) $ids=null;
            if ($ids!==null&&!$routes && !($leaf && ($n['list_purpose']??null)==='users')) sort($ids,SORT_NUMERIC);
            if ($pending) $n['selection']=$ids;
            elseif ($leaf) $n['leaf_ids']=$ids;
            else {
                if ($routes) $d['config']['routes']=$ids;else achbotPromoGuideScopeSet($d,$f,$ids);
                $write=true;
            }
        } elseif (in_array($action,['all','none'],true)) {
            if ($pending) $n['selection']=$action==='none'?[]:($routes?array_values(array_diff(array_keys(achbotPromoGuideRoutes()),$d['mode']==='coupon'?['auto_renew']:[])):null);
            elseif ($leaf) $n['leaf_ids']=[];else {
                if ($routes) {$r=array_keys(achbotPromoGuideRoutes());if ($d['mode']==='coupon') $r=array_values(array_diff($r,['auto_renew']));$d['config']['routes']=$action==='all'?$r:[];}
                else achbotPromoGuideScopeSet($d,$f,$action==='all'?null:[]);
                $write=true;
            }
            $n['after']=0;$n['page_history']=[];
        } elseif (!$routes && preg_match('/^page_([0-9]+)$/D',$action,$m)) {
            $next=achbotPromotionInputInt($m[1]);
            if ($next===0) $n['page_history']=[];else $n['page_history'][]=$n['after']??0;
            $n['after']=$next;
        } elseif (!$routes && $action==='page_previous' && !empty($n['page_history'])) $n['after']=array_pop($n['page_history']);
        elseif (!$routes && in_array($action,['selected','browse_users','user_summary','clear_search'],true)) {
            if ($action==='selected') {
                $n['selected']=($n['user_list']??null)==='summary'||!($n['selected']??false);
                if (($n['list_purpose']??null)==='users') $n['user_list']=$n['selected']?'selected':'all';
            } elseif ($action==='browse_users') {$n['user_list']='all';$n['selected']=false;}
            elseif ($action==='user_summary') {$n['user_list']='summary';$n['selected']=false;$n['query']='';}
            else $n['query']='';
            $n['after']=0;$n['page_history']=[];
        } elseif (!$routes && $action==='search') {
            $n['return_screen']=$screen;$n['screen']='input';$n['choice']='search';
        }
        elseif ($leaf && ($n['list_purpose']??null)==='users' && in_array($action,['numeric_ids','numeric_add','numeric_remove','numeric_replace'],true)) {
            $n['return_screen']=$screen;$n['screen']='input';$n['choice']=$action;
        }
        elseif ($leaf && $action==='leafdone') {
            $ids=$n['leaf_ids']??[];$purpose=$n['list_purpose']??'users';
            if ($purpose==='users') {$new=['kind'=>'users','ids'=>achbotAudienceIds($ids)];achbotPromoGuideSetLeaf($d,$n,$new,$now);}
            elseif ($purpose==='referrer') {$new=['kind'=>'referred'];if ($ids) $new['referrer']=$ids[0];achbotPromoGuideSetLeaf($d,$n,$new,$now);}
            else {
                $root=achbotPromoGuideRoot($d,$n['field'],$n);$node=achbotPromoGuideNode($root,$n['path']);
                if ($ids) $node['scope'][$f]=achbotAudienceIds($ids);else unset($node['scope'][$f]);
                if (empty($node['scope'])) unset($node['scope']);
                achbotAudienceValidate($node,$now);achbotPromoGuideReplace($root,$n['path'],$node);achbotPromoGuideStoreRoot($d,$n['field'],$root,$n);
                $n=['screen'=>'tree','section'=>$n['section'],'field'=>$n['field'],'path'=>$n['path'],'parent_pages'=>$n['parent_pages']??[],'after'=>$n['tree_after']??0]+array_intersect_key($n,['stages'=>true]);
            }
            $write=true;
        } else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='choice' && preg_match('/^choose_([a-z]+)$/D',$action,$m)) {
        $f=$n['field'];$v=$m[1];
        $allowed=match($f) {
            'rewarddelivery'=>['full','item'],'stack'=>['yes','no'],'money'=>['fixed','percent','zero'],'volume','days'=>['fixed','percent','multiplier','zero','unitcap','uncap'],
            'start'=>['now','exact'],'end'=>['exact','hours','days','unlimited'],'remaining','limit','subjectlimit'=>['number','unlimited'],
            'min','cap'=>['number','zero'],'publictitle','publicdescription'=>['text','clear'],default=>[]
        };
        if ($f==='money' && in_array($d['mode'],['gift','topup','reward'],true)) $allowed=$d['mode']==='gift'?['fixed']:['fixed','percent'];
        if (!in_array($v,$allowed,true)) throw new DomainException('promotion_editor_stale');
        if ($f==='rewarddelivery'||($f==='stack' && $commercial)) {
            $d=achbotPromotionEditorApply($d,$f,$v,$now);$n=['screen'=>'section','section'=>$n['section']];$write=true;
        } elseif (in_array($v,['zero','now','unlimited','clear','uncap'],true)) {
            if ($v==='uncap') unset($d['config'][$f]['cap']);
            else $d=achbotPromotionEditorApply($d,$f,match($v){'zero'=>'0','now'=>'now','clear'=>'-','unlimited'=>$f==='end'?'none':'-1'},$now);
            $n=['screen'=>'section','section'=>$n['section']];$write=true;
        } else {
            if ($v==='unitcap' && !isset($d['config'][$f])) throw new DomainException('promotion_unit_effect');
            $n['screen']='input';$n['choice']=$v;
        }
    } elseif ($screen==='tree') {
        if (isset($n['tree_after'])) {$n['after']=$n['tree_after'];unset($n['tree_after']);}
        $root=achbotPromoGuideRoot($d,$n['field'],$n);$path=$n['path'];$node=achbotPromoGuideNode($root,$path);
        $stageRoot=!$path && !empty($n['stages']);
        if ($stageRoot && in_array($action,['confirm_group','cancel_group'],true)) {
            if ($action==='confirm_group') achbotPromoGuideValidateNode($node,$n['field'],$now,$d);
            achbotConditionTreeEndStage($n,'after');
            if ($action==='confirm_group') {
                $root=achbotPromoGuideRoot($d,$n['field'],$n);
                achbotConditionTreeAppendChild($root,$n['path'],$node);
                achbotPromoGuideStoreRoot($d,$n['field'],$root,$n);$write=true;
            }
        } elseif (preg_match('/^child_([0-9]+)$/D',$action,$m) && isset($node['conditions'][(int)$m[1]])) {achbotConditionTreeEnter($n,$node,(int)$m[1],'after');}
        elseif (preg_match('/^treepage_([0-9]+)$/D',$action,$m)) $n['after']=(int)$m[1];
        elseif ($action==='parent' && $path) {achbotConditionTreeLeave($n,'after');}
        elseif ($action==='combination' || in_array($action,['group_all','group_any'],true)) {
            $node=$action==='combination'?achbotConditionTreeToggleCombination($node):
                achbotConditionTreeMakeGroup($node,substr($action,6),!$path && !$stageRoot &&
                    ($n['field']==='audience' && !array_key_exists('audience',$d['config']??[]) ||
                     achbotPromoGuideConditionDomain($n['field'],$d)!==null && !isset($d['config'][$n['field'].'_conditions'])));
            achbotPromoGuideReplace($root,$path,$node);achbotPromoGuideStoreRoot($d,$n['field'],$root,$n);$write=true;
        } elseif ($action==='negation' && empty($e['numeric_user_ids']) && (!isset($node['conditions']) || $node['conditions'])) {
            $node=achbotConditionTreeToggleNegation($node);
            achbotPromoGuideReplace($root,$path,$node);achbotPromoGuideStoreRoot($d,$n['field'],$root,$n);$write=true;
        } elseif ($action==='subgroup' && isset($node['conditions'])) {
            $n['screen']='group_choice';
        } elseif ($action==='remove' && $path) {
            $i=array_pop($path);$p=achbotPromoGuideNode($root,$path);$p=achbotConditionTreeRemoveChild($p,$i);
            achbotPromoGuideReplace($root,$path,$p);achbotPromoGuideStoreRoot($d,$n['field'],$root,$n);$n['path']=$path;$previous=!empty($n['parent_pages'])?array_pop($n['parent_pages']):0;$n['after']=min($previous,max(0,intdiv(max(0,count($p['conditions'])-1),20)*20));$write=true;
        } elseif ($action==='edit_rich'&&empty($e['numeric_user_ids'])&&(in_array($node['kind'],['subject_activity','subject_topup_activity'],true)||achbotAudienceRichConditionKind($node['kind']))) {
            $n['operation']='replace';$n['rich']=in_array($node['kind'],['subject_activity','subject_topup_activity'],true)?achbotRichSubjectActivityStart($node):achbotRichConditionStart($node['kind'],$node);$n['rich_return']='tree';$n['screen']='rich_fact';
        } elseif (in_array($action,['edit_selection','edit_operator','edit_value','edit_window','edit_status'],true)&&!achbotAudienceRichConditionKind($node['kind'])) {
            $n['operation']='replace';$n['direct_edit']=true;
            if ($action==='edit_selection' && in_array($node['kind'],['users','referred'],true))
                achbotPromoGuideUserSelection($n,$node,$node['kind']);
            elseif ($action==='edit_selection' && in_array(achbotPromoGuideCommercialType($node['kind']),['methods','networks'],true)) {
                $n['metric']=$node['kind'];$n['choice_ids']=$node['value'];$n['screen']='commercial_choice';
            }
            elseif ($action==='edit_operator' && isset($node['operator'])) $n['screen']='operators';
            elseif ($action==='edit_value' && (achbotPromoGuideLeafValueKey($node)!==null ||
                ($node['kind']==='subscription' && $node['status']==='expiring'))) {$n['screen']='input';$n['choice']='editvalue';}
            elseif ($action==='edit_window' && achbotPromoGuideLeafHasWindow($node)) {$n['pending_leaf']=$node;$n['screen']='leafwindow';}
            elseif ($action==='edit_status' && $node['kind']==='subscription') $n['screen']='statuses';
            else throw new DomainException('promotion_editor_stale');
        } elseif ($action==='metric_add' || ($action==='metric_replace' && !$stageRoot)) {
            if ($action==='metric_add' && !isset($node['conditions'])) throw new DomainException('promotion_editor_stale');
            $n['screen']='metrics';$n['operation']=$action==='metric_add'?'add':'replace';unset($n['metric_category'],$n['direct_edit']);
        } elseif ($action==='advanced_'.$n['field'] && !$path && !$stageRoot) {$n['screen']='input';$n['choice']='advanced';}
        elseif (preg_match('/^nodescope_(servers|categories|plans)$/D',$action,$m) && $node['kind']==='subscription') {
            $n['tree_after']=$n['after']??0;$n['screen']='leafscope';$n['list_field']=$m[1];$n['list_purpose']='subscription';$n['leaf_ids']=$node['scope'][$m[1]]??[];$n['after']=0;$n['query']='';$n['selected']=false;$n['page_history']=[];
        } else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='group_choice' && in_array($action,['newgroup_all','newgroup_any'],true)) {
        $root=achbotPromoGuideRoot($d,$n['field'],$n);$path=$n['path'];$node=achbotPromoGuideNode($root,$path);
        if (!isset($node['conditions'])) throw new DomainException('promotion_editor_stale');
        achbotConditionTreeBeginStage($n,['kind'=>substr($action,9),'conditions'=>[]],null,'after');$n['screen']='tree';
    } elseif ($screen==='metrics' && preg_match('/^metric_category_([a-z]+)$/D',$action,$m) && isset(achbotPromoGuideMetricCategories(empty($e['numeric_user_ids']),achbotPromoGuideConditionDomain($n['field'],$d))[$m[1]])) {
        $n['metric_category']=$m[1];
    } elseif ($screen==='metrics' && $action==='metric_categories') unset($n['metric_category']);
    elseif ($screen==='metrics' && preg_match('/^pick_([a-z_]+)$/D',$action,$m) && isset(achbotPromoGuideMetrics(achbotPromoGuideConditionDomain($n['field'],$d))[$m[1]])) {
        $metric=$m[1];$n['metric']=$metric;
        if (in_array($metric,['subject_activity','subject_topup_activity'],true)||achbotAudienceRichConditionKind($metric)) {
            if (!empty($e['numeric_user_ids'])) throw new DomainException('promotion_editor_stale');
            $n['rich']=in_array($metric,['subject_activity','subject_topup_activity'],true)?achbotRichSubjectActivityStart(null,$metric):achbotRichConditionStart($metric);$n['rich_return']='metrics';$n['screen']='rich_fact';
        } elseif ($metric==='users'||$metric==='referred') {
            $node=$n['operation']==='replace'?achbotPromoGuideNode(achbotPromoGuideRoot($d,$n['field'],$n),$n['path']):[];
            achbotPromoGuideUserSelection($n,($node['kind']??null)===$metric?$node:[],$metric);
        } elseif ($metric==='subscription') $n['screen']='statuses';
        elseif ($metric==='abandoned') {$n['pending_leaf']=['kind'=>'abandoned_buy'];$n['screen']='leafwindow';}
        elseif (($leaf=achbotPromoGuideMetricLeaf($metric))!==null) {achbotPromoGuideSetLeaf($d,$n,$leaf,$now);$write=true;}
        elseif (in_array(achbotPromoGuideCommercialType($metric),['methods','networks'],true)) {
            $node=$n['operation']==='replace'?achbotPromoGuideNode(achbotPromoGuideRoot($d,$n['field'],$n),$n['path']):[];
            $n['choice_ids']=($node['kind']??null)===$metric?$node['value']:[];
            $n['screen']='commercial_choice';
        }
        elseif (achbotPromoGuideCommercialType($metric)==='instant') {unset($n['operator']);$n['screen']='input';$n['choice']='leafvalue';}
        else $n['screen']='operators';
    } elseif ($screen==='commercial_choice') {
        $field=achbotPromoGuideCommercialType($n['metric']);
        if ($action==='commercial_confirm' && $n['choice_ids']) {
            achbotPromoGuideSetLeaf($d,$n,['kind'=>$n['metric'],'value'=>$n['choice_ids']],$now);$write=true;
        } elseif (str_starts_with($action,'commercial_toggle_')) {
            $n['choice_ids']=achbotRichPaymentScopeToggle($field,$n['choice_ids'],substr($action,strlen('commercial_toggle_')),achbotPromoGuideConditionDomain($n['field'],$d)==='topup');
        } else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='operators' && preg_match('/^pick_([a-z_]+)$/D',$action,$m) && isset(achbotPromoGuideOps()[$m[1]])) {
        if (!empty($n['direct_edit'])) {
            $node=achbotPromoGuideNode(achbotPromoGuideRoot($d,$n['field'],$n),$n['path']);
            if (!isset($node['operator'])) throw new DomainException('promotion_editor_stale');
            $node['operator']=$m[1];if (achbotPromoGuideCommercialType($node['kind'])!==null) unset($node['upper']);achbotPromoGuideSetLeaf($d,$n,$node,$now);$write=true;
        } else {$n['operator']=$m[1];$n['screen']='input';$n['choice']='leafvalue';}
    } elseif ($screen==='statuses' && preg_match('/^pick_([a-z_]+)$/D',$action,$m) && isset(achbotPromoGuideStatuses()[$m[1]])) {
        $leaf=['kind'=>'subscription','status'=>$m[1]];
        if ($n['operation']==='replace') {
            $current=achbotPromoGuideNode(achbotPromoGuideRoot($d,$n['field'],$n),$n['path']);
            if ($current['kind']==='subscription' && isset($current['scope'])) $leaf['scope']=$current['scope'];
        }
        if ($m[1]==='expiring') {$n['pending_leaf']=$leaf;$n['screen']='input';$n['choice']='leafdays';}
        else {achbotPromoGuideSetLeaf($d,$n,$leaf,$now);$write=true;}
    } elseif ($screen==='leafwindow' && in_array($action,['pick_all','pick_days'],true)) {
        if ($action==='pick_all') {
            $leaf=$n['pending_leaf'];unset($leaf['days']);
            achbotPromoGuideSetLeaf($d,$n,$leaf,$now);$write=true;
        }
        else {$n['screen']='input';$n['choice']='leafdays';}
    } else throw new DomainException('promotion_editor_stale');
    $e['guide']=$n;$e['field']=$n['screen']==='input'?'guide':null;return $write && empty($n['stages']);
}
/** Shared numeric-ID batch editing. Selection changes never delete users. */
function achbotPromoGuideParseUserSelection(array $ids,string $choice,string $v): array {
    if (!in_array($choice,['numeric_ids','numeric_add','numeric_remove','numeric_replace'],true))
        throw new InvalidArgumentException('promotion_user_ids');
    $ids=$choice==='numeric_replace'?[]:$ids;
    $tokens=preg_split('/[\\s,\x{060C}]+/u',trim(\AchBot\Presentation\Text\copiedNumericRuns($v)));
    if (!$tokens || $tokens===['']) throw new InvalidArgumentException('promotion_user_ids');
    foreach ($tokens as $token) {
            if (!preg_match('/\A([+-]?)([1-9][0-9]*)\z/D',$token,$m))
                throw new InvalidArgumentException('promotion_user_ids');
            $id=achbotPromotionInputInt($m[2],1);
            if ($choice!=='numeric_ids' && $m[1]!=='') throw new InvalidArgumentException('promotion_user_ids');
            if ($choice==='numeric_remove' || $m[1]==='-') $ids=array_values(array_filter($ids,static fn($v)=>$v!==$id));
            elseif (!in_array($id,$ids,true)) $ids[]=$id;
    }
    return $ids;
}
function achbotPromoGuideInput(array &$e,string $text,int $now): bool {
    $d=&$e['draft'];$n=$e['guide']??null;
    if ($n&&$n['screen']==='rich_fact'&&empty($e['numeric_user_ids'])&&achbotRichConditionInputStep($n['rich'])) {
        achbotRichConditionInput($n['rich'],$text,$now);$e['guide']=$n;$e['field']=null;return false;
    }
    if (!$n || $n['screen']!=='input') throw new DomainException('promotion_editor_stale');
    $f=$n['field'];$choice=$n['choice'];$v=$choice==='search'?trim($text):achbotPromoGuideDigits($text);$write=false;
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
        $p=$d['config']['benefit_pattern']??['kind'=>'tiers','metric'=>$n['pattern_metric'],'tiers'=>[]];
        if ($p['metric']!==$n['pattern_metric']) throw new DomainException('promotion_editor_stale');
        if (isset($n['pattern_history'])&&$p['metric']==='history'&&!isset($p['history'])) $p['history']=$n['pattern_history'];
        if ($choice==='pattern_max') $p['maximum']=achbotBenefitPatternThresholdInput($v,$p['metric']);
        else {
            $row=achbotBenefitPatternRowInput($v,$p['metric'],$d['mode']);
            if (isset($n['pattern_index'])) {
                if (!isset($p['tiers'][$n['pattern_index']])) throw new DomainException('promotion_editor_stale');
                $p['tiers'][$n['pattern_index']]=$row;
            } else $p['tiers'][]=$row;
            usort($p['tiers'],static fn($a,$b)=>$a['threshold']<=>$b['threshold']);
        }
        achbotBenefitPatternValidate($p,$d['mode'],$d['config']['routes']??[]);
        $d['config']['benefit_pattern']=$p;$e['guide']=['screen'=>'pattern','section'=>'benefits','field'=>'pattern'];$e['field']=null;return true;
    }
    if ($choice==='audience_check' && empty($e['numeric_user_ids'])) {
        $n['check_uid']=achbotPromotionInputInt(\AchBot\Presentation\Text\copiedNumericRuns($v),1);$n['screen']='audience_check';$n['tree_after']=$n['tree_after']??$n['after']??0;$n['after']=0;unset($n['choice']);
    } elseif ($choice==='search') {
        if ($v==='' || !mb_check_encoding($v,'UTF-8')) throw new InvalidArgumentException('promotion_search');
        if (($n['user_list']??null)==='summary') {$n['user_list']='all';$n['selected']=false;}
        $n['query']=$v;$n['after']=0;$n['page_history']=[];$n['screen']=$n['return_screen'];unset($n['choice'],$n['return_screen']);
    } elseif (in_array($choice,['numeric_ids','numeric_add','numeric_remove','numeric_replace'],true) && ($n['list_purpose']??null)==='users') {
        $ids=achbotPromoGuideParseUserSelection($n['leaf_ids']??[],$choice,$v);
        $n['leaf_ids']=$ids;$n['screen']='leafscope';$n['after']=0;$n['page_history']=[];
        unset($n['choice'],$n['return_screen']);
    } elseif ($choice==='editvalue') {
        $leaf=achbotPromoGuideNode(achbotPromoGuideRoot($d,$f,$n),$n['path']);
        $key=achbotPromoGuideLeafValueKey($leaf)??($leaf['kind']==='subscription' && $leaf['status']==='expiring'?'days':null);
        if ($key===null) throw new DomainException('promotion_editor_stale');
        $leaf[$key]=achbotPromoGuideCommercialType($leaf['kind'])!==null?achbotPromoGuideCommercialInput($leaf['kind'],$v,$now):
            achbotPromotionInputInt($v,$leaf['kind']==='wallet'?-2147483648:($leaf['kind']==='subscription'?1:0));
        achbotPromoGuideSetLeaf($d,$n,$leaf,$now);$write=true;
    } elseif ($choice==='leafvalue') {
        $type=achbotPromoGuideCommercialType($n['metric']);
        $value=$type!==null?achbotPromoGuideCommercialInput($n['metric'],$v,$now):achbotPromotionInputInt($v,$n['metric']==='wallet'?-2147483648:0);
        $leaf=$type==='instant'?['kind'=>$n['metric'],'value'=>$value]:achbotPromoGuideTypedLeaf($n['metric'],$n['operator'],$value);
        if (in_array($leaf['kind'],['history','net_spend'],true)) {$n['pending_leaf']=$leaf;$n['screen']='leafwindow';}
        else {achbotPromoGuideSetLeaf($d,$n,$leaf,$now);$write=true;}
    } elseif ($choice==='leafdays') {
        $leaf=$n['pending_leaf'];$leaf['days']=achbotPromotionInputInt($v,1,intdiv(PHP_INT_MAX,86400));
        achbotPromoGuideSetLeaf($d,$n,$leaf,$now);$write=true;
    } else {
        if ($choice==='unitcap') {
            if (!isset($d['config'][$f])) throw new DomainException('promotion_unit_effect');
            $d['config'][$f]['cap']=achbotPromotionInputInt($v,1);
        } else {
            if ($choice==='fixed' && in_array($f,['money','volume','days'],true)) achbotPromotionInputInt($v,0);
            $value=match($choice){'text'=>$text,'percent'=>$v.'%','multiplier'=>$v.'x','hours'=>$v.'h','days'=>$v.'d',default=>$v};
            $cap=$d['config'][$f]['cap']??null;
            if (in_array($f,['volume','days'],true) && $cap!==null && in_array($choice,['fixed','percent','multiplier'],true)) $value.=' '.$cap;
            $d=achbotPromotionEditorApply($d,$f,$value,$now);
        }
        $n=(in_array($d['mode'],['coupon','campaign','gift','topup','reward'],true) && $f==='title'||in_array($d['mode'],['coupon','gift'],true)&&$f==='code')?['screen'=>'home']:
            ($choice==='advanced'?['screen'=>'tree','section'=>$n['section'],'field'=>$f,'path'=>[]]:['screen'=>'section','section'=>$n['section']]);
        $write=true;
    }
    $e['guide']=$n;$e['field']=$n['screen']==='input'?'guide':null;return $write && empty($n['stages']);
}
