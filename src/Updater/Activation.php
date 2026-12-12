<?php
declare(strict_types=1);

namespace AchBot\Updater;
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__.'/Database.php';
require_once __DIR__.'/Migration.php';
require_once __DIR__.'/Serving.php';

/**
 * One activation state machine, called under the existing operation lease.
 * Persist intent before touching serving files or a release-owned migration.
 * A failed activation retains the durable fence and the verified old runtime.
 */
final class Activation
{
    public function __construct(private readonly Instance $instance,private readonly Storage $storage) {}

    private function phase(array &$op,string $phase,?string $error=null): void
    {
        $op['phase']=$phase;
        $op['updated_at']=gmdate('c');
        $op['error']=$error;
        $this->storage->write('operation.json',$op);
    }

    private static function reason(\Throwable $e): string
    {
        $message=$e->getMessage();
        return $e instanceof \RuntimeException &&
            preg_match('/\A[a-z][a-z0-9_]*(?::[A-Za-z0-9_.\/-]+){0,3}\z/D',$message)
            ?$message:'activation_failed';
    }

    private static function compatibleSurface(array $manifest): void
    {
        // Required entrypoints for the declared adjacent updater protocol.
        foreach (['update/index.php','update/cli.php','update/probe.php','src/Updater/Gate.php','src/Updater/Panel.php','update/identity.php'] as $path)
            if (!isset($manifest['files'][$path])) throw new \RuntimeException('updater_protocol_entrypoint_missing');
    }

    /** Validate the exact prepared identities and known-good recovery files. */
    private function identities(array $op): array
    {
        $directory=$this->storage->operation($op['id']);
        $before=$op['before']['manifest'];$after=$op['after']['manifest'];
        $transition=Package::transition($after,$op['before']['tag']);
        if (($before['update']['target_schema_sha256']??null)!==$transition['predecessor_schema_sha256'])
            throw new \RuntimeException('transition_schema_identity_mismatch');
        self::compatibleSurface($before);self::compatibleSurface($after);
        Package::stableBoundary($before,$after);
        Package::verifyInstalled($directory.'/backup',$before);
        Package::verifyInstalled($directory.'/stage',$after);
        return [$directory,$before,$after,$transition];
    }

    /** Evidence is adjacent, exact-target and carried only by the installed
     * predecessor after a proven compatible runtime-only rollback. */
    private static function migrationIdentity(array $op): array
    {
        return ['predecessor'=>$op['before']['manifest']['candidate'],
            'target'=>$op['after']['manifest']['candidate'],
            'release_id'=>$op['after']['release_id'],
            'migration_sha256'=>$op['after']['manifest']['files']['update/migration.php']['sha256']];
    }

    private static function retainedMigration(array $op): bool
    {
        return ($op['before']['retained_migration']??null)===self::migrationIdentity($op);
    }

    private static function verifiedBackup(array $op,string $dir): bool
    {
        $backup=$op['database_backup']??null;
        $name=$backup['directory']??null;
        if (!is_string($name) || preg_match('/\Adatabase-[0-9a-f]{24}\z/D',$name)!==1 ||
            !is_string($backup['sha256']??null)) return false;
        $dump=$dir.'/'.$name.'/database.sql';
        return is_file($dump) && hash_equals($backup['sha256'],(string)hash_file('sha256',$dump));
    }

    private static function appliedEvidence(array $op,string $dir,Migration $migration,\mysqli $db): bool
    {
        return (($op['migration_started']??false)===true && self::verifiedBackup($op,$dir)) ||
            (self::retainedMigration($op) && $migration->rollbackCompatible($db));
    }

    /** Check before and again after draining; only the latter authorizes effects. */
    private static function checkRollback(array $op,?Migration $migration,\mysqli $db,string $schema,
        bool $pending,array $transition,string $root,string $dir): void
    {
        if ($migration===null) {
            if ($schema!==($op['schema_before']??null)) throw new \RuntimeException('rollback_schema_changed');
            if (!$pending && !$transition['rollback_compatible']) throw new \RuntimeException('rollback_incompatible');
            return;
        }
        $state=$migration->inspect($db);
        if ($state==='before' && $schema===($op['schema_before']??null)) {
            if ($pending) {
                // Abandon a failed update only when incompatible effects have
                // not happened and the exact predecessor is still installed.
                if (!$transition['rollback_compatible']) Package::verifyInstalled($root,$op['before']['manifest']);
                return;
            }
        }
        if (!$transition['rollback_compatible']) throw new \RuntimeException('rollback_incompatible');
        if ($state!=='after' || !$migration->rollbackCompatible($db) || !self::appliedEvidence($op,$dir,$migration,$db))
            throw new \RuntimeException('rollback_data_compatibility_unproven');
    }

    /**
     * On first entry, verify the old serving runtime before maintenance.
     * Recovery is allowed only for the same pinned operation and identities.
     */
    public function run(array $op,bool $rollback=false): void
    {
        $root=$this->instance->root;
        $gate=null;$db=null;$fenced=Gate::pending($root);
        $requested=$rollback?'rollback':'forward';
        try {
            CronQualification::requireProof($this->storage);
            [$dir,$before,$after,$transition]=$this->identities($op);
            $pending=$this->storage->read('activation.pending');
            if ($pending!==null && ($pending['id']??null)!==$op['id'])
                throw new \RuntimeException('activation_identity_changed');
            $fenced=$pending!==null;
            $database=Database::read($root);
            $db=$database->connect();
            $schema=Database::schema($db);
            $migration=$transition['migration']===null?null:new Migration($dir.'/stage',$after);

            if ($rollback) {
                self::checkRollback($op,$migration,$db,$schema,$fenced,$transition,$root,$dir);
            } elseif (!$fenced && $migration!==null) {
                $state=$migration->inspect($db);
                if ($state!=='before' && ($state!=='after' || !self::appliedEvidence($op,$dir,$migration,$db)))
                    throw new \RuntimeException('migration_state_requires_recovery');
            }
            if (!$fenced) {
                $source=$rollback?$after:$before;
                $destination=$rollback?$before:$after;
                RuntimeFiles::prepare($root,$source,$destination,false);
                $installed=$this->storage->read('installed.json');
                if (($installed['manifest']['candidate']??null)!==$source['candidate'])
                    throw new \RuntimeException('activation_installed_identity_changed');
                if (!$rollback) {
                    $op['schema_before']=$schema;
                }
                // Before closing ingress, prove that the real serving handler
                // and local DB are reachable. No database changes here.
                Serving::verify($this->instance,$this->storage,$source,[]);
                $op['direction']=$requested;
                $op['old_cache_invalidated']=false;
                $this->phase($op,'fencing');
                $this->storage->write('activation.pending',['id'=>$op['id']]);
                $fenced=true;
            } else {
                // A previously interrupted operation may be recovered in its
                // original direction, or returned to the proven compatible old one.
                $op['direction']=$requested;
                $this->phase($op,'fencing');
            }
            $gate=Gate::exclusive($root);
            if (!($op['old_cache_invalidated']??false)) {
                // Invalidate retired paths while they still exist. Once any
                // file has been replaced, recovery relies on this receipt
                // and repeats the final actual-handler invalidation.
                // Before the first rename the live tree is one of the two
                // exact identities, even if recovery changes direction.
                $source=$before;
                try { Package::verifyInstalled($root,$before); }
                catch (\Throwable) { $source=$after; }
                Serving::verify($this->instance,$this->storage,$source,RuntimeFiles::changed($before,$after));
                $op['old_cache_invalidated']=true;
                $this->phase($op,'fenced');
            }
            $schema=Database::schema($db);
            if ($migration===null) {
                if ($schema!==($op['schema_before']??null))
                    throw new \RuntimeException('activation_schema_changed');
            } elseif (!$rollback) {
                $state=$migration->inspect($db);
                if ($state==='before') {
                    if ($schema!==($op['schema_before']??null))
                        throw new \RuntimeException('migration_before_schema_changed');
                    if (!isset($op['database_backup'])) {
                        $attempt='database-'.bin2hex(random_bytes(12));
                        if (!mkdir($dir.'/'.$attempt,0700)) throw new \RuntimeException('database_backup_directory_failed');
                        $this->phase($op,'backup_database');
                        $op['database_backup']=$database->snapshot($db,$dir.'/'.$attempt,$dir.'/backup');
                        $op['database_backup']['directory']=$attempt;
                        $this->phase($op,'migration_ready');
                    }
                    if (!self::verifiedBackup($op,$dir))
                        throw new \RuntimeException('migration_backup_unverified');
                    $op['migration_started']=true;
                    $this->phase($op,'migrating');
                    $migration->apply($db);
                } elseif ($state!=='after' || !self::appliedEvidence($op,$dir,$migration,$db)) {
                    // A partial or unknown DDL/DML effect is not retried blindly.
                    throw new \RuntimeException('migration_state_requires_recovery');
                }
                if ($migration->inspect($db)!=='after')
                    throw new \RuntimeException('migration_after_state_unproven');
            } else {
                self::checkRollback($op,$migration,$db,$schema,$fenced,$transition,$root,$dir);
            }

            $schemaAfter=Database::schema($db);
            $this->phase($op,'activating');
            $target=$rollback?$before:$after;
            $source=$rollback?$after:$before;
            RuntimeFiles::replace($root,$source,$target,$dir.($rollback?'/backup':'/stage'),
                $rollback?($op['backup_modes']??[]):[]);
            $this->phase($op,'postflight');
            $receipt=Serving::verify($this->instance,$this->storage,$target,RuntimeFiles::changed($before,$after));
            if (Database::schema($db)!==$schemaAfter)
                throw new \RuntimeException('postflight_schema_changed');
            $op['serving']=$receipt;
            $op['schema_after']=$schemaAfter;
            $new=$rollback?$op['before']:[
                'tag'=>$op['after']['tag'],'release_id'=>$op['after']['release_id'],
                'manifest'=>$after,'legacy'=>false,'adopted_at'=>gmdate('c')];
            $new['actual_schema']=$schemaAfter;
            if ($rollback && $migration!==null && $migration->inspect($db)==='after') {
                if (!$migration->rollbackCompatible($db) || !self::appliedEvidence($op,$dir,$migration,$db))
                    throw new \RuntimeException('rollback_migration_evidence_unproven');
                $new['retained_migration']=self::migrationIdentity($op);
            }
            $previousRecovery=$this->storage->read('recovery.json');
            $this->storage->write('installed.json',$new);
            $this->phase($op,$rollback?'rolled_back':'complete');
            if (!$rollback) $this->storage->write('recovery.json',$op);
            elseif (($previousRecovery['id']??null)===$op['id']) $this->storage->remove('recovery.json');
            $this->storage->remove('check.json');
            // Release only after durable completion and actual web readiness.
            $this->storage->remove('activation.pending');
            $fenced=false;
            if (!$rollback && is_string($previousRecovery['id']??null) && $previousRecovery['id']!==$op['id']) {
                try { $this->storage->retireOperation($previousRecovery['id']); }
                catch (\Throwable) {
                    // Successful activation must not be misreported as
                    // failed merely because older recovery cleanup failed.
                    $op['cleanup_warning']='previous_recovery_cleanup_failed';
                    $this->phase($op,'complete');
                }
            }
        } catch (\Throwable $e) {
            $pending=Gate::pending($root);
            $op['predecessor_recovery_available']=false;
            if ($pending && is_resource($gate) && $db instanceof \mysqli && isset($transition,$dir)) {
                try {
                    self::checkRollback($op,$migration,$db,Database::schema($db),true,$transition,$root,$dir);
                    $op['predecessor_recovery_available']=true;
                } catch (\Throwable) {}
            }
            $this->phase($op,$pending?'recovery_required':'failed_before_activation',self::reason($e));
        } finally {
            if ($db instanceof \mysqli) $db->close();
            if (is_resource($gate)) fclose($gate);
        }
    }
}
