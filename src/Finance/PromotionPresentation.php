<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../../messages/loader.php';

/** One presentation vocabulary for supported modes. No eligibility or
 * persistence decisions belong here. Existing domain validators own terms. */
function achbotPromotionSectionHeading(string $mode,string $section,bool $preview=false): string {
    $wallet=in_array($mode,['gift','topup'],true);$coupon=$mode==='coupon';$reward=$mode==='reward';
    return achbotMessage(match($section) {
        'code'=>$mode==='gift'?'payment.promotions.guide_gift_code':'payment.coupons.code_change',
        'name'=>$coupon?'payment.coupons.name_change':'payment.campaigns.name',
        'copy'=>$preview&&!$wallet?'payment.campaigns.preview_copy':'payment.campaigns.copy',
        'benefits'=>match($mode) {
            'gift'=>'payment.promotions.wallet_benefits','topup'=>'payment.promotions.wallet_topup_benefits',
            'reward'=>'payment.promotions.reward_benefits',
            'coupon'=>$preview?'payment.coupons.preview_benefits':'payment.coupons.benefits',
            default=>$preview?'payment.campaigns.preview_benefits':'payment.campaigns.benefits'
        },
        'eligibility'=>$preview&&!$wallet?'payment.campaigns.preview_eligibility':'payment.campaigns.eligibility',
        'subject'=>'payment.promotions.commercial_subject',
        'transaction'=>'payment.promotions.commercial_transaction',
        'scope'=>$mode==='segment'?'payment.promotions.guide_scope':($preview?'payment.campaigns.preview_scope':'payment.campaigns.scope'),
        'link'=>'payment.promotions.campaign_link',
        'schedule'=>$wallet||$reward?'payment.promotions.guide_schedule':($preview?'payment.campaigns.preview_schedule':($coupon?'payment.coupons.schedule':'payment.campaigns.schedule')),
        'limits'=>match($mode) {
            'gift'=>'payment.promotions.wallet_limits','topup'=>'payment.promotions.wallet_topup_limits',
            'coupon'=>$preview?'payment.campaigns.preview_limits':'payment.coupons.limits',
            'reward'=>'payment.promotions.reward_limits',
            default=>$preview?'payment.campaigns.preview_limits':'payment.campaigns.limits'
        },
        'identity'=>'payment.promotions.guide_identity',
        default=>throw new LogicException('promotion_section')
    });
}
/** The same field roster feeds navigation, editable-field authorization
 * and complete approval projection. Suppressed simple benefits remain
 * valid authoring fields; selecting tiers never erases their stored terms. */
function achbotPromoGuideSections(array $d,bool $allFields=false): array {
    $mode=$d['mode'];$wallet=in_array($mode,['gift','topup'],true);
    if ($mode==='segment') $groups=['identity'=>['title'],'scope'=>['definition']];
    else {
        if (!in_array($mode,['coupon','campaign','reward','gift','topup'],true)) throw new LogicException('promotion_editor_kind');
        $groups=[];
        if (in_array($mode,['coupon','gift'],true)&&$d['id']===null) $groups['code']=['code'];
        $groups['name']=['title'];
        if (!$wallet) $groups['copy']=['publictitle','publicdescription'];
        $benefits=match($mode) {
            'gift'=>['money'],'topup'=>['money','min','cap','pattern'],'reward'=>['money','pattern','rewarddelivery'],
            default=>['money','volume','days','pattern']
        };
        if (!$allFields&&isset($d['config']['benefit_pattern'])) $benefits=array_values(array_diff($benefits,['money','volume','days']));
        // Keep the previous top-up order when a tier is selected.
        if (!$allFields&&$mode==='topup'&&isset($d['config']['benefit_pattern'])) $benefits=['pattern','min','cap'];
        $groups['benefits']=$benefits;
        $groups['eligibility']=['segments'];
        if (!$wallet) $groups['subject']=['subject'];
        if ($mode!=='gift') $groups['transaction']=['transaction'];
        if (!$wallet) $groups['scope']=['routes','servers','categories','plans'];
        if ($mode!=='campaign') $groups['link']=['campaignlink'];
        $groups['schedule']=['start','end'];
        $groups['limits']=match($mode) {
            'gift'=>['remaining','limit'],'topup'=>['remaining','limit','priority'],
            'coupon'=>['remaining','limit','subjectlimit','min','cap','stack'],
            default=>['remaining','limit','subjectlimit','min','cap','priority','stack']
        };
    }
    foreach ($groups as $key=>&$fields) $fields=[achbotPromotionSectionHeading($mode,$key),$fields];
    unset($fields);
    return $groups;
}
function achbotPromotionEditorFields(string $mode,bool $newCoupon=false): array {
    $keys=[];
    foreach (achbotPromoGuideSections(['mode'=>$mode,'id'=>$newCoupon?null:1,'config'=>[]],true) as [,$fields])
        array_push($keys,...$fields);
    $out=[];
    foreach ($keys as $f) $out[$f]=achbotMessage(match($f) {
        'code'=>$mode==='gift'?'payment.promotions.guide_gift_code':'payment.promotions.guide_code',
        'money'=>match($mode){'gift'=>'payment.promotions.wallet_gift_amount','topup'=>'payment.promotions.wallet_bonus_amount','reward'=>'payment.promotions.reward_amount',default=>'payment.promotions.money'},
        'min'=>match($mode){'topup'=>'payment.promotions.wallet_min','reward'=>'payment.promotions.reward_min',default=>'payment.promotions.min'},
        'cap'=>in_array($mode,['reward','topup'],true)?'payment.promotions.wallet_cap':'payment.promotions.cap',
        'subject'=>'payment.promotions.commercial_subject','transaction'=>'payment.promotions.commercial_transaction',
        'publictitle'=>'payment.promotions.public_title','publicdescription'=>'payment.promotions.public_description',
        'pattern'=>'payment.promotions.benefit_pattern','subjectlimit'=>'payment.promotions.subject_limit',
        'rewarddelivery'=>'payment.promotions.reward_delivery','campaignlink'=>'payment.promotions.campaign_link',
        'definition'=>'payment.promotions.audience',
        'title'=>'payment.promotions.title','start'=>'payment.promotions.start','end'=>'payment.promotions.end',
        'remaining'=>'payment.promotions.remaining','limit'=>'payment.promotions.limit',
        'volume'=>'payment.promotions.volume','days'=>'payment.promotions.days','priority'=>'payment.promotions.priority',
        'routes'=>'payment.promotions.routes','stack'=>'payment.promotions.stack','servers'=>'payment.promotions.servers',
        'categories'=>'payment.promotions.categories','plans'=>'payment.promotions.plans','segments'=>'payment.promotions.segments',
        default=>throw new LogicException('promotion_field')
    });
    return $out;
}
/** Group only navigation. Every previously available field remains
 * reachable through its original typed editor and revision-bound action. */
function achbotPromotionGuideGroups(array $sections): array {
    $groups=[
        'conditions'=>[achbotMessage('payment.promotions.editor_conditions'),['eligibility','subject','transaction','scope']],
        'timing'=>[achbotMessage('payment.promotions.editor_timing'),['schedule','limits']],
        'advanced'=>[achbotMessage('payment.promotions.editor_advanced'),['name','code','copy','link']]
    ];
    foreach ($groups as $key=>&$g) {
        $g[1]=array_values(array_intersect($g[1],array_keys($sections)));
        if (!$g[1]) unset($groups[$key]);
    }
    unset($g);
    return $groups;
}
function achbotPromotionEditorPreviewLabel(array $d): string {
    return achbotMessage(match($d['mode']) {
        'campaign'=>$d['id']===null?'payment.campaigns.preview_create':'payment.campaigns.preview_edit',
        'coupon'=>$d['id']===null?'payment.coupons.preview_create':'payment.coupons.preview_edit',
        'reward'=>$d['id']===null?'payment.promotions.reward_preview_create':'payment.promotions.reward_preview_edit',
        default=>'payment.promotions.preview'
    });
}
function achbotPromotionDurationLabel(int $seconds): string {
    $parts=[];
    foreach ([86400,3600,60,1] as $scale) {
        $value=intdiv($seconds,$scale);$seconds%=$scale;
        if ($value>0) $parts[]=achbotMessage(match($scale){86400=>'payment.promotions.duration_days',3600=>'payment.promotions.duration_hours',60=>'payment.promotions.duration_minutes',default=>'payment.promotions.rich_seconds'},['value'=>number_format($value)]);
    }
    return $parts?implode(achbotMessage('payment.promotions.guide_separator'),$parts):achbotMessage('payment.promotions.rich_seconds',['value'=>'0']);
}
