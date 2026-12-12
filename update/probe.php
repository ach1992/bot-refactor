<?php
declare(strict_types=1);

// Only a local updater-generated, private challenge can request cache
// invalidation. This is not a general administrative or filesystem API.
header('Cache-Control: no-store, max-age=0');
header('Content-Type: application/json; charset=utf-8');
if (($_SERVER['REQUEST_METHOD']??'')!=='POST' ||
    !in_array(strtolower((string)($_SERVER['HTTPS']??'')),['on','1'],true)) {
    http_response_code(404);exit;
}
$token=$_SERVER['HTTP_X_ACHBOT_UPDATE_TOKEN']??null;
if (!is_string($token) || preg_match('/\A[0-9a-f]{64}\z/D',$token)!==1) {
    http_response_code(404);exit;
}
ini_set('display_errors','0');
try {
    $root=dirname(__DIR__);
    require_once $root.'/src/Updater/Serving.php';
    $storage=new AchBot\Updater\Storage($root);
    $state=$storage->read('serving-probe.json');
    if (!is_string($state['token']??null) || !hash_equals($state['token'],$token)) {
        http_response_code(404);exit;
    }
    if (($_SERVER['HTTP_X_ACHBOT_UPDATE_READINESS']??'')==='1') {
        require_once $root.'/src/Updater/Database.php';
        $db=AchBot\Updater\Database::read($root)->connect();
        try { AchBot\Updater\Database::readiness($db,$root); }
        finally { $db->close(); }
        $identity=require $root.'/update/identity.php';
        echo json_encode(['identity'=>$identity,'storage_ready'=>true],JSON_THROW_ON_ERROR);
    } else {
        echo json_encode(AchBot\Updater\Serving::invalidate($root,$state['manifest'],$state['paths']),
            JSON_THROW_ON_ERROR);
    }
} catch (Throwable) {
    http_response_code(503);
    echo '{"error":"serving_probe_failed"}';
}
