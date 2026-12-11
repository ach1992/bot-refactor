<?php
declare(strict_types=1);
/** Explicit, offline-operator CLI. Never loaded from application ingress. */
if (PHP_SAPI!=='cli') {http_response_code(404);exit;}
ini_set('display_errors','0');
ini_set('log_errors','0');
error_reporting(E_ALL);
require_once __DIR__.'/payment_policy_migration.php';

function migrationReport(array $report,int $code): never {
    echo json_encode($report,JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES),"\n";
    exit($code);
}
$mode=$argv[1]??'';
if (!(($mode==='preview' && $argc===2) || ($mode==='apply' && $argc===4)))
    migrationReport(['status'=>'BLOCK','reason'=>'usage_preview_or_apply_before_after_hashes'],2);
$name=getenv('ACHBOT_MIGRATION_DB_NAME');
$user=getenv('ACHBOT_MIGRATION_DB_USER');
$password=getenv('ACHBOT_MIGRATION_DB_PASSWORD');
$socket=getenv('ACHBOT_MIGRATION_DB_SOCKET')?:null;
// Run on the installation host or an authorized local recovery fixture.
// No private baseInfo.php is executed, and no network/provider calls occur.
if (!is_string($name) || $name==='' || !is_string($user) || $user==='' || $password===false)
    migrationReport(['status'=>'BLOCK','reason'=>'explicit_db_environment_required'],2);
try {
    mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
    $db=new mysqli('localhost',$user,$password,$name,0,$socket);
    $db->set_charset('utf8mb4');
    $now=time();
    if ($mode==='preview') {
        $db->query('START TRANSACTION READ ONLY');
        $q=achbotProviderStatement($db,"SELECT value FROM setting WHERE type='BOT_STATES' ORDER BY id LIMIT 2");
        $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
        if (count($rows)>1) throw new DomainException('payment_policy_settings_ambiguous');
        $raw=$rows[0]['value']??'{}';
        $capacity=achbotSettingsDocumentCapacity($db);
        $plan=achbotMethodPolicyMigrationPlan($raw,$capacity,$now);
        $state=json_decode($plan['value'],true,512,JSON_THROW_ON_ERROR);
        $counts=[];
        foreach ($state['gatewayPaymentPolicies']['methods'] as $key=>$policy)
            $counts[$key]=['access_paths'=>count($policy['access']),
                'active_access_paths'=>count(array_filter($policy['access'],static fn($p)=>$p['enabled'])),
                'mandatory_rules'=>count($policy['mandatory']),
                'active_mandatory_rules'=>count(array_filter($policy['mandatory'],static fn($p)=>$p['enabled']))];
        $db->rollback();
        unset($plan['value']);
        migrationReport(['status'=>'PASS','mode'=>'preview','settings_row_present'=>(bool)$rows,
            'capacity_bytes'=>$capacity,'method_counts'=>$counts]+$plan,0);
    }
    $result=achbotMethodPolicyMigrateSettings($db,$argv[2],$argv[3],$now);
    migrationReport(['status'=>'PASS','mode'=>'apply']+$result,0);
} catch (Throwable $e) {
    $reason=($e instanceof InvalidArgumentException || $e instanceof DomainException || $e instanceof RuntimeException)
        && preg_match('/\Apayment_policy_[a-z0-9_]+\z/D',$e->getMessage())
        ?$e->getMessage():'migration_failed';
    migrationReport(['status'=>'BLOCK','mode'=>$mode,'reason'=>$reason,'error_class'=>get_class($e),
        'error_code'=>$e->getCode()],2);
}
