<?php
declare(strict_types=1);

namespace AchBot\Updater;

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}

/**
 * The installed updater accepts only the exact manifest and runtime ZIP from
 * the selected official release. Never extract uninspected archive entries.
 * This module performs no activation, database writes or remote execution.
 */
final class Package
{
    public static function version(string $value): bool
    {
        return preg_match('/\Av(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\z/D', $value) === 1;
    }

    private static function digest(mixed $value, int $length = 64): bool
    {
        return is_string($value) && strlen($value) === $length &&
            preg_match('/\A[0-9a-f]+\z/D', $value) === 1;
    }

    public static function member(string $path): bool
    {
        if (preg_match('~\A(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*\z~D', $path) !== 1 ||
            basename($path) === 'baseInfo.php') {
            return false;
        }
        return in_array($path, ['LICENSE', 'bot.php', 'botRuntime.php', 'config.php', 'index.php', 'health.php', 'baseInfo.example.php'], true) ||
            (str_ends_with($path, '.php') && preg_match('~\A(?:src|pay|settings|messages|phpqrcode|update)/~D', $path) === 1);
    }

    /** Validate the existing manifest format, including pre-updater adoption. */
    public static function manifest(string $raw, string $trustedDigest): array
    {
        if (!self::digest($trustedDigest) || !hash_equals($trustedDigest, hash('sha256', $raw))) {
            throw new \RuntimeException('manifest_digest_mismatch');
        }
        $m = json_decode($raw, true, 512, JSON_THROW_ON_ERROR);
        if (!is_array($m) || !self::digest($m['candidate'] ?? null, 40) ||
            !self::digest($m['tree'] ?? null, 40) || !self::digest($m['zip_sha256'] ?? null) ||
            ($m['private_config_included'] ?? null) !== false || ($m['sql_data_included'] ?? null) !== false ||
            !is_array($m['files'] ?? null) || ($m['file_count'] ?? null) !== count($m['files'])) {
            throw new \RuntimeException('manifest_invalid');
        }
        foreach (['LICENSE', 'bot.php', 'config.php', 'health.php', 'baseInfo.example.php'] as $required) {
            if (!isset($m['files'][$required])) {
                throw new \RuntimeException('manifest_required_member_missing');
            }
        }
        foreach ($m['files'] as $path => $record) {
            if (!is_string($path) || !self::member($path) || !is_array($record) ||
                !is_int($record['size'] ?? null) || $record['size'] < 0 ||
                !self::digest($record['sha256'] ?? null)) {
                throw new \RuntimeException('manifest_member_invalid');
            }
            // A file can never also be a parent directory of a second member.
            for ($parent = dirname($path); $parent !== '.'; $parent = dirname($parent)) {
                if (isset($m['files'][$parent])) {
                    throw new \RuntimeException('manifest_member_collision');
                }
            }
        }
        if (isset($m['update'])) {
            self::transition($m);
        }
        return $m;
    }

    public static function transition(array $m, ?string $installed = null): array
    {
        $t = $m['update'] ?? null;
        if (!is_array($t) || ($t['protocol'] ?? null) !== 1 ||
            !is_string($t['predecessor'] ?? null) || !self::version($t['predecessor']) ||
            !self::digest($t['predecessor_schema_sha256'] ?? null) ||
            !self::digest($t['target_schema_sha256'] ?? null) ||
            !is_bool($t['rollback_compatible'] ?? null) || !array_key_exists('migration', $t)) {
            throw new \RuntimeException('transition_metadata_unavailable');
        }
        if ($installed !== null && $t['predecessor'] !== $installed) {
            throw new \RuntimeException('transition_predecessor_mismatch');
        }
        if ($t['migration'] === null) {
            if ($t['predecessor_schema_sha256'] !== $t['target_schema_sha256'] ||
                isset($m['files']['update/migration.php']) || ($m['schema_migration_included'] ?? null) !== false) {
                throw new \RuntimeException('transition_migration_missing');
            }
        } elseif ($t['migration'] !== 'update/migration.php' || !isset($m['files'][$t['migration']]) ||
            ($m['schema_migration_included'] ?? null) !== true) {
            throw new \RuntimeException('transition_migration_invalid');
        }
        return $t;
    }

    /**
     * Protocol 1 admission code can already be executing when activation
     * begins. Keep that small dispatch boundary identical; mutable business
     * compositions are loaded only after the same shared lease is held.
     * A changed boundary needs an explicitly qualified protocol handoff.
     */
    public static function stableBoundary(array $before,array $after): void
    {
        foreach (['bot.php','pay/back.php','pay/checkout.php','settings/cronRunner.php',
            'src/Updater/Gate.php','update/index.php'] as $name) {
            $left=$before['files'][$name]['sha256']??null;
            $right=$after['files'][$name]['sha256']??null;
            if (!self::digest($left) || $left!==$right)
                throw new \RuntimeException('admission_protocol_handoff_required:'.$name);
        }
    }

    /** No symlink or non-directory component is traversed. */
    public static function path(string $root, string $relative, bool $createParents = false, int $directoryMode = 0700): string
    {
        if (!self::member($relative) || realpath($root) !== $root || !is_dir($root)) {
            throw new \RuntimeException('unsafe_runtime_path');
        }
        $parts = explode('/', $relative);
        $path = $root;
        foreach (array_slice($parts, 0, -1) as $part) {
            $path .= '/' . $part;
            clearstatcache(true, $path);
            $stat = @lstat($path);
            if ($stat === false && $createParents) {
                @mkdir($path, $directoryMode);
                $stat = @lstat($path);
            }
            if ($stat === false || ($stat['mode'] & 0170000) !== 0040000) {
                throw new \RuntimeException('unsafe_runtime_parent');
            }
        }
        $path .= '/' . end($parts);
        clearstatcache(true, $path);
        $stat = @lstat($path);
        if ($stat !== false && (($stat['mode'] & 0170000) !== 0100000 || $stat['nlink'] !== 1)) {
            throw new \RuntimeException('unsafe_runtime_member');
        }
        return $path;
    }

    public static function verifyInstalled(string $root, array $manifest): void
    {
        foreach ($manifest['files'] as $name => $record) {
            $path = self::path($root, $name);
            if (!is_file($path) || filesize($path) !== $record['size'] ||
                !hash_equals($record['sha256'], (string)hash_file('sha256', $path))) {
                throw new \RuntimeException('installed_member_mismatch:' . $name);
            }
        }
    }

    /**
     * Stage a fully verified archive in a new, already protected directory.
     * Any partial stage is untrusted and must never be activated.
     */
    public static function stage(string $zipPath, array $manifest, string $stage): void
    {
        if (!is_dir($stage) || realpath($stage) !== $stage || count(scandir($stage)) !== 2) {
            throw new \RuntimeException('stage_not_empty');
        }
        if (!is_file($zipPath) || !hash_equals($manifest['zip_sha256'], (string)hash_file('sha256', $zipPath))) {
            throw new \RuntimeException('archive_digest_mismatch');
        }
        $zip = new \ZipArchive();
        if ($zip->open($zipPath, \ZipArchive::RDONLY | \ZipArchive::CHECKCONS) !== true) {
            throw new \RuntimeException('archive_invalid');
        }
        try {
            if ($zip->numFiles !== count($manifest['files'])) {
                throw new \RuntimeException('archive_membership_mismatch');
            }
            $seen = [];
            $need = 0;
            for ($i = 0; $i < $zip->numFiles; ++$i) {
                $record = $zip->statIndex($i);
                $name = $record['name'] ?? '';
                $expected = $manifest['files'][$name] ?? null;
                if (!self::member($name) || isset($seen[$name]) || !is_array($expected) ||
                    ($record['size'] ?? null) !== $expected['size']) {
                    throw new \RuntimeException('archive_member_invalid');
                }
                if (!$zip->getExternalAttributesIndex($i, $os, $attrs)) {
                    throw new \RuntimeException('archive_attributes_unavailable');
                }
                $type = ($attrs >> 16) & 0170000;
                if ($os === \ZipArchive::OPSYS_UNIX && $type !== 0100000) {
                    throw new \RuntimeException('archive_member_not_regular');
                }
                if ($expected['size'] > PHP_INT_MAX - $need) {
                    throw new \RuntimeException('archive_size_overflow');
                }
                $need += $expected['size'];
                $seen[$name] = true;
            }
            $free = disk_free_space($stage);
            if ($free === false || $free < $need) {
                throw new \RuntimeException('stage_capacity_unavailable');
            }
            foreach ($manifest['files'] as $name => $expected) {
                $target = self::path($stage, $name, true);
                $from = $zip->getStream($name);
                $to = $from === false ? false : @fopen($target, 'xb');
                if ($from === false || $to === false) {
                    if (is_resource($from)) fclose($from);
                    throw new \RuntimeException('stage_open_failed');
                }
                try {
                    $count = stream_copy_to_stream($from, $to);
                    if ($count !== $expected['size'] || !fflush($to) ||
                        (function_exists('fsync') && !fsync($to))) {
                        throw new \RuntimeException('stage_write_failed');
                    }
                } finally {
                    fclose($from);
                    fclose($to);
                }
                if (!hash_equals($expected['sha256'], (string)hash_file('sha256', $target))) {
                    throw new \RuntimeException('stage_member_digest_mismatch');
                }
            }
        } finally {
            $zip->close();
        }
        self::verifyInstalled($stage, $manifest);
    }
}
