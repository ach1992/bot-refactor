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

    /** Null means positively absent, not inaccessible. */
    private static function privateDirectory(string $root): ?array
    {
        $dir=self::directory($root);
        clearstatcache(true,$dir);
        $parent=@lstat($dir);
        if ($parent===false) {
            $entries=@scandir($root);
            if ($entries===false || !is_executable($root) || in_array(basename($dir),$entries,true))
                throw new \RuntimeException('activation_directory_unavailable');
            return null;
        }
        if (($parent['mode']&0170000)!==0040000 || realpath($dir)!==$dir ||
            ($parent['mode']&0077)!==0 || !is_executable($dir) || !is_readable($dir))
            throw new \RuntimeException('activation_directory_unavailable');
        return $parent;
    }

    private static function checkedLock(string $root)
    {
        $dir = self::directory($root);
        $parent=self::privateDirectory($root);
        if ($parent===null) return null;
        $path = $dir . '/activation.lock';
        clearstatcache(true, $path);
        $before = @lstat($path);
        if ($before===false) {
            $entries=@scandir($dir);
            if ($entries===false || in_array('activation.lock',$entries,true) ||
                in_array('activation.pending',$entries,true))
                throw new \RuntimeException('activation_lock_unavailable');
            // An incomplete doctor may have created storage without a gate.
            // An already adopted installation may not silently lose its lease.
            if (in_array('installed.json',$entries,true)) {
                $state=json_decode((string)@file_get_contents($dir.'/installed.json'),true);
                if (($state['legacy']??null)!==true)
                    throw new \RuntimeException('activation_lock_unavailable');
            }
            return null;
        }
        if (($before['mode'] & 0170000) !== 0100000 || $before['nlink'] !== 1 ||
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
        try {
            if (self::privateDirectory($root)===null) return false;
            $path = self::directory($root) . '/activation.pending';
            clearstatcache(true, $path);
            return @lstat($path) !== false;
        } catch (\Throwable) {
            // Unobservable private state cannot prove that ingress is open.
            return true;
        }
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

    /** Validate an actual inherited shared lease without reopening admission. */
    public static function inherited(string $root,int $descriptor)
    {
        $expected=null;$lease=null;
        try {
            $expected=self::checkedLock($root);
            if ($expected===null) return self::pending($root)?false:null;
            $lease=@fopen('php://fd/'.$descriptor,'r');
            $actual=is_resource($lease)?fstat($lease):false;
            $stat=fstat($expected);
            $info=@file_get_contents('/proc/self/fdinfo/'.$descriptor);
            if (!$actual || !$stat || $actual['dev']!==$stat['dev'] || $actual['ino']!==$stat['ino'] ||
                !is_string($info) || preg_match(
                    '/^lock:\s+[0-9]+:\s+FLOCK\s+ADVISORY\s+READ\s+-?[0-9]+\s+[0-9a-fA-F]+:[0-9a-fA-F]+:([0-9]+)\s+0\s+EOF\s*$/mD',
                    $info,$match)!==1 || $match[1] !== (string)$actual['ino']) {
                if (is_resource($lease)) fclose($lease);
                return false;
            }
            return $lease;
        } catch (\Throwable) {
            if (is_resource($lease)) fclose($lease);
            return false;
        } finally { if (is_resource($expected)) fclose($expected); }
    }

    public static function identity(string $root): array
    {
        $fp=self::checkedLock($root);
        if (!is_resource($fp)) throw new \RuntimeException('activation_lock_unavailable');
        try {
            $stat=fstat($fp);
            if (!$stat) throw new \RuntimeException('activation_lock_unavailable');
            return ['dev'=>(string)$stat['dev'],'ino'=>(string)$stat['ino']];
        } finally { fclose($fp); }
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
