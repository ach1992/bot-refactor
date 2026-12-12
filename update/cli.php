<?php
declare(strict_types=1);

if (PHP_SAPI !== 'cli' || realpath($_SERVER['SCRIPT_FILENAME']??'') !== __FILE__) {
    http_response_code(404);
    exit;
}
require_once dirname(__DIR__).'/src/Updater/Preparation.php';

use AchBot\Updater\Instance;
use AchBot\Updater\Storage;
use AchBot\Updater\Preparation;

try {
    $root=dirname(__DIR__);
    $action=$argv[1]??'status';
    if (!in_array($action,['doctor','adopt','check','status','prepare'],true) ||
        count($argv)!==($action==='adopt'?3:2) && !(count($argv)===1&&$action==='status')) {
        throw new RuntimeException('usage: php update/cli.php doctor|adopt VERSION|check|status|prepare');
    }
    $instance=Instance::read($root);
    $storage=new Storage($root,in_array($action,['doctor','adopt'],true));
    $engine=new Preparation($instance,$storage);
    $result=match($action){
        'doctor'=>(static function() use ($instance,$storage):array {
            $storage->qualifyPrivacy($instance->url);
            return ['storage_http_denied'=>true,'credentials_configured'=>$instance->configured(),
                'php'=>PHP_VERSION,'curl'=>extension_loaded('curl'),'zip'=>extension_loaded('zip')];
        })(),
        'adopt'=>$engine->adopt($argv[2]),
        'check'=>$engine->check(),
        'prepare'=>$engine->prepare(),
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
