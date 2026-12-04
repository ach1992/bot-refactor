<?php
declare(strict_types=1);

namespace AchBot\Presentation\Statistics;

/** The three approved admin overviews share a native Rich block projection.
 * Query/role ownership stays with the existing statistics routes.
 * Only static metric groups opt into removing their leading emoji; dynamic
 * server and plan names are literal data, never transformed or auto-linked.
 */
function overview(string $title,array $lines,array $actions,string $view,int $page): array {
    $groups=[['heading'=>'','collapsed'=>false,'plain_metrics'=>false,'rows'=>[]]];
    foreach ($lines as $line) {
        if (isset($line['heading'])) {
            $groups[]=$line+['rows'=>[]];
        } else {
            $groups[array_key_last($groups)]['rows'][]=$line;
        }
    }

    // The actual Bot API Rich limits count UTF-8 characters in the text
    // and blocks including table rows, nested tables and details.
    // https://core.telegram.org/bots/api#rich-message-limits
    // Each page repeats the title, section heading and table header. Never
    // split a fact across cells/pages or truncate operator-authored names.
    $length=static function(string $value): int {
        $count=preg_match_all('/./us',$value);
        if ($count===false) throw new \UnexpectedValueException('statistics_invalid_utf8');
        return $count;
    };
    $valueHeader=\achbotMessage('admin_settings.config.stats.value');
    $metricHeader=\achbotMessage('admin_settings.config.stats.metric');
    $empty=\achbotMessage('admin_settings.config.stats.empty');
    $titleBlock=['type'=>'heading','size'=>1,'text'=>$title];
    $titleLength=$length($title);
    // Use native blocks rather than a second HTML parser: actual QA
    // readback of long, valid HTML tables lost rows despite a successful
    // ACK. Identical structured tables returned every cell at both limits.
    // RichText strings are literal; HTML-escaping would change stored names.
    $cell=static fn($text,bool $header=false): array=>
        ['text'=>$text,'align'=>'center']+($header?['is_header'=>true]:[]);
    $header=[$cell($valueHeader,true),$cell($metricHeader,true)];
    $table=static fn(array $rows): array=>['type'=>'table','is_bordered'=>true,
        'is_striped'=>true,'is_compact'=>true,'cells'=>array_merge([$header],$rows)];
    $append=static function(array &$body,array $group,array $content): void {
        if ($group['collapsed']) {
            $body[]=['type'=>'details','summary'=>$group['heading'],'blocks'=>[$content]];
        } else {
            if ($group['heading']!=='') $body[]=['type'=>'heading','size'=>3,'text'=>$group['heading']];
            $body[]=$content;
        }
    };
    $pages=[];$body=[];$chars=$titleLength;$blocks=1;
    $flush=static function() use(&$pages,&$body,&$chars,&$blocks,$titleLength,$titleBlock): void {
        if ($body) $pages[]=array_merge([$titleBlock],$body);
        $body=[];$chars=$titleLength;$blocks=1;
    };
    $fits=static fn(int $text,int $units): bool=>$text<=32768 && $units<=500;
    if (!$fits($chars,$blocks)) throw new \LengthException('statistics_title_exceeds_rich_message_limit');

    foreach ($groups as $group) {
        $heading=$group['heading'];
        $headingBlocks=$heading===''?0:1;
        $headingChars=$length($heading);
        if (!$group['rows']) {
            if ($heading==='') continue;
            $extraChars=$headingChars+$length($empty);
            $extraBlocks=$headingBlocks+1;
            if (!$fits($chars+$extraChars,$blocks+$extraBlocks)) $flush();
            if (!$fits($chars+$extraChars,$blocks+$extraBlocks))
                throw new \LengthException('statistics_empty_group_exceeds_rich_message_limit');
            $append($body,$group,['type'=>'paragraph','text'=>$empty]);
            $chars+=$extraChars;$blocks+=$extraBlocks;
            continue;
        }
        $headerChars=$headingChars+$length($valueHeader)+$length($metricHeader);
        $headerBlocks=$headingBlocks+2; // table and its header row
        $rows=[];
        foreach ($group['rows'] as [$label,$value]) {
            if ($group['plain_metrics']) {
                $label=preg_replace('/^(?:\p{Extended_Pictographic}[\x{FE0F}\x{FE0E}]?(?:\x{200D}\p{Extended_Pictographic}[\x{FE0F}\x{FE0E}]?)*)\s*/u','',$label);
                if ($label===null) throw new \UnexpectedValueException('statistics_invalid_metric_label');
            }
            $rowChars=$length($label)+$length($value);
            $extraChars=$rowChars+(!$rows?$headerChars:0);
            $extraBlocks=1+(!$rows?$headerBlocks:0);
            if (!$fits($chars+$extraChars,$blocks+$extraBlocks)) {
                if ($rows) {
                    $append($body,$group,$table($rows));
                    $rows=[];
                }
                $flush();
                $extraChars=$headerChars+$rowChars;
                $extraBlocks=$headerBlocks+1;
                // Current stored server/plan names are bounded by the schema;
                // an invalid oversized catalog/row must fail, not lose facts.
                if (!$fits($chars+$extraChars,$blocks+$extraBlocks))
                    throw new \LengthException('statistics_fact_exceeds_rich_message_limit');
            }
            $chars+=$extraChars;$blocks+=$extraBlocks;
            $rows[]=[$cell(['type'=>'bold','text'=>$value]),$cell($label)];
        }
        $append($body,$group,$table($rows));
    }
    $flush();
    if (!$pages) $pages=[[$titleBlock]];
    $current=max(0,min($page,count($pages)-1));
    $nav=[];
    if ($current>0) $nav[]=['text'=>\achbotMessage('purchase.catalogue.previous_page'),'callback_data'=>$view.'_p'.($current-1)];
    if ($current+1<count($pages)) $nav[]=['text'=>\achbotMessage('purchase.catalogue.next_page'),'callback_data'=>$view.'_p'.($current+1)];
    if ($nav) array_unshift($actions,$nav);
    return [
        'body'=>['blocks'=>$pages[$current],'is_rtl'=>true,'skip_entity_detection'=>true],
        'keyboard'=>json_encode(['inline_keyboard'=>$actions],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR),
    ];
}
