<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** The route is reached only after the existing verified Telegram source
 * and operations authorization checks. All writes recheck both under the
 * same actor/conversation transaction as the existing promotion routes. */
function achbotGroupRouteTransition(array $cached,?array $e,?callable $write=null): void {
    if (!achbotPromotionEditorTransition($cached,$e,$write)) throw new DomainException('promotion_editor_stale');
}
function achbotGroupRouteShow(array $cached,array $e,bool $callback,int $now): void {
    global $connection,$from_id,$admin;
    if ($e['screen']==='draft_list') $e=achbotGroupDraftListState($connection,(int)$from_id,(int)$admin,$e);
    else $e['token']=bin2hex(random_bytes(8));
    $e['field']=achbotGroupInputScreen($e['screen'])?'group_input':null;
    $view=achbotGroupView($connection,$e,(int)$from_id,(int)$admin,$now);
    achbotGroupRouteTransition($cached,$e);
    achbotPromotionEmit($view,$callback);
}
function achbotPromotionGeneralDraftsShow(array $cached,array $page,bool $callback=true,?string $notice=null): void {
    global $connection,$from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;
    $e=achbotPromotionGeneralDraftState($connection,$actor,$primary,$page);
    $view=achbotPromotionDraftsView($connection,$actor,$primary,$e['general_draft_page']['after'],$notice);
    achbotGroupRouteTransition($cached,$e);achbotPromotionEmit($view,$callback);
}
function achbotGroupRouteExit(array $cached,array $e,bool $save,int $now): void {
    global $connection,$from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;
    if (isset($e['commercial_parent'])) {
        $parent=$e['commercial_parent'];$parent['token']=bin2hex(random_bytes(8));
        $view=achbotPromoGuideView($connection,$parent);
        achbotGroupRouteTransition($cached,$parent,$save?static fn(mysqli $db)=>achbotGroupSaveLocked($db,$actor,$primary,$e):null);
        achbotPromotionEmit($view,true);return;
    }
    if (!empty($e['draft_browse']) && $e['draft']['mode']==='broadcast') {
        require_once __DIR__.'/../../Broadcast/ComposerRoutes.php';
        achbotBroadcastWorkingExit($cached,$e,false,$now);return;
    }
    if (!empty($e['draft_browse']) && in_array($e['draft']['mode'],['campaign','coupon','gift','topup','reward'],true)) {
        $mode=$e['draft']['mode'];$next=achbotPromotionPagedMode($mode)?achbotPromotionPagedState($mode,0,null,false):null;
        $view=achbotPromotionListView($connection,$mode,0,null,$next['token']??null);
        achbotGroupRouteTransition($cached,$next);achbotPromotionEmit($view,true);return;
    }
    // Explicit save always returns to the group list. Exiting an edit or
    // a copy returns to the original saved group; reopening a saved draft
    // retains its own list origin.
    $next=null;$view=null;$nav=$e['nav']??null;
    if ($save) {
        $view=achbotPromotionListView($connection,'segment',0);
        $view[0]=achbotMessage('payment.customer_groups.draft_saved')."\n\n".$view[0];
    } elseif (isset($e['return_draft'])) {
        $next=achbotGroupDraftListState($connection,$actor,$primary,$e['return_draft']);
        $view=achbotGroupView($connection,$next,$actor,$primary,$now);
    } elseif (isset($e['similar_source']) || ($e['draft']['id']??null)!==null) {
        $id=$e['similar_source']??$e['draft']['id'];
        $next=achbotPromotionBrowseState($nav);
        $view=achbotPromotionDetailView($connection,'segment',$id,nav:$nav);
    } elseif ($nav!==null) [$next,$view]=achbotPromotionReturnView($connection,$nav,$actor,$primary);
    else $view=achbotPromotionListView($connection,'segment',0);
    achbotGroupRouteTransition($cached,$next,$save?static fn(mysqli $db)=>achbotGroupSaveLocked($db,$actor,$primary,$e):null);
    achbotPromotionEmit($view,true);
}
function achbotGroupRouteConfirm(array $cached,array $e,int $now): void {
    global $connection,$from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;$id=0;
    if (isset($e['commercial_parent'])) {
        $parent=$e['commercial_parent'];
        $next=static function() use(&$parent,&$id):array {
            $ids=$parent['guide']['selection']??[];$ids[]=$id;
            $parent['guide']['selection']=achbotAudienceIds($ids);
            $parent['token']=bin2hex(random_bytes(8));
            return $parent;
        };
        if (!achbotPromotionEditorTransition($cached,$next,static function(mysqli $db) use($e,$actor,$primary,$now,&$id):void {
            $id=achbotGroupConfirmLocked($db,$actor,$primary,$e,$now);
        })) throw new DomainException('promotion_editor_stale');
        achbotPromotionEmit(achbotPromoGuideView($connection,$parent),true);return;
    }
    $nav=$e['nav']??null;
    if (isset($e['similar_source'])) $nav=null;
    if ($nav!==null && $nav['id']!==($e['draft']['id']??0)) $nav=null;
    $next=static function() use(&$id,&$nav,$e): array {
        $nav=achbotPromotionConfirmationNavigation('segment',$id,$nav,$e['return_draft']??null);
        return achbotPromotionBrowseState($nav);
    };
    if (!achbotPromotionEditorTransition($cached,$next,static function(mysqli $db) use($e,$actor,$primary,$now,&$id):void {
        $id=achbotGroupConfirmLocked($db,$actor,$primary,$e,$now);
    })) throw new DomainException('promotion_editor_stale');
    $lines=[$e['draft']['title']];
    try {
        $count=achbotAudienceCount($connection,$e['draft']['definition'],time());
        $lines[]=achbotMessage('payment.customer_groups.members_count',['count'=>achbotGroupNumber($count)]);
    } catch (Throwable $error) {
        error_log('achbot_group_confirmation_count_deferred class='.get_class($error));
        $lines[]=achbotMessage('payment.customer_groups.count_unknown');
    }
    achbotPromotionEmit(achbotGroupViewText(achbotMessage($e['draft']['id']===null?'payment.customer_groups.created':'payment.customer_groups.updated'),$lines,[
        [achbotPromotionButton(achbotMessage('payment.customer_groups.view'),'promoView_segment_'.$id)],
        [achbotPromotionButton(achbotMessage('payment.customer_groups.back'),'promoBack_'.$nav['token'])]
    ]),true);
}
function achbotGroupRouteDraft(array $cached,array $e,string $action,?string $input,int $now): void {
    global $connection,$from_id,$admin;
    $actor=(int)$from_id;$primary=(int)$admin;$screen=$e['screen'];
    if ($input!==null) {
        if ($screen!=='draft_search'||trim($input)===''||!mb_check_encoding($input,'UTF-8')) throw new InvalidArgumentException('promotion_search');
        $e['query']=trim($input);$e['after']=null;$e['history']=[];$e['screen']='draft_list';
    } elseif ($action==='back' && isset($e['general_page']) && in_array($screen,['draft_list','draft_detail'],true)) {
        achbotPromotionGeneralDraftsShow($cached,$e['general_page']);return;
    } elseif ($action==='back' && $screen==='draft_list') {
        achbotGroupRouteExit($cached,$e,false,$now);return;
    } elseif ($action==='back') achbotGroupBackAction($e);
    elseif ($screen==='draft_list') {
        if ($action==='search') $e['screen']='draft_search';
        elseif ($action==='previous_page' && $e['history']) $e['after']=array_pop($e['history']);
        elseif (preg_match('/^next_([a-f0-9]{32})$/D',$action,$m)) {
            $cursor=achbotPromotionDraftRead($connection,$actor,$primary,$m[1]);
            if (!$cursor || $cursor['mode']!==$e['draft']['mode'] || $cursor['state']!=='open')
                throw new DomainException('promotion_draft_stale');
            $e['history'][]=$e['after'];
            $e['after']=array_intersect_key($cursor,array_flip(['draft_key','updated_at']));
        } elseif (preg_match('/^draft_([a-f0-9]{32})$/D',$action,$m)) {
            $row=achbotPromotionDraftRead($connection,$actor,$primary,$m[1]);
            if (!$row||$row['mode']!==$e['draft']['mode']||$row['state']!=='open') throw new DomainException('promotion_draft_stale');
            $e['selected_key']=$row['draft_key'];$e['selected_revision']=$row['revision'];$e['screen']='draft_detail';
        } else throw new DomainException('promotion_editor_stale');
    } elseif ($screen==='draft_detail' && $action==='resume') {
        $row=achbotGroupDraftSelected($connection,$actor,$primary,$e);
        if ($row['mode']==='broadcast') {
            require_once __DIR__.'/../../Broadcast/ComposerRoutes.php';
            $working=achbotBroadcastWorkingSession($row['draft'],$row,$e['broadcast_origin']??null);
            $working['return_draft']=$e;
            achbotBroadcastWorkingShow($cached,$working,true,$now);return;
        }
        if (in_array($row['mode'],['campaign','coupon','gift','topup','reward'],true)) {
            $working=achbotCommercialWorking($row['draft'],$row);$working['return_draft']=$e;
            achbotCommercialShow($cached,$working,true,$now);return;
        }
        $working=achbotGroupWorking($row['draft'],$row,null,trim($row['draft']['title'])===''?'name':'home');
        $working['return_draft']=$e;
        if ($working['screen']==='name') $working['initial_name']=true;
        achbotGroupRouteShow($cached,$working,true,$now);return;
    } elseif ($screen==='draft_detail' && $action==='delete') $e['screen']='draft_delete';
    elseif ($screen==='draft_delete' && $action==='delete_confirm') {
        $row=achbotGroupDraftSelected($connection,$actor,$primary,$e);
        $general=$e['general_page']??null;
        $next=static function() use(&$e,$connection,$actor,$primary,$general):array {
            $e=$general===null?achbotGroupDraftListState($connection,$actor,$primary,$e):
                achbotPromotionGeneralDraftState($connection,$actor,$primary,$general);
            return $e;
        };
        if (!achbotPromotionEditorTransition($cached,$next,static fn(mysqli $db)=>achbotPromotionDraftDiscardLocked($db,$actor,$primary,$row['draft_key'],$row['revision'])))
            throw new DomainException('promotion_editor_stale');
        $view=$general===null?achbotGroupView($connection,$e,$actor,$primary,$now):
            achbotPromotionDraftsView($connection,$actor,$primary,$e['general_draft_page']['after']);
        $view[0]=achbotMessage('payment.customer_groups.draft_deleted')."\n\n".$view[0];
        achbotPromotionEmit($view,true);return;
    } else throw new DomainException('promotion_editor_stale');
    achbotGroupRouteShow($cached,$e,$input===null,$now);
}
function achbotGroupRouteSession(array $cached,array $e,string $action,?string $input,int $now): void {
    global $connection,$from_id,$admin;
    $screen=$e['screen'];
    if (isset($e['campaign_stage_parent'])) {
        require_once __DIR__.'/../../Broadcast/ComposerRoutes.php';
        if ($input===null && $screen==='home' && in_array($action,['stage_conditions_apply','back'],true)) {
            $parent=$e['campaign_stage_parent'];
            if ($action==='stage_conditions_apply') {
                achbotGroupValidateWorking($e,$e['draft']['definition'],$now);
                $parent['campaign_stage']['conditions']=$e['draft']['definition']===['kind'=>'everyone']?null:$e['draft']['definition'];
            } elseif (achbotPromotionWorkingDirty($e)&&empty($e['exit_confirm'])) {
                $e['exit_confirm']=true;achbotGroupRouteTransition($cached,$e);
                alert(achbotMessage('payment.customer_groups.unsaved_exit'),true);return;
            }
            achbotBroadcastWorkingShow($cached,$parent,true,$now);return;
        }
        if (in_array($action,['save','preview','confirm','name','check'],true) && in_array($screen,['home','preview'],true)) throw new DomainException('promotion_editor_stale');
    }
    if (!empty($e['draft_browse'])) {achbotGroupRouteDraft($cached,$e,$action,$input,$now);return;}
    $read=!empty($e['read_only']);
    if ($read) {
        $record=achbotSegmentAdminRecord($connection,$e['draft']['id'],$now);
        if (!$record) throw new DomainException('promotion_missing');
        $e['draft']=achbotGroupDraft($record);
    }
    if ($input===null && $action==='back' && ($screen==='home'||($screen==='name'&&!empty($e['initial_name']))||
        ($read && ($screen==='members'&&($e['members_return']??null)==='detail' ||
            in_array($screen,['check_input','check_result'],true)&&($e['check_return']??null)==='detail')))) {
        if (!$read && achbotPromotionWorkingDirty($e) && empty($e['exit_confirm'])) {
            $e['exit_confirm']=true;achbotGroupRouteTransition($cached,$e);
            alert(achbotMessage('payment.customer_groups.unsaved_exit'),true);return;
        }
        achbotGroupRouteExit($cached,$e,false,$now);return;
    }
    unset($e['exit_confirm']);
    if ($input===null && preg_match('/^contentpage_([0-9]+)$/D',$action,$m)) {
        $e['content_page']=achbotPromotionInputInt($m[1]);achbotGroupRouteShow($cached,$e,true,$now);return;
    }
    $e['content_page']=0;
    if ($input!==null) {
        if (!achbotGroupInputScreen($screen)) throw new DomainException('promotion_editor_stale');
        if ($screen==='members_search') {
            if (trim($input)===''||!mb_check_encoding($input,'UTF-8')) throw new InvalidArgumentException('promotion_search');
            achbotGroupListReset($e['members'],trim($input));$e['screen']='members';
        } else {
            achbotGroupWorkingInput($e,$input,$now);
            if ($screen==='name') unset($e['initial_name'],$e['similar_name']);
        }
    } elseif ($screen==='home'&&!$read&&$action==='save') {
        achbotGroupRouteExit($cached,$e,true,$now);return;
    } elseif ($screen==='home'&&!$read&&$action==='preview') {
        $e['screen']='preview';unset($e['preview']);
        try {$e['preview']=achbotGroupPreview($connection,(int)$from_id,(int)$admin,$e,$now);}
        catch (mysqli_sql_exception|RuntimeException $error) {
            error_log('achbot_group_preview_deferred class='.get_class($error));
        }
    } elseif ($screen==='preview'&&!$read&&$action==='confirm') {
        achbotGroupRouteConfirm($cached,$e,$now);return;
    } elseif ($screen==='preview'&&!$read&&$action==='members'&&isset($e['preview'])) {
        $e['screen']='members';$e['members_return']='preview';$e['members']=[];achbotGroupListReset($e['members']);
    } elseif ($screen==='members') {
        if ($action==='back') achbotGroupBackAction($e);
        elseif ($action==='search') $e['screen']='members_search';
        elseif (preg_match('/^member_([1-9][0-9]*)$/D',$action,$m)) {
            $id=achbotPromotionInputInt($m[1],1);
            $e['check_uid']=$id;$e['check_return']='members';$e['screen']='check_result';
        } elseif (!achbotGroupListAction($e['members'],$action)) throw new DomainException('promotion_editor_stale');
    } elseif ($read&&!in_array($screen,['members_search','check_input','check_result'],true)) throw new DomainException('promotion_editor_stale');
    else achbotGroupWorkingAction($connection,$e,$action,$now);
    achbotGroupRouteShow($cached,$e,$input===null,$now);
}
/** Return false for unrelated routes. Group-specific stale callbacks must
 * never fall back to the old automatic-saving generic editor. */
function achbotGroupRoute(array $cached,?array $e,bool $callback,string $data,string $input,int $now): bool {
    global $connection,$from_id,$admin;
    if ($callback && preg_match('/^promoSG_([a-f0-9]{16})_([a-z_0-9]+)$/D',$data,$m)) {
        if (empty($e['group_session'])||!hash_equals($e['token'],$m[1])) throw new DomainException('promotion_editor_stale');
        achbotGroupRouteSession($cached,$e,$m[2],null,$now);return true;
    }
    if (!$callback && !empty($e['group_session'])) {
        achbotGroupRouteSession($cached,$e,'',$input,$now);return true;
    }
    if (!$callback) return false;
    if (!empty($e['group_session'])) throw new DomainException('promotion_editor_stale');
    if ($data==='promoGroupDrafts') {
        achbotGroupRouteShow($cached,achbotGroupDraftBrowse(),true,$now);return true;
    }
    if (preg_match('/^promoGroup(Check|Members|Similar)_([1-9][0-9]*)$/D',$data,$m)) {
        $id=achbotPromotionInputInt($m[2],1);$s=achbotSegmentAdminRecord($connection,$id,$now);
        if (!$s) throw new DomainException('promotion_missing');
        $nav=achbotPromotionUserNavigation($cached,'segment',$id);
        if ($m[1]==='Similar') {
            $working=achbotGroupWorking(achbotGroupDraft($s,true),null,$nav,'name');
            $working['similar_source']=$id;$working['similar_name']=$s['title'];$working['initial_name']=true;
        } else {
            $working=achbotGroupWorking(achbotGroupDraft($s),null,$nav,$m[1]==='Check'?'check_input':'members');
            $working['read_only']=true;$working['check_return']='detail';$working['members_return']='detail';
            $working['members']=[];achbotGroupListReset($working['members']);
        }
        achbotGroupRouteShow($cached,$working,true,$now);return true;
    }
    return false;
}
