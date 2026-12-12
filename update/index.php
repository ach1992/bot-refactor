<?php
declare(strict_types=1);

// Keep the known-good recovery panel available while its managed source
// files are being replaced. The pointer is private, local and operation-owned.
$root=dirname(__DIR__);
$codeRoot=$root;
$pending=$root.'/.achbot-updater/activation.pending';
clearstatcache(true,$pending);
if (!is_file($pending)) {
    require_once $root.'/src/Updater/Gate.php';
    $panelLease=AchBot\Updater\Gate::enter($root);
    if ($panelLease===false) clearstatcache(true,$pending);
}
if (is_file($pending)) {
    try {
        $p=json_decode((string)file_get_contents($pending),true,512,JSON_THROW_ON_ERROR);
        $id=$p['id']??null;
        if (!is_string($id) || preg_match('/\A[0-9a-f]{32}\z/D',$id)!==1)
            throw new RuntimeException();
        $codeRoot=$root.'/.achbot-updater/operation-'.$id.'/backup';
        if (realpath($codeRoot)!==$codeRoot || !is_file($codeRoot.'/src/Updater/Panel.php'))
            throw new RuntimeException();
    } catch (Throwable) {http_response_code(503);echo 'Recovery panel unavailable.';exit;}
} elseif (($panelLease??null)===false) {
    http_response_code(503);exit;
}
require $codeRoot.'/src/Updater/Panel.php';
