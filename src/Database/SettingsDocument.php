<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ProviderStorage.php';

/** Use the actual database capacity, never a policy count/depth limit. */
function achbotSettingsDocumentCapacity(mysqli $db,string $table='setting',string $column='value'): int {
    $r=achbotProviderRow($db,'SELECT CHARACTER_OCTET_LENGTH AS capacity
        FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE()
        AND TABLE_NAME=? AND COLUMN_NAME=?','ss',[$table,$column]);
    $capacity=filter_var($r['capacity']??null,FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]);
    if ($capacity===false) throw new RuntimeException('payment_policy_storage_capacity_unknown');
    return $capacity;
}

/** Preserve the raw JSON type of every unchanged subtree. PHP associative
 * decoding alone cannot distinguish {} from [] or numeric-keyed objects.
 * Existing mutations still receive arrays; only changed branches are encoded
 * anew. A changed existing object keeps its object shape unless the writer
 * supplies a nonempty list. */
function achbotSettingsPreserveShape(mixed $raw,mixed $before,mixed $after): mixed {
    if ($before===$after) return $raw;
    if (!is_array($before) || !is_array($after) || (!is_object($raw) && !is_array($raw)))
        return $after;
    $result=[];
    foreach ($after as $key=>$value) {
        if (!array_key_exists($key,$before)) {$result[$key]=$value;continue;}
        $original=is_object($raw)?$raw->{(string)$key}:$raw[$key];
        $result[$key]=achbotSettingsPreserveShape($original,$before[$key],$value);
    }
    return is_object($raw) && (!$result || !array_is_list($result))?(object)$result:$result;
}
function achbotSettingsEncodeDelta(string $raw,array $before,array $after): string {
    $object=json_decode($raw,false,512,JSON_THROW_ON_ERROR);
    if (!is_object($object)) throw new InvalidArgumentException('settings_document_object');
    return json_encode((object)achbotSettingsPreserveShape($object,$before,$after),
        JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR);
}

/** PHP decoders collapse duplicate keys. At one-time migration that would
 * discard original evidence or silently select a conflicting rule. Scan
 * only an already valid JSON document, comparing decoded object names
 * (including escaped spellings). Ordinary runtime decoding is unchanged. */
function achbotSettingsRejectDuplicateKeys(string $raw): void {
    if (preg_match_all('~"(?:[^"\x5c]++|\x5c.)*+"|[{}\[\]:,]~s',$raw,$matches)===false)
        throw new RuntimeException('payment_policy_json_scan_failed');
    $stack=[];$tokens=$matches[0];
    foreach ($tokens as $i=>$token) {
        if ($token==='{' || $token==='[') $stack[]=$token==='{'?[]:null;
        elseif ($token==='}' || $token===']') array_pop($stack);
        elseif ($token[0]==='"' && ($tokens[$i+1]??null)===':') {
            $last=count($stack)-1;
            $key=json_decode($token,true,512,JSON_THROW_ON_ERROR);
            if (isset($stack[$last][$key]))
                throw new InvalidArgumentException('payment_policy_duplicate_json_key');
            $stack[$last][$key]=true;
        }
    }
}
