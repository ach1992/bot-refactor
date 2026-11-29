<?php
/** Private promotion operator routes. All durable changes use the existing
 * actor/editor transaction and the shared rule/segment owners. */
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
if (!str_starts_with((string)($data??''),'promo') &&
    (($userInfo['step']??'')!=='promoEdit' || isset($update->callback_query) ||
     !isset($update->message->text) || $text===achbotMessage('legacy_buttons.cancel'))) return true;

require_once __DIR__.'/../PromotionEditor.php';
require_once __DIR__.'/../PromotionReports.php';
require_once __DIR__.'/../../Panel/ProviderRuntime.php';

function achbotPromotionHomeView(): array {
    return [achbotMessage('legacy_buttons.discount_settings'),achbotPromotionKeyboard([
        [achbotPromotionButton(achbotMessage('payment.promotions.coupons'),'discount_codes')],
        [achbotPromotionButton(achbotMessage('payment.promotions.campaigns'),'promoList_campaign_0')],
        [achbotPromotionButton(achbotMessage('payment.promotions.groups'),'promoList_segment_0')],
        [achbotPromotionButton(achbotMessage('payment.promotions.reports'),'promoList_report_0')],
        [achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'managePanel')]
    ])];
}
function achbotPromotionListView(mysqli $db,string $mode,int $after,?string $search=null,?string $token=null): array {
    $segment=$mode==='segment';$report=$mode==='report';
    $sql=$segment?'SELECT id,title FROM customer_segments WHERE id>? AND archived_at IS NULL':
        ("SELECT * FROM discounts WHERE id>?".($report?'':" AND rule_mode='campaign' AND archived_at IS NULL"));
    $types='i';$params=[$after];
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
        $label=$segment||$report?$name:$name.' · '.achbotPromotionStatusLabel(achbotPromotionAdminStatus($row,time()));
        $keys[]=[achbotPromotionButton(achbotPromotionEditorLabel('#'.$id.' '.$label,64),
            $report?'promoReport_'.$id:'promoView_'.$mode.'_'.$id)];
    }
    $prefix=$search!==null?'promoSearchPage_'.$token.'_':'promoList_'.$mode.'_';
    if ($more) $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.next'),$prefix.$id)];
    if ($after>0) $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.first'),$prefix.'0')];
    $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.search'),'promoSearch_'.$mode)];
    if ($search!==null) $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.search_reset'),'promoList_'.$mode.'_0')];
    if (!$report) $keys[]=[achbotPromotionButton(achbotMessage('payment.promotions.create'),'promoEdit_'.$mode.'_0')];
    $keys[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoHome')];
    $title=$segment?achbotMessage('payment.promotions.groups'):($report?achbotMessage('payment.promotions.reports'):achbotMessage('payment.promotions.campaigns'));
    if ($search!==null) $title.="\n".achbotMessageHtml('payment.promotions.search_results',['query'=>$search]);
    return [$title,achbotPromotionKeyboard($keys)];
}
function achbotPromotionDetailView(mysqli $db,string $mode,int $id): array {
    $now=time();$rows=[];
    if ($mode==='segment') {
        $s=achbotSegmentRead($db,$id,$now);
        if (!$s) throw new DomainException('promotion_missing');
        $draft=['mode'=>'segment','title'=>$s['title'],'definition'=>$s['definition']];
        $body=achbotPromotionPreviewDraft($db,$draft,$now);
        $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.edit'),'promoEdit_segment_'.$id)];
        $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.archive'),'promoAsk_segment_archive_'.$id.'_'.substr($s['revision'],0,24))];
    } else {
        $r=achbotPromotionAdminRule($db,$id,'campaign');if (!$r) throw new DomainException('promotion_missing');
        $status=achbotPromotionAdminStatus($r,$now);
        $body=achbotMessageHtml('payment.promotions.status',['name'=>$r['title'],'state'=>achbotPromotionStatusLabel($status)]);
        if (!in_array($status,['ended','archived'],true)) {
            try {
                $draft=achbotPromotionAdminDraft($r,'campaign',$now);
                $preview=achbotPromotionAdminPreview($db,$r,$now);
                if ($preview===null) throw new DomainException('promotion_group_unavailable');
                $body.="\n\n".achbotPromotionCapturedPreviewText($db,$draft,$r,$preview,$now);
                if ($preview && !(int)$r['is_active'])
                    $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.enable'),'promoState_enable_'.$id.'_'.$preview['token'])];
            } catch (DomainException|InvalidArgumentException|JsonException $e) {
                $body.="\n".achbotMessage('payment.promotions.invalid');
            }
            $token=substr(achbotPromotionRuleRevision($r),0,24);
            $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.edit'),'promoEdit_campaign_'.$id)];
            if ((int)$r['is_active']) $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.pause'),'promoState_pause_'.$id.'_'.$token)];
            $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.end_now'),'promoAsk_campaign_end_'.$id.'_'.$token)];
        } elseif ($status==='ended') {
            $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.archive'),'promoAsk_campaign_archive_'.$id.'_'.substr(achbotPromotionRuleRevision($r),0,24))];
        }
        $rows[]=[achbotPromotionButton(achbotMessage('payment.promotions.reports'),'promoReport_'.$id)];
    }
    $rows[]=[achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoList_'.$mode.'_0')];
    return [$body,achbotPromotionKeyboard($rows)];
}
function achbotPromotionReportView(mysqli $db,int $id,array $filter=[]): array {
    $r=achbotProviderRow($db,'SELECT title,hash_id FROM discounts WHERE id=?','i',[$id]);if (!$r) throw new DomainException('promotion_missing');
    $v=achbotPromotionReport($db,$id,...$filter);$args=['name'=>$r['title']??$r['hash_id']];
    foreach ($v as $key=>$value) $args[$key]=$value===-1?achbotMessage('payment.promotions.none'):number_format($value);
    return [achbotMessageHtml('payment.promotions.report',$args).($filter?"\n\n".achbotMessageHtml('payment.promotions.report_filter_active',['filter'=>implode(', ',array_map(static fn($k,$v)=>$k.'='.$v,array_keys($filter),array_values($filter))) ]):''),achbotPromotionKeyboard([
        [achbotPromotionButton(achbotMessage('payment.promotions.report_filter'),'promoReportFilter_'.$id),
         achbotPromotionButton(achbotMessage('payment.promotions.report_reset'),'promoReport_'.$id)],
        [achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoList_report_0')]
    ])];
}
function achbotPromotionEmit(array $view,bool $callback): void {
    global $from_id,$message_id;
    if ($callback) \AchBot\Telegram\Conversation\replaceTransient((int)$from_id,(int)$message_id,$view[0],$view[1]);
    else sendMessage($view[0],$view[1],'HTML');
}
function achbotPromotionEditorTransition(array $cached,?array $editor,?callable $save=null): bool {
    global $connection,$from_id,$admin,$update;
    $actor=(int)$from_id;$primary=(int)$admin;$event=$update->update_id??null;
    if (!is_int($event) || $event<=0) return false;
    if (($cached['step']??'')==='promoEdit' && \AchBot\Telegram\Conversation\editorOpeningGeneration($cached)===null) return false;
    if ($editor!==null) {
        $editor['update']=$event;$editor['opened_at']=time();
    }
    return \AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$cached,$editor===null?'none':'promoEdit',
        $editor===null?null:achbotServiceJson($editor),
        static function(mysqli $db,array $locked) use($actor,$primary,$save): void {
            achbotPromotionAdminRequireActor($db,$actor,$primary);
            if ($save!==null) $save($db,$locked);
        },$update)!==null;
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
    if ($promoCallback && $data==='promoHome') {
        if ($promoStep && !achbotPromotionEditorTransition($userInfo,null)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionHomeView(),true);return;
    }
    if ($promoCallback && preg_match('/^promoList_(campaign|segment|report)_([0-9]+)$/D',$data,$m)) {
        if ($promoStep && !achbotPromotionEditorTransition($userInfo,null)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionListView($connection,$m[1],achbotPromotionInputInt($m[2])),true);return;
    }
    if ($promoCallback && preg_match('/^promoSearch_(campaign|segment|report)$/D',$data,$m)) {
        $e=['token'=>bin2hex(random_bytes(8)),'draft'=>['mode'=>'search','list_mode'=>$m[1]],'field'=>'query'];
        if (!achbotPromotionEditorTransition($userInfo,$e)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit([achbotMessage('payment.promotions.search_prompt'),achbotPromotionKeyboard([
            [achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoList_'.$m[1].'_0')]
        ])],true);return;
    }
    if ($promoCallback && preg_match('/^promoSearchPage_([a-f0-9]{16})_([0-9]+)$/D',$data,$m)) {
        if (!$promoStep || ($promoEditor['draft']['mode']??null)!=='search' ||
            !hash_equals($promoEditor['token'],$m[1]) || !is_string($promoEditor['draft']['query']??null))
            throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionListView($connection,$promoEditor['draft']['list_mode'],achbotPromotionInputInt($m[2]),
            $promoEditor['draft']['query'],$promoEditor['token']),true);return;
    }
    if ($promoCallback && preg_match('/^promoView_(campaign|segment)_([1-9][0-9]*)$/D',$data,$m)) {
        achbotPromotionEmit(achbotPromotionDetailView($connection,$m[1],achbotPromotionInputInt($m[2],1)),true);return;
    }
    if ($promoCallback && preg_match('/^promoReportFilter_([1-9][0-9]*)$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[1],1);
        if (!achbotProviderRow($connection,'SELECT id FROM discounts WHERE id=?','i',[$id])) throw new DomainException('promotion_missing');
        $e=['token'=>bin2hex(random_bytes(8)),'draft'=>['mode'=>'report','id'=>$id],'field'=>'filter'];
        if (!achbotPromotionEditorTransition($userInfo,$e)) throw new DomainException('promotion_editor_stale');
        sendMessage(achbotMessage('payment.promotions.input_report_filter'),$cancelKey,'HTML');return;
    }
    if ($promoCallback && preg_match('/^promoReport_([1-9][0-9]*)$/D',$data,$m)) {
        achbotPromotionEmit(achbotPromotionReportView($connection,achbotPromotionInputInt($m[1],1)),true);return;
    }
    if ($promoCallback && preg_match('/^promoEdit_(campaign|coupon|segment)_([0-9]+)$/D',$data,$m)) {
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
        if (!achbotPromotionEditorTransition($userInfo,$e)) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionEditorView($e),true);return;
    }
    if ($promoCallback && preg_match('/^promoAsk_(campaign|segment)_(archive|end)_([1-9][0-9]*)_([a-f0-9]{24})$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[3],1);
        $action=$m[1]==='segment'?'promoSegmentArchive_'.$id.'_'.$m[4]:'promoState_'.$m[2].'_'.$id.'_'.$m[4];
        achbotPromotionEmit([achbotMessage('payment.promotions.confirm_permanent'),achbotPromotionKeyboard([
            [achbotPromotionButton(achbotMessage('payment.promotions.confirm'),$action)],
            [achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'promoView_'.$m[1].'_'.$id)]
        ])],true);return;
    }
    if ($promoCallback && preg_match('/^promoState_(enable|pause|end|archive)_([1-9][0-9]*)_([a-f0-9]{24})$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[2],1);
        if (!achbotPromotionEditorTransition($userInfo,null,static function(mysqli $db) use($promoActor,$promoPrimary,$id,$m,$promoNow):void {
            achbotPromotionAdminStateLocked($db,$promoActor,$promoPrimary,$id,$m[1],$m[3],$promoNow);
        })) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionDetailView($connection,'campaign',$id),true);return;
    }
    if ($promoCallback && preg_match('/^promoSegmentArchive_([1-9][0-9]*)_([a-f0-9]{24})$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[1],1);
        if (!achbotPromotionEditorTransition($userInfo,null,static function(mysqli $db) use($promoActor,$promoPrimary,$id,$m,$promoNow):void {
            $s=achbotSegmentRead($db,$id,$promoNow,true);
            if (!$s || !hash_equals(substr($s['revision'],0,24),$m[2])) throw new DomainException('promotion_editor_stale');
            achbotSegmentWriteLocked($db,$promoActor,$promoPrimary,$id,$s['revision'],$s['title'],$s['definition'],$promoNow,true);
        })) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromotionListView($connection,'segment',0),true);return;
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
        achbotPromotionEmit(achbotPromotionListView($connection,$draft['list_mode'],0,$query,$promoEditor['token']),false);return;
    }
    if (!$promoCallback && $draft['mode']==='report' && $promoEditor['field']==='filter') {
        $filter=achbotPromotionInputReportFilter($text,$promoNow);
        $view=achbotPromotionReportView($connection,$draft['id'],$filter);
        if (!achbotPromotionEditorTransition($userInfo,null)) throw new DomainException('promotion_editor_stale');
        \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('payment.promotions.input_saved'),$promoActor);
        achbotPromotionEmit($view,false);return;
    }
    if ($promoCallback && preg_match('/^promoE_([a-f0-9]{16})_([a-z]+)$/D',$data,$m) && hash_equals($promoEditor['token'],$m[1])) {
        $field=$m[2];
        if ($field==='preview') {
            $view=achbotPromotionEditorView($promoEditor);
            $view[0]=achbotPromotionPreviewDraft($connection,$draft,$promoNow);
            achbotPromotionEmit($view,true);return;
        }
        if ($field==='save') {
            $id=0;
            if (!achbotPromotionEditorTransition($userInfo,null,static function(mysqli $db) use($promoActor,$promoPrimary,$draft,$promoNow,$promoEditor,&$id,$update):void {
                if ($draft['mode']==='segment') {
                    $s=achbotSegmentWriteLocked($db,$promoActor,$promoPrimary,$draft['id'],$draft['revision'],$draft['title'],$draft['definition'],$promoNow);
                    $id=$s['id'];
                } else {
                    $source=$promoEditor['allowance_source']??'';
                    $input=$promoEditor['allowance_input']??'';
                    $id=achbotPromotionAdminSaveLocked($db,$promoActor,$promoPrimary,$draft,$promoNow,$source,$input);
                }
            })) throw new DomainException('promotion_editor_stale');
            if ($draft['mode']==='coupon') {
                require_once __DIR__.'/../Discounts.php';
                achbotPromotionEmit([achbotMessage('payment.promotions.saved'),achbotPromotionKeyboard([
                    [achbotPromotionButton(achbotMessage('legacy_buttons.back_button'),'editDiscount'.$id)]])],true);
            } else achbotPromotionEmit(achbotPromotionDetailView($connection,$draft['mode'],$id),true);
            return;
        }
        if (!isset(achbotPromotionEditorFields($draft['mode'])[$field])) throw new DomainException('promotion_editor_stale');
        $promoEditor['field']=$field;$promoEditor['token']=bin2hex(random_bytes(8));
        if ($field==='remaining') {
            $callback=$update->callback_query->id??null;
            if (!is_string($callback) || $callback==='') throw new DomainException('promotion_editor_stale');
            $promoEditor['allowance_source']=hash('sha256',achbotServiceJson([
                'promotion_allowance_open',$promoActor,$draft['id'],$callback]));
            unset($promoEditor['allowance_input']);
        }
        if (!achbotPromotionEditorTransition($userInfo,$promoEditor)) throw new DomainException('promotion_editor_stale');
        $prompt=achbotPromotionEditorPrompt($field)."\n\n".achbotMessageHtml('payment.promotions.current_value',[
            'value'=>achbotPromotionEditorLabel(achbotPromotionEditorValue($draft,$field),600)]);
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
        $input=hash('sha256',achbotServiceJson(['discount_admin_input',$promoActor,
            \AchBot\Telegram\Conversation\source($update,$promoActor,false)->message_id]));
        if ($promoEditor['field']==='remaining') $promoEditor['allowance_input']=$input;
        $promoEditor['field']=null;$promoEditor['token']=bin2hex(random_bytes(8));
        if (!achbotPromotionEditorTransition($userInfo,$promoEditor,static function(mysqli $db) use($input,$promoEditor):void {
            if (achbotProviderRow($db,'SELECT id FROM discount_allowance_adjustments WHERE input_ref=?','s',[$input]) ||
                (isset($promoEditor['allowance_source']) &&
                 achbotProviderRow($db,'SELECT id FROM discount_allowance_adjustments WHERE source_ref=?','s',[$promoEditor['allowance_source']])))
                throw new DomainException('discount_editor_already_consumed');
        })) throw new DomainException('promotion_editor_stale');
        \AchBot\Telegram\Conversation\removeReplyKeyboard(achbotMessage('payment.promotions.input_saved'),$promoActor);
        achbotPromotionEmit(achbotPromotionEditorView($promoEditor),false);return;
    }
    throw new DomainException('promotion_editor_stale');
} catch (Throwable $error) {
    if (!($error instanceof DomainException) && !($error instanceof InvalidArgumentException))
        error_log('achbot_promotion_admin_deferred actor='.$promoActor.' class='.get_class($error));
    if ($promoCallback) alert(achbotMessage('payment.promotions.invalid'),true);
    else sendMessage(achbotMessage('payment.promotions.invalid'),null,'HTML');
    return;
}
