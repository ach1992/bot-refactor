<?php
declare(strict_types=1);
/** Explicit offline operator entrypoint; no web ingress or raw data output. */
if (PHP_SAPI!=='cli') {http_response_code(404);exit;}
ini_set('display_errors','0');ini_set('log_errors','0');error_reporting(E_ALL);
function achbotStorageMigrationReport(array $report,int $code): never {
    echo json_encode($report,JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES),"\n";exit($code);
}
function achbotStorageMigrationCli(callable $migrate,string $prefix,bool $requiresEvidenceKey=true): never {
    global $argv,$argc;
    $mode=$argv[1]??'';
    if (!(($mode==='preview' && $argc===2) || ($mode==='apply' && $argc===3)))
        achbotStorageMigrationReport(['status'=>'BLOCK','reason'=>'usage_preview_or_apply_preview_hash'],2);
    $name=getenv('ACHBOT_MIGRATION_DB_NAME');$user=getenv('ACHBOT_MIGRATION_DB_USER');
    $password=getenv('ACHBOT_MIGRATION_DB_PASSWORD');$socket=getenv('ACHBOT_MIGRATION_DB_SOCKET')?:null;
    $secret=getenv('ACHBOT_MIGRATION_WEBHOOK_SECRET');
    if (!is_string($name) || $name==='' || !is_string($user) || $user==='' ||
        $password===false || ($requiresEvidenceKey && (!is_string($secret) || $secret==='')))
        achbotStorageMigrationReport(['status'=>'BLOCK','reason'=>$requiresEvidenceKey
            ?'explicit_local_db_and_existing_key_required':'explicit_local_db_environment_required'],2);
    try {
        mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
        if ($requiresEvidenceKey) $GLOBALS['telegramWebhookSecret']=$secret;
        unset($secret);
        $db=new mysqli('localhost',$user,$password,$name,0,$socket);
        $db->set_charset('utf8mb4');
        $db->query("SET SESSION time_zone='+00:00'");
        achbotStorageMigrationReport($migrate($db,$mode==='apply'?$argv[2]:null),0);
    } catch (Throwable $e) {
        $reason=$e instanceof RuntimeException &&
            preg_match('/\A'.preg_quote($prefix,'/').'_[a-z0-9_]+\z/D',$e->getMessage())?$e->getMessage():$prefix.'_failed';
        achbotStorageMigrationReport(['status'=>'BLOCK','mode'=>$mode,'reason'=>$reason,
            'error_class'=>get_class($e),'error_code'=>$e->getCode()],2);
    }
}
