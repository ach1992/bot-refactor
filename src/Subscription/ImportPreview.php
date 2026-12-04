<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ProviderStorage.php';

/** Parse a subscription alias; native bearer proof establishes the account. */
function achbotExternalSubscriptionParts(string $url): ?array {
    $p=parse_url(trim($url));
    if (!$p || !in_array($p['scheme']??'',['http','https'],true) || empty($p['host']) ||
        isset($p['user']) || isset($p['pass']) || preg_match('/[\x00-\x20\x7f]/',$url)) return null;
    $path=$p['path']??'';
    if (!preg_match('~^(.*)/([^/]+)/?$~D',$path,$m)) return null;
    $token=rawurldecode($m[2]);
    if ($token==='' || strlen($token)>255 || preg_match('~[\x00-\x20\x7f/?#]~',$token)) return null;
    $port=(int)($p['port']??($p['scheme']==='https'?443:80));
    return ['origin'=>strtolower($p['scheme']).'://'.strtolower($p['host']).':'.$port,
        'prefix'=>$m[1],'token'=>$token];
}
/**
 * Only call inside the current actor's locked editor transaction, after
 * explicit supersession or after successful original adoption. The table
 * is a transient credential cache, not the imported order/provenance.
 */
function achbotImportPreviewClearLocked(mysqli $db,int $actor): void {
    if ($actor<=0 || (int)achbotProviderRow($db,'SELECT @@in_transaction AS n')['n']!==1)
        throw new LogicException('import_preview_transaction');
    $q=achbotProviderStatement($db,'DELETE FROM add_link WHERE added_by=?','i',[$actor]);
    $q->close();
    if ($db->warning_count!==0) throw new RuntimeException('import_preview_cache_write');
}

/** Persist only the fresh actor's preview; a later wizard/cancel wins. */
function achbotExternalImportStorePreview(mysqli $db,int $actor,array $cached,array $preview,string $token): bool {
    if (($cached['step']??null)!=='showAccount') return false;
    if (!$db->begin_transaction()) throw new RuntimeException('import_preview_begin');
    try {
        $q=achbotProviderStatement($db,'SELECT id,userid,step,temp FROM users WHERE userid=? LIMIT 2 FOR UPDATE','i',[$actor]);$rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
        if (count($rows)!==1 || $rows[0]['step']!=='showAccount' ||
            $rows[0]['temp']!==($cached['temp']??null)) {$db->rollback();return false;}
        achbotImportPreviewClearLocked($db,$actor);
        $remark=$preview['remark'];$created=date('Y-m-d H:i:s');
        $q=achbotProviderStatement($db,'INSERT INTO add_link(remark,token,added_by,created_at) VALUES(?,?,?,?)','ssis',[$remark,$token,$actor,$created]);
        if ($q->affected_rows!==1 || $db->warning_count!==0)
            throw new RuntimeException('import_preview_credential_write');
        $q->close();
        $id=(int)$rows[0]['id'];$temp=json_encode($preview,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
        $q=achbotProviderStatement($db,"UPDATE users SET step='none',temp=? WHERE id=? AND userid=?",'sii',[$temp,$id,$actor]);
        if ($q->affected_rows!==1 || $db->warning_count!==0)
            throw new RuntimeException('import_preview_state_write');
        $q->close();
        if (!$db->commit()) throw new RuntimeException('import_preview_commit_unknown');
        return true;
    } catch (Throwable $error) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        throw $error;
    }
}
