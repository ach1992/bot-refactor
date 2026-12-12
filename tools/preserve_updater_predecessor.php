<?php
declare(strict_types=1);

// One-time source-only procedure for a transition from a release whose
// worker recursively retires its former recovery operation. Never installed
// in the serving runtime; does not change the predecessor or its pointers.
if (PHP_SAPI!=='cli' || realpath($_SERVER['SCRIPT_FILENAME']??'')!==__FILE__) exit(1);
require_once __DIR__.'/../src/Updater/ArtifactLifecycle.php';

use AchBot\Updater\{ArtifactLifecycle,Package,RuntimeFiles,Storage};

function preserveBytes(string $destination,string $bytes): void
{
    $fp=fopen($destination,'xb');
    if ($fp===false) throw new RuntimeException('evidence_create_failed');
    try {
        if (fwrite($fp,$bytes)!==strlen($bytes) || !fflush($fp) || !fsync($fp))
            throw new RuntimeException('evidence_write_failed');
    } finally { fclose($fp); }
    if (hash_file('sha256',$destination)!==hash('sha256',$bytes))
        throw new RuntimeException('evidence_metadata_verification_failed');
}

/** Copy evidence without dereferencing links. Exclude only exact duplicates. */
function preserveTree(Storage $storage,string $source,string $destination,array $owned,
    string $relative,array &$inventory,int &$excluded): void
{
    if (!mkdir($destination,0700)) throw new RuntimeException('evidence_directory_failed');
    foreach (scandir($source) as $name) {
        if ($name==='.' || $name==='..') continue;
        $path=$source.'/'.$name;$to=$destination.'/'.$name;
        $key=$relative===''?$name:$relative.'/'.$name;
        $st=lstat($path);
        if ($st===false) throw new RuntimeException('evidence_source_unavailable');
        $type=$st['mode']&0170000;
        if ($type===0040000) {
            preserveTree($storage,$path,$to,$owned,$key,$inventory,$excluded);
            continue;
        }
        if ($type===0120000) {
            $link=readlink($path);
            if ($link===false || !symlink($link,$to) || readlink($to)!==$link)
                throw new RuntimeException('evidence_link_copy_failed');
            $inventory[$key]=['link'=>$link];
            continue;
        }
        if ($type!==0100000) throw new RuntimeException('evidence_special_file_requires_manual_preservation');
        $parts=explode('/',$key,2);
        $expected=count($parts)===2?($owned[$parts[0]][$parts[1]]??null):null;
        if ($expected!==null && $st['nlink']===1 && RuntimeFiles::matches($path,$expected)) {
            ++$excluded;
            continue;
        }
        $identity=['size'=>$st['size'],'sha256'=>hash_file('sha256',$path)];
        $from=fopen($path,'rb');$out=fopen($to,'xb');
        if (!$from || !$out) throw new RuntimeException('evidence_copy_open_failed');
        try {
            if (stream_copy_to_stream($from,$out)!==$identity['size'] || !fflush($out) || !fsync($out))
                throw new RuntimeException('evidence_copy_write_failed');
        } finally { fclose($from);fclose($out); }
        if (!RuntimeFiles::matches($path,$identity) || !RuntimeFiles::matches($to,$identity))
            throw new RuntimeException('evidence_copy_verification_failed');
        $inventory[$key]=$identity;
    }
    $storage->syncDirectory($destination);
    // Empty directories in the evidence copy contain no unique byte content.
    if (scandir($destination)===['.','..'] && !rmdir($destination))
        throw new RuntimeException('evidence_empty_directory_failed');
}

if ($argc!==2) {
    fwrite(STDERR,"Usage: php tools/preserve_updater_predecessor.php /absolute/installation/root\n");
    exit(2);
}
$oldUmask=umask(0077);
try {
    $storage=new Storage($argv[1]);
    $lease=$storage->lock('operation.lock',false);
    if ($lease===false) throw new RuntimeException('operation_active');
    try {
        if ($storage->read('activation.pending')!==null) throw new RuntimeException('activation_pending');
        $installed=$storage->read('installed.json');
        if ($installed===null) throw new RuntimeException('instance_adoption_required');
        Package::verifyInstalled($storage->root,$installed['manifest']);
        $rec=$storage->read('recovery.json');$op=$storage->read('operation.json');
        if ($op!==null && !in_array($op['phase']??null,['complete','rolled_back','failed_before_activation'],true))
            throw new RuntimeException('operation_active');
        if ($rec!==null && (($rec['phase']??null)!=='complete' ||
            ($rec['after']['manifest']??null)!==$installed['manifest']))
            throw new RuntimeException('recovery_identity_unproven');
        if ($rec===null && $op===null) {
            echo json_encode(['preserved'=>null,'reason'=>'no_previous_operation']).PHP_EOL;
            exit(0);
        }
        // Keep the currently referenced operation and recovery metadata only.
        // The old worker can retire its own former operation directory but
        // never this sibling evidence directory.
        foreach ([$rec,$op] as $record)
            if ($record!==null) $storage->operation($record['id']);
        $suffix=($rec['id']??$op['id']).'-'.bin2hex(random_bytes(8));
        $temporary=$storage->directory.'/preserving-'.$suffix;
        $final=$storage->directory.'/preserved-'.$suffix;
        if (!mkdir($temporary,0700)) throw new RuntimeException('evidence_directory_failed');
        $inventory=[];$excluded=[];
        foreach (['recovery'=>$rec,'operation'=>$op] as $kind=>$record) {
            if ($record===null) continue;
            if ($kind!=='operation' || $record!==$rec)
                preserveBytes($temporary.'/'.$kind.'.json',json_encode($record,JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES)."\n");
            $id=$record['id'];
            if (isset($inventory[$id])) continue;
            $inventory[$id]=[];$excluded[$id]=0;
            preserveTree($storage,$storage->operation($id),$temporary.'/operation-'.$id,
                ArtifactLifecycle::ownedMembers($record),'',$inventory[$id],$excluded[$id]);
        }
        preserveBytes($temporary.'/receipt.json',json_encode([
            'installed'=>$installed['tag'],'candidate'=>$installed['manifest']['candidate'],
            'recovery_id'=>$rec['id']??null,'operation_id'=>$op['id']??null,
            'preserved'=>$inventory,'excluded_verified_duplicate_counts'=>$excluded,
        ],JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES)."\n");
        $storage->syncDirectory($temporary);
        if (file_exists($final) || is_link($final) || !rename($temporary,$final))
            throw new RuntimeException('evidence_publish_failed');
        $storage->syncDirectory();
        echo json_encode(['preserved'=>basename($final),'recovery_id'=>$rec['id']??null,
            'operation_id'=>$op['id']??null],JSON_THROW_ON_ERROR).PHP_EOL;
    } finally { fclose($lease); }
} catch (Throwable $e) {
    fwrite(STDERR,"Preservation did not complete; existing recovery was not modified. ".$e->getMessage()."\n");
    exit(1);
} finally { umask($oldUmask); }
