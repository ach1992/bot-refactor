<?php
declare(strict_types=1);

namespace AchBot\Updater;

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__.'/Storage.php';
require_once __DIR__.'/RuntimeFiles.php';

/**
 * Private operation artifacts, under the same operation lease as activation.
 * Only recorded managed members are removed. No elapsed-time policy, DB
 * restoration, modification of live files, or traversal of unknown paths.
 */
final class ArtifactLifecycle
{
    private const DOWNLOADS=['runtime.zip','manifest.json','SHA256SUMS'];
    private const TERMINAL=['complete','rolled_back','failed_before_activation'];

    public function __construct(private readonly Storage $storage) {}

    private static function members(?array $manifest): array
    {
        return array_keys($manifest['files']??[]);
    }

    /** Remove only the named regular files; never follow links or remove extras. */
    private function removeMembers(string $root,array $members,bool $runtime=true): void
    {
        clearstatcache(true,$root);
        if (@lstat($root)===false) return;
        if (!is_dir($root) || realpath($root)!==$root)
            throw new \RuntimeException('artifact_directory_unsafe');
        $dirs=[$root=>true];
        foreach ($members as $name) {
            if (!is_string($name) || ($runtime?!Package::member($name):!in_array($name,self::DOWNLOADS,true)))
                throw new \RuntimeException('artifact_member_invalid');
            $parts=explode('/',$name);$path=$root;
            foreach (array_slice($parts,0,-1) as $part) {
                $path.='/'.$part;
                clearstatcache(true,$path);
                $st=@lstat($path);
                if ($st===false) continue 2;
                if (($st['mode'] & 0170000)!==0040000)
                    throw new \RuntimeException('artifact_parent_unsafe');
                $dirs[$path]=true;
            }
            $path.='/'.end($parts);
            clearstatcache(true,$path);
            $st=@lstat($path);
            if ($st===false) continue;
            if (($st['mode'] & 0170000)!==0100000 || $st['nlink']!==1)
                throw new \RuntimeException('artifact_member_unsafe');
            if (!@unlink($path)) throw new \RuntimeException('artifact_cleanup_failed');
        }
        $paths=array_keys($dirs);
        usort($paths,static fn(string $a,string $b):int=>strlen($b)<=>strlen($a));
        foreach ($paths as $path) {
            clearstatcache(true,$path);
            if (!is_dir($path)) continue;
            $this->storage->syncDirectory($path);
            if (scandir($path)===['.','..'] && !@rmdir($path))
                throw new \RuntimeException('artifact_cleanup_failed');
        }
        $this->storage->syncDirectory(dirname($root));
    }

    /** Adoption never creates a rollback point. */
    public function retireAdoption(string $id): void
    {
        $dir=$this->storage->operation($id);
        $this->removeMembers($dir.'/adoption',self::DOWNLOADS,false);
        $this->storage->removeEmptyOperation($id);
    }

    /**
     * Record exact members and compact diagnostic/migration provenance before
     * a durable pointer is superseded. A crash can leave a referenced record;
     * that record must not authorize removal until the pointer is released.
     */
    public function remember(array $op): void
    {
        $id=$op['id'];
        if (!in_array($op['phase']??null,self::TERMINAL,true))
            throw new \RuntimeException('artifact_retirement_state_invalid');
        if ($this->storage->retirement($id)!==null) return;
        $this->storage->writeRetirement($id,[
            'id'=>$id,'phase'=>$op['phase'],'target'=>$op['target']??null,
            'from'=>$op['before']['tag']??$op['from_tag']??null,
            'before_candidate'=>$op['before']['manifest']['candidate']??$op['from_commit']??null,
            'after_candidate'=>$op['after']['manifest']['candidate']??null,
            'updated_at'=>$op['updated_at']??null,'error'=>$op['error']??null,
            'cleanup_warning'=>$op['cleanup_warning']??null,
            'database_backup'=>$op['database_backup']??null,
            'migration_started'=>$op['migration_started']??false,
            'stage'=>self::members($op['after']['manifest']??null),
            'backup'=>self::members($op['before']['manifest']??null),
        ]);
    }

    /** The rollback worker may still be the previous release: restore its
     * full, exact target stage before queuing it, not after creating a fence. */
    public function prepareRollback(array $recovery,array $installed): array
    {
        if (!in_array($recovery['artifact_retirement']??null,['retiring','retired'],true))
            return $recovery;
        $dir=$this->storage->operation($recovery['id']);
        $manifest=$recovery['after']['manifest'];
        if ($manifest!==($installed['manifest']??null))
            throw new \RuntimeException('stage_restore_identity_changed');
        Package::verifyInstalled($dir.'/backup',$recovery['before']['manifest']);
        $stage=$dir.'/stage';
        clearstatcache(true,$stage);
        if (@lstat($stage)===false && !mkdir($stage,0700))
            throw new \RuntimeException('stage_restore_directory_failed');
        RuntimeFiles::restoreStage($this->storage->root,$manifest,$stage);
        unset($recovery['artifact_retirement']);
        $this->storage->write('recovery.json',$recovery);
        return $recovery;
    }

    /** All callers own the operation lease; no mutation on pending activation. */
    private function retireCompleted(array $rec,array $installed): void
    {
        if (($rec['artifact_retirement']??null)==='retired') return;
        $after=$rec['after']['manifest']??null;
        if (($rec['phase']??null)!=='complete' || !is_array($after) ||
            $after!==($installed['manifest']??null) ||
            ($rec['serving']['candidate']??null)!==$after['candidate'] ||
            ($rec['serving']['tree']??null)!==$after['tree']) return;
        $dir=$this->storage->operation($rec['id']);
        Package::verifyInstalled($this->storage->root,$after);
        Package::verifyInstalled($dir.'/backup',$rec['before']['manifest']);
        if (($rec['artifact_retirement']??null)!=='retiring') {
            Package::verifyInstalled($dir.'/stage',$after);
            // Persist intent before the first unlink. An interrupted cleanup
            // can be resumed or reversed without confusing missing stage files
            // with unexplained corruption.
            $rec['artifact_retirement']='retiring';
            $this->storage->write('recovery.json',$rec);
        }
        $this->removeMembers($dir.'/stage',self::members($after));
        $this->removeMembers($dir.'/download',self::DOWNLOADS,false);
        $rec['artifact_retirement']='retired';
        $this->storage->write('recovery.json',$rec);
    }

    private function retireRecorded(string $id,array $record,bool $referenced): void
    {
        if (($record['id']??null)!==$id || !in_array($record['phase']??null,self::TERMINAL,true))
            throw new \RuntimeException('artifact_retirement_state_invalid');
        if (!empty($record['retired'])) return;
        $dir=$this->storage->operation($id);
        if (empty($record['transients_retired'])) {
            $this->removeMembers($dir.'/download',self::DOWNLOADS,false);
            $this->removeMembers($dir.'/stage',$record['stage']);
            $record['transients_retired']=true;
            $this->storage->writeRetirement($id,$record);
        }
        // The just-completed rollback/recovery worker can still execute
        // its known-good backup. Retire that backup only after the operation
        // is no longer the current operation or the retained recovery point.
        if ($referenced) return;
        $this->removeMembers($dir.'/backup',$record['backup']);
        // Preserve real diagnostic evidence and migration dumps; do not
        // retain duplicate manifests or historical full state snapshots.
        if ($record['error']!==null || $record['cleanup_warning']!==null ||
            $record['database_backup']!==null || !empty($record['migration_started'])) {
            unset($record['stage'],$record['backup'],$record['transients_retired']);
            $record['retired']=true;
            $this->storage->writeRetirement($id,$record);
        } else {
            $this->storage->removeRetirement($id);
            $this->storage->removeEmptyOperation($id);
        }
    }

    /** Optional maintenance must never turn successful activation into failure. */
    public function reconcileLocked(): void
    {
        $op=null;$warning=false;
        try {
            if ($this->storage->read('activation.pending')!==null) return;
            $op=$this->storage->read('operation.json');
            $installed=$this->storage->read('installed.json');
            if ($installed===null) return;
            if ($op!==null && in_array($op['phase']??null,['download','stage'],true)) {
                // These phases are written only by a worker holding this
                // lease. A free lease here proves that preparation stopped.
                // Queued is intentionally excluded: a detached worker may
                // not yet have acquired the lease.
                if (($op['from_commit']??null)!==($installed['manifest']['candidate']??null)) return;
                Package::verifyInstalled($this->storage->root,$installed['manifest']);
                $op['phase']='failed_before_activation';
                $op['error']='interrupted_preparation';
                $op['updated_at']=gmdate('c');
                $this->storage->write('operation.json',$op);
            }
            if ($op!==null && !in_array($op['phase']??null,self::TERMINAL,true)) return;
            $rec=$this->storage->read('recovery.json');
            if ($rec!==null) {
                try { $this->retireCompleted($rec,$installed); }
                catch (\Throwable) { $warning=true; }
            }
            $current=$op['id']??null;$recovery=$rec['id']??null;
            $retireCurrent=false;$verifiedInstalled=false;
            if ($op!==null && $current!==$recovery &&
                in_array($op['phase'],['rolled_back','failed_before_activation'],true)) {
                $original=$op['before']['manifest']['candidate']??$op['from_commit']??null;
                if ($original!==null && $original===($installed['manifest']['candidate']??null) &&
                    ($op['phase']==='rolled_back' || empty($op['migration_started']))) {
                    try {
                        $record=$this->storage->retirement($current);
                        if ($record===null || empty($record['transients_retired'])) {
                            Package::verifyInstalled($this->storage->root,$installed['manifest']);
                            $verifiedInstalled=true;
                            $this->remember($op);
                            $retireCurrent=true;
                        }
                    } catch (\Throwable) { $warning=true; }
                }
            }
            foreach (scandir($this->storage->directory) as $name) {
                if (!preg_match('/\Aoperation-([0-9a-f]{32})\z/D',$name,$m)) continue;
                $id=$m[1];
                if ($id===$recovery || ($id===$current && !$retireCurrent)) continue;
                try {
                    $record=$this->storage->retirement($id);
                    if ($record!==null) {
                        if ($id!==$current && empty($record['retired']) && !$verifiedInstalled) {
                            Package::verifyInstalled($this->storage->root,$installed['manifest']);
                            $verifiedInstalled=true;
                        }
                        $this->retireRecorded($id,$record,$id===$current);
                    } elseif ($id!==$current) $this->storage->removeEmptyOperation($id);
                } catch (\Throwable) { $warning=true; }
            }
        } catch (\Throwable) { $warning=true; }
        if ($op===null) return;
        // Leave the terminal phase and its verified result unchanged.
        try {
            if ($warning && !isset($op['cleanup_warning'])) {
                $op['cleanup_warning']='artifact_cleanup_incomplete';
                $this->storage->write('operation.json',$op);
            } elseif (!$warning && ($op['cleanup_warning']??null)==='artifact_cleanup_incomplete') {
                unset($op['cleanup_warning']);
                $this->storage->write('operation.json',$op);
            }
        } catch (\Throwable) {}
    }

    /** Non-blocking maintenance for the newly installed management panel/check. */
    public function reconcile(): void
    {
        try {
            $lease=$this->storage->lock('operation.lock',false);
            if ($lease===false) return;
            try { $this->reconcileLocked(); }
            finally { fclose($lease); }
        } catch (\Throwable) {}
    }
}
