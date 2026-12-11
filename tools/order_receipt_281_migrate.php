<?php
declare(strict_types=1);
/** Offline, fenced-instance receipt mirror conversion. No web ingress or raw payload output. */
if (PHP_SAPI!=='cli') {http_response_code(404);exit;}
ini_set('display_errors','0');ini_set('log_errors','0');error_reporting(E_ALL);
require_once __DIR__.'/order_receipt_281_migration.php';

function receiptMigrationReport(array $report,int $code): never {
    echo json_encode($report,JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES),"\n";exit($code);
}
$mode=$argv[1]??'';
if (!(($mode==='preview' && $argc===2) || ($mode==='apply' && $argc===3)))
    receiptMigrationReport(['status'=>'BLOCK','reason'=>'usage_preview_or_apply_preview_hash'],2);
$name=getenv('ACHBOT_MIGRATION_DB_NAME');$user=getenv('ACHBOT_MIGRATION_DB_USER');
$password=getenv('ACHBOT_MIGRATION_DB_PASSWORD');$socket=getenv('ACHBOT_MIGRATION_DB_SOCKET')?:null;
if (!is_string($name) || $name==='' || !is_string($user) || $user==='' || $password===false)
    receiptMigrationReport(['status'=>'BLOCK','reason'=>'explicit_local_db_environment_required'],2);
try {
    mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
    $db=new mysqli('localhost',$user,$password,$name,0,$socket);
    $db->set_charset('utf8mb4');
    $db->query("SET SESSION time_zone='+00:00'");
    receiptMigrationReport(achbotOrderReceiptMirrorMigrate($db,$mode==='apply'?$argv[2]:null),0);
} catch (Throwable $e) {
    $reason=$e instanceof RuntimeException &&
        preg_match('/\Areceipt_mirror_[a-z0-9_]+\z/D',$e->getMessage())?$e->getMessage():'receipt_mirror_migration_failed';
    receiptMigrationReport(['status'=>'BLOCK','mode'=>$mode,'reason'=>$reason,
        'error_class'=>get_class($e),'error_code'=>$e->getCode()],2);
}
