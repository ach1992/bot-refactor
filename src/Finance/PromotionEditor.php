<?php
declare(strict_types=1);
require_once __DIR__.'/../Presentation/Text.php';
require_once __DIR__.'/../Presentation/ConditionTree.php';
require_once __DIR__.'/../Presentation/AdminRich.php';
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionAdministration.php';
require_once __DIR__.'/../../messages/loader.php';

/** A consumed allowance input cannot become a command for any later
 * discount editor. Keep this check under the existing actor lock, even
 * when the later editor writes a different field or rule. */
function achbotDiscountRequireFreshInputLocked(mysqli $db,int $actor,$update): ?string {
    if (isset($update->callback_query)) return null;
    $message=\AchBot\Telegram\Conversation\source($update,$actor,false);
    if (!$message) throw new DomainException('discount_editor_target_changed');
    $input=hash('sha256',achbotServiceJson(['discount_admin_input',$actor,$message->message_id]));
    if (achbotProviderRow($db,'SELECT id FROM discount_allowance_adjustments WHERE input_ref=?','s',[$input]))
        throw new DomainException('discount_editor_already_consumed');
    return $input;
}
function achbotPromotionInputInt(string $v,int $min=0,int $max=PHP_INT_MAX): int {
    $n=preg_match('/\A(?:0|-?[1-9][0-9]*)\z/D',$v)?filter_var($v,FILTER_VALIDATE_INT,['options'=>['min_range'=>$min,'max_range'=>$max]]):false;
    if ($n===false) throw new InvalidArgumentException('promotion_integer');
    return $n;
}
function achbotPromotionInputIds(string $v): array {
    return achbotAudienceIds(array_map(static fn($n)=>achbotPromotionInputInt(trim($n),1),explode(',',$v)));
}
function achbotPromotionInputTime(string $v,int $now): int {
    if ($v==='now') return $now;
    $zone=new DateTimeZone('Asia/Tehran');
    $d=DateTimeImmutable::createFromFormat('!Y-m-d H:i',$v,$zone);
    if (!$d || $d->format('Y-m-d H:i')!==$v || $d->getTimestamp()<0)
        throw new InvalidArgumentException('promotion_datetime');
    return $d->getTimestamp();
}
function achbotPromotionInputEnd(string $v,int $start,int $now): ?int {
    if ($v==='none') return null;
    if (preg_match('/^([1-9][0-9]*)(h|d)$/D',$v,$m)) {
        $factor=$m[2]==='h'?3600:86400;
        return $start+achbotPromotionInputInt($m[1],1,intdiv(PHP_INT_MAX-$start,$factor))*$factor;
    }
    return achbotPromotionInputTime($v,$now);
}
function achbotPromotionInputUnit(string $v): ?array {
    if ($v==='0') return null;
    if (!preg_match('/^([+]?[0-9]+(?:[.][0-9]+)?)([%x]?)(?: +([0-9]+))?$/D',$v,$m))
        throw new InvalidArgumentException('promotion_unit');
    $raw=$m[1];$type=$m[2];$cap=isset($m[3])?achbotPromotionInputInt($m[3]):0;
    if ($type==='') $effect=['kind'=>'fixed','value'=>achbotPromotionInputInt(ltrim($raw,'+'),1)];
    else {
        if (str_starts_with($raw,'+')) throw new InvalidArgumentException('promotion_unit');
        $pieces=explode('.',$raw,2);$decimal=rtrim($pieces[1]??'','0');
        $den=1;
        foreach (str_split($decimal) as $_) {
            if ($den>intdiv(PHP_INT_MAX,10)) throw new InvalidArgumentException('promotion_ratio');
            $den*=10;
        }
        $n=achbotPromotionInputInt(ltrim($pieces[0].$decimal,'0')?:'0',1);
        if ($type==='x') {
            if ($n<=$den) throw new InvalidArgumentException('promotion_multiplier');
            $n-=$den;
        } else {
            if ($den>intdiv(PHP_INT_MAX,100)) throw new InvalidArgumentException('promotion_ratio');
            $den*=100;
        }
        $a=$n;$b=$den;while ($b!==0) {[$a,$b]=[$b,$a%$b];}
        $effect=['kind'=>'ratio','numerator'=>intdiv($n,$a),'denominator'=>intdiv($den,$a)];
    }
    if ($cap>0) $effect['cap']=$cap;
    return $effect;
}
/** A small typed input language, not JSON or SQL. A line is one predicate;
 * ALL/ANY and END delimit nested groups. Every resulting node goes through
 * the same canonical audience compiler before any save or estimate. */
function achbotPromotionInputAudience(string $v,int $now): array {
    $lines=preg_split('/\R/u',trim($v));
    $stack=[];$root=[];
    foreach ($lines as $line) {
        $line=trim($line);if ($line==='') continue;
        if (in_array(strtoupper($line),['ALL','ANY','NOT'],true)) {
            $stack[]=['kind'=>strtolower($line),'conditions'=>[]];continue;
        }
        if (strtoupper($line)==='END') {
            if (!$stack) throw new InvalidArgumentException('promotion_group_end');
            $node=array_pop($stack);
            if ($node['kind']==='not') {
                if (count($node['conditions'])!==1) throw new InvalidArgumentException('audience_negation');
                $node=achbotConditionTreeToggleNegation($node['conditions'][0]);
            }
        } elseif (str_starts_with($line,'FACT ')) {
            try {$node=json_decode(substr($line,5),true,512,JSON_THROW_ON_ERROR);}
            catch (JsonException $e) {throw new InvalidArgumentException('promotion_condition',0,$e);}
            if (!is_array($node)||!is_string($node['kind']??null)||!achbotAudienceRichConditionKind($node['kind'])) throw new InvalidArgumentException('promotion_condition');
            // Validate the authored representation before a surrounding NOT
            // can remove or normalize its explicit negation field.
            achbotAudienceValidate($node,$now);
        } else {
            $p=preg_split('/\s+/u',$line);$key=array_shift($p);
            $compare=['>='=>'at_least','<='=>'at_most','='=>'exactly'];
            if (in_array($key,['everyone','agents','non_agents'],true) && !$p)
                $node=$key==='everyone'?['kind'=>'everyone']:achbotAudienceCategory($key);
            elseif ($key==='trial' && !$p) $node=['kind'=>'trial_received'];
            elseif ($key==='users' && count($p)===1) $node=['kind'=>'users','ids'=>achbotPromotionInputIds($p[0])];
            elseif ($key==='referred' && count($p)<=1) {
                $node=['kind'=>'referred'];if ($p) $node['referrer']=achbotPromotionInputInt($p[0],1);
            } elseif ($key==='abandoned' && count($p)<=1) {
                $node=['kind'=>'abandoned_buy'];if ($p) $node['days']=achbotPromotionInputInt($p[0]);
            } elseif ($key==='subscription' && $p) {
                $node=['kind'=>'subscription','status'=>array_shift($p)];
                if ($node['status']==='expiring') $node['days']=achbotPromotionInputInt(array_shift($p)??'',1);
                foreach ($p as $scope) {
                    $pair=explode('=',$scope,2);
                    if (count($pair)!==2 || !in_array($pair[0],['servers','plans','categories'],true) || isset($node['scope'][$pair[0]]))
                        throw new InvalidArgumentException('promotion_scope');
                    $node['scope'][$pair[0]]=achbotPromotionInputIds($pair[1]);
                }
            } elseif (isset($compare[$p[0]??'']) && count($p)>=2 && count($p)<=3) {
                $op=$compare[$p[0]];
                $value=achbotPromotionInputInt($p[1],$key==='wallet'?-2147483648:0);
                if ($key==='age' && count($p)===2) $node=['kind'=>'registered','operator'=>$op,'days'=>$value];
                elseif ($key==='wallet' && count($p)===2) $node=['kind'=>'wallet','operator'=>$op,'amount'=>$value];
                elseif ($key==='net') $node=['kind'=>'net_spend','operator'=>$op,'amount'=>$value];
                elseif (in_array($key,['buy','renew','volume','time','topup'],true))
                    $node=['kind'=>'history','metric'=>$key,'operator'=>$op,'count'=>$value];
                else throw new InvalidArgumentException('promotion_condition');
                if (isset($p[2])) $node['days']=achbotPromotionInputInt($p[2]);
            } else throw new InvalidArgumentException('promotion_condition');
        }
        if ($stack) $stack[array_key_last($stack)]['conditions'][]=$node;
        else $root[]=$node;
    }
    if ($stack || !$root) throw new InvalidArgumentException('promotion_group_unclosed');
    $definition=count($root)===1?$root[0]:['kind'=>'all','conditions'=>$root];
    achbotAudienceValidate($definition,$now);
    return $definition;
}
function achbotPromotionAudienceInputText(array $d): string {
    if (isset($d['negated'])) {
        unset($d['negated']);
        return "NOT\n".achbotPromotionAudienceInputText($d)."\nEND";
    }
    $kind=$d['kind'];
    if (achbotAudienceRichConditionKind($kind)) return 'FACT '.json_encode($d,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
    if (in_array($kind,['all','any'],true))
        return strtoupper($kind)."\n".implode("\n",array_map('achbotPromotionAudienceInputText',$d['conditions']))."\nEND";
    $cmp=['at_least'=>'>=','at_most'=>'<=','exactly'=>'='];
    $op=$cmp[$d['operator']??'']??'';
    return match($kind) {
        'everyone'=>'everyone','agent'=>$d['value']?'agents':'non_agents',
        'users'=>'users '.implode(',',$d['ids']),
        'registered'=>'age '.$op.' '.$d['days'],
        'history'=>$d['metric'].' '.$op.' '.$d['count'].(isset($d['days'])?' '.$d['days']:''),
        'wallet'=>'wallet '.$op.' '.$d['amount'],
        'net_spend'=>'net '.$op.' '.$d['amount'].(isset($d['days'])?' '.$d['days']:''),
        'trial_received'=>'trial','abandoned_buy'=>'abandoned'.(isset($d['days'])?' '.$d['days']:''),
        'referred'=>'referred'.(isset($d['referrer'])?' '.$d['referrer']:''),
        'subscription'=>'subscription '.$d['status'].(isset($d['days'])?' '.$d['days']:'').
            implode('',array_map(static fn($k,$ids)=>' '.$k.'='.implode(',',$ids),array_keys($d['scope']??[]),array_values($d['scope']??[]))),
        default=>throw new InvalidArgumentException('promotion_condition')
    };
}
/** Illustrative authoring templates, never runtime policy or activation.
 * Every result is the same editable native pattern and condition tree.
 * The explicit template choice may replace routes, but retains all other
 * authored fields and AND-composes any added subject conditions. */
function achbotPromotionPatternPresets(array $d): array {
    $mode=$d['mode'];
    if (!in_array($mode,['campaign','coupon','reward','topup'],true)) return [];
    $money=static fn(int $threshold,string $type,int $amount):array=>[
        'threshold'=>$threshold,'effects'=>['money'=>['type'=>$type,'amount'=>$amount]]];
    $tiers=static fn(string $metric,array $rows,array $options=[]):array=>[
        'benefit_pattern'=>['kind'=>'tiers','metric'=>$metric,'tiers'=>$rows]+$options];
    $renewRoutes=$mode==='coupon'?['renew']:['renew','auto_renew'];
    $renewMetrics=$mode==='coupon'?['success_manual_renew']:['success_manual_renew','success_auto_renew'];
    $subject=static fn(array $metrics,string $measure,array $options=[]):array=>[
        'kind'=>'subject_activity','identity'=>'reference','value'=>['kind'=>'activity','metrics'=>$metrics,'measure'=>$measure]]+$options;
    $history=static fn(array $metrics,string $measure):array=>['kind'=>'activity','metrics'=>$metrics,'measure'=>$measure];
    $presets=['order_value'=>$tiers('price',[$money(100000,'percent',5),$money(200000,'percent',10),$money(300000,'percent',15)])];
    if ($mode==='topup') return $presets+[
        'topup_repeat'=>$tiers('history',[$money(3,'amount',10000)],[
            'history'=>$history(['credited_topup'],'count'),'candidate'=>true,'cadence'=>['kind'=>'every','interval'=>3]]),
        'topup_first'=>$tiers('history',[$money(1,'amount',10000)],[
            'history'=>$history(['credited_topup'],'count'),'candidate'=>true,'maximum'=>1,'cadence'=>['kind'=>'once']])];
    $presets['order_quantity']=$tiers('quantity',[$money(1,'percent',5),$money(3,'percent',10),$money(5,'percent',15)]);
    $serviceMetrics=['success_buy','success_manual_renew','success_auto_renew','success_volume','success_time'];
    $presets['spend']=$tiers('history',[$money(100000,'percent',5),$money(300000,'percent',10),$money(500000,'percent',15)],
        ['history'=>$history($serviceMetrics,'sum')]+($mode==='reward'?['candidate'=>true]:[]));
    $presets['first_buy']=$tiers('history',[$money(1,'amount',10000)],[
        'history'=>$history(['success_buy'],'count'),'candidate'=>true,'maximum'=>1,'cadence'=>['kind'=>'once']])+['routes'=>['standard','custom']];
    if ($mode==='reward') {
        $presets['renew_every']=$tiers('history',[$money(3,'amount',30000)],[
            'history'=>$subject($renewMetrics,'count'),'candidate'=>true,'cadence'=>['kind'=>'every','interval'=>3]])+['routes'=>$renewRoutes];
        $presets['renew_escalate']=$tiers('history',[$money(1,'amount',10000),$money(2,'amount',20000),$money(3,'amount',30000)],
            ['history'=>$subject($renewMetrics,'count'),'candidate'=>true])+['routes'=>$renewRoutes];
        $presets['topup_auto']=$tiers('history',[$money(1,'amount',30000)],[
            'history'=>$subject(['success_auto_renew'],'count',['continuous'=>true]),
            'candidate'=>true,'cadence'=>['kind'=>'once']])+['routes'=>['auto_renew'],'subject_conditions'=>['kind'=>'all','conditions'=>[
                ['kind'=>'subject_topup_activity','value'=>['kind'=>'activity','metrics'=>['credited_topup'],
                    'measure'=>'sum','operator'=>'at_least','value'=>100000,'period'=>['kind'=>'rolling','seconds'=>2592000]]],
                ['kind'=>'subject_auto_renew','value'=>true]]]];
        $presets['auto_continuous']=$tiers('history',[$money(1,'amount',10000)],[
            'history'=>$subject(['success_auto_renew'],'count',['continuous'=>true]),'candidate'=>true,
            'cadence'=>['kind'=>'once']])+['routes'=>['auto_renew'],'subject_conditions'=>['kind'=>'subject_continuous','operator'=>'at_least','value'=>2592000]];
        $presets['return_renew']=$tiers('history',[$money(1,'amount',10000)],[
            'history'=>$subject($renewMetrics,'count'),'candidate'=>true,'cadence'=>['kind'=>'once']])+[
                'routes'=>$renewRoutes,'subject_conditions'=>['kind'=>'subject_ended','value'=>true]];
    } else {
        $presets['early_streak']=$tiers('history',[
            ['threshold'=>3,'effects'=>['volume'=>['kind'=>'fixed','value'=>5]]]],
            ['history'=>$subject($renewMetrics,'streak',['admission'=>['kind'=>'subject_before_end','value'=>true],'reset_on_end'=>true]),
                'candidate'=>true,'cadence'=>['kind'=>'every','interval'=>3]])+['routes'=>$renewRoutes];
    }
    return $presets;
}
function achbotPromotionApplyPatternPreset(array $d,string $name,int $now): array {
    $preset=achbotPromotionPatternPresets($d)[$name]??null;
    if ($preset===null||isset($d['config']['benefit_pattern'])) throw new DomainException('promotion_editor_stale');
    $c=$d['config'];
    if (isset($preset['subject_conditions'],$c['subject_conditions']))
        $preset['subject_conditions']=['kind'=>'all','conditions'=>[$c['subject_conditions'],$preset['subject_conditions']]];
    $c=array_replace($c,$preset);
    achbotBenefitPatternValidate($c['benefit_pattern'],$d['mode'],$c['routes']??[]);
    if (isset($c['subject_conditions'])) achbotCommercialConditionValidate($c['subject_conditions'],'subject');
    $d['config']=$c;
    return $d;
}
function achbotPromotionEditorFields(string $mode,bool $newCoupon=false): array {
    $scope=[
        'routes'=>achbotMessage('payment.promotions.routes'),'stack'=>achbotMessage('payment.promotions.stack'),
        'servers'=>achbotMessage('payment.promotions.servers'),'categories'=>achbotMessage('payment.promotions.categories'),
        'plans'=>achbotMessage('payment.promotions.plans'),'segments'=>achbotMessage('payment.promotions.segments'),
        'audience'=>achbotMessage('payment.promotions.audience'),
        'subject'=>achbotMessage('payment.promotions.commercial_subject'),'transaction'=>achbotMessage('payment.promotions.commercial_transaction'),
        'subjectlimit'=>achbotMessage('payment.promotions.subject_limit')];
    $link=['campaignlink'=>achbotMessage('payment.promotions.campaign_link')];
    if ($mode==='segment') return ['title'=>achbotMessage('payment.promotions.title'),'definition'=>achbotMessage('payment.promotions.audience')];
    if (in_array($mode,['gift','topup'],true)) return ($mode==='gift' && $newCoupon?['code'=>achbotMessage('payment.promotions.guide_gift_code')]:[])+
        ['title'=>achbotMessage('payment.promotions.title'),'money'=>achbotMessage($mode==='gift'?'payment.promotions.wallet_gift_amount':'payment.promotions.wallet_bonus_amount'),
        'start'=>achbotMessage('payment.promotions.start'),'end'=>achbotMessage('payment.promotions.end'),
        'remaining'=>achbotMessage('payment.promotions.remaining'),'limit'=>achbotMessage('payment.promotions.limit'),
        'segments'=>achbotMessage('payment.promotions.segments')]+$link+
        ($mode==='topup'?['pattern'=>achbotMessage('payment.promotions.benefit_pattern'),'min'=>achbotMessage('payment.promotions.wallet_min'),'cap'=>achbotMessage('payment.promotions.wallet_cap'),'priority'=>achbotMessage('payment.promotions.priority'),'transaction'=>achbotMessage('payment.promotions.commercial_transaction')]:[]);
    if ($mode==='reward') return ['title'=>achbotMessage('payment.promotions.title'),'publictitle'=>achbotMessage('payment.promotions.public_title'),'publicdescription'=>achbotMessage('payment.promotions.public_description'),
        'start'=>achbotMessage('payment.promotions.start'),'end'=>achbotMessage('payment.promotions.end'),'pattern'=>achbotMessage('payment.promotions.benefit_pattern'),
        'money'=>achbotMessage('payment.promotions.reward_amount'),'rewarddelivery'=>achbotMessage('payment.promotions.reward_delivery'),'min'=>achbotMessage('payment.promotions.reward_min'),'cap'=>achbotMessage('payment.promotions.wallet_cap'),
        'priority'=>achbotMessage('payment.promotions.priority'),'remaining'=>achbotMessage('payment.promotions.remaining'),'limit'=>achbotMessage('payment.promotions.limit')]+$link+array_diff_key($scope,['audience'=>true]);
    if ($mode==='coupon') return ($newCoupon?['code'=>achbotMessage('payment.promotions.guide_code')]:[])+
        ['title'=>achbotMessage('payment.promotions.title'),'publictitle'=>achbotMessage('payment.promotions.public_title'),
        'publicdescription'=>achbotMessage('payment.promotions.public_description'),'start'=>achbotMessage('payment.promotions.start'),'end'=>achbotMessage('payment.promotions.end'),
        'remaining'=>achbotMessage('payment.promotions.remaining'),'limit'=>achbotMessage('payment.promotions.limit'),
        'pattern'=>achbotMessage('payment.promotions.benefit_pattern'),'money'=>achbotMessage('payment.promotions.money'),'volume'=>achbotMessage('payment.promotions.volume'),
        'days'=>achbotMessage('payment.promotions.days'),'min'=>achbotMessage('payment.promotions.min'),'cap'=>achbotMessage('payment.promotions.cap')]+$link+array_diff_key($scope,['audience'=>true]);
    unset($scope['audience']);
    return ['title'=>achbotMessage('payment.promotions.title'),'publictitle'=>achbotMessage('payment.promotions.public_title'),
        'publicdescription'=>achbotMessage('payment.promotions.public_description'),'start'=>achbotMessage('payment.promotions.start'),
        'end'=>achbotMessage('payment.promotions.end'),'pattern'=>achbotMessage('payment.promotions.benefit_pattern'),'money'=>achbotMessage('payment.promotions.money'),
        'volume'=>achbotMessage('payment.promotions.volume'),'days'=>achbotMessage('payment.promotions.days'),
        'min'=>achbotMessage('payment.promotions.min'),'cap'=>achbotMessage('payment.promotions.cap'),
        'priority'=>achbotMessage('payment.promotions.priority'),'remaining'=>achbotMessage('payment.promotions.remaining'),
        'limit'=>achbotMessage('payment.promotions.limit')]+$scope;
}
/** The typed audience language is shared by segments and commercial rules.
 * Render the exact examples as literal native blocks, not parsed HTML. */
function achbotPromotionAudienceGuide(): array {
    require_once __DIR__.'/../Presentation/AdminRich.php';
    $heading=static fn(string $text,int $size=3): array=>['type'=>'heading','size'=>$size,'text'=>$text];
    $paragraph=static fn(string $text): array=>['type'=>'paragraph','text'=>$text];
    $cell=static fn($text,bool $header=false): array=>\AchBot\Presentation\AdminRich\cell($text,$header);
    $table=static function(array $rows) use($cell): array {
        $cells=[[$cell(achbotMessage('payment.promotions.audience_guide_meaning'),true),
            $cell(achbotMessage('payment.promotions.audience_guide_example'),true)]];
        foreach ($rows as [$example,$meaning])
            $cells[]=[$cell($meaning),$cell(['type'=>'code','text'=>$example])];
        return ['type'=>'table','is_bordered'=>true,'is_striped'=>true,'is_compact'=>true,'cells'=>$cells];
    };
    return ['is_rtl'=>true,'skip_entity_detection'=>true,'blocks'=>[
        $heading(achbotMessage('payment.promotions.input_audience'),1),
        $paragraph(achbotMessage('payment.promotions.audience_guide_intro')),
        $heading(achbotMessage('payment.promotions.audience_guide_groups')),
        $table([
            ['ALL … END',achbotMessage('payment.promotions.audience_guide_all')],
            ['ANY … END',achbotMessage('payment.promotions.audience_guide_any')],
            ['>=',achbotMessage('payment.promotions.guide_at_least')],
            ['<=',achbotMessage('payment.promotions.guide_at_most')],
            ['=',achbotMessage('payment.promotions.guide_exactly')],
        ]),
        $heading(achbotMessage('payment.promotions.audience_guide_customers')),
        $table([
            ['everyone',achbotMessage('payment.promotions.guide_everyone')],
            ['agents',achbotMessage('payment.promotions.guide_agents')],
            ['non_agents',achbotMessage('payment.promotions.guide_nonagents')],
            ['users 123,456',achbotMessage('payment.promotions.audience_guide_users')],
        ]),
        $heading(achbotMessage('payment.promotions.audience_guide_activity')),
        $table([
            ['buy >= 1 30',achbotMessage('payment.promotions.audience_guide_buy')],
            ['renew = 0 90',achbotMessage('payment.promotions.audience_guide_renew')],
            ['volume >= 2',achbotMessage('payment.promotions.audience_guide_volume')],
            ['time >= 1',achbotMessage('payment.promotions.audience_guide_time')],
            ['topup >= 1',achbotMessage('payment.promotions.audience_guide_topup')],
            ['net >= 50000 30',achbotMessage('payment.promotions.audience_guide_net')],
        ]),
        $paragraph(achbotMessage('payment.promotions.audience_guide_history_window')),
        $heading(achbotMessage('payment.promotions.audience_guide_wallet_age')),
        $table([
            ['wallet >= 10000',achbotMessage('payment.promotions.audience_guide_wallet')],
            ['age >= 30',achbotMessage('payment.promotions.audience_guide_age')],
        ]),
        $paragraph(achbotMessage('payment.promotions.audience_guide_no_window')),
        $heading(achbotMessage('payment.promotions.audience_guide_other')),
        $table([
            ['trial',achbotMessage('payment.promotions.guide_trial')],
            ['abandoned 7',achbotMessage('payment.promotions.audience_guide_abandoned')],
            ['referred',achbotMessage('payment.promotions.guide_referred')],
            ['referred 123',achbotMessage('payment.promotions.audience_guide_referrer')],
        ]),
        $heading(achbotMessage('payment.promotions.audience_guide_subscription')),
        $table([
            ['subscription valid',achbotMessage('payment.promotions.guide_valid')],
            ['subscription no_valid',achbotMessage('payment.promotions.audience_guide_no_valid')],
            ['subscription stored',achbotMessage('payment.promotions.guide_stored')],
            ['subscription no_stored',achbotMessage('payment.promotions.guide_no_stored')],
            ['subscription expired',achbotMessage('payment.promotions.guide_expired')],
            ['subscription expired_without_valid',achbotMessage('payment.promotions.audience_guide_expired_only')],
            ['subscription expiring 7',achbotMessage('payment.promotions.audience_guide_expiring')],
        ]),
        $paragraph(achbotMessage('payment.promotions.audience_guide_subscription_note')),
        $heading(achbotMessage('payment.promotions.audience_guide_scope')),
        ['type'=>'pre','text'=>'subscription valid servers=2,3 plans=4 categories=5'],
        $paragraph(achbotMessage('payment.promotions.audience_guide_scope_note')),
        $heading(achbotMessage('payment.promotions.audience_guide_combined')),
        ['type'=>'pre','text'=>"ALL\nbuy >= 1\nANY\nsubscription expired\nwallet >= 50000\nEND\nEND"],
        $paragraph(achbotMessage('payment.promotions.audience_guide_combined_meaning')),
    ]];
}
function achbotPromotionReportFilterGuide(): array {
    require_once __DIR__.'/../Presentation/AdminRich.php';
    $label=static fn(string $key)=>\AchBot\Presentation\AdminRich\label($key);
    return \AchBot\Presentation\AdminRich\document([
        \AchBot\Presentation\AdminRich\heading($label('filter_guide_title'),1),
        \AchBot\Presentation\AdminRich\paragraph($label('filter_guide_intro')),
        ['type'=>'pre','text'=>'last=30 route=standard server=2 plan=7 audience=3'],
        \AchBot\Presentation\AdminRich\table([
            achbotMessage('payment.promotions.audience_guide_meaning'),achbotMessage('payment.promotions.audience_guide_example')
        ],[
            [$label('filter_guide_last'),['type'=>'code','text'=>'last=30']],
            [$label('filter_guide_route'),['type'=>'code','text'=>'route=standard']],
            [$label('filter_guide_server'),['type'=>'code','text'=>'server=2']],
            [$label('filter_guide_plan'),['type'=>'code','text'=>'plan=7']],
            [$label('filter_guide_audience'),['type'=>'code','text'=>'audience=3']]
        ]),
        \AchBot\Presentation\AdminRich\heading($label('filter_guide_routes')),
        ['type'=>'pre','text'=>'standard/custom/renew/volume/day/auto_renew'],
        \AchBot\Presentation\AdminRich\heading($label('filter_guide_audiences')),
        ['type'=>'pre','text'=>'unknown, unsegmented, inline, all, user, agents, non_agents, buyers, non_buyers, has_active_order, no_active_order'],
        \AchBot\Presentation\AdminRich\paragraph($label('filter_guide_audience_special')),
        \AchBot\Presentation\AdminRich\paragraph($label('filter_guide_reset'))
    ]);
}

function achbotPromotionEditorPrompt(string $field,string $mode='coupon'): string|array {
    return match($field) {
        'code'=>achbotMessage($mode==='gift'?'payment.promotions.guide_gift_code_input':'payment.promotions.guide_code_input'),
        'title'=>achbotMessage('payment.promotions.input_title'),
        'publictitle','publicdescription'=>achbotMessage('payment.promotions.input_public_text'),
        'start'=>achbotMessage('payment.promotions.input_start'),
        'end'=>achbotMessage('payment.promotions.input_end'),
        'pattern'=>achbotMessage('payment.promotions.pattern_semantics'),
        'money'=>achbotMessage('payment.promotions.input_money'),
        'volume','days'=>achbotMessage('payment.promotions.input_unit'),
        'routes'=>achbotMessage('payment.promotions.input_routes'),
        'stack'=>achbotMessage('payment.promotions.input_stack'),
        'rewarddelivery'=>achbotMessage('payment.promotions.reward_delivery_help'),
        'servers','categories','plans','segments'=>achbotMessage('payment.promotions.input_scope'),
        'definition','audience'=>achbotPromotionAudienceGuide(),
        'subject','transaction'=>achbotMessage('payment.promotions.commercial_advanced_help'),
        'remaining','limit','subjectlimit'=>achbotMessage('payment.promotions.input_quota'),
        'priority'=>achbotMessage('payment.promotions.input_priority'),
        'min','cap'=>achbotMessage('payment.promotions.input_amount'),
        default=>throw new InvalidArgumentException('promotion_field')
    };
}
function achbotPromotionEditorApply(array $draft,string $field,string $input,int $now): array {
    $v=trim($input);
    if (!isset(achbotPromotionEditorFields($draft['mode'],in_array($draft['mode'],['coupon','gift'],true) && $draft['id']===null)[$field])) throw new InvalidArgumentException('promotion_field');
    if ($field==='code') {
        if (!preg_match('/\A[A-Za-z0-9_]{1,100}\z/D',$v)) throw new InvalidArgumentException('discount_code_invalid');
        $draft['code']=$v;return $draft;
    }
    if ($field==='title') {
        if ($v==='' || !mb_check_encoding($v,'UTF-8') || mb_strlen($v)>255) throw new InvalidArgumentException('promotion_title');
        $draft['title']=$v;return $draft;
    }
    if (in_array($field,['publictitle','publicdescription'],true)) {
        $key=$field==='publictitle'?'public_title':'public_description';
        if ($v==='-') unset($draft['config'][$key]);
        else {
            if ($v==='' || !mb_check_encoding($v,'UTF-8') || mb_strlen($v)>($field==='publictitle'?255:4096))
                throw new InvalidArgumentException('promotion_public_text');
            $draft['config'][$key]=$v;
        }
        return $draft;
    }
    // Normalize Unicode decimal digits, not the surrounding rule syntax.
    $v=\AchBot\Presentation\Text\decimalDigits($v);
    if ($field==='definition') {$draft['definition']=achbotPromotionInputAudience($v,$now);return $draft;}
    $c=$draft['config'];
    switch ($field) {
        case 'routes':
            $routes=achbotPromotionRoutes();
            if ($draft['mode']==='coupon') $routes=array_values(array_diff($routes,['auto_renew']));
            $selected=$v==='all'?$routes:array_values(array_unique(preg_split('/[\s,]+/',$v,-1,PREG_SPLIT_NO_EMPTY)));
            if (!$selected || array_diff($selected,$routes)) throw new InvalidArgumentException('promotion_routes');
            $c['routes']=array_values(array_intersect($routes,$selected));break;
        case 'stack':
            if (!in_array($v,['yes','no'],true)) throw new InvalidArgumentException('promotion_stack');
            $c['stack']=$v==='yes';break;
        case 'servers':case 'categories':case 'plans':
            if ($v==='all') unset($c['scope'][$field]);else $c['scope'][$field]=achbotPromotionInputIds($v);
            if (empty($c['scope'])) unset($c['scope']);break;
        case 'segments':
            if ($v==='all') unset($c['segments']);else $c['segments']=achbotPromotionInputIds($v);break;
        case 'subject':case 'transaction':
            if ($v==='everyone') unset($c[$field.'_conditions']);
            else {
                try {$tree=json_decode($v,true,512,JSON_THROW_ON_ERROR);}
                catch (JsonException $e) {throw new InvalidArgumentException('commercial_condition_json',0,$e);}
                if (!is_array($tree)) throw new InvalidArgumentException('commercial_condition_json');
                achbotCommercialConditionValidate($tree,$draft['mode']==='topup'?'topup':$field);
                $c[$field.'_conditions']=$tree;
            }
            break;
        case 'audience':
            if ($v==='everyone') unset($c['audience']);else $c['audience']=achbotPromotionInputAudience($v,$now);break;
        case 'pattern':
            if ($v==='-') unset($c['benefit_pattern']);
            else {
                try {$pattern=json_decode($v,true,512,JSON_THROW_ON_ERROR);}
                catch (JsonException $e) {throw new InvalidArgumentException('benefit_pattern_shape',0,$e);}
                if (!is_array($pattern)) throw new InvalidArgumentException('benefit_pattern_shape');
                achbotBenefitPatternValidate($pattern,$draft['mode'],$c['routes']??[]);
                $c['benefit_pattern']=$pattern;
            }
            break;
        case 'volume':case 'days':
            $effect=achbotPromotionInputUnit($v);if ($effect===null) unset($c[$field]);else $c[$field]=$effect;break;
        case 'money':
            $percent=str_ends_with($v,'%');if ($draft['mode']==='gift' && $percent) throw new InvalidArgumentException('promotion_field');$draft['type']=$percent?'percent':'amount';
            $draft['amount']=achbotPromotionInputInt($percent?substr($v,0,-1):$v,in_array($draft['mode'],['gift','topup'],true)?1:0,$percent && !in_array($draft['mode'],['topup','reward'],true)?100:2147483647);break;
        case 'start':
            $draft['start']=$draft['id']===null && $v==='now'?0:achbotPromotionInputTime($v,$now);
            $draft['schedule_changed']=true;break;
        case 'end':
            unset($draft['relative_duration']);
            if ($draft['id']===null && preg_match('/^([1-9][0-9]*)(h|d)$/D',$v)) {
                $draft['relative_duration']=achbotPromotionInputEnd($v,0,$now);
                $draft['end']=null;
            } else $draft['end']=achbotPromotionInputEnd($v,$draft['start']?:$now,$now);
            $draft['schedule_changed']=true;break;
        case 'priority':$draft[$field]=achbotPromotionInputInt($v,-2147483648,2147483647);break;
        case 'rewarddelivery':
            if (!in_array($v,['full','item'],true)) throw new InvalidArgumentException('promotion_reward_delivery');
            if ($v==='item') $c['reward_delivery']='per_item';else unset($c['reward_delivery']);
            break;
        case 'subjectlimit':
            $n=achbotPromotionInputInt($v,-1,2147483647);
            if ($n===-1) unset($c['subject_limit']);else $c['subject_limit']=$n;
            break;
        case 'remaining':case 'limit':
            $draft[$field]=achbotPromotionInputInt($v,-1,2147483647);
            if ($field==='remaining') $draft['remaining_changed']=$draft['remaining']!==$draft['original_remaining'];break;
        case 'min':case 'cap':$draft[$field]=achbotPromotionInputInt($v,0,2147483647);break;
        default:throw new InvalidArgumentException('promotion_field');
    }
    $draft['config']=$c;
    return $draft;
}
function achbotBenefitPatternMetricLabel(string $metric): string {
    return match($metric) {
        'price'=>achbotMessage('payment.promotions.pattern_price'),
        'quantity'=>achbotMessage('payment.promotions.pattern_quantity'),
        'days'=>achbotMessage('payment.promotions.pattern_days'),
        'volume'=>achbotMessage('payment.promotions.pattern_volume'),
        'history'=>achbotMessage('payment.promotions.pattern_history')
    };
}
function achbotBenefitPatternThresholdInput(string $input,string $metric): int {
    $v=trim($input);
    if (!in_array($metric,['days','volume'],true)) return achbotPromotionInputInt($v);
    $suffix=$metric==='days'?'s':'B';
    if (str_ends_with($v,$suffix)) return achbotPromotionInputInt(substr($v,0,-1));
    $scale=achbotUnitScale($metric);
    return achbotPromotionInputInt($v,0,intdiv(PHP_INT_MAX,$scale))*$scale;
}
function achbotBenefitPatternThresholdLabel(int $v,string $metric): string {
    return in_array($metric,['days','volume'],true)?achbotUnitLabel(achbotUnitEncode($v,$metric),$metric,false,true):\AchBot\Presentation\Text\groupedInteger($v);
}
function achbotBenefitPatternRowInput(string $input,string $metric,string $mode): array {
    $parts=array_map('trim',explode('|',$input));
    if (count($parts)!==(in_array($mode,['topup','reward'],true)?2:4)) throw new InvalidArgumentException('benefit_pattern_row_input');
    $threshold=achbotBenefitPatternThresholdInput(array_shift($parts),$metric);
    $money=array_shift($parts);$effects=[];
    if ($money!=='0') {
        if (!preg_match('/^([0-9]+)(%?)(?: +([0-9]+))?$/D',$money,$m)) throw new InvalidArgumentException('benefit_pattern_money');
        $percent=$m[2]==='%';
        $effects['money']=['type'=>$percent?'percent':'amount','amount'=>achbotPromotionInputInt($m[1],1,$percent&&!in_array($mode,['topup','reward'],true)?100:2147483647)];
        if (isset($m[3])) $effects['money']['cap']=achbotPromotionInputInt($m[3],0,2147483647);
    }
    foreach (['days','volume'] as $field) if ($parts) {
        $effect=achbotPromotionInputUnit(array_shift($parts));
        if ($effect!==null) $effects[$field]=$effect;
    }
    if (!$effects) throw new InvalidArgumentException('benefit_pattern_effects');
    return ['threshold'=>$threshold,'effects'=>$effects];
}
function achbotBenefitPatternRowLabel(array $row,string $metric): string {
    $out=[achbotBenefitPatternThresholdLabel($row['threshold'],$metric)];$e=$row['effects'];
    if (isset($e['money'])) {
        $m=$e['money'];
        $v=number_format($m['amount']).($m['type']==='percent'?'%':achbotMessage('labels.currency_toman_suffix'));
        if (!empty($m['cap'])) $v.=' ('.achbotMessage('payment.promotions.cap').': '.number_format($m['cap']).')';
        $out[]=$v;
    }
    foreach (['days','volume'] as $f) if (isset($e[$f])) $out[]=achbotPromotionBonusLabel($e[$f],$f);
    return implode(' | ',$out);
}
function achbotBenefitPatternCadenceLabel(array $p): string {
    $c=$p['cadence']??null;
    if ($c===null) return achbotMessage('payment.promotions.pattern_cadence_each');
    $label=match($c['kind']) {
        'once'=>achbotMessage('payment.promotions.pattern_cadence_once'),
        'every'=>achbotMessage('payment.promotions.pattern_cadence_every_value',['count'=>number_format($c['interval'])]),
        'milestones'=>achbotMessage('payment.promotions.pattern_cadence_milestones')
    };
    if (!isset($c['cycle'])) return $label.' — '.achbotMessage('payment.promotions.pattern_cycle_lifetime');
    $cycle=$c['cycle'];
    $anchor=(new DateTimeImmutable('@'.$cycle['anchor']))->setTimezone(new DateTimeZone('Asia/Tehran'))->format('Y-m-d H:i');
    return $label.' — '.achbotMessage('payment.promotions.pattern_cycle_value',['anchor'=>$anchor,'seconds'=>number_format($cycle['seconds'])]);
}
function achbotBenefitPatternSummary(array $d): string {
    $p=$d['config']['benefit_pattern']??null;
    if ($p===null) return achbotMessage('payment.promotions.pattern_simple');
    return achbotBenefitPatternMetricLabel($p['metric']).' — '.achbotMessage('payment.promotions.pattern_count',['count'=>count($p['tiers'])]).' — '.achbotBenefitPatternCadenceLabel($p);
}
function achbotBenefitPatternLines(array $p): array {
    $lines=[achbotBenefitPatternMetricLabel($p['metric']),achbotMessage('payment.promotions.pattern_semantics')];
    if ($p['metric']==='history') {
        require_once __DIR__.'/PromotionGuidedEditor.php';
        $lines[]=achbotRichBenefitHistoryLabel($p['history']);
        $lines[]=achbotMessage('payment.promotions.pattern_history_help');
        $lines[]=achbotMessage(!empty($p['candidate'])?'payment.promotions.pattern_candidate_on':'payment.promotions.pattern_candidate_off');
    }
    $lines[]=achbotBenefitPatternCadenceLabel($p);
    foreach ($p['tiers'] as $row) $lines[]=achbotBenefitPatternRowLabel($row,$p['metric']);
    $lines[]=achbotMessage('payment.promotions.cap').': '.(isset($p['maximum'])?achbotBenefitPatternThresholdLabel($p['maximum'],$p['metric']):achbotMessage('payment.promotions.pattern_final'));
    return $lines;
}
/** Display the effective normalized grant, not its internal rational storage.
 * Nonterminating or rounded decimal representations are marked approximate;
 * calculation and the worked example continue to use exact integer arithmetic. */
function achbotPromotionBonusLabel(array $effect,string $field): string {
    $unit=static fn($n)=>achbotMessage($field==='volume'?'plan_units.gb':'plan_units.days',['value'=>$n]);
    if ($effect['kind']==='fixed') $label=achbotMessage('payment.promotions.extra_fixed',['value'=>$unit(\AchBot\Presentation\Text\groupedInteger($effect['value']))]);
    else {
        $n=$effect['numerator'];$d=$effect['denominator'];$percent=100.0*$n/$d;
        $display=sprintf('%.12g',$percent);
        $reduced=$d;while ($reduced%2===0) $reduced=intdiv($reduced,2);while ($reduced%5===0) $reduced=intdiv($reduced,5);
        $approx=$reduced!==1 || (float)$display!==$percent || $n>9007199254740991 || $d>9007199254740991;
        $label=achbotMessage($approx?'payment.promotions.extra_percent_approx':'payment.promotions.extra_percent',['percent'=>$display]);
    }
    if (isset($effect['cap'])) $label.=' — '.achbotMessage('payment.promotions.extra_cap',['value'=>$unit(\AchBot\Presentation\Text\groupedInteger($effect['cap']))]);
    return $label;
}
function achbotPromotionEditorValue(array $d,string $field): string {
    $c=$d['config']??[];
    $all=achbotMessage('payment.promotions.all');
    $none=achbotMessage('payment.promotions.none');
    $date=static fn($v)=>$v===null?achbotMessage('payment.promotions.guide_no_expiry'):(new DateTimeImmutable('@'.$v))->setTimezone(new DateTimeZone('Asia/Tehran'))->format('Y-m-d H:i');
    return match($field) {
        'start'=>$d['start']===0?achbotMessage($d['id']===null?($d['mode']==='coupon'?'payment.coupons.start_creation':'payment.promotions.start_on_activation'):'payment.promotions.guide_now'):$date($d['start']),
        'end'=>isset($d['relative_duration'])?achbotMessage(
            $d['relative_duration']%86400===0?'payment.promotions.duration_from_start_days':'payment.promotions.duration_from_start_hours',
            ['duration'=>number_format(intdiv($d['relative_duration'],$d['relative_duration']%86400===0?86400:3600))]):$date($d['end']),
        'publictitle'=>$c['public_title']??achbotMessage('payment.promotions.guide_unset'),
        'publicdescription'=>$c['public_description']??achbotMessage('payment.promotions.guide_unset'),
        'pattern'=>achbotBenefitPatternSummary($d),
        'money'=>(int)$d['amount']===0?achbotMessage(in_array($d['mode'],['gift','topup'],true)?'payment.promotions.guide_unset':'payment.promotions.guide_no_discount'):
            (in_array($d['mode'],['gift','topup'],true)?number_format($d['amount']).($d['type']==='percent'?'%':($d['mode']==='topup'?achbotMessage('labels.currency_toman_suffix'):'')):
                (string)$d['amount'].($d['type']==='percent'?'%':'')),
        'routes'=>implode(', ',$c['routes']),
        'stack'=>$c['stack']?achbotMessage('payment.promotions.yes'):achbotMessage('payment.promotions.no'),
        'servers','plans','categories'=>isset($c['scope'][$field])?implode(', ',$c['scope'][$field]):$all,
        'segments'=>isset($c['segments'])?implode(', ',$c['segments']):$all,
        'audience'=>isset($c['audience'])?achbotPromotionAudienceInputText($c['audience']):$all,
        'subject','transaction'=>isset($c[$field.'_conditions'])?json_encode($c[$field.'_conditions'],JSON_THROW_ON_ERROR):$all,
        'definition'=>achbotPromotionAudienceInputText($d['definition']),
        'volume','days'=>isset($c[$field])?achbotPromotionBonusLabel($c[$field],$field):achbotMessage('payment.promotions.guide_no_gift'),
        'min'=>(int)$d['min']===0?achbotMessage('payment.promotions.guide_no_min'):(string)$d['min'],
        'cap'=>(int)$d['cap']===0?achbotMessage('payment.promotions.guide_no_cap'):(string)$d['cap'],
        'campaignlink'=>isset($c['campaign_id'])?'#'.$c['campaign_id']:achbotMessage('payment.promotions.campaign_link_none'),
        'rewarddelivery'=>achbotMessage(($c['reward_delivery']??null)==='per_item'?'payment.promotions.reward_delivery_item':'payment.promotions.reward_delivery_full'),
        'subjectlimit'=>isset($c['subject_limit'])?number_format($c['subject_limit']):$none,
        'remaining','limit'=>$d[$field]===null?achbotMessage('payment.promotions.copy_quota_unset'):($d[$field]===-1?$none:(string)$d[$field]),
        default=>(string)($d[$field]??'')
    };
}
/** Values are bounded for display only, not saved policy. Each field is
 * editable separately, including definitions too large for a button label. */
function achbotPromotionEditorLabel(string $s,int $length=55): string {
    $s=preg_replace('/\s+/u',' ',trim($s))??'';
    return achbotPromotionLiteralExcerpt($s,$length);
}
/** Fit a literal display value only, before HTML escaping. Stored values,
 * search predicates and approval revisions always keep the original text. */
function achbotPromotionLiteralExcerpt(string $s,int $length): string {
    if ($length<=0) return '';
    return mb_strlen($s)>$length?mb_substr($s,0,$length-1).'…':$s;
}
function achbotPromotionMessageRoom(string $fixedHtml): int {
    // Bot API text limit applies after HTML entity parsing.
    return max(0,4096-mb_strlen(html_entity_decode(strip_tags($fixedHtml),ENT_QUOTES|ENT_HTML5,'UTF-8')));
}
function achbotPromotionKeyboard(array $rows): string {
    return json_encode(['inline_keyboard'=>$rows],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}
function achbotPromotionButton(string $text,string $data): array {
    if (strlen($data)>64) throw new LogicException('promotion_callback_length');
    return ['text'=>$text,'callback_data'=>$data];
}
function achbotPromotionStatusLabel(string $s): string {
    return match($s) {
        'draft'=>achbotMessage('payment.promotions.draft'),'scheduled'=>achbotMessage('payment.promotions.scheduled'),
        'active'=>achbotMessage('payment.promotions.active'),'paused'=>achbotMessage('payment.promotions.paused'),
        'ended'=>achbotMessage('payment.promotions.ended'),'archived'=>achbotMessage('payment.promotions.archived'),
        default=>throw new LogicException('promotion_status')
    };
}
function achbotPromotionKindLabel(string $kind): string {
    return achbotMessage(match($kind) {
        'coupon'=>'payment.promotions.coupons','campaign'=>'payment.promotions.campaigns',
        'gift'=>'payment.promotions.wallet_gifts','topup'=>'payment.promotions.wallet_topups','reward'=>'payment.promotions.service_rewards',
        'segment'=>'payment.promotions.groups','automation'=>'broadcast.auto.rules',
        'broadcast_draft'=>'broadcast.auto.drafts'
    });
}
function achbotPromotionHealthLabel(array $health): string {
    $label=achbotPromotionStatusLabel($health['state']);
    foreach ($health['reasons'] as $reason) $label.=' — '.match($reason) {
        'invalid_policy'=>achbotMessage('payment.promotions.health_invalid_policy'),
        'unavailable_target'=>achbotMessage('payment.promotions.health_unavailable_target'),
        'unavailable_group'=>achbotMessage('payment.promotions.health_unavailable_group'),
        'exhausted'=>achbotMessage('payment.promotions.health_exhausted'),
        'reserved'=>achbotMessage('payment.promotions.health_reserved'),
        default=>throw new LogicException('promotion_health_reason')
    };
    return $label;
}
/** Preserve configured state and every effective availability reason.
 * Abbreviate only display labels, never the underlying rule or count. */
function achbotPromotionListLabel(string $title,array $health,?string $kind=null): string {
    $state=achbotPromotionHealthLabel($health);
    if (count($health['reasons'])>1 && mb_strlen($state)>36) {
        $state=achbotPromotionStatusLabel($health['state']);
        foreach ($health['reasons'] as $reason) $state.=' · '.achbotMessage(match($reason){
            'invalid_policy'=>'payment.promotions.health_short_invalid',
            'unavailable_target'=>'payment.promotions.health_short_target',
            'unavailable_group'=>'payment.promotions.health_short_group',
            'exhausted'=>'payment.promotions.health_short_exhausted',
            'reserved'=>'payment.promotions.health_short_reserved'
        });
    }
    $suffix=' — '.$state;
    // Keep a leading numeric reference intact even if the title is long.
    if ($kind!==null && preg_match('/^#[0-9]+ /D',$title,$match))
        $title=$match[0].achbotPromotionKindLabel($kind).' — '.substr($title,strlen($match[0]));
    elseif ($kind!==null) $title=achbotPromotionKindLabel($kind).' — '.$title;
    $minimum=preg_match('/^#[0-9]+ /D',$title,$match)?mb_strlen($match[0]):1;
    return achbotPromotionEditorLabel($title,max($minimum,64-mb_strlen($suffix))).$suffix;
}
function achbotPromotionDependencyLines(array $deps): array {
    $counts=[];
    foreach ($deps['references'] as $r) if ($r['future']) {
        $kind=isset($r['campaign_id'])?'campaign_stage':$r['kind'];
        $counts[$kind]=($counts[$kind]??0)+1;
    }
    $lines=[];
    foreach ($counts as $kind=>$n) $lines[]=($kind==='campaign_stage'?achbotMessage('payment.campaigns.stages'):achbotPromotionKindLabel($kind)).': '.number_format($n);
    if ($deps['private_drafts']) $lines[]=achbotMessage('payment.promotions.drafts').': '.number_format($deps['private_drafts']);
    $history=count(array_filter($deps['references'],static fn($r)=>!$r['future']));
    if ($history) $lines[]=achbotMessage('payment.promotions.dependency_history',['count'=>number_format($history)]);
    return $lines?:[achbotMessage('payment.promotions.no_dependencies')];
}
/** Present operational state separately from the staged policy. A reopened
 * draft may retain a proposed quota; usage must never be overwritten by
 * rendering it or by the live read below. */
function achbotPromotionCurrentRuleQuota(array $row,int $now): string {
    $remaining=(int)$row['expire_count'];
    return achbotMessageHtml('payment.promotions.current_rule_quota',[
        'state'=>achbotPromotionStatusLabel(achbotPromotionAdminStatus($row,$now)),
        'remaining'=>$remaining===-1?achbotMessage('payment.promotions.none'):number_format($remaining)]);
}
function achbotPromotionSample(mysqli $db,array $row,array $config,int $now): string {
    $terms=achbotPromotionTerms($row,$now);
    if ($terms===null) throw new DomainException('promotion_policy_invalid');
    if (achbotBenefitPatternHistory($config)!==null) return achbotMessage('payment.promotions.pattern_history_sample');
    if ($terms['mode']==='reward') {
        $base=['price'=>max(100000,$terms['min']),'quantity'=>1,'days'=>30,'volume'=>10];
        $selected=achbotBenefitPatternResolve($terms,$base);
        if (isset($config['benefit_pattern'])&&$selected===null) return achbotMessage('payment.promotions.sample_unavailable');
        try {$bonus=achbotServiceRewardAmount($base,achbotBenefitPatternMoney($terms,$selected),($config['reward_delivery']??null)==='per_item',1);}
        catch (DomainException $e) {return achbotMessage('payment.promotions.sample_unavailable');}
        return achbotMessageHtml('payment.promotions.reward_sample',['principal'=>number_format($base['price']),'bonus'=>number_format($bonus)]);
    }
    if (in_array($terms['mode']??null,['gift','topup'],true)) {
        require_once __DIR__.'/WalletPromotions.php';
        $principal=$terms['mode']==='gift'?0:max(100000,$terms['min']);
        if ($terms['mode']==='topup'&&isset($config['benefit_pattern'])) $principal=max(1,$terms['min'],$config['benefit_pattern']['tiers'][0]['threshold']);
        try {$bonus=achbotWalletPromotionAmount($terms,$principal);} catch (DomainException $e) {return achbotMessage('payment.promotions.sample_unavailable');}
        if ($bonus<=0) return achbotMessage('payment.promotions.sample_unavailable');
        return $terms['mode']==='gift'?achbotMessageHtml('payment.promotions.wallet_gift_sample',['bonus'=>number_format($bonus)]):
            achbotMessageHtml('payment.promotions.wallet_topup_sample',['principal'=>number_format($principal),'bonus'=>number_format($bonus),'total'=>number_format($principal+$bonus)]);
    }
    // Find a real enabled catalogue plan compatible with the configured
    // scope; this is a non-agent, one-item example, not an issued quote.
    // Do not make remote calls or claim eligibility for a specific user.
    require_once __DIR__.'/../Panel/ProviderRuntime.php';
    $cursor=0;
    do {
        $q=achbotProviderStatement($db,'SELECT p.*,s.ucount AS capacity FROM server_plans p JOIN server_info s ON s.id=p.server_id
            JOIN server_categories c ON c.id=p.catid
            WHERE p.active=1 AND p.price>0 AND s.active=1 AND c.active=1 AND c.parent=0 AND p.id>? ORDER BY p.id LIMIT 200','i',[$cursor]);
        $plans=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
        foreach ($plans as $plan) {
            $cursor=(int)$plan['id'];
            if (!achbotPromotionTargetAllowed($row,['plan_id'=>$cursor,'server_id'=>(int)$plan['server_id']],$plan,$config)) continue;
            $routes=array_values(array_intersect($config['routes'],['standard','renew','auto_renew']));
            if (!$routes) break 2;
            $days=achbotPlanUnit($plan,'days');
            $volume=achbotPlanUnit($plan,'volume',true);
            $price=achbotDiscountInteger($plan['price'],0,2147483647);
            if ($days===null || $volume===null || $price===null) continue;
            $route=null;
            foreach ($routes as $candidate) {
                $standard=$candidate==='standard';
                if (($standard && ($volume===0 || (int)$plan['capacity']<=0)) ||
                    !achbotServerCommerceAvailable($db,(int)$plan['server_id'],$standard) ||
                    !achbotSupportsPlan($db,$cursor,(int)$plan['server_id'])) continue;
                $route=$candidate;break;
            }
            if ($route===null) continue;
            $base=['price'=>$price,'quantity'=>1,'days'=>$days,'volume'=>$volume];
            $selected=achbotBenefitPatternResolve($terms,$base);
            if (isset($config['benefit_pattern'])&&$selected===null) continue;
            $effects=achbotPromotionEffects($terms,$config,$selected);
            try {$v=achbotPromotionBenefits($base,$effects,achbotUnitDurationLimit(),PHP_INT_MAX);}
            catch (DomainException $e) {continue;}
            if ($v['saving']===0 && $v['bonus_days']===0 && $v['bonus_volume']===0) continue;
            return achbotMessageHtml('payment.promotions.plan_sample',[
                'route'=>achbotPromoGuideRoutes()[$route],'plan'=>$plan['title'],'base'=>number_format($base['price']),
                'final'=>number_format($v['price']),'volume'=>achbotUnitTransitionLabel($base['volume'],$v['volume'],'volume'),
                'days'=>achbotUnitTransitionLabel($base['days'],$v['days'],'days')]);
        }
    } while (count($plans)===200);
    // Custom quantities and Native-dependent add-on offers vary with the
    // actual order. A labelled arithmetic example must never masquerade
    // as an applicable catalogue price or a provider grant guarantee.
    $route=$config['routes'][0];
    $base=['kind'=>match($route){'volume'=>'ADD_VOLUME','day'=>'ADD_TIME','renew','auto_renew'=>'RENEW',default=>'BUY'},
        'variant'=>$route==='standard'?'standard':($route==='custom'?'custom':'managed'),
        'price'=>max(100000,$terms['min']),'quantity'=>1,'days'=>$route==='volume'?0:30,'volume'=>$route==='day'?0:10];
    $selected=achbotBenefitPatternResolve($terms,$base);
    if (isset($config['benefit_pattern'])&&$selected===null) return achbotMessage('payment.promotions.sample_unavailable');
    $effects=achbotPromotionEffects($terms,$config,$selected);
    try {$v=achbotPromotionBenefits($base,$effects,achbotUnitDurationLimit(),achbotQuoteVolumeLimit($base));}
    catch (DomainException $e) {return achbotMessage('payment.promotions.sample_unavailable');}
    return achbotMessageHtml('payment.promotions.sample',[
        'route'=>achbotPromoGuideRoutes()[$route],'base'=>number_format($base['price']),'final'=>number_format($v['price']),
        'volume'=>achbotUnitTransitionLabel($base['volume'],$v['volume'],'volume'),'days'=>achbotUnitTransitionLabel($base['days'],$v['days'],'days')]);
}
/** Literal text from the known catalogue HTML, not a generic converter
 * for human-authored content. Dynamic names and descriptions below remain
 * native literal text. */
function achbotPromotionPreviewLiteral(string $html): string {
    return html_entity_decode(strip_tags($html),ENT_QUOTES|ENT_HTML5,'UTF-8');
}

/** Compare the exact editable values of the captured original and candidate.
 * Use the same audience and reference projections as the full policy; never
 * derive a change from a shortened button label or compare live counters
 * against an untouched allowance field. */
function achbotPromotionChangeValue(array $d,string $field): mixed {
    $c=$d['config']??[];
    return match($field) {
        'money'=>[$d['type'],$d['amount']],
        'pattern'=>$c['benefit_pattern']??null,
        'subjectlimit'=>$c['subject_limit']??null,
        'rewarddelivery'=>$c['reward_delivery']??null,
        'campaignlink'=>$c['campaign_id']??null,
        'end'=>[$d['end'],$d['relative_duration']??null],
        'publictitle'=>$c['public_title']??null,'publicdescription'=>$c['public_description']??null,
        'routes','stack','volume','days'=>$c[$field]??null,
        'servers','categories','plans','segments'=>achbotPromoGuideScopeIds($d,$field),
        'audience'=>$c['audience']??['kind'=>'everyone'],'definition'=>$d['definition'],
        'subject','transaction'=>$c[$field.'_conditions']??['kind'=>'everyone'],
        default=>$d[$field]??null
    };
}
function achbotPromotionChangeLines(mysqli $db,array $d,string $field,mixed $value,?array &$details=null): array {
    if ($field==='pattern' && $value!==null) $lines=achbotBenefitPatternLines($value);
    elseif (in_array($field,['servers','categories','plans','segments'],true) && $value!==null && $value)
        $lines=achbotAudienceProjectionIds($db,$field,$value,true);
    elseif (in_array($field,['audience','definition','subject','transaction'],true))
        $lines=achbotAudienceProjectionLines($db,$value,'',true,true,$details);
    else {
        $shown=achbotPromoGuideValue($db,$d,$field);
        if ($field==='money' && $d['amount']>0 && $d['type']!=='percent' && $d['mode']!=='topup')
            $shown.=achbotMessage('labels.currency_toman_suffix');
        $lines=[$shown];
    }
    return $lines;
}
function achbotPromotionDraftChanges(mysqli $db,array $before,array $after,array $fields,array &$details): array {
    $lines=[];
    foreach ($fields as $field=>$label) {
        $old=achbotPromotionChangeValue($before,$field);
        $new=achbotPromotionChangeValue($after,$field);
        if ($old===$new) continue;
        $oldIds=[];$newIds=[];
        $oldLines=achbotPromotionChangeLines($db,$before,$field,$old,$oldIds);
        $newLines=achbotPromotionChangeLines($db,$after,$field,$new,$newIds);
        foreach ([$oldIds,$newIds] as $i=>$items)
            foreach ($items as $item) $details[]=['label'=>$label.' — '.achbotMessage($i===0?'payment.promotions.check_current':'payment.promotions.check_proposed').' — '.$item['label'],'ids'=>$item['ids']];
        $lines[]=$label;
        if (count($oldLines)===1 && count($newLines)===1 && !str_contains($oldLines[0],"\n") && !str_contains($newLines[0],"\n")) {
            $lines[]=achbotMessage('payment.promotions.change_inline',['before'=>$oldLines[0],'after'=>$newLines[0]]);
        } else {
            $lines[]=achbotMessage('payment.promotions.check_current');
            array_push($lines,...$oldLines);
            $lines[]=achbotMessage('payment.promotions.check_proposed');
            array_push($lines,...$newLines);
        }
    }
    return $lines?:[achbotMessage('payment.promotions.no_changes')];
}

/** Shared exact policy projection. The count and named group definitions
 * come from the captured preview facts, never a second group resolution.
 * Keep the compact editor's labels separate from the approval projection. */
function achbotPromotionPreviewSections(mysqli $db,array $draft,?array $row,array $facts,int $now,string $intro,bool $campaignWorking=false,?array $savedCampaignFacts=null): array {
    require_once __DIR__.'/PromotionGuidedEditor.php';
    $mode=$draft['mode'];$sections=[];$details=[];$coupon=$mode==='coupon';$wallet=in_array($mode,['gift','topup'],true);$commercial=$coupon||in_array($mode,['campaign','reward'],true)||$wallet;
    $d=$draft;
    if ($row!==null) {
        $d['config']=$facts['config'];$d['title']=(string)($row['title']??$draft['title']);
        $d['remaining']=$facts['display_remaining'];
        if ($draft['id']!==null || $draft['start']!==0) $d['start']=(int)($row['starts_at']??$draft['start']);
        if (!isset($draft['relative_duration'])) $d['end']=isset($row['ends_at'])?(int)$row['ends_at']:null;
        if (in_array($mode,['coupon','gift','topup'],true) && (int)$row['expire_date']>0)
            $d['end']=$d['end']===null?(int)$row['expire_date']:min($d['end'],(int)$row['expire_date']);
    }
    $introLines=[$intro];
    if (!empty($draft['copy_new'])) array_push($introLines,...achbotPromotionCopyReviewLines($draft,$now));
    if ($row!==null && $facts['token']===null) $introLines[]=achbotMessage('payment.promotions.preview_unavailable');
    $heading=achbotMessage($wallet&&!$campaignWorking&&$draft['id']!==null?'payment.promotions.wallet_view':($coupon?($campaignWorking||$draft['id']===null?'payment.coupons.preview':'payment.coupons.saved_title'):($mode==='campaign'?($campaignWorking||$draft['id']===null?'payment.campaigns.preview':'payment.campaigns.saved_title'):'payment.promotions.preview')));
    if (($coupon||$mode==='gift') && $savedCampaignFacts===null) {
        $sections[]=achbotPromotionSavedFactSection($heading,[
            [achbotMessage($mode==='gift'?'payment.promotions.guide_gift_code':'payment.promotions.guide_code'),$d['code']],
            [achbotMessage('payment.promotions.title'),$d['title']]
        ],$introLines);
    } else $sections[]=$savedCampaignFacts===null?['heading'=>$heading,'lines'=>$introLines]:
        achbotPromotionSavedFactSection($heading,$savedCampaignFacts,array_slice($introLines,1));
    $fields=achbotPromotionEditorFields($mode,in_array($mode,['coupon','gift'],true) && ($d['id']??null)===null);
    if (is_array($facts['previous']??null))
        $sections[]=['heading'=>achbotMessage('payment.promotions.changed_fields'),'lines'=>achbotPromotionDraftChanges($db,$facts['previous'],$d,$fields,$details)];
    $groups=achbotPromoGuideSections($d+['id'=>null]);
    if ($commercial) {
        $fields['remaining']=achbotMessage($draft['id']===null?'payment.campaigns.quota_total':'payment.promotions.remaining');
        // Approval order follows commercial meaning, with literal copy last.
        $groups=array_intersect_key(array_replace(array_flip(['code','name','benefits','eligibility','subject','transaction','scope','schedule','limits','copy']),$groups),$groups);
        if ($coupon||$mode==='gift') unset($groups['code'],$groups['name']);
    }
    foreach ($groups as $key=>[$heading,$fs]) {
        if (in_array($key,['subject','transaction'],true) && !isset($d['config'][$key.'_conditions'])) continue;
        if ($commercial && !$wallet && !in_array($key,['name','subject','transaction'],true)) $heading=achbotMessage(match($key) {
            'benefits'=>$coupon?'payment.coupons.preview_benefits':'payment.campaigns.preview_benefits','eligibility'=>'payment.campaigns.preview_eligibility',
            'scope'=>'payment.campaigns.preview_scope','schedule'=>'payment.campaigns.preview_schedule',
            'limits'=>'payment.campaigns.preview_limits','copy'=>'payment.campaigns.preview_copy'
        });
        $lines=[];$scalarFacts=[];
        if ($savedCampaignFacts!==null && $key==='name') continue;
        if ($key==='identity' && in_array($mode,['coupon','gift'],true) && !in_array('code',$fs,true))
            $lines[]=achbotMessage($mode==='gift'?'payment.promotions.guide_gift_code':'payment.promotions.guide_code').': '.$d['code'];
        foreach ($fs as $field) {
            $label=$fields[$field];
            if (in_array($field,['servers','plans','categories'],true)) {
                $ids=achbotPromoGuideScopeIds($d,$field);
                if (($savedCampaignFacts!==null||$coupon) && !$ids)
                    $scalarFacts[]=[$label,achbotMessage($ids===null?'payment.promotions.all':'payment.promotions.guide_no_selection')];
                else $lines[]=$label.($ids===null?': '.achbotMessage('payment.promotions.all'):($ids?':':': '.achbotMessage('payment.promotions.guide_no_selection')));
                foreach ($facts['targets'][$field]??[] as $ref)
                    $lines[]=achbotAudienceProjectionReferenceLine($ref['id'],$ref['title'],$ref['available'],true);
            } elseif ($field==='campaignlink') {
                $ref=$facts['targets']['campaignlink'][0]??null;
                $lines[]=$label.': '.($ref===null?achbotPromoGuideValue($db,$d,$field):
                    achbotAudienceProjectionReferenceLine($ref['id'],$ref['title'],$ref['available'],true));
                $lines[]=achbotMessage('payment.promotions.campaign_link_help');
            } elseif (in_array($field,['subject','transaction'],true)) {
                array_push($lines,...achbotAudienceProjectionLines($db,$d['config'][$field.'_conditions']??['kind'=>'everyone'],'',true,true,$details));
            } elseif ($field==='definition' || $field==='audience' || ($commercial && $field==='segments')) {
                $lines[]=$label.':';
                if ($mode==='segment') array_push($lines,...achbotAudienceProjectionLines($db,$d['definition'],'',true,true,$details));
                else {
                    if (!$commercial || !$facts['groups'] || ($facts['required']['kind']??null)!=='everyone') {
                        if ($facts['groups']) $lines[]=achbotMessage('payment.promotions.commercial_scope_help');
                        $requiredDetails=[];
                        array_push($lines,...achbotAudienceProjectionLines($db,$facts['required'],'',true,true,$requiredDetails));
                        foreach ($requiredDetails as $item) $details[]=['label'=>$label.' — '.$item['label'],'ids'=>$item['ids']];
                    }
                    if ($facts['groups']) {
                        $lines[]=achbotMessage('payment.promotions.preview_any_named_group');
                        foreach ($facts['groups'] as $group) {
                            $lines[]=achbotAudienceProjectionReferenceLine($group['id'],$group['title'],$group['available'],true);
                            if ($group['available']) {
                                $groupDetails=[];
                                array_push($lines,...achbotAudienceProjectionLines($db,$group['definition'],'',true,true,$groupDetails));
                                foreach ($groupDetails as $item) $details[]=['label'=>$group['title'].' (#'.$group['id'].') — '.$item['label'],'ids'=>$item['ids']];
                            }
                        }
                    }
                }
            } elseif ($field==='pattern') {
                if (isset($d['config']['benefit_pattern'])) array_push($lines,...achbotBenefitPatternLines($d['config']['benefit_pattern']));
            } elseif ($field==='segments') {
                // Already represented by the actual effective audience.
                continue;
            } else {
                $v=achbotPromoGuideValue($db,$d,$field);
                if ($field==='money' && $d['amount']>0 && $d['type']!=='percent' && $mode!=='topup')
                    $v.=achbotMessage('labels.currency_toman_suffix');
                if (($savedCampaignFacts!==null||$coupon) && $key!=='copy') $scalarFacts[]=[$label,$v];
                else $lines[]=$label.': '.$v;
            }
        }
        if ($key==='scope' && array_intersect($fs,['servers','plans','categories']))
            $lines[]=achbotMessage('phone_admin.scope_and');
        if ($scalarFacts) $sections[]=achbotPromotionSavedFactSection($heading,$scalarFacts,$lines);
        elseif ($lines) $sections[]=['heading'=>$heading,'lines'=>$lines];
    }
    if ($mode==='segment') {
        if (isset($facts['dependencies']))
            $sections[]=['heading'=>achbotMessage('payment.promotions.dependencies'),'lines'=>achbotPromotionDependencyLines($facts['dependencies'])];
        $sections[]=['heading'=>achbotMessage('payment.promotions.segment_members_title'),'lines'=>[
            $facts['count']===null?achbotMessage('payment.promotions.segment_members_unavailable'):
                achbotMessage('payment.promotions.segment_members',['count'=>number_format($facts['count'])])]];
        return [...$sections,...achbotAudienceIdDetailSections($details)];
    }
    $estimate=$facts['count']===null?achbotMessage('payment.promotions.preview_estimate_unavailable'):achbotPromotionPreviewLiteral(achbotMessageHtml(in_array($mode,['gift','topup'],true)?'payment.promotions.wallet_estimate':'payment.promotions.estimate',
        ['count'=>number_format($facts['count'])]));
    $lines=[$estimate];
    if (isset($d['config']['subject_conditions'])||isset($d['config']['transaction_conditions']))
        $lines[]=achbotMessage('payment.promotions.commercial_preview_note');
    if ($row!==null) {
        $lines[]=$facts['token']===null?achbotMessage('payment.promotions.sample_unavailable'):achbotPromotionPreviewLiteral(achbotPromotionSample($db,$row,$facts['config'],$now));
        if ($mode==='coupon') $lines[]=achbotMessage('payment.promotions.coupon_scope_note');
        elseif ($mode==='topup') $lines[]=achbotMessage('payment.promotions.wallet_priority_note');
        elseif ($mode==='reward') $lines[]=achbotMessage('payment.promotions.reward_policy_help');
    }
    $sections[]=['heading'=>achbotMessage($commercial&&!$wallet?'payment.campaigns.preview_sample':'payment.promotions.preview_estimate_title'),'lines'=>$lines];
    return [...$sections,...achbotAudienceIdDetailSections($details)];
}

/** Saved campaign scalars are bounded by the existing domain fields.
 * Keep unbounded reference/condition detail and literal public copy in the
 * same lossless text paginator, not in an unbounded table cell. */
function achbotPromotionSavedFactSection(string $heading,array $facts,array $lines=[]): array {
    $items=[['intro'=>[],'blocks'=>[\AchBot\Presentation\AdminRich\facts($facts,'right')]]];
    if ($lines) $items[]=['intro'=>[],'lines'=>$lines];
    return ['heading'=>$heading,'items'=>$items];
}

/** Preserve the complete approval projection and paginate only when the
 * native text or block budget requires it. */
function achbotPromotionRichPreviewPages(array $sections,array $displayReserve=[]): array {
    $groups=[];$details=[];
    foreach ($sections as $section) {
        $group=['intro'=>[\AchBot\Presentation\AdminRich\heading($section['heading'])],
            'items'=>$section['items']??[['intro'=>[],'lines'=>$section['lines']]]];
        if (!empty($section['id_details'])) $details[]=$group;else $groups[]=$group;
    }
    $frame=[\AchBot\Presentation\AdminRich\pageIndicatorReserve(),...$displayReserve];
    $pages=\AchBot\Presentation\AdminRich\textPages($groups,$frame);
    if ($details) array_push($pages,...\AchBot\Presentation\AdminRich\textPages($details,$frame));
    return $pages;
}

/** Session-bound inspection pages, shared by working group/campaign
 * settings. The caller owns the token, page action and business state. */
function achbotPromotionContentView(array $pages,array $rows,int $page,callable $pageRow): array {
    $page=min(max(0,$page),count($pages)-1);$blocks=$pages[$page];
    if (count($pages)>1) {
        $blocks[]=\AchBot\Presentation\AdminRich\paragraph(achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>count($pages)]));
        if ($page>0) array_unshift($rows,$pageRow('‹ '.$page,$page-1));
        if ($page+1<count($pages)) array_unshift($rows,$pageRow(($page+2).' ›',$page+1));
    }
    return [\AchBot\Presentation\AdminRich\document($blocks),achbotPromotionKeyboard($rows)];
}

/** Count is captured in the page control, and every current reconstructed
 * page/action is bound by a view fingerprint. Never recount membership
 * or silently substitute changed names, groups, sample or policy.
 * The existing approval token remains the business authorization. */
function achbotPromotionRichPreviewView(array $pages,array $rows,string $identity,string $prefix,?int $count,
    int $page=0,?string $expected=null): array {
    $tag=substr(hash('sha256',json_encode([$identity,$pages,$rows,$count],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE)),0,16);
    if (!isset($pages[$page]) || ($expected!==null && !hash_equals($tag,$expected)))
        throw new DomainException('promotion_preview_stale');
    $blocks=$pages[$page];$countKey=$count??'x';
    if (count($pages)>1) {
        $blocks[]=['type'=>'paragraph','text'=>achbotMessage('phone_admin.page',['page'=>$page+1,'pages'=>count($pages)])];
        $nav=[];
        if ($page>0) $nav[]=achbotPromotionButton('‹ '.$page,$prefix.($page-1).'_'.$countKey.'_'.$tag);
        if ($page+1<count($pages)) {
            $next=$pages[$page+1][0]['text']??null;
            $detail=$next===achbotMessage('payment.promotions.full_user_ids') &&
                ($pages[$page][0]['text']??null)!==$next;
            $nav[]=achbotPromotionButton($detail?achbotMessage('payment.promotions.full_user_ids'):($page+2).' ›',
                $prefix.($page+1).'_'.$countKey.'_'.$tag);
        }
        array_unshift($rows,$nav);
    }
    return [['is_rtl'=>true,'skip_entity_detection'=>true,'blocks'=>$blocks],achbotPromotionKeyboard($rows)];
}

function achbotPromotionInputReportFilter(string $input,int $now): array {
    $input=trim($input);if ($input==='all') return [];
    $out=[];
    foreach (preg_split('/\s+/',$input,-1,PREG_SPLIT_NO_EMPTY) as $part) {
        $p=explode('=',$part,2);
        if (count($p)!==2) throw new InvalidArgumentException('promotion_report_filter');
        $k=$p[0];$v=$p[1];
        if ($k==='last') {
            if (isset($out['since'])) throw new InvalidArgumentException('promotion_report_filter');
            $days=achbotPromotionInputInt($v,1,intdiv(PHP_INT_MAX,86400));
            $out['since']=max(0,$now-$days*86400);
        } elseif (in_array($k,['server','plan'],true) && !isset($out[$k])) $out[$k]=achbotPromotionInputInt($v,1);
        elseif ($k==='route' && !isset($out[$k]) && in_array($v,achbotPromotionRoutes(),true)) $out[$k]=$v;
        elseif ($k==='audience' && !isset($out[$k]))
            $out[$k]=in_array($v,achbotPromotionReportAudienceFilters(),true)?$v:achbotPromotionInputInt($v,1);
        else throw new InvalidArgumentException('promotion_report_filter');
    }
    if (!$out) throw new InvalidArgumentException('promotion_report_filter');
    return $out;
}

/** Return location is presentation-only and belongs to the actor's existing
 * ephemeral editor, never to a persisted promotion or payment rule. */
function achbotPromotionNavigation(?array $editor,string $mode,int $id): ?array {
    $nav=$editor['nav']??null;
    return is_array($nav) && ($nav['mode']??null)===$mode && ($nav['id']??null)===$id &&
        is_string($nav['token']??null) && is_array($nav['back']??null)?$nav:null;
}
function achbotPromotionConfirmationNavigation(string $mode,int $id,?array $nav,?array $browser): array {
    if ($browser!==null) {
        unset($browser['selected_key'],$browser['selected_revision']);
        $browser['screen']='draft_list';$browser['field']=null;
        return ['token'=>bin2hex(random_bytes(8)),'mode'=>$mode,'id'=>$id,
            'back'=>['kind'=>'drafts','browser'=>$browser]];
    }
    if ($nav===null) return ['token'=>bin2hex(random_bytes(8)),'mode'=>$mode,'id'=>$id,
        'back'=>['kind'=>'list','after'=>0,'query'=>null,'archived'=>false]];
    $nav['id']=$id;
    return $nav;
}
function achbotPromotionBrowseState(?array $nav): ?array {
    return $nav===null?null:['token'=>$nav['token'],'draft'=>['mode'=>'browse'],'field'=>null,'nav'=>$nav];
}
function achbotPromotionUserNavigation(array $user,string $mode,int $id): ?array {
    if (!in_array($user['step']??null,['promoEdit','discountArchive'.$id,'grantDiscountUser'.$id],true)) return null;
    $editor=json_decode((string)($user['temp']??''),true);
    return is_array($editor)?achbotPromotionNavigation($editor,$mode,$id):null;
}
function achbotPromotionDetailView(mysqli $db,string $mode,int $id,int $page=0,?int $capturedCount=null,?string $tag=null,?array $nav=null): array {
    if (!in_array($mode,['coupon','gift','topup','reward'],true)) return achbotPromotionDetailSnapshot($db,$mode,$id,$page,$capturedCount,$tag,$nav);
    // Like the financial report, the saved coupon's rule, references and
    // usage must belong to one read-only consistent database observation.
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
        throw new RuntimeException('promotion_detail_snapshot');
    try {
        $view=achbotPromotionDetailSnapshot($db,$mode,$id,$page,$capturedCount,$tag,$nav);
        if (!$db->commit()) throw new RuntimeException('promotion_detail_snapshot');
        return $view;
    } catch (Throwable $error) {$db->rollback();throw $error;}
}
function achbotPromotionDetailSnapshot(mysqli $db,string $mode,int $id,int $page,?int $capturedCount,?string $tag,?array $nav): array {
    $now=time();$rows=[];$pages=null;$identity=null;$count=null;$archived=false;$durationNote=null;
    if ($mode==='segment') {
        require_once __DIR__.'/CustomerGroupEditor.php';
        return achbotGroupSavedDetailView($db,$id,$page,$capturedCount,$tag,$nav);
    } else {
        $r=achbotPromotionAdminRule($db,$id,$mode);if (!$r) throw new DomainException('promotion_missing');
        $status=achbotPromotionAdminStatus($r,$now);$archived=$status==='archived';
        $postEnd=false;$stageCount=0;
        if ($mode==='campaign') {
            require_once __DIR__.'/../Broadcast/CampaignStages.php';
            $postEnd=$status==='ended' && achbotCampaignStageHasFuture($db,$r);
            $stageCount=(int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM broadcast_automations WHERE campaign_id=?','i',[$id])['n'];
        }
        $health=achbotPromotionHealthLabel(achbotPromotionAdminHealth($db,$r,$now));
        // Observation-only countdown. Reserve native page capacity, but never
        // bind elapsed time into the definition or the pagination fingerprint.
        $effectiveEnd=$r['ends_at']===null?null:(int)$r['ends_at'];
        if (in_array($mode,['coupon','gift','topup'],true) && (int)$r['expire_date']>0) $effectiveEnd=$effectiveEnd===null?(int)$r['expire_date']:min($effectiveEnd,(int)$r['expire_date']);
        if (in_array($mode,['campaign','coupon','gift','topup','reward'],true) && in_array($status,['active','scheduled','paused'],true) &&
            $effectiveEnd!==null && $effectiveEnd>$now) {
            $minutes=intdiv($effectiveEnd-$now,60);
            $duration=$minutes===0?achbotMessage('payment.campaigns.duration_short'):
                achbotMessage('payment.campaigns.duration',['days'=>intdiv($minutes,1440),'hours'=>intdiv($minutes%1440,60),'minutes'=>$minutes%60]);
            $durationNote=achbotMessage('payment.campaigns.remaining_duration',['duration'=>$duration]);
        }
        $draftTitle=(string)($r['title']??$r['hash_id']);
        $savedCampaignFacts=in_array($mode,['campaign','coupon','gift','topup','reward'],true)?[
            [achbotMessage('payment.promotions.title'),$draftTitle],
            [\AchBot\Presentation\AdminRich\label('id'),'#'.$id],
            [\AchBot\Presentation\AdminRich\label('status'),$health]
        ]:null;
        if ($mode==='gift') array_unshift($savedCampaignFacts,[achbotMessage('payment.promotions.guide_gift_code'),(string)$r['hash_id']]);
        if ($mode==='coupon') {
            array_unshift($savedCampaignFacts,[achbotMessage('payment.promotions.guide_code'),(string)$r['hash_id']]);
            $savedCampaignFacts[]=[achbotMessage('payment.coupons.configured'),achbotMessage((int)$r['is_active']?'payment.promotions.guide_on':'payment.promotions.guide_off')];
        }
        $body=in_array($mode,['coupon','gift','topup'],true)
            ?achbotMessageHtml('payment.promotions.wallet_status',['kind'=>achbotPromotionKindLabel($mode),
                'name'=>$draftTitle,'state'=>$health])
            :achbotMessageHtml('payment.promotions.status',['name'=>$draftTitle,'state'=>$health])."\n#".$id;
        try {
                $draft=achbotPromotionAdminDraft($r,$mode,$now,true);
                $preview=achbotPromotionAdminPreview($db,$r,$now,false,$tag===null,true);
                if ($preview===null) throw new DomainException('promotion_group_unavailable');
                $count=$preview['count_available']?($tag===null?$preview['count']:$capturedCount):null;
                $preview['count']=$count;$identity=$preview['identity'];
                $sections=achbotPromotionPreviewSections($db,$draft,$r,$preview,$now,achbotPromotionPreviewLiteral($body),savedCampaignFacts:$savedCampaignFacts);
                if ($mode==='coupon') {
                    $quota=achbotDiscountQuotaFacts($db,$id);
                    if ($quota!==null) {
                        $format=static fn(int $n):string=>$n===-1?achbotMessage('payment.promotions.none'):number_format($n);
                        $sections[]=achbotPromotionSavedFactSection(achbotMessage('payment.coupons.quota_current'),[
                            [achbotMessage('payment.promotions.remaining'),$format($quota['remaining'])],
                            [achbotMessage('payment.campaigns.quota_reserved'),$format($quota['held'])],
                            [achbotMessage('payment.campaigns.quota_available'),$format($quota['available'])]
                        ]);
                    }
                    $sections[]=['heading'=>achbotMessage('payment.promotions.reports'),'lines'=>[achbotPromotionCouponUsage($db,$r,$quota)]];
                }
                if (in_array($mode,['gift','topup'],true)) {
                    require_once __DIR__.'/PromotionReports.php';
                    $quota=achbotDiscountQuotaFacts($db,$id);
                    $format=static fn(int $n):string=>$n===-1?achbotMessage('payment.promotions.none'):number_format($n);
                    $sections[]=achbotPromotionSavedFactSection(achbotMessage('payment.promotions.wallet_current_quota'),[
                        [achbotMessage('payment.promotions.remaining'),$format($quota['remaining'])],
                        [achbotMessage('payment.campaigns.quota_reserved'),$format($quota['held'])],
                        [achbotMessage('payment.campaigns.quota_available'),$format($quota['available'])],
                        [achbotMessage('payment.promotions.limit'),$format($quota['user_limit'])]
                    ]);
                    $usage=achbotWalletPromotionReportSnapshot($db,$r,null,null,null,null,null,null);
                    $keys=$mode==='gift'?['gift_redemptions'=>'consumed','recipient_unique'=>'unique','bonus','unknown']:
                        ['paid_count','principal','bonus','pending_bonus'=>'pending','recipient_unique'=>'unique','unknown'];
                    $facts=[];
                    foreach ($keys as $label=>$key) $facts[]=[\AchBot\Presentation\AdminRich\label(is_int($label)?$key:$label),number_format($usage[$key])];
                    $sections[]=achbotPromotionSavedFactSection(achbotMessage('payment.promotions.reports'),$facts);
                }
                $pages=achbotPromotionRichPreviewPages($sections,$durationNote===null?[]:[\AchBot\Presentation\AdminRich\paragraph(str_repeat('0',200))]);
                if ($mode!=='coupon' && (!in_array($status,['ended','archived'],true)||$postEnd) && $preview['token']!==null && !(int)$r['is_active'])
                    $rows[]=[achbotPromotionButton(achbotMessage($mode==='campaign'?($status==='paused'||$postEnd?'payment.campaigns.resume':'payment.campaigns.enable'):'payment.promotions.enable'),'promoState_enable_'.$id.'_'.$preview['token'])];
            } catch (DomainException|InvalidArgumentException|JsonException $e) {
                $body.="\n".achbotPromotionCurrentRuleQuota($r,$now)."\n".achbotMessage('payment.promotions.invalid');
            }
        if ($mode==='coupon') {
            $rows[]=[achbotPromotionButton(achbotMessage('payment.coupons.report'),'promoReport_'.$id)];
            if (!$archived && $r['ended_at']===null)
                $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.coupon_edit'),'promoEdit_coupon_'.$id)];
            $rows[]=[achbotPromotionButton(achbotMessage('payment.coupons.copy'),'copyHashId'.$id)];
            if (!$archived && $r['ended_at']===null) {
                $rows[]=[achbotPromotionButton(achbotMessage('payment.coupons.grant'),'editDGrantUser'.$id)];
                $rows[]=[achbotPromotionButton(achbotMessage((int)$r['is_active']?'payment.promotions.pause':'payment.coupons.resume_short'),
                    'toggleDiscount'.$id.'_'.(int)$r['is_active'].'_'.$r['admin_state_token'].'_0')];
                $rows[]=[achbotPromotionButton(achbotMessage('payment.coupons.archive_rule'),'delDiscountConfirm'.$id)];
            }
        } elseif (!in_array($status,['ended','archived'],true)) {
            $token=substr(achbotPromotionRuleRevision($r),0,24);
            $rows[]=[achbotPromotionButton(achbotMessage($mode==='campaign'?'payment.campaigns.edit':'payment.promotions.edit'),'promoEdit_'.$mode.'_'.$id)];
            if ((int)$r['is_active']) $rows[]=[achbotPromotionButton(achbotMessage($mode==='campaign'?'payment.campaigns.pause':'payment.promotions.pause'),'promoState_pause_'.$id.'_'.$token)];
            $rows[]=[achbotPromotionButton(achbotMessage($mode==='campaign'?'payment.campaigns.end':'payment.promotions.end_now'),'promoAsk_'.$mode.'_end_'.$id.'_'.$token)];
        } elseif ($status==='ended') {
            if ($postEnd) {
                $token=substr(achbotPromotionRuleRevision($r),0,24);
                if ((int)$r['is_active']) $rows[]=[achbotPromotionButton(achbotMessage('payment.campaigns.pause'),'promoState_pause_'.$id.'_'.$token)];
                $rows[]=[achbotPromotionButton(achbotMessage('payment.campaigns.end'),'promoAsk_campaign_end_'.$id.'_'.$token)];
            }
            $rows[]=[achbotPromotionButton(achbotMessage($mode==='campaign'?'payment.campaigns.archive_rule':'payment.promotions.archive'),'promoAsk_'.$mode.'_archive_'.$id.'_'.substr(achbotPromotionRuleRevision($r),0,24))];
        }
        if ($mode==='campaign') {
            // Report, edit, pause/resume, end/archive, Back.
            usort($rows,static fn($a,$b)=>(int)str_starts_with($b[0]['callback_data'],'promoEdit_')<=>(int)str_starts_with($a[0]['callback_data'],'promoEdit_'));
            array_unshift($rows,[achbotPromotionButton(achbotMessage('payment.campaigns.report'),'promoReport_'.$id)]);
            if ($stageCount>0) $rows[]=[achbotPromotionButton(achbotMessage('payment.campaigns.stages'),'promoStageTimeline_'.$id.'_0')];
            if (isset($draft)) $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.copy_to_draft'),
                'promoCopy_campaign_'.$id.'_'.achbotCampaignCopyFingerprint($db,$r))];
        } elseif (in_array($mode,['gift','topup','reward'],true)) {
            array_unshift($rows,[achbotPromotionButton(achbotMessage('payment.promotions.reports'),'promoReport_'.$id)]);
            if ($mode==='gift') $rows[]=[achbotPromotionButton(achbotMessage('payment.coupons.copy'),'copyHashId'.$id)];
        }
    }
    $rows[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.back'),$nav!==null?'promoBack_'.$nav['token']:($mode==='coupon'?($archived?'discount_codes_archived':'discount_codes'):($archived?'promoArchive_':'promoList_').$mode.'_0'))];
    if ($pages!==null) {
        $code=['campaign'=>'c','gift'=>'g','topup'=>'t','reward'=>'r','segment'=>'s','coupon'=>'o'][$mode];
        $view=achbotPromotionRichPreviewView($pages,$rows,$identity,'promoV_'.$code.'_'.$id.'_',$count,$page,$tag);
        if ($page===0 && $durationNote!==null) array_splice($view[0]['blocks'],2,0,[\AchBot\Presentation\AdminRich\paragraph($durationNote)]);
        return $view;
    }
    if ($tag!==null) throw new DomainException('promotion_preview_stale');
    if (in_array($mode,['campaign','coupon','gift','topup','reward'],true)) {
        // A malformed saved policy has no trustworthy full projection.
        // Keep the independently known identity, lifecycle and stored quota
        // native without substituting defaults or offering an Enable action.
        $remaining=(int)$r['expire_count'];
        $savedCampaignFacts[]=[achbotMessage('payment.promotions.remaining'),
            $remaining===-1?achbotMessage('payment.promotions.none'):number_format($remaining)];
        $blocks=[\AchBot\Presentation\AdminRich\heading(achbotMessage(match($mode){'coupon'=>'payment.coupons.saved_title','campaign'=>'payment.campaigns.saved_title',default=>'payment.promotions.wallet_view'})),
            \AchBot\Presentation\AdminRich\facts($savedCampaignFacts,'right'),
            \AchBot\Presentation\AdminRich\paragraph(achbotMessage('payment.promotions.invalid'))];
        if ($mode==='coupon') $blocks[]=\AchBot\Presentation\AdminRich\paragraph(achbotPromotionCouponUsage($db,$r));
        if ($durationNote!==null) array_splice($blocks,2,0,[\AchBot\Presentation\AdminRich\paragraph($durationNote)]);
        return [\AchBot\Presentation\AdminRich\document($blocks),achbotPromotionKeyboard($rows)];
    }
    return [$body,achbotPromotionKeyboard($rows)];
}

function achbotPromotionCouponUsage(mysqli $db,array $row,?array $quota=null): string {
    $usage=achbotProviderRow($db,"SELECT COALESCE(SUM(state='held'),0) AS held,
        COALESCE(SUM(state IN ('consumed','restored')),0) AS consumed,COALESCE(SUM(state='restored'),0) AS restored
        FROM discount_redemptions WHERE discount_id=?",'i',[(int)$row['id']]);
    try {
        $legacyCount=count(achbotDiscountLegacyUses($row));
    } catch (RuntimeException $error) {
        $legacyCount=achbotMessage('payment.discounts.admin_history_invalid');
        achbotDiagnosticEvent('achbot.finance.discount_history_invalid',[
            'discount_id'=>(int)$row['id']
        ]+achbotDiagnosticLocalFailure($error),'warning');
    }
    $held=$quota['held']??(int)$usage['held'];
    $available=$quota['available']??((int)$row['expire_count']===-1?-1:max(0,(int)$row['expire_count']-$held));
    return achbotPromotionPreviewLiteral(achbotMessageHtml('payment.discounts.admin_usage',[
        'available'=>$available===-1?achbotMessage('payment.discount_administration.add_discount_code.text.5e6ee5eaa1'):$available,
        'held'=>$held,'consumed'=>(int)$usage['consumed'],'restored'=>(int)$usage['restored'],
        'legacy'=>$legacyCount]));
}
