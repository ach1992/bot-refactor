<?php
declare(strict_types=1);
require_once __DIR__.'/payment_policy_migration.php';
require_once __DIR__.'/legacy_payment_policy_oracle.php';

$checks=0;
function policySame(mixed $expected,mixed $actual,string $label): void {
    global $checks;
    if ($expected!==$actual) throw new RuntimeException($label.': '.json_encode(['expected'=>$expected,'actual'=>$actual],JSON_THROW_ON_ERROR));
    ++$checks;
}
function policyInvalid(callable $test,string $label): void {
    global $checks;
    try {$test();} catch (InvalidArgumentException $e) {++$checks;return;}
    throw new RuntimeException('invalid accepted: '.$label);
}
function policyStatus(array $policy,array $defs,array $ctx): string {
    return achbotMethodPolicyEvaluate(achbotMethodPolicyMethod($policy,$defs),$defs,$ctx)['status'];
}
$now=time();
$keys=array_keys(achbotPayUxAudienceMethods());
$defs=achbotMethodPolicyDefinitions($now);
$leaf='achbotMethodPolicyLeaf';$group='achbotMethodPolicyGroup';$path='achbotMethodPolicyPath';
$mobile=$leaf('phone',['mode'=>'mobile']);$iran=$leaf('phone',['mode'=>'iran_mobile']);
$allow=$leaf('everyone');$deny=$leaf('nobody');
$low=$leaf('amount',['operator'=>'at_most','amount'=>750000]);
$high=$leaf('amount',['operator'=>'at_least','amount'=>750001]);
$unknown=$leaf('history_count',['metric'=>'buy','operator'=>'at_least','count'=>1,'days'=>90,'direction'=>'recent']);
$ctx=['amount'=>750001,'route'=>'buy','actor'=>1001,'user'=>[],
    'customer'=>static fn()=>false,'history'=>static fn()=>null];
$make=static fn($paths,$mandatory=[])=>['mandatory'=>$mandatory,'access'=>$paths];
$p=$make([$path('low',$low),$path('verification',$group('all',[$high,$iran]))]);
foreach ([749999,750000,750001] as $amount) {
    $x=array_replace($ctx,['amount'=>$amount]);
    policySame($amount<=750000?'ALLOW':'NEEDS_ACTION',policyStatus($p,$defs,$x),'alternative boundary');
}
$verified=['phone'=>'+989121234567','phone_verified_at'=>'2026-12-05 00:00:00.000000','phone_verification_source'=>'telegram_contact'];
$foreign=array_replace($verified,['phone'=>'+12025550123']);
policySame('ALLOW',policyStatus($p,$defs,array_replace($ctx,['user'=>$verified])),'actual Iranian Contact');
policySame('NEEDS_ACTION',policyStatus($p,$defs,array_replace($ctx,['user'=>$foreign])),'foreign Contact');
policySame('DENY',policyStatus($make([$path('impossible',$group('all',[$mobile,$deny]))]),$defs,$ctx),'no impossible challenge');
policySame('DEFERRED',policyStatus($make([$path('unknown',$group('all',[$mobile,$unknown]))]),$defs,$ctx),'no uncertain challenge');
policySame('ALLOW',policyStatus($make([$path('proof',$mobile),$path('direct',$allow)]),$defs,$ctx),'direct wins');
policySame('NEEDS_ACTION',policyStatus($make([$path('unknown',$unknown),$path('proof',$mobile)]),$defs,$ctx),'feasible alternative');
policySame('DENY',policyStatus($make([$path('proof',$mobile,false)]),$defs,$ctx),'paused access');
policySame('DENY',policyStatus($make([]),$defs,$ctx),'empty access');
policySame('DENY',policyStatus($make([$path('allowed',$allow)],[$path('cap',$low)]),$defs,$ctx),'cap nonbypassable');
policySame('NEEDS_ACTION',policyStatus($make([$path('allowed',$allow)],[$path('global',$iran)]),$defs,$ctx),'global requirement');
policySame('ALLOW',policyStatus($make([$path('allowed',$allow)],[$path('global',$iran,false)]),$defs,$ctx),'paused global requirement');
$exemption=$group('any',[$allow,$mobile]);
policySame('NEEDS_ACTION',policyStatus($make([$path('proof',$iran)],[$path('exempt_global',$exemption)]),$defs,$ctx),'global exemption not path proof');
policySame('DENY',policyStatus($make([$path('denied',$deny)],[$path('proof',$mobile)]),$defs,$ctx),'no mandatory challenge without access');
policySame('DEFERRED',policyStatus($make([$path('proof',$mobile)],[$path('unknown',$unknown)]),$defs,$ctx),'no challenge with indeterminate mandatory condition');
policySame('ALLOW',policyStatus($make([$path('allowed',$allow)],[$path('nested',$group('any',[$low,$group('all',[$high,$allow])]))]),$defs,$ctx),'nested mandatory alternatives');
$selected=$leaf('customer',['kind'=>'users','ids'=>[1001]]);
$selectedCtx=array_replace($ctx,['customer'=>static fn()=>true]);
policySame('DENY',policyStatus($make([$path('access_exempt_users',$selected)],[$path('cap',$low)]),$defs,$selectedCtx),'quick exemption cannot bypass cap');
policySame('NEEDS_ACTION',policyStatus($make([$path('access_exempt_users',$selected)],[$path('phone',$iran)]),$defs,$selectedCtx),'quick exemption cannot bypass mandatory phone');
$next=achbotMethodPolicyEvaluate(achbotMethodPolicyMethod($make([
    $path('one',$group('all',[$mobile,$iran])),$path('two',$iran)]),$defs),$defs,$ctx);
$both=$make([$path('both',$group('all',[$mobile,$iran]))]);
$either=$make([$path('one',$mobile),$path('other',$iran)]);
foreach ([[$both,'iran_mobile'],[$either,'mobile']] as [$p,$mode]) {
    $validated=achbotMethodPolicyMethod($p,$defs);
    $d=achbotMethodPolicyEvaluate($validated,$defs,$ctx);
    $ranked=achbotMethodPolicyOrderActions($validated,$defs,$ctx,$d);
    policySame('NEEDS_ACTION',$ranked['status'],'planning never authorizes');
    policySame($mode,$ranked['actions'][0]['args']['mode'],'choose sufficient least demanding proof');
}
policySame(2,count($next['actions']),'deduplicate same proof');
policySame(['mobile','iran_mobile'],array_column(array_column($next['actions'],'args'),'mode'),'possible next actions');
policyInvalid(static fn()=>achbotMethodPolicyMethod($make([$path('bad',$leaf('missing'),false)]),$defs),'invalid paused path');
policyInvalid(static fn()=>achbotMethodPolicyMethod(['first_admission_constraints'=>[$low],'access'=>[$path('old',$allow)],'global_requirements'=>[]],$defs),'obsolete three-section shape');
policyInvalid(static fn()=>achbotMethodPolicyMethod($make([$path('duplicate',$allow),$path('duplicate',$deny)]),$defs),'duplicate path identity');
policyInvalid(static fn()=>achbotMethodPolicyNode(['kind'=>'any','conditions'=>[]],$defs),'empty group');
policyInvalid(static fn()=>achbotMethodPolicyNode($leaf('phone',['mode'=>'off']),$defs),'off cannot masquerade as proof');
policyInvalid(static fn()=>achbotMethodPolicyNode($leaf('amount',['operator'=>'at_most','amount'=>'750000']),$defs),'typed integer');
policyInvalid(static fn()=>achbotMethodPolicyNode($leaf('customer',['kind'=>'any','conditions'=>[['kind'=>'everyone']]]),$defs),'one tree');
$doc=achbotMethodPolicyFromLegacy([],$keys,$now);
policySame($keys,array_keys($doc['methods']),'all eight explicit methods');
foreach ($keys as $key) policySame('ALLOW',policyStatus($doc['methods'][$key],$defs,$ctx),'default access '.$key);
policyInvalid(static fn()=>achbotMethodPolicyDocument($doc,['unknown'],$defs),'unknown method');
policyInvalid(static fn()=>achbotMethodPolicyFromLegacy(['gatewayPaymentPolicies'=>$doc,'gatewayAudience'=>[]],$keys,$now),'mixed owners');
foreach ([['gatewayRules'=>null],['gatewayRuleExemptUsers'=>null],['gatewayAmountMode'=>null],
    ['gatewayMaxAmountToman'=>['wallet'=>'bad']],['gatewayPhoneAssurance'=>null],['gatewayAudience'=>['wallet'=>'bad']]] as $bad)
    policyInvalid(static fn()=>achbotMethodPolicyFromLegacy($bad,$keys,$now),'invalid migration input');
$legacy=['walletState'=>'on','gatewayAudience'=>['wallet'=>'off'],
    'gatewayMaxAmountToman'=>['wallet'=>'750000'],'gatewayAmountMode'=>['wallet'=>'fallback'],
    'gatewayRuleExemptUsers'=>['wallet'=>[1001]],'gatewayPhoneAssurance'=>['version'=>1,'methods'=>[
        'wallet'=>['mode'=>'iran_mobile','exemption'=>null,'exempt_users'=>[1002]],
        'bank_transfer'=>['mode'=>'off','exemption'=>['kind'=>'agent','value'=>true],'exempt_users'=>[1001]]
    ]],'unrelated'=>'preserve'];
$m=achbotMethodPolicyMigratedStates($legacy,$keys,$now);
policySame([],array_values(array_intersect(achbotMethodPolicyLegacyKeys(),array_keys($m))),'retired keys');
policySame('preserve',$m['unrelated'],'unrelated state');
policySame('on',$m['walletState'],'availability independent');
policySame($m,achbotMethodPolicyMigratedStates($m,$keys,$now),'idempotent conversion');
policySame(false,$m['gatewayPaymentPolicies']['methods']['bank_transfer']['mandatory'][0]['enabled'],'saved paused phone exemptions');
policySame('NEEDS_ACTION',policyStatus($m['gatewayPaymentPolicies']['methods']['wallet'],$defs,array_replace($ctx,['amount'=>750000])),'fallback does not bypass global proof');
policySame($doc,achbotMethodPolicyDefaultDocument(),'explicit source default matches historical unconfigured access');
foreach (['gatewayAudience','gatewayMaxAmountToman','gatewayAmountMode'] as $field)
    policyInvalid(static fn()=>achbotMethodPolicyFromLegacy([$field=>['unregistered'=>'off']],$keys,$now),'unknown legacy method is not silently discarded');
foreach (['{"gatewayAudience":{},"gatewayAudience":{}}',
          '{"gatewayAudience":{"wallet":"off","\u0077allet":"all"}}',
          '{"unrelated":{"key":1,"key":2}}'] as $raw)
    policyInvalid(static fn()=>achbotMethodPolicyMigrationPlan($raw,65535,$now),'duplicate object name');
$raw='{"object":{},"list":[],"map":{"0":{},"1":[]},"nested":{"same":{},"edit":1},"value":"escaped \"quote"}';
$before=json_decode($raw,true,512,JSON_THROW_ON_ERROR);
$after=$before;$after['nested']['edit']=2;$after['new']='ok';
$encoded=achbotSettingsEncodeDelta($raw,$before,$after);
$shaped=json_decode($encoded,false,512,JSON_THROW_ON_ERROR);
policySame('{}',json_encode($shaped->object),'preserve empty object');
policySame('[]',json_encode($shaped->list),'preserve empty list');
policySame('{"0":{},"1":[]}',json_encode($shaped->map),'preserve numeric object keys');
policySame('{}',json_encode($shaped->nested->same),'preserve nested sibling on changed map');
policySame(2,$shaped->nested->edit,'apply intended field');
policySame('ok',$shaped->new,'new field');

// The scanner preserves legal repeated names in distinct objects and
// ignores syntax-like characters inside strings. It does not introduce an
// artificial size/depth bound or change the underlying JSON decode contract.
$raw='{"a":{"x":1},"b":{"x":2},"text":"\\\"x\\\":3,{}[]"}';
policySame([],achbotSettingsInspectMembers($raw)['duplicates'],'distinct object names and escaped text');
$raw='{"unrelated":{"key":1,"\\u006bey":2},"gatewayPaymentPolicies":{"a":[{"x":1,"x":2}]},"other":"old","\\u006fther":"new"}';
$inspection=achbotSettingsInspectMembers($raw);
policySame(['unrelated','gatewayPaymentPolicies','other'],array_keys($inspection['duplicates']),'duplicate owners and escaped key equivalence');
$before=json_decode($raw,true,512,JSON_THROW_ON_ERROR);
$after=$before+['unrelated_new'=>true];
$encoded=achbotSettingsEncodeDelta($raw,$before,$after,$inspection);
policySame($after,json_decode($encoded,true,512,JSON_THROW_ON_ERROR),'unrelated write retains existing decoded semantics');
$spans=static function($raw,$inspection,$key): array {
    return array_map(static fn($span)=>substr($raw,$span[0],$span[1]),$inspection['members'][$key]);
};
foreach (array_keys($inspection['duplicates']) as $key)
    policySame($spans($raw,$inspection,$key),$spans($encoded,achbotSettingsInspectMembers($encoded),$key),'exact retained ambiguous member bytes '.$key);
policySame(['gatewayPaymentPolicies'=>true],achbotMethodPolicyAmbiguities($inspection),'only policy-owned duplicate roots are relevant');
$largeEscaped='{"value":"'.str_repeat('\\\"',30000).'"}';
policySame([],achbotSettingsInspectMembers($largeEscaped)['duplicates'],'large valid escaped settings value');
$rawChecks=['duplicate_owner_and_escaped_name_equivalence','raw_unchanged_members_and_unrelated_edit','large_valid_escaped_document'];

// Fail CI for actual source-registration identity collisions, without a
// runtime restriction, arbitrary count limit or frozen provider roster.
$tags=[];$prefixes=[];$hostedKeys=[];
foreach (achbotCheckoutMethodRegistry() as $key=>$method) {
    foreach ($method['choices'] as $tag=>$choice) {
        policySame(false,(string)$tag==='back'||isset($tags[$tag]),'unique nonreserved choice '.$key);
        $tags[$tag]=$key;
        $prefix=$choice['callback_prefix'];
        if ($prefix!==null) {
            policySame(false,isset($prefixes[$prefix]),'unique callback prefix '.$key);
            $prefixes[$prefix]=$key;
        }
    }
    $hostedKey=$method['receipt']['hosted']['credential_setting']??null;
    if ($hostedKey!==null) {
        policySame(false,isset($hostedKeys[$hostedKey]),'unique hosted query key '.$key);
        $hostedKeys[$hostedKey]=$key;
    }
}
$registryChecks=['registered_choice_tag_uniqueness','registered_callback_prefix_uniqueness','registered_hosted_query_key_uniqueness'];

// Representative manual P5 mapping from the approved #296 shape. This
// fixture is an explicit pair, not a runtime converter or dual reader.
$oldPolicy=['first_admission_constraints'=>[$low,$group('any',[$allow,$deny])],
    'access'=>[$path('ordinary',$group('any',[$low,$mobile])),$path('paused_access',$deny,false)],
    'global_requirements'=>[
        array_replace($path('global_phone',$group('any',[$selected,$iran])),['name'=>'Phone or selected']),
        array_replace($path('paused_global',$deny,false),['name'=>'Paused'])]];
$mappedPolicy=['mandatory'=>[
    array_replace($path('mandatory_constraint_1',$low),['name'=>'Amount cap']),
    $path('mandatory_constraint_2',$group('any',[$allow,$deny])),
    $oldPolicy['global_requirements'][0],$oldPolicy['global_requirements'][1]],
    'access'=>$oldPolicy['access']];
policySame($mappedPolicy,achbotMethodPolicyMethod($mappedPolicy,$defs),'manual mapping exact canonical typed shape');
policyInvalid(static fn()=>achbotMethodPolicyMethod($oldPolicy,$defs),'no compatibility reader for prior canonical policy');
$oldState=achbotMethodPolicyDefaultDocument();$oldState['methods']['wallet']=$oldPolicy;
$newState=$oldState;$newState['methods']['wallet']=$mappedPolicy;
$oldRaw=json_encode(['gatewayPaymentPolicies'=>$oldState,'unrelated'=>(object)[],'walletState'=>'on'],JSON_THROW_ON_ERROR);
$oldDecoded=json_decode($oldRaw,true,512,JSON_THROW_ON_ERROR);
$newDecoded=$oldDecoded;$newDecoded['gatewayPaymentPolicies']=$newState;
$newRaw=achbotSettingsEncodeDelta($oldRaw,$oldDecoded,$newDecoded);
policySame('{}',json_encode(json_decode($newRaw)->unrelated),'manual mapping retains unrelated object');
policySame('on',json_decode($newRaw)->walletState,'manual mapping retains availability');
$mappingCases=0;
// Old three-section precedence is reproduced here only as the test oracle.
$oldDecision=static function(array $old,array $defs,array $context): array {
    $evaluate=static fn($n)=>achbotMethodPolicyEvaluateNode($n,$defs,$context);
    $constraints=achbotMethodPolicyCombine('all',$old['first_admission_constraints'],$evaluate);
    if ($constraints['status']!=='ALLOW') return $constraints;
    $access=achbotMethodPolicyCombine('any',achbotMethodPolicyEnabledExpressions($old['access']),$evaluate);
    if ($access['status']==='DENY' || $access['status']==='DEFERRED') return $access;
    return achbotMethodPolicyCombine('all',[$access,
        achbotMethodPolicyCombine('all',achbotMethodPolicyEnabledExpressions($old['global_requirements']),$evaluate)],
        static fn($result)=>$result);
};
foreach ([749999,750000,750001] as $amount) foreach ([[], $verified,$foreign] as $user) foreach ([true,false,null] as $selection) {
    $context=array_replace($ctx,['amount'=>$amount,'user'=>$user,'customer'=>static fn()=>$selection]);
    $before=$oldDecision($oldPolicy,$defs,$context);
    $after=achbotMethodPolicyEvaluate($mappedPolicy,$defs,$context);
    policySame($before['status'],$after['status'],'manual mapping status parity');
    $oldActions=array_column($before['actions'],'id');$newActions=array_column($after['actions'],'id');
    sort($oldActions);sort($newActions);
    policySame($oldActions,$newActions,'manual mapping proof parity');
    ++$mappingCases;
}

// Extension seam: a new source-defined condition, proof and method require
// no changes to the composition engine. No real method/provider is enabled.
$extension=$defs+[
    'fixture_condition'=>['type'=>'condition','validate'=>static function($a){achbotMethodPolicyFields($a,[]);return [];},
        'evaluate'=>static fn($a,$c)=>$c['fixture_allowed']?'ALLOW':'DENY'],
    'fixture_proof'=>['type'=>'requirement','validate'=>static function($a){achbotMethodPolicyFields($a,[]);return [];},
        'evaluate'=>static fn($a,$c)=>$c['fixture_proven']?'ALLOW':'NEEDS_ACTION']
];
$fixture=$make([$path('extension',$group('all',[$leaf('fixture_condition'),$leaf('fixture_proof')]))]);
$extended=achbotMethodPolicyDocument(['version'=>1,'methods'=>$doc['methods']+['fixture_method'=>$fixture]],
    [...$keys,'fixture_method'],$extension);
$eval=$extended['methods']['fixture_method'];
policySame('DENY',policyStatus($eval,$extension,$ctx+['fixture_allowed'=>false,'fixture_proven'=>false]),'extension denied');
policySame('NEEDS_ACTION',policyStatus($eval,$extension,$ctx+['fixture_allowed'=>true,'fixture_proven'=>false]),'extension proof');
policySame('ALLOW',policyStatus($eval,$extension,$ctx+['fixture_allowed'=>true,'fixture_proven'=>true]),'extension satisfied');

if ($argc>1) {
    require_once __DIR__.'/../src/Finance/CheckoutAdmission.php';
    $db=new mysqli('localhost','root','',$argv[2],0,$argv[1]);$db->set_charset('utf8mb4');
    $db->begin_transaction();
    try {
        $db->query("UPDATE users SET date='".($now-150*86400)."',is_agent=0 WHERE userid=1001");
        $db->query("UPDATE users SET date='".($now-5*86400)."',is_agent=1 WHERE userid=9002");
        $db->query("UPDATE users SET phone='+989121234567',phone_verified_at=NOW(6),phone_verification_source='telegram_contact' WHERE userid=1001");
        $db->query("UPDATE users SET phone='+12025550123',phone_verified_at=NOW(6),phone_verification_source='telegram_contact' WHERE userid=9002");
        $db->query("INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES
            ('policy-recent',1001,'BUY_SUB',100,".($now-9*86400).",'paid'),
            ('policy-old',1001,'BUY_SUB',100,".($now-120*86400).",'paid'),
            ('policy-zero',1001,'BUY_SUB',100,0,'paid'),
            ('policy-future',1001,'BUY_SUB',100,".($now+86400).",'paid')");
        $flags=['walletState'=>'on','nowPaymentOther'=>'on','nowPaymentWallet'=>'on','zarinpal'=>'on',
            'nextpay'=>'on','cartToCartState'=>'on','giftCardState'=>'on','manualUsdtState'=>'on'];
        $r=achbotGatewayRuleBlank('non_agents');
        $r['registration_age_days']=90;
        $r['metrics']['buy']=['count'=>1,'days'=>90,'direction'=>'recent'];
        $r['match_all']=false;
        $paused=achbotGatewayRuleBlank('agents');$paused['enabled']=false;
        $profiles=[
            [],
            ['gatewayAudience'=>array_fill_keys($keys,'off')],
            ['gatewayAudience'=>array_fill_keys($keys,'non_agents')],
            ['gatewayAudience'=>array_fill_keys($keys,'buyers')],
            ['gatewayRules'=>['version'=>1,'methods'=>array_fill_keys($keys,[$r,$paused])]],
            ['gatewayRules'=>['version'=>1,'methods'=>array_fill_keys($keys,[])],
                'gatewayRuleExemptUsers'=>array_fill_keys($keys,[9002]),
                'gatewayMaxAmountToman'=>array_fill_keys($keys,750000),
                'gatewayAmountMode'=>array_fill_keys($keys,'fallback')],
            ['gatewayAudience'=>array_fill_keys($keys,'all'),
                'gatewayMaxAmountToman'=>array_fill_keys($keys,750000),
                'gatewayPhoneAssurance'=>['version'=>1,'methods'=>array_fill_keys($keys,
                    ['mode'=>'iran_mobile','exemption'=>null,'exempt_users'=>[]])]],
            ['gatewayAudience'=>array_fill_keys($keys,'agents'),
                'gatewayRuleExemptUsers'=>array_fill_keys($keys,[1001]),
                'gatewayPhoneAssurance'=>['version'=>1,'methods'=>array_fill_keys($keys,
                    ['mode'=>'iran_mobile','exemption'=>null,'exempt_users'=>[9002]])]]
        ];
        $parity=0;
        foreach ($profiles as $profile) {
            $states=$flags+$profile;
            $converted=achbotMethodPolicyFromLegacy($states,$keys,$now);
            foreach ([1001,9002] as $actor) foreach ([749999,750000,750001] as $amount) {
                $fact=achbotMethodPolicyContext($db,$actor,$amount,'buy',$now,true);
                if ($fact===null) throw new RuntimeException('fixture actor missing');
                foreach ($keys as $key) {
                    $old=achbotCheckoutMethodAllowedLocked($db,$key,$actor,$states,'BUY_SUB',$amount);
                    $expected=$old?(achbotPhoneAssuranceDecisionLocked($db,$actor,$states,$key,$now)['status']==='needed'
                        ?'NEEDS_ACTION':'ALLOW'):'DENY';
                    $new=achbotMethodPolicyEvaluate($converted['methods'][$key],$defs,$fact)['status'];
                    policySame($expected,$new,'real legacy parity '.$key);
                    ++$parity;
                }
            }
        }
        foreach ([1001,9002] as $actor) foreach ([749999,750000,750001] as $amount) {
            $fact=achbotMethodPolicyContext($db,$actor,$amount,'buy',$now,true);
            policySame($oldDecision($oldPolicy,$defs,$fact)['status'],
                achbotMethodPolicyEvaluate($mappedPolicy,$defs,$fact)['status'],'manual mapping source-real parity');
            ++$mappingCases;
        }
        // Same transaction, actor, settings and source facts on both paths.
        // Use actual statement execution counters, not theoretical estimates.
        $queryCount=static function() use ($db): int {
            $row=$db->query("SHOW SESSION STATUS LIKE 'Com_select'")->fetch_assoc();
            return (int)$row['Value'];
        };
        $performance=[];
        foreach (['unconfigured'=>0,'shared_history'=>4,'fallback'=>5,'phone'=>6] as $label=>$profileIndex) {
            $states=$flags+$profiles[$profileIndex];
            $current=achbotMethodPolicyMigratedStates($states,$keys,$now);
            $measure=static function(callable $run) use ($queryCount): array {
                $before=$queryCount();$start=hrtime(true);
                for ($i=0;$i<10;++$i) $run();
                return ['selects'=>$queryCount()-$before,'elapsed_ms'=>round((hrtime(true)-$start)/1e6,2)];
            };
            $old=$measure(static function() use($db,$keys,$states,$now){
                foreach ($keys as $key)
                    if (achbotCheckoutMethodAllowedLocked($db,$key,1001,$states,'BUY_SUB',750000))
                        achbotPhoneAssuranceDecisionLocked($db,1001,$states,$key,$now);
            });
            $new=$measure(static function() use($db,$keys,$current,$now){
                $snap=achbotCheckoutPolicySnapshotLocked($db,1001,'BUY_SUB',750000,$current,$now);
                foreach ($keys as $key) achbotCheckoutPolicyDecision($snap,$key);
            });
            $performance[$label]=['iterations'=>10,'legacy'=>$old,'canonical'=>$new];
        }
        $fact=achbotMethodPolicyContext($db,1001,750000,'buy',$now,true);
        policySame(4,($fact['history'])('buy',0,'older'),'all original facts');
        policySame(1,($fact['history'])('buy',90,'older'),'old history');
        policySame(1,($fact['history'])('buy',90,'recent'),'recent history');
        policySame(null,($fact['customer'])(['kind'=>'history','metric'=>'buy','operator'=>'at_least','count'=>1,'days'=>90]),'different marketing date semantics retained');
        policySame(null,achbotMethodPolicyContext($db,123456789,750000,'buy',$now,true),'missing actor');
    } finally {$db->rollback();}
    // Actual explicit atomic migration, not merely a converted array.
    $raw=json_encode((object)($legacy+['object'=>(object)[]]),JSON_THROW_ON_ERROR);
    $capacity=achbotSettingsDocumentCapacity($db);
    policySame(true,strlen($newRaw)<=$capacity,'manual mapping actual setting capacity');
    // Measure only added CPU parsing work against current normal and
    // representative near-capacity documents, no latency-based admission.
    $sample=['gatewayPaymentPolicies'=>achbotMethodPolicyDefaultDocument(),'walletState'=>'on'];
    $small=json_encode($sample,JSON_THROW_ON_ERROR);
    $sample['gatewayPaymentPolicies']['methods']['wallet']['access']=[
        achbotMethodPolicyPath('user_selection',achbotMethodPolicyFromAudience(['kind'=>'users','ids'=>[]]))];
    $emptyBytes=strlen(json_encode($sample,JSON_THROW_ON_ERROR));
    $idCount=intdiv($capacity-$emptyBytes+1,10); // nine decimal digits plus comma
    $sample['gatewayPaymentPolicies']['methods']['wallet']['access'][0]['expression']['args']['ids']=range(100000001,100000000+$idCount);
    $large=json_encode($sample,JSON_THROW_ON_ERROR);
    policySame(true,strlen($large)<=$capacity && strlen($large)>$capacity-10,'near actual column capacity');
    $parsePerformance=[];
    foreach (['default'=>$small,'near_storage_capacity'=>$large] as $label=>$sampleRaw) {
        $decoded=json_decode($sampleRaw,true,512,JSON_THROW_ON_ERROR);
        policySame($decoded,achbotMethodPolicyProjectState($decoded,achbotMethodPolicyAmbiguities(achbotSettingsInspectMembers($sampleRaw))),'valid settings projection '.$label);
        $times=[];
        foreach (['decode_only','decode_with_raw_validation'] as $mode) {
            $start=hrtime(true);
            for ($n=0;$n<50;$n++) {
                $state=json_decode($sampleRaw,true,512,JSON_THROW_ON_ERROR);
                if ($mode==='decode_with_raw_validation')
                    $state=achbotMethodPolicyProjectState($state,achbotMethodPolicyAmbiguities(achbotSettingsInspectMembers($sampleRaw)));
            }
            $times[$mode]=round((hrtime(true)-$start)/1e6/50,4);
        }
        $parsePerformance[$label]=['bytes'=>strlen($sampleRaw),'iterations'=>50,'mean_ms'=>$times];
    }
    $plan=achbotMethodPolicyMigrationPlan($raw,$capacity,$now);
    $s=achbotProviderStatement($db,"INSERT INTO setting(type,value) VALUES ('BOT_STATES',?)",'s',[$raw]);$s->close();
    $s=achbotProviderStatement($db,"INSERT INTO setting(type,value) VALUES ('PAYMENT_KEYS','{}')");$s->close();
    $before=achbotProviderRow($db,"SELECT value FROM setting WHERE type='BOT_STATES'")['value'];
    try {
        achbotMethodPolicyMigrateSettings($db,str_repeat('0',64),$plan['after_sha256'],$now);
        throw new RuntimeException('stale preview accepted');
    } catch (DomainException $e) {policySame('payment_policy_migration_preview_changed',$e->getMessage(),'stale preview');}
    policySame($before,achbotProviderRow($db,"SELECT value FROM setting WHERE type='BOT_STATES'")['value'],'stale migration untouched');
    try {achbotMethodPolicyMigrationPlan($raw,strlen($plan['value'])-1,$now);throw new RuntimeException('oversize accepted');}
    catch (DomainException $e) {policySame('payment_policy_settings_capacity',$e->getMessage(),'actual storage boundary');}
    $applied=achbotMethodPolicyMigrateSettings($db,$plan['before_sha256'],$plan['after_sha256'],$now);
    $after=achbotProviderRow($db,"SELECT value FROM setting WHERE type='BOT_STATES'")['value'];
    policySame($plan['value'],$after,'exact saved document');
    policySame('{}',json_encode(json_decode($after)->object),'unrelated object shape');
    policySame('{}',achbotProviderRow($db,"SELECT value FROM setting WHERE type='PAYMENT_KEYS'")['value'],'unrelated row');
    policySame($plan['after_sha256'],$applied['after_sha256'],'applied hash');
    $repeat=achbotMethodPolicyMigrationPlan($after,$capacity,$now);
    policySame($after,$repeat['value'],'already converted no rewrite');
    achbotMethodPolicyMigrateSettings($db,$repeat['before_sha256'],$repeat['after_sha256'],$now);
    $s=achbotProviderStatement($db,"INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}')");$s->close();
    try {achbotMethodPolicyMigrateSettings($db,$repeat['before_sha256'],$repeat['after_sha256'],$now);throw new RuntimeException('ambiguous row accepted');}
    catch (DomainException $e) {policySame('payment_policy_settings_ambiguous',$e->getMessage(),'ambiguous row');}
    policySame($after,achbotProviderRow($db,"SELECT value FROM setting WHERE type='BOT_STATES' ORDER BY id LIMIT 1")['value'],'ambiguous migration untouched');
    $db->close();
}
echo json_encode(['status'=>'PASS','checks'=>$checks, 'performance'=>$performance??[],'source_real_parity_cases'=>$parity??0,'manual_mapping_cases'=>$mappingCases,
    'raw_document_checks'=>$rawChecks,'registry_identity_checks'=>$registryChecks,'raw_decode_performance'=>$parsePerformance??[]],JSON_THROW_ON_ERROR),"\n";
