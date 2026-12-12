<?php
declare(strict_types=1);

namespace AchBot\Updater;

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__.'/Storage.php';

/** Start the same installation's PHP CLI, without a shell or privileged service. */
final class Worker
{
    public static function capabilities(): array
    {
        if (!function_exists('proc_open') || !function_exists('proc_close')) {
            throw new \RuntimeException('worker_process_unavailable');
        }
        $php = null;
        $candidates = [PHP_BINDIR.'/php',dirname(PHP_BINARY).'/php','/usr/bin/php','/usr/local/bin/php'];
        if (PHP_SAPI === 'cli') array_unshift($candidates,PHP_BINARY);
        foreach (array_unique($candidates) as $candidate) {
            $resolved = realpath($candidate);
            if ($resolved === false || !is_file($resolved) || !is_executable($resolved)) continue;
            $p = @proc_open([$resolved,'-r',
                'echo json_encode([PHP_SAPI,PHP_MAJOR_VERSION,PHP_MINOR_VERSION,extension_loaded("curl"),extension_loaded("zip"),extension_loaded("mysqli")]);'],
                [0=>['file','/dev/null','r'],1=>['pipe','w'],2=>['file','/dev/null','a']],$pipes);
            if (!is_resource($p)) continue;
            $raw = stream_get_contents($pipes[1]);fclose($pipes[1]);
            $exit = proc_close($p);
            $capabilities=json_decode((string)$raw,true);
            if ($exit===0 && is_array($capabilities) && array_slice($capabilities,0,3)===['cli',PHP_MAJOR_VERSION,PHP_MINOR_VERSION] &&
                array_slice($capabilities,3)===[true,true,true]) {
                $php = $resolved;break;
            }
        }
        if ($php === null) throw new \RuntimeException('worker_php_cli_unavailable');
        $setsid = null;
        foreach (['/usr/bin/setsid','/bin/setsid'] as $path) {
            if (is_file($path) && is_executable($path)) {$setsid=realpath($path);break;}
        }
        if ($setsid === null) throw new \RuntimeException('worker_detach_unavailable');
        return ['php'=>$php,'setsid'=>$setsid];
    }

    /** The returned result is a launch receipt, never an update success. */
    public static function launch(Storage $storage, string $id, string $action='worker', bool $knownGood=false): void
    {
        $directory = $storage->operation($id);
        if (!in_array($action,['worker','recover-worker','rollback-worker'],true))
            throw new \RuntimeException('worker_action_invalid');
        $cli = ($knownGood?$directory.'/backup':$storage->root).'/update/cli.php';
        if (!is_file($cli) || is_link($cli)) throw new \RuntimeException('worker_entrypoint_unavailable');
        $tools = self::capabilities();
        $log = $directory.'/worker.log';
        $old = umask(0077);
        try {
            if (is_file($log) && !is_link($log)) $fp=@fopen($log,'abe');
            else $fp=@fopen($log,'xbe');
        } finally { umask($old); }
        if ($fp === false) throw new \RuntimeException('worker_log_unavailable');
        try {
            $process = @proc_open([$tools['setsid'],'--fork',$tools['php'],'-d','opcache.enable_cli=0',
                $cli,$action,$id],
                [0=>['file','/dev/null','r'],1=>$fp,2=>$fp],$pipes,$storage->root);
            if (!is_resource($process) || proc_close($process)!==0) {
                throw new \RuntimeException('worker_launch_failed');
            }
        } finally { fclose($fp); }
    }
}
