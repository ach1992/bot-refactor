<?php
declare(strict_types=1);

namespace AchBot\Updater;
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}

/** The existing instance DB only. No automatic import or destructive restore. */
final class Database
{
    private function __construct(
        private readonly string $name,
        private readonly string $user,
        private readonly string $password
    ) {}

    public static function read(string $root): self
    {
        $path=$root.'/baseInfo.php';
        $stat=@lstat($path);
        if (!$stat || ($stat['mode']&0170000)!==0100000 || $stat['nlink']!==1)
            throw new \RuntimeException('database_configuration_unavailable');
        $display=ini_get('display_errors');$logging=ini_get('log_errors');
        ini_set('display_errors','0');ini_set('log_errors','0');
        ob_start();
        try {
            $cfg=(static function(string $file): array {
                require $file;
                return [$dbName??null,$dbUserName??null,$dbPassword??null];
            })($path);
        } catch (\Throwable) {
            throw new \RuntimeException('database_configuration_unavailable');
        } finally {
            ob_end_clean();
            if ($display!==false) ini_set('display_errors',$display);
            if ($logging!==false) ini_set('log_errors',$logging);
        }
        foreach ($cfg as $value)
            if (!is_string($value)) throw new \RuntimeException('database_configuration_unavailable');
        if ($cfg[0]==='' || $cfg[0][0]==='-' || $cfg[1]==='')
            throw new \RuntimeException('database_configuration_unavailable');
        return new self($cfg[0],$cfg[1],$cfg[2]);
    }

    public function connect(): \mysqli
    {
        try {
            $db=mysqli_init();
            $db->options(MYSQLI_OPT_CONNECT_TIMEOUT,5);
            if (!@$db->real_connect('localhost',$this->user,$this->password,$this->name) ||
                !@$db->set_charset('utf8mb4')) throw new \RuntimeException();
            return $db;
        } catch (\Throwable) {
            throw new \RuntimeException('database_connection_unavailable');
        }
    }

    /** Compare actual structure, not mutable row counts/auto_increment values. */
    public static function schema(\mysqli $db): string
    {
        try {
            $rows=$db->query('SHOW FULL TABLES');
            $definitions=[];
            while ($row=$rows->fetch_row()) {
                $table=$row[0];
                if ($row[1]!=='BASE TABLE') continue;
                $quoted='`'.str_replace('`','``',$table).'`';
                $ddl=$db->query('SHOW CREATE TABLE '.$quoted)->fetch_row()[1]??null;
                if (!is_string($ddl)) throw new \RuntimeException();
                $definitions[$table]=preg_replace('/ AUTO_INCREMENT=\d+\b/','',$ddl);
            }
            if (!$definitions) throw new \RuntimeException();
            ksort($definitions,SORT_STRING);
            return hash('sha256',json_encode($definitions,JSON_THROW_ON_ERROR));
        } catch (\Throwable) { throw new \RuntimeException('database_schema_unavailable'); }
    }

    /** Required current financial/native storage, without bootstrapping a bot. */
    public static function readiness(\mysqli $db,string $runtime): void
    {
        try {
            require_once $runtime.'/src/Finance/CheckoutAdmission.php';
            require_once $runtime.'/src/Finance/ServiceDelivery.php';
            require_once $runtime.'/src/Finance/FollowupOutbox.php';
            require_once $runtime.'/src/Services/EditFinalization.php';
            achbotCheckoutRequireSchema($db);
            if (!achbotServiceDeliveryStorageReady($db) || !achbotFollowupStorageReady($db) || !achbotPaymentEvidenceSchemaReady($db) ||
                !achbotServiceMutationSchemaReady($db))
                throw new \RuntimeException();
        } catch (\Throwable) { throw new \RuntimeException('database_runtime_readiness_failed'); }
    }

    /** Reuse the bot's dump discovery and complete-dump validation. */
    public function snapshot(\mysqli $db,string $directory,string $knownGoodRuntime): array
    {
        require_once $knownGoodRuntime.'/src/Backup/Database.php';
        try {
            $rows=$db->query("SELECT ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE'");
            while ($row=$rows->fetch_row()) {
                if (strtolower((string)$row[0])!=='innodb') throw new \RuntimeException('database_snapshot_engine_unsupported');
            }
        } catch (\Throwable $e) {
            if ($e instanceof \RuntimeException && $e->getMessage()==='database_snapshot_engine_unsupported') throw $e;
            throw new \RuntimeException('database_snapshot_engine_unavailable');
        }
        $binary=\AchBot\Backup\Database\dumpBinary();
        if ($binary===null || !function_exists('proc_open')) throw new \RuntimeException('database_dump_unavailable');
        $dump=$directory.'/database.sql';
        $old=umask(0077);
        $config=null;$output=null;
        try {
            $config=tmpfile();
            if (!$config) throw new \RuntimeException('database_dump_config_failed');
            $content="[client]\nuser=".\AchBot\Backup\Database\quotedOption($this->user).
                "\npassword=".\AchBot\Backup\Database\quotedOption($this->password)."\nhost=localhost\n";
            if (fwrite($config,$content)!==strlen($content) || !fflush($config)) throw new \RuntimeException('database_dump_config_failed');
            unset($content);
            $uri=stream_get_meta_data($config)['uri']??null;
            if (!is_string($uri) || !unlink($uri) || !rewind($config))
                throw new \RuntimeException('database_dump_config_failed');
            $output=@fopen($dump,'xb');
            if (!$output) throw new \RuntimeException('database_dump_create_failed');
            $args=[$binary,'--defaults-extra-file=/proc/self/fd/3','--single-transaction','--quick',
                '--skip-lock-tables','--default-character-set=utf8mb4','--routines','--events','--triggers'];
            // Honor the same explicit local socket as the existing backup tool.
            $socket=$db->host_info;
            if (str_contains($socket,'UNIX socket') && is_string(ini_get('mysqli.default_socket')) &&
                ini_get('mysqli.default_socket')!=='') $args[]='--socket='.ini_get('mysqli.default_socket');
            $args[]='--';$args[]=$this->name;
            $process=@proc_open($args,[0=>['file','/dev/null','r'],1=>$output,2=>['file','/dev/null','a'],3=>$config],$pipes);
            if (!is_resource($process) || proc_close($process)!==0 || !fflush($output) ||
                (function_exists('fsync') && !fsync($output))) throw new \RuntimeException('database_dump_failed');
            fclose($output);$output=null;
            if (!\AchBot\Backup\Database\completeSqlDump($dump))
                throw new \RuntimeException('database_dump_incomplete');
            return ['sha256'=>hash_file('sha256',$dump),'bytes'=>filesize($dump)];
        } finally {
            if (is_resource($config)) fclose($config);
            if (is_resource($output)) fclose($output);
            umask($old);
        }
    }
}
