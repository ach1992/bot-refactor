<?php
declare(strict_types=1);

namespace AchBot\Updater;

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}

/** Management authentication is deliberately independent of bot bootstrap/DB. */
final class Instance
{
    public function __construct(
        public readonly string $root,
        public readonly string $url,
        public readonly string $identity,
        private readonly string $username,
        private readonly string $passwordHash
    ) {}

    public static function read(string $root): self
    {
        $path = $root.'/baseInfo.php';
        $st = @lstat($path);
        if (!$st || ($st['mode'] & 0170000) !== 0100000 || $st['nlink'] !== 1 ||
            !is_readable($path)) throw new \RuntimeException('instance_configuration_unavailable');
        // Private, trusted local PHP configuration. Never print its values or
        // inherit config.php's database, Telegram or request side effects.
        $level = error_reporting();
        $display = ini_get('display_errors');
        $logging = ini_get('log_errors');
        ini_set('display_errors','0');
        ini_set('log_errors','0');
        ob_start();
        try {
            $data = (static function (string $file): array {
                require $file;
                return [$botUrl ?? null, $botUsername ?? null, $updaterUsername ?? null,
                    $updaterPasswordHash ?? null];
            })($path);
        } catch (\Throwable) {
            throw new \RuntimeException('instance_configuration_unavailable');
        } finally {
            ob_end_clean();
            error_reporting($level);
            if ($display !== false) ini_set('display_errors',$display);
            if ($logging !== false) ini_set('log_errors',$logging);
        }
        [$url,$identity,$username,$hash] = $data;
        $parts = is_string($url) ? parse_url($url) : false;
        if (!is_array($parts) || ($parts['scheme'] ?? null) !== 'https' ||
            empty($parts['host']) || isset($parts['user']) || isset($parts['pass']) ||
            isset($parts['query']) || isset($parts['fragment'])) {
            throw new \RuntimeException('instance_https_url_invalid');
        }
        return new self($root,rtrim($url,'/'),is_string($identity)&&$identity!==''?$identity:basename($root),
            is_string($username)?$username:'',is_string($hash)?$hash:'');
    }

    public function configured(): bool
    {
        return $this->username!=='' && $this->passwordHash!=='' &&
            password_get_info($this->passwordHash)['algo'] !== null;
    }

    public function authenticated(string $username, string $password): bool
    {
        if (!$this->configured()) return false;
        $ok = password_verify($password,$this->passwordHash);
        return $ok && hash_equals($this->username,$username);
    }

    /** Invalidate sessions when the trusted local credentials change. */
    public function credentialIdentity(): string
    {
        return hash('sha256',$this->username."\0".$this->passwordHash);
    }
}
