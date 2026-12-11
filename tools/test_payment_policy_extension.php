<?php
declare(strict_types=1);
// Runs against a temporary source tree with only source registration
// additions, and against the suite's existing private socket-only DB.
require_once $argv[1].'/src/Finance/CheckoutAdmission.php';
require_once $argv[1].'/src/Finance/PaymentPolicyEditor.php';
$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$now=time();$method='fixture_method';
// The pre-extension run creates a real version-1 installed document and
// evaluates it with the original source registration and same actor data.
if (($argv[4]??null)==='baseline') {
    $doc=achbotMethodPolicyDefaultDocument();
    $states=['gatewayPaymentPolicies'=>$doc];
    foreach (achbotCheckoutMethodRegistry() as $key=>$definition) {
        foreach ($definition['flags'] as $flag) $states[$flag]='on';
        $doc['methods'][$key]['access']=[
            achbotMethodPolicyPath('amount_or_phone',achbotMethodPolicyGroup('any',[
                achbotMethodPolicyLeaf('amount',['operator'=>'at_most','amount'=>120]),
                achbotMethodPolicyLeaf('phone',['mode'=>'mobile'])]))];
        if ($key==='wallet') $doc['methods'][$key]['mandatory']=[
            achbotMethodPolicyPath('cap',achbotMethodPolicyLeaf('amount',['operator'=>'at_most','amount'=>200]))];
    }
    $states['gatewayPaymentPolicies']=$doc;
    $decisions=[];
    $db->begin_transaction();
    try {
        foreach (['BUY_SUB','INCREASE_WALLET'] as $type) foreach ([100,121,201] as $amount)
            foreach (array_keys($doc['methods']) as $key)
                $decisions[$type][$amount][$key]=achbotCheckoutPolicyDecisionLocked($db,1001,$type,$amount,$states,$key,$now);
    } finally {$db->rollback();$db->close();}
    echo json_encode(['states'=>$states,'decisions'=>$decisions],JSON_THROW_ON_ERROR);exit;
}

function verify(mixed $expected,mixed $actual,string $name): void {
    if ($expected!==$actual) throw new RuntimeException($name.': '.json_encode($actual));
}
$db->begin_transaction();
try {
    $baseline=json_decode(file_get_contents($argv[4]),true,512,JSON_THROW_ON_ERROR);
    $states=$baseline['states'];$old=$states['gatewayPaymentPolicies'];
    $doc=achbotMethodPolicyCurrent($states,$now);
    verify(1,$old['version'],'installed roster revision');
    verify(2,$doc['version'],'expanded roster revision');
    verify(8,count($old['methods']),'existing methods');
    verify(9,count($doc['methods']),'new registered roster');
    foreach ($old['methods'] as $key=>$policy)
        verify($policy,$doc['methods'][$key],'preserve installed '.$key);
    foreach ($baseline['decisions'] as $type=>$amounts) foreach ($amounts as $amount=>$decisions)
        foreach ($decisions as $key=>$decision)
            verify($decision,achbotCheckoutPolicyDecisionLocked($db,1001,$type,(int)$amount,$states,$key,$now),'same installed decision '.$key);
    verify('nobody',$doc['methods'][$method]['access'][0]['expression']['kind'],'explicit new default');
    verify('DENY',achbotCheckoutPolicyDecisionLocked($db,1001,'INCREASE_WALLET',120,$states,$method,$now)['status'],'new flag off');
    $states['fixtureMethodState']='on';
    verify('DENY',achbotCheckoutPolicyDecisionLocked($db,1001,'INCREASE_WALLET',120,$states,$method,$now)['status'],'new source default remains denied');
    // Every historically required entry must still exist. A newer
    // document is also invalid if it drops the newly required method.
    $invalid=[];
    $bad=$old;unset($bad['methods']['wallet']);$invalid[]=$bad;
    $bad=$doc;unset($bad['methods'][$method]);$invalid[]=$bad;
    $bad=$old;$bad['methods']['wallet']['access']=null;$invalid[]=$bad;
    $bad=$old;$bad['methods'][$method]=$doc['methods'][$method];$invalid[]=$bad;
    $bad=$old;$bad['version']=999;$invalid[]=$bad;
    foreach ($invalid as $bad) {
        $badState=array_replace($states,['gatewayPaymentPolicies'=>$bad]);
        verify('DEFERRED',achbotCheckoutPolicyDecisionLocked($db,1001,'BUY_SUB',100,$badState,'wallet',$now)['status'],'corrupt roster fails closed');
    }
    verify($doc,achbotMethodPolicyCurrent(['gatewayPaymentPolicies'=>$doc],$now),'expanded current document');
    require_once $argv[1].'/tools/payment_policy_migration.php';
    $raw=json_encode($baseline['states']+['unrelated'=>(object)[]],JSON_THROW_ON_ERROR);
    $plan=achbotMethodPolicyMigrationPlan($raw,65535,$now);
    verify(false,$plan['before_sha256']===$plan['after_sha256'],'controlled roster evolution');
    $expanded=json_decode($plan['value'],true,512,JSON_THROW_ON_ERROR);
    verify($doc,$expanded['gatewayPaymentPolicies'],'migration preserves prior policies');
    verify('{}',json_encode(json_decode($plan['value'])->unrelated),'unrelated object preserved');
    verify($plan['after_sha256'],achbotMethodPolicyMigrationPlan($plan['value'],65535,$now)['after_sha256'],'current revision no-op');
    foreach ($invalid as $bad) {
        try {achbotMethodPolicyMigrationPlan(json_encode(['gatewayPaymentPolicies'=>$bad]),65535,$now);throw new LogicException('invalid registry migrated');}
        catch (InvalidArgumentException $expected) {}
    }
    verify('nobody',achbotMethodPolicyDefaultDocument()['methods'][$method]['access'][0]['expression']['kind'],'fresh new default');
    try {
        achbotMethodPolicyFromLegacy(['gatewayAudience'=>[$method=>'all']],array_keys($doc['methods']),$now);
        throw new LogicException('unexpected post-v1 legacy entry accepted');
    } catch (InvalidArgumentException $expected) {}

    $defs=achbotMethodPolicyDefinitions($now);
    $editors=achbotMethodPolicyEditors($defs);
    $e=achbotMethodPolicyEditorNew($method,$doc['methods'][$method]);
    foreach (['section_access','entry_0','make_group','child_0','replace_leaf','type_fixture_condition'] as $action)
        achbotMethodPolicyEditorAction($db,$e,$action,$now,$editors);
    achbotMethodPolicyEditorInput($e,'120',$now,$editors);
    foreach (['back','add_leaf','type_fixture_proof','choice_contact','back','back','preview'] as $action)
        achbotMethodPolicyEditorAction($db,$e,$action,$now,$editors);
    verify(true,$e['ready'],'generic preview');
    $doc['methods'][$method]=$e['draft'];
    $state=['fixtureMethodState'=>'on','gatewayPaymentPolicies'=>$doc];
    $validated=achbotMethodPolicyCurrent($state,$now);
    verify($e['draft'],$validated['methods'][$method],'canonical source validation');
    $db->query("DELETE FROM setting WHERE type IN ('BOT_STATES','PAYMENT_KEYS')");
    $q=achbotProviderStatement($db,"INSERT INTO setting(type,value) VALUES ('BOT_STATES',?),('PAYMENT_KEYS',?)",'ss',[json_encode($state),json_encode(['fixtureCredential'=>'local-fixture'])]);$q->close();
    $db->query("UPDATE users SET phone=NULL,phone_verified_at=NULL,phone_verification_source=NULL WHERE userid=1001");
    $decide=static fn($amount)=>achbotCheckoutPolicyDecisionLocked($db,1001,'INCREASE_WALLET',$amount,$state,$method,$now);
    verify('DENY',$decide(119)['status'],'extension condition');
    $decision=$decide(120);
    verify('NEEDS_ACTION',$decision['status'],'extension requirement');
    verify('fixture_proof',$decision['actions'][0]['kind'],'typed action');
    try {achbotCheckoutPolicyRequireAllowed($decision);throw new LogicException('unproven admitted');}
    catch (DomainException $e) {verify('checkout_method_unavailable',$e->getMessage(),'unsupported transport not admitted');}
    verify(false,isset(achbotCheckoutPaymentOptionsLocked($db,1001,'INCREASE_WALLET',120)[$method]),'unsupported transport not offered');
    // Existing trusted evidence fixture only; no synthetic transport is
    // installed, and no real payment, issue or proof callback is invoked.
    $db->query("UPDATE users SET phone='+989121234567',phone_verified_at=NOW(6),phone_verification_source='telegram_contact' WHERE userid=1001");
    verify('ALLOW',$decide(120)['status'],'extension proof resolved');
    verify(true,isset(achbotCheckoutPaymentOptionsLocked($db,1001,'INCREASE_WALLET',120)[$method]),'generic configured method discovery');
    $db->query("INSERT INTO pays(hash_id,user_id,type,price,request_date,state,checkout_draft_context,draft_expires_at) VALUES ('fixture-extension-admission',1001,'INCREASE_WALLET',120,UNIX_TIMESTAMP(),'pending',JSON_OBJECT('version',1),UNIX_TIMESTAMP()+1800)");
    $pay=achbotProviderRow($db,"SELECT * FROM pays WHERE hash_id='fixture-extension-admission' FOR UPDATE");
    verify(null,achbotCheckoutAdmitDraftLocked($db,$pay,$method),'shared actual topup admission');
    verify(0,(int)achbotProviderRow($db,"SELECT COUNT(*) AS n FROM payment_attempts")['n'],'no actual issuance');
} finally {$db->rollback();$db->close();}
echo json_encode(['complete'=>true,'cases'=>['source_registered_method_discovery_and_admission','source_registered_condition_generic_editor','source_registered_requirement_generic_editor_and_proof_guard','installed_registry_evolution_preserves_existing_policies_and_decisions']]),"\n";
