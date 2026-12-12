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
            if (!$legacy) $this->storage->enableGate();
            $this->storage->write('installed.json',$installed);
            return ['tag'=>$tag,'legacy'=>$legacy,'commit'=>$installed['manifest']['candidate']];
        } finally { fclose($lock); }
    }

    public function status(): array
    {
        $installed = $this->storage->read('installed.json');
        $operation = $this->storage->read('operation.json');
        $active = null;
        if ($operation!==null && in_array($operation['phase'],['queued','download','stage'],true)) {
            $lease=$this->storage->lock('operation.lock',false);
            $active=$lease===false;
            if (is_resource($lease)) fclose($lease);
        }
        return ['installed'=>$installed['tag']??null,'commit'=>$installed['manifest']['candidate']??null,
            'legacy'=>$installed['legacy']??null,'operation'=>$operation===null?null:[
                'id'=>$operation['id'],'phase'=>$operation['phase'],'target'=>$operation['target']??null,
                'updated_at'=>$operation['updated_at'],'error'=>$operation['error']??null,
                'operation_lease_held'=>$active,
            ]];
    }

    public function check(): array
    {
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
    public function start(): array
    {
        $lock=$this->storage->lock('operation.lock',false);
        if ($lock===false) return $this->status();
        try {
            $installed=$this->storage->read('installed.json');
            if ($installed===null) throw new \RuntimeException('instance_adoption_required');
            if ($installed['legacy']??true) throw new \RuntimeException('manual_initial_transition_required');
            $old=$this->storage->read('operation.json');
            if ($old!==null && !in_array($old['phase'],['failed_before_activation','complete'],true)) {
                return $this->status();
            }
            $this->storage->qualifyPrivacy($this->instance->url);
            $next=Releases::catalog($installed['tag'])['next'];
            if ($next===null) return $this->status();
            $id=bin2hex(random_bytes(16));
            $this->storage->operation($id,true);
            $operation=['id'=>$id,'phase'=>'queued','target'=>$next['tag_name'],
                'release_id'=>$next['id'],'assets'=>Releases::assets($next),
                'from_tag'=>$installed['tag'],'from_commit'=>$installed['manifest']['candidate'],
                'updated_at'=>gmdate('c')];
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
                $operation=$this->phase($operation,'stage');
                $stage=self::directory($dir,'stage');
                Package::stage($dir.'/download/runtime.zip',$package['manifest'],$stage);
                RuntimeFiles::prepare($this->instance->root,$installed['manifest'],$package['manifest']);
                $backup=self::directory($dir,'backup');
                $operation['backup_modes']=RuntimeFiles::backup($this->instance->root,$installed['manifest'],$backup);
                $operation['before']=$installed;
                $operation['after']=$package;
                $this->phase($operation,'prepared');
            } catch (\Throwable $e) {
                $this->phase($operation,'failed_before_activation',self::safeError($e));
            }
            return $this->status();
        } finally { fclose($lock); }
    }

    /** Only discard a preparation attempt proven to have no activation effects. */
    public function recoverPreparation(): array
    {
        $lock=$this->storage->lock('operation.lock',false);
        if ($lock===false) return $this->status();
        try {
            $op=$this->storage->read('operation.json');
            if ($op===null) return $this->status();
            if (Gate::pending($this->instance->root) ||
                !in_array($op['phase'],['queued','download','stage'],true)) {
                throw new \RuntimeException('activation_recovery_required');
            }
            // Preserve the original evidence; a new attempt gets its own ID.
            $this->phase($op,'failed_before_activation','interrupted_preparation');
            return $this->status();
        } finally { fclose($lock); }
    }
}
