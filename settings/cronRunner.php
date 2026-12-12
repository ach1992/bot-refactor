<?php
/**
 * AChBot CLI Cron coordinator.
 *
 * Executes the four current jobs in isolated CLI processes, including admitted
 * canonical dispatch modes for broadcast and service maintenance.
 * Do not enable this while those commands are still scheduled: that would run
 * every worker twice. Keep the aaPanel one-minute cadence. This entrypoint
 * owns its per-installation nonblocking flock (aaPanel's saved flock flag
 * must NOT be presumed to enforce it).
 *
 * Child scripts are independent PHP CLI processes, not includes. This preserves
 * exit, mutable global state and PHP interpreter isolation. The inherited CWD
 * matches an ordinary shell invocation from the same Cron execution context.
 * No database connection or external scheduler is created here. A private
 * system lock file holds the single-flight lease for the full four-job run.
 */
if (PHP_SAPI !== 'cli') {
    http_response_code(404);
    exit;
}

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') !== __FILE__) {
    return; // Never start scheduled tasks merely because another CLI file includes us.
}

$workerMode=null;
$updaterDoctor=$argc===2 && $argv[1]==='--updater-doctor';
if ($argc===2 && in_array($argv[1],['--job=broadcast','--job=services'],true))
    $workerMode=substr($argv[1],6);
elseif ($argc!==1 && !$updaterDoctor) {
    fwrite(STDERR, "AChBot Cron: unexpected CLI arguments; no tasks started\n");
    exit(64);
}

if (!function_exists('flock')) {
    fwrite(STDERR,"AChBot Cron: flock unavailable; no tasks started\n");
    exit(78);
}
$installDirectory=realpath(dirname(__DIR__));
require_once dirname(__DIR__).'/src/Updater/Gate.php';
// The parent keeps its shared lease across all four processes. Admitted
// child modes may run while a pending activation is draining the batch.
$activationLease=$workerMode===null
    ?\AchBot\Updater\Gate::enter($installDirectory)
    :\AchBot\Updater\Gate::inherited($installDirectory,4);
if ($activationLease===false) {
    fwrite(STDERR,"AChBot Cron: instance activation pending or unavailable; no tasks started\n");
    exit($updaterDoctor || $workerMode!==null?78:0);
}
require __DIR__.'/CronExecution.php';
