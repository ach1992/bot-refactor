<?php
declare(strict_types=1);

if (PHP_SAPI !== 'cli' || realpath($_SERVER['SCRIPT_FILENAME']??'') !== __FILE__) {
    http_response_code(404);
    exit;
}
$codeRoot=dirname(__DIR__);
$root=$codeRoot;
// A verified previous runtime is the recovery engine even if the live
// updater was interrupted during replacement. The root is derived, not
// accepted as an arbitrary user-provided path.
if (basename($codeRoot)==='backup' &&
    preg_match('/\Aoperation-[0-9a-f]{32}\z/D',basename(dirname($codeRoot)))===1 &&
    basename(dirname($codeRoot,2))==='.achbot-updater') {
    $root=dirname($codeRoot,3);
}
require_once $codeRoot.'/src/Updater/Preparation.php';

use AchBot\Updater\Instance;
use AchBot\Updater\Storage;
use AchBot\Updater\Preparation;
use AchBot\Updater\Worker;

try {
    $action=$argv[1]??'status';
    if (!in_array($action,['doctor','adopt','check','status','update','prepare','worker','recover','rollback','recover-worker','rollback-worker'],true) ||
        count($argv)!==(in_array($action,['adopt','worker','recover-worker','rollback-worker'],true)?3:2) && !(count($argv)===1&&$action==='status')) {
        throw new RuntimeException('usage: php update/cli.php doctor|adopt VERSION|check|status|update|recover|rollback');
    }
    $instance=Instance::read($root);
    $storage=new Storage($root,in_array($action,['doctor','adopt'],true));
    $engine=new Preparation($instance,$storage);
    $result=match($action){
        'doctor'=>(static function() use ($instance,$storage):array {
            $storage->qualifyPrivacy($instance->url);
            $storage->enableGate();
            $cron=false;
            try { AchBot\Updater\CronQualification::requireProof($storage);$cron=true; } catch (Throwable) {}
            return ['storage_http_denied'=>true,'credentials_configured'=>$instance->configured(),
                'php'=>PHP_VERSION,'curl'=>extension_loaded('curl'),'zip'=>extension_loaded('zip'),
                'detached_worker_capability'=>Worker::capabilities()!==[],'cron_participation_qualified'=>$cron];
        })(),
        'adopt'=>$engine->adopt($argv[2]),
        'check'=>$engine->check(),
        'update','prepare'=>$engine->start(),
        'worker'=>$engine->prepareWorker($argv[2]),
        'recover'=>$engine->requestRecovery(),
        'rollback'=>$engine->requestRecovery(true),
        'recover-worker'=>$engine->recoveryWorker($argv[2],false),
        'rollback-worker'=>$engine->recoveryWorker($argv[2],true),
        'status'=>$engine->status(),
    };
    echo json_encode($result,JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES|JSON_UNESCAPED_UNICODE).PHP_EOL;
} catch (Throwable $e) {
    $message=$e instanceof RuntimeException &&
        preg_match('/\A[a-z][a-z0-9_]*(?::[A-Za-z0-9_.\/-]+){0,3}\z/D',$e->getMessage())
        ?$e->getMessage():'updater_operation_unavailable';
    fwrite(STDERR,json_encode(['error'=>$message],JSON_THROW_ON_ERROR).PHP_EOL);
    exit(1);
}
