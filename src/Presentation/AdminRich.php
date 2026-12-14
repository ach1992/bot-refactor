<?php
declare(strict_types=1);

namespace AchBot\Presentation\AdminRich;

if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../../messages/loader.php';
require_once __DIR__.'/Text.php';

/** Shared literal, native staff presentation primitives. No business, query
 * or navigation ownership; structured RichText is never interpreted as HTML. */
function heading(string|array $text,int $size=3): array {
    return ['type'=>'heading','size'=>$size,'text'=>$text];
}
function paragraph(string|array $text): array {return ['type'=>'paragraph','text'=>$text];}
function cell(string|array $text,bool $header=false,string $align='center'): array {
    return ['text'=>$text,'align'=>$align,'valign'=>'middle']+($header?['is_header'=>true]:[]);
}
function table(array $headers,array $rows,array $align=[]): array {
    $cells=[array_map(static fn($h)=>cell((string)$h,true),$headers)];
    foreach ($rows as $row) {
        $line=[];
        foreach (array_values($row) as $i=>$value)
            $line[]=cell(is_array($value)?$value:(string)$value,false,$align[$i]??'center');
        if (count($line)!==count($headers)) throw new \LogicException('admin_rich_table_columns');
        $cells[]=$line;
    }
    return ['type'=>'table','is_bordered'=>true,'is_striped'=>true,'is_compact'=>true,'cells'=>$cells];
}
function document(array $blocks): array {
    return ['blocks'=>$blocks,'is_rtl'=>true,'skip_entity_detection'=>true];
}
/** Finite display vocabulary; every copy key remains source-auditable. */
function label(string $key): string {
    return match($key) {
        'value'=>\achbotMessage('admin_rich.value'),
        'metric'=>\achbotMessage('admin_rich.metric'),
        'id'=>\achbotMessage('admin_rich.id'),
        'customer_id'=>\achbotMessage('admin_rich.customer_id'),
        'status'=>\achbotMessage('admin_rich.status'),
        'condition'=>\achbotMessage('admin_rich.condition'),
        'path'=>\achbotMessage('admin_rich.path'),
        'availability'=>\achbotMessage('admin_rich.availability'),
        'method'=>\achbotMessage('admin_rich.method'),
        'last_ids'=>\achbotMessage('admin_rich.last_ids'),
        'selected_count'=>\achbotMessage('admin_rich.selected_count'),
        'all_conditions'=>\achbotMessage('admin_rich.all_conditions'),
        'any_condition'=>\achbotMessage('admin_rich.any_condition'),
        'wallet'=>\achbotMessage('admin_rich.wallet'),
        'subscriptions'=>\achbotMessage('admin_rich.subscriptions'),
        'paid'=>\achbotMessage('admin_rich.paid'),
        'agent_since'=>\achbotMessage('admin_rich.agent_since'),
        'plan'=>\achbotMessage('admin_rich.plan'),
        'request_date'=>\achbotMessage('admin_rich.request_date'),
        'date'=>\achbotMessage('admin_rich.date'),
        'category'=>\achbotMessage('admin_rich.category'),
        'days'=>\achbotMessage('admin_rich.days'),
        'automatic'=>\achbotMessage('admin_rich.automatic'),
        'table'=>\achbotMessage('admin_rich.table'),
        'estimated_rows'=>\achbotMessage('admin_rich.estimated_rows'),
        'size'=>\achbotMessage('admin_rich.size'),
        'cutoff'=>\achbotMessage('admin_rich.cutoff'),
        'preview'=>\achbotMessage('admin_rich.preview'),
        'result'=>\achbotMessage('admin_rich.result'),
        'eligible'=>\achbotMessage('admin_rich.eligible'),
        'excluded'=>\achbotMessage('admin_rich.excluded'),
        'blocked'=>\achbotMessage('admin_rich.blocked'),
        'logical_bytes'=>\achbotMessage('admin_rich.logical_bytes'),
        'estimated_logical_bytes'=>\achbotMessage('admin_rich.estimated_logical_bytes'),
        'processed'=>\achbotMessage('admin_rich.processed'),
        'quota'=>\achbotMessage('admin_rich.quota'),
        'remaining'=>\achbotMessage('admin_rich.remaining'),
        'available'=>\achbotMessage('admin_rich.available'),
        'user_limit'=>\achbotMessage('admin_rich.user_limit'),
        'held'=>\achbotMessage('admin_rich.held'),
        'consumed'=>\achbotMessage('admin_rich.consumed'),
        'released'=>\achbotMessage('admin_rich.released'),
        'restored'=>\achbotMessage('admin_rich.restored'),
        'execution'=>\achbotMessage('admin_rich.execution'),
        'funded'=>\achbotMessage('admin_rich.funded'),
        'unique'=>\achbotMessage('admin_rich.unique'),
        'completed'=>\achbotMessage('admin_rich.completed'),
        'recorded'=>\achbotMessage('admin_rich.recorded'),
        'acknowledged'=>\achbotMessage('admin_rich.acknowledged'),
        'financial'=>\achbotMessage('admin_rich.financial'),
        'base'=>\achbotMessage('admin_rich.base'),
        'saving'=>\achbotMessage('admin_rich.saving'),
        'refunded'=>\achbotMessage('admin_rich.refunded'),
        'net'=>\achbotMessage('admin_rich.net'),
        'benefits'=>\achbotMessage('admin_rich.benefits'),
        'volume'=>\achbotMessage('admin_rich.volume'),
        'benefit_days'=>\achbotMessage('admin_rich.benefit_days'),
        'recorded_volume'=>\achbotMessage('admin_rich.recorded_volume'),
        'recorded_days'=>\achbotMessage('admin_rich.recorded_days'),
        'evidence'=>\achbotMessage('admin_rich.evidence'),
        'unknown'=>\achbotMessage('admin_rich.unknown'),
        'audience_unknown'=>\achbotMessage('admin_rich.audience_unknown'),
        'principal'=>\achbotMessage('admin_rich.principal'),
        'paid_count'=>\achbotMessage('admin_rich.paid_count'),
        'bonus'=>\achbotMessage('admin_rich.bonus'),
        'reward_credited'=>\achbotMessage('admin_rich.reward_credited'),
        'partial_reward_operations'=>\achbotMessage('admin_rich.partial_reward_operations'),
        'promised_bonus'=>\achbotMessage('admin_rich.promised_bonus'),
        'pending_bonus'=>\achbotMessage('admin_rich.pending_bonus'),
        'pending_reward'=>\achbotMessage('admin_rich.pending_reward'),
        'gift_redemptions'=>\achbotMessage('admin_rich.gift_redemptions'),
        'recipient_unique'=>\achbotMessage('admin_rich.recipient_unique'),
        'delivery'=>\achbotMessage('admin_rich.delivery'),
        'total_recipients'=>\achbotMessage('admin_rich.total_recipients'),
        'telegram_ack'=>\achbotMessage('admin_rich.telegram_ack'),
        'pending'=>\achbotMessage('admin_rich.pending'),
        'sending'=>\achbotMessage('admin_rich.sending'),
        'deferred'=>\achbotMessage('admin_rich.deferred'),
        'rejected'=>\achbotMessage('admin_rich.rejected'),
        'delivery_unknown'=>\achbotMessage('admin_rich.delivery_unknown'),
        'skipped'=>\achbotMessage('admin_rich.skipped'),
        'cancelled'=>\achbotMessage('admin_rich.cancelled'),
        'tracking'=>\achbotMessage('admin_rich.tracking'),
        'tracked_ack'=>\achbotMessage('admin_rich.tracked_ack'),
        'unique_entry'=>\achbotMessage('admin_rich.unique_entry'),
        'entry_rate'=>\achbotMessage('admin_rich.entry_rate'),
        'funded_rate'=>\achbotMessage('admin_rich.funded_rate'),
        'admitted'=>\achbotMessage('admin_rich.admitted'),
        'unique_funded'=>\achbotMessage('admin_rich.unique_funded'),
        'paid_orders'=>\achbotMessage('admin_rich.paid_orders'),
        'zero_orders'=>\achbotMessage('admin_rich.zero_orders'),
        'unique_completed'=>\achbotMessage('admin_rich.unique_completed'),
        'financial_unknown'=>\achbotMessage('admin_rich.financial_unknown'),
        'scope'=>\achbotMessage('admin_rich.scope'),
        'jobs'=>\achbotMessage('admin_rich.jobs'),
        'recipients'=>\achbotMessage('admin_rich.recipients'),
        'messages'=>\achbotMessage('admin_rich.messages'),
        'blocked_jobs'=>\achbotMessage('admin_rich.blocked_jobs'),
        'empty_jobs'=>\achbotMessage('admin_rich.empty_jobs'),
        'estimated_size'=>\achbotMessage('admin_rich.estimated_size'),
        'pinned'=>\achbotMessage('admin_rich.pinned'),
        'pin_unknown'=>\achbotMessage('admin_rich.pin_unknown'),
        'title'=>\achbotMessage('admin_rich.title'),
        'type'=>\achbotMessage('admin_rich.type'),
        'audience'=>\achbotMessage('admin_rich.audience'),
        'sent'=>\achbotMessage('admin_rich.sent'),
        'last_processed'=>\achbotMessage('admin_rich.last_processed'),
        'amount'=>\achbotMessage('admin_rich.amount'),
        'operation'=>\achbotMessage('admin_rich.operation'),
        'reference'=>\achbotMessage('admin_rich.reference'),
        'error'=>\achbotMessage('admin_rich.error'),
        'updated'=>\achbotMessage('admin_rich.updated'),
        'active_paths'=>\achbotMessage('admin_rich.active_paths'),
        'payment_count'=>\achbotMessage('admin_rich.payment_count'),
        'payment_constraint_logic'=>\achbotMessage('admin_rich.payment_constraint_logic'),
        'payment_access_logic'=>\achbotMessage('admin_rich.payment_access_logic'),
        'promotion_report_title'=>\achbotMessage('admin_rich.promotion_report_title'),
        'wallet_report_title'=>\achbotMessage('admin_rich.wallet_report_title'),
        'gift_report_title'=>\achbotMessage('admin_rich.gift_report_title'),
        'promotion_report_note'=>\achbotMessage('admin_rich.promotion_report_note'),
        'delivery_note'=>\achbotMessage('admin_rich.delivery_note'),
        'conversion_note'=>\achbotMessage('admin_rich.conversion_note'),
        'cleanup_note'=>\achbotMessage('admin_rich.cleanup_note'),
        'logical_size_note'=>\achbotMessage('admin_rich.logical_size_note'),
        'storage_request'=>\achbotMessage('admin_rich.storage_request'),
        'registered_tehran'=>\achbotMessage('admin_rich.registered_tehran'),
        'mode'=>\achbotMessage('admin_rich.mode'),
        'removed_records'=>\achbotMessage('admin_rich.removed_records'),
        'excluded_broadcasts'=>\achbotMessage('admin_rich.excluded_broadcasts'),
        'blocked_broadcasts'=>\achbotMessage('admin_rich.blocked_broadcasts'),
        'storage_inventory'=>\achbotMessage('admin_rich.storage_inventory'),
        'storage_history'=>\achbotMessage('admin_rich.storage_history'),
        'storage_policy'=>\achbotMessage('admin_rich.storage_policy'),
        'next_occurrence'=>\achbotMessage('admin_rich.next_occurrence'),
        'skipped_occurrences'=>\achbotMessage('admin_rich.skipped_occurrences'),
        'pin_count'=>\achbotMessage('admin_rich.pin_count'),
        'deleted_count'=>\achbotMessage('admin_rich.deleted_count'),
        'service_case'=>\achbotMessage('admin_rich.service_case'),
        'order'=>\achbotMessage('admin_rich.order'),
        'subscription'=>\achbotMessage('admin_rich.subscription'),
        'case_identity'=>\achbotMessage('admin_rich.case_identity'),
        'case_provider'=>\achbotMessage('admin_rich.case_provider'),
        'case_status'=>\achbotMessage('admin_rich.case_status'),
        'filter_guide_title'=>\achbotMessage('admin_rich.filter_guide_title'),
        'filter_guide_intro'=>\achbotMessage('admin_rich.filter_guide_intro'),
        'filter_guide_last'=>\achbotMessage('admin_rich.filter_guide_last'),
        'filter_guide_route'=>\achbotMessage('admin_rich.filter_guide_route'),
        'filter_guide_server'=>\achbotMessage('admin_rich.filter_guide_server'),
        'filter_guide_plan'=>\achbotMessage('admin_rich.filter_guide_plan'),
        'filter_guide_audience'=>\achbotMessage('admin_rich.filter_guide_audience'),
        'filter_guide_routes'=>\achbotMessage('admin_rich.filter_guide_routes'),
        'filter_guide_audiences'=>\achbotMessage('admin_rich.filter_guide_audiences'),
        'filter_guide_audience_special'=>\achbotMessage('admin_rich.filter_guide_audience_special'),
        'filter_guide_reset'=>\achbotMessage('admin_rich.filter_guide_reset'),
        'case_table_note'=>\achbotMessage('admin_rich.case_table_note'),
        default=>throw new \LogicException('admin_rich_unknown_label')
    };
}
function facts(array $rows,string $labelAlign='center'): array {
    $result=table([label('value'),label('metric')],
        array_map(static fn($r)=>[(string)$r[1],(string)$r[0]],$rows),['center',$labelAlign]);
    foreach (array_values($rows) as $i=>$r)
        if (isset($r[2])) $result['cells'][$i+1][0]['align']=$r[2];
    return $result;
}
function notice(string|array $body,string $text,bool $prepend=true): string|array {
    if (is_string($body)) return $prepend?$text."\n\n".$body:$body."\n\n".$text;
    if ($prepend) array_unshift($body['blocks'],paragraph($text));
    else $body['blocks'][]=paragraph($text);
    return $body;
}
/** For bot-owned HTML catalog templates only (use escaped substitutions).
 * Dynamic values passed directly to native blocks need no HTML conversion. */
function catalogLiteral(string $html): string {
    return html_entity_decode(strip_tags($html),ENT_QUOTES|ENT_HTML5,'UTF-8');
}
/** Bot API's text budget counts Unicode characters, not bytes. */
function length(string $value): int {
    $count=preg_match_all('/./us',$value);
    if ($count===false) throw new \UnexpectedValueException('admin_rich_invalid_utf8');
    return $count;
}
/** The native budget is shared by structured report projections. Count
 * Unicode code points and table rows, not bytes or legacy text chunks.
 * https://core.telegram.org/bots/api#rich-message-limits */
function fits(int $chars,int $blocks): bool {
    return $chars<=32768 && $blocks<=500;
}
function textLength(string|array $text): int {
    if (is_string($text)) return length($text);
    if (array_is_list($text)) return array_sum(array_map(__NAMESPACE__.'\\textLength',$text));
    return textLength($text['text']);
}
/** Cost of the native block types owned by this presenter. */
function cost(array $blocks): array {
    $chars=0;$units=0;
    foreach ($blocks as $block) {
        $units++;
        switch ($block['type']) {
            case 'table':
                foreach ($block['cells'] as $row) {
                    $units++;
                    foreach ($row as $cell) $chars+=textLength($cell['text']);
                }
                break;
            case 'details':
                [$nestedChars,$nestedUnits]=cost($block['blocks']);
                $chars+=textLength($block['summary'])+$nestedChars;$units+=$nestedUnits;
                break;
            case 'paragraph':
            case 'heading':
                $chars+=textLength($block['text']);break;
            default: throw new \LogicException('admin_rich_unknown_cost');
        }
    }
    return [$chars,$units];
}
/** Keep date and clock on separate visual lines inside RTL cells. No
 * timezone conversion, date parsing, or alteration of other literals. */
function dateTime(string $value): string {
    return preg_replace('/\A([0-9]{4}-[0-9]{2}-[0-9]{2}) ([0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?)\z/D',"$1\n$2",$value)??$value;
}
/** Reserve the longest possible PHP integer page indicator, not a page cap. */
function pageIndicatorReserve(): array {
    return paragraph(\achbotMessage('phone_admin.page',['page'=>PHP_INT_MAX,'pages'=>PHP_INT_MAX]));
}
/** A stable condition coordinate and visual nesting without consuming
 * Telegram's native block nesting depth or changing any stored tree. */
function conditionIndent(string $prefix): string {
    return str_repeat("\u{2002}",max(0,substr_count($prefix,'. ')-1));
}
function conditionPrefix(string $prefix): string {
    $coordinate=trim(str_replace('. ','.',trim($prefix)),'. ');
    return $coordinate===''?'':conditionIndent($prefix).
        \AchBot\Presentation\Text\isolateLtr($coordinate).' — ';
}
/** Pack ordered sections of paragraph facts into actual native capacity.
 * Repeat section and item context only on continuation. A whole line that
 * fits on a fresh page is never split to fill the previous page. An
 * exceptionally long literal is continued losslessly, with context.
 * Frame accounts for the surrounding caller-owned page chrome. */
function textPages(array $sections,array $frame=[]): array {
    [$frameChars,$frameUnits]=cost($frame);
    $pages=[];$page=[];$chars=$frameChars;$units=$frameUnits;
    $flush=static function() use(&$pages,&$page,&$chars,&$units,$frameChars,$frameUnits):void {
        if ($page) $pages[]=$page;
        $page=[];$chars=$frameChars;$units=$frameUnits;
    };
    $append=static function(array $blocks) use(&$page,&$chars,&$units):void {
        [$c,$u]=cost($blocks);array_push($page,...$blocks);$chars+=$c;$units+=$u;
    };
    foreach ($sections as $section) {
        $sectionIntro=$section['intro'];$sectionPlaced=false;
        foreach ($section['items'] as $item) {
            $itemIntro=$item['intro'];$itemPlaced=false;
            $context=array_merge($sectionIntro,$itemIntro);
            [$contextChars,$contextUnits]=cost($context);
            // An already structured, bounded item (for example a scalar
            // fact table) shares the same page budget and continuation context.
            if (isset($item['blocks'])) {
                $intro=array_merge($sectionPlaced?[]:$sectionIntro,$itemIntro);
                [$c,$u]=cost(array_merge($intro,$item['blocks']));
                if (!fits($chars+$c,$units+$u) && $page) {
                    $flush();$sectionPlaced=false;
                    $intro=$context;
                    [$c,$u]=cost(array_merge($intro,$item['blocks']));
                }
                if (!fits($chars+$c,$units+$u))
                    throw new \LengthException('admin_rich_context_exceeds_native_limit');
                $append(array_merge($intro,$item['blocks']));$sectionPlaced=true;
                continue;
            }
            $lines=$item['lines'];
            if (!$lines) $lines=[''];
            foreach ($lines as $line) {
                do {
                    $intro=array_merge($sectionPlaced?[]:$sectionIntro,$itemPlaced?[]:$itemIntro);
                    [$c,$u]=cost($intro);
                    $n=length($line);
                    $wholeFits=fits($frameChars+$contextChars+$n,$frameUnits+$contextUnits+1);
                    if (!fits($chars+$c+$n,$units+$u+1) && ($page && ($wholeFits || !fits($chars+$c+1,$units+$u+1)))) {
                        $flush();$sectionPlaced=$itemPlaced=false;
                        $intro=$context;$c=$contextChars;$u=$contextUnits;
                    }
                    $room=32768-$chars-$c;
                    if ($room<0 || !fits($chars+$c+min($n,1),$units+$u+1))
                        throw new \LengthException('admin_rich_context_exceeds_native_limit');
                    $part=$n>$room?mb_substr($line,0,$room,'UTF-8'):$line;
                    $append($intro);
                    $sectionPlaced=$itemPlaced=true;
                    $append([paragraph($part)]);
                    $line=$n>$room?mb_substr($line,$room,null,'UTF-8'):'';
                    if ($line!=='') {$flush();$sectionPlaced=$itemPlaced=false;}
                } while ($line!=='');
            }
        }
    }
    $flush();
    return $pages;
}
/** Retain all facts, in source order, with repeated headers. Never
 * pre-chunk rows at legacy text-era thresholds. */
function tablePages(string $title,array $headers,array $rows,array $align=[]): array {
    $pages=[];$batch=[];
    [$base,$baseUnits]=cost([heading($title,1),table($headers,[],$align)]);
    $used=$base;
    foreach ($rows as $row) {
        $n=array_sum(array_map(static fn($v)=>textLength(is_array($v)?$v:(string)$v),$row));
        if ($batch && !fits($used+$n,$baseUnits+count($batch)+1)) {
            $pages[]=document([heading($title,1),table($headers,$batch,$align)]);
            $batch=[];$used=$base;
        }
        if (!fits($used+$n,$baseUnits+count($batch)+1))
            throw new \LengthException('admin_rich_fact_exceeds_native_limit');
        $batch[]=$row;$used+=$n;
    }
    if ($batch) $pages[]=document([heading($title,1),table($headers,$batch,$align)]);
    return $pages;
}
