<?php
declare(strict_types=1);

namespace AchBot\Updater;

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
if (!class_exists(Gate::class,false)) require_once __DIR__.'/Gate.php';

/** Private, per-installation storage. Never fall back to a served temp path. */
final class Storage
{
    public readonly string $root;
    public readonly string $directory;

    public function __construct(string $root, bool $create = false)
    {
        if (realpath($root) !== $root || !is_dir($root)) throw new \RuntimeException('installation_root_invalid');
        $this->root = $root;
        $this->directory = Gate::directory($root);
        if ($create && !file_exists($this->directory) && !is_link($this->directory)) {
            if (!@mkdir($this->directory, 0700)) throw new \RuntimeException('private_storage_create_failed');
        }
        $this->privateDirectory($this->directory);
    }

    private function privateDirectory(string $path): void
    {
        clearstatcache(true, $path);
        $stat = @lstat($path);
        if (!$stat || realpath($path) !== $path || ($stat['mode'] & 0170000) !== 0040000 ||
            ($stat['mode'] & 0077) !== 0 || !is_readable($path) || !is_writable($path) ||
            (function_exists('posix_geteuid') && $stat['uid'] !== posix_geteuid())) {
            throw new \RuntimeException('private_storage_unsafe');
        }
    }

    private function file(string $name, ?string $directory = null): string
    {
        if (preg_match('/\A[A-Za-z0-9][A-Za-z0-9_.-]*\z/D', $name) !== 1) {
            throw new \RuntimeException('private_storage_name_invalid');
        }
        $directory ??= $this->directory;
        $path = $directory.'/'.$name;
        clearstatcache(true, $path);
        $stat = @lstat($path);
        if ($stat && (($stat['mode'] & 0170000) !== 0100000 || $stat['nlink'] !== 1 ||
            ($stat['mode'] & 0077) !== 0 || $stat['uid'] !== fileowner($directory))) {
            throw new \RuntimeException('private_storage_file_unsafe');
        }
        return $path;
    }

    /** Exclusive-create a close-on-exec private lock inode; never replace it. */
    public function lock(string $name, bool $blocking = true)
    {
        $path = $this->file($name);
        $old = umask(0077);
        try {
            $fp = @fopen($path, 'xne');
            if ($fp === false) {
                $path = $this->file($name);
                $fp = @fopen($path, 'rne');
            }
        } finally { umask($old); }
        if ($fp === false) throw new \RuntimeException('private_lock_unavailable');
        $actual = fstat($fp);
        clearstatcache(true, $path);
        $current = @lstat($path);
        if (!$actual || !$current || $actual['dev'] !== $current['dev'] ||
            $actual['ino'] !== $current['ino'] || ($actual['mode'] & 0170000) !== 0100000 ||
            ($actual['mode'] & 0077) !== 0 || $actual['nlink'] !== 1 ||
            $actual['uid'] !== fileowner($this->directory)) {
            fclose($fp);
            throw new \RuntimeException('private_lock_unsafe');
        }
        if (!flock($fp, LOCK_EX | ($blocking ? 0 : LOCK_NB), $busy)) {
            fclose($fp);
            if ($busy && !$blocking) return false;
            throw new \RuntimeException('private_lock_failed');
        }
        return $fp;
    }

    public function read(string $name): ?array
    {
        return $this->readPath($this->file($name));
    }

    private function readPath(string $path): ?array
    {
        if (!is_file($path)) return null;
        $raw = file_get_contents($path);
        if ($raw === false) throw new \RuntimeException('private_state_unreadable');
        $value = json_decode($raw, true, 512, JSON_THROW_ON_ERROR);
        if (!is_array($value)) throw new \RuntimeException('private_state_invalid');
        return $value;
    }

    /** Atomic replacement; a crash can never publish a half JSON document. */
    public function write(string $name, array $value): void
    {
        $this->writePath($this->file($name),$value);
    }

    private function writePath(string $path,array $value): void
    {
        $temp = dirname($path).'/write-'.bin2hex(random_bytes(16));
        $old = umask(0077);
        try { $fp = @fopen($temp, 'xb'); } finally { umask($old); }
        if ($fp === false) throw new \RuntimeException('private_state_create_failed');
        try {
            $raw = json_encode($value, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES)."\n";
            if (fwrite($fp, $raw) !== strlen($raw) || !fflush($fp) ||
                (function_exists('fsync') && !fsync($fp))) {
                throw new \RuntimeException('private_state_write_failed');
            }
            fclose($fp);
            $fp = null;
            if (!rename($temp, $path)) throw new \RuntimeException('private_state_publish_failed');
            $this->syncDirectory(dirname($path));
        } finally {
            if (is_resource($fp)) fclose($fp);
            if (is_file($temp)) @unlink($temp);
        }
    }

    public function syncDirectory(?string $directory = null): void
    {
        if (!function_exists('fsync')) return;
        $fp = @fopen($directory ?? $this->directory, 'r');
        if ($fp === false) throw new \RuntimeException('private_directory_sync_failed');
        try {
            if (!fsync($fp)) throw new \RuntimeException('private_directory_sync_failed');
        } finally { fclose($fp); }
    }

    public function remove(string $name): void
    {
        if (in_array($name, ['activation.lock','operation.lock'], true)) {
            throw new \RuntimeException('private_lock_removal_forbidden');
        }
        $path = $this->file($name);
        if (file_exists($path)) {
            if (!unlink($path)) throw new \RuntimeException('private_state_remove_failed');
            $this->syncDirectory();
        }
    }

    public function operation(string $id, bool $create = false): string
    {
        if (preg_match('/\A[0-9a-f]{32}\z/D', $id) !== 1) throw new \RuntimeException('operation_id_invalid');
        $path = $this->directory.'/operation-'.$id;
        if ($create && !file_exists($path) && !is_link($path) && !mkdir($path, 0700)) {
            throw new \RuntimeException('operation_directory_create_failed');
        }
        $this->privateDirectory($path);
        return $path;
    }

    /** Durable, operation-local cleanup/evidence record, separate from active state. */
    public function retirement(string $id): ?array
    {
        return $this->readPath($this->file('retirement.json',$this->operation($id)));
    }

    public function writeRetirement(string $id,array $record): void
    {
        $this->writePath($this->file('retirement.json',$this->operation($id)),$record);
    }

    public function removeRetirement(string $id): void
    {
        $directory=$this->operation($id);
        $path=$this->file('retirement.json',$directory);
        if (is_file($path)) {
            if (!unlink($path)) throw new \RuntimeException('operation_cleanup_failed');
            $this->syncDirectory($directory);
        }
    }

    /** Only remove a proven unreferenced, empty operation directory. */
    public function removeEmptyOperation(string $id): void
    {
        foreach (['operation.json','recovery.json','activation.pending'] as $record)
            if (($this->read($record)['id']??null)===$id) return;
        $path=$this->directory.'/operation-'.$id;
        if (@lstat($path)===false) return;
        $dir=$this->operation($id);
        if (scandir($dir)!==['.','..']) return;
        if (!rmdir($dir)) throw new \RuntimeException('operation_cleanup_failed');
        $this->syncDirectory();
    }

    /** No credentials or backup bytes are created until non-secret probes fail closed. */
    public function qualifyPrivacy(string $instanceUrl): void
    {
        $parts = parse_url($instanceUrl);
        if (!is_array($parts) || ($parts['scheme'] ?? null) !== 'https' || empty($parts['host']) ||
            isset($parts['user']) || isset($parts['pass']) || isset($parts['query']) || isset($parts['fragment'])) {
            throw new \RuntimeException('instance_https_url_invalid');
        }
        $name = 'privacy-probe-'.bin2hex(random_bytes(12));
        $path = $this->directory.'/'.$name;
        if (!mkdir($path,0700)) throw new \RuntimeException('privacy_probe_create_failed');
        $files = ['probe.json','probe.sql','probe.zip','probe.log','probe.lock','probe.php'];
        $old=umask(0077);
        try {
            foreach ($files as $file) {
                // Harmless even if the server is misconfigured; never use a real secret.
                $bytes = $file === 'probe.php' ? '<?php echo "AChBot storage probe";' : 'AChBot storage probe';
                if (file_put_contents($path.'/'.$file,$bytes) !== strlen($bytes)) {
                    throw new \RuntimeException('privacy_probe_write_failed');
                }
            }
            foreach (array_merge([''], $files) as $file) {
                $url = rtrim($instanceUrl,'/').'/.achbot-updater/'.$name.'/'.$file;
                $curl = curl_init($url);
                if ($curl === false) throw new \RuntimeException('privacy_probe_unavailable');
                curl_setopt_array($curl, [CURLOPT_FOLLOWLOCATION=>false, CURLOPT_RETURNTRANSFER=>false,
                    CURLOPT_WRITEFUNCTION=>static fn($handle,string $body):int=>strlen($body),
                    CURLOPT_SSL_VERIFYPEER=>true, CURLOPT_SSL_VERIFYHOST=>2, CURLOPT_PROTOCOLS_STR=>'https',
                    CURLOPT_CONNECTTIMEOUT=>10, CURLOPT_TIMEOUT=>15, CURLOPT_USERAGENT=>'AChBot-Updater']);
                $ok = curl_exec($curl);
                $code = (int)curl_getinfo($curl,CURLINFO_RESPONSE_CODE);
                unset($curl);
                if ($ok === false || !in_array($code,[403,404],true)) {
                    throw new \RuntimeException('private_storage_http_unproven:http_'.$code);
                }
            }
        } finally {
            umask($old);
            foreach ($files as $file) if (is_file($path.'/'.$file)) unlink($path.'/'.$file);
            rmdir($path);
        }
    }

    /** Invoke only after privacy qualification and trusted legacy adoption. */
    public function enableGate(): void
    {
        $fp = $this->lock('activation.lock');
        try {
            // The web owner creates the proof inode. A separately privileged
            // Cron account can update this exact file without changing owner
            // or creating privileged files in the web-owned directory.
            if ($this->read('cron-qualified.json')===null)
                $this->write('cron-qualified.json',[]);
        } finally { fclose($fp); }
    }
}
