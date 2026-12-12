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
        return ['installed'=>$installed['tag']??null,'commit'=>$installed['manifest']['candidate']??null,
            'legacy'=>$installed['legacy']??null,'operation'=>$operation===null?null:[
                'id'=>$operation['id'],'phase'=>$operation['phase'],'target'=>$operation['target']??null,
                'updated_at'=>$operation['updated_at'],'error'=>$operation['error']??null,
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

    /**
     * Download and stage the exact adjacent release. A durable operation is
     * created before network work. Repeated calls observe the existing stage.
     * Do not enable maintenance while preparing files.
     */
    public function prepare(): array
    {
        $lock = $this->storage->lock('operation.lock',false);
        if ($lock === false) return $this->status();
        try {
            $installed = $this->storage->read('installed.json');
            if ($installed === null) throw new \RuntimeException('instance_adoption_required');
            if ($installed['legacy'] ?? true) throw new \RuntimeException('manual_initial_transition_required');
            $old = $this->storage->read('operation.json');
            if ($old !== null && !in_array($old['phase'],['failed_before_activation','complete'],true)) {
                return $this->status();
            }
            $this->storage->qualifyPrivacy($this->instance->url);
            $next = Releases::catalog($installed['tag'])['next'];
            if ($next === null) return $this->status();
            $id = bin2hex(random_bytes(16));
            $dir = $this->storage->operation($id,true);
            $operation = ['id'=>$id,'phase'=>'download','target'=>$next['tag_name'],
                'release_id'=>$next['id'],'updated_at'=>gmdate('c')];
            $this->storage->write('operation.json',$operation);
            try {
                $package = Releases::download($next,self::directory($dir,'download'));
                Package::transition($package['manifest'],$installed['tag']);
                $operation['phase']='stage';
                $operation['updated_at']=gmdate('c');
                $this->storage->write('operation.json',$operation);
                $stage = self::directory($dir,'stage');
                Package::stage($dir.'/download/runtime.zip',$package['manifest'],$stage);
                RuntimeFiles::prepare($this->instance->root,$installed['manifest'],$package['manifest']);
                $backup = self::directory($dir,'backup');
                $operation['backup_modes']=RuntimeFiles::backup($this->instance->root,$installed['manifest'],$backup);
                // Keep authenticated manifests for recovery. No DB or serving
                // files have been changed by this preparation step.
                $operation['before']=$installed;
                $operation['after']=$package;
                $operation['phase']='prepared';
                $operation['updated_at']=gmdate('c');
                $this->storage->write('operation.json',$operation);
            } catch (\Throwable $e) {
                $message = $e instanceof \RuntimeException &&
                    preg_match('/\A[a-z][a-z0-9_]*(?::[A-Za-z0-9_.\/-]+){0,3}\z/D',$e->getMessage())
                    ? $e->getMessage() : 'preparation_failed';
                $operation['phase']='failed_before_activation';
                $operation['error']=$message;
                $operation['updated_at']=gmdate('c');
                $this->storage->write('operation.json',$operation);
            }
            return $this->status();
        } finally { fclose($lock); }
    }
}
