<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Commercial promotion presentation owns navigation only; the shared working-draft
 * owner and promotion commands own all effective financial mutations. */
function achbotCommercialWorking(array $draft,?array $saved=null,?array $nav=null): array {
    $e=['commercial_session'=>true,'callback_prefix'=>'promoSC_','token'=>bin2hex(random_bytes(8)),
        'guide'=>['screen'=>'home'],'field'=>null]+achbotPromotionWorkingState($draft,$saved);
    if ($nav!==null) $e['nav']=$nav;
    if (in_array($draft['mode'],['coupon','gift'],true) && $draft['id']===null && $draft['code']==='') {
        $e['guide']=['screen'=>'input','section'=>'code','field'=>'code','choice'=>'text'];
        $e['field']='guide';$e['initial_name']=true;
    } elseif (trim($draft['title'])==='') {
        $e['guide']=['screen'=>'input','section'=>'name','field'=>'title','choice'=>'text'];
        $e['field']='guide';$e['initial_name']=true;
    }
    return $e;
}
function achbotCommercialShow(array $cached,array $e,bool $callback,int $now): void {
    global $connection;
    $e['token']=bin2hex(random_bytes(8));
    require_once __DIR__.'/../../Broadcast/ComposerRoutes.php';
    $view=str_starts_with($e['guide']['screen'],'campaign_stage_')?achbotCampaignStageListView($connection,$e,$now):achbotPromoGuideView($connection,$e);
    $check=!$callback && $e['draft']['mode']==='coupon' ? static function(mysqli $db):void {
        achbotDiscountRequireFreshInputLocked($db,(int)$GLOBALS['from_id'],$GLOBALS['update']);
    }:null;
    achbotGroupRouteTransition($cached,$e,$check);
    achbotPromotionEmit($view,$callback);
}
function achbotCommercialPreviewFacts(mysqli $db,int $actor,int $primary,array $e,int $now,bool $measure): array {
    $action=$e['draft']['id']===null?'activate':'apply';
    $resume=!empty($e['resume']);
    if ($resume) {
        $row=achbotPromotionAdminRule($db,$e['draft']['id'],$e['draft']['mode']);
        if (!$row || !achbotCommercialCanResume($db,$row,$now) ||
            !hash_equals($e['draft']['revision'],achbotPromotionRuleRevision($row)))
            throw new DomainException('promotion_preview_stale');
        $facts=achbotPromotionAdminPreview($db,$row,$now,false,$measure,true);
        if ($facts===null) throw new DomainException('promotion_preview_stale');
        $facts['candidate']=$row;
    } else $facts=achbotPromotionWorkingFacts($db,$actor,$primary,$e,$action,$now,$measure);
    if (!$measure) $facts['count']=$facts['count_available']?($e['preview']['count']??null):null;
    $sections=!empty($e['draft']['stage_only'])?
        [['heading'=>achbotMessage('payment.campaigns.stages').' — '.$facts['candidate']['title'],
            'lines'=>[achbotMessage('payment.campaigns.stage_only_note')]]]:
        achbotPromotionPreviewSections($db,$e['draft'],$facts['candidate'],$facts,$now,
            $resume?achbotPromotionStatusLabel(achbotPromotionAdminStatus($facts['candidate'],$now)):
                achbotMessage($e['draft']['mode']==='coupon' && $e['draft']['id']===null?'payment.coupons.creation_status':'payment.promotions.guide_draft_status'),true);
    $jobs=[];$stageCounts=[];$stageTimes=[];
    if (($facts['stage_plan']??null)!==null) {
        require_once __DIR__.'/../../Broadcast/ComposerRoutes.php';
        foreach ($facts['stage_plan']['items'] as $item) {
            $key=$item['stage']['key'];$start=$item['config']['start_at'];
            $stageCounts[$key]=$measure?$item['count']:($e['preview']['stage_counts'][$key]??null);
            $relative=!$item['terminal'] && $e['draft']['id']===null && $e['draft']['start']===0 &&
                ($item['stage']['timing']['anchor']==='start' ||
                    ($item['stage']['timing']['anchor']==='end' && isset($e['draft']['relative_duration'])));
            $end=$facts['candidate']['ends_at'];
            // The displayed estimates belong to the original preview. The
            // activation-relative definition is resolved again at approval.
            $stageTimes[$key]=$measure?['start'=>$start,'relative'=>$relative,'elapsed'=>$start<$now,
                'after_end'=>$end!==null && $start>=(int)$end]:($e['preview']['stage_times'][$key]??throw new DomainException('promotion_preview_stale'));
        }
        array_push($sections,...achbotCampaignStagePreviewSections($db,$facts['stage_plan'],$e['draft'],$now,$stageCounts,$stageTimes));
        foreach ($facts['stage_plan']['items'] as $item) if (!$item['terminal']) $jobs[]=$item['job'];
    }
    $pages=achbotPromotionRichPreviewPages($sections);
    return ['token'=>$facts['token'],'identity'=>$facts['identity'],'count'=>$facts['count'],'pages'=>$pages,
        'projection'=>hash('sha256',achbotServiceJson([$facts['identity'],$pages,$facts['count']])),'stage_jobs'=>$jobs,'stage_counts'=>$stageCounts,'stage_times'=>$stageTimes];
}
function achbotCommercialPreviewSnapshot(mysqli $db,int $actor,int $primary,array $e,int $now,bool $measure): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
        throw new RuntimeException('promotion_draft_preview_begin');
    try {
        $preview=achbotCommercialPreviewFacts($db,$actor,$primary,$e,$now,$measure);
        if (!$db->commit()) throw new RuntimeException('promotion_draft_preview_commit');
        return $preview;
    } catch (Throwable $error) {$db->rollback();throw $error;}
}
function achbotCommercialPreviewView(array $e,array $p,int $page=0,?string $expected=null): array {
    require_once __DIR__.'/PromotionEvaluation.php';
    $rows=[];
    if ($p['token']!==null&&achbotPromotionEvaluationSupported($e)) $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.promotions.evaluation_open'),'eval_open');
    if ($p['token']!==null) $rows[]=achbotPromoGuideRow($e,achbotMessage(in_array($e['draft']['mode'],['gift','topup','reward'],true)?
        ($e['draft']['id']===null||!empty($e['resume'])?'payment.promotions.draft_activate':'payment.promotions.draft_apply'):($e['draft']['mode']==='coupon'?
        ($e['draft']['id']===null?'payment.coupons.confirm_create':'payment.coupons.confirm_apply'):
        ($e['draft']['id']===null||!empty($e['resume'])?'payment.campaigns.confirm_activate':'payment.campaigns.confirm_apply'))),'confirm');
    $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'preview_back');
    return achbotPromotionRichPreviewView($p['pages'],$rows,$p['identity'],'promoCP_'.$e['token'].'_',$p['count'],$page,$expected);
}
function achbotCommercialExit(array $cached,array $e,bool $save,int $now): void {
    global $connection,$from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;$next=null;$nav=$e['nav']??null;$mode=$e['draft']['mode'];
    if ($save) {
        achbotPromotionEditorApply($e['draft'],'title',$e['draft']['title'],$now);
        if (in_array($mode,['coupon','gift','topup','reward'],true) && ($nav['back']['kind']??null)==='list')
            [$next,$view]=achbotPromotionReturnView($connection,$nav,$actor,$primary);
        else {
            if (achbotPromotionPagedMode($mode)) $next=achbotPromotionPagedState($mode,0,null,false);
            $view=achbotPromotionListView($connection,$mode,0,null,$next['token']??null);
        }
        $notice=achbotMessage('payment.customer_groups.draft_saved');
        if (is_array($view[0])) array_splice($view[0]['blocks'],1,0,[\AchBot\Presentation\AdminRich\paragraph($notice)]);
        else $view[0]=$notice."\n\n".$view[0];
    } elseif (isset($e['return_draft'])) {
        $next=achbotGroupDraftListState($connection,$actor,$primary,$e['return_draft']);
        $view=achbotGroupView($connection,$next,$actor,$primary,$now);
    } elseif (isset($e['copy_return'])) {
        $source=$e['copy_return'];
        $next=achbotPromotionBrowseState($source);
        $view=achbotPromotionDetailView($connection,$mode,$source['id'],nav:$source);
    } elseif ($e['draft']['id']!==null) {
        $next=achbotPromotionBrowseState($nav);
        $view=achbotPromotionDetailView($connection,$mode,$e['draft']['id'],nav:$nav);
    } elseif ($nav!==null) [$next,$view]=achbotPromotionReturnView($connection,$nav,$actor,$primary);
    else {
            if (achbotPromotionPagedMode($mode)) $next=achbotPromotionPagedState($mode,0,null,false);
            $view=achbotPromotionListView($connection,$mode,0,null,$next['token']??null);
        }
    achbotGroupRouteTransition($cached,$next,$save?static fn(mysqli $db)=>achbotPromotionWorkingSaveLocked($db,$actor,$primary,$e):null);
    achbotPromotionEmit($view,true);
}
function achbotCommercialConfirm(array $cached,array $e,int $now): void {
    global $connection,$from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;$id=0;$nav=$e['nav']??null;$mode=$e['draft']['mode'];
    if (!isset($e['preview']['token'])) throw new DomainException('promotion_preview_stale');
    $current=achbotCommercialPreviewSnapshot($connection,$actor,$primary,$e,$now,false);
    if (!hash_equals($e['preview']['projection'],$current['projection']) ||
        !hash_equals($e['preview']['token'],$current['token']??''))
        throw new DomainException('promotion_preview_stale');
    $action=$e['draft']['id']===null?'activate':'apply';
    $next=static function() use(&$id,&$nav,$mode,$e): array {
        $nav=achbotPromotionConfirmationNavigation($mode,$id,$nav,$e['return_draft']??null);
        return achbotPromotionBrowseState($nav);
    };
    $lease=null;
    if (in_array($mode,['coupon','gift'],true) && $e['draft']['id']===null) {
        $lease=achbotDiscountCodeLease($connection,$e['draft']['code']);
        if ((int)(achbotProviderRow($connection,'SELECT GET_LOCK(?,0) AS acquired','s',[$lease])['acquired']??0)!==1)
            throw new DomainException('discount_code_busy');
    }
    try {
        if (!achbotPromotionEditorTransition($cached,$next,static function(mysqli $db) use($e,$actor,$primary,$action,$now,&$id):void {
            if (!empty($e['resume'])) {
                $id=$e['draft']['id'];
                achbotPromotionAdminStateLocked($db,$actor,$primary,$id,'enable',$e['preview']['token'],$now);
                return;
            }
            achbotPromotionWorkingSaveLocked($db,$actor,$primary,$e);
            $id=achbotPromotionDraftApplyLocked($db,$actor,$primary,$e['working_key'],$action,$e['preview']['token'],$now);
        })) throw new DomainException('promotion_editor_stale');
    } finally {
        if ($lease!==null) {try {$q=achbotProviderStatement($connection,'SELECT RELEASE_LOCK(?)','s',[$lease]);$q->close();} catch (Throwable $ignored) {}}
    }
    $row=achbotPromotionAdminRule($connection,$id,$mode);
    if (!$row) throw new RuntimeException('promotion_missing');
    $status=achbotPromotionAdminStatus($row,time());
    $created=$e['draft']['id']===null||!empty($e['resume']);
    $notice=achbotMessage(in_array($mode,['gift','topup','reward'],true)?'payment.promotions.wallet_saved':($mode==='coupon'?($created?($status==='scheduled'?'payment.coupons.scheduled':'payment.coupons.created'):'payment.coupons.updated'):
        (!$created?'payment.campaigns.updated':(match($status){'scheduled'=>'payment.campaigns.scheduled','active'=>'payment.campaigns.activated',default=>'payment.campaigns.updated'}))));
    $saved=achbotPromotionAdminDraft($row,$mode,time(),true);
    $blocks=[\AchBot\Presentation\AdminRich\heading($notice,1),
        \AchBot\Presentation\AdminRich\facts([
            ...(in_array($mode,['coupon','gift'],true)?[[achbotMessage($mode==='gift'?'payment.promotions.guide_gift_code':'payment.promotions.guide_code'),$saved['code']]]:[]),
            [achbotMessage('payment.promotions.title'),$saved['title']],
            [achbotMessage('admin_rich.status'),achbotPromotionStatusLabel($status)],
            [achbotMessage('payment.promotions.start'),achbotPromotionEditorValue($saved,'start')],
            [achbotMessage('payment.promotions.end'),achbotPromotionEditorValue($saved,'end')]
        ],'right')];
    $rows=[[achbotPromotionButton(achbotMessage(match($mode){'coupon'=>'payment.coupons.view','campaign'=>'payment.campaigns.view',default=>'payment.promotions.wallet_view'}),'promoView_'.$mode.'_'.$id)],
        [achbotPromotionButton(achbotMessage('payment.customer_groups.back'),'promoBack_'.$nav['token'])]];
    achbotPromotionEmit([\AchBot\Presentation\AdminRich\document($blocks),achbotPromotionKeyboard($rows)],true);
}
function achbotCommercialCanResume(mysqli $db,array $row,int $now): bool {
    if (in_array(achbotPromotionAdminStatus($row,$now),['paused','draft'],true)) return true;
    if ($row['rule_mode']!=='campaign' || (int)$row['is_active']) return false;
    require_once __DIR__.'/../../Broadcast/CampaignStages.php';
    return achbotCampaignStageHasFuture($db,$row);
}
function achbotCommercialOpenResume(array $cached,int $id,string $expected,int $now,string $mode='campaign',?array $nav=null): void {
    global $connection,$from_id,$admin;
    $row=achbotPromotionAdminRule($connection,$id,$mode);
    if (!$row || !achbotCommercialCanResume($connection,$row,$now))
        throw new DomainException('promotion_preview_stale');
    $e=achbotCommercialWorking(achbotPromotionAdminDraft($row,$mode,$now,true),null,$nav??achbotPromotionUserNavigation($cached,$mode,$id));
    $e['resume']=true;$e['guide']=['screen'=>'preview'];$e['field']=null;
    $p=achbotCommercialPreviewSnapshot($connection,(int)$from_id,(int)$admin,$e,$now,true);
    if ($p['token']===null || !hash_equals($expected,$p['token'])) throw new DomainException('promotion_preview_stale');
    $e['preview']=array_intersect_key($p,array_flip(['token','identity','count','projection','stage_counts','stage_times']));
    $view=achbotCommercialPreviewView($e,$p);
    achbotGroupRouteTransition($cached,$e);achbotPromotionEmit($view,true);
}
function achbotCommercialRoute(array $cached,?array $e,bool $callback,string $data,string $input,int $now): bool {
    global $connection,$from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;
    if ($callback && in_array($data,['promoCampaignDrafts','promoCouponDrafts','promoGiftDrafts','promoTopupDrafts','promoRewardDrafts'],true)) {
        if (!empty($e['commercial_session'])) throw new DomainException('promotion_editor_stale');
        achbotGroupRouteShow($cached,achbotGroupDraftBrowse(null,match($data){'promoCouponDrafts'=>'coupon','promoGiftDrafts'=>'gift','promoTopupDrafts'=>'topup','promoRewardDrafts'=>'reward',default=>'campaign'}),true,$now);return true;
    }
    $session=!empty($e['commercial_session']);
    if (!$session) {
        if ($callback && (str_starts_with($data,'promoSC_')||str_starts_with($data,'promoCP_')))
            throw new DomainException('promotion_editor_stale');
        return false;
    }
    $screen=$e['guide']['screen'];
    if ($callback && preg_match('/^promoCP_([a-f0-9]{16})_([0-9]+)_([0-9]+|x)_([a-f0-9]{16})$/D',$data,$m)) {
        if ($screen!=='preview'||!hash_equals($e['token'],$m[1])) throw new DomainException('promotion_editor_stale');
        $p=achbotCommercialPreviewSnapshot($connection,$actor,$primary,$e,$now,false);
        if (!hash_equals($e['preview']['projection'],$p['projection'])) throw new DomainException('promotion_preview_stale');
        achbotPromotionEmit(achbotCommercialPreviewView($e,$p,achbotPromotionInputInt($m[2]),$m[4]),true);return true;
    }
    $action='';
    if ($callback) {
        if (!preg_match('/^promoSC_([a-f0-9]{16})_([a-z_0-9]+)$/D',$data,$m)||!hash_equals($e['token'],$m[1]))
            throw new DomainException('promotion_editor_stale');
        $action=$m[2];
        if ($e['draft']['mode']==='campaign') {
            require_once __DIR__.'/../../Broadcast/ComposerRoutes.php';
            if (achbotCampaignStageListRoute($connection,$cached,$e,$action,$now)) return true;
        }
        if (!empty($e['draft']['stage_only']) && $screen==='home' && !in_array($action,['exit','save','preview'],true))
            throw new DomainException('campaign_stage_stale');
        if (($action==='exit'&&$screen==='home') || ($action==='return'&&!empty($e['initial_name']))) {
            if (achbotPromotionWorkingDirty($e)&&empty($e['exit_confirm'])) {
                $e['exit_confirm']=true;achbotGroupRouteTransition($cached,$e);
                alert(achbotMessage('payment.customer_groups.unsaved_exit'),true);return true;
            }
            achbotCommercialExit($cached,$e,false,$now);return true;
        }
    }
    unset($e['exit_confirm']);
    require_once __DIR__.'/PromotionEvaluation.php';
    if (achbotPromotionEvaluationRoute($cached,$e,$callback,$action,$input,$now)) return true;
    if ($callback && $screen==='home' && $action==='save') {
        achbotCommercialExit($cached,$e,true,$now);return true;
    }
    if ($callback && $screen==='home' && $action==='preview') {
        if (empty($e['draft']['stage_only']) && !achbotPromotionHasConfiguredBenefit($e['draft']['amount'],$e['draft']['config']))
            throw new InvalidArgumentException(match($e['draft']['mode']){'coupon'=>'coupon_no_benefit','campaign'=>'campaign_no_benefit',default=>'wallet_no_benefit'});
        $p=achbotCommercialPreviewSnapshot($connection,$actor,$primary,$e,$now,true);
        if ($p['token']!==null) foreach ($p['stage_jobs'] as $job) if (!achbotBroadcastPresentContent($job,$actor))
            throw new DomainException('broadcast_preview_content_unconfirmed');
        $e['preview']=array_intersect_key($p,array_flip(['token','identity','count','projection','stage_counts','stage_times']));
        $e['guide']=['screen'=>'preview'];$e['field']=null;$e['token']=bin2hex(random_bytes(8));
        $view=achbotCommercialPreviewView($e,$p);
        achbotGroupRouteTransition($cached,$e);achbotPromotionEmit($view,true);return true;
    }
    if ($screen==='preview') {
        if (!$callback) throw new DomainException('promotion_editor_stale');
        if ($action==='confirm') {achbotCommercialConfirm($cached,$e,$now);return true;}
        if ($action!=='preview_back') throw new DomainException('promotion_editor_stale');
        if (!empty($e['resume'])) {achbotCommercialExit($cached,$e,false,$now);return true;}
        unset($e['preview']);$e['guide']=['screen'=>'home'];
        achbotCommercialShow($cached,$e,true,$now);return true;
    }
    if ($callback && $screen==='scope' && $e['guide']['field']==='segments' &&
        in_array($e['draft']['mode'],['gift','topup'],true) && preg_match('/^edit_group_([1-9][0-9]*)$/D',$action,$m)) {
        $id=achbotPromotionInputInt($m[1],1);
        if (!in_array($id,$e['guide']['selection']??[],true) ||
            !($record=achbotSegmentRead($connection,$id,$now))) throw new DomainException('promotion_group_unavailable');
        $group=achbotGroupWorking(achbotGroupDraft($record));
        $group['commercial_parent']=$e;
        achbotGroupRouteShow($cached,$group,true,$now);return true;
    }
    if ($callback && $action==='create_group' && $screen==='scope' && $e['guide']['field']==='segments') {
        $group=achbotGroupWorking(['mode'=>'segment','id'=>null,'revision'=>null,'title'=>'','definition'=>['kind'=>'everyone']],null,null,'name');
        $group['initial_name']=true;$group['commercial_parent']=$e;
        achbotGroupRouteShow($cached,$group,true,$now);return true;
    }
    if ($callback) $write=achbotPromoGuideAction($connection,$e,$action,$now);
    else {
        if ($e['field']!=='guide') throw new DomainException('promotion_editor_stale');
        $old=$e['draft'];$field=$e['guide']['field']??null;
        $write=achbotPromoGuideInput($e,$input,$now);
        if (in_array($old['mode'],['coupon','gift'],true) && $old['id']===null && $field==='code') {
            $code=$e['draft']['code'];
            if (achbotDiscountCodeConflict($connection,$code))
                throw new DomainException('discount_code_exists');
            if ($old['title']==='' || $old['title']===$old['code']) $e['draft']['title']=$code;
        }
        unset($e['initial_name']);
    }
    if ($write) $e['working_revision']=bin2hex(random_bytes(16));
    achbotCommercialShow($cached,$e,$callback,$now);return true;
}
