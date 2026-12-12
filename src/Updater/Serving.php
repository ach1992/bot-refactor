<?php
declare(strict_types=1);

namespace AchBot\Updater;
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__.'/Package.php';
require_once __DIR__.'/RuntimeFiles.php';
require_once __DIR__.'/Storage.php';

/** Actual HTTPS web-handler cache invalidation, never a global OPcache reset. */
final class Serving
{
    public static function invalidate(string $root,array $manifest,array $paths): array
    {
        Package::verifyInstalled($root,$manifest);
        $enabled=extension_loaded('Zend OPcache') && filter_var(ini_get('opcache.enable'),FILTER_VALIDATE_BOOL);
        if ($enabled && (!function_exists('opcache_get_status') ||
            !function_exists('opcache_invalidate') || !is_array(opcache_get_status(false))))
            throw new \RuntimeException('serving_opcache_unavailable');
        $count=0;
        foreach ($paths as $name) {
            if (!is_string($name) || !Package::member($name) || !str_ends_with($name,'.php'))
                throw new \RuntimeException('serving_member_invalid');
            $path=$root.'/'.$name;
            clearstatcache(true,$path);
            if ($enabled) {
                // A retired file may still have cached opcodes. Do not
                // globally reset the shared PHP pool or touch other instances.
                if (is_file($path) || opcache_is_script_cached($path)) {
                    if (!opcache_invalidate($path,true))
                        throw new \RuntimeException('serving_opcache_invalidation_failed');
                    ++$count;
                }
            }
        }
        return ['candidate'=>$manifest['candidate'],'sapi'=>PHP_SAPI,
            'opcache_enabled'=>$enabled,'invalidated'=>$count];
    }

    private static function http(string $url,?string $token=null, bool $readiness=false): array
    {
        $curl=curl_init($url);
        if (!$curl) throw new \RuntimeException('serving_http_unavailable');
        $options=[CURLOPT_FOLLOWLOCATION=>false,CURLOPT_RETURNTRANSFER=>true,
            CURLOPT_PROTOCOLS_STR=>'https',CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2,
            CURLOPT_CONNECTTIMEOUT=>10,CURLOPT_TIMEOUT=>30,CURLOPT_USERAGENT=>'AChBot-Updater'];
        if ($token!==null) {
            $options[CURLOPT_POST]=true;
            $options[CURLOPT_POSTFIELDS]='';
            $options[CURLOPT_HTTPHEADER]=['X-AChBot-Update-Token: '.$token,'X-AChBot-Update-Readiness: '.($readiness?'1':'0')];
        }
        curl_setopt_array($curl,$options);
        $raw=curl_exec($curl);$code=(int)curl_getinfo($curl,CURLINFO_RESPONSE_CODE);
        unset($curl);
        if ($raw===false || $code!==200)
            throw new \RuntimeException('serving_http_failed:http_'.$code);
        try { $data=json_decode($raw,true,512,JSON_THROW_ON_ERROR); }
        catch (\Throwable) { throw new \RuntimeException('serving_response_invalid'); }
        if (!is_array($data)) throw new \RuntimeException('serving_response_invalid');
        return $data;
    }

    /** A private, operation-local challenge. No caller-selected filesystem paths. */
    public static function verify(Instance $instance,Storage $storage,array $manifest,array $paths): array
    {
        $token=bin2hex(random_bytes(32));
        $paths=array_values(array_filter($paths,static fn(string $p):bool=>str_ends_with($p,'.php')));
        $storage->write('serving-probe.json',['token'=>$token,'manifest'=>$manifest,'paths'=>$paths]);
        try {
            $receipt=self::http($instance->url.'/update/probe.php',$token);
            if (($receipt['candidate']??null)!==$manifest['candidate'] ||
                !is_string($receipt['sapi']??null) || $receipt['sapi']==='cli' ||
                !is_bool($receipt['opcache_enabled']??null) || !is_int($receipt['invalidated']??null))
                throw new \RuntimeException('serving_receipt_invalid');
            // Use a separate request after invalidation, so old cached
            // health.php cannot be mistaken for new serving readiness.
            $ready=self::http($instance->url.'/update/probe.php',$token,true);
            if (($ready['candidate']??null)!==$manifest['candidate'] || ($ready['storage_ready']??null)!==true)
                throw new \RuntimeException('serving_storage_readiness_failed');
            $health=self::http($instance->url.'/health.php');
            if (($health['app']??null)!=='ok' || ($health['checks']['db']??null)!=='ok')
                throw new \RuntimeException('serving_health_failed');
            return $receipt;
        } finally { $storage->remove('serving-probe.json'); }
    }
}
