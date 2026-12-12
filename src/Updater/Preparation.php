<?php
declare(strict_types=1);

namespace AchBot\Updater;

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__.'/Instance.php';
require_once __DIR__.'/Storage.php';
require_once __DIR__.'/Releases.php';
require_once __DIR__.'/RuntimeFiles.php';
require_once __DIR__.'/Worker.php';
require_once __DIR__.'/Activation.php';
require_once __DIR__.'/CronQualification.php';

/**
 * The single source-owned preparation path used before an activation worker.
 * Preparation is reversible and never changes a serving runtime or database.
 */
final class Preparation
{
    public function __construct(public readonly Instance $instance, public readonly Storage $storage) {}

    private static function directory(string $parent, string $name): string
    {
        $path = $parent.'/'.$name;
        if (!mkdir($path,0700)) throw new \RuntimeException('operation_directory_create_failed');
        return $path;
    }

    /**
     * Trusted local adoption, after host privacy and exact source verification.
     * Older releases have no updater gate: do not mark them automatically
     * adopted or assume their existing writer requests are drained.
     */
    public function adopt(string $tag): array
    {
        if (!Package::version($tag)) throw new \RuntimeException('installed_version_invalid');
        $this->storage->qualifyPrivacy($this->instance->url);
        $lock = $this->storage->lock('operation.lock');
        try {
            $previous = $this->storage->read('installed.json');
            if ($previous !== null && !($previous['legacy'] ?? false)) {
                throw new \RuntimeException('instance_already_adopted');
            }
            if ($previous !== null && ($previous['tag'] ?? null) !== $tag &&
                (Releases::catalog($previous['tag'])['next']['tag_name'] ?? null) !== $tag) {
                throw new \RuntimeException('manual_initial_transition_not_adjacent');
            }
            $release = Releases::catalog($tag)['installed'];
            if ($release === null) throw new \RuntimeException('installed_release_unavailable');
            $id = bin2hex(random_bytes(16));
            $dir = $this->storage->operation($id,true);
            $pinned = Releases::download($release,self::directory($dir,'adoption'),false);
            Package::verifyInstalled($this->instance->root,$pinned['manifest']);
            $legacy = !isset($pinned['manifest']['update']) ||
                !isset($pinned['manifest']['files']['src/Updater/Gate.php']);
            if ($previous !== null && $previous['tag'] !== $tag) {
                Package::transition($pinned['manifest'],$previous['tag']);
                if ($legacy) throw new \RuntimeException('manual_initial_transition_required');
            }
            $installed = ['tag'=>$pinned['tag'],'release_id'=>$pinned['release_id'],
                'manifest'=>$pinned['manifest'],'adopted_at'=>gmdate('c'),'legacy'=>$legacy];
            if (!$legacy) {
                $db=Database::read($this->instance->root)->connect();
                try { $installed['actual_schema']=Database::schema($db); }
                finally { $db->close(); }
                $this->storage->enableGate();
                CronQualification::requireProof($this->storage);
                Serving::verify($this->instance,$this->storage,$pinned['manifest'],array_keys($pinned['manifest']['files']));
            }
            $this->storage->write('installed.json',$installed);
            $result=['tag'=>$tag,'legacy'=>$legacy,'commit'=>$installed['manifest']['candidate']];
            // Successful adoption has no recovery payload; the exact
            // manifest/identity is now owned by installed.json.
            try { (new ArtifactLifecycle($this->storage))->retireAdoption($id,$pinned['assets']); }
            catch (\Throwable) { $result['cleanup_warning']='adoption_artifact_cleanup_failed'; }
            return $result;
        } finally { fclose($lock); }
    }

    public function status(): array
    {
        $installed = $this->storage->read('installed.json');
        $operation = $this->storage->read('operation.json');
        $active = null;
        $pending=Gate::pending($this->instance->root);
        $terminal=['failed_before_activation','complete','rolled_back'];
        if ($operation!==null && ($pending || !in_array($operation['phase'],$terminal,true))) {
            $lease=$this->storage->lock('operation.lock',false);
            $active=$lease===false;
            if (is_resource($lease)) fclose($lease);
        }
        $recovery=$pending?$operation:$this->storage->read('recovery.json');
        $canRollback=$active!==true && $recovery!==null &&
            (($recovery['after']['manifest']['update']['rollback_compatible']??false)===true ||
                ($pending && (!($recovery['migration_started']??false) || ($recovery['predecessor_recovery_available']??false)))) &&
            ($pending || ($recovery['after']['manifest']['candidate']??null)===($installed['manifest']['candidate']??null));
        return ['can_update'=>!$pending && $installed!==null && !($installed['legacy']??true) &&
                    ($operation===null || in_array($operation['phase'],$terminal,true)),
                'can_recover'=>$active!==true && $operation!==null && ($pending || !in_array($operation['phase'],$terminal,true)),
                'can_rollback'=>$canRollback,'activation_pending'=>$pending,
                'rollback_requires_data_check'=>$canRollback && ($recovery['after']['manifest']['update']['migration']??null)!==null,
                'installed'=>$installed['tag']??null,'commit'=>$installed['manifest']['candidate']??null,
            'legacy'=>$installed['legacy']??null,'operation'=>$operation===null?null:[
                'id'=>$operation['id'],'phase'=>$operation['phase'],'target'=>$operation['target']??null,
                'updated_at'=>$operation['updated_at'],'error'=>$operation['error']??null,
                'cleanup_warning'=>$operation['cleanup_warning']??null,
                'direction'=>$operation['direction']??'forward',
                'destination'=>($operation['direction']??null)==='rollback'
                    ?($operation['before']['tag']??null):($operation['target']??null),
                'operation_lease_held'=>$active,
            ]];
    }

    public function check(): array
    {
        (new ArtifactLifecycle($this->storage))->reconcile();
        $installed = $this->storage->read('installed.json');
        $catalog = Releases::catalog($installed['tag']??null);
        $result=['installed'=>$installed['tag']??null,'legacy'=>$installed['legacy']??null,
            'latest'=>$catalog['latest']['tag_name']??null,
            'next'=>$catalog['next']['tag_name']??null,
            'notes'=>is_string($catalog['next']['body']??null)?$catalog['next']['body']:null,
            'next_release_id'=>$catalog['next']['id']??null,'checked_at'=>gmdate('c')];
        $this->storage->write('check.json',$result);
        return $result;
    }

    private static function safeError(\Throwable $error): string
    {
        $message=$error->getMessage();
        return $error instanceof \RuntimeException &&
            preg_match('/\A[a-z][a-z0-9_]*(?::[A-Za-z0-9_.\/-]+){0,3}\z/D',$message)
            ? $message : 'preparation_failed';
    }

    private function phase(array $operation, string $phase, ?string $error = null): array
    {
        $operation['phase']=$phase;
        $operation['updated_at']=gmdate('c');
        $operation['error']=$error;
        $this->storage->write('operation.json',$operation);
        return $operation;
    }

    /**
     * Persist the exact operation before launching the detached worker.
     * Repeated starts observe the existing operation rather than spawning
     * parallel installers. No maintenance during catalog/download/backup.
     */
    public function start(?int $expectedReleaseId=null): array
    {
        $lock=$this->storage->lock('operation.lock',false);
        if ($lock===false) return $this->status();
        try {
            $installed=$this->storage->read('installed.json');
            if ($installed===null) throw new \RuntimeException('instance_adoption_required');
            if ($installed['legacy']??true) throw new \RuntimeException('manual_initial_transition_required');
            (new ArtifactLifecycle($this->storage))->reconcileLocked();
            $old=$this->storage->read('operation.json');
            if (Gate::pending($this->instance->root) || ($old!==null && !in_array($old['phase'],['failed_before_activation','complete','rolled_back'],true))) {
                return $this->status();
            }
            $this->storage->qualifyPrivacy($this->instance->url);
            CronQualification::requireProof($this->storage);
            $next=Releases::catalog($installed['tag'])['next'];
            if ($next===null) return $this->status();
            if ($expectedReleaseId!==null && $next['id']!==$expectedReleaseId)
                throw new \RuntimeException('release_selection_changed_check_again');
            $id=bin2hex(random_bytes(16));
            $this->storage->operation($id,true);
            $operation=['id'=>$id,'phase'=>'queued','target'=>$next['tag_name'],
                'release_id'=>$next['id'],'assets'=>Releases::assets($next),
                'from_tag'=>$installed['tag'],'from_commit'=>$installed['manifest']['candidate'],
                'updated_at'=>gmdate('c')];
            $operation=(new ArtifactLifecycle($this->storage))->preserveBeforeReplacement($old,$operation);
            $this->storage->write('operation.json',$operation);
            try { Worker::launch($this->storage,$id); }
            catch (\Throwable $e) { $this->phase($operation,'failed_before_activation',self::safeError($e)); }
            return $this->status();
        } finally { fclose($lock); }
    }

    /** Exact worker identity; a repeated or stale launch performs no work. */
    public function prepareWorker(string $id): array
    {
        $lock=$this->storage->lock('operation.lock');
        try {
            $operation=$this->storage->read('operation.json');
            if ($operation===null || $operation['id']!==$id || $operation['phase']!=='queued') return $this->status();
            $dir=$this->storage->operation($id);
            try {
                $installed=$this->storage->read('installed.json');
                if (($installed['tag']??null)!==$operation['from_tag'] ||
                    ($installed['manifest']['candidate']??null)!==$operation['from_commit']) {
                    throw new \RuntimeException('installed_identity_changed');
                }
                $operation=$this->phase($operation,'download');
                $package=Releases::downloadPinned($operation['release_id'],$operation['target'],
                    $operation['assets'],self::directory($dir,'download'));
                Package::transition($package['manifest'],$installed['tag']);
                Package::stableBoundary($installed['manifest'],$package['manifest']);
                // Durable manifests identify even an interrupted partial
                // stage/backup without keeping redundant download files.
                $operation['before']=$installed;
                $operation['after']=$package;
                $operation=$this->phase($operation,'stage');
                $stage=self::directory($dir,'stage');
                Package::stage($dir.'/download/runtime.zip',$package['manifest'],$stage);
                RuntimeFiles::prepare($this->instance->root,$installed['manifest'],$package['manifest']);
                $backup=self::directory($dir,'backup');
                $operation['backup_modes']=RuntimeFiles::backup($this->instance->root,$installed['manifest'],$backup);
                $operation=$this->phase($operation,'prepared');
                // Continue in the detached CLI process while still holding
                // the single operation lease.
                (new Activation($this->instance,$this->storage))->run($operation);
            } catch (\Throwable $e) {
                $this->phase($operation,Gate::pending($this->instance->root)?'recovery_required':'failed_before_activation',self::safeError($e));
            }
            (new ArtifactLifecycle($this->storage))->reconcileLocked();
            return $this->status();
        } finally { fclose($lock); }
    }

    /** Resume the exact durable operation or request a compatible rollback. */
    public function requestRecovery(bool $rollback=false): array
    {
        $lock=$this->storage->lock('operation.lock',false);
        if ($lock===false) return $this->status();
        try {
            $pending=Gate::pending($this->instance->root);
            $op=$this->storage->read('operation.json');
            // Direct CLI rollback may follow an abandoned preparation
            // without the normal panel-load reconciliation.
            if ($rollback && !$pending && in_array($op['phase']??null,['download','stage'],true)) {
                (new ArtifactLifecycle($this->storage))->reconcileLocked();
                $op=$this->storage->read('operation.json');
            }
            $displaced=$op;
            if ($rollback && !$pending) {
                $op=$this->storage->read('recovery.json');
                $installed=$this->storage->read('installed.json');
                if ($op===null || ($op['after']['manifest']['candidate']??null)!==($installed['manifest']['candidate']??null))
                    throw new \RuntimeException('rollback_unavailable');
            }
            if ($op===null) return $this->status();
            if (!$pending && !$rollback && in_array($op['phase'],['queued','download','stage'],true)) {
                // Interrupted preparation has not changed runtime or DB.
                $this->phase($op,'failed_before_activation','interrupted_preparation');
                (new ArtifactLifecycle($this->storage))->reconcileLocked();
                return $this->status();
            }
            if (!$pending && !$rollback && !in_array($op['phase'],['prepared','fencing','recover_queued','rollback_queued'],true))
                return $this->status();
            if ($rollback && !$pending && ($op['after']['manifest']['update']['rollback_compatible']??false)!==true)
                throw new \RuntimeException('rollback_incompatible');
            if (!isset($op['before'],$op['after']))
                throw new \RuntimeException('activation_recovery_state_missing');
            if ($rollback && !$pending) {
                $lifecycle=new ArtifactLifecycle($this->storage);
                $op=$lifecycle->prepareRollback($op,$installed);
                // A rollback may install the previous, pre-cleanup engine.
                // Keep an exact retirement receipt for later reconciliation.
                $op=$lifecycle->preserveBeforeReplacement($displaced,$op);
                if (($displaced['id']??null)!==$op['id'])
                    $op=$lifecycle->preserveBeforeReplacement($op,$op,true);
            }
            $direction=$rollback?'rollback':($op['direction']??'forward');
            $op['direction']=$direction;
            $phase=$direction==='rollback'?'rollback_queued':'recover_queued';
            $op=$this->phase($op,$phase);
            try {
                Worker::launch($this->storage,$op['id'],$direction==='rollback'?'rollback-worker':'recover-worker',true);
            } catch (\Throwable $e) {
                $this->phase($op,$pending?'recovery_required':'failed_before_activation',self::safeError($e));
            }
            return $this->status();
        } finally { fclose($lock); }
    }

    public function recoveryWorker(string $id,bool $rollback): array
    {
        $lock=$this->storage->lock('operation.lock');
        try {
            $op=$this->storage->read('operation.json');
            if ($op===null || $op['id']!==$id || $op['phase']!==($rollback?'rollback_queued':'recover_queued'))
                return $this->status();
            (new Activation($this->instance,$this->storage))->run($op,$rollback);
            (new ArtifactLifecycle($this->storage))->reconcileLocked();
            return $this->status();
        } finally { fclose($lock); }
    }
}
