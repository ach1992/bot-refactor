<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/DiscountUsage.php';
require_once __DIR__.'/../Customers/Segments.php';
require_once __DIR__.'/CommercialConditions.php';
require_once __DIR__.'/BenefitPatterns.php';

/** Canonical rule configuration. Missing or retired commercial policy
 * must be reconciled before cutover, never inferred at admission. */
function achbotPromotionRuleConfig(array $rule,int $now): array {
    $mode=$rule['rule_mode']??'coupon';
    if (!in_array($mode,['coupon','campaign','gift','topup','reward'],true)) throw new InvalidArgumentException('promotion_rule_mode');
    if (($rule['rule_config']??null)===null)
        throw new InvalidArgumentException('promotion_rule_config_missing');
    $c=json_decode((string)$rule['rule_config'],true,512,JSON_THROW_ON_ERROR);
    if (!is_array($c)) throw new InvalidArgumentException('promotion_rule_config');
    if ($mode!=='campaign'&&array_key_exists('campaign_id',$c)) achbotAudienceInt($c['campaign_id'],1);
    if (in_array($mode,['gift','topup'],true)) {
        achbotAudienceFields($c,[],['audience','segments','campaign_id',...($mode==='topup'?['transaction_conditions','benefit_pattern']:[])]);
        if (array_key_exists('transaction_conditions',$c)) {
            if (!is_array($c['transaction_conditions'])) throw new InvalidArgumentException('commercial_condition_tree');
            achbotCommercialConditionValidate($c['transaction_conditions'],'topup');
        }
        if (array_key_exists('benefit_pattern',$c)) {
            if (!is_array($c['benefit_pattern'])) throw new InvalidArgumentException('benefit_pattern_shape');
            achbotBenefitPatternValidate($c['benefit_pattern'],$mode);
        }
        if (isset($c['audience'])) achbotAudienceValidate($c['audience'],$now);
        if (isset($c['segments'])) $c['segments']=achbotAudienceIds($c['segments']);
        return $c;
    }
    $optional=['scope','segments','volume','days','public_title','public_description','subject_conditions','transaction_conditions','benefit_pattern','subject_limit'];
    if (achbotCommercialAudienceMigrationRequired($rule,$c))
        throw new InvalidArgumentException($mode==='coupon'?'promotion_coupon_audience_migration':'promotion_campaign_audience_migration');
    if ($mode==='coupon' && achbotCouponTargetMigrationRequired($rule))
        throw new InvalidArgumentException('promotion_coupon_target_migration');
    if ($mode==='campaign') $optional[]='authoring';
    else $optional[]='campaign_id';
    if ($mode==='reward') {
        $optional[]='reward_delivery';
        if (isset($c['days'])||isset($c['volume'])) throw new InvalidArgumentException('promotion_reward_money_only');
        if (array_key_exists('reward_delivery',$c)&&$c['reward_delivery']!=='per_item')
            throw new InvalidArgumentException('promotion_reward_delivery');
    }
    achbotAudienceFields($c,['routes','stack'],$optional);
    foreach (['subject','transaction'] as $domain) if (array_key_exists($domain.'_conditions',$c)) {
        $tree=$c[$domain.'_conditions'];
        if (!is_array($tree)) throw new InvalidArgumentException('commercial_condition_tree');
        achbotCommercialConditionValidate($tree,$domain);
    }
    if (array_key_exists('authoring',$c)) {
        $a=$c['authoring'];
        if (!is_array($a)) throw new InvalidArgumentException('promotion_authoring');
        achbotAudienceFields($a,[],['initial_quota','start_on_activation','relative_duration']);
        if (array_key_exists('initial_quota',$a)) achbotAudienceInt($a['initial_quota'],-1,2147483647);
        if (array_key_exists('start_on_activation',$a) && !is_bool($a['start_on_activation']))
            throw new InvalidArgumentException('promotion_authoring');
        if (array_key_exists('relative_duration',$a)) achbotAudienceInt($a['relative_duration'],1);
    }
    foreach (['public_title','public_description'] as $key) if (array_key_exists($key,$c)) {
        if (!is_string($c[$key]) || !mb_check_encoding($c[$key],'UTF-8') ||
            trim($c[$key])==='' || mb_strlen($c[$key],'UTF-8')>($key==='public_title'?255:4096))
            throw new InvalidArgumentException('promotion_public_text');
    }
    if (!is_array($c['routes']) || !is_bool($c['stack']) ||
        ($mode==='coupon' && in_array('auto_renew',$c['routes'],true)))
        throw new InvalidArgumentException('promotion_rule_routes');
    achbotPromotionValidateRoutes($c['routes'],isset($c['benefit_pattern'])?null:($c['volume']??null),isset($c['benefit_pattern'])?null:($c['days']??null));
    if (array_key_exists('subject_limit',$c)) achbotAudienceInt($c['subject_limit'],0,2147483647);
    if (array_key_exists('scope',$c)) achbotAudienceOrderScope($c['scope']);
    if (array_key_exists('segments',$c)) $c['segments']=achbotAudienceIds($c['segments']);
    foreach (['volume','days'] as $field) if (array_key_exists($field,$c)) {
        if (!is_array($c[$field])) throw new InvalidArgumentException('promotion_unit_effect');
        achbotBenefitPatternUnitValidate($c[$field]);
    }
    if (array_key_exists('benefit_pattern',$c)) {
        if (!is_array($c['benefit_pattern'])) throw new InvalidArgumentException('benefit_pattern_shape');
        achbotBenefitPatternValidate($c['benefit_pattern'],$mode,$c['routes']);
    }
    return $c;
}

/** The unchanged original coupon terms remain valid historical evidence.
 * New rule facts pin the normalized policy plus selected segment revisions. */
function achbotPromotionTerms(array $rule,int $now): ?array {
    $terms=achbotDiscountTerms($rule);
    if ($terms===null) return null;
    try {
        $c=achbotPromotionRuleConfig($rule,$now);
        $start=achbotDiscountInteger($rule['starts_at']??null,0,PHP_INT_MAX);
        $end=$rule['ends_at']===null?null:achbotDiscountInteger($rule['ends_at'],1,PHP_INT_MAX);
        if ($start===null || ($rule['ends_at']!==null && ($end===null || $end<=$start))) return null;
        $mode=$rule['rule_mode'];
        if (in_array($mode,['gift','topup'],true) &&
            (($terms['amount']<=0 && !isset($c['benefit_pattern'])) || $terms['target']!=='all' || $terms['target_id']!==0 ||
                ($mode==='gift' && ($terms['type']!=='amount' || $terms['min']!==0 || $terms['max']!==0))))
            return null;
        if (!achbotPromotionHasConfiguredBenefit($terms['amount'],$c)) return null;
        return $terms+['mode'=>$mode,'config'=>$c,'title'=>(string)($rule['title']??($mode==='coupon'?$rule['hash_id']:'')),
            'start'=>$start,'end'=>$end,'priority'=>(int)$rule['priority']];
    } catch (InvalidArgumentException|TypeError|JsonException|DomainException $e) {return null;}
}
function achbotPromotionRuleActive(array $rule,array $terms,int $now): bool {
    return $rule['archived_at']===null && (int)$rule['is_active']===1 &&
        ($rule['ended_at']??null)===null && ($terms['expires']===0 || $terms['expires']>$now) &&
        ($terms['start']??0)<=$now && (($terms['end']??null)===null || $terms['end']>$now);
}
function achbotPromotionTargetAllowed(array $rule,array $q,array $plan,array $config): bool {
    // The actual checkout server, rather than a stored plan-server alias,
    // is the canonical server dimension. Retired targets are reconciled
    // before cutover, never interpreted as an alternate execution policy.
    if (($rule['target_type']??'all')!=='all' || (int)($rule['target_id']??0)!==0) return false;
    foreach (['servers'=>$q['server_id'],'plans'=>$q['plan_id'],'categories'=>(int)$plan['catid']] as $field=>$value)
        if (isset($config['scope'][$field]) && !in_array($value,$config['scope'][$field],true)) return false;
    return true;
}
/** Retired audience forms are valid historical evidence, not a future
 * coupon/campaign authoring contract. Other modes keep their own policy. */
function achbotCommercialAudienceMigrationRequired(array $rule,array $config): bool {
    return in_array($rule['rule_mode']??$rule['mode']??'coupon',['campaign','coupon','reward'],true) &&
        (($rule['audience_type']??'all')!=='all' || (int)($rule['audience_user_id']??0)!==0 ||
            array_key_exists('audience',$config));
}

function achbotCouponTargetMigrationRequired(array $rule): bool {
    return ($rule['rule_mode']??$rule['mode']??'coupon')==='coupon' &&
        (($rule['target_type']??'all')!=='all' || (int)($rule['target_id']??0)!==0);
}

/** Shared audience evaluator. Commercial authoring/admission uses named
 * groups; the other supported modes retain their existing policy. */
function achbotPromotionAudienceDefinition(mysqli $db,array $rule,array $config,int $now,bool $locked=false,bool $inspect=false): ?array {
    if ($inspect && $locked) throw new LogicException('promotion_inspection_readonly');
    $mode=$rule['audience_type']?:'all';
    if (achbotCommercialAudienceMigrationRequired($rule,$config)) return null;
    $parts=[];
    if ($mode==='user') {
        if ((int)$rule['audience_user_id']<=0) return null;
        $parts[]=['kind'=>'users','ids'=>[(int)$rule['audience_user_id']]];
    } elseif ($mode!=='all') {
        try {$parts[]=achbotAudienceCategory($mode);} catch (InvalidArgumentException $e) {return null;}
    }
    $inlineDependencies=[];
    if (isset($config['audience'])) {
        $inline=achbotAudienceResolveReferences($db,$config['audience'],$now,$locked);
        $parts[]=$inline['definition'];$inlineDependencies=$inline['dependencies'];
    }
    $required=$parts?['kind'=>'all','conditions'=>$parts]:['kind'=>'everyone'];
    $snapshots=[];$references=[];$complete=true;
    if (isset($config['segments'])) {
        $ids=$config['segments'];sort($ids,SORT_NUMERIC);$groups=[];
        foreach ($ids as $id) {
            try {$s=achbotSegmentRead($db,$id,$now,$locked);}
            catch (DomainException|InvalidArgumentException|JsonException $e) {
                if (!$inspect) throw $e;
                $s=null;
            }
            if ($s===null) {
                if (!$inspect) return null;
                // Metadata alone is not a usable group definition.
                // Preserve the selected ID and any known literal name.
                $row=achbotProviderRow($db,'SELECT title FROM customer_segments WHERE id=?','i',[$id]);
                $references[]=['id'=>$id,'title'=>$row['title']??null,'available'=>false];
                $complete=false;continue;
            }
            $snapshots[]=$s;$groups[]=$s['definition'];
            if ($inspect) $references[]=$s+['available'=>true];
        }
        $parts[]=['kind'=>'any','conditions'=>$groups];
    }
    $result=['definition'=>$complete?($parts?['kind'=>'all','conditions'=>$parts]:['kind'=>'everyone']):null,
        'segments'=>$snapshots,'required'=>$required];
    if ($inlineDependencies) {
        $result['inline_definition']=$inline['definition'];
        $result['inline_dependencies']=$inlineDependencies;
    }
    if ($inspect) $result['references']=$references;
    return $result;
}

/** Evaluate the required AND policy and the named OR group using the
 * captured revisions. At admission evaluate every group, not just the
 * first positive match; this evidence belongs to the original operation. */
function achbotPromotionAudienceLocked(mysqli $db,array $rule,array $config,int $uid,int $now,?array &$attribution=null,bool $capture=false): ?array {
    $policy=achbotPromotionAudienceDefinition($db,$rule,$config,$now,true);
    if ($policy===null) return null;
    if (!$capture)
        return achbotAudienceMatches($db,$uid,$policy['definition'],$now,true)?$policy['segments']:null;
    if (!achbotAudienceMatches($db,$uid,$policy['required'],$now,true)) return null;
    $matched=[];
    foreach ($policy['segments'] as $segment)
        if (achbotAudienceMatches($db,$uid,$segment['definition'],$now,true))
            $matched[]=['id'=>$segment['id'],'revision'=>$segment['revision']];
    if ($policy['segments'] && !$matched) return null;
    $attribution=['rule_id'=>(int)$rule['id'],'classification'=>$rule['audience_type']?:'all',
        'inline'=>isset($config['audience']),'segments'=>$matched];
    // Required inline references are not optional named-group attribution.
    // Preserve their actual frozen graph and revisions in the admitted
    // fact; existing claims without inline references keep their shape.
    if (isset($policy['inline_dependencies'])) {
        $attribution['inline_definition']=$policy['inline_definition'];
        $attribution['inline_dependencies']=$policy['inline_dependencies'];
    }
    return $policy['segments'];
}
/** Shared effect definition for preview, campaign and coupon calculation. */
function achbotPromotionEffects(array $terms,array $config,?array $selected=null): array {
    $effects=['min_price'=>$terms['min']];
    $money=achbotBenefitPatternMoney($terms,$selected);
    if ($money!==null) $effects['price']=$money;
    $units=isset($config['benefit_pattern'])?($selected['effects']??[]):$config;
    foreach (['days','volume'] as $key) if (isset($units[$key])) $effects[$key]=$units[$key];
    return $effects;
}

/** Shared route, target, time and monetary preconditions. */
function achbotPromotionQuoteTerms(array $rule,array $q,array $plan,int $now,bool $automatic,?string &$reason=null): ?array {
    $reason='discount_not_found';
    $terms=achbotPromotionTerms($rule,$now);
    if ($terms===null || !achbotPromotionRuleActive($rule,$terms,$now)) return null;
    $config=$terms['config'];
    if (in_array($terms['mode']??'coupon',['gift','topup'],true)) return null;
    $route=achbotPromotionRoute($q,$automatic);
    if (!in_array($route,$config['routes'],true) || !achbotPromotionTargetAllowed($rule,$q,$plan,$config)) {
        $reason='discount_not_for_service';return null;
    }
    if ($q['price']<$terms['min']) {$reason='discount_min_price';return null;}
    return $terms;
}

/** Same rule evaluation for campaign selection and definitive admission.
 * One quote is the base stage, not the mutable displayed final amount. */
function achbotPromotionEvaluateLocked(mysqli $db,array $rule,int $uid,array $q,array $plan,int $now,bool $automatic=false,?string &$reason=null,?array &$attribution=null,bool $capture=false): ?array {
    $uncertain=false;
    return achbotPromotionEvaluate($db,$rule,$uid,$q,$plan,$now,$automatic,true,null,$reason,$uncertain,$attribution,$capture);
}

/** Resolve one actual target context for Boolean conditions and numerical
 * history alike. A missing exact identity cannot qualify a subject basis. */
function achbotPromotionSubjectHistoryContext(mysqli $db,array $q,int $uid,array $node,bool $locked,?array &$identity,bool &$identityRead): ?array {
    if (($q['order_id']??0)<=0) return null;
    if (!$identityRead) {
        $identity=achbotServiceSubjectHistoryRead($db,$uid,$q['order_id'],$q['server_id']);
        $identityRead=true;
    }
    if ($identity===null) return null;
    return ['userid'=>$uid,'order_id'=>$q['order_id'],'identity'=>$identity,
        'mode'=>$node['kind']==='subject_topup_activity'?'topup_anchor':$node['identity'],
        'current'=>$q['_subject']??[]]+array_intersect_key($node,['admission'=>true,'continuous'=>true,'reset_on_end'=>true]);
}
/** The same policy sequence is used in admission and observation. A
 * prospective group is transient and is OR-composed with named groups,
 * just as a future additional saved group would be. Only observation
 * accepts it. The persisted representation and lock order are unchanged. */
function achbotPromotionEvaluate(mysqli $db,array $rule,int $uid,array $q,array $plan,int $now,bool $automatic,
    bool $locked,?int $userRowId,?string &$reason,bool &$uncertain,?array &$attribution=null,bool $capture=false,
    ?array $prospectiveGroup=null,?array &$ruleMemo=null,?array &$progress=null): ?array {
    $uncertain=false;
    if ($locked && (!isset($rule['id']) || $prospectiveGroup!==null))
        throw new LogicException('promotion_hypothetical_admission');
    $terms=achbotPromotionQuoteTerms($rule,$q,$plan,$now,$automatic,$reason);
    if ($terms===null) return null;
    $config=$terms['config'];$route=achbotPromotionRoute($q,$automatic);
    // Proposed payment selection is separate from historical verified
    // funding. Automatic renewal uses its existing internal Wallet route.
    if ($automatic) $q['_payment']=achbotSelectedPaymentMethodFacts('wallet',null);
    elseif (isset($q['policy']['service_payment'])) $q['_payment']=$q['policy']['service_payment'];
    $memo=[];$identity=$q['_subject_identity']??null;$identityRead=$locked||$identity!==null;
    $history=static function(array $node) use ($db,$q,$uid,$now,$locked,&$memo,&$identity,&$identityRead): ?bool {
        $subject=achbotPromotionSubjectHistoryContext($db,$q,$uid,$node,$locked,$identity,$identityRead);
        if ($subject===null) return null;
        $key=achbotServiceJson(array_diff_key($node,['negated'=>true]));
        if (!array_key_exists($key,$memo))
            $memo[$key]=achbotAudienceActivityFacts($db,$node['value'],$now,[$uid],$locked,$subject)[$uid];
        return $memo[$key];
    };
    $condition=achbotCommercialConditionsFact($config,$q,$history);
    if ($condition===false || ($locked && $condition===null)) {
        $reason='discount_not_for_service';return null;
    }
    $audienceUnknown=$condition===null?'promotion_commercial_condition_unknown':null;$held=null;
    $cache=!$locked&&$ruleMemo!==null&&in_array($rule['rule_mode']??null,['campaign','coupon','reward'],true);
    $key=$rule['id']??'prospective';
    if ($locked) {
        $segments=achbotPromotionAudienceLocked($db,$rule,$config,$uid,$now,$attribution,$capture);
        if ($segments===null) {$reason='discount_not_for_user';return null;}
    } else {
        // Immutable policies survive their caller-owned read scope.
        // Per-customer observations are confined to the current work page.
        if ($cache&&array_key_exists($key,$ruleMemo['policies']??[])) $policy=$ruleMemo['policies'][$key];
        else {
            $policy=achbotPromotionAudienceDefinition($db,$rule,$config,$now,false,true);
            if ($cache) $ruleMemo['policies'][$key]=$policy;
        }
        $segments=$policy['segments']??[];
        if ($policy===null || $policy['definition']===null || $userRowId===null) {
            $audienceUnknown='promotion_audience_unavailable';
        } else {
            $definition=$policy['definition'];
            if ($prospectiveGroup!==null) {
                $groups=array_column($segments,'definition');$groups[]=$prospectiveGroup;
                $definition=['kind'=>'all','conditions'=>[$policy['required'],['kind'=>'any','conditions'=>$groups]]];
            }
            if ($cache&&!array_key_exists($key,$ruleMemo['matches'])) {
                try {
                    [$where,$params]=achbotAudienceIn('u.id',$ruleMemo['rows']);
                    $matches=[];
                    achbotAudienceVisit($db,$definition,$now,['where'=>$where,'params'=>$params],
                        static function(array $page)use(&$matches):bool {
                            foreach ($page as $row) $matches[$row['id']]=$row['matched'];
                            return true;
                        });
                    $ruleMemo['matches'][$key]=$matches;
                } catch (RuntimeException $e) {
                    if ($e instanceof AchbotProviderStorageException) throw $e;
                    // A customer-specific unusable fact must not poison
                    // unrelated requests in this page. Evaluate those
                    // actual candidates individually with the same owner.
                    $ruleMemo['matches'][$key]=null;
                }
            }
            $pageFacts=$cache?$ruleMemo['matches'][$key]:null;
            if ($pageFacts!==null) {
                if (!array_key_exists($userRowId,$pageFacts)) throw new RuntimeException('payment_policy_customer_fact');
                $matched=$pageFacts[$userRowId];
            } else $matched=achbotAudienceMatchFact($db,$userRowId,$definition,$now);
            if ($matched===false) {$reason='discount_not_for_user';return null;}
            if ($matched===null) $audienceUnknown='promotion_audience_unknown';
        }
        // An unresolved audience cannot affect the quote when independent
        // capacity or benefit evidence already rules this candidate out.
    }
    if (isset($rule['id'])) {
        if ($cache) {
            $held=$ruleMemo['held'][$key]??=achbotDiscountHeldLocked($db,(int)$rule['id'],false);
            if (!array_key_exists($key,$ruleMemo['capacities']))
                $ruleMemo['capacities'][$key]=achbotDiscountCapacityPage($db,$rule,$ruleMemo['uids'],$held);
            if (!array_key_exists($uid,$ruleMemo['capacities'][$key])) throw new RuntimeException('payment_policy_customer_fact');
            $capacity=$ruleMemo['capacities'][$key][$uid];
        } else {
            if (!$locked&&(int)$rule['expire_count']!==-1)
                $held=achbotDiscountHeldLocked($db,(int)$rule['id'],false);
            $capacity=achbotDiscountCapacityLocked($db,$rule,$uid,$locked,$held);
        }
    } else {
        // An uncreated rule has no reservation journal or grants.
        $capacity=(int)$rule['expire_count']===0?'discount_not_found':
            ((int)$rule['can_use']===0?'discount_user_limit':null);
    }
    if ($capacity!==null) {$reason=$capacity;return null;}
    // Independent subject allowance, not a milestone identity. Evaluate
    // after global/customer capacity so unknown subject evidence cannot
    // make an already-exhausted offer appear conditionally available.
    if (isset($config['subject_limit'])&&($q['kind']??null)!=='BUY') {
        $subject=achbotPromotionSubjectHistoryContext($db,$q,$uid,['kind'=>'subject_activity','identity'=>'physical'],
            $locked,$identity,$identityRead);
        $limit=$config['subject_limit'];
        $available=$limit===0?false:($subject===null?null:(isset($rule['id'])?
            achbotDiscountSubjectCapacity($db,$rule,$uid,$subject['identity'],$limit,$locked):true));
        if ($available!==true) {
            $uncertain=!$locked&&$available===null;
            $reason=$uncertain?'promotion_subject_quota_unknown':'discount_user_limit';return null;
        }
    }
    $historyValue=null;$subject=null;
    $pattern=$config['benefit_pattern']??[];
    if (achbotBenefitPatternCycle($pattern,$now)===null) {$reason='discount_not_for_service';return null;}
    $basis=achbotBenefitPatternHistoryAt($config,$now);
    if (achbotBenefitPatternHistory($config)!==null&&$basis===null) {$reason='discount_not_for_service';return null;}
    if ($basis!==null) {
        $subject=$basis['kind']==='activity'?null:achbotPromotionSubjectHistoryContext($db,$q,$uid,$basis,$locked,$identity,$identityRead);
        $q['_category_id']=(int)($plan['catid']??0);
        $qualification=achbotBenefitCandidateQualifies($pattern,$basis,$q,$terms['mode'],$now,$subject,$automatic);
        if ($qualification!==true) {
            $uncertain=!$locked&&$qualification===null;
            $reason=$uncertain?'promotion_benefit_history_unknown':'discount_not_for_service';return null;
        }
        if ($basis['kind']==='activity'&&$cache) {
            $basisKey=achbotServiceJson($basis);
            if (!array_key_exists($basisKey,$ruleMemo['benefit_values']??[]))
                $ruleMemo['benefit_values'][$basisKey]=achbotAudienceActivityValues($db,achbotBenefitHistoryNode($basis,$terms['mode']),$now,$ruleMemo['uids'],false);
            $historyValue=$ruleMemo['benefit_values'][$basisKey][$uid]??null;
        } else $historyValue=achbotBenefitHistoryValue($db,$basis,$terms['mode'],$uid,$now,$locked,$subject);
        // Optional read projection is derived from the very same known
        // qualification, history, capacity, tier and award identities.
        // Never attach it to a sealed quote or use it to authorize service.
        if (!$locked&&$progress!==null&&$terms['mode']==='reward'&&$audienceUnknown===null&&$historyValue!==null) {
            $next=achbotBenefitPatternNextCount($pattern,$historyValue);
            if ($next!==null) {
                $progressReason=null;$progressDetail=null;
                $future=achbotPromotionEligibleFact($rule,$terms,$config,$route,$q,$segments,$now,$progressReason,$progressDetail,$next);
                if ($future!==null&&isset($pattern['cadence'])) {
                    $award=achbotBenefitAwardDescriptor($pattern,$future['pattern'],$now,$subject);
                    if ($award===null) $future=null;
                    else {
                        $future['award']=$award;
                        if (isset($rule['id'])&&!achbotBenefitAwardAvailable($db,$future,$uid,false)) $future=null;
                    }
                }
                if ($future!==null&&achbotBenefitCandidatePaymentFact($config,$q,$terms['mode'],$automatic)===true) {
                    $leaf=$basis['kind']==='activity'?$basis:$basis['value'];
                    $progress=['rule_id'=>isset($rule['id'])?(int)$rule['id']:null,
                        'verified_count'=>$historyValue,'next_threshold'=>$next,
                        'measure'=>$leaf['measure'],'metrics'=>$leaf['metrics'],'scope'=>$basis['kind']==='activity'?'customer':'subscription',
                        'public_title'=>$config['public_title']??null,'status'=>'observed_conditional'];
                }
            }
        }
        $historyValue=achbotBenefitProjectedValue($pattern,$basis,$historyValue,$q);
        if ($historyValue===null) {
            $uncertain=!$locked;$reason=$locked?'discount_not_for_service':'promotion_benefit_history_unknown';return null;
        }
    }
    $detail=null;
    $fact=achbotPromotionEligibleFact($rule,$terms,$config,$route,$q,$segments,$now,$reason,$detail,$historyValue);
    if ($fact!==null&&isset($pattern['cadence'])) {
        $award=achbotBenefitAwardDescriptor($pattern,$fact['pattern'],$now,$subject);
        if ($award===null) {
            $uncertain=!$locked;$reason=$uncertain?'promotion_benefit_history_unknown':'discount_not_for_service';return null;
        }
        $fact['award']=$award;
        if (isset($rule['id'])&&!achbotBenefitAwardAvailable($db,$fact,$uid,$locked)) {
            $reason='discount_user_limit';return null;
        }
    }
    if ($fact!==null&&achbotBenefitCandidateNeedsPayment($config)&&
        achbotBenefitCandidatePaymentFact($config,array_replace($q,['price'=>$q['price']-$fact['saving']]),$terms['mode'],$automatic)!==true) {
        $reason='discount_not_for_service';return null;
    }
    if (!$locked && $audienceUnknown!==null && ($fact!==null || $detail==='promotion_cross_addon_native_unavailable')) {
        $uncertain=true;$reason=$audienceUnknown;return null;
    }
    if (!$locked && $detail==='promotion_cross_addon_native_unavailable') {
        $uncertain=true;$reason=$detail;
    }
    if (!$locked && $detail==='promotion_no_effect') $reason=$detail;
    if (!$locked&&$fact!==null&&isset($rule['id']))
        $fact['observed_held']=$held??achbotDiscountHeldLocked($db,(int)$rule['id'],false);
    return $fact;
}

/** Pure shared fact composition after the same target, audience and
 * capacity policy is established. Browsing never reserves allowance. */
function achbotPromotionEligibleFact(array $rule,array $terms,array $config,string $route,array $q,array $segments,int $now,?string &$reason=null,?string &$detail=null,?int $historyValue=null): ?array {
    $detail=null;
    $mode=$rule['rule_mode']??'coupon';
    $selected=achbotBenefitPatternResolve($terms,$q,$historyValue);
    if (isset($config['benefit_pattern'])&&$selected===null) {$detail='promotion_no_effect';return null;}
    if ($mode==='reward') {
        try {$reward=achbotServiceRewardAmount($q,achbotBenefitPatternMoney($terms,$selected),
            ($config['reward_delivery']??null)==='per_item',$q['quantity']);}
        catch (DomainException $e) {$reason='discount_not_for_service';$detail=$e->getMessage();return null;}
        if ($reward<=0) {$detail='promotion_no_effect';return null;}
        require_once __DIR__.'/PromotionAdministration.php';
        return (isset($rule['id'])?['id'=>(int)$rule['id'],'revision'=>achbotPromotionRuleRevision($rule)]:[])+
            ['base'=>$q['price'],'saving'=>0,'reward'=>$reward,'terms'=>$terms,'route'=>$route,'segments'=>$segments]+
            ($selected===null?[]:['pattern'=>$selected]);
    }
    $effects=achbotPromotionEffects($terms,$config,$selected);
    try {
        $benefits=achbotPromotionBenefits($q,$effects,achbotUnitDurationLimit($now),achbotQuoteVolumeLimit($q));
        achbotPromotionRequireCrossAddon($q,$benefits,$now);
    } catch (DomainException $e) {$reason='discount_not_for_service';$detail=$e->getMessage();return null;}
    if ($benefits['saving']===0 && $benefits['bonus_days']===0 && $benefits['bonus_volume']===0) {$detail='promotion_no_effect';return null;}
    $fact=(isset($rule['id'])?['id'=>(int)$rule['id']]:[])+['base'=>$q['price'],'saving'=>$benefits['saving'],'terms'=>$terms];
    $fact+=['route'=>$route,'segments'=>$segments];
    if ($selected!==null) $fact['pattern']=$selected;
    if ($mode==='campaign' || isset($effects['days']) || isset($effects['volume']))
        $fact+=['base_days'=>$q['days'],'base_volume'=>$q['volume'],
            'days'=>$benefits['days'],'volume'=>$benefits['volume']];
    return $fact;
}
/** Locate currently enabled campaign candidates using indexed mode/active
 * fields. Lock in ID order (same order as multi-rule hold/consume), then
 * evaluate in explicit priority order. No arbitrary count limit. */
function achbotPromotionActiveCandidates(mysqli $db,int $now,string $mode='campaign'): array {
    if (!in_array($mode,['campaign','reward'],true)) throw new LogicException('promotion_candidate_mode');
    $s=achbotProviderStatement($db,"SELECT * FROM discounts WHERE rule_mode=? AND is_active=1
        AND archived_at IS NULL AND ended_at IS NULL AND starts_at<=? AND (ends_at IS NULL OR ends_at>?) ORDER BY id",'sii',[$mode,$now,$now]);
    $candidates=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
    return $candidates;
}
function achbotPromotionHasSubjectConditions(array $q): bool {
    foreach (array_filter([$q['policy']['campaign']??null,...($q['policy']['discounts']??[]),$q['policy']['service_reward']??null]) as $fact)
        if (achbotPromotionConfigNeedsSubject($fact['terms']['config']??[])) return true;
    return false;
}
function achbotPromotionQuoteHasSubjectObservation(array $q,string $route): bool {
    foreach (array_filter([$q['policy']['campaign']??null,...($q['policy']['discounts']??[]),$q['policy']['service_reward']??null]) as $fact)
        if (achbotPromotionNeedsSubjectObservation($fact['terms']??[],$route)) return true;
    return false;
}
function achbotPromotionConfigNeedsSubject(array $c,bool $nativeOnly=false): bool {
    if (!$nativeOnly && isset($c['subject_limit'])) return true;
    if (isset($c['subject_conditions'])&&(!$nativeOnly||achbotCommercialConditionNeedsNative($c['subject_conditions']))) return true;
    $basis=achbotBenefitPatternHistory($c);
    return $basis!==null&&$basis['kind']!=='activity'&&(!$nativeOnly||achbotCommercialConditionNeedsNative($basis)||
        (!empty($c['benefit_pattern']['candidate'])&&isset($basis['admission'])&&achbotCommercialConditionNeedsNative($basis['admission'])));
}
function achbotPromotionConfigNeedsPayment(array $c): bool {
    return (isset($c['transaction_conditions'])&&achbotCommercialConditionNeedsPayment($c['transaction_conditions']))||
        achbotBenefitCandidateNeedsPayment($c);
}
function achbotPromotionNeedsSubjectObservation(array $terms,string $route): bool {
    $c=$terms['config']??[];
    return in_array($route,$c['routes']??[],true) &&
        achbotPromotionConfigNeedsSubject($c,true);
}
function achbotPromotionQuoteNeedsSubjectContext(mysqli $db,string $route,int $now,bool $nativeOnly=false): bool {
    foreach (array_merge(achbotPromotionActiveCandidates($db,$now),achbotPromotionActiveCandidates($db,$now,'reward')) as $r) {
        $terms=achbotPromotionTerms($r,$now);
        if ($terms!==null && achbotPromotionRuleActive($r,$terms,$now) &&
            in_array($route,$terms['config']['routes'],true) && achbotPromotionConfigNeedsSubject($terms['config'],$nativeOnly)) return true;
    }
    return false;
}
function achbotPromotionPriorityCompare(array $a,array $b): int {
    return ((int)$b['priority']<=>(int)$a['priority'])?:((int)$a['id']<=>(int)$b['id']);
}
function achbotPromotionCandidateRulesLocked(mysqli $db,array $q,array $plan,int $now,bool $automatic=false,string $mode='campaign'): array {
    $candidates=achbotPromotionActiveCandidates($db,$now,$mode);
    $rules=[];$route=achbotPromotionRoute($q,$automatic);
    // Narrow by the source-owned commercial route/target before acquiring
    // rule locks. The locked evaluation still checks the current policy,
    // audience, exact units and capacity; no customer predicate is cached.
    foreach ($candidates as $candidate) {
        $terms=achbotPromotionTerms($candidate,$now);
        if ($terms===null || $q['price']<$terms['min'] ||
            !in_array($route,$terms['config']['routes'],true) ||
            !achbotPromotionTargetAllowed($candidate,$q,$plan,$terms['config'])) continue;
        $r=achbotProviderRow($db,"SELECT * FROM discounts WHERE id=? AND rule_mode=? FOR UPDATE",'is',[(int)$candidate['id'],$mode]);
        if ($r) $rules[]=$r;
    }
    usort($rules,'achbotPromotionPriorityCompare');
    return $rules;
}
function achbotPromotionChooseLocked(mysqli $db,int $uid,array $q,array $plan,int $now,bool $automatic=false): ?array {
    foreach (achbotPromotionCandidateRulesLocked($db,$q,$plan,$now,$automatic) as $rule) {
        $fact=achbotPromotionEvaluateLocked($db,$rule,$uid,$q,$plan,$now,$automatic);
        if ($fact!==null) return $fact;
    }
    return null;
}
/** Batch catalogue projection over actual saleable local plan rows.
 * Each applicable rule's audience/capacity is read once per customer,
 * regardless of plan count. Unknown bulk/custom amounts are conditional.
 * No writes, reservation, new operation or provider request.
 * Admission still locks and verifies the exact actual rule and price. */
function achbotPromotionCatalogue(mysqli $db,int $uid,int $primary,array $user,array $states,array $plans,string $mode,string $variant,int $now): array {
    if ($uid<=0 || !in_array($variant,['standard','custom'],true) ||
        !in_array($mode,['none','one','much'],true) || ($variant==='custom' && $mode==='much') ||
        !achbotCustomerSaleAllowed($states,$uid,$primary) || !achbotPurchaseModeAllowed($user,$states,$mode)) return [];
    $conditional=$variant==='custom'||$mode==='much';$pending=[];$results=[];
    foreach ($plans as $p) {
        $id=(int)$p['id'];$sid=(int)$p['server_id'];
        $price=achbotStandardPurchasePrice($user,$states,$id,$sid,(int)$p['price'],1,$uid,$primary);
        $days=achbotPlanUnit($p,'days',false,$now);
        $volume=achbotPlanUnit($p,'volume',false,$now);
        if ($price===null || (!$conditional && ($days===null || $volume===null))) continue;
        $pending[$id]=['plan'=>$p,'quote'=>['kind'=>'BUY','variant'=>$variant,'plan_id'=>$id,
            'server_id'=>$sid,'price'=>$conditional?null:$price,'quantity'=>$conditional?null:1,
            'days'=>$conditional?null:$days,'volume'=>$conditional?null:$volume]];
    }
    $rules=achbotPromotionActiveCandidates($db,$now);usort($rules,'achbotPromotionPriorityCompare');
    foreach ($rules as $rule) {
        if (!$pending) break;
        $terms=achbotPromotionTerms($rule,$now);
        if ($terms===null || !achbotPromotionRuleActive($rule,$terms,$now) ||
            !in_array($variant,$terms['config']['routes'],true)) continue;
        $config=$terms['config'];$matching=[];
        foreach ($pending as $id=>$p) if (achbotPromotionTargetAllowed($rule,$p['quote'],$p['plan'],$config) &&
            ($conditional || $p['quote']['price']>=$terms['min'])) $matching[]=$id;
        if (!$matching) continue;
        $aud=achbotPromotionAudienceDefinition($db,$rule,$config,$now);
        if ($aud===null || !achbotAudienceMatches($db,$uid,$aud['definition'],$now) ||
            achbotDiscountCapacityLocked($db,$rule,$uid,false)!==null) continue;
        $pattern=$config['benefit_pattern']??[];
        if (achbotBenefitPatternCycle($pattern,$now)===null) continue;
        $basis=achbotBenefitPatternHistoryAt($config,$now);
        if (achbotBenefitPatternHistory($config)!==null&&$basis===null) continue;
        $historyValue=$basis===null?null:achbotBenefitHistoryValue($db,$basis,$terms['mode'],$uid,$now,false);
        foreach ($matching as $id) {
            $q=$pending[$id]['quote'];$q['_category_id']=(int)$pending[$id]['plan']['catid'];
            $condition=achbotCommercialConditionsFact($config,$q);
            if ($condition===false) continue;
            $projected=$historyValue;
            if ($basis!==null) {
                $qualification=achbotBenefitCandidateQualifies($pattern,$basis,$q,$terms['mode'],$now,null);
                if ($qualification===false) continue;
                $projected=$qualification===null?null:achbotBenefitProjectedValue($pattern,$basis,$historyValue,$q);
            }
            $candidateConditional=$conditional||$condition===null||($basis!==null&&$projected===null);
            $fact=$candidateConditional?null:achbotPromotionEligibleFact($rule,$terms,$config,$variant,$q,$aud['segments'],$now,$reason,$detail,$projected);
            if (!$candidateConditional && $fact===null) continue;
            if ($fact!==null&&isset($pattern['cadence'])) {
                $award=achbotBenefitAwardDescriptor($pattern,$fact['pattern'],$now);
                if ($award===null) {$candidateConditional=true;$fact=null;}
                else {
                    $fact['award']=$award;
                    if (!achbotBenefitAwardAvailable($db,$fact,$uid,false)) continue;
                }
            }
            $results[$id]=['conditional'=>$candidateConditional,'fact'=>$fact];
            unset($pending[$id]);
        }
    }
    return $results;
}
function achbotPromotionCampaignFact(array $f): array {
    if (!is_int($f['id']??null) || $f['id']<=0 || !is_array($f['terms']??null) ||
        ($f['terms']['mode']??null)!=='campaign' || !is_string($f['route']??null) ||
        !is_array($f['segments']??null)) throw new RuntimeException('promotion_quote_invalid');
    foreach (['base','saving'] as $key)
        if (!is_int($f[$key]??null) || $f[$key]<0) throw new RuntimeException('promotion_quote_invalid');
    if (count(array_intersect(['base_days','base_volume','days','volume'],array_keys($f)))!==4 ||
        achbotPromotionComposeUnits([$f])===null || $f['saving']>$f['base'] ||
        ($f['saving']===0 && $f['days']===$f['base_days'] && $f['volume']===$f['base_volume']))
        throw new RuntimeException('promotion_quote_invalid');
    return $f;
}
function achbotPromotionBasePrice(array $context,int $final): int {
    $campaign=$context['campaign']??null;
    if ($campaign!==null) return achbotPromotionCampaignFact($campaign)['base'];
    return $context['discounts'][0]['base']??$final;
}
function achbotPromotionCouponBase(array $context,int $final): int {
    $campaign=$context['campaign']??null;
    if ($campaign!==null) {
        $f=achbotPromotionCampaignFact($campaign);return $f['base']-$f['saving'];
    }
    return $context['discounts'][0]['base']??$final;
}
function achbotPromotionCanStack(array $campaign,array $couponTerms): bool {
    return ($campaign['terms']['config']['stack']??false)===true && ($couponTerms['config']['stack']??false)===true;
}
/** A paid add-on with two positive dimensions needs an authenticated
 * finite Native observation from its original scoped quote. The observation
 * proves offer eligibility, not eventual application; the physical worker
 * independently computes and verifies both absolute targets before/after PUT.
 * Older single-dimensional drafts need no new observation. */
function achbotPromotionRequireCrossAddon(array $q,array $units,?int $now=null): void {
    if (!in_array($q['kind']??null,['ADD_TIME','ADD_VOLUME'],true) ||
        $units['days']===0 || $units['volume']===0) return;
    $scope=$q['policy']['addon_scope']??null;
    $native=$scope['native_entitlement']??null;
    if (($scope['provider']??null)!=='pasarguard' || !is_array($native) ||
        !is_int($native['observed_at']??null) || $native['observed_at']<=0 ||
        !is_int($native['expire']??null) || $native['expire']<=0 ||
        !is_int($native['quota']??null) || $native['quota']<=0)
        throw new DomainException('promotion_cross_addon_native_unavailable');
    $now=$now??$native['observed_at'];
    if (($q['kind']==='ADD_VOLUME' && $native['expire']<=$now) ||
        !achbotUnitValid($units['days'],'days',true,max($now,$native['expire'])) ||
        achbotUnitNative($units['volume'],'volume')>PHP_INT_MAX-$native['quota'])
        throw new DomainException('promotion_cross_addon_native_unavailable');
}

/** Project effective units from the actual original purchase, never a
 * previous coupon's effective amount. All unit facts use the original
 * purchase dimensions; monetary stages remain independent. */
function achbotPromotionApplyQuoteUnits(array $q): array {
    return achbotPromotionProjectUnits($q,achbotDiscountQuoteFacts(['request'=>$q]),time());
}
/** Pure composition also accepts a transient fact without an operation id.
 * Real persisted quotes still validate through achbotDiscountQuoteFacts. */
function achbotPromotionProjectUnits(array $q,array $facts,int $now): array {
    $units=achbotPromotionComposeUnits($facts,$q);
    if ($units['has_unit_facts'] && (!achbotQuoteUnitValid($q,$units['days'],'days',$now) ||
        !achbotQuoteUnitValid($q,$units['volume'],'volume',$now)))
        throw new DomainException('promotion_combined_units_invalid');
    achbotPromotionRequireCrossAddon($q,$units,$now);
    $q['days']=$units['days'];$q['volume']=$units['volume'];
    return $q;
}

/** Verify the pinned effective dimensions and recover the original units
 * for plan validation/re-evaluation. Do not consult mutable rule state. */
function achbotPromotionOriginalQuoteUnits(array $q): array {
    $units=achbotPromotionComposeUnits(achbotDiscountQuoteFacts(['request'=>$q]));
    if ($units===null) return ['days'=>$q['days'],'volume'=>$q['volume']];
    if ($q['days']!==$units['days'] || $q['volume']!==$units['volume'])
        throw new DomainException('promotion_effective_units_changed');
    return ['days'=>$units['base_days'],'volume'=>$units['base_volume']];
}

function achbotPromotionApplyCampaign(array $q,array $fact): array {
    $q['policy']['campaign']=achbotPromotionCampaignFact($fact);
    return achbotPromotionApplyQuoteUnits($q);
}
function achbotPromotionRevalidateLocked(mysqli $db,int $uid,array &$q,array $plan,bool $automatic=false): array {
    $facts=achbotDiscountQuoteFacts(['request'=>$q]);
    if (!$facts) return [];
    achbotDiscountRequireStorage($db);
    $now=time();$rules=[];
    foreach ($facts as $f) {
        $rule=achbotProviderRow($db,'SELECT * FROM discounts WHERE id=? FOR UPDATE','i',[$f['id']]);
        if (!$rule) throw new DomainException('discount_quote_changed');
        $rules[$f['id']]=$rule;
    }
    $campaign=$q['policy']['campaign']??null;$coupon=$q['policy']['discounts'][0]??null;
    $base=array_replace($q,achbotPromotionOriginalQuoteUnits($q));
    $attributions=[];$reason=null;$audience=null;
    if ($campaign!==null) {
        $f=achbotPromotionCampaignFact($campaign);
        $base['price']=$f['base'];
        $actual=achbotPromotionEvaluateLocked($db,$rules[$f['id']],$uid,$base,$plan,$now,$automatic,$reason,$audience,true);
        if ($actual!==$f) throw new DomainException('discount_quote_changed');
        $attributions[]=$audience;
        $base['price']-=$f['saving'];
    } elseif ($coupon!==null) $base['price']=$coupon['base'];
    if ($coupon!==null) {
        if ($automatic || ($rules[$coupon['id']]['rule_mode']??null)!=='coupon' ||
            ($campaign!==null && !achbotPromotionCanStack($campaign,$coupon['terms'])))
            throw new DomainException('discount_quote_changed');
        $actual=achbotPromotionEvaluateLocked($db,$rules[$coupon['id']],$uid,$base,$plan,$now,false,$reason,$audience,true);
        if ($actual!==$coupon) throw new DomainException('discount_quote_changed');
        $attributions[]=$audience;
        $base['price']-=$coupon['saving'];
    }
    foreach ($facts as $f) if (achbotBenefitCandidatePaymentFact($f['terms']['config']??[],$q,$f['terms']['mode']??'coupon',$automatic)!==true)
        throw new DomainException('discount_quote_changed');
    $projected=achbotPromotionApplyQuoteUnits($base);
    if ($base['price']!==$q['price'] || $projected['days']!==$q['days'] || $projected['volume']!==$q['volume'])
        throw new DomainException('discount_quote_changed');
    $q['policy']['promotion_audience']=$attributions;
    return $facts;
}

/** Raw purchased units remain in the original pay/context fields. */
function achbotPromotionDraftBase(array $pay,array $context): array {
    $mode=achbotCheckoutMode($pay);
    $kind=match($mode) {'standard','custom'=>'BUY','renew'=>'RENEW','day'=>'ADD_TIME',
        'volume'=>'ADD_VOLUME',default=>throw new DomainException('promotion_route')};
    $days=match($mode) {
        'standard','renew'=>$context['days'],
        'custom'=>(int)$pay['day'],'day'=>achbotPinnedAddonUnits($pay),default=>0
    };
    $volume=match($mode) {
        'standard','renew'=>$context['volume'],
        'custom'=>(int)$pay['volume'],'volume'=>achbotPinnedAddonUnits($pay),default=>0
    };
    $q=['kind'=>$kind,'variant'=>$kind==='BUY'?$mode:'managed','price'=>(int)$pay['price'],
        'server_id'=>(int)$pay['server_id'],'plan_id'=>(int)$pay['plan_id'],
        'order_id'=>(int)$pay['order_id'],'quantity'=>$kind==='BUY'?max(1,(int)$pay['agent_count']):1,
        'days'=>$days,'volume'=>$volume];
    if (!achbotQuoteUnitValid($q,$days,'days',0) || !achbotQuoteUnitValid($q,$volume,'volume',0))
        throw new DomainException('promotion_base_units_changed');
    if (in_array($kind,['ADD_TIME','ADD_VOLUME'],true) && is_string($pay['addon_scope_snapshot']??null))
        $q['policy']['addon_scope']=json_decode($pay['addon_scope_snapshot'],true,32,JSON_THROW_ON_ERROR);
    return $q;
}
