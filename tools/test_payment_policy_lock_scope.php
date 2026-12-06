<?php
declare(strict_types=1);
// One isolated, read-only evaluation transaction. The Python fixture
// owns the private socket and releases the transaction after lock probes.
require_once __DIR__.'/payment_policy_migration.php';
require_once __DIR__.'/legacy_payment_policy_oracle.php';
require_once __DIR__.'/../src/Finance/CheckoutAdmission.php';
$db=new mysqli('localhost','root','',$argv[2],0,$argv[1]);
$db->set_charset('utf8mb4');
$now=time();
$rule=achbotGatewayRuleBlank('all');
$rule['metrics']['buy']=['count'=>1,'days'=>0,'direction'=>'older'];
$states=['walletState'=>'on','gatewayRules'=>['version'=>1,'methods'=>['wallet'=>[$rule]]]];
if ($argv[3]==='canonical')
    $states=achbotMethodPolicyMigratedStates($states,array_keys(achbotCheckoutMethodRegistry()),$now);
if (!$db->begin_transaction()) throw new RuntimeException('fixture_begin');
try {
    achbotPayUxLockDraftOwner($db,1001);
    // The settings lock is the actual production shared reader, against
    // the same exact settings row in either comparison.
    $stored=achbotPayUxCurrentStatesLocked($db);
    if ($stored===null || ($stored['fixture_lock_marker']??null)!==1) throw new RuntimeException('fixture_setting_missing');
    $allow=$argv[3]==='legacy'?
        achbotCheckoutMethodAllowedLocked($db,'wallet',1001,$states,'BUY_SUB',100):
        achbotCheckoutPolicyDecisionLocked($db,1001,'BUY_SUB',100,$states,'wallet',$now)['status']==='ALLOW';
    if (!$allow) throw new RuntimeException('fixture_policy_denied');
    echo "LOCKED\n";flush();
    if (fgets(STDIN)!=="release\n") throw new RuntimeException('fixture_release_missing');
} finally {$db->rollback();$db->close();}
echo "RELEASED\n";
