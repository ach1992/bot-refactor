<?php
/**
 * AchBot presentation helpers. No bootstrap, database or network effects.
 * Legacy coercions, strings and edge behavior are intentional in V1.
 */
namespace AchBot\Presentation\Text;

/** Normalize equivalent decimal digits at numeric input boundaries only. */
function decimalDigits(string $value): string {
    return strtr($value,array_combine(
        preg_split('//u',"\u{06F0}\u{06F1}\u{06F2}\u{06F3}\u{06F4}\u{06F5}\u{06F6}\u{06F7}\u{06F8}\u{06F9}\u{0660}\u{0661}\u{0662}\u{0663}\u{0664}\u{0665}\u{0666}\u{0667}\u{0668}\u{0669}",-1,PREG_SPLIT_NO_EMPTY),
        str_split('01234567890123456789')));
}

/** Group an exact integer without converting BIGINT to float. */
function groupedInteger(int $value): string {
    return preg_replace('/\B(?=(?:[0-9]{3})+(?![0-9]))/',',',(string)$value);
}

/** Isolate a generated LTR display run inside Persian/RTL text.
 * Do not pass stored strings or transport identifiers through this helper. */
function isolateLtr(string $value): string {
    return "\u{2066}".$value."\u{2069}";
}

/** A copied numeric list can include the exact paired presentation marks
 * above. Remove only complete isolated numeric runs at token boundaries;
 * never delete an arbitrary control inside an identifier or join digits. */
function copiedNumericRuns(string $value): string {
    return preg_replace('/(?<![^\s,\x{060C}])\x{2066}([0-9]+(?:[ \t,\x{060C}]+[0-9]+)*)\x{2069}(?![^\s,\x{060C}])/u','$1',$value)??$value;
}

/** Stable reference presentation: keep the numeric identity when shortening
 * a display title. Width is a presentation budget only, never a stored limit. */
function namedReference(int $id,string $title,?int $width=null): string {
    $prefix='#'.$id.' — ';
    if ($width!==null) $title=mb_strimwidth($title,0,max(0,$width-mb_strwidth($prefix,'UTF-8')),'…','UTF-8');
    return $prefix.$title;
}

/** Format data at its text sink; never use this for native URL/button values. */
function destinationText($value,?string $parseMode=null): string {
    $text=(string)$value;
    if (strtolower($parseMode??'')==='html')
        return htmlspecialchars($text,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
    return $text;
}
/** Three-argument legacy callers retain their historical sequential behavior.
 * Current presentation callers supply exact template modes and substitute once. */
function replacePlaceholders(array $mainValues, array $botState, $userId = '', ?array $parseModes = null) {
    $placeholders = [
        'SUPPORTID'   => $botState['supportID']   ?? '',
        'LOCKCHANNEL' => $botState['lockChannel'] ?? '',
        'userid'      => (string)$userId,
    ];

    foreach ($mainValues as $key => $value) {
        if (is_string($value)) {

            if ($parseModes===null) {
                foreach ($placeholders as $placeholder => $replacement)
                    $value = str_replace($placeholder, $replacement, $value);
            } else {
                $mode=$parseModes[$key]??null;
                $replacements=[];
                foreach ($placeholders as $placeholder=>$replacement)
                    $replacements[$placeholder]=destinationText($replacement,$mode);
                // A URL containing another placeholder word is still literal data.
                $value=strtr($value,$replacements);
            }
            $mainValues[$key] = $value;
        }
        elseif (is_array($value)) {
            $mainValues[$key] = replacePlaceholders($value, $botState, $userId, $parseModes);
        }
    }

    return $mainValues;
}

/** A display destination is never fetched; reject credentials and unsafe URL schemes. */
function destinationUrl($value): string {
    if (!is_string($value)) return '';
    $value=trim($value);
    if ($value==='' || strlen($value)>1000 || preg_match('/[\\x00-\\x20\\x7f]/',$value)) return '';
    if (preg_match('/^@?([A-Za-z][A-Za-z0-9_]{0,63})$/D',$value,$m)) return 'https://t.me/'.$m[1];
    if (str_starts_with(strtolower($value),'t.me/')) $value='https://'.$value;
    $parts=parse_url($value);
    if (!$parts || !in_array(strtolower($parts['scheme']??''),['http','https'],true) ||
        empty($parts['host']) || isset($parts['user']) || isset($parts['pass']) ||
        filter_var($value,FILTER_VALIDATE_URL)===false) return '';
    return $value;
}
/** The configured bot identity is authoritative for invite links; never fetch it on a webhook. */
function inviteStartLink($configuredUsername, $userId): string {
    if (!is_string($configuredUsername) || (!is_int($userId) && !is_string($userId))) return '';
    $name=trim($configuredUsername);
    if (str_starts_with($name,'@')) $name=substr($name,1);
    if (preg_match('/\A[A-Za-z][A-Za-z0-9_]{4,31}\z/D',$name)!==1 ||
        preg_match('/\A[1-9][0-9]{0,19}\z/D',(string)$userId)!==1) return '';
    return 't.me/'.$name.'?start='.$userId;
}
function supportUrl(array $botState, string $fallback = '') {
    return destinationUrl($botState['supportID']??'') ?: $fallback;
}
function configuredDestination(array $botState,string $field,bool $supportFallback=false): string {
    // A missing destination inherits the legacy contact; an explicit value
    // (including a clear or invalid value) owns its own visibility.
    if (array_key_exists($field,$botState)) return destinationUrl($botState[$field]);
    return $supportFallback?supportUrl($botState):'';
}

/** Membership keeps its chat ID; a separate public invite destination is display-only. */
function lockChannelJoinUrl(array $botState,string $legacyJoinLink=''): string {
    $explicit=destinationUrl($botState['lockChannelJoinUrl']??'');
    if ($explicit!=='') return $explicit;
    $channel=is_string($botState['lockChannel']??null)?trim($botState['lockChannel']):'';
    if (preg_match('/^\+[A-Za-z0-9_-]+$/D',$channel)) return 'https://t.me/'.$channel;
    // Numeric IDs identify membership chats and are never public usernames.
    $public=preg_match('/^-?[0-9]+$/D',$channel)?'':destinationUrl($channel);
    return $public!==''?$public:destinationUrl($legacyJoinLink);
}

/**
 * Display-only allowance classification. Callers explicitly opt in to a known
 * zero/NULL unlimited sentinel; remaining quota uses the default finite zero.
 * This helper never authorizes account creation, charging or provider writes.
 */
function serviceAllowanceState($value,bool $zeroMeansUnlimited=false,
    bool $nullMeansUnlimited=false): array {
    $unknown=['state'=>'unknown','display'=>''];
    if ($value===null) return $nullMeansUnlimited?['state'=>'unlimited','display'=>'']:$unknown;
    if (!is_int($value) && !is_float($value) && !is_string($value)) return $unknown;
    if (is_float($value) && !is_finite($value)) return $unknown;
    $raw=(string)$value;
    if (strlen($raw)>32 || preg_match('/^(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$/D',$raw)!==1 ||
        !is_finite((float)$raw)) return $unknown;
    $display=str_contains($raw,'.')?rtrim(rtrim($raw,'0'),'.'):$raw;
    if ($display==='0' && $zeroMeansUnlimited) return ['state'=>'unlimited','display'=>''];
    return ['state'=>'finite','display'=>$display];
}

/** A recorded expiry has its own explicit sentinel, never epoch/negative coercion. */
function serviceExpiryLabel($value,callable $format,string $unlimited,string $unknown,
    bool $zeroMeansUnlimited=false,bool $nullMeansUnlimited=false): string {
    if ($value===null) return $nullMeansUnlimited?$unlimited:$unknown;
    if (!is_int($value) && !is_string($value)) return $unknown;
    $raw=(string)$value;
    if (strlen($raw)>10 || preg_match('/^(?:0|[1-9][0-9]*)$/D',$raw)!==1 ||
        (int)$raw>2147483647) return $unknown;
    if ($raw==='0') return $zeroMeansUnlimited?$unlimited:$unknown;
    try {
        $formatted=$format((int)$raw);
        return is_string($formatted) && $formatted!==''?$formatted:$unknown;
    } catch (\Throwable $error) {return $unknown;}
}
