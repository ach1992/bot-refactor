<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PaymentPolicy.php';
require_once __DIR__.'/../Customers/Audience.php';
require_once __DIR__.'/../Customers/PhoneIdentity.php';

/** Source-owned leaf definitions. One canonical payment expression tree;
 * shared audience leaves use the existing typed compiler, not a second
 * embedded audience tree. No externally supplied executable definitions. */
function achbotMethodPolicyDefinitions(int $now): array {
    $noArgs=static function(array $args): array {
        achbotMethodPolicyFields($args,[]);
        return [];
    };
    $fact=static fn(callable $validate,callable $evaluate): array=>
        ['type'=>'condition','validate'=>$validate,'evaluate'=>$evaluate];
    $comparison=static function(mixed $value): string {
        if (!in_array($value,['at_least','at_most','exactly'],true))
            throw new InvalidArgumentException('payment_policy_comparison');
        return $value;
    };
    return [
        'everyone'=>$fact($noArgs,static fn()=> 'ALLOW')+['editor'=>'achbotMethodPolicyEditorEveryone'],
        'nobody'=>$fact($noArgs,static fn()=> 'DENY')+['editor'=>'achbotMethodPolicyEditorNobody'],
        'customer'=>$fact(static function(array $args) use ($now): array {
            if (array_key_exists('negated',$args) || in_array($args['kind']??null,['all','any'],true))
                throw new InvalidArgumentException('payment_policy_nested_audience');
            achbotAudienceCompile($args,$now);
            return $args;
        },static fn($args,$ctx)=>achbotMethodPolicyBoolean(($ctx['customer'])($args)))+['editor'=>'achbotMethodPolicyEditorCustomer'],
        'amount'=>$fact(static function(array $args) use ($comparison): array {
            achbotMethodPolicyFields($args,['operator','amount']);
            return ['operator'=>$comparison($args['operator']),
                'amount'=>achbotAudienceInt($args['amount'])];
        },static fn($args,$ctx)=>achbotMethodPolicyBoolean(
            achbotMethodPolicyCompare($ctx['amount']??null,$args['operator'],$args['amount'])))+['editor'=>'achbotMethodPolicyEditorAmount'],
        // Existing gateway history counts use original successful facts,
        // inclusive older/recent windows, and exclude invalid window dates.
        // Do not silently substitute the different marketing date policy.
        'history_count'=>$fact(static function(array $args) use ($comparison): array {
            achbotMethodPolicyFields($args,['metric','operator','count','days','direction']);
            if (!is_string($args['metric']) || !in_array($args['direction'],['older','recent'],true))
                throw new InvalidArgumentException('payment_policy_history');
            achbotCustomerHistorySources($args['metric']);
            return ['metric'=>$args['metric'],'operator'=>$comparison($args['operator']),
                'count'=>achbotAudienceInt($args['count']),'days'=>achbotAudienceDays($args['days']),
                'direction'=>$args['direction']];
        },static fn($args,$ctx)=>achbotMethodPolicyBoolean(achbotMethodPolicyCompare(
            ($ctx['history'])($args['metric'],$args['days'],$args['direction']),
            $args['operator'],$args['count'])))+['editor'=>'achbotMethodPolicyEditorHistory'],
        'route'=>$fact(static function(array $args): array {
            achbotMethodPolicyFields($args,['value']);
            if (!in_array($args['value'],['buy','renew','volume','day','topup'],true))
                throw new InvalidArgumentException('payment_policy_route');
            return $args;
        },static fn($args,$ctx)=>!isset($ctx['route'])?'DEFERRED':
            achbotMethodPolicyBoolean($ctx['route']===$args['value']))+['editor'=>'achbotMethodPolicyEditorRoute'],
        'phone'=>['type'=>'requirement','validate'=>static function(array $args): array {
            achbotMethodPolicyFields($args,['mode']);
            if (!in_array($args['mode'],['mobile','iran_mobile'],true))
                throw new InvalidArgumentException('payment_policy_phone_mode');
            return $args;
        },'evaluate'=>static fn($args,$ctx)=>achbotPhoneIdentitySatisfies($ctx['user'],$args['mode'])
            ?'ALLOW':'NEEDS_ACTION',
            // Source-declared proof implication, for ordering possible
            // next actions only. Never feed a hypothetical fact into
            // admission or persist it as identity evidence.
            'covers'=>static fn($candidate,$required)=>$candidate['mode']===$required['mode'] ||
                $candidate['mode']==='iran_mobile',
            'rank'=>static fn($args)=>$args['mode']==='mobile'?0:1,'editor'=>'achbotMethodPolicyEditorPhone']
    ];
}
function achbotMethodPolicyBoolean(?bool $value): string {
    return $value===null?'DEFERRED':($value?'ALLOW':'DENY');
}
function achbotMethodPolicyCompare(?int $value,string $operator,int $threshold): ?bool {
    if ($value===null) return null;
    return match($operator) {
        'at_least'=>$value>=$threshold,'at_most'=>$value<=$threshold,'exactly'=>$value===$threshold
    };
}

/** Derive business route from the original invoice type, not a callback.
 * Standard/custom/bulk purchase share BUY semantics. */
function achbotMethodPolicyRoute(string $type): ?string {
    return match(true) {
        $type==='BUY_SUB'=>'buy',
        $type==='RENEW_ACCOUNT'=>'renew',
        $type==='INCREASE_WALLET'=>'topup',
        preg_match('/\AINCREASE_VOLUME_[1-9][0-9]*_[1-9][0-9]*\z/D',$type)===1=>'volume',
        preg_match('/\AINCREASE_DAY_[1-9][0-9]*_[1-9][0-9]*\z/D',$type)===1=>'day',
        default=>null
    };
}

/** Use the same caller-owned transaction and one unique current actor.
 * Memoization belongs only to this evaluation snapshot; never
 * store this context in globals or reuse it after a write/commit. */
function achbotMethodPolicyContext(mysqli $db,int $actor,int $amount,?string $route,int $now,bool $final=true,?array $observedUser=null): ?array {
    if ($actor<=0 || $amount<0 || $now<=0) return null;
    if ($observedUser!==null) {
        // Only the read-side owner of this same snapshot supplies a
        // source-verified unique row. Never substitute it at admission.
        if ($final||(int)$observedUser['userid']!==$actor||(int)$observedUser['id']<=0)
            throw new LogicException('payment_policy_observation_context');
        $row=$observedUser;
    } else {
        $s=achbotProviderStatement($db,'SELECT * FROM users'.($final?' FORCE INDEX (idx_users_userid_v1)':'').
            ' WHERE userid=? LIMIT 2'.($final?' FOR UPDATE':''),'i',[$actor]);
        $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
        if (count($rows)!==1) return null;
        $row=$rows[0];
    }
    $id=(int)$row['id'];
    $customerMemo=[];$historyMemo=[];
    $customer=static function(array $args) use ($db,$id,$now,$final,&$customerMemo): ?bool {
        $key=achbotMethodPolicyFingerprint($args);
        if (array_key_exists($key,$customerMemo)) return $customerMemo[$key];
        return $customerMemo[$key]=achbotAudienceMatchFact($db,$id,$args,$now,$final);
    };
    $history=static function(string $metric,int $days,string $direction) use ($db,$actor,$now,$final,&$historyMemo): ?int {
        $key=achbotMethodPolicyFingerprint([$metric,$days,$direction]);
        if (!array_key_exists($key,$historyMemo))
            $historyMemo[$key]=achbotCustomerHistoryCount($db,$actor,$metric,$days,$direction,$final,$now);
        return $historyMemo[$key];
    };
    return ['actor'=>$actor,'amount'=>$amount,'route'=>$route,'user'=>$row,'customer'=>$customer,'history'=>$history];
}

/** Lift groups into the single payment tree; retain the actual leaf meaning
 * from the shared audience definition. */
function achbotMethodPolicyFromAudience(array $node): array {
    if (array_key_exists('negated',$node)) throw new InvalidArgumentException('payment_policy_nested_audience');
    $kind=$node['kind'];
    if ($kind==='all' || $kind==='any')
        return achbotMethodPolicyGroup($kind,array_map('achbotMethodPolicyFromAudience',$node['conditions']));
    return $kind==='everyone'?achbotMethodPolicyLeaf('everyone'):
        achbotMethodPolicyLeaf('customer',$node);
}
