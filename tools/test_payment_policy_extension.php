<?php
declare(strict_types=1);
// Runs against a temporary source tree with only source registration
// additions, and against the suite's existing private socket-only DB.
require_once $argv[1].'/src/Finance/CheckoutAdmission.php';
require_once $argv[1].'/src/Finance/PaymentPolicyEditor.php';
$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$now=time();$method='fixture_method';
function verify(mixed $expected,mixed $actual,string $name): void {
    if ($expected!==$actual) throw new RuntimeException($name.': '.json_encode($actual));
}
$db->begin_transaction();
try {
    $doc=achbotMethodPolicyDefaultDocument();
    verify(true,isset($doc['methods'][$method]),'registered default');
    $defs=achbotMethodPolicyDefinitions($now);
    $editors=achbotMethodPolicyEditors($defs);
    $e=achbotMethodPolicyEditorNew($method,$doc['methods'][$method]);
    foreach (['section_access','entry_0','all','child_0','replace_leaf','type_fixture_condition'] as $action)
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
echo json_encode(['complete'=>true,'cases'=>['source_registered_method_discovery_and_admission','source_registered_condition_generic_editor','source_registered_requirement_generic_editor_and_proof_guard']]),"\n";
