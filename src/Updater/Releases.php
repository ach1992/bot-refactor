<?php
declare(strict_types=1);

namespace AchBot\Updater;

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}

require_once __DIR__ . '/Package.php';

/** Official, public AChBot release catalog. No user-supplied package URL. */
final class Releases
{
    // GitHub's repository identity survives owner/name changes. Asset IDs
    // belong to this catalog; mutable browser download URLs are not identity.
    private const API = 'https://api.github.com/repositories/1414837380';

    /**
     * Select the next published Stable, not merely the latest.
     * Do not skip a release that lacks the supported transition contract.
     */
    public static function selection(array $rows, ?string $installed): array
    {
        if ($installed !== null && !Package::version($installed)) {
            throw new \RuntimeException('installed_version_invalid');
        }
        $stable = [];
        foreach ($rows as $row) {
            $tag = $row['tag_name'] ?? null;
            if (!is_string($tag) || !Package::version($tag) ||
                ($row['draft'] ?? null) !== false || ($row['prerelease'] ?? null) !== false ||
                !is_string($row['published_at'] ?? null) || $row['published_at'] === '') {
                continue;
            }
            if (!is_int($row['id'] ?? null) || $row['id'] <= 0 || isset($stable[$tag])) {
                throw new \RuntimeException('release_catalog_ambiguous');
            }
            $stable[$tag] = $row;
        }
        uksort($stable, static fn(string $a, string $b): int => version_compare(substr($a, 1), substr($b, 1)));
        $latest = $stable ? end($stable) : null;
        $next = null;
        if ($installed !== null && isset($stable[$installed])) {
            $seen = false;
            foreach ($stable as $tag => $row) {
                if ($seen) {
                    $next = $row;
                    break;
                }
                $seen = $tag === $installed;
            }
        }
        return ['latest' => $latest, 'installed' => $installed === null ? null : ($stable[$installed] ?? null),
                'next' => $next];
    }

    /** Pin exact release and asset identities, including their published sizes. */
    public static function assets(array $release): array
    {
        $tag = $release['tag_name'] ?? null;
        if (!is_string($tag) || !Package::version($tag) ||
            ($release['draft'] ?? null) !== false || ($release['prerelease'] ?? null) !== false ||
            !is_string($release['published_at'] ?? null) || $release['published_at'] === '' ||
            !is_int($release['id'] ?? null) || $release['id'] <= 0 ||
            !is_array($release['assets'] ?? null)) {
            throw new \RuntimeException('release_identity_invalid');
        }
        $zip = 'achbot-' . $tag . '-runtime.zip';
        $names = ['archive' => $zip, 'manifest' => $zip . '.manifest.json', 'sums' => 'SHA256SUMS'];
        $result = [];
        foreach ($names as $kind => $name) {
            $matches = array_values(array_filter($release['assets'], static fn($a): bool => is_array($a) && ($a['name'] ?? null) === $name));
            if (count($matches) !== 1) {
                throw new \RuntimeException('release_asset_missing:' . $kind);
            }
            $a = $matches[0];
            if (($a['state'] ?? null) !== 'uploaded' ||
                !is_int($a['id'] ?? null) || $a['id'] <= 0 || !is_int($a['size'] ?? null) || $a['size'] <= 0) {
                throw new \RuntimeException('release_asset_invalid:' . $kind);
            }
            $digest = $a['digest'] ?? null;
            if ($digest !== null && (!is_string($digest) || preg_match('/\Asha256:[0-9a-f]{64}\z/D', $digest) !== 1)) {
                throw new \RuntimeException('release_asset_digest_invalid:' . $kind);
            }
            $result[$kind] = ['id' => $a['id'], 'name' => $name, 'size' => $a['size'],
                'url' => self::API . '/releases/assets/' . $a['id'],
                'sha256' => $digest === null ? null : substr($digest, 7)];
        }
        return $result;
    }

    public static function checksums(string $raw, array $assets): array
    {
        $sums = [];
        foreach (preg_split('/\R/', $raw) as $line) {
            if ($line === '') continue;
            if (!preg_match('/\A([0-9a-f]{64})[ \t]+\*?([A-Za-z0-9_.-]+)\z/D', $line, $m) || isset($sums[$m[2]])) {
                throw new \RuntimeException('release_checksums_invalid');
            }
            $sums[$m[2]] = $m[1];
        }
        foreach (['archive', 'manifest'] as $kind) {
            $asset = $assets[$kind];
            $digest = $sums[$asset['name']] ?? null;
            if ($digest === null || ($asset['sha256'] !== null && !hash_equals($asset['sha256'], $digest))) {
                throw new \RuntimeException('release_checksums_mismatch:' . $kind);
            }
            $assets[$kind]['sha256'] = $digest;
        }
        return $assets;
    }

    private static function trustedUrl(string $url): bool
    {
        $parts = parse_url($url);
        return is_array($parts) && ($parts['scheme'] ?? null) === 'https' &&
            !isset($parts['user']) && !isset($parts['pass']) &&
            !isset($parts['fragment']) && (!isset($parts['port']) || $parts['port'] === 443) &&
            in_array($parts['host'] ?? '', ['api.github.com', 'github.com', 'release-assets.githubusercontent.com',
                'objects.githubusercontent.com', 'github-releases.githubusercontent.com'], true);
    }

    /** Stream over TLS; permit only normal GitHub asset redirects. */
    private static function request(string $url, $output, ?int $expectedSize = null): void
    {
        if (!extension_loaded('curl')) throw new \RuntimeException('github_curl_unavailable');
        $visited = [];
        do {
            if (!self::trustedUrl($url) || isset($visited[$url]) || count($visited) >= 10) {
                throw new \RuntimeException('github_redirect_invalid');
            }
            $visited[$url] = true;
            if (!ftruncate($output, 0) || !rewind($output)) throw new \RuntimeException('download_storage_unavailable');
            $curl = curl_init($url);
            if ($curl === false) throw new \RuntimeException('github_curl_unavailable');
            $written = 0;
            $oversized = false;
            curl_setopt_array($curl, [
                CURLOPT_FOLLOWLOCATION => false, CURLOPT_PROTOCOLS_STR => 'https',
                CURLOPT_SSL_VERIFYPEER => true, CURLOPT_SSL_VERIFYHOST => 2,
                CURLOPT_USERAGENT => 'AChBot-Updater', CURLOPT_CONNECTTIMEOUT => 15,
                CURLOPT_LOW_SPEED_LIMIT => 1, CURLOPT_LOW_SPEED_TIME => 60,
                CURLOPT_HTTPHEADER => [
                    'Accept: ' . ($expectedSize === null ? 'application/vnd.github+json' : 'application/octet-stream'),
                    'X-GitHub-Api-Version: 2022-11-28'],
                CURLOPT_WRITEFUNCTION => static function ($handle, string $bytes) use ($output, $expectedSize, &$written, &$oversized): int {
                    $len = strlen($bytes);
                    if ($expectedSize !== null && $len > $expectedSize - $written) {
                        $oversized = true;
                        return 0;
                    }
                    $n = fwrite($output, $bytes);
                    if ($n === false) return 0;
                    $written += $n;
                    return $n;
                },
            ]);
            $ok = curl_exec($curl);
            $code = (int)curl_getinfo($curl, CURLINFO_RESPONSE_CODE);
            $redirect = (string)curl_getinfo($curl, CURLINFO_REDIRECT_URL);
            $error = curl_errno($curl);
            unset($curl);
            if ($code >= 300 && $code < 400 && $redirect !== '') {
                $url = $redirect;
                continue;
            }
            if ($oversized) throw new \RuntimeException('release_asset_size_mismatch');
            if ($ok === false || $code !== 200) {
                throw new \RuntimeException('github_unavailable:http_' . $code . ':curl_' . $error);
            }
            if ($expectedSize !== null && $written !== $expectedSize) {
                throw new \RuntimeException('release_asset_size_mismatch');
            }
            if (!fflush($output)) throw new \RuntimeException('download_flush_failed');
            return;
        } while (true);
    }

    private static function json(string $suffix): array
    {
        $fp = tmpfile();
        if ($fp === false) throw new \RuntimeException('download_storage_unavailable');
        try {
            self::request(self::API . $suffix, $fp);
            rewind($fp);
            $raw = stream_get_contents($fp);
            if ($raw === false) throw new \RuntimeException('github_response_unavailable');
            $value = json_decode($raw, true, 512, JSON_THROW_ON_ERROR);
            if (!is_array($value)) throw new \RuntimeException('github_response_invalid');
            return $value;
        } finally {
            fclose($fp);
        }
    }

    public static function catalog(?string $installed): array
    {
        $rows = [];
        for ($page = 1; ; ++$page) {
            $part = self::json('/releases?per_page=100&page=' . $page);
            if (!array_is_list($part)) throw new \RuntimeException('release_catalog_invalid');
            array_push($rows, ...$part);
            if (count($part) < 100) break;
        }
        return self::selection($rows, $installed);
    }

    public static function byId(int $releaseId): array
    {
        if ($releaseId <= 0) throw new \RuntimeException('release_identity_invalid');
        $row = self::json('/releases/' . $releaseId);
        if (($row['id'] ?? null) !== $releaseId) throw new \RuntimeException('release_identity_changed');
        return $row;
    }

    private static function tagCommit(string $tag): string
    {
        if (!Package::version($tag)) throw new \RuntimeException('release_tag_invalid');
        $ref = self::json('/git/ref/tags/' . $tag);
        $obj = $ref['object'] ?? null;
        $seen = [];
        while (is_array($obj) && ($obj['type'] ?? null) === 'tag') {
            $sha = $obj['sha'] ?? null;
            if (!is_string($sha) || preg_match('/\A[0-9a-f]{40}\z/D', $sha) !== 1 || isset($seen[$sha])) {
                throw new \RuntimeException('release_tag_invalid');
            }
            $seen[$sha] = true;
            $obj = self::json('/git/tags/' . $sha)['object'] ?? null;
        }
        if (!is_array($obj) || ($obj['type'] ?? null) !== 'commit' ||
            !is_string($obj['sha'] ?? null) || preg_match('/\A[0-9a-f]{40}\z/D', $obj['sha']) !== 1) {
            throw new \RuntimeException('release_tag_invalid');
        }
        return $obj['sha'];
    }

    private static function asset(array $asset, string $destination): void
    {
        $free = disk_free_space(dirname($destination));
        if ($free === false || $free < $asset['size']) throw new \RuntimeException('download_capacity_unavailable');
        $fp = @fopen($destination, 'xb');
        if ($fp === false) throw new \RuntimeException('download_storage_unavailable');
        try {
            self::request($asset['url'], $fp, $asset['size']);
            if (function_exists('fsync') && !fsync($fp)) throw new \RuntimeException('download_sync_failed');
        } finally {
            fclose($fp);
        }
        if ($asset['sha256'] !== null && !hash_equals($asset['sha256'], (string)hash_file('sha256', $destination))) {
            throw new \RuntimeException('release_asset_digest_mismatch');
        }
    }

    /** No runtime changes; caller owns a fresh, private operation directory. */
    public static function download(array $release, string $directory, bool $archive = true): array
    {
        return self::downloadPinned($release['id'],$release['tag_name'],self::assets($release),$directory,$archive);
    }

    public static function downloadPinned(int $releaseId,string $tag,array $assets,string $directory,bool $archive=true): array
    {
        if (!is_dir($directory) || realpath($directory) !== $directory || count(scandir($directory)) !== 2) {
            throw new \RuntimeException('download_directory_invalid');
        }
        $current = self::byId($releaseId);
        if ($current['tag_name'] !== $tag || self::assets($current) !== $assets) {
            throw new \RuntimeException('release_assets_changed');
        }
        self::asset($assets['sums'], $directory . '/SHA256SUMS');
        $assets = self::checksums((string)file_get_contents($directory . '/SHA256SUMS'), $assets);
        // Record the observed identity of a successfully obtained checksum
        // list even if GitHub did not advertise its digest.
        $assets['sums']['sha256'] ??= hash_file('sha256',$directory.'/SHA256SUMS');
        self::asset($assets['manifest'], $directory . '/manifest.json');
        $manifest = Package::manifest((string)file_get_contents($directory . '/manifest.json'), $assets['manifest']['sha256']);
        if ($manifest['candidate'] !== self::tagCommit($tag)) {
            throw new \RuntimeException('manifest_release_commit_mismatch');
        }
        if ($manifest['zip_sha256'] !== $assets['archive']['sha256']) {
            throw new \RuntimeException('manifest_archive_digest_mismatch');
        }
        if ($archive) self::asset($assets['archive'], $directory . '/runtime.zip');
        return ['tag' => $tag, 'release_id' => $releaseId, 'assets' => $assets, 'manifest' => $manifest];
    }
}
