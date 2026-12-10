<?php
/** Private promotion operator routes. All durable changes use the existing
 * actor/editor transaction and the shared rule/segment owners. */
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
if (!str_starts_with((string)($data??''),'promo') &&
    (($userInfo['step']??'')!=='promoEdit' || isset($update->callback_query) ||
     !isset($update->message->text) || $text===achbotMessage('legacy_buttons.cancel'))) return true;

require_once __DIR__.'/../PromotionGuidedEditor.php';
require_once __DIR__.'/../PromotionDrafts.php';
require_once __DIR__.'/../PromotionReports.php';
require_once __DIR__.'/../CustomerGroupEditor.php';
require_once __DIR__.'/CustomerGroups.php';
require_once __DIR__.'/CommercialPromotions.php';
require_once __DIR__.'/../../Panel/ProviderRuntime.php';

function achbotPromotionHomeView(): array {
    return [achbotMessage('legacy_buttons.discount_settings'),achbotPromotionKeyboard([
        [achbotPromotionButton(achbotMessage('payment.promotions.coupons'),'discount_codes')],
        [achbotPromotionButton(achbotMessage('payment.promotions.campaigns'),'promoList_campaign_0')],
        [achbotPromotionButton(achbotMessage('payment.promotions.wallet_gifts'),'promoList_gift_0')],
        [achbotPromotionButton(achbotMessage('payment.promotions.wallet_topups'),'promoList_topup_0')],
        [achbotPromotionButton(achbotMessage('payment.customer_groups.list'),'promoList_segment_0')],
        [achbotPromotionButton(achbotMessage('broadcast.auto.ads'),'broadcastRootMarketing')],
        [achbotPromotionButton(achbotMessage('payment.promotions.reports'),'promoList_report_0')],
        [achbotPromotionButton(achbotMessage('payment.promotions.drafts'),'promoDrafts_0')],
        [achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'managePanel')]
    ])];
}
function achbotPromotionDraftsView(mysqli $db,int $actor,int $primary,?string $after=null,?string $notice=null): array {
    $items=achbotPromotionDraftList($db,$actor,$primary,$after);$rows=[];
    $more=count($items)>20;if ($more) array_pop($items);
    foreach ($items as $item) {
        $kind=match($item['mode']) {
            'campaign'=>achbotMessage('payment.promotions.campaigns'),
            'coupon'=>achbotMessage('payment.promotions.coupons'),
            'gift'=>achbotMessage('payment.promotions.wallet_gifts'),
            'topup'=>achbotMessage('payment.promotions.wallet_topups'),
            'segment'=>achbotMessage('payment.promotions.groups')
        };
        $name=$item['title']!==''?$item['title']:achbotMessage('payment.promotions.draft_untitled');
        $rows[]=[achbotPromotionButton(achbotPromotionEditorLabel($kind.' — '.$name,64),
            'promoResume_'.$item['draft_key'])];
    }
    if ($more) $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.next'),'promoDrafts_'.end($items)['draft_key'])];
    if ($after!==null) $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.first'),'promoDrafts_0')];
    $rows[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoHome')];
    return [($notice===null?'':$notice."\n\n").achbotMessage('payment.promotions.drafts'),achbotPromotionKeyboard($rows)];
}
function achbotPromotionListView(mysqli $db,string $mode,int $after,?string $search=null,?string $token=null,bool $archived=false): array {
    if ($mode==='coupon') {require_once __DIR__.'/../Discounts.php';return achbotCouponListView($db,$after,$search,$token,$archived);}
    $segment=$mode==='segment';$report=$mode==='report';
    $archiveSql=$archived?'archived_at IS NOT NULL':'archived_at IS NULL';
    $sql=$segment?'SELECT id,title FROM customer_segments WHERE id>? AND '.$archiveSql:
        ("SELECT * FROM discounts WHERE id>?".($report?'':" AND rule_mode=? AND ".$archiveSql));
    $types='i';$params=[$after];
    if (!$segment && !$report) {$types.='s';$params[]=$mode;}
    if ($search!==null) {
        $sql.=($segment?" AND title LIKE ? ESCAPE '!'":" AND COALESCE(title,hash_id) LIKE ? ESCAPE '!'");
        $types.='s';$params[]='%'.strtr($search,['!'=>'!!','%'=>'!%','_'=>'!_']).'%';
    }
    $sql.=' ORDER BY id LIMIT 21';
    $q=achbotProviderStatement($db,$sql,$types,$params);$list=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    $more=count($list)>20;if ($more) array_pop($list);
    $keys=[];
    foreach ($list as $row) {
        $id=(int)$row['id'];$name=(string)($row['title']??$row['hash_id']);
        $label=$segment?achbotPromotionEditorLabel('#'.$id.' '.$name,64):
            achbotPromotionListLabel('#'.$id.' '.$name,achbotPromotionAdminHealth($db,$row,time()),$report?$row['rule_mode']:null);
        $keys[]=[achbotPromotionButton($label,
            $report?'promoReport_'.$id.'_'.$after.($token!==null?'_'.$token:''):'promoO_'.$mode.'_'.$id.'_'.$after.'_'.($token??($archived?'a':'n')))];
    }
    $prefix=$token!==null?'promoSearchPage_'.$token.'_':($archived?'promoArchive_':'promoList_').$mode.'_';
    if ($more) $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.next'),$prefix.$id)];
    if ($after>0) $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.first'),$prefix.'0')];
    if ($segment) {
        if (!$archived) $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.create'),'promoEdit_segment_0_'.$after.'_'.($token??'n'))];
        $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.search'),'promoSearch_'.($archived?'archived_':'').'segment')];
        if ($search!==null) $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.search_reset'),($archived?'promoArchive_':'promoList_').'segment_0')];
        if (!$archived) {
            $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.drafts'),'promoGroupDrafts')];
            $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.archived'),'promoArchive_segment_0')];
        }
        $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.back'),$archived?'promoList_segment_0':'promoHome')];
        $title=achbotMessage($archived?'payment.customer_groups.archived':'payment.customer_groups.list');
        if (!$archived) $title.="\n\n".achbotMessage('payment.customer_groups.list_help');
        if (!$list) $title.="\n".achbotMessage('broadcast.auto.empty');
        if ($search!==null) {
            $fixed=$title."\n".achbotMessageHtml('payment.promotions.search_results',['query'=>'']);
            $title.="\n".achbotMessageHtml('payment.promotions.search_results',['query'=>achbotPromotionLiteralExcerpt($search,achbotPromotionMessageRoom($fixed))]);
        }
        return [$title,achbotPromotionKeyboard($keys)];
    }
    if ($mode==='campaign') {
        if (!$archived) $keys[]=[achbotPromotionButton(achbotMessage('payment.campaigns.create'),'promoEdit_campaign_0_'.$after.'_'.($token??'n'))];
        $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.search'),'promoSearch_'.($archived?'archived_':'').'campaign')];
        if ($search!==null) $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.search_reset'),($archived?'promoArchive_':'promoList_').'campaign_0')];
        if (!$archived) {
            $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.drafts'),'promoCampaignDrafts')];
            $keys[]=[achbotPromotionButton(achbotMessage('payment.campaigns.archive'),'promoArchive_campaign_0')];
        }
        $keys[]=[achbotPromotionButton(achbotMessage('payment.customer_groups.back'),$archived?'promoList_campaign_0':'promoHome')];
        $title=achbotMessage($archived?'payment.campaigns.archive':'payment.promotions.campaigns');
        if (!$archived) $title.="\n\n".achbotMessage('payment.campaigns.list_help');
        if (!$list) $title.="\n".achbotMessage($search!==null?'payment.campaigns.list_no_match':
            ($after>0?'payment.campaigns.list_page_empty':($archived?'payment.campaigns.archive_empty':'payment.campaigns.list_empty')));
        if ($search!==null) {
            $fixed=$title."\n".achbotMessageHtml('payment.promotions.search_results',['query'=>'']);
            $title.="\n".achbotMessageHtml('payment.promotions.search_results',['query'=>achbotPromotionLiteralExcerpt($search,achbotPromotionMessageRoom($fixed))]);
        }
        return [$title,achbotPromotionKeyboard($keys)];
    }
    $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.search'),'promoSearch_'.($archived?'archived_':'').$mode)];
    if ($search!==null) $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.search_reset'),($archived?'promoArchive_':'promoList_').$mode.'_0')];
    if (!$report && !$archived) {
        $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.create'),'promoEdit_'.$mode.'_0_'.$after.'_'.($token??'n'))];
        $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.archive_list'),'promoArchive_'.$mode.'_0')];
    }
    $keys[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),$archived?'promoList_'.$mode.'_0':'promoHome')];
    $title=$segment?achbotMessage('payment.promotions.groups'):($report?achbotMessage('payment.promotions.reports'):achbotMessage(match($mode){'gift'=>'payment.promotions.wallet_gifts','topup'=>'payment.promotions.wallet_topups',default=>'payment.promotions.campaigns'}));
    if ($archived) $title.=' — '.achbotMessage('payment.promotions.archive_list');
    if (!$list) $title.="\n".achbotMessage('broadcast.auto.empty');
    if ($search!==null) {
        $fixed=$title."\n".achbotMessageHtml('payment.promotions.search_results',['query'=>'']);
        $title.="\n".achbotMessageHtml('payment.promotions.search_results',['query'=>achbotPromotionLiteralExcerpt($search,achbotPromotionMessageRoom($fixed))]);
    }
    return [$title,achbotPromotionKeyboard($keys)];
}
function achbotPromotionDependencyReferenceLabel(array $ref): string {
    return \AchBot\Presentation\Text\namedReference((int)$ref['id'],achbotPromotionKindLabel($ref['kind']).' — '.$ref['title']);
}
function achbotPromotionDependencyReferenceStatus(array $ref): string {
    return $ref['future']?achbotMessage('payment.promotions.dependency_future'):achbotMessage('payment.promotions.dependency_historical');
}
function achbotPromotionDependencyView(mysqli $db,int $id,int $page): array {
    $s=achbotSegmentAdminRecord($db,$id,time());
    if (!$s) throw new DomainException('promotion_missing');
    $deps=achbotPromotionSegmentDependencies($db,$id,time());$refs=$deps['references'];
    $rows=[];$blocks=[\AchBot\Presentation\AdminRich\heading(achbotMessage('payment.promotions.dependencies').' — '.$s['title'],1)];
    foreach (achbotPromotionDependencyLines($deps) as $line) $blocks[]=\AchBot\Presentation\AdminRich\paragraph($line);
    foreach (array_slice($refs,$page*20,20) as $ref) {
        $label=achbotPromotionDependencyReferenceLabel($ref);
        $blocks[]=\AchBot\Presentation\AdminRich\paragraph($label.' — '.achbotPromotionDependencyReferenceStatus($ref));
        $action='promoDO_'.$id.'_'.$page.'_'.$ref['kind'].'_'.$ref['id'];
        $rows[]=[achbotPromotionButton(achbotPromotionEditorLabel($label,64),$action)];
    }
    if ($page>0) $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.first'),'promoDep_'.$id.'_0')];
    if (count($refs)>($page+1)*20) $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.next'),'promoDep_'.$id.'_'.($page+1))];
    $rows[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoView_segment_'.$id)];
    return [\AchBot\Presentation\AdminRich\document($blocks),achbotPromotionKeyboard($rows)];
}
/** Revision- and projection-bound archive/restore confirmation.
 * Reuse the existing rich paginator: there is no top-N dependency cut.
 * The separate dependency view remains available for deeper inspection. */
function achbotPromotionGroupStateView(mysqli $db,int $id,bool $restore,int $now,int $page=0,?string $revision=null,?string $tag=null): array {
    $s=achbotSegmentAdminRecord($db,$id,$now);
    if (!$s || $s['archived']!==$restore || ($revision!==null && !hash_equals(substr($s['revision'],0,24),$revision)))
        throw new DomainException('promotion_editor_stale');
    $deps=achbotPromotionSegmentDependencies($db,$id,$now);
    $title=achbotMessage($restore?'payment.customer_groups.restore':'payment.customer_groups.archive').' — '.$s['title'];
    $lines=achbotPromotionDependencyLines($deps);
    $lines[]=achbotMessage($restore?'payment.promotions.restore_group_note':'payment.promotions.archive_group_note');
    $sections=[['heading'=>$title,'lines'=>$lines]];
    if ($deps['references']) {
        $sections[0]['lines'][]=achbotMessage('payment.customer_groups.dependency_pages');
        $references=[];
        foreach ($deps['references'] as $ref)
            $references[]=achbotPromotionDependencyReferenceLabel($ref).' — '.achbotPromotionDependencyReferenceStatus($ref);
        $sections[]=['heading'=>achbotMessage('payment.promotions.dependencies'),'lines'=>$references];
    }
    $rows=[
        [achbotPromotionButton(achbotMessage('payment.promotions.dependencies'),'promoDep_'.$id.'_0')],
        [achbotPromotionButton(achbotMessage($restore?'payment.customer_groups.confirm_restore':'payment.customer_groups.confirm_archive'),
            ($restore?'promoSegmentRestore_':'promoSegmentArchive_').$id.'_'.substr($s['revision'],0,24))],
        [achbotPromotionButton(achbotMessage('payment.customer_groups.back'),'promoView_segment_'.$id)]
    ];
    return achbotPromotionRichPreviewView(achbotPromotionRichPreviewPages($sections),$rows,$s['revision'],
        'promoGA_'.($restore?'r':'a').'_'.$id.'_',null,$page,$tag);
}
/** Filters project historical, immutable conversion facts. Names are
 * presentation only; archived entities remain selectable in reports. */
function achbotPromoReportAudienceLabels(): array {
    $out=[];
    foreach (achbotPromotionReportAudienceFilters() as $f)
        $out[$f]=match($f) {
            'unknown'=>achbotMessage('payment.promotions.report_unknown'),
            'unsegmented'=>achbotMessage('payment.promotions.report_unsegmented'),
            'inline'=>achbotMessage('payment.promotions.report_inline'),
            'user'=>achbotMessage('payment.promotions.guide_users'),
            default=>achbotPromoGuideNodeLabel(achbotAudienceCategory($f))
        };
    return $out;
}
function achbotPromoReportFilterLabels(): array {
    return ['time'=>achbotMessage('payment.promotions.guide_window'),'route'=>achbotMessage('payment.promotions.routes'),
        'server'=>achbotMessage('payment.promotions.servers'),'plan'=>achbotMessage('payment.promotions.plans'),
        'audience'=>achbotMessage('payment.promotions.audience')];
}
function achbotPromoReportFilterName(mysqli $db,string $field,int|string|null $value): string {
    if ($value===null) return achbotMessage('payment.promotions.report_reset');
    if ($field==='route') return achbotPromoGuideRoutes()[$value];
    if ($field==='time') return (new DateTimeImmutable('@'.$value))->setTimezone(new DateTimeZone('Asia/Tehran'))->format('Y-m-d H:i');
    if ($field==='audience' && is_string($value)) return achbotPromoReportAudienceLabels()[$value];
    $list=match($field){'server'=>'servers','plan'=>'plans','audience'=>'segments'};
    $items=achbotPromoGuideList($db,$list,0,'',[(int)$value],true);
    return $items?$items[0]['label']:achbotMessage('payment.promotions.missing_target').' #'.$value;
}
function achbotPromoReportFilterText(mysqli $db,array $filter,bool $wallet=false): string {
    $lines=[];
    foreach (achbotPromoReportFilterLabels() as $field=>$label) {
        $value=$filter[$field==='time'?'since':$field]??null;
        if ($value!==null) $lines[]=$label.': '.achbotPromoReportFilterName($db,$field,$value);
    }
    return $lines?implode("
",$lines):achbotMessage($wallet?'payment.promotions.wallet_report_reset':'payment.promotions.report_reset');
}
function achbotPromoReportButton(array $e,string $label,string $action): array {
    return [achbotPromotionButton(achbotPromotionEditorLabel($label,64),'promoRF_'.$e['token'].'_'.$action)];
}
function achbotPromotionReportView(mysqli $db,array $e): array {
    require_once __DIR__.'/../../Presentation/AdminRich.php';
    $id=$e['draft']['id'];$filter=$e['draft']['filter'];
    $r=achbotProviderRow($db,'SELECT title,hash_id,rule_mode FROM discounts WHERE id=?','i',[$id]);if (!$r) throw new DomainException('promotion_missing');
    $v=achbotPromotionReport($db,$id,...$filter);$args=['name'=>$r['title']??$r['hash_id']];
    foreach ($v as $key=>$value) $args[$key]=$value===-1?achbotMessage('payment.promotions.none'):number_format($value);
    $wallet=in_array($r['rule_mode'],['gift','topup'],true);
    // Direct gifts have no external recharge or deferred paid reward.
    if ($r['rule_mode']==='gift') unset($args['paid_count'],$args['principal'],$args['pending']);
    $campaign=$r['rule_mode']==='campaign';
    $coupon=$r['rule_mode']==='coupon';$commercial=$campaign||$coupon;
    $rows=[achbotPromoReportButton($e,achbotMessage($commercial?'payment.campaigns.report_filter':'payment.promotions.report_filter'),'filters')];
    if ($wallet || array_filter($filter,static fn($value)=>$value!==null))
        $rows[]=achbotPromoReportButton($e,achbotMessage($wallet?'payment.promotions.wallet_report_reset':($commercial?'payment.campaigns.report_reset':'payment.promotions.report_clear_filters')),'reset');
    $rows[]=achbotPromoReportButton($e,achbotMessage('legacy_buttons.back_button'),'list');
    $gift=$r['rule_mode']==='gift';
    $label=static fn(string $key)=>\AchBot\Presentation\AdminRich\label($key);
    $blocks=[\AchBot\Presentation\AdminRich\heading(($coupon?achbotMessage('payment.coupons.report'):($campaign?achbotMessage('payment.campaigns.report'):$label($gift?'gift_report_title':($wallet?'wallet_report_title':'promotion_report_title')))).' — '.$args['name'],1)];
    if ($coupon) $blocks[]=\AchBot\Presentation\AdminRich\facts([
        [achbotMessage('payment.promotions.guide_code'),(string)$r['hash_id']],
        [achbotMessage('payment.promotions.title'),(string)$args['name']]
    ],'right');
    $section=static function(string $heading,array $fields) use (&$blocks,$label,$args):void {
        $facts=[];
        foreach ($fields as $name=>$key) $facts[]=[$label(is_int($name)?$key:$name),$args[$key]];
        $blocks[]=\AchBot\Presentation\AdminRich\heading($label($heading));
        $blocks[]=\AchBot\Presentation\AdminRich\facts($facts,'right');
    };
    if (!$commercial) $section('quota',$wallet?['remaining','available','user_limit','held','consumed','released']:
        ['remaining','available','user_limit','held','consumed','released','restored']);
    else $blocks[]=\AchBot\Presentation\AdminRich\paragraph(achbotPromoReportFilterText($db,$filter));
    if ($wallet) {
        if (!$gift) $section('execution',['paid_count']);
        $section('financial',$gift?['bonus']:['principal','bonus','pending_bonus'=>'pending']);
        $section('evidence',['recipient_unique'=>'unique','unknown']);
    } else {
        $section('execution',$commercial?['unique','funded','completed','recorded','acknowledged']:['funded','unique','completed','recorded','acknowledged']);
        $section('financial',['base','saving','paid','refunded','net']);
        $section('benefits',['volume','benefit_days'=>'days','recorded_volume','recorded_days']);
        if ($commercial) {
            $blocks[]=\AchBot\Presentation\AdminRich\heading(achbotMessage($coupon?'payment.coupons.quota_current':'payment.campaigns.quota_current'));
            $blocks[]=\AchBot\Presentation\AdminRich\facts(array_map(static fn($k)=>[$label($k),$args[$k]],['remaining','available','user_limit']),'right');
            $blocks[]=\AchBot\Presentation\AdminRich\heading(achbotMessage('payment.campaigns.journal'));
            $blocks[]=\AchBot\Presentation\AdminRich\facts(array_map(static fn($k)=>[$label($k),$args[$k]],['held','consumed','released','restored']),'right');
            $blocks[]=\AchBot\Presentation\AdminRich\paragraph(achbotMessage($coupon?'payment.coupons.report_note':'payment.campaigns.report_note'));
            $blocks[]=\AchBot\Presentation\AdminRich\paragraph(achbotMessage('payment.campaigns.filter_time_basis'));
        }
        $section('evidence',['unknown','audience_unknown']);
        $blocks[]=\AchBot\Presentation\AdminRich\paragraph($label('promotion_report_note'));
    }
    if (!$commercial) $blocks[]=\AchBot\Presentation\AdminRich\paragraph(\AchBot\Presentation\AdminRich\catalogLiteral(
        achbotMessageHtml('payment.promotions.report_filter_active',['filter'=>achbotPromoReportFilterText($db,$filter,$wallet)])));
    return [\AchBot\Presentation\AdminRich\document($blocks),achbotPromotionKeyboard($rows)];
}
function achbotPromoReportEditorView(mysqli $db,array $e): array {
    $n=$e['report'];$f=$n['field']??null;$filter=$e['draft']['filter'];
    $wallet=!empty($e['draft']['wallet']);
    $campaign=!empty($e['draft']['campaign']);
    $commercial=$campaign||!empty($e['draft']['coupon']);
    $rows=[];$body=achbotMessage($commercial?'payment.campaigns.report_filter':'payment.promotions.report_filter');
    if ($n['screen']==='result') return achbotPromotionReportView($db,$e);
    if ($n['screen']==='filters') {
        $body.="

".htmlspecialchars(achbotPromoReportFilterText($db,$filter,$wallet),ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
        foreach (achbotPromoReportFilterLabels() as $k=>$label) {
            if (!empty($e['draft']['wallet']) && in_array($k,['route','server','plan'],true)) continue;
            $rows[]=achbotPromoReportButton($e,$commercial?achbotMessage(match($k){'time'=>'payment.campaigns.filter_time','route'=>'payment.campaigns.filter_route','server'=>'payment.campaigns.filter_server','plan'=>'payment.campaigns.filter_plan','audience'=>'payment.campaigns.filter_audience'}):$label,'field_'.$k);}
        $rows[]=achbotPromoReportButton($e,achbotMessage($commercial?'payment.campaigns.filter_show':'payment.promotions.show_report'),'result');
        if (empty($e['draft']['wallet'])) $rows[]=achbotPromoReportButton($e,achbotMessage('payment.promotions.guide_advanced'),'advanced');
    } elseif ($n['screen']==='input') {
        $body=match($n['input']){
            'search'=>achbotMessage('payment.promotions.guide_search'),
            'days'=>achbotMessage('payment.promotions.guide_numeric_input'),
            'advanced'=>achbotPromotionReportFilterGuide()};
        $back=match($n['input']){'search'=>'searchback','days'=>'field_time',default=>'filters'};
        $rows[]=achbotPromoReportButton($e,achbotMessage('legacy_buttons.back_button'),$back);
        return [$body,achbotPromotionKeyboard($rows)];
    } else {
        $body=achbotPromoReportFilterLabels()[$f];
        $rows[]=achbotPromoReportButton($e,achbotMessage($wallet?'payment.promotions.wallet_report_reset':'payment.promotions.report_reset'),'clear');
        if ($f==='time') {
            if ($commercial) $body.="\n\n".achbotMessage('payment.campaigns.filter_time_basis');
            foreach ([7,30,90] as $days) $rows[]=achbotPromoReportButton($e,achbotMessageHtml('payment.promotions.guide_window_days',['days'=>$days]),'days_'.$days);
            $rows[]=achbotPromoReportButton($e,achbotMessage('payment.promotions.custom_report_days'),'custom');
        } elseif ($f==='route') {
            foreach (achbotPromoGuideRoutes() as $key=>$label) $rows[]=achbotPromoReportButton($e,$label,'pick_'.$key);
        } else {
            if ($f==='audience' && !($n['groups']??false)) {
                foreach (achbotPromoReportAudienceLabels() as $key=>$label)
                    $rows[]=achbotPromoReportButton($e,$label,'pick_'.$key);
                $rows[]=achbotPromoReportButton($e,achbotMessage('payment.promotions.segments'),'groups');
            } else {
                $list=match($f){'server'=>'servers','plan'=>'plans','audience'=>'segments'};
                $items=achbotPromoGuideList($db,$list,$n['after']??0,$n['query']??'',null,true);
                $more=count($items)>20;if ($more) array_pop($items);
                foreach ($items as $item) $rows[]=achbotPromoReportButton($e,$item['label'],'pick_'.$item['id']);
                if ($more) $rows[]=achbotPromoReportButton($e,achbotMessage('payment.promotions.next'),'page_'.end($items)['id']);
                if (($n['after']??0)>0) $rows[]=achbotPromoReportButton($e,achbotMessage('payment.promotions.first'),'page_0');
                $rows[]=achbotPromoReportButton($e,achbotMessage('payment.promotions.guide_search'),'search');
            }
        }
    }
    $back=$n['screen']==='filters'?'result':($f==='audience' && !empty($n['groups'])?'field_audience':'filters');
    $rows[]=achbotPromoReportButton($e,achbotMessage('legacy_buttons.back_button'),$back);
    return [$body,achbotPromotionKeyboard($rows)];
}
function achbotPromoReportEditorAction(mysqli $db,array &$e,string $action,int $now): void {
    $n=$e['report'];$f=$n['field']??null;$filter=&$e['draft']['filter'];
    if (in_array($action,['filters','result'],true)) $n=['screen'=>$action];
    elseif ($action==='searchback' && $n['screen']==='input' && ($n['input']??null)==='search') {
        $n['screen']='select';unset($n['input']);
    }
    elseif ($action==='reset') {$filter=[];$n=['screen'=>'result'];}
    elseif (preg_match('/^field_(time|route|server|plan|audience)$/D',$action,$m)) {
        if (!empty($e['draft']['wallet']) && in_array($m[1],['route','server','plan'],true)) throw new DomainException('promotion_editor_stale');
        $n=['screen'=>'select','field'=>$m[1]];
    }
    elseif ($n['screen']==='filters' && $action==='advanced' && empty($e['draft']['wallet'])) $n=['screen'=>'input','input'=>'advanced'];
    elseif ($n['screen']==='select') {
        $key=$f==='time'?'since':$f;
        if ($action==='clear') {unset($filter[$key]);$n=['screen'=>'filters'];}
        elseif ($f==='time' && $action==='custom') $n=['screen'=>'input','input'=>'days'];
        elseif ($f==='time' && preg_match('/^days_(7|30|90)$/D',$action,$m)) {$filter['since']=max(0,$now-(int)$m[1]*86400);$n=['screen'=>'filters'];}
        elseif ($f==='audience' && $action==='groups') $n['groups']=true;
        elseif (in_array($f,['server','plan','audience'],true) && $action==='search') {$n['screen']='input';$n['input']='search';}
        elseif (in_array($f,['server','plan','audience'],true) && preg_match('/^page_([0-9]+)$/D',$action,$m)) $n['after']=achbotPromotionInputInt($m[1]);
        elseif (preg_match('/^pick_([a-z_0-9]+)$/D',$action,$m)) {
            $v=$m[1];
            if ($f==='route' && isset(achbotPromoGuideRoutes()[$v])) $filter[$key]=$v;
            elseif ($f==='audience' && in_array($v,achbotPromotionReportAudienceFilters(),true)) $filter[$key]=$v;
            elseif (in_array($f,['server','plan','audience'],true)) {
                $id=achbotPromotionInputInt($v,1);
                $list=match($f){'server'=>'servers','plan'=>'plans','audience'=>'segments'};
                if (!achbotPromoGuideList($db,$list,0,'',[$id],true)) throw new DomainException('promotion_target_unavailable');
                $filter[$key]=$id;
            } else throw new DomainException('promotion_editor_stale');
            $n=['screen'=>'filters'];
        } else throw new DomainException('promotion_editor_stale');
    } else throw new DomainException('promotion_editor_stale');
    $e['report']=$n;$e['field']=$n['screen']==='input'?'report_input':null;
}
function achbotPromoReportEditorInput(array &$e,string $text,int $now): void {
    $n=$e['report'];if ($n['screen']!=='input') throw new DomainException('promotion_editor_stale');
    if ($n['input']==='advanced') {$e['draft']['filter']=achbotPromotionInputReportFilter($text,$now);$n=['screen'=>'result'];}
    elseif ($n['input']==='days') {
        $days=achbotPromotionInputInt(achbotPromoGuideDigits($text),1,intdiv(PHP_INT_MAX,86400));
        $e['draft']['filter']['since']=max(0,$now-$days*86400);$n=['screen'=>'filters'];
    } elseif ($n['input']==='search') {
        $query=trim($text);if ($query==='' || !mb_check_encoding($query,'UTF-8')) throw new InvalidArgumentException('promotion_search');
        $n['query']=$query;$n['after']=0;$n['screen']='select';
    }
    $e['report']=$n;$e['field']=null;
}
function achbotPromotionEmit(array $view,bool $callback): void {
    global $from_id,$message_id;
    if ($callback) \AchBot\Telegram\Conversation\replaceTransient((int)$from_id,(int)$message_id,$view[0],$view[1]);
    else sendMessage($view[0],$view[1],'HTML');
}
function achbotPromotionEditorTransition(array $cached,array|Closure|null $editor,?callable $save=null): bool {
    global $connection,$from_id,$admin,$update;
    $actor=(int)$from_id;$primary=(int)$admin;$event=$update->update_id??null;
    if (!is_int($event) || $event<=0) return false;
    if (($cached['step']??'')==='promoEdit' && \AchBot\Telegram\Conversation\editorOpeningGeneration($cached)===null) return false;
    $encode=static function(array $state) use($event): string {
        $state['update']=$event;$state['opened_at']=time();
        return achbotServiceJson($state);
    };
    $temp=$editor instanceof Closure?static fn()=>$encode($editor()):($editor===null?null:$encode($editor));
    return \AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$cached,$editor===null?'none':'promoEdit',$temp,
        static function(mysqli $db,array $locked) use($actor,$primary,$save): void {
            achbotPromotionAdminRequireActor($db,$actor,$primary);
            if ($save!==null) $save($db,$locked);
        },$update)!==null;
}
// Keep business content out of Telegram's ephemeral conversation state.
function achbotPromotionBusinessTransition(array $cached,array &$editor,bool $write): bool {
    global $from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;
    $expected=$editor['draft_revision']??null;
    $key=$editor['draft_key']??bin2hex(random_bytes(16));
    $revision=$write?bin2hex(random_bytes(16)):$expected;
    if ($revision===null) throw new DomainException('promotion_editor_stale');
    $draft=$editor['draft'];
    $nav=['token'=>$editor['token'],'field'=>$editor['field'],'draft_key'=>$key,'draft_revision'=>$revision,'guide'=>$editor['guide']??['screen'=>'home']];
    if (isset($editor['nav'])) $nav['nav']=$editor['nav'];
    $ok=achbotPromotionEditorTransition($cached,$nav,
        static function(mysqli $db) use($actor,$primary,$key,$expected,$revision,$draft,$write):void {
            if ($write) achbotPromotionDraftWriteLocked($db,$actor,$primary,$key,$expected,$revision,$draft);
            else {
                $row=achbotPromotionDraftRead($db,$actor,$primary,$key,true);
                if (!$row || $row['state']!=='open' || !hash_equals($row['revision'],$revision))
                    throw new DomainException('promotion_editor_stale');
            }
        });
    if ($ok) {$editor['draft_key']=$key;$editor['draft_revision']=$revision;}
    return $ok;
}
/** The origin is an exact list cursor, with private search terms kept in
 * the existing actor state. Subject zero is reserved for a new draft. */
function achbotPromotionListNavigation(string $mode,int $id,int $after,string $marker,?array $editor): array {
    $query=null;$archived=$marker==='a';
    if (strlen($marker)===16) {
        if (($editor['draft']['mode']??null)!=='search' ||
            ($editor['draft']['list_mode']??null)!==$mode ||
            !hash_equals($editor['token'],$marker) || !is_string($editor['draft']['query']??null))
            throw new DomainException('promotion_editor_stale');
        $query=$editor['draft']['query'];$archived=!empty($editor['draft']['archived']);
    }
    return ['token'=>bin2hex(random_bytes(8)),'mode'=>$mode,'id'=>$id,
        'back'=>['kind'=>'list','after'=>$after,'query'=>$query,'archived'=>$archived]];
}
function achbotPromotionReturnView(mysqli $db,array $nav): array {
    $back=$nav['back'];$mode=$nav['mode'];$e=null;
    if ($back['kind']==='dependency') {
        $e=achbotPromotionBrowseState($back['parent']);
        $view=achbotPromotionDependencyView($db,$back['group'],$back['page']);
    } else {
        if ($back['query']!==null) $e=['token'=>bin2hex(random_bytes(8)),'draft'=>[
            'mode'=>'search','list_mode'=>$mode,'query'=>$back['query'],'archived'=>$back['archived']],'field'=>null];
        $view=achbotPromotionListView($db,$mode,$back['after'],$back['query'],$e['token']??null,$back['archived']);
    }
    return [$e,$view];
}
$promoActor=(int)$from_id;$promoPrimary=(int)$admin;$promoCallback=isset($update->callback_query);$promoNow=time();
if (!\AchBot\Telegram\Conversation\source($update,$promoActor,$promoCallback) ||
    ($promoCallback && !\AchBot\Telegram\Conversation\verifiedCallback($update,$promoActor,(int)$message_id)) ||
    !achbotAdminCanFor($connection,$promoActor,$promoPrimary,'operations')) {
    achbotAdminDeny();return;
}
try {
    if (!achbotDiscountStorageReady($connection)) throw new RuntimeException('promotion_storage');
    $promoStep=($userInfo['step']??'')==='promoEdit';
    $promoEditor=$promoStep?json_decode((string)$userInfo['temp'],true,512,JSON_THROW_ON_ERROR):null;
    if (achbotGroupRoute($userInfo,$promoEditor,$promoCallback,(string)($data??''),(string)($text??''),$promoNow)) return;
    if (achbotCommercialRoute($userInfo,$promoEditor,$promoCallback,(string)($data??''),(string)($text??''),$promoNow)) return;
    // A detail's return location is carried in the existing actor-bound
    // conversation. The compact callback carries the exact list cursor;
    // search text remains in the private search state, never in callback data.
    if ($promoCallback && preg_match('/^promoO_(campaign|coupon|gift|topup|segment)_([1-9][0-9]*)_([0-9]+)_(a|n|[a-f0-9]{16})$/D',$data,$m)) {
        $mode=$m[1];$id=achbotPromotionInputInt($m[2],1);$after=achbotPromotionInputInt($m[3]);
        $nav=achbotPromotionListNavigation($mode,$id,$after,$m[4],$promoEditor);
        $view=achbotPromotionDetailView($connection,$mode,$id,nav:$nav);
        if (!achbotPromotionEditorTransition($userInfo,achbotPromotionBrowseState($nav))) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit($view,true);return;
    }
    if ($promoCallback && preg_match('/^promoDO_([1-9][0-9]*)_([0-9]+)_(automation|broadcast_draft)_([1-9][0-9]*)$/D',$data,$m)) {
        require_once __DIR__.'/../../Broadcast/AutomationRoutes.php';
        $group=achbotPromotionInputInt($m[1],1);$page=achbotPromotionInputInt($m[2]);
        $kind=$m[3];$id=achbotPromotionInputInt($m[4],1);
        $refs=achbotPromotionSegmentDependencies($connection,$group,$promoNow)['references'];
        if (!array_filter($refs,static fn($r)=>$r['kind']===$kind && (int)$r['id']===$id))
            throw new DomainException('promotion_editor_stale');
        $origin=['kind'=>'dependency','group'=>$group,'page'=>$page,'subject'=>$kind,'id'=>$id,
            'parent'=>achbotPromotionNavigation($promoEditor,'segment',$group),'token'=>bin2hex(random_bytes(8))];
        [$next,$temp]=achbotBroadcastNavigationDestination($origin,$update);
        if (\AchBot\Telegram\Conversation\transitionEditor($connection,$promoActor,$userInfo,$next,$temp,
            static fn(mysqli $db)=>achbotPromotionAdminRequireActor($db,$promoActor,$promoPrimary),$update)===null)
            throw new DomainException('promotion_editor_stale');
        if ($kind==='automation') achbotAutomationRuleView($connection,$promoActor,(int)$message_id,$id);
        else achbotAutomationDraftView($connection,$promoActor,(int)$message_id,$id);
        return;
    }
    if ($promoCallback && preg_match('/^promoDepReturn_([a-f0-9]{16})$/D',$data,$m)) {
        require_once __DIR__.'/../../Broadcast/Storage.php';
        $origin=achbotBroadcastNavigation($userInfo);
        if (($origin['kind']??null)!=='dependency' || !hash_equals($origin['token'],$m[1]))
            throw new DomainException('promotion_editor_stale');
        $view=achbotPromotionDependencyView($connection,$origin['group'],$origin['page']);
        if (!achbotPromotionEditorTransition($userInfo,achbotPromotionBrowseState($origin['parent'])))
            throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit($view,true);return;
    }
    if ($promoCallback && preg_match('/^promoDO_([1-9][0-9]*)_([0-9]+)_(campaign|coupon|gift|topup)_([1-9][0-9]*)$/D',$data,$m)) {
        $group=achbotPromotionInputInt($m[1],1);$page=achbotPromotionInputInt($m[2]);$mode=$m[3];$id=achbotPromotionInputInt($m[4],1);
        $nav=['token'=>bin2hex(random_bytes(8)),'mode'=>$mode,'id'=>$id,
            'back'=>['kind'=>'dependency','group'=>$group,'page'=>$page,
                'parent'=>achbotPromotionNavigation($promoEditor,'segment',$group)]];
        $view=achbotPromotionDetailView($connection,$mode,$id,nav:$nav);
        if (!achbotPromotionEditorTransition($userInfo,achbotPromotionBrowseState($nav))) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit($view,true);return;
    }
    if ($promoCallback && preg_match('/^promoBack_([a-f0-9]{16})$/D',$data,$m)) {
        $nav=$promoEditor['nav']??null;
        if (!$promoStep || ($promoEditor['draft']['mode']??null)!=='browse' || !is_array($nav) ||
            !hash_equals($nav['token'],$m[1])) throw new DomainException('promotion_editor_stale');
        [$e,$view]=achbotPromotionReturnView($connection,$nav);
        if (!achbotPromotionEditorTransition($userInfo,$e)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit($view,true);return;
    }
    if ($promoCallback && $data==='promoHome') {
        if (($promoStep || ($userInfo['step']??null)==='broadcastBrowse') && !achbotPromotionEditorTransition($userInfo,null)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionHomeView(),true);return;
    }
    if ($promoCallback && preg_match('/^promoDrafts_(0|[a-f0-9]{32})$/D',$data,$m)) {
        if ($promoStep && !achbotPromotionEditorTransition($userInfo,null)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionDraftsView($connection,$promoActor,$promoPrimary,$m[1]==='0'?null:$m[1]),true);return;
    }
    if ($promoCallback && preg_match('/^promoResume_([a-f0-9]{32})$/D',$data,$m)) {
        $row=achbotPromotionDraftRead($connection,$promoActor,$promoPrimary,$m[1]);
        if (!$row || $row['state']!=='open') throw new DomainException('promotion_editor_stale');
        if (in_array($row['mode'],['segment','campaign','coupon'],true)) {achbotGroupRouteShow($userInfo,achbotGroupDraftBrowse($row,$row['mode']),true,$promoNow);return;}
        $e=['token'=>bin2hex(random_bytes(8)),'draft'=>$row['draft'],'field'=>null,
            'draft_key'=>$row['draft_key'],'draft_revision'=>$row['revision']];
        if (($promoEditor['draft_key']??null)===$row['draft_key'] && isset($promoEditor['nav'])) $e['nav']=$promoEditor['nav'];
        if (!achbotPromotionBusinessTransition($userInfo,$e,false)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromoGuideView($connection,$e),true);return;
    }
    if ($promoCallback && preg_match('/^promoList_(campaign|coupon|gift|topup|segment|report)_([0-9]+)$/D',$data,$m)) {
        $e=null;
        if ($m[1]==='report' && $promoStep && ($promoEditor['draft']['mode']??null)==='search' &&
            ($promoEditor['draft']['list_mode']??null)==='report' && isset($promoEditor['draft']['report_filter']))
            $e=['token'=>bin2hex(random_bytes(8)),'draft'=>['mode'=>'search','list_mode'=>'report','query'=>null,
                'report_filter'=>$promoEditor['draft']['report_filter']],'field'=>null];
        if ($promoStep && !achbotPromotionEditorTransition($userInfo,$e)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionListView($connection,$m[1],achbotPromotionInputInt($m[2]),null,$e['token']??null),true);return;
    }
    if ($promoCallback && preg_match('/^promoArchive_(campaign|coupon|gift|topup|segment)_([0-9]+)$/D',$data,$m)) {
        if ($promoStep && !achbotPromotionEditorTransition($userInfo,null)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionListView($connection,$m[1],achbotPromotionInputInt($m[2]),null,null,true),true);return;
    }
    if ($promoCallback && preg_match('/^promoDep_([1-9][0-9]*)_([0-9]+)$/D',$data,$m)) {
        achbotPromotionEmit(achbotPromotionDependencyView($connection,achbotPromotionInputInt($m[1],1),achbotPromotionInputInt($m[2])),true);return;
    }
    if ($promoCallback && preg_match('/^promoSearch_(archived_)?(campaign|coupon|gift|topup|segment|report)$/D',$data,$m)) {
        $archived=$m[1]!=='';
        $e=['token'=>bin2hex(random_bytes(8)),'draft'=>['mode'=>'search','list_mode'=>$m[2],'archived'=>$archived],'field'=>'query'];
        if ($m[2]==='report' && $promoStep && ($promoEditor['draft']['mode']??null)==='search' &&
            ($promoEditor['draft']['list_mode']??null)==='report' && isset($promoEditor['draft']['report_filter']))
            $e['draft']['report_filter']=$promoEditor['draft']['report_filter'];
        if (!achbotPromotionEditorTransition($userInfo,$e)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit([achbotMessage('payment.promotions.search_prompt'),achbotPromotionKeyboard([
            [achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),($archived?'promoArchive_':'promoList_').$m[2].'_0')]
        ])],true);return;
    }
    if ($promoCallback && preg_match('/^promoCT_([1-9][0-9]*)_([01])_([a-f0-9]{16})_([1-9][0-9]*)_([a-f0-9]{16})$/D',$data,$m)) {
        $nav=achbotPromotionListNavigation('coupon',achbotPromotionInputInt($m[1],1),achbotPromotionInputInt($m[4],1),$m[5],$promoEditor);
        if ($nav['back']['archived']) throw new DomainException('promotion_editor_stale');
        achbotDiscountAdminToggle($connection,$promoActor,$promoPrimary,$nav['id'],(int)$m[2],$m[3]);
        $view=achbotPromotionListView($connection,'coupon',$nav['back']['after'],$nav['back']['query'],$m[5]);
        alert(achbotMessage((int)$m[2]?'payment.discount_administration.add_discount_code.alert.979e079c2c':
            'payment.discount_administration.add_discount_code.alert.8b32b4f3d7'));
        achbotPromotionEmit($view,true);return;
    }
    if ($promoCallback && preg_match('/^promoSearchPage_([a-f0-9]{16})_([0-9]+)$/D',$data,$m)) {
        if (!$promoStep || ($promoEditor['draft']['mode']??null)!=='search' ||
            !hash_equals($promoEditor['token'],$m[1]) || (!is_string($promoEditor['draft']['query']??null) &&
                !(($promoEditor['draft']['list_mode']??null)==='report' && array_key_exists('query',$promoEditor['draft']) &&
                    $promoEditor['draft']['query']===null && isset($promoEditor['draft']['report_filter']))))
            throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionListView($connection,$promoEditor['draft']['list_mode'],achbotPromotionInputInt($m[2]),
            $promoEditor['draft']['query'],$promoEditor['token'],!empty($promoEditor['draft']['archived'])),true);return;
    }
    if ($promoCallback && preg_match('/^promoV_([cogts])_([1-9][0-9]*)_([0-9]+)_([0-9]+|x)_([a-f0-9]{16})$/D',$data,$m)) {
        $mode=['c'=>'campaign','g'=>'gift','t'=>'topup','s'=>'segment','o'=>'coupon'][$m[1]];
        achbotPromotionEmit(achbotPromotionDetailView($connection,$mode,achbotPromotionInputInt($m[2],1),
            achbotPromotionInputInt($m[3]),$m[4]==='x'?null:achbotPromotionInputInt($m[4]),$m[5],
            achbotPromotionNavigation($promoEditor,$mode,achbotPromotionInputInt($m[2],1))),true);return;
    }
    if ($promoCallback && preg_match('/^promoView_(campaign|coupon|gift|topup|segment)_([1-9][0-9]*)$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[2],1);$nav=achbotPromotionUserNavigation($userInfo,$m[1],$id);
        $view=achbotPromotionDetailView($connection,$m[1],$id,nav:$nav);
        if (($nav!==null && ($promoEditor['draft']['mode']??null)!=='browse' ||
             $nav===null && ($promoEditor['draft']['mode']??null)==='browse') &&
            !achbotPromotionEditorTransition($userInfo,achbotPromotionBrowseState($nav))) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit($view,true);return;
    }
    if ($promoCallback && preg_match('/^promoReport(Filter)?_([1-9][0-9]*)(?:_([0-9]+)(?:_([a-f0-9]{16}))?)?$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[2],1);
        if (!($reportRule=achbotProviderRow($connection,'SELECT id,rule_mode FROM discounts WHERE id=?','i',[$id]))) throw new DomainException('promotion_missing');
        $back=['after'=>achbotPromotionInputInt($m[3]??'0'),'query'=>null];$filter=[];
        if (isset($m[4])) {
            if (!$promoStep || ($promoEditor['draft']['mode']??null)!=='search' ||
                ($promoEditor['draft']['list_mode']??null)!=='report' || !hash_equals($promoEditor['token'],$m[4]))
                throw new DomainException('promotion_editor_stale');
            $back['query']=$promoEditor['draft']['query']??null;
            $filter=$promoEditor['draft']['report_filter']??[];
        }
        $walletReport=in_array($reportRule['rule_mode'],['gift','topup'],true);
        if ($walletReport) foreach (['route','server','plan'] as $f) unset($filter[$f]);
        $e=['token'=>bin2hex(random_bytes(8)),'draft'=>['mode'=>'report','id'=>$id,'filter'=>$filter,'back'=>$back,'wallet'=>$walletReport],
            'report'=>['screen'=>$m[1]==='Filter'?'filters':'result'],'field'=>null];
        if ($reportRule['rule_mode']==='campaign') $e['draft']['campaign']=true;
        if ($reportRule['rule_mode']==='coupon') $e['draft']['coupon']=true;
        if (!isset($m[3]) && ($nav=achbotPromotionNavigation($promoEditor,$reportRule['rule_mode'],$id))!==null) $e['nav']=$nav;
        $view=achbotPromoReportEditorView($connection,$e);
        if (!achbotPromotionEditorTransition($userInfo,$e)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit($view,true);return;
    }
    if ($promoCallback && preg_match('/^promoRF_([a-f0-9]{16})_([a-z_0-9]+)$/D',$data,$m)) {
        if (!$promoStep || ($promoEditor['draft']['mode']??null)!=='report' ||
            !hash_equals($promoEditor['token'],$m[1])) throw new DomainException('promotion_editor_stale');
        if ($m[2]==='list' && isset($promoEditor['nav'])) {
            $nav=$promoEditor['nav'];$e=achbotPromotionBrowseState($nav);
            $view=achbotPromotionDetailView($connection,$nav['mode'],$nav['id'],nav:$nav);
        } elseif ($m[2]==='list') {
            $back=$promoEditor['draft']['back'];
            $e=['token'=>bin2hex(random_bytes(8)),'draft'=>['mode'=>'search','list_mode'=>'report','query'=>$back['query'],
                'report_filter'=>$promoEditor['draft']['filter']],'field'=>null];
            $view=achbotPromotionListView($connection,'report',$back['after'],$back['query'],$e['token']);
        } else {
            $e=$promoEditor;achbotPromoReportEditorAction($connection,$e,$m[2],$promoNow);
            $e['token']=bin2hex(random_bytes(8));$view=achbotPromoReportEditorView($connection,$e);
        }
        if (!achbotPromotionEditorTransition($userInfo,$e)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit($view,true);return;
    }
    if ($promoCallback && preg_match('/^promoEdit_(campaign|coupon|gift|topup|segment)_([0-9]+)(?:_([0-9]+)_(n|[a-f0-9]{16}))?$/D',$data,$m)) {
        $mode=$m[1];$id=achbotPromotionInputInt($m[2]);
        if ($mode==='segment') {
            $s=$id?achbotSegmentRead($connection,$id,$promoNow):null;
            if ($id && !$s) throw new DomainException('promotion_missing');
            $draft=['mode'=>'segment','id'=>$id?:null,'revision'=>$s['revision']??null,'title'=>$s['title']??'',
                'definition'=>$s['definition']??['kind'=>'everyone']];
        } else {
            $r=$id?achbotPromotionAdminRule($connection,$id,$mode):null;
            if ($id && !$r) throw new DomainException('promotion_missing');
            $draft=achbotPromotionAdminDraft($r,$mode,$promoNow);
        }
        $e=['token'=>bin2hex(random_bytes(8)),'draft'=>$draft,'field'=>null];
        if (isset($m[3])) {
            if ($id!==0) throw new DomainException('promotion_editor_stale');
            $nav=achbotPromotionListNavigation($mode,0,achbotPromotionInputInt($m[3]),$m[4],$promoEditor);
        } else $nav=achbotPromotionUserNavigation($userInfo,$mode,$id);
        if ($mode==='segment') {
            $e=achbotGroupWorking($draft,null,$nav,$id?'home':'name');
            if (!$id) $e['initial_name']=true;
            achbotGroupRouteShow($userInfo,$e,true,$promoNow);return;
        }
        if (in_array($mode,['campaign','coupon'],true)) {
            achbotCommercialShow($userInfo,achbotCommercialWorking($draft,null,$nav),true,$promoNow);return;
        }
        if ($nav!==null) $e['nav']=$nav;
        if (!achbotPromotionBusinessTransition($userInfo,$e,true)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromoGuideView($connection,$e),true);return;
    }
    if ($promoCallback && preg_match('/^promoAsk_segment_(archive|restore)_([1-9][0-9]*)_([a-f0-9]{24})$/D',$data,$m)) {
        achbotPromotionEmit(achbotPromotionGroupStateView($connection,achbotPromotionInputInt($m[2],1),$m[1]==='restore',$promoNow,0,$m[3]),true);return;
    }
    if ($promoCallback && preg_match('/^promoGA_([ar])_([1-9][0-9]*)_([0-9]+)_x_([a-f0-9]{16})$/D',$data,$m)) {
        achbotPromotionEmit(achbotPromotionGroupStateView($connection,achbotPromotionInputInt($m[2],1),$m[1]==='r',$promoNow,
            achbotPromotionInputInt($m[3]),null,$m[4]),true);return;
    }
    if ($promoCallback && preg_match('/^promoAsk_(campaign|gift|topup)_(archive|end)_([1-9][0-9]*)_([a-f0-9]{24})$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[3],1);
        $action='promoState_'.$m[2].'_'.$id.'_'.$m[4];
        achbotPromotionEmit([achbotMessage($m[1]==='campaign'?($m[2]==='end'?'payment.campaigns.confirm_end':'payment.campaigns.confirm_archive'):(in_array($m[1],['gift','topup'],true)?'payment.promotions.wallet_confirm_permanent':'payment.promotions.confirm_permanent')),achbotPromotionKeyboard([
            [achbotPromotionButton(achbotMessage('payment.promotions.confirm'),$action)],
            [achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoView_'.$m[1].'_'.$id)]
        ])],true);return;
    }
    if ($promoCallback && preg_match('/^promoState_(enable|pause|end|archive)_([1-9][0-9]*)_([a-f0-9]{24})$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[2],1);
        $r=achbotProviderRow($connection,'SELECT rule_mode FROM discounts WHERE id=?','i',[$id]);
        if ($r && $r['rule_mode']==='campaign' && $m[1]==='enable') {
            achbotCommercialOpenResume($userInfo,$id,$m[3],$promoNow);return;
        }
        $nav=$r?achbotPromotionNavigation($promoEditor,$r['rule_mode'],$id):null;
        if (!achbotPromotionEditorTransition($userInfo,achbotPromotionBrowseState($nav),static function(mysqli $db) use($promoActor,$promoPrimary,$id,$m,$promoNow):void {
            achbotPromotionAdminStateLocked($db,$promoActor,$promoPrimary,$id,$m[1],$m[3],$promoNow);
        })) throw new DomainException('promotion_editor_stale');
        $r=achbotProviderRow($connection,'SELECT rule_mode FROM discounts WHERE id=?','i',[$id]);
        achbotPromotionEmit(achbotPromotionDetailView($connection,$r['rule_mode'],$id,nav:$nav),true);return;
    }
    if ($promoCallback && preg_match('/^promoSegmentRestore_([1-9][0-9]*)_([a-f0-9]{24})$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[1],1);$nav=achbotPromotionNavigation($promoEditor,'segment',$id);
        if (!achbotPromotionEditorTransition($userInfo,achbotPromotionBrowseState($nav),static function(mysqli $db) use($promoActor,$promoPrimary,$id,$m,$promoNow):void {
            $s=achbotSegmentAdminRecord($db,$id,$promoNow,true);
            if (!$s || !$s['archived'] || !hash_equals(substr($s['revision'],0,24),$m[2])) throw new DomainException('promotion_editor_stale');
            achbotSegmentRestoreLocked($db,$promoActor,$promoPrimary,$id,$s['revision'],$promoNow);
        })) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionDetailView($connection,'segment',$id,nav:$nav),true);return;
    }
    if ($promoCallback && preg_match('/^promoSegmentArchive_([1-9][0-9]*)_([a-f0-9]{24})$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[1],1);$nav=achbotPromotionNavigation($promoEditor,'segment',$id);
        if (!achbotPromotionEditorTransition($userInfo,achbotPromotionBrowseState($nav),static function(mysqli $db) use($promoActor,$promoPrimary,$id,$m,$promoNow):void {
            $s=achbotSegmentRead($db,$id,$promoNow,true);
            if (!$s || !hash_equals(substr($s['revision'],0,24),$m[2])) throw new DomainException('promotion_editor_stale');
            achbotSegmentWriteLocked($db,$promoActor,$promoPrimary,$id,$s['revision'],$s['title'],$s['definition'],$promoNow,true);
        })) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionDetailView($connection,'segment',$id,nav:$nav),true);return;
    }
    if ($promoStep && isset($promoEditor['draft_key'])) {
        $row=achbotPromotionDraftRead($connection,$promoActor,$promoPrimary,$promoEditor['draft_key']);
        if (!$row || $row['state']!=='open' || !hash_equals($row['revision'],$promoEditor['draft_revision']))
            throw new DomainException('promotion_editor_stale');
        if (in_array($row['mode'],['segment','campaign','coupon'],true)) throw new DomainException('promotion_editor_stale');
        $promoEditor['draft']=$row['draft'];
    }
    if (!$promoStep || !is_array($promoEditor) || !is_array($promoEditor['draft']??null))
        throw new DomainException('promotion_editor_stale');
    $draft=$promoEditor['draft'];
    if (!$promoCallback && $draft['mode']==='search' && $promoEditor['field']==='query') {
        $query=trim($text);
        if ($query==='' || !mb_check_encoding($query,'UTF-8')) throw new InvalidArgumentException('promotion_search');
        $promoEditor['draft']['query']=$query;$promoEditor['field']=null;
        $promoEditor['token']=bin2hex(random_bytes(8));
        if (!achbotPromotionEditorTransition($userInfo,$promoEditor)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionListView($connection,$draft['list_mode'],0,$query,$promoEditor['token'],!empty($draft['archived'])),false);return;
    }
    if (!$promoCallback && $draft['mode']==='report' && $promoEditor['field']==='report_input') {
        $e=$promoEditor;achbotPromoReportEditorInput($e,$text,$promoNow);
        $e['token']=bin2hex(random_bytes(8));$view=achbotPromoReportEditorView($connection,$e);
        if (!achbotPromotionEditorTransition($userInfo,$e)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit($view,false);return;
    }
    if (!$promoCallback && $draft['mode']==='browse') return true;
    if (!isset($promoEditor['draft_key'])) throw new DomainException('promotion_editor_stale');
    if ($promoCallback && preg_match('/^promoG_([a-f0-9]{16})_([a-z_0-9]+)$/D',$data,$m) &&
        hash_equals($promoEditor['token'],$m[1])) {
        $write=achbotPromoGuideAction($connection,$promoEditor,$m[2],$promoNow);
        $promoEditor['token']=bin2hex(random_bytes(8));
        if (!achbotPromotionBusinessTransition($userInfo,$promoEditor,$write)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromoGuideView($connection,$promoEditor),true);return;
    }
    if (!$promoCallback && ($promoEditor['field']??null)==='guide') {
        $write=achbotPromoGuideInput($promoEditor,$text,$promoNow);
        $promoEditor['token']=bin2hex(random_bytes(8));
        if (!achbotPromotionBusinessTransition($userInfo,$promoEditor,$write)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromoGuideView($connection,$promoEditor),false);return;
    }

    if ($promoCallback && preg_match('/^promoA_([a-f0-9]{16})_(apply|activate)_([a-f0-9]{24})$/D',$data,$m) &&
        hash_equals($promoEditor['token'],$m[1])) {
        $id=0;$key=$promoEditor['draft_key'];
        $nav=achbotPromotionNavigation($promoEditor,$draft['mode'],(int)$draft['id']);
        $lease=null;
        if (in_array($draft['mode'],['coupon','gift'],true) && $draft['id']===null) {
            $lease=achbotDiscountCodeLease($connection,$draft['code']);
            if ((int)(achbotProviderRow($connection,'SELECT GET_LOCK(?,0) AS acquired','s',[$lease])['acquired']??0)!==1)
                throw new DomainException('discount_code_busy');
        }
        try {
            $next=$nav===null?null:static function() use(&$nav,&$id): array {
                $nav['id']=$id;
                return achbotPromotionBrowseState($nav);
            };
            if (!achbotPromotionEditorTransition($userInfo,$next,static function(mysqli $db) use($promoActor,$promoPrimary,$key,$m,$promoNow,&$id):void {
                $id=achbotPromotionDraftApplyLocked($db,$promoActor,$promoPrimary,$key,$m[2],$m[3],$promoNow);
            })) throw new DomainException('promotion_editor_stale');
        } finally {
            if ($lease!==null) {try {$q=achbotProviderStatement($connection,'SELECT RELEASE_LOCK(?)','s',[$lease]);$q->close();} catch (Throwable $e) {}}
        }
        if ($draft['mode']==='coupon' && $nav===null) {
            achbotPromotionEmit([achbotMessage('payment.promotions.saved'),achbotPromotionKeyboard([
                [achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'editDiscount'.$id)]])],true);
        } else achbotPromotionEmit(achbotPromotionDetailView($connection,$draft['mode'],$id,nav:$nav),true);
        return;
    }
    if ($promoCallback && preg_match('/^promoD_([a-f0-9]{16})$/D',$data,$m) &&
        hash_equals($promoEditor['token'],$m[1])) {
        $nav=achbotPromotionNavigation($promoEditor,$draft['mode'],(int)$draft['id']);
        if ($nav!==null && $nav['id']===0) [$next,$view]=achbotPromotionReturnView($connection,$nav);
        else {$next=achbotPromotionBrowseState($nav);$view=null;}
        if (!achbotPromotionEditorTransition($userInfo,$next,static function(mysqli $db) use($promoActor,$promoPrimary,$promoEditor):void {
            achbotPromotionDraftDiscardLocked($db,$promoActor,$promoPrimary,$promoEditor['draft_key'],$promoEditor['draft_revision']);
        })) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit($view??($nav!==null?achbotPromotionDetailView($connection,$nav['mode'],$nav['id'],nav:$nav):
            achbotPromotionDraftsView($connection,$promoActor,$promoPrimary)),true);return;
    }
    $previewPage=$promoCallback && preg_match('/^promoP_([a-f0-9]{16})_([0-9]+)_([0-9]+|x)_([a-f0-9]{16})$/D',$data,$pg);
    $previewOpen=$promoCallback && preg_match('/^promoE_([a-f0-9]{16})_preview$/D',$data,$pv);
    if ($previewPage || $previewOpen) {
        $token=$previewPage?$pg[1]:$pv[1];
        if (!hash_equals($promoEditor['token'],$token)) throw new DomainException('promotion_editor_stale');
        $action=in_array($draft['mode'],['campaign','coupon','gift','topup'],true) && $draft['id']===null?'activate':'apply';
        $facts=achbotPromotionDraftPreview($connection,$promoActor,$promoPrimary,$promoEditor['draft_key'],$action,$promoNow,!$previewPage,true);
        if ($facts['draft']!==$draft) throw new DomainException('promotion_editor_stale');
        if ($previewPage) $facts['count']=$facts['count_available'] && $pg[3]!=='x'?achbotPromotionInputInt($pg[3]):null;
        $pages=achbotPromotionRichPreviewPages(achbotPromotionPreviewSections($connection,$draft,$facts['candidate'],$facts,$promoNow,
            achbotMessage('payment.promotions.guide_draft_status')));
        $rows=[];
        if ($facts['token']!==null)
            $rows[]=[achbotPromotionButton($action==='activate'?achbotMessage($draft['mode']==='coupon'?'payment.promotions.activate_coupon':'payment.promotions.draft_activate'):achbotMessage('payment.promotions.draft_apply'),'promoA_'.$promoEditor['token'].'_'.$action.'_'.$facts['token'])];
        $rows[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoResume_'.$promoEditor['draft_key'])];
        achbotPromotionEmit(achbotPromotionRichPreviewView($pages,$rows,$facts['identity'],'promoP_'.$token.'_',$facts['count'],
            $previewPage?achbotPromotionInputInt($pg[2]):0,$previewPage?$pg[4]:null),true);return;
    }
    if ($promoCallback && preg_match('/^promoE_([a-f0-9]{16})_([a-z]+)$/D',$data,$m) && hash_equals($promoEditor['token'],$m[1])) {
        $field=$m[2];
        if ($field==='save') {
            if (!achbotPromotionEditorTransition($userInfo,null)) throw new DomainException('promotion_editor_stale');
            achbotPromotionEmit(achbotPromotionDraftsView($connection,$promoActor,$promoPrimary,null,achbotMessage('payment.promotions.draft_saved')),true);return;
        }
        if ($field==='discard') {
            achbotPromotionEmit([achbotMessage('payment.promotions.draft_discard_confirm'),achbotPromotionKeyboard([
                [achbotPromotionButton(achbotMessage('payment.promotions.confirm'),'promoD_'.$promoEditor['token'])],
                [achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoResume_'.$promoEditor['draft_key'])]
            ])],true);return;
        }
        if (!isset(achbotPromotionEditorFields($draft['mode'],in_array($draft['mode'],['coupon','gift'],true) && $draft['id']===null)[$field])) throw new DomainException('promotion_editor_stale');
        $promoEditor['field']=$field;$promoEditor['token']=bin2hex(random_bytes(8));
        if (!achbotPromotionBusinessTransition($userInfo,$promoEditor,false)) throw new DomainException('promotion_editor_stale');
        $prompt=achbotPromotionEditorPrompt($field,$draft['mode']);
        $value=achbotPromotionEditorLabel(achbotPromotionEditorValue($draft,$field),600);
        if (is_array($prompt)) {
            $prompt['blocks'][]=['type'=>'paragraph','text'=>achbotMessage('payment.promotions.current_value',['value'=>$value])];
        } else $prompt.="\n\n".achbotMessageHtml('payment.promotions.current_value',['value'=>$value]);
        if (in_array($field,['servers','plans','categories','segments'],true)) {
            $table=['servers'=>'server_info','plans'=>'server_plans','categories'=>'server_categories','segments'=>'customer_segments'][$field];
            $where=$field==='segments'?'archived_at IS NULL':'active=1';
            $rows=$connection->query('SELECT id,title FROM '.$table.' WHERE '.$where.' ORDER BY id LIMIT 20');
            $examples=[];foreach ($rows as $row) $examples[]='#'.$row['id'].' '.achbotPromotionEditorLabel($row['title'],45);
            if ($examples) $prompt.="\n\n".achbotMessageHtml('payment.promotions.scope_examples',['items'=>implode("\n",$examples)]);
        }
        sendMessage($prompt,$cancelKey,'HTML');return;
    }
    if (!$promoCallback && is_string($promoEditor['field']??null)) {
        $promoEditor['draft']=achbotPromotionEditorApply($draft,$promoEditor['field'],$text,$promoNow);
        $promoEditor['field']=null;$promoEditor['token']=bin2hex(random_bytes(8));
        if (!achbotPromotionBusinessTransition($userInfo,$promoEditor,true)) throw new DomainException('promotion_editor_stale');
        \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('payment.promotions.input_saved'),$promoActor);
        achbotPromotionEmit(achbotPromoGuideView($connection,$promoEditor),false);return;
    }
    throw new DomainException('promotion_editor_stale');
} catch (Throwable $error) {
    if (!($error instanceof DomainException) && !($error instanceof InvalidArgumentException))
        error_log('achbot_promotion_admin_deferred actor='.$promoActor.' class='.get_class($error));
    if (!$promoCallback && $error instanceof InvalidArgumentException) {
        switch ($error->getMessage()) {
            case 'promotion_title':case 'promotion_public_text':
                $max=$error->getMessage()==='promotion_title' || ($promoEditor['guide']['field']??$promoEditor['field']??null)==='publictitle'?255:4096;
                sendMessage(achbotMessageHtml('payment.promotions.input_length_error',['max'=>$max]),null,'HTML');return;
            case 'promotion_datetime':
                sendMessage(achbotMessage('payment.promotions.input_date_error'),null,'HTML');return;
            case 'promotion_integer':
                sendMessage(achbotMessage('payment.promotions.input_number_error'),null,'HTML');return;
        }
    }
    $reasonText=match($error->getMessage()) {
        'campaign_empty_selection'=>achbotMessage('payment.campaigns.empty_selection'),
        'campaign_no_benefit'=>achbotMessage('payment.campaigns.no_benefit'),
        'coupon_no_benefit'=>achbotMessage('payment.coupons.no_benefit'),
        'promotion_campaign_audience_migration'=>achbotMessage('payment.campaigns.migration_required'),
        'promotion_coupon_audience_migration','promotion_coupon_target_migration','promotion_rule_config_missing'=>achbotMessage('payment.coupons.migration_required'),
        'discount_code_invalid'=>achbotMessage('payment.promotions.guide_code_input'),
        'promotion_group_unavailable'=>achbotMessage('payment.promotions.health_unavailable_group'),
        'promotion_target_unavailable'=>achbotMessage('payment.promotions.health_unavailable_target'),
        'discount_code_exists'=>achbotMessage('payment.promotions.error_code_exists'),
        'promotion_draft_target_changed','promotion_editor_stale','promotion_draft_stale','promotion_preview_stale'=>achbotMessage('payment.promotions.error_stale'),
        'promotion_capacity_changed','promotion_capacity_below_holds_or_restore'=>achbotMessage('payment.promotions.error_capacity_changed'),
        'audience_empty_group'=>achbotMessage('payment.promotions.empty_group_error'),
        'promotion_user_ids'=>achbotMessage('payment.promotions.ids_invalid'),
        'audience_ids'=>achbotMessage('payment.promotions.selection_not_empty'),
        'promotion_schedule'=>achbotMessage('payment.promotions.error_schedule'),
        default=>achbotMessage('payment.promotions.invalid')
    };
    if ($promoCallback) alert($reasonText,true);
    else sendMessage($reasonText,null,'HTML');
    return;
}
