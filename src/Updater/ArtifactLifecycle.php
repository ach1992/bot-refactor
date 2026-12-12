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

    /** Compact exact byte identities, not just names or lengths. */
    public static function ownedMembers(array $op): array
    {
        $compact=static function(array $files): array {
            $out=[];
            foreach ($files as $name=>$record) {
                if (is_int($record['size']??null) && is_string($record['sha256']??null) &&
                    preg_match('/\A[0-9a-f]{64}\z/D',$record['sha256']))
                    $out[$name]=['size'=>$record['size'],'sha256'=>$record['sha256']];
            }
            return $out;
        };
        $assets=$op['after']['assets']??$op['assets']??[];
        $downloads=[];
        foreach (['archive'=>'runtime.zip','manifest'=>'manifest.json','sums'=>'SHA256SUMS'] as $kind=>$name)
            if (isset($assets[$kind])) $downloads[$name]=$assets[$kind];
        return ['stage'=>$compact($op['after']['manifest']['files']??[]),
            'backup'=>$compact($op['before']['manifest']['files']??[]),
            'download'=>$compact($downloads)];
    }

    /**
     * Retire only exact byte-identical members, including after interruption.
     * Unverified partial bytes and unexpected replacements remain evidence.
     * Continue retiring other proven members before reporting drift.
     */
    private function removeMembers(string $root,array $members,bool $runtime=true): void
    {
        clearstatcache(true,$root);
        if (@lstat($root)===false) return;
        if (!is_dir($root) || realpath($root)!==$root)
            throw new \RuntimeException('artifact_directory_unsafe:'.basename($root));
        $dirs=[$root=>true];$warning=null;
        if (!$runtime) foreach (self::DOWNLOADS as $name) $members[$name]??=null;
        foreach ($members as $name=>$record) {
            if (!is_string($name) || ($runtime?!Package::member($name):!in_array($name,self::DOWNLOADS,true)))
                throw new \RuntimeException('artifact_member_invalid');
            $parts=explode('/',$name);$path=$root;
            foreach (array_slice($parts,0,-1) as $part) {
                $path.='/'.$part;
                clearstatcache(true,$path);
                $st=@lstat($path);
                if ($st===false) continue 2;
                if (($st['mode'] & 0170000)!==0040000) {
                    $warning??='artifact_parent_unsafe:'.basename($root).'/'.$name;
                    continue 2;
                }
                $dirs[$path]=true;
            }
            $path.='/'.end($parts);
            clearstatcache(true,$path);
            $st=@lstat($path);
            if ($st===false) continue;
            if (($st['mode'] & 0170000)!==0100000 || $st['nlink']!==1) {
                $warning??='artifact_member_unsafe:'.basename($root).'/'.$name;
                continue;
            }
            if ($record===null || !RuntimeFiles::matches($path,$record)) {
                $warning??='artifact_member_unproven:'.basename($root).'/'.$name;
                continue;
            }
            if (!@unlink($path)) $warning??='artifact_cleanup_failed:'.basename($root).'/'.$name;
        }
        $paths=array_keys($dirs);
        usort($paths,static fn(string $a,string $b):int=>strlen($b)<=>strlen($a));
        foreach ($paths as $path) {
            clearstatcache(true,$path);
            if (!is_dir($path)) continue;
            $this->storage->syncDirectory($path);
            if (scandir($path)===['.','..'] && !@rmdir($path))
                $warning??='artifact_cleanup_failed:'.basename($root);
        }
        $this->storage->syncDirectory(dirname($root));
        if ($warning!==null) throw new \RuntimeException($warning);
    }

    /** Adoption never creates a rollback point. */
    public function retireAdoption(string $id,array $assets): void
    {
        $dir=$this->storage->operation($id);
        $this->removeMembers($dir.'/adoption',self::ownedMembers(['assets'=>$assets])['download'],false);
        $this->storage->removeEmptyOperation($id);
    }

    private static function diagnostic(array $op): array
    {
        return ['id'=>$op['id'],'phase'=>$op['phase'],'direction'=>$op['direction']??'forward',
            'target'=>$op['target']??null,'updated_at'=>$op['updated_at']??null,
            'error'=>$op['error']??null,'cleanup_warning'=>$op['cleanup_warning']??null];
    }

    /** Keep distinct material outcomes, not full operation snapshots. */
    private static function appendDiagnostic(array $history,array $item): array
    {
        if ($item['error']===null && $item['cleanup_warning']===null && !isset($item['receipt_error'])) return $history;
        $key=hash('sha256',json_encode([$item['phase'],$item['direction'],$item['error'],
            $item['cleanup_warning'],$item['receipt_error']??null],JSON_THROW_ON_ERROR));
        $history[$key]=$item;
        return $history;
    }

    /** A historical recovery pointer is a fallback, not a newer observation. */
    private static function latestDiagnostic(array $previous,array $candidate,bool $historical): array
    {
        if (isset($previous['phase']) && $historical &&
            strcmp((string)($previous['updated_at']??''),(string)($candidate['updated_at']??''))>=0)
            return self::diagnostic($previous);
        return self::diagnostic($candidate);
    }

    /**
     * Reconcile a receipt when the same operation later rolls back or fails.
     * A historical recovery pointer must not overwrite a newer disposition.
     */
    public function remember(array $op,bool $historical=false): void
    {
        $id=$op['id'];
        if (!in_array($op['phase']??null,self::TERMINAL,true))
            throw new \RuntimeException('artifact_retirement_state_invalid');
        $previous=$this->storage->retirement($id)??[];
        $diagnostic=self::diagnostic($op);
        $latest=self::latestDiagnostic($previous,$diagnostic,$historical);
        $record=array_replace($previous,$latest,[
            'from'=>$op['before']['tag']??$op['from_tag']??($previous['from']??null),
            'before_candidate'=>$op['before']['manifest']['candidate']??$op['from_commit']??($previous['before_candidate']??null),
            'after_candidate'=>$op['after']['manifest']['candidate']??($previous['after_candidate']??null),
            'database_backup'=>$op['database_backup']??($previous['database_backup']??null),
            'migration_started'=>!empty($op['migration_started'])||!empty($previous['migration_started']),
            'diagnostics'=>self::appendDiagnostic($previous['diagnostics']??[],$diagnostic),
        ]);
        if ($previous===[] || !empty($previous['preservation_only']) ||
            ($previous['phase']??null)!==$latest['phase'] ||
            ($previous['direction']??null)!==$latest['direction']) {
            unset($record['retired'],$record['transients_retired'],$record['preservation_only']);
        }
        if (empty($record['retired'])) {
            foreach (self::ownedMembers($op) as $kind=>$members)
                $record[$kind]=array_replace($previous[$kind]??[],$members);
        }
        if ($record!==$previous) $this->storage->writeRetirement($id,$record);
    }

    /**
     * Before replacing a terminal pointer, retain its compact evidence.
     * If optional cleanup receipt creation fails, carry it in the next
     * durable operation instead. Never veto a valid rollback for cleanup.
     */
    public function preserveBeforeReplacement(?array $old,array $next,bool $historical=false): array
    {
        $deferred=$next['deferred_diagnostics']??[];
        foreach ($old['deferred_diagnostics']??[] as $id=>$items)
            $deferred[$id]=array_replace($items,$deferred[$id]??[]);
        $next['deferred_diagnostics']=$deferred;
        if ($old!==null && in_array($old['phase']??null,self::TERMINAL,true)) {
            try { $this->remember($old,$historical); }
            catch (\Throwable) {
                $item=self::diagnostic($old);
                $item['receipt_error']='retirement_record_failed:'.$old['id'];
                $item['historical']=$historical;
                $next['deferred_diagnostics'][$old['id']]=self::appendDiagnostic(
                    $next['deferred_diagnostics'][$old['id']]??[],$item);
                $next['cleanup_warning']=$item['receipt_error'];
            }
        }
        if ($next['deferred_diagnostics']===[]) unset($next['deferred_diagnostics']);
        elseif (!isset($next['cleanup_warning']))
            $next['cleanup_warning']='retirement_record_failed:'.array_key_first($next['deferred_diagnostics']);
        return $next;
    }

    /** Retry compact deferred evidence, never authorize deletion from it. */
    private function flushDeferred(array &$op): void
    {
        foreach ($op['deferred_diagnostics']??[] as $id=>$items) {
            try {
                $this->storage->operation($id,true);
                $record=$this->storage->retirement($id)??[
                    'id'=>$id,'preservation_only'=>true];
                $record['diagnostics']=array_replace($record['diagnostics']??[],$items);
                foreach ($items as $item) {
                    // An older deferred receipt must not regress a newer
                    // terminal disposition already saved by another attempt.
                    if (isset($record['phase']) &&
                        strcmp((string)($record['updated_at']??''),(string)($item['updated_at']??''))>0) continue;
                    $latest=self::latestDiagnostic($record,$item,!empty($item['historical']));
                    if (($record['phase']??null)!==$latest['phase'] ||
                        ($record['direction']??null)!==$latest['direction'])
                        unset($record['transients_retired']);
                    $record=array_replace($record,$latest);
                }
                $this->storage->writeRetirement($id,$record);
                // A missing operation directory may have been recreated.
                $this->storage->syncDirectory();
                unset($op['deferred_diagnostics'][$id]);
            } catch (\Throwable) { $op['cleanup_warning']='retirement_record_failed:'.$id; }
        }
        if (empty($op['deferred_diagnostics'])) unset($op['deferred_diagnostics']);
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
        $members=self::ownedMembers($rec);
        $warning=null;
        try { $this->removeMembers($dir.'/stage',$members['stage']); }
        catch (\Throwable $e) { $warning=$e; }
        try { $this->removeMembers($dir.'/download',$members['download'],false); }
        catch (\Throwable $e) { $warning??=$e; }
        if ($warning!==null) throw $warning;
        $rec['artifact_retirement']='retired';
        $this->storage->write('recovery.json',$rec);
    }

    private function retireRecorded(string $id,array $record,bool $referenced): void
    {
        if (!empty($record['preservation_only'])) return;
        if (($record['id']??null)!==$id || !in_array($record['phase']??null,self::TERMINAL,true))
            throw new \RuntimeException('artifact_retirement_state_invalid');
        if (!empty($record['retired']) ||
            ($record['phase']==='failed_before_activation' && !empty($record['migration_started']))) return;
        $dir=$this->storage->operation($id);
        $warning=null;
        if (empty($record['transients_retired'])) {
            try { $this->removeMembers($dir.'/download',$record['download']??[],false); }
            catch (\Throwable $e) { $warning=$e; }
            try { $this->removeMembers($dir.'/stage',$record['stage']??[]); }
            catch (\Throwable $e) { $warning??=$e; }
            if ($warning===null) {
                $record['transients_retired']=true;
                $this->storage->writeRetirement($id,$record);
            }
        }
        // The just-completed rollback/recovery worker can still execute
        // its known-good backup. Retire that backup only after the operation
        // is no longer the current operation or the retained recovery point.
        if (!$referenced) {
            try { $this->removeMembers($dir.'/backup',$record['backup']??[]); }
            catch (\Throwable $e) { $warning??=$e; }
        }
        if ($warning!==null) throw $warning;
        if ($referenced) return;
        // Preserve real diagnostic evidence and migration dumps; do not
        // retain duplicate manifests or historical full state snapshots.
        $remaining=array_diff(scandir($dir),['.','..','retirement.json']);
        if ($record['error']!==null || $record['cleanup_warning']!==null ||
            $record['database_backup']!==null || !empty($record['migration_started']) ||
            !empty($record['diagnostics']) || $remaining!==[]) {
            unset($record['stage'],$record['backup'],$record['download'],$record['transients_retired']);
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
        $op=null;$originalOp=null;$warning=null;
        try {
            if ($this->storage->read('activation.pending')!==null) return;
            $op=$this->storage->read('operation.json');$originalOp=$op;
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
            if ($op!==null) {
                $this->flushDeferred($op);
                if (($op['error']??null) || ($op['cleanup_warning']??null)) {
                    try { $this->remember($op); }
                    catch (\Throwable $e) { $warning='retirement_record_failed:'.$op['id']; }
                }
            }
            $rec=$this->storage->read('recovery.json');
            if ($rec!==null) {
                try { $this->retireCompleted($rec,$installed); }
                catch (\Throwable $e) { $warning??=self::cleanupReason($e); }
            }
            $current=$op['id']??null;$recovery=$rec['id']??null;
            $retireCurrent=false;$verifiedInstalled=false;
            if ($op!==null && $current!==$recovery &&
                in_array($op['phase'],['rolled_back','failed_before_activation'],true)) {
                $original=$op['before']['manifest']['candidate']??$op['from_commit']??null;
                if ($original!==null && $original===($installed['manifest']['candidate']??null) &&
                    ($op['phase']==='rolled_back' || empty($op['migration_started']))) {
                    try {
                        Package::verifyInstalled($this->storage->root,$installed['manifest']);
                        $verifiedInstalled=true;
                        $this->remember($op);
                        $record=$this->storage->retirement($current);
                        $retireCurrent=empty($record['transients_retired']);
                    } catch (\Throwable $e) { $warning??=self::cleanupReason($e); }
                }
            }
            foreach (scandir($this->storage->directory) as $name) {
                if (!preg_match('/\Aoperation-([0-9a-f]{32})\z/D',$name,$m)) continue;
                $id=$m[1];
                if ($id===$recovery || ($id===$current && !$retireCurrent)) continue;
                try {
                    $record=$this->storage->retirement($id);
                    if ($record!==null) {
                        if ($id!==$current && empty($record['retired']) &&
                            empty($record['preservation_only']) && !$verifiedInstalled) {
                            Package::verifyInstalled($this->storage->root,$installed['manifest']);
                            $verifiedInstalled=true;
                        }
                        $this->retireRecorded($id,$record,$id===$current);
                    } elseif ($id!==$current) $this->storage->removeEmptyOperation($id);
                } catch (\Throwable $e) { $warning??=self::cleanupReason($e); }
            }
        } catch (\Throwable $e) { $warning??=self::cleanupReason($e); }
        if ($op===null) return;
        // Leave the terminal phase and its verified result unchanged.
        try {
            if ($warning!==null) $op['cleanup_warning']=$warning;
            elseif (!empty($op['deferred_diagnostics']))
                $op['cleanup_warning']='retirement_record_failed:'.array_key_first($op['deferred_diagnostics']);
            elseif (
                (str_starts_with($op['cleanup_warning']??'','artifact_') ||
                 str_starts_with($op['cleanup_warning']??'','retirement_record_failed:')))
                unset($op['cleanup_warning']);
            if ($op!==$originalOp) $this->storage->write('operation.json',$op);
        } catch (\Throwable) {}
    }

    private static function cleanupReason(\Throwable $e): string
    {
        $message=$e->getMessage();
        return $e instanceof \RuntimeException &&
            preg_match('/\A[a-z][a-z0-9_]*(?::[A-Za-z0-9_.\/-]+){0,3}\z/D',$message)
            ?$message:'artifact_cleanup_incomplete';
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
