<?php
declare(strict_types=1);

namespace AchBot\Updater;
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** A receipt from the real coordinator, not another lock or scheduler. */
final class CronQualification
{
    public static function record(string $root,$lease): void
    {
        if (PHP_SAPI!=='cli' || !is_resource($lease) || !function_exists('posix_geteuid'))
            throw new \RuntimeException('cron_activation_participation_unproven');
        $dir=Gate::directory($root);
        $stat=fstat($lease);$parent=@lstat($dir);$identity=Gate::identity($root);
        if (!$stat || !$parent || $identity!==['dev'=>(string)$stat['dev'],'ino'=>(string)$stat['ino']])
            throw new \RuntimeException('cron_activation_participation_unproven');
        $record=['gate'=>$identity,'uid'=>posix_geteuid(),'php'=>PHP_BINARY];
        $path=$dir.'/cron-qualified.json';
        clearstatcache(true,$path);
        $existing=@lstat($path);
        if ($existing && (($existing['mode']&0170000)!==0100000 || $existing['nlink']!==1 ||
            ($existing['mode']&0077)!==0 || $existing['uid']!==$parent['uid']))
            throw new \RuntimeException('cron_qualification_file_unsafe');
        if ($existing && json_decode((string)file_get_contents($path),true)===$record) return;

        $temp=$dir.'/cron-proof-'.bin2hex(random_bytes(16));
        $old=umask(0077);
        try { $fp=@fopen($temp,'xbe'); } finally { umask($old); }
        if (!$fp) throw new \RuntimeException('cron_qualification_write_failed');
        try {
            $raw=json_encode($record,JSON_THROW_ON_ERROR)."\n";
            if (fwrite($fp,$raw)!==strlen($raw) || !fflush($fp))
                throw new \RuntimeException('cron_qualification_write_failed');
            // Root Cron already owns its external lease. Only the new
            // receipt is assigned to this exact private directory's owner.
            if ($parent['uid']!==posix_geteuid() && !@chown($temp,$parent['uid']))
                throw new \RuntimeException('cron_qualification_owner_failed');
            if (function_exists('fsync') && !fsync($fp))
                throw new \RuntimeException('cron_qualification_write_failed');
            fclose($fp);$fp=null;
            if (!rename($temp,$path)) throw new \RuntimeException('cron_qualification_write_failed');
            $directory=@fopen($dir,'r');
            if (!is_resource($directory)) throw new \RuntimeException('cron_qualification_write_failed');
            try {
                if (function_exists('fsync') && !fsync($directory))
                    throw new \RuntimeException('cron_qualification_write_failed');
            } finally { fclose($directory); }
        } finally {
            if (is_resource($fp)) fclose($fp);
            if (is_file($temp)) unlink($temp);
        }
    }

    public static function requireProof(Storage $storage): void
    {
        $receipt=$storage->read('cron-qualified.json');
        if (($receipt['gate']??null)!==Gate::identity($storage->root) ||
            !is_int($receipt['uid']??null) || !is_string($receipt['php']??null))
            throw new \RuntimeException('cron_activation_participation_unproven');
    }
}
