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
        if (!$existing || ($existing['mode']&0170000)!==0100000 || $existing['nlink']!==1 ||
            ($existing['mode']&0077)!==0 || $existing['uid']!==$parent['uid'])
            throw new \RuntimeException('cron_qualification_file_unsafe');
        // Update only the web-owner-provisioned, verified descriptor. No
        // privileged chown/chmod/rename. A torn receipt is not proof and the
        // next actual tick can rewrite it. The original Cron lease serializes
        // writers; the reader accepts only a complete matching identity.
        $fp=@fopen($path,'r+ne');
        if (!$fp) throw new \RuntimeException('cron_qualification_write_failed');
        try {
            $opened=fstat($fp);
            clearstatcache(true,$path);
            $current=@lstat($path);
            if (!$opened || !$current || $opened['dev']!==$existing['dev'] ||
                $opened['ino']!==$existing['ino'] || $opened['dev']!==$current['dev'] ||
                $opened['ino']!==$current['ino'] || $opened['nlink']!==1 ||
                ($opened['mode']&0170000)!==0100000 || ($opened['mode']&0077)!==0 ||
                $opened['uid']!==$parent['uid'])
                throw new \RuntimeException('cron_qualification_file_unsafe');
            if (json_decode((string)stream_get_contents($fp),true)===$record) return;
            $raw=json_encode($record,JSON_THROW_ON_ERROR)."\n";
            if (!rewind($fp) || !ftruncate($fp,0) || fwrite($fp,$raw)!==strlen($raw) ||
                !fflush($fp) || (function_exists('fsync') && !fsync($fp)))
                throw new \RuntimeException('cron_qualification_write_failed');
        } finally { fclose($fp); }
    }

    public static function requireProof(Storage $storage): void
    {
        try { $receipt=$storage->read('cron-qualified.json'); }
        catch (\Throwable) { throw new \RuntimeException('cron_activation_participation_unproven'); }
        if (($receipt['gate']??null)!==Gate::identity($storage->root) ||
            !is_int($receipt['uid']??null) || !is_string($receipt['php']??null))
            throw new \RuntimeException('cron_activation_participation_unproven');
    }
}
