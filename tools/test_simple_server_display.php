<?php
/** Accepted simple display contract; real shared PHP, synthetic data, no effects. */
error_reporting(E_ALL);
set_error_handler(static function($n,$m,$f,$l){throw new ErrorException($m,0,$n,$f,$l);});
$root=$argv[1]??dirname(__DIR__);
require_once $root.'/src/Subscription/ServerDisplaySettings.php';
use function AchBot\Subscription\Presentation\present;
use function AchBot\Subscription\Presentation\fitMessage;
use function AchBot\Subscription\Presentation\messageParts;
use function AchBot\Subscription\Presentation\textLength;
$checks=0;
function verify($ok,$label){global $checks;if(!$ok)throw new RuntimeException($label);$checks++;}
function equal($a,$b,$label){verify($a===$b,$label);}
$links=array_map(static fn($i)=>'vless://opaque-'.$i.'@native.invalid:443?type=ws#'.rawurlencode('نام '.$i),range(1,40));
$sub='https://native.invalid/sub/opaque%2Btoken?x=a&y=b';
$backup='https://backup.invalid/sub/opaque%2Btoken?x=a&y=b';
$native=['links'=>$links,'subscription_url'=>$sub,'backup_urls'=>[$backup]];
foreach(['pasarguard'] as $provider){
    $document=achbotServerDisplayDefault();
    foreach(['delivery','view'] as $context){
        $p=present($provider,$native,[],$document,$context);
        equal($p['links'],array_slice($links,0,3),$provider.$context.'_default_first_three');
        equal($p['qr_config_links'],$links,$provider.$context.'_all_forty_explicit_config_qrs');
        equal($p['qr_subscription_url'],$sub,$provider.$context.'_explicit_subscription_qr');
        equal($p['qr_link'],$sub,$provider.$context.'_delivery_default_subscription_qr');
        verify(str_contains($p['backup_html'],htmlspecialchars($backup,ENT_QUOTES,'UTF-8')),$provider.$context.'_default_auxiliary');
    }
    $before=serialize($document);
    $d=achbotServerDisplayChange($document,$provider,'dconfigs',"نام 5\nنام 2\nنام 1");
    equal(present($provider,$native,[],$d,'delivery')['links'],[$links[4],$links[1],$links[0]],$provider.'_ordered_exact_names');
    equal(present($provider,$native,[],$d,'view')['links'],array_slice($links,0,3),$provider.'_delivery_edit_preserves_view');
    equal(serialize($document),$before,$provider.'_change_does_not_mutate_caller_document');
    $d=achbotServerDisplayChange($d,$provider,'vconfigs','نام 8');
    equal(present($provider,$native,[],$d,'view')['links'],[$links[7]],$provider.'_view_names_independent');
    foreach(['dcfg','dsub','daux','vcfg','vsub','vaux'] as $field){
        $peer=$field[0]==='d'?'view':'delivery';$context=$field[0]==='d'?'delivery':'view';
        $peerBefore=present($provider,$native,[],$d,$peer);
        $changed=achbotServerDisplayChange($d,$provider,$field,'flip');
        equal(present($provider,$native,[],$changed,$peer),$peerBefore,$provider.$field.'_entire_peer_preserved');
        equal(present($provider,$native,[],$changed,$context)['qr_config_links'],$links,$provider.$field.'_qr_not_limited_by_text_flags');
    }
    $hidden=achbotServerDisplayChange($d,$provider,'vsub','flip');
    $p=present($provider,$native,[],$hidden,'view');
    equal($p['subscription_html'],'',$provider.'_primary_text_off');
    equal($p['qr_subscription_url'],$sub,$provider.'_primary_text_off_does_not_disable_explicit_qr');
    verify($p['backup_html']!=='',$provider.'_auxiliary_independent_of_primary_text');
    foreach(['first_config','none','subscription'] as $mode){
        $d=achbotServerDisplayChange($d,$provider,'dqr','cycle');
        equal($d['policy']['delivery']['qr'],$mode,$provider.'_qr_cycle_'.$mode);
        equal(present($provider,$native,[],$d,'delivery')['qr_link'],
            ['first_config'=>$links[4],'none'=>'','subscription'=>$sub][$mode],$provider.'_qr_target_'.$mode);
    }
    $ten=implode("\n",array_map(static fn($i)=>'نام '.$i,range(1,10)));
    $d=achbotServerDisplayChange($d,$provider,'dconfigs',$ten);
    equal(present($provider,$native,[],$d,'delivery')['links'],array_slice($links,0,10),$provider.'_ten_names_boundary');
    foreach([$ten."\nنام 11","نام 1\nنام 1","نام 1\n\nنام 2",str_repeat('a',301),"نام\x00","\xFF",''] as $bad){
        try {achbotServerDisplayChange($d,$provider,'dconfigs',$bad);$denied=false;}
        catch(Throwable $e){$denied=true;}
        verify($denied,$provider.'_invalid_name_input_rejected');
    }
    $auto=achbotServerDisplayChange($d,$provider,'dconfigs','/auto');
    equal(present($provider,$native,[],$auto,'delivery')['links'],array_slice($links,0,3),$provider.'_explicit_auto_first_three');
    equal(present($provider,$native,[],$auto,'view')['links'],[$links[7]],$provider.'_auto_preserves_peer');
    $keys=json_decode(achbotServerDisplayKeys(2147483647,$auto,1800000000),true)['inline_keyboard'];
    $callbacks=array_merge(...array_map(static fn($row)=>array_column($row,'callback_data'),$keys));
    equal(count(array_filter($callbacks,static fn($s)=>str_contains($s,'_dqr_'))),1,$provider.'_one_delivery_qr_button');
    verify(!array_filter($callbacks,static fn($s)=>str_contains($s,'_vqr_')),$provider.'_no_order_page_qr_control');
    verify(!array_filter($callbacks,static fn($s)=>strlen($s)>64),$provider.'_telegram_callback_size');
    equal(count(array_filter($callbacks,static fn($s)=>str_contains($s,'configs_'))),2,$provider.'_both_visible_name_editors');
    $off=achbotServerDisplayChange($auto,$provider,'vcfg','flip');
    $offKeys=json_decode(achbotServerDisplayKeys(1,$off,1),true)['inline_keyboard'];
    verify(!str_contains(json_encode($offKeys),'_vconfigs_') && str_contains(json_encode($offKeys),'_dconfigs_'),$provider.'_conditional_editor_own_context_only');
}
// Upgrading an old policy: explicit ON cannot remain hidden by removed knobs.
foreach(['pasarguard'] as $provider){
    $old=['mode'=>'native','policy'=>['show_configs'=>false,'max_links'=>0,'hide_if_more_than'=>0,
        'delivery_selectors'=>[['name'=>'نام 4']],'view_selectors'=>[['name'=>'نام 8']]]];
    $peer=present($provider,$native,[],$old,'view');
    $on=achbotServerDisplayChange($old,$provider,'dcfg','flip');
    equal(present($provider,$native,[],$on,'delivery')['links'],[$links[3]],$provider.'_new_ON_overrides_retired_zero_and_hide');
    equal(present($provider,$native,[],$on,'view'),$peer,$provider.'_new_ON_keeps_peer_legacy_choice');
}
// Retired provider and positional documents never expose native URIs.
foreach (['view','delivery'] as $context) {
    $old=['mode'=>'marzban_legacy','policy'=>[], 'legacy'=>['linkIndices'=>[0],'showIndexes'=>[1]]];
    verify(!achbotServerDisplayValid($old,'pasarguard'),'retired_display_policy_rejected_'.$context);
    foreach (['marzban','pasarguard'] as $provider) {
        $p=present($provider,$native,[],$old,$context);
        equal($p['links'],[],'retired_policy_no_inline_'.$provider.$context);
        equal($p['qr_config_links'],[],'retired_policy_no_qr_'.$provider.$context);
        equal($p['qr_subscription_url'],'','retired_policy_no_subscription_'.$provider.$context);
    }
}
// Complete-message budget, not a fragment-byte bound.
$long=array_map(static fn($i)=>'vless://native.invalid/'.str_repeat(chr(97+$i),1600).'#'.$i,range(0,9));
$p=present('pasarguard',['links'=>$long,'subscription_url'=>$sub,'backup_urls'=>[$backup]],[],
    ['policy'=>['max_links'=>10]]);
$compose=static fn($p)=>'<b>سفارش 🇮🇷 &amp; وضعیت</b>'."\n".str_repeat('اطلاعات ',70)."\n".$p['config_html']."\n".$p['subscription_html']."\n".$p['backup_html']."\n".$p['notice_html'];
$text=fitMessage($p,$compose);
verify(textLength($text)<=4096,'complete_message_with_emoji_entities_and_facts_fits');
equal($p['links'],[$long[0],$long[1]],'remove_whole_trailing_configs_in_order');
verify(str_contains($text,htmlspecialchars($sub,ENT_QUOTES,'UTF-8')) && str_contains($text,htmlspecialchars($backup,ENT_QUOTES,'UTF-8')),'protected_primary_and_auxiliary_reserved_before_configs');
equal($p['qr_config_links'],$long,'budget_does_not_clip_explicit_config_qr');
equal(textLength('🇮🇷😀&amp;<b>الف</b>'),10,'parsed_utf16_conservative_size');
$protected='<b>'.str_repeat('داده &amp; 🇮🇷 ',600).'<i>پایان</i></b>'."\n".'<code>'.$sub.'</code>'."\n".'<pre><code>'.$long[0].'</code></pre>';
$parts=messageParts($protected);
verify(count($parts)>1,'protected_overflow_splits');
equal(implode('',array_map(static fn($s)=>html_entity_decode(strip_tags($s),ENT_QUOTES|ENT_HTML5,'UTF-8'),$parts)),
    html_entity_decode(strip_tags($protected),ENT_QUOTES|ENT_HTML5,'UTF-8'),'split_has_no_loss_duplication_or_entity_damage');
foreach($parts as $part){
    verify(textLength($part)<=4096,'every_part_bounded');
    $stack=[];preg_match_all('~</?([a-z]+)>~i',$part,$tags);
    foreach($tags[0] as $i=>$tag){
        if(str_starts_with($tag,'</')) equal(array_pop($stack),$tags[1][$i],'html_closing_tag_matched');
        else $stack[]=$tags[1][$i];
    }
    equal($stack,[],'every_split_balanced');
}
equal(count(array_filter($parts,static fn($s)=>str_contains($s,'<code>'.$long[0].'</code>'))),1,'native_uri_stays_whole_in_one_part');
$exact=str_repeat('a',4096);
equal(messageParts($exact),[$exact],'exact_limit_no_split_or_reformat');
equal(array_map('strlen',messageParts($exact.'b')),[4096,1],'one_character_overflow_boundary');
$p=present('pasarguard',$native,[],['policy'=>['delivery'=>['names'=>['absent']]]],'delivery');
equal($p['links'],[],'missing_exact_name_never_falls_back_to_other_native_config');
verify(!AchBot\Subscription\Presentation\validPolicy(['view'=>['qr'=>'none']]),'order_context_cannot_store_qr_control');
equal(AchBot\Subscription\Presentation\nativeLinks(["vless://bad.invalid/\xFF"]),[],'invalid_UTF8_config_never_reencoded_as_different_URI');
equal(AchBot\Subscription\Presentation\subscriptionUrl("https://bad.invalid/\xFF"),'','invalid_UTF8_subscription_omitted');
try {messageParts("invalid\xFF");$denied=false;}catch(UnexpectedValueException $e){$denied=true;}
verify($denied,'invalid_UTF8_text_never_certifies_empty_delivery');
// Active native parsing and opaque auxiliary URL invariants.
$one='vless://native.invalid:443?security=tls&type=ws#Fast';
$two='trojan://native.invalid:443#Backup';
$four='future+native://native.invalid:443#Fourth';
$vmess = 'vmess://' . base64_encode(json_encode(['ps' => 'Native vmess', 'add' => 'native.invalid']));
equal(\AchBot\Subscription\Presentation\nativeLinks([$vmess])[0]['name'], 'Native vmess', 'vmess_native_name_extraction_only');
equal(\AchBot\Subscription\Presentation\nativeLinks([$vmess])[0]['uri'], $vmess, 'vmess_uri_not_regenerated');
equal(\AchBot\Subscription\Presentation\nativeLinks(' ' . base64_encode($one . "\r\n" . $two) . ' '),
    \AchBot\Subscription\Presentation\nativeLinks([$one, $two]), 'native_links_base64_supported');
equal(\AchBot\Subscription\Presentation\nativeLinks($one . "\r" . $two), \AchBot\Subscription\Presentation\nativeLinks([$one, $two]), 'native_line_format');
equal(\AchBot\Subscription\Presentation\nativeLinks([null, false, 14, [], (object)['uri' => []], 'bad', 'vless://',
    "vless://bad.invalid/\0oops", 'vless://bad.invalid/<b>']), [],
    'malformed_native_links_omitted_without_warnings');
equal(\AchBot\Subscription\Presentation\nativeLinks('not valid base64!!'), [], 'malformed_base64_omitted');
equal(\AchBot\Subscription\Presentation\nativeLinks([$four])[0]['uri'], $four, 'native_unknown_protocol_opaque_preserved');
// Alternate origins retain all opaque native URL bytes and are display-only.
$opaqueSub='https://native.invalid/deployment/sub/token%2D%3D?client=x%2By&flag=1#format';
$opaqueSuffix='/deployment/sub/token%2D%3D?client=x%2By&flag=1#format';
equal(\AchBot\Subscription\Presentation\subscriptionAliases($opaqueSub,
    'https://backup.invalid, https://backup.invalid/, https://backup.invalid/deployment'),
    ['https://backup.invalid'.$opaqueSuffix], 'auxiliary_origins_deduplicated_without_opaque_rewrite');
equal(\AchBot\Subscription\Presentation\subscriptionAliases($opaqueSub,
    'https://backup.invalid/custom'), ['https://backup.invalid/custom'.$opaqueSuffix],
    'auxiliary_explicit_prefix_retains_native_path');
equal(\AchBot\Subscription\Presentation\subscriptionAliases($opaqueSub,
    'https://backup.invalid:8443'), ['https://backup.invalid:8443'.$opaqueSuffix],
    'auxiliary_explicit_port_preserved');
foreach (['', 'javascript://bad.invalid', 'https://user:secret@bad.invalid',
    'https://bad.invalid/?other=token', 'https://bad.invalid/#other',
    'https://bad.invalid/<tag>', 'https://*.bad.invalid'] as $invalidBase) {
    equal(\AchBot\Subscription\Presentation\subscriptionAliases($opaqueSub,$invalidBase),
        [], 'invalid_or_unset_auxiliary_origin_omitted');
}
equal(\AchBot\Subscription\Presentation\subscriptionAliases('/sub/untrusted',
    'https://backup.invalid'), [], 'relative_native_url_cannot_fabricate_auxiliary');
equal(\AchBot\Subscription\Presentation\subscriptionAliases([], 'https://backup.invalid'),
    [], 'non_string_native_auxiliary_input_safe');

foreach (['https://', '/sub/path', 'javascript://host', "https://bad.invalid/\nleak",
    'https://user:secret@native.invalid/sub', 'https://bad.invalid/<tag>', []] as $badUrl) {
    equal(\AchBot\Subscription\Presentation\subscriptionUrl($badUrl),'','invalid_subscription_url_omitted');
}
// The current configuration template and its removable section are two
// catalog entries with an exact-text dependency. Exercise real rendering
// with the actual template, not a historical Persian caption.
$template=achbotMessage('legacy_messages.config_details_message');
$section=achbotMessage('subscription.presentation.config_message.text.2953f9a4ad');
verify($section!=='' && substr_count($section,'CONNECT-LINK')===1 &&
    substr_count($template,$section)===1 && substr_count($template,'CONNECT-LINK')===1,
    'config_template_removable_section_matches_current_catalog');
$position=strpos($template,$section);
$without=substr($template,0,$position).substr($template,$position+strlen($section));
$nativeText='<code>vless://fixture.invalid/?x=1&amp;y=2</code>';
$subText='<code>https://fixture.invalid/sub</code>';
$expected=strtr($without,['STATE'=>'&lt;enabled&gt;','NAME'=>'fixture&lt;&amp;SUB-LINK',
    'SUB-LINK'=>$subText]);
foreach ([['',false],[$nativeText,true]] as [$config,$hide]) {
    equal(AchBot\Subscription\Presentation\configMessage($template,'<enabled>',
        'fixture<&SUB-LINK',$config,$subText,'',$hide),$expected,
        $hide?'hidden_config_section_omitted':'empty_config_section_omitted');
}
equal(AchBot\Subscription\Presentation\configMessage($template,'<enabled>',
    'fixture<&SUB-LINK',$nativeText,$subText,''),
    strtr($template,['STATE'=>'&lt;enabled&gt;','NAME'=>'fixture&lt;&amp;SUB-LINK',
        'CONNECT-LINK'=>$nativeText,'SUB-LINK'=>$subText]),
    'visible_config_section_preserves_native_content');
// Actual canonical output boundaries compose/split without touching global transport.
$effects=[];$failAt=0;$from_id=1001;$editReply=null;$sendReply=null;
function sendMessage($text,$keys=null,...$rest){
    $GLOBALS['effects'][]=['kind'=>'send','text'=>$text,'keys'=>$keys];
    if($GLOBALS['failAt']===count($GLOBALS['effects'])) throw new RuntimeException('owned_text_unknown');
    if($GLOBALS['sendReply']!==null) return $GLOBALS['sendReply'];
    return(object)['ok'=>true,'result'=>(object)['message_id'=>count($GLOBALS['effects']),'chat'=>(object)['id'=>(int)($rest[1]??1001)]]];
}
function editText($id,$text,$keys=null,...$rest){
    $GLOBALS['effects'][]=['kind'=>'edit','id'=>$id,'text'=>$text,'keys'=>$keys];
    return $GLOBALS['editReply']??(object)['ok'=>true,'result'=>(object)['message_id'=>$id,'chat'=>(object)['id'=>(int)($rest[1]??1001)]]];
}
require_once $root.'/src/Subscription/Delivery.php';
require_once $root.'/src/Subscription/AccountDetails.php';
// Duration boundaries use verified snapshots and never round up or guess.
$clock=1800000000;
$verified=['found'=>true,'uncertain'=>false,'status'=>'active'];
foreach ([
    [[], 'remaining_unknown', []],
    [array_replace($verified,['uncertain'=>true]), 'remaining_unknown', []],
    [array_replace($verified,['found'=>false]), 'remaining_unknown', []],
    [array_replace($verified,['status'=>'on_hold']), 'status_on_hold', []],
    [array_replace($verified,['status'=>'expired','expire'=>$clock+86400]), 'remaining_expired', []],
    [array_replace($verified,['expire'=>$clock-1]), 'remaining_expired', []],
    [array_replace($verified,['expire'=>$clock]), 'remaining_expired', []],
    [array_replace($verified,['expire'=>$clock+1]), 'remaining_subminute', []],
    [array_replace($verified,['expire'=>$clock+59]), 'remaining_subminute', []],
    [array_replace($verified,['expire'=>$clock+60]), 'remaining_minutes', ['count'=>1]],
    [array_replace($verified,['expire'=>$clock+3599]), 'remaining_minutes', ['count'=>59]],
    [array_replace($verified,['expire'=>$clock+3600]), 'remaining_hours', ['count'=>1]],
    [array_replace($verified,['expire'=>$clock+86399]), 'remaining_hours', ['count'=>23]],
    [array_replace($verified,['expire'=>$clock+86400]), 'remaining_days', ['count'=>1]],
    [array_replace($verified,['expire'=>$clock+172799]), 'remaining_days', ['count'=>1]],
] as [$traffic,$key,$values]) {
    equal(AchBot\Subscription\AccountDetails\remainingTimeLabel($traffic,$clock),
        achbotMessage('subscription.account_details.'.$key,$values),'remaining_duration_'.$key);
}
equal(AchBot\Subscription\AccountDetails\remainingTimeLabel($verified+['expire'=>null],$clock),
    achbotMessage('subscription.account_deletion.no_dont_delete.text.5e6ee5eaa1'),'verified_unlimited_duration');
verify(sendQrFromLink('',$protected,'navigation','',1001),'actual_delivery_protected_overflow_acknowledged');
equal(array_column($effects,'text'),$parts,'actual_delivery_uses_bounded_parts_without_content_change');
equal(array_column($effects,'keys'),array_merge(array_fill(0,count($parts)-1,null),['navigation']),'delivery_navigation_only_on_final_part');
$effects=[];
verify(AchBot\Subscription\AccountDetails\showMessage(['msg'=>$protected,'keyboard'=>'navigation'],77),'actual_order_output_protected_overflow');
equal(array_column($effects,'text'),$parts,'actual_order_output_parts_preserve_message');
equal(array_column($effects,'kind'),array_fill(0,count($parts),'send'),'multipart_refresh_is_one_new_complete_view');
equal(array_column($effects,'keys'),array_merge(array_fill(0,count($parts)-1,json_encode(['inline_keyboard'=>[]])),['navigation']),'multipart_navigation_only_on_final_part');
$effects=[];
verify(AchBot\Subscription\AccountDetails\showMessage(['msg'=>$protected,'keyboard'=>'navigation'],77),'repeated_explicit_multipart_refresh');
equal(array_column($effects,'text'),$parts,'repeated_refresh_never_mixes_old_and_new_parts');
equal(array_column($effects,'kind'),array_fill(0,count($parts),'send'),'retained_previous_view_not_overwritten');
$effects=[];$editReply=(object)['ok'=>false,'error_code'=>400,'description'=>'Bad Request: message to edit not found'];
verify(AchBot\Subscription\AccountDetails\showMessage(['msg'=>'<b>Exact</b>','keyboard'=>'navigation'],77),'missing_detail_recovers_once');
equal(array_column($effects,'kind'),['edit','send'],'missing_detail_new_copy_only_after_definite_rejection');
equal(array_column($effects,'text'),['<b>Exact</b>','<b>Exact</b>'],'replacement_preserves_source_content');
$effects=[];$editReply=(object)['ok'=>false,'error_code'=>400,'description'=>'Bad Request: message is not modified'];
verify(AchBot\Subscription\AccountDetails\showMessage(['msg'=>'Exact','keyboard'=>'navigation'],77),'unchanged_exact_detail_is_acknowledged');
equal(array_column($effects,'kind'),['edit'],'unchanged_detail_no_new_copy');
foreach ([(object)['ok'=>true],(object)['ok'=>true,'result'=>(object)['message_id'=>77,'chat'=>(object)['id'=>9002]]],
    (object)['ok'=>false,'error_code'=>429,'description'=>'Too Many Requests']] as $editReply) {
    $effects=[];
    verify(!AchBot\Subscription\AccountDetails\showMessage(['msg'=>'Exact','keyboard'=>'navigation'],77),'unknown_foreign_or_rate_limited_detail_not_acknowledged');
    equal(array_column($effects,'kind'),['edit'],'unknown_or_rate_limited_detail_not_replayed');
}
$editReply=null;$effects=[];$failAt=2;
$large=$protected.$protected;
verify(count(messageParts($large))>2,'failure_fixture_contains_later_parts');
verify(!AchBot\Subscription\AccountDetails\showMessage(['msg'=>$large,'keyboard'=>'navigation'],77),'failed_overflow_part_not_certified');
equal(count($effects),2,'incomplete_multipart_stops_after_first_unconfirmed_part');
verify(!in_array('navigation',array_column($effects,'keys'),true),'incomplete_view_does_not_send_later_navigation');
$failAt=0;$effects=[];$sendReply=(object)['ok'=>true,'result'=>(object)['message_id'=>4,'chat'=>(object)['id'=>9002]]];
verify(!AchBot\Subscription\AccountDetails\showMessage(['msg'=>'Exact','keyboard'=>'navigation']),'foreign_recipient_view_not_certified');
equal(count($effects),1,'foreign_ack_not_replayed');
$sendReply=null;
$effects=[];$failAt=1;
verify(!sendQrFromLink('',$protected,'navigation','',1001),'ambiguous_first_text_part_never_certifies_delivery');
equal(count($effects),1,'ambiguous_text_exception_not_retried');
echo json_encode(['complete'=>true,'cases'=>$checks,'source_real'=>true,'native_provider'=>'pasarguard','retired_provider_denied'=>true,
    'whole_message_budget'=>true,'all_explicit_config_qrs'=>true,'production_effects'=>0],JSON_THROW_ON_ERROR)."\n";
