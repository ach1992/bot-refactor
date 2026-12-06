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
function achbotSettingsEncodeDelta(string $raw,array $before,array $after,?array $inspection=null): string {
    $object=json_decode($raw,false,512,JSON_THROW_ON_ERROR);
    if (!is_object($object)) throw new InvalidArgumentException('settings_document_object');
    $flags=JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR;
    $next=(object)achbotSettingsPreserveShape($object,$before,$after);
    $inspection??=achbotSettingsInspectMembers($raw);
    if (!$inspection['duplicates']) return json_encode($next,$flags);
    // An unrelated write must not silently resolve duplicate names in an
    // untouched field. Keep every original member of that field, including
    // escaped spellings and nested raw values. Only explicitly edited
    // fields receive a new encoding.
    $parts=[];
    foreach ($next as $key=>$value) {
        if (isset($inspection['duplicates'][$key]) && array_key_exists($key,$before) &&
            array_key_exists($key,$after) && $before[$key]===$after[$key]) {
            foreach ($inspection['members'][$key] as [$start,$length])
                $parts[]=substr($raw,$start,$length);
        } else $parts[]=json_encode((string)$key,$flags).':'.json_encode($value,$flags);
    }
    return '{'.implode(',',$parts).'}';
}

/** Inspect an already JSON-decoded object. The existing lexical scanner
 * distinguishes structural tokens from strings and compares decoded member
 * names (including escaped spellings). Record top-level owners of duplicate
 * names and raw member spans, not values or a second decoded document. */
function achbotSettingsInspectMembers(string $raw): array {
    if (!str_starts_with(ltrim($raw),'{'))
        throw new InvalidArgumentException('settings_document_object');
    if (preg_match_all('~"(?:[^"\x5c]++|\x5c.)*+"|[{}\[\]:,]~s',$raw,$matches,PREG_OFFSET_CAPTURE)===false)
        throw new RuntimeException('payment_policy_json_scan_failed');
    $stack=[];$tokens=$matches[0];$root=null;$start=null;$members=[];$duplicates=[];
    foreach ($tokens as $i=>[$token,$offset]) {
        $depth=count($stack);
        if ($depth===1 && $start!==null && ($token===',' || $token==='}')) {
            $members[$root][]=[$start,$offset-$start];$start=null;
        }
        if ($token==='{' || $token==='[') $stack[]=$token==='{'?[]:null;
        elseif ($token==='}' || $token===']') array_pop($stack);
        elseif ($token[0]==='"' && ($tokens[$i+1][0]??null)===':') {
            $last=$depth-1;
            $key=json_decode($token,true,512,JSON_THROW_ON_ERROR);
            if ($depth===1) {$root=$key;$start=$offset;}
            if (isset($stack[$last][$key])) $duplicates[$root]=true;
            $stack[$last][$key]=true;
        }
    }
    return ['members'=>$members,'duplicates'=>$duplicates];
}

/** Migration must not discard any ambiguous original member. */
function achbotSettingsRejectDuplicateKeys(string $raw): void {
    if (achbotSettingsInspectMembers($raw)['duplicates'])
        throw new InvalidArgumentException('payment_policy_duplicate_json_key');
}
