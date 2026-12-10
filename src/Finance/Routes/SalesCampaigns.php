<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Campaign presentation owns navigation only; the shared working-draft
 * owner and promotion commands own all effective financial mutations. */
function achbotCampaignWorking(array $draft,?array $saved=null,?array $nav=null): array {
    $e=['campaign_session'=>true,'callback_prefix'=>'promoSC_','token'=>bin2hex(random_bytes(8)),
        'guide'=>['screen'=>'home'],'field'=>null]+achbotPromotionWorkingState($draft,$saved);
    if ($nav!==null) $e['nav']=$nav;
    if (trim($draft['title'])==='') {
        $e['guide']=['screen'=>'input','section'=>'name','field'=>'title','choice'=>'text'];
        $e['field']='guide';$e['initial_name']=true;
    }
    return $e;
}
function achbotCampaignShow(array $cached,array $e,bool $callback,int $now): void {
    global $connection;
    $e['token']=bin2hex(random_bytes(8));
    $view=achbotPromoGuideView($connection,$e);
    achbotGroupRouteTransition($cached,$e);
    achbotPromotionEmit($view,$callback);
}
function achbotCampaignPreviewFacts(mysqli $db,int $actor,int $primary,array $e,int $now,bool $measure): array {
    $action=$e['draft']['id']===null?'activate':'apply';
    $resume=!empty($e['resume']);
    if ($resume) {
        $row=achbotPromotionAdminRule($db,$e['draft']['id'],'campaign');
        if (!$row || !in_array(achbotPromotionAdminStatus($row,$now),['paused','draft'],true) ||
            !hash_equals($e['draft']['revision'],achbotPromotionRuleRevision($row)))
            throw new DomainException('promotion_preview_stale');
        $facts=achbotPromotionAdminPreview($db,$row,$now,false,$measure,true);
        if ($facts===null) throw new DomainException('promotion_preview_stale');
        $facts['candidate']=$row;
    } else $facts=achbotPromotionWorkingFacts($db,$actor,$primary,$e,$action,$now,$measure);
    if (!$measure) $facts['count']=$facts['count_available']?($e['preview']['count']??null):null;
    $pages=achbotPromotionRichPreviewPages(achbotPromotionPreviewSections($db,$e['draft'],$facts['candidate'],$facts,$now,
        $resume?achbotPromotionStatusLabel(achbotPromotionAdminStatus($facts['candidate'],$now)):
            achbotMessage('payment.promotions.guide_draft_status'),true));
    return ['token'=>$facts['token'],'identity'=>$facts['identity'],'count'=>$facts['count'],'pages'=>$pages,
        'projection'=>hash('sha256',achbotServiceJson([$facts['identity'],$pages,$facts['count']]))];
}
function achbotCampaignPreviewSnapshot(mysqli $db,int $actor,int $primary,array $e,int $now,bool $measure): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT))
        throw new RuntimeException('promotion_draft_preview_begin');
    try {
        $preview=achbotCampaignPreviewFacts($db,$actor,$primary,$e,$now,$measure);
        if (!$db->commit()) throw new RuntimeException('promotion_draft_preview_commit');
        return $preview;
    } catch (Throwable $error) {$db->rollback();throw $error;}
}
function achbotCampaignPreviewView(array $e,array $p,int $page=0,?string $expected=null): array {
    $rows=[];
    if ($p['token']!==null) $rows[]=achbotPromoGuideRow($e,achbotMessage($e['draft']['id']===null||!empty($e['resume'])?
        'payment.campaigns.confirm_activate':'payment.campaigns.confirm_apply'),'confirm');
    $rows[]=achbotPromoGuideRow($e,achbotMessage('payment.customer_groups.back'),'preview_back');
    return achbotPromotionRichPreviewView($p['pages'],$rows,$p['identity'],'promoCP_'.$e['token'].'_',$p['count'],$page,$expected);
}
function achbotCampaignExit(array $cached,array $e,bool $save,int $now): void {
    global $connection,$from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;$next=null;$nav=$e['nav']??null;
    if ($save) {
        achbotPromotionEditorApply($e['draft'],'title',$e['draft']['title'],$now);
        $view=achbotPromotionListView($connection,'campaign',0);
        $view[0]=achbotMessage('payment.customer_groups.draft_saved')."\n\n".$view[0];
    } elseif (isset($e['return_draft'])) {
        $next=$e['return_draft'];$next['token']=bin2hex(random_bytes(8));$next['screen']='draft_list';
        unset($next['selected_key'],$next['selected_revision']);
        $view=achbotGroupView($connection,$next,$actor,$primary,$now);
    } elseif ($e['draft']['id']!==null) {
        $next=achbotPromotionBrowseState($nav);
        $view=achbotPromotionDetailView($connection,'campaign',$e['draft']['id'],nav:$nav);
    } elseif ($nav!==null) [$next,$view]=achbotPromotionReturnView($connection,$nav);
    else $view=achbotPromotionListView($connection,'campaign',0);
    achbotGroupRouteTransition($cached,$next,$save?static fn(mysqli $db)=>achbotPromotionWorkingSaveLocked($db,$actor,$primary,$e):null);
    achbotPromotionEmit($view,true);
}
function achbotCampaignConfirm(array $cached,array $e,int $now): void {
    global $connection,$from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;$id=0;$nav=$e['nav']??null;
    if (!isset($e['preview']['token'])) throw new DomainException('promotion_preview_stale');
    $current=achbotCampaignPreviewSnapshot($connection,$actor,$primary,$e,$now,false);
    if (!hash_equals($e['preview']['projection'],$current['projection']) ||
        !hash_equals($e['preview']['token'],$current['token']??''))
        throw new DomainException('promotion_preview_stale');
    $action=$e['draft']['id']===null?'activate':'apply';
    $next=static function() use(&$id,&$nav): array {
        if ($nav===null) $nav=['token'=>bin2hex(random_bytes(8)),'mode'=>'campaign','id'=>$id,
            'back'=>['kind'=>'list','after'=>0,'query'=>null,'archived'=>false]];
        else $nav['id']=$id;
        return achbotPromotionBrowseState($nav);
    };
    if (!achbotPromotionEditorTransition($cached,$next,static function(mysqli $db) use($e,$actor,$primary,$action,$now,&$id):void {
        if (!empty($e['resume'])) {
            $id=$e['draft']['id'];
            achbotPromotionAdminStateLocked($db,$actor,$primary,$id,'enable',$e['preview']['token'],$now);
            return;
        }
        achbotPromotionWorkingSaveLocked($db,$actor,$primary,$e);
        $id=achbotPromotionDraftApplyLocked($db,$actor,$primary,$e['working_key'],$action,$e['preview']['token'],$now);
    })) throw new DomainException('promotion_editor_stale');
    $row=achbotPromotionAdminRule($connection,$id,'campaign');
    if (!$row) throw new RuntimeException('promotion_missing');
    $status=achbotPromotionAdminStatus($row,time());
    $created=$e['draft']['id']===null||!empty($e['resume']);
    $notice=achbotMessage(!$created?'payment.campaigns.updated':(match($status){'scheduled'=>'payment.campaigns.scheduled','active'=>'payment.campaigns.activated',default=>'payment.campaigns.updated'}));
    $saved=achbotPromotionAdminDraft($row,'campaign',time(),true);
    $blocks=[\AchBot\Presentation\AdminRich\heading($notice,1),
        \AchBot\Presentation\AdminRich\facts([
            [achbotMessage('payment.promotions.title'),$saved['title']],
            [achbotMessage('admin_rich.status'),achbotPromotionStatusLabel($status)],
            [achbotMessage('payment.promotions.start'),achbotPromotionEditorValue($saved,'start')],
            [achbotMessage('payment.promotions.end'),achbotPromotionEditorValue($saved,'end')]
        ],'right')];
    $rows=[[achbotPromotionButton(achbotMessage('payment.campaigns.view'),'promoView_campaign_'.$id)],
        [achbotPromotionButton(achbotMessage('payment.customer_groups.back'),'promoBack_'.$nav['token'])]];
    achbotPromotionEmit([\AchBot\Presentation\AdminRich\document($blocks),achbotPromotionKeyboard($rows)],true);
}
function achbotCampaignOpenResume(array $cached,int $id,string $expected,int $now): void {
    global $connection,$from_id,$admin;
    $row=achbotPromotionAdminRule($connection,$id,'campaign');
    if (!$row || !in_array(achbotPromotionAdminStatus($row,$now),['paused','draft'],true))
        throw new DomainException('promotion_preview_stale');
    $e=achbotCampaignWorking(achbotPromotionAdminDraft($row,'campaign',$now),null,achbotPromotionUserNavigation($cached,'campaign',$id));
    $e['resume']=true;$e['guide']=['screen'=>'preview'];$e['field']=null;
    $p=achbotCampaignPreviewSnapshot($connection,(int)$from_id,(int)$admin,$e,$now,true);
    if ($p['token']===null || !hash_equals($expected,$p['token'])) throw new DomainException('promotion_preview_stale');
    $e['preview']=array_intersect_key($p,array_flip(['token','identity','count','projection']));
    $view=achbotCampaignPreviewView($e,$p);
    achbotGroupRouteTransition($cached,$e);achbotPromotionEmit($view,true);
}
function achbotCampaignRoute(array $cached,?array $e,bool $callback,string $data,string $input,int $now): bool {
    global $connection,$from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;
    if ($callback && $data==='promoCampaignDrafts') {
        if (!empty($e['campaign_session'])) throw new DomainException('promotion_editor_stale');
        achbotGroupRouteShow($cached,achbotGroupDraftBrowse(null,'campaign'),true,$now);return true;
    }
    $session=!empty($e['campaign_session']);
    if (!$session) {
        if ($callback && (str_starts_with($data,'promoSC_')||str_starts_with($data,'promoCP_')))
            throw new DomainException('promotion_editor_stale');
        return false;
    }
    $screen=$e['guide']['screen'];
    if ($callback && preg_match('/^promoCP_([a-f0-9]{16})_([0-9]+)_([0-9]+|x)_([a-f0-9]{16})$/D',$data,$m)) {
        if ($screen!=='preview'||!hash_equals($e['token'],$m[1])) throw new DomainException('promotion_editor_stale');
        $p=achbotCampaignPreviewSnapshot($connection,$actor,$primary,$e,$now,false);
        if (!hash_equals($e['preview']['projection'],$p['projection'])) throw new DomainException('promotion_preview_stale');
        achbotPromotionEmit(achbotCampaignPreviewView($e,$p,achbotPromotionInputInt($m[2]),$m[4]),true);return true;
    }
    $action='';
    if ($callback) {
        if (!preg_match('/^promoSC_([a-f0-9]{16})_([a-z_0-9]+)$/D',$data,$m)||!hash_equals($e['token'],$m[1]))
            throw new DomainException('promotion_editor_stale');
        $action=$m[2];
        if (($action==='exit'&&$screen==='home') || ($action==='return'&&!empty($e['initial_name']))) {
            if (achbotPromotionWorkingDirty($e)&&empty($e['exit_confirm'])) {
                $e['exit_confirm']=true;achbotGroupRouteTransition($cached,$e);
                alert(achbotMessage('payment.customer_groups.unsaved_exit'),true);return true;
            }
            achbotCampaignExit($cached,$e,false,$now);return true;
        }
    }
    unset($e['exit_confirm']);
    if ($callback && $screen==='home' && $action==='save') {
        achbotCampaignExit($cached,$e,true,$now);return true;
    }
    if ($callback && $screen==='home' && $action==='preview') {
        if (!$e['draft']['amount'] && !isset($e['draft']['config']['volume']) && !isset($e['draft']['config']['days']))
            throw new InvalidArgumentException('campaign_no_benefit');
        $p=achbotCampaignPreviewSnapshot($connection,$actor,$primary,$e,$now,true);
        $e['preview']=array_intersect_key($p,array_flip(['token','identity','count','projection']));
        $e['guide']=['screen'=>'preview'];$e['field']=null;$e['token']=bin2hex(random_bytes(8));
        $view=achbotCampaignPreviewView($e,$p);
        achbotGroupRouteTransition($cached,$e);achbotPromotionEmit($view,true);return true;
    }
    if ($screen==='preview') {
        if (!$callback) throw new DomainException('promotion_editor_stale');
        if ($action==='confirm') {achbotCampaignConfirm($cached,$e,$now);return true;}
        if ($action!=='preview_back') throw new DomainException('promotion_editor_stale');
        if (!empty($e['resume'])) {achbotCampaignExit($cached,$e,false,$now);return true;}
        unset($e['preview']);$e['guide']=['screen'=>'home'];
        achbotCampaignShow($cached,$e,true,$now);return true;
    }
    if ($callback && $action==='create_group' && $screen==='scope' && $e['guide']['field']==='segments') {
        $group=achbotGroupWorking(['mode'=>'segment','id'=>null,'revision'=>null,'title'=>'','definition'=>['kind'=>'everyone']],null,null,'name');
        $group['initial_name']=true;$group['campaign_parent']=$e;
        achbotGroupRouteShow($cached,$group,true,$now);return true;
    }
    if ($callback) $write=achbotPromoGuideAction($connection,$e,$action,$now);
    else {
        if ($e['field']!=='guide') throw new DomainException('promotion_editor_stale');
        $write=achbotPromoGuideInput($e,$input,$now);unset($e['initial_name']);
    }
    if ($write) $e['working_revision']=bin2hex(random_bytes(16));
    achbotCampaignShow($cached,$e,$callback,$now);return true;
}
