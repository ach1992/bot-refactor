<?php
declare(strict_types=1);

namespace AchBot\Updater;

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}

/**
 * One per-instance activation barrier for Telegram and the existing Cron
 * coordinator. The original Cron lease still owns scheduler single-flight,
 * including inherited fd 3. This barrier is shared by both execution accounts
 * without granting PHP web access to the private system Cron lease.
 *
 * No database connection or outbound action. An unadopted installation has
 * no barrier. The updater creates its files only after storage qualification.
 */
final class Gate
{
    public static function directory(string $root): string
    {
        return $root . '/.achbot-updater';
    }

    private static function checkedLock(string $root)
    {
        $dir = self::directory($root);
        $path = $dir . '/activation.lock';
        clearstatcache(true, $path);
        $before = @lstat($path);
        if ($before === false) return null;
        $parent = @lstat($dir);
        if ($parent === false || ($parent['mode'] & 0170000) !== 0040000 ||
            realpath($dir) !== $dir || ($parent['mode'] & 0077) !== 0 ||
            ($before['mode'] & 0170000) !== 0100000 || $before['nlink'] !== 1 ||
            ($before['mode'] & 0077) !== 0 || $before['uid'] !== $parent['uid']) {
            throw new \RuntimeException('activation_lock_unsafe');
        }
        // Read-only and close-on-exec. Cron explicitly passes its worker lease.
        $fp = @fopen($path, 'rne');
        if ($fp === false) throw new \RuntimeException('activation_lock_unavailable');
        $actual = fstat($fp);
        clearstatcache(true, $path);
        $after = @lstat($path);
        if (!$actual || !$after || $actual['dev'] !== $before['dev'] ||
            $actual['ino'] !== $before['ino'] || $actual['dev'] !== $after['dev'] ||
            $actual['ino'] !== $after['ino'] || ($actual['mode'] & 0170000) !== 0100000 ||
            $actual['nlink'] !== 1) {
            fclose($fp);
            throw new \RuntimeException('activation_lock_changed');
        }
        return $fp;
    }

    public static function pending(string $root): bool
    {
        $path = self::directory($root) . '/activation.pending';
        clearstatcache(true, $path);
        return @lstat($path) !== false;
    }

    /**
     * null: updater not adopted; false: retry after maintenance;
     * resource: retain until the complete original request/batch finishes.
     */
    public static function enter(string $root)
    {
        try {
            $fp = self::checkedLock($root);
            if ($fp === null) return self::pending($root) ? false : null;
            if (self::pending($root) || !flock($fp, LOCK_SH | LOCK_NB) || self::pending($root)) {
                fclose($fp);
                return false;
            }
            return $fp;
        } catch (\Throwable) {
            error_log('achbot_activation_gate_unavailable');
            return false;
        }
    }

    /** Caller must hold the updater operation lease and durable intent. */
    public static function exclusive(string $root)
    {
        $fp = self::checkedLock($root);
        if (!is_resource($fp) || !self::pending($root)) {
            if (is_resource($fp)) fclose($fp);
            throw new \RuntimeException('activation_gate_not_prepared');
        }
        if (!flock($fp, LOCK_EX)) {
            fclose($fp);
            throw new \RuntimeException('activation_drain_failed');
        }
        return $fp;
    }
}
