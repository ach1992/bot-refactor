<?php
/** Private, resumable transport of ONE verified ZIP; not a second dump engine. */
namespace AchBot\Backup\Database;

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);exit;
}

/** Hosted Bot API document uploads: 50 MB. A configured smaller limit
 * also permits bot-based retrieval (getFile has a separate 20 MB cap).
 * The default split size leaves headroom, not a total archive-size cap. */
function uploadPlan(int $bytes): array {
    $configured=getenv('ACHBOT_BACKUP_PART_BYTES');
    $limit=50000000;$partBytes=45000000;
    if ($configured!==false && $configured!=='') {
        $value=filter_var($configured,FILTER_VALIDATE_INT,['options'=>['min_range'=>1,'max_range'=>$limit]]);
        if ($value===false) throw new \RuntimeException('backup_part_limit_invalid');
        $limit=$partBytes=$value;
    }
    if ($bytes<=0) throw new \RuntimeException('backup_archive_size_invalid');
    if ($bytes<=$limit) return ['part_bytes'=>$bytes,'count'=>1];
    return ['part_bytes'=>$partBytes,'count'=>intdiv($bytes-1,$partBytes)+1];
}

/** The ordinary Telegram request timeout is unchanged. The default allows
 * 20s overhead and ~512 KiB/s payload throughput; slow hosts may tune it. */
function uploadTimeout(string $file): int {
    $override=getenv('ACHBOT_BACKUP_UPLOAD_TIMEOUT_SECONDS');
    if ($override!==false && $override!=='') {
        $n=filter_var($override,FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]);
        if ($n===false) throw new \RuntimeException('backup_upload_timeout_invalid');
        return $n;
    }
    $bytes=filesize($file);
    if ($bytes===false || $bytes<=0) throw new \RuntimeException('backup_upload_size_unavailable');
    return 20+intdiv($bytes-1,524288)+1;
}

function multipartPath(string $applicationRoot): string {
    return dirname(privateLockPath($applicationRoot)).'/pending';
}

function privateMultipartDirectory(string $dir): bool {
    clearstatcache(true,$dir);
    return !is_link($dir) && is_dir($dir) && (fileperms($dir)&0777)===0700 &&
        (!function_exists('posix_geteuid') || fileowner($dir)===posix_geteuid());
}

function privateMultipartFile(string $file): bool {
    clearstatcache(true,$file);
    return !is_link($file) && is_file($file) && (fileperms($file)&0777)===0600 &&
        (!function_exists('posix_geteuid') || fileowner($file)===posix_geteuid());
}

/** Never remove unknown paths. All files are exact children of the
 * verified installation-specific private directory. Manifest is last. */
function removeMultipart(string $dir): bool {
    if (!privateMultipartDirectory($dir)) return false;
    $files=scandir($dir);
    if ($files===false) return false;
    $names=array_values(array_diff($files,['.','..','manifest.json']));
    if (in_array('manifest.json',$files,true)) $names[]='manifest.json';
    foreach ($names as $name)
        if (!preg_match('/\A(?:archive\.zip|manifest\.(?:json|tmp)|backup-[0-9a-f]{24}\.zip\.part[0-9]+)\z/D',$name) ||
            !privateMultipartFile($dir.'/'.$name)) return false;
    foreach ($names as $name) if (!unlink($dir.'/'.$name)) return false;
    return rmdir($dir);
}

/** One atomic checkpoint per acknowledged part. Same archive ID/file name
 * is used after an ambiguous ACK; identical duplicate parts are harmless
 * on restore, not claimed to be exactly-once Telegram sends. */
function writeMultipartManifest(string $dir,array $state): void {
    $tmp=$dir.'/manifest.tmp';$path=$dir.'/manifest.json';
    if ((file_exists($tmp) || is_link($tmp)) && !privateMultipartFile($tmp))
        throw new \RuntimeException('backup_multipart_manifest_temp_unsafe');
    $json=json_encode($state,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
    if (file_put_contents($tmp,$json,LOCK_EX)!==strlen($json) || !chmod($tmp,0600) ||
        !rename($tmp,$path)) throw new \RuntimeException('backup_multipart_checkpoint_failed');
}

final class InvalidMultipartManifest extends \RuntimeException {}

function readMultipartManifest(string $dir): array {
    if (!privateMultipartDirectory($dir) || !privateMultipartFile($dir.'/manifest.json'))
        throw new \RuntimeException('backup_multipart_manifest_unsafe');
    $path=$dir.'/manifest.json';
    $size=filesize($path);
    $raw=@file_get_contents($path);
    clearstatcache(true,$path);
    if ($raw===false || $size===false || strlen($raw)!==$size || filesize($path)!==$size)
        throw new \RuntimeException('backup_multipart_manifest_read_failed');
    try {$state=json_decode($raw,true,32,JSON_THROW_ON_ERROR);}
    catch (\JsonException $e) {throw new InvalidMultipartManifest('backup_multipart_manifest_invalid');}
    $hex=static fn($v)=>is_string($v) && preg_match('/\A[a-f0-9]{64}\z/D',$v)===1;
    if (!is_array($state) || ($state['version']??null)!==1 ||
        !is_string($state['id']??null) || !preg_match('/\A[a-f0-9]{24}\z/D',$state['id']) ||
        !is_string($state['recipient']??null) || $state['recipient']==='' ||
        !is_string($state['caption']??null) || !is_int($state['bytes']??null) ||
        !is_int($state['part_bytes']??null) || $state['part_bytes']<=0 || $state['part_bytes']>50000000 ||
        $state['bytes']<=$state['part_bytes'] || !is_array($state['digests']??null) ||
        !array_is_list($state['digests']) || count($state['digests'])!==intdiv($state['bytes']-1,$state['part_bytes'])+1 ||
        !$hex($state['sha256']??null) || !is_int($state['next']??null) || $state['next']<0 ||
        $state['next']>count($state['digests']))
        throw new InvalidMultipartManifest('backup_multipart_manifest_invalid');
    foreach ($state['digests'] as $hash) if (!$hex($hash))
        throw new InvalidMultipartManifest('backup_multipart_digest_invalid');
    return $state;
}

/** Seal the whole archive and each part in one streaming read. Do not
 * recompute/hash the entire large archive on every retry. */
function stageMultipart(string $dir,string $zip,int $bytes,array $plan,string $caption,string $recipient): array {
    if (!mkdir($dir,0700)) throw new \RuntimeException('backup_multipart_directory_failed');
    $archive=$dir.'/archive.zip';
    if (!rename($zip,$archive) || !privateMultipartFile($archive))
        throw new \RuntimeException('backup_multipart_archive_stage_failed');
    $file=fopen($archive,'rb');
    if (!$file) throw new \RuntimeException('backup_multipart_archive_open_failed');
    try {
        $whole=hash_init('sha256');$digests=[];$remaining=$bytes;
        while ($remaining>0) {
            $part=hash_init('sha256');$left=min($remaining,$plan['part_bytes']);
            while ($left>0) {
                $chunk=fread($file,min($left,1048576));
                if ($chunk===false || $chunk==='') throw new \RuntimeException('backup_multipart_archive_read_failed');
                $n=strlen($chunk);$left-=$n;$remaining-=$n;
                hash_update($part,$chunk);hash_update($whole,$chunk);
            }
            $digests[]=hash_final($part);
        }
        if (fread($file,1)!=='' || count($digests)!==$plan['count'])
            throw new \RuntimeException('backup_multipart_archive_changed');
    } finally {fclose($file);}
    $state=['version'=>1,'id'=>bin2hex(random_bytes(12)),'recipient'=>$recipient,
        'caption'=>$caption,'bytes'=>$bytes,'part_bytes'=>$plan['part_bytes'],
        'sha256'=>hash_final($whole),'digests'=>$digests,'next'=>0];
    writeMultipartManifest($dir,$state);
    return $state;
}

/** A transport acknowledgement must identify the intended destination.
 * Injectable delivery callbacks can also return an explicit bool verdict. */
function backupDeliveryResult($reply,string $recipient): bool|array {
    if (is_bool($reply)) return $reply;
    require_once __DIR__.'/../Telegram/Response.php';
    if (\AchBot\Telegram\Response\acknowledgedMessageIdentity($reply,$recipient)!==null) return true;
    $outcome=\AchBot\Telegram\Response\deliveryOutcome($reply);
    return $outcome['retry_after']!==null?['retry_after'=>$outcome['retry_after']]:false;
}

/** Send at most one large part per existing Cron invocation so a large
 * backup does not monopolize the single-flight coordinator. False means
 * incomplete (or failed); only ALL acknowledged parts count as success. */
function deliverMultipart(string $dir,array $state,callable $deliver,$channelId): bool|array {
    $total=count($state['digests']);$next=$state['next'];
    if ($next===$total) {
        if (!removeMultipart($dir)) throw new \RuntimeException('backup_multipart_cleanup_failed');
        return true;
    }
    $archive=$dir.'/archive.zip';
    if (!privateMultipartFile($archive) || filesize($archive)!==$state['bytes'])
        throw new \RuntimeException('backup_multipart_archive_unavailable');
    $offset=$next*$state['part_bytes'];
    $length=min($state['part_bytes'],$state['bytes']-$offset);
    $part=$dir.'/backup-'.$state['id'].'.zip.part'.str_pad((string)($next+1),strlen((string)$total),'0',STR_PAD_LEFT);
    if (file_exists($part) || is_link($part)) {
        if (!privateMultipartFile($part) || !unlink($part))
            throw new \RuntimeException('backup_multipart_part_unsafe');
    }
    $in=fopen($archive,'rb');$out=null;
    if (!$in) throw new \RuntimeException('backup_multipart_archive_open_failed');
    try {
        $out=fopen($part,'xb');
        if (!$out || !chmod($part,0600) || fseek($in,$offset)!==0 ||
            stream_copy_to_stream($in,$out,$length)!==$length || !fflush($out))
            throw new \RuntimeException('backup_multipart_part_write_failed');
        fclose($out);$out=null;
        $actual=hash_file('sha256',$part);
        if ($actual===false) throw new \RuntimeException('backup_multipart_part_hash_read_failed');
        if ($actual!==$state['digests'][$next])
            throw new \RuntimeException('backup_multipart_part_integrity_failed');
        $caption=$state['caption']."\n".\achbotMessage('backup.database.multipart_part',[
            'id'=>$state['id'],'part'=>$next+1,'total'=>$total,'sha256'=>$state['sha256']]);
        $result=backupDeliveryResult($deliver($part,$caption,$channelId),(string)$channelId);
        if ($result!==true) {
            error_log('[AChBot backup] multipart_upload_failed id='.$state['id'].' part='.($next+1).' total='.$total);
            return $result;
        }
        $state['next']=$next+1;
        writeMultipartManifest($dir,$state);
    } finally {
        fclose($in);
        if (is_resource($out)) fclose($out);
        safeRemove($part);
    }
    if ($state['next']===$total) {
        if (!removeMultipart($dir)) throw new \RuntimeException('backup_multipart_cleanup_failed');
        return true;
    }
    return false;
}

/** Called under the existing scheduler lock; no external delivery until
 * an entire archive and recipient-bound manifest are durably staged. */
function resumeMultipart(string $dir,callable $deliver,$channelId): bool|array|null {
    if (!file_exists($dir) && !is_link($dir)) return null;
    if (!privateMultipartDirectory($dir))
        throw new \RuntimeException('backup_multipart_directory_unsafe');
    if (!file_exists($dir.'/manifest.json') && !is_link($dir.'/manifest.json')) {
        // Interrupted staging before first delivery, not a published backup.
        if (!removeMultipart($dir)) throw new \RuntimeException('backup_multipart_stage_cleanup_failed');
        return null;
    }
    try {$state=readMultipartManifest($dir);}
    catch (InvalidMultipartManifest $error) {
        // No reliable progress remains. Retire only the verified owned
        // spool; never guess an ACK or mix parts with a new backup ID.
        if (!removeMultipart($dir)) throw new \RuntimeException('backup_multipart_manifest_cleanup_failed');
        reportFailure($error->getMessage());
        return null;
    }
    if ($state['recipient']!==(string)$channelId) {
        // Never send an older recipient's pending snapshot to a new channel.
        if (!removeMultipart($dir)) throw new \RuntimeException('backup_multipart_recipient_cleanup_failed');
        reportFailure('multipart_recipient_changed');
        return null;
    }
    // A private archive removed by temporary-file cleanup or demonstrably
    // truncated cannot finish this ID. Rebuild instead of wedging every tick.
    $archive=$dir.'/archive.zip';
    $archiveSize=privateMultipartFile($archive)?filesize($archive):false;
    if ($state['next']<count($state['digests']) &&
        ((!file_exists($archive) && !is_link($archive)) ||
         ($archiveSize!==false && $archiveSize!==$state['bytes']))) {
        if (!removeMultipart($dir)) throw new \RuntimeException('backup_multipart_archive_cleanup_failed');
        reportFailure('multipart_archive_lost_or_truncated');
        return null;
    }
    try { return deliverMultipart($dir,$state,$deliver,$channelId); }
    catch (\RuntimeException $error) {
        if ($error->getMessage()!=='backup_multipart_part_integrity_failed') throw $error;
        // A different byte stream cannot complete the old backup. Do not
        // discard it for uncertain reads or unsafe paths.
        if (!removeMultipart($dir)) throw new \RuntimeException('backup_multipart_archive_cleanup_failed');
        reportFailure('multipart_archive_corrupt');
        return false;
    }
}
