<?php
declare(strict_types=1);

namespace AchBot\Updater;

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__.'/Package.php';

/**
 * Managed runtime-only replacement and interrupted-write reconciliation.
 * No arbitrary file removal and never touch baseInfo.php or database contents.
 * Caller owns the durable operation, writer drain and actual serving proof.
 */
final class RuntimeFiles
{
    public static function matches(string $file, array $record): bool
    {
        clearstatcache(true, $file);
        return is_file($file) && filesize($file) === $record['size'] &&
            hash_equals($record['sha256'], (string)hash_file('sha256', $file));
    }

    private static function existing(string $root, string $name): ?string
    {
        // A missing parent is expected for a newly introduced source member.
        $parts = explode('/', $name);
        $path = $root;
        foreach (array_slice($parts,0,-1) as $part) {
            $path .= '/'.$part;
            clearstatcache(true,$path);
            $st = @lstat($path);
            if ($st === false) return null;
            if (($st['mode'] & 0170000) !== 0040000) throw new \RuntimeException('unsafe_runtime_parent');
        }
        $path = Package::path($root,$name);
        return file_exists($path) ? $path : null;
    }

    public static function changed(array $before, array $after): array
    {
        $names = [];
        foreach ($before['files'] + $after['files'] as $name => $record) {
            if (($before['files'][$name]['sha256'] ?? null) !== ($after['files'][$name]['sha256'] ?? null)) {
                $names[] = $name;
            }
        }
        return $names;
    }

    /** Preflight before any activation. Refuse unknown local files at new paths. */
    public static function prepare(string $root, array $before, array $after, bool $backupRequired = true): void
    {
        Package::verifyInstalled($root,$before);
        $need = 0;
        foreach ($backupRequired?$before['files']:[] as $record) {
            if ($record['size'] > PHP_INT_MAX-$need) throw new \RuntimeException('backup_size_overflow');
            $need += $record['size'];
        }
        // Runtime replacement creates one temporary new file before replacing
        // its previous inode. Include accumulated growth/additions before any
        // obsolete member is retired, not only the largest individual file.
        $growth = 0;
        $peak = 0;
        foreach (self::changed($before,$after) as $name) {
            $existing = self::existing($root,$name);
            if ($existing !== null && !isset($before['files'][$name])) {
                throw new \RuntimeException('unmanaged_member_collision:'.$name);
            }
            $parent = dirname($root.'/'.$name);
            while (!is_dir($parent)) $parent = dirname($parent);
            if (!is_writable($parent)) throw new \RuntimeException('runtime_directory_unwritable:'.$name);
            if (!isset($after['files'][$name])) continue;
            $size = $after['files'][$name]['size'];
            if ($growth > PHP_INT_MAX-$size) throw new \RuntimeException('runtime_capacity_overflow');
            $peak = max($peak,$growth+$size);
            $growth += $size-($before['files'][$name]['size']??0);
        }
        $free = disk_free_space($root);
        if ($free === false || $free < $need || $free-$need < $peak) {
            throw new \RuntimeException('runtime_backup_capacity_unavailable');
        }
    }

    private static function syncParent(string $path): void
    {
        self::syncDirectory(dirname($path));
    }

    private static function syncDirectory(string $directory): void
    {
        if (!function_exists('fsync')) return;
        $fp=@fopen($directory,'r');
        if (!$fp) throw new \RuntimeException('runtime_directory_sync_failed');
        try {
            if (!fsync($fp)) throw new \RuntimeException('runtime_directory_sync_failed');
        } finally { fclose($fp); }
    }

    /** Copy and verify without following symlinks or exposing a partial file. */
    private static function copy(string $from, string $to, array $record, int $mode, bool $replace): void
    {
        $temp = dirname($to).'/.achbot-write-'.bin2hex(random_bytes(12));
        $input = @fopen($from,'rb');
        $old = umask(0077);
        try { $output = @fopen($temp,'xb'); } finally { umask($old); }
        if ($input === false || $output === false) {
            if (is_resource($input)) fclose($input);
            if (is_resource($output)) fclose($output);
            if (is_file($temp)) @unlink($temp);
            throw new \RuntimeException('runtime_copy_open_failed');
        }
        try {
            $count = stream_copy_to_stream($input,$output);
            if ($count !== $record['size'] || !fflush($output) ||
                (function_exists('fsync') && !fsync($output))) {
                throw new \RuntimeException('runtime_copy_write_failed');
            }
            fclose($output); $output=null;
            if (!self::matches($temp,$record) || !chmod($temp,$mode)) {
                throw new \RuntimeException('runtime_copy_verification_failed');
            }
            if (!$replace && (file_exists($to) || is_link($to))) {
                throw new \RuntimeException('runtime_new_member_exists');
            }
            if (!rename($temp,$to)) throw new \RuntimeException('runtime_copy_publish_failed');
            self::syncParent($to);
        } finally {
            fclose($input);
            if (is_resource($output)) fclose($output);
            if (is_file($temp)) @unlink($temp);
        }
    }

    public static function backup(string $root, array $manifest, string $backup): array
    {
        if (!is_dir($backup) || realpath($backup)!==$backup || count(scandir($backup))!==2) {
            throw new \RuntimeException('runtime_backup_directory_invalid');
        }
        Package::verifyInstalled($root,$manifest);
        $modes = [];
        foreach ($manifest['files'] as $name=>$record) {
            $source = Package::path($root,$name);
            $modes[$name] = fileperms($source) & 0777;
            self::copy($source,Package::path($backup,$name,true),$record,0600,false);
        }
        Package::verifyInstalled($backup,$manifest);
        return $modes;
    }

    /**
     * Complete an intentionally retired target stage from the verified live
     * target before rollback is admitted. Existing members must match; an
     * interrupted reconstruction can resume without overwriting unknown data.
     */
    public static function restoreStage(string $root,array $manifest,string $stage): void
    {
        Package::verifyInstalled($root,$manifest);
        if (!is_dir($stage) || realpath($stage)!==$stage)
            throw new \RuntimeException('stage_restore_directory_invalid');
        $directories=[$stage=>true];
        foreach ($manifest['files'] as $name=>$record) {
            $target=Package::path($stage,$name,true);
            for ($dir=dirname($target);$dir!==$stage;$dir=dirname($dir)) $directories[$dir]=true;
            if (is_file($target)) {
                if (!self::matches($target,$record))
                    throw new \RuntimeException('stage_restore_member_mismatch:'.$name);
                continue;
            }
            self::copy(Package::path($root,$name),$target,$record,0600,false);
        }
        Package::verifyInstalled($stage,$manifest);
        // Persist the reconstructed directory entries before the recovery
        // record can declare the stage fully available again.
        $paths=array_keys($directories);
        usort($paths,static fn(string $a,string $b):int=>strlen($b)<=>strlen($a));
        foreach ($paths as $dir) self::syncDirectory($dir);
        self::syncParent($stage);
    }

    /**
     * Reconcile only the two exact managed identities. If a third version or
     * unrelated change is observed, preserve it and retain recovery state.
     * Safe to re-enter after any interrupted per-file rename.
     */
    public static function replace(string $root, array $from, array $to, string $staged, array $restoreModes = []): void
    {
        Package::verifyInstalled($staged,$to);
        $changed = self::changed($from,$to);
        // Validate the complete observed mixed inventory before changing a file.
        foreach ($from['files'] + $to['files'] as $name=>$unused) {
            $current = self::existing($root,$name);
            $prior = $from['files'][$name] ?? null;
            $next = $to['files'][$name] ?? null;
            if ($current === null) {
                if ($prior !== null && $next !== null) throw new \RuntimeException('managed_member_missing:'.$name);
                continue;
            }
            if (!(($prior !== null && self::matches($current,$prior)) ||
                ($next !== null && self::matches($current,$next)))) {
                throw new \RuntimeException('managed_member_unknown:'.$name);
            }
        }
        foreach ($changed as $name) {
            $current = self::existing($root,$name);
            $next = $to['files'][$name] ?? null;
            if ($next === null) continue; // Retire only after all replacements.
            if ($current !== null && self::matches($current,$next)) continue;
            $target = Package::path($root,$name,true,0755);
            $mode = $restoreModes[$name] ?? ($current === null ? 0644 : (fileperms($current) & 0777));
            if (!is_int($mode) || $mode < 0 || $mode > 0777) throw new \RuntimeException('runtime_mode_invalid');
            self::copy(Package::path($staged,$name),$target,$next,$mode,$current!==null);
        }
        foreach ($changed as $name) {
            if (isset($to['files'][$name])) continue;
            $current = self::existing($root,$name);
            if ($current !== null) {
                if (!self::matches($current,$from['files'][$name]) || !unlink($current))
                    throw new \RuntimeException('managed_member_retire_failed:'.$name);
                self::syncParent($current);
            }
        }
        Package::verifyInstalled($root,$to);
    }
}
