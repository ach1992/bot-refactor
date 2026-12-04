<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Presentation/Text.php';

/** Catalogue storage uses exact seconds/bytes. Persisted quotes retain their
 * original whole-day/GiB integer scalars; a non-whole scalar is explicitly
 * tagged in native units. Never change an issued JSON document or its digest.
 * The canonical encoding has one representation per quantity. */
function achbotUnitScale(string $field): int {
    return match($field) {'days'=>86400,'volume'=>1073741824};
}
function achbotUnitPrefix(string $field): string {
    return match($field) {'days'=>'s:','volume'=>'b:'};
}
function achbotUnitColumn(string $field): string {
    return match($field) {'days'=>'duration_seconds','volume'=>'volume_bytes'};
}
function achbotUnitUnsigned(mixed $value): ?int {
    if (is_int($value)) return $value>=0?$value:null;
    if (!is_string($value) || preg_match('/\A(?:0|[1-9][0-9]*)\z/D',$value)!==1) return null;
    $n=filter_var($value,FILTER_VALIDATE_INT,['options'=>['min_range'=>0]]);
    return $n===false?null:$n;
}
// Custom purchase and add-on audit still persist whole GiB in signed INT
// columns. Catalogue-backed BUY/RENEW use the native byte representation.
function achbotServiceVolumeMax(): int {
    return min(2147483647,intdiv(PHP_INT_MAX,achbotUnitScale('volume')));
}
function achbotQuotePlanBacked(array $q): bool {
    return ($q['kind']??null)==='RENEW' ||
        (($q['kind']??null)==='BUY' && ($q['variant']??null)==='standard');
}
function achbotQuoteVolumeLimit(array $q): int {
    return achbotQuotePlanBacked($q)?PHP_INT_MAX:achbotServiceVolumeMax()*achbotUnitScale('volume');
}
function achbotQuoteUnitValid(array $q,mixed $value,string $field,?int $anchor=null): bool {
    return achbotUnitValid($value,$field,true,$anchor) &&
        (achbotQuotePlanBacked($q) || is_int($value)) &&
        ($field!=='volume' || achbotUnitNative($value,$field)<=achbotQuoteVolumeLimit($q));
}
function achbotUnitDurationLimit(?int $anchor=null): int {
    return max(0,2147483647-max(0,$anchor??time()));
}
function achbotUnitEncode(int $native,string $field): int|string {
    if ($native<0) throw new InvalidArgumentException('service_unit_negative');
    $scale=achbotUnitScale($field);
    return $native%$scale===0?intdiv($native,$scale):achbotUnitPrefix($field).$native;
}
/** Decode only canonical quote values, not arbitrary user input. */
function achbotUnitDecode(mixed $value,string $field): ?int {
    $scale=achbotUnitScale($field);
    if (is_int($value)) return $value>=0 && $value<=intdiv(PHP_INT_MAX,$scale)?$value*$scale:null;
    $prefix=achbotUnitPrefix($field);
    if (!is_string($value) || !str_starts_with($value,$prefix)) return null;
    $n=achbotUnitUnsigned(substr($value,strlen($prefix)));
    return $n!==null && $n%$scale!==0?$n:null;
}
function achbotUnitNative(mixed $value,string $field): int {
    return achbotUnitDecode($value,$field)??throw new InvalidArgumentException('service_unit_invalid_'.$field);
}
function achbotUnitValid(mixed $value,string $field,bool $allowZero=false,?int $anchor=null): bool {
    $n=achbotUnitDecode($value,$field);
    return $n!==null && ($allowZero || $n>0) &&
        ($field!=='days' || $n<=achbotUnitDurationLimit($anchor));
}
function achbotPlanUnit(array $plan,string $field,bool $allowZero=false,?int $anchor=null): int|string|null {
    $n=achbotUnitUnsigned($plan[achbotUnitColumn($field)]??null);
    if ($n===null || (!$allowZero && $n===0) ||
        ($field==='days' && $n>achbotUnitDurationLimit($anchor))) return null;
    return achbotUnitEncode($n,$field);
}
function achbotPlanUnitsMatch(array $plan,array $units): bool {
    foreach (['days','volume'] as $field) {
        $native=achbotUnitDecode($units[$field]??null,$field);
        if ($native===null || achbotUnitUnsigned($plan[achbotUnitColumn($field)]??null)!==$native) return false;
    }
    return true;
}
/** The same existing editor accepts positive integral default units or
 * explicit GB/MB and day/hour suffixes, including Persian/Arabic digits.
 * No floating-point parsing, scientific notation or implicit rounding. */
function achbotPlanUnitInput(string $input,string $field,?int $anchor=null): int {
    $input=\AchBot\Presentation\Text\decimalDigits(trim($input));
    if (preg_match('/\A([0-9]+)\s*([^\d\s].*?)?\z/uD',$input,$m)!==1)
        throw new RuntimeException('management_input');
    $n=achbotUnitUnsigned(ltrim($m[1],'0')?:'0');
    $suffix=mb_strtolower(trim($m[2]??''),'UTF-8');
    $scale=match($field) {
        'days'=>match($suffix) {
            '', 'd','day','days','روز'=>86400,
            'h','hr','hour','hours','ساعت'=>3600,
            default=>null
        },
        'volume'=>match($suffix) {
            '', 'gb','gib','گیگ','گیگابایت','گیگ بایت'=>1073741824,
            'mb','mib','مگ','مگابایت','مگ بایت'=>1048576,
            default=>null
        }
    };
    $max=$field==='days'?achbotUnitDurationLimit($anchor):PHP_INT_MAX;
    if ($scale===null || $n===null || $n===0 || $n>intdiv($max,$scale))
        throw new RuntimeException('management_input');
    return $n*$scale;
}
/** Whole grants remain the existing promotion policy, even on fractional
 * base plans. Reject malformed facts rather than silently truncate. */
function achbotUnitWholeDelta(mixed $total,mixed $base,string $field): int {
    $delta=achbotUnitNative($total,$field)-achbotUnitNative($base,$field);
    $scale=achbotUnitScale($field);
    if ($delta<0 || $delta%$scale!==0) throw new DomainException('promotion_grant_units_invalid');
    return intdiv($delta,$scale);
}
/** Exact presentation, in the largest integral unit. Zero/unlimited is
 * contextual and is handled by the caller, never inferred here. */
function achbotUnitDisplayParts(mixed $value,string $field,bool $short=false): array {
    $n=achbotUnitNative($value,$field);
    $units=$field==='days'?[86400=>'days',3600=>'hours',60=>'minutes',1=>'seconds']:
        [1073741824=>$short?'gb_short':'gb',1048576=>'mb',1024=>'kb',1=>'bytes'];
    foreach ($units as $scale=>$key) if ($n%$scale===0)
        return ['key'=>$key,'value'=>intdiv($n,$scale)];
    throw new LogicException('service_unit_label');
}
/** Each label is a finite literal catalog binding; the same formatter
 * owns single quantities and same-unit transitions. */
function achbotUnitFormatParts(string $key,string $number): string {
    require_once __DIR__.'/../../messages/loader.php';
    $values=['value'=>$number];
    return match($key) {
        'days'=>achbotMessage('plan_units.days',$values),
        'hours'=>achbotMessage('plan_units.hours',$values),
        'minutes'=>achbotMessage('plan_units.minutes',$values),
        'seconds'=>achbotMessage('plan_units.seconds',$values),
        'gb'=>achbotMessage('plan_units.gb',$values),
        'gb_short'=>achbotMessage('plan_units.gb_short',$values),
        'mb'=>achbotMessage('plan_units.mb',$values),
        'kb'=>achbotMessage('plan_units.kb',$values),
        'bytes'=>achbotMessage('plan_units.bytes',$values),
    };
}
function achbotUnitLabel(mixed $value,string $field,bool $short=false,bool $group=false): string {
    $p=achbotUnitDisplayParts($value,$field,$short);
    // Group the decimal string without passing BIGINT through a float.
    $number=(string)$p['value'];
    if ($group) $number=preg_replace('/\\B(?=(?:[0-9]{3})+(?![0-9]))/',',',$number);
    return achbotUnitFormatParts($p['key'],$number);
}
function achbotUnitTransitionLabel(mixed $before,mixed $after,string $field): string {
    $a=achbotUnitDisplayParts($before,$field);$b=achbotUnitDisplayParts($after,$field);
    if ($a['key']===$b['key']) {
        return achbotUnitFormatParts($a['key'],$a['value'].' → '.$b['value']);
    }
    return achbotUnitLabel($before,$field).' → '.achbotUnitLabel($after,$field);
}
/** Plan display can retain historical zero/unlimited and unknown semantics
 * without passing a storage quantity through floating-point presentation. */
function achbotPlanUnitDisplay(array $plan,string $field): array {
    $n=achbotUnitUnsigned($plan[achbotUnitColumn($field)]??null);
    return $n===null?['state'=>'unknown','display'=>'']:
        ($n===0?['state'=>'unlimited','display'=>'']:
            ['state'=>'finite','display'=>achbotUnitLabel(achbotUnitEncode($n,$field),$field)]);
}
