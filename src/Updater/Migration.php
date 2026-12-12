<?php
declare(strict_types=1);

namespace AchBot\Updater;
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}

/**
 * Adjacent release-owned migration. Inspect must prove both structure and
 * affected persisted data, not merely a version marker. No general SQL
 * interpreter, historical chain, or automatic stale database restoration.
 */
final class Migration
{
    private array $contract;
    public function __construct(string $stage,array $manifest)
    {
        $file=Package::path($stage,'update/migration.php');
        $record=$manifest['files']['update/migration.php']??null;
        if (!$record || !is_file($file) ||
            !hash_equals($record['sha256'],(string)hash_file('sha256',$file)))
            throw new \RuntimeException('migration_payload_unverified');
        $contract=(static function(string $source){return require $source;})($file);
        if (!is_array($contract) || !is_callable($contract['inspect']??null) ||
            !is_callable($contract['apply']??null))
            throw new \RuntimeException('migration_contract_invalid');
        $this->contract=$contract;
    }

    public function inspect(\mysqli $db): string
    {
        try { $state=($this->contract['inspect'])($db); }
        catch (\Throwable) { throw new \RuntimeException('migration_inspection_failed'); }
        if (!in_array($state,['before','after','partial','incompatible'],true))
            throw new \RuntimeException('migration_state_invalid');
        return $state;
    }

    public function apply(\mysqli $db): void
    {
        if ($this->inspect($db)!=='before') throw new \RuntimeException('migration_before_state_unproven');
        try { ($this->contract['apply'])($db); }
        catch (\Throwable) { throw new \RuntimeException('migration_apply_failed'); }
        if ($this->inspect($db)!=='after') throw new \RuntimeException('migration_after_state_unproven');
    }

    /** Explicit release-owned current-data compatibility proof, where necessary. */
    public function rollbackCompatible(\mysqli $db): bool
    {
        try {
            return $this->inspect($db)==='after' &&
                is_callable($this->contract['rollbackCompatible']??null) &&
                ($this->contract['rollbackCompatible'])($db)===true;
        } catch (\Throwable) { return false; }
    }
}
