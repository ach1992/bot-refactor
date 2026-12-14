<?php
/** AChBot provider-neutral, read-only service observations and lifecycle policy. */
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Null/zero are unlimited; malformed/negative values never authorize a mutation. */
function achbotServiceNonnegative($value): ?int {
    if (is_int($value)) return $value>=0?$value:null;
    if (is_string($value) && preg_match('/^(?:0|[1-9][0-9]*)$/D',$value)===1 &&
        strlen($value)<=strlen((string)PHP_INT_MAX) &&
        (strlen($value)<strlen((string)PHP_INT_MAX) || strcmp($value,(string)PHP_INT_MAX)<=0))
        return (int)$value;
    return null;
}
function achbotServiceObservation($remote,string $username): array {
    $invalid=['verified'=>false,'status'=>'unknown','enabled'=>false,'expire'=>null,
        'quota'=>null,'used'=>null,'remaining'=>null];
    if ($username==='' || !is_object($remote) || !is_string($remote->username??null) ||
        $remote->username!==$username || !in_array($remote->status??null,
            ['active','disabled','expired','limited','on_hold'],true) ||
        !property_exists($remote,'expire') || !property_exists($remote,'data_limit') ||
        !property_exists($remote,'used_traffic')) return $invalid;
    $used=achbotServiceNonnegative($remote->used_traffic);
    $quota=$remote->data_limit===null?0:achbotServiceNonnegative($remote->data_limit);
    $expiry=$remote->expire===null?0:achbotServiceNonnegative($remote->expire);
    if ($used===null || $quota===null || $expiry===null) return $invalid;
    return ['verified'=>true,'status'=>$remote->status,'enabled'=>$remote->status==='active',
        'expire'=>$expiry===0?null:$expiry,'quota'=>$quota===0?null:$quota,
        'used'=>$used,'remaining'=>$quota===0?null:max(0,$quota-$used)];
}
function achbotServiceObserve(int $serverId,string $username): array {
    if ($serverId<=0 || $username==='') return achbotServiceObservation(null,$username);
    try {$remote=achbotProviderUser($serverId,$username,false);}
    catch (Throwable $error) {$remote=null;}
    return achbotServiceObservation($remote,$username);
}
/** A deletion deadline must be a canonical timestamp after this order existed. */
function achbotServiceGraceValid(array $order): bool {
    $created=achbotServiceNonnegative($order['date']??null);
    $deadline=achbotServiceNonnegative($order['notif']??null);
    return $created!==null && $created>0 && $deadline!==null && $deadline>$created;
}

/** Canonical nonnegative decimal settings and exact native-unit cutoffs.
 * The comparison of an integral remaining quantity with a positive fractional
 * cutoff is equivalent to remaining < ceil(cutoff). No float rounding, fixed
 * decimal precision or arbitrary plan-size cap. Zero has its own end-only meaning. */
function achbotAutoRenewThresholdInput(string $field,mixed $raw): ?array {
    require_once __DIR__.'/../Plans/Units.php';
    $scale=match($field){'hours'=>3600,'volume'=>achbotUnitScale('volume'),default=>null};
    if ($scale===null || !(is_string($raw)||is_int($raw))) return null;
    $text=str_replace("\u{066B}",'.',\AchBot\Presentation\Text\decimalDigits(trim((string)$raw)));
    if (preg_match('/\A([0-9]*)(?:\.([0-9]+))?\z/D',$text,$m)!==1 ||
        ($m[1]==='' && !isset($m[2]))) return null;
    $whole=ltrim($m[1],'0')?:'0';$fraction=rtrim($m[2]??'','0');
    $n=achbotUnitUnsigned($whole);
    if ($n===null || $n>intdiv(PHP_INT_MAX,$scale)) return null;
    $native=$n*$scale;
    $carry=0;$remainder=false;
    // Decimal multiplication from the least significant digit; each
    // intermediate product is bounded by 10*scale, not the input length.
    for ($i=strlen($fraction)-1;$i>=0;$i--) {
        $product=(ord($fraction[$i])-48)*$scale+$carry;
        $remainder=$remainder || $product%10!==0;
        $carry=intdiv($product,10);
    }
    $cutoff=$carry+($remainder?1:0);
    if ($cutoff>PHP_INT_MAX-$native) return null;
    return ['decimal'=>$whole.($fraction===''?'':'.'.$fraction),'native'=>$native+$cutoff];
}
function achbotAutoRenewThresholdValues(array $state): array {
    $hours=array_key_exists('autoRenewHours',$state)?$state['autoRenewHours']:'2';
    $volume=array_key_exists('autoRenewGiB',$state)?$state['autoRenewGiB']:'0.2';
    return ['hours'=>achbotAutoRenewThresholdInput('hours',$hours),
        'volume'=>achbotAutoRenewThresholdInput('volume',$volume)];
}
function achbotAutoRenewThresholds(array $state): ?array {
    $values=achbotAutoRenewThresholdValues($state);
    if ($values['hours']===null || $values['volume']===null) return null;
    return ['time_seconds'=>$values['hours']['native'],'volume_bytes'=>$values['volume']['native']];
}
/** Old funded quotes predate settings; retain their exact original defaults.
 * A malformed explicitly pinned policy is not an absent historical policy. */
function achbotAutoRenewQuoteThresholds(array $request): ?array {
    $auto=$request['policy']['automatic_renewal']??null;
    if (!is_array($auto)) return null;
    if (!array_key_exists('thresholds',$auto)) return achbotAutoRenewThresholds([]);
    $p=$auto['thresholds'];
    return is_array($p) && is_int($p['time_seconds']??null) && $p['time_seconds']>=0 &&
        is_int($p['volume_bytes']??null) && $p['volume_bytes']>=0?$p:null;
}
/** The numeric boundary owner is shared by ordinary scheduling and
 * exact-subscription commercial facts. Null dimensions are unlimited;
 * a null projection means that the observation cannot establish boundaries. */
function achbotServiceBoundaries(array $observation,int $now): ?array {
    if (($observation['verified']??false)!==true ||
        !in_array($observation['status']??null,['active','expired','limited'],true)) return null;
    $expiry=$observation['expire']??null;$remaining=$observation['remaining']??null;
    if (!array_key_exists('expire',$observation) || !array_key_exists('remaining',$observation) ||
        ($expiry!==null && (!is_int($expiry) || $expiry<=0)) ||
        ($remaining!==null && (!is_int($remaining) || $remaining<0))) return null;
    return ['expiry'=>$expiry,'remaining_time'=>$expiry===null?null:max(0,$expiry-$now),
        'remaining_volume'=>$remaining,'ended_time'=>$expiry!==null&&$expiry<=$now,
        'ended_volume'=>$remaining!==null&&$remaining===0];
}

/** Read-only facts for one authenticated, identity-pinned subject.
 * The caller must prove that the observation belongs to that exact
 * current owner/reference/incarnation. Never construct it from a plan or
 * orders_list.expire_date. A missing measurement is distinct from unlimited.
 * Time percentage stays unknown without verified current-cycle evidence.
 * An expired/limited status with inconsistent positive boundaries cannot
 * establish that the subscription is still before its end. */
function achbotServiceEntitlementFacts(array $observation,int $now,?array $cycle=null): array {
    $unknown=['ended'=>null,'time_unlimited'=>null,'volume_unlimited'=>null,
        'remaining_time'=>null,'remaining_volume'=>null,'time_ratio'=>null,'volume_ratio'=>null];
    if ($now<=0 || ($b=achbotServiceBoundaries($observation,$now))===null) return $unknown;
    $quota=$observation['quota']??null;$used=$observation['used']??null;
    if (!array_key_exists('quota',$observation) || !is_int($used) || $used<0 ||
        ($quota!==null && (!is_int($quota) || $quota<=0)) ||
        ($quota===null && $b['remaining_volume']!==null) ||
        ($quota!==null && $b['remaining_volume']!==max(0,$quota-$used))) return $unknown;
    $ended=$b['ended_time']||$b['ended_volume'];$timeRatio=null;
    if ($cycle!==null && is_int($cycle['start']??null) && $cycle['start']>0 &&
        $cycle['start']<=$now && is_int($cycle['end']??null) && $cycle['end']>$cycle['start'] &&
        $cycle['end']===$b['expiry'] && is_int($b['remaining_time']) &&
        $b['remaining_time']<=$cycle['end']-$cycle['start'])
        $timeRatio=[$b['remaining_time'],$cycle['end']-$cycle['start']];
    return ['ended'=>$ended?true:($observation['status']==='active'?false:null),
        'time_unlimited'=>$b['expiry']===null,'volume_unlimited'=>$quota===null,
        'remaining_time'=>$b['remaining_time'],'remaining_volume'=>$b['remaining_volume'],
        'time_ratio'=>$timeRatio,'volume_ratio'=>$quota===null?null:[$b['remaining_volume'],$quota]];
}

/** Exact comparison of a finite remaining/entitlement ratio to a whole
 * percentage. Do not round the observed fraction before comparison.
 * The existing percentage arithmetic avoids a wide multiplication. */
function achbotServiceRemainingPercentCompare(?array $ratio,int $percent): ?int {
    if ($percent<0 || $percent>100) throw new InvalidArgumentException('service_percentage_invalid');
    if ($ratio===null) return null;
    if (!array_is_list($ratio) || count($ratio)!==2 || !is_int($ratio[0]) || !is_int($ratio[1]) ||
        $ratio[0]<0 || $ratio[1]<=0 || $ratio[0]>$ratio[1]) return null;
    require_once __DIR__.'/../Purchase/AgentPricing.php';
    [$remaining,$total]=$ratio;
    $floor=achbotPercentageAmount($total,$percent);
    return ($remaining<=>$floor) ?: ((($total%100)*$percent)%100===0?0:-1);
}

/** Warning and expiry/grace rules are independent of renewal thresholds.
 * Preserve the existing scheduler/deletion policy: only numeric due
 * boundaries authorize a command, never an ambiguous status alone. */
function achbotServiceLifecycle(array $observation,int $now,?array $thresholds=null): array {
    $out=['warning'=>'','renew'=>false,'ended'=>false];
    if (($b=achbotServiceBoundaries($observation,$now))===null) return $out;
    $expiry=$b['expiry'];$remaining=$b['remaining_volume'];
    $endedTime=$b['ended_time'];$endedQuota=$b['ended_volume'];
    $out['ended']=$endedTime || $endedQuota;
    if ($expiry!==null && $expiry<$now+129600) $out['warning']='time';
    elseif ($remaining!==null && $remaining<0.5*1073741824) $out['warning']='quota';
    $thresholds??=achbotAutoRenewThresholds([]);
    $seconds=$thresholds['time_seconds'];$bytes=$thresholds['volume_bytes'];
    $out['renew']=($expiry!==null && ($endedTime || ($seconds>0 && $expiry-$now<$seconds))) ||
        ($remaining!==null && ($endedQuota || ($bytes>0 && $remaining<$bytes)));
    return $out;
}
