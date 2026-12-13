<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionAdministration.php';
require_once __DIR__.'/../Services/Funding.php';

/**
 * Durable business drafts. The Telegram conversation may reference a draft
 * and remember a navigation field, but is not the owner of its definition.
 * Only an authenticated actor with the same current user-row identity can
 * read or modify it. Application uses the existing rule/segment commands.
 */
function achbotPromotionDraftActor(mysqli $db,int $actor,int $primary,bool $locked): int {
    if ($locked) achbotPromotionAdminRequireActor($db,$actor,$primary);
    elseif (!achbotAdminCanFor($db,$actor,$primary,'operations'))
        throw new DomainException('promotion_admin_unauthorized');
    $q=achbotProviderStatement($db,'SELECT id FROM users WHERE userid=? LIMIT 2'.($locked?' FOR UPDATE':''),'i',[$actor]);
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    if (count($rows)!==1 || (int)$rows[0]['id']<=0) throw new DomainException('promotion_draft_actor');
    return (int)$rows[0]['id'];
}
function achbotPromotionDraftIdentity(array $draft): array {
    $mode=$draft['mode']??null;$id=$draft['id']??null;$revision=$draft['revision']??null;
    if (!in_array($mode,['campaign','coupon','segment','gift','topup','reward','broadcast'],true) ||
        ($id===null ? $revision!==null :
            !is_int($id) || $id<=0 || !is_string($revision) || !preg_match('/^[a-f0-9]{64}$/D',$revision)))
        throw new InvalidArgumentException('promotion_draft_identity');
    return [$mode,$id,$revision];
}
function achbotPromotionDraftKey(string $value): void {
    if (!preg_match('/^[a-f0-9]{32}$/D',$value)) throw new InvalidArgumentException('promotion_draft_key');
}
function achbotPromotionDraftRead(mysqli $db,int $actor,int $primary,string $key,bool $locked=false): ?array {
    achbotPromotionDraftKey($key);
    $owner=achbotPromotionDraftActor($db,$actor,$primary,$locked);
    $row=achbotProviderRow($db,'SELECT * FROM promotion_admin_drafts WHERE draft_key=? AND actor=? AND actor_row_id=?'.
        ($locked?' FOR UPDATE':''),'sii',[$key,$actor,$owner]);
    if ($row===null) return null;
    $row['draft']=$row['payload']===null?null:json_decode($row['payload'],true,512,JSON_THROW_ON_ERROR);
    if ($row['state']==='open') {
        if (!is_array($row['draft'])) throw new RuntimeException('promotion_draft_payload');
        [$mode,$id]=achbotPromotionDraftIdentity($row['draft']);
        if ($mode!==$row['mode'] || $id!==($row['subject_id']===null?null:(int)$row['subject_id']))
            throw new RuntimeException('promotion_draft_binding');
    }
    unset($row['payload']);
    return $row;
}
function achbotPromotionDraftSearch(?string $mode,string $query): array {
    $pattern='%'.strtr($query,['!'=>'!!','%'=>'!%','_'=>'!_']).'%';
    $title="JSON_UNQUOTE(JSON_EXTRACT(payload,'$.title')) LIKE ? ESCAPE '!'";
    $code="JSON_UNQUOTE(JSON_EXTRACT(payload,'$.code')) LIKE ? ESCAPE '!'";
    if (in_array($mode,['coupon','gift'],true)) return [" AND ($title OR $code)",'ss',[$pattern,$pattern]];
    return [" AND $title",'s',[$pattern]];
}
function achbotPromotionDraftList(mysqli $db,int $actor,int $primary,string|array|null $after=null,?string $mode=null,?string $query=null): array {
    $owner=achbotPromotionDraftActor($db,$actor,$primary,false);
    $sql="SELECT draft_key,revision,mode,subject_id,updated_at,payload
        FROM promotion_admin_drafts WHERE actor=? AND actor_row_id=? AND state='open'";
    $types='ii';$params=[$actor,$owner];
    if ($mode!==null) {$sql.=' AND mode=?';$types.='s';$params[]=$mode;}
    if ($query!==null && $query!=='') {
        [$predicate,$signature,$values]=achbotPromotionDraftSearch($mode,$query);
        $sql.=$predicate;$types.=$signature;array_push($params,...$values);
    }
    if ($after!==null) {
        // The scoped browser captures the original sort position. A saved
        // draft can subsequently move, be applied or disappear.
        $cursor=is_array($after)?$after:achbotPromotionDraftRead($db,$actor,$primary,$after);
        if (!$cursor) throw new DomainException('promotion_draft_missing');
        achbotPromotionDraftKey($cursor['draft_key']);
        $sql.=' AND (updated_at<? OR (updated_at=? AND draft_key<?))';
        $types.='sss';array_push($params,$cursor['updated_at'],$cursor['updated_at'],$cursor['draft_key']);
    }
    $q=achbotProviderStatement($db,$sql.' ORDER BY updated_at DESC,draft_key DESC LIMIT 21',$types,$params);
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    foreach ($rows as &$r) {
        $draft=json_decode($r['payload'],true,512,JSON_THROW_ON_ERROR);
        $r['title']=(string)($draft['title']??'');
        if (in_array($r['mode'],['coupon','gift'],true)) $r['code']=(string)($draft['code']??'');
        unset($r['payload']);
    }
    unset($r);
    return $rows;
}
function achbotPromotionDraftCount(mysqli $db,int $actor,int $primary,string $mode,string $query): int {
    $owner=achbotPromotionDraftActor($db,$actor,$primary,false);
    $sql="SELECT COUNT(*) AS n FROM promotion_admin_drafts WHERE actor=? AND actor_row_id=? AND state='open' AND mode=?";
    $types='iis';$params=[$actor,$owner,$mode];
    if ($query!=='') {
        [$predicate,$signature,$values]=achbotPromotionDraftSearch($mode,$query);
        $sql.=$predicate;$types.=$signature;array_push($params,...$values);
    }
    return (int)achbotProviderRow($db,$sql,$types,$params)['n'];
}
/** Caller owns the existing actor/editor transaction. Keys and revisions
 * may be generated before the transaction to atomically bind navigation. */
function achbotPromotionDraftWriteLocked(mysqli $db,int $actor,int $primary,string $key,?string $expected,
    string $revision,array $draft): void {
    $owner=achbotPromotionDraftActor($db,$actor,$primary,true);
    achbotPromotionDraftKey($key);achbotPromotionDraftKey($revision);
    [$mode,$subject,$targetRevision]=achbotPromotionDraftIdentity($draft);
    $payload=achbotServiceJson($draft);
    if ($expected===null) {
        $q=achbotProviderStatement($db,"INSERT INTO promotion_admin_drafts
            (draft_key,revision,actor,actor_row_id,mode,subject_id,payload) VALUES (?,?,?,?,?,?,?)",
            'ssiisis',[$key,$revision,$actor,$owner,$mode,$subject,$payload]);
    } else {
        achbotPromotionDraftKey($expected);
        $row=achbotPromotionDraftRead($db,$actor,$primary,$key,true);
        if (!$row || $row['state']!=='open' || !hash_equals($row['revision'],$expected) ||
            achbotPromotionDraftIdentity($row['draft'])!==[$mode,$subject,$targetRevision] ||
            $revision===$expected)
            throw new DomainException('promotion_draft_stale');
        $q=achbotProviderStatement($db,"UPDATE promotion_admin_drafts SET revision=?,payload=?,updated_at=UTC_TIMESTAMP(6)
            WHERE draft_key=? AND revision=? AND state='open'",'ssss',[$revision,$payload,$key,$expected]);
    }
    $n=$q->affected_rows;$q->close();
    if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('promotion_draft_write');
}
/** A clone is authored content, not a replay of the source's admission,
 * remaining allowance, or history. Legacy rows may retain only resolved
 * instants and remaining quota; never invent missing authoring intent. */
function achbotPromotionDraftCopyTitle(string $title): string {
    return mb_substr(achbotMessage('payment.promotions.copy_title',['title'=>$title]),0,255,'UTF-8');
}
function achbotCampaignCopyFingerprint(mysqli $db,array $row,?array $stages=null): string {
    require_once __DIR__.'/../Broadcast/CampaignStages.php';
    $stages??=achbotCampaignStageDrafts($db,(int)$row['id']);
    return substr(hash('sha256',achbotServiceJson([achbotPromotionRuleRevision($row),$stages])),0,24);
}
function achbotCampaignCopyDraft(mysqli $db,array $row,int $now,?array $stages=null): array {
    $draft=achbotPromotionAdminDraft($row,'campaign',$now,true);
    $draft['id']=$draft['revision']=null;
    $draft['title']=achbotPromotionDraftCopyTitle($draft['title']);
    $authoring=$draft['config']['authoring']??[];
    unset($draft['config']['authoring']);
    // expire_count is live remaining allowance, not the original configured total.
    $draft['remaining']=$draft['original_remaining']=$authoring['initial_quota']??null;
    if (!empty($authoring['start_on_activation'])) $draft['start']=0;
    if (isset($authoring['relative_duration'])) {
        $draft['relative_duration']=$authoring['relative_duration'];$draft['end']=null;
    }
    $draft['remaining_changed']=false;
    $draft['schedule_changed']=true;
    $draft['copy_new']=true;
    require_once __DIR__.'/../Broadcast/CampaignStages.php';
    $stages??=achbotCampaignStageDrafts($db,(int)$row['id']);
    if ($stages) $draft['stages']=achbotCampaignStageCopy($stages);
    return $draft;
}
function achbotPromotionCopyReviewLines(array $draft,int $now): array {
    if (empty($draft['copy_new'])) return [];
    $lines=[achbotMessage('payment.promotions.copy_review')];
    if ($draft['mode']==='campaign') {
        if ($draft['remaining']===null) $lines[]=achbotMessage('payment.promotions.copy_quota_unknown');
        if (isset($draft['copy_stage_selection'])) $lines[]=achbotMessage('payment.campaigns.copy_stage_summary',$draft['copy_stage_selection']);
    }
    $past=$draft['mode']==='broadcast'
        ? (($draft['schedule']['start_at']??0)>0 && $draft['schedule']['start_at']<=$now)
        : (($draft['start']??0)>0 && $draft['start']<=$now || isset($draft['end']) && $draft['end']<=$now);
    if ($past) $lines[]=achbotMessage('payment.promotions.copy_past_schedule');
    return $lines;
}
/** Explicit-save editors keep the working definition and its last saved
 * identity separate. The working row is only a preview input; it is not
 * a durable draft until the editor explicitly saves or confirms it. */
function achbotPromotionWorkingState(array $draft,?array $saved=null): array {
    return ['draft'=>$draft,'working_key'=>$saved['draft_key']??bin2hex(random_bytes(16)),
        'working_revision'=>bin2hex(random_bytes(16)),'saved_revision'=>$saved['revision']??null,
        'baseline'=>$saved===null && !empty($draft['copy_new'])?'':achbotPromotionWorkingHash($draft)];
}
function achbotPromotionWorkingHash(array $draft): string {
    return hash('sha256',achbotServiceJson($draft));
}
function achbotPromotionWorkingDirty(array $e): bool {
    return !hash_equals($e['baseline'],achbotPromotionWorkingHash($e['draft']));
}
function achbotPromotionWorkingSaveLocked(mysqli $db,int $actor,int $primary,array $e): void {
    achbotPromotionDraftWriteLocked($db,$actor,$primary,$e['working_key'],$e['saved_revision'],
        $e['working_revision'],$e['draft']);
}
/** Called within the editor's preview snapshot. Reuse the exact existing
 * business preview, including original target and named-group revisions. */
function achbotPromotionWorkingFacts(mysqli $db,int $actor,int $primary,array $e,string $action,int $now,bool $measure=true): array {
    achbotPromotionDraftActor($db,$actor,$primary,false);
    if ($e['saved_revision']!==null) {
        $row=achbotPromotionDraftRead($db,$actor,$primary,$e['working_key']);
        if (!$row || $row['state']!=='open' || !hash_equals($row['revision'],$e['saved_revision']))
            throw new DomainException('promotion_draft_stale');
    }
    return achbotPromotionDraftFacts($db,[
        'state'=>'open','draft_key'=>$e['working_key'],'revision'=>$e['working_revision'],'draft'=>$e['draft']
    ],$actor,$action,$now,false,$measure,true);
}
/** Validate the proposed business definition against its original revision.
 * A preview binds the exact draft and all current named-group revisions.
 * Ordinary membership movement does not change the token. */
function achbotPromotionDraftFacts(mysqli $db,array $row,int $actor,string $action,int $now,bool $locked,bool $measure=true,bool $inspect=false): array {
    if ($inspect && $locked) throw new LogicException('promotion_inspection_readonly');
    if ($row['state']!=='open') throw new DomainException('promotion_draft_stale');
    $draft=$row['draft'];[$mode,$id,$revision]=achbotPromotionDraftIdentity($draft);
    if ($mode==='broadcast') throw new LogicException('broadcast_draft_owner');
    $groups=[];$count=null;$candidate=null;$config=null;$required=null;$remaining=null;
    $references=[];$targets=['references'=>[],'complete'=>true];$complete=true;$dependencies=null;$referenceRevisions=[];$stagePlan=null;
    if ($mode==='segment') {
        if ($action!=='apply') throw new InvalidArgumentException('promotion_draft_action');
        if (!is_string($draft['title']??null) || trim($draft['title'])==='' ||
            !mb_check_encoding($draft['title'],'UTF-8') || mb_strlen(trim($draft['title']),'UTF-8')>255 ||
            !is_array($draft['definition']??null))
            throw new InvalidArgumentException('segment_title_invalid');
        achbotAudienceValidate($draft['definition'],$now);
        $current=$id===null?null:achbotSegmentRead($db,$id,$now,$locked);
        if ($id!==null && (!$current || !hash_equals($current['revision'],$revision)))
            throw new DomainException('promotion_draft_target_changed');
        $resolved=achbotAudienceResolveReferences($db,$draft['definition'],$now,$locked,$id);
        $referenceRevisions=$resolved['dependencies'];
        if (!$locked && $measure) $count=achbotAudienceCount($db,$resolved['definition'],$now);
        if (!$locked && $id!==null) $dependencies=achbotPromotionSegmentDependencies($db,$id,$now);
    } elseif (!empty($draft['stage_only'])) {
        // A linked message can still be edited after the offer expires
        // naturally. Never revalidate or write unrelated commercial fields.
        if ($mode!=='campaign' || $id===null || $action!=='apply') throw new DomainException('promotion_draft_action');
        $current=achbotPromotionAdminRule($db,$id,$mode,$locked);
        if (!$current || $current['archived_at']!==null || $current['ended_at']!==null ||
            !hash_equals(achbotPromotionRuleRevision($current),$revision))
            throw new DomainException('promotion_draft_target_changed');
        $candidate=$current;$config=achbotPromotionRuleConfig($current,$now);
        $remaining=(int)$current['expire_count'];
        require_once __DIR__.'/../Broadcast/CampaignStages.php';
        $stagePlan=achbotCampaignStagePlan($db,$draft,$candidate,$now,$locked,$measure);
        if ($stagePlan===null) throw new DomainException('campaign_stage_stale');
    } else {
        if (!in_array($action,['apply','activate'],true) || ($action==='activate' && $mode==='coupon' && $id!==null) || ($mode==='coupon' && $id===null && $action!=='activate'))
            throw new InvalidArgumentException('promotion_draft_action');
        $current=$id===null?null:achbotPromotionAdminRule($db,$id,$mode);
        if ($id!==null && (!$current || !hash_equals(achbotPromotionRuleRevision($current),$revision)))
            throw new DomainException('promotion_draft_target_changed');
        $candidate=achbotPromotionAdminValidationRow($draft,$current,$now);
        if ($id===null && in_array($mode,['coupon','gift'],true) && achbotDiscountCodeConflict($db,$candidate['hash_id'])) throw new DomainException('discount_code_exists');
        $config=achbotPromotionRuleConfig($candidate,$now);
        $targets=achbotPromotionAdminTargets($db,$config,$locked,$inspect);
        if ($locked && $id!==null) {
            $current=achbotPromotionAdminRule($db,$id,$mode,true);
            if (!$current || !hash_equals(achbotPromotionRuleRevision($current),$revision))
                throw new DomainException('promotion_draft_target_changed');
            $candidate=achbotPromotionAdminValidationRow($draft,$current,$now);
        }
        if ($current && ($current['archived_at']!==null || $current['ended_at']!==null ||
            ($mode!=='coupon' && achbotPromotionAdminStatus($current,$now)==='ended')))
            throw new DomainException('promotion_editor_closed');
        if (achbotPromotionTerms($candidate,$now)===null)
            throw new DomainException('promotion_policy_invalid');
        $aud=achbotPromotionAudienceDefinition($db,$candidate,$config,$now,$locked,$inspect);
        if ($aud===null) throw new DomainException('promotion_group_unavailable');
        $groups=$aud['segments'];$required=$aud['required'];$references=$aud['references']??$groups;
        $referenceRevisions=$aud['inline_dependencies']??[];
        $complete=$aud['definition']!==null;
        $remaining=$current!==null
            ?achbotPromotionAdminRemainingValue($db,$current,$draft,$locked)
            :$draft['remaining'];
        if (!$locked && $measure && $complete) $count=achbotAudienceCount($db,$aud['definition'],$now);
        if ($mode==='campaign' && $complete && $targets['complete']) {
            require_once __DIR__.'/../Broadcast/CampaignStages.php';
            $stagePlan=achbotCampaignStagePlan($db,$draft,$candidate,$now,$locked,$measure);
        }
    }
    $identity=[$row['draft_key'],$row['revision'],$actor,$action,$draft,$groups];
    if ($referenceRevisions) $identity[]=$referenceRevisions;
    if ($stagePlan!==null) $identity[]=$stagePlan['proof'];
    $token=substr(hash('sha256',achbotServiceJson($identity)),0,24);
    return ['token'=>$complete && $targets['complete']?$token:null,'identity'=>$token,'count'=>$count,'count_available'=>$complete,
        'draft'=>$draft,'candidate'=>$candidate,'action'=>$action,'groups'=>$references,'config'=>$config,
        'required'=>$required,'targets'=>$targets['references'],'display_remaining'=>$remaining,'dependencies'=>$dependencies,'stage_plan'=>$stagePlan,
        'previous'=>$inspect && !$locked && $current!==null?
            ($mode==='segment'?['mode'=>'segment','id'=>$id,'title'=>$current['title'],'definition'=>achbotSegmentSourceDefinition($current)]:
                achbotPromotionAdminDraft($current,$mode,$now,true)):null];
}
function achbotPromotionDraftPreview(mysqli $db,int $actor,int $primary,string $key,string $action,int $now,bool $measure=true,bool $inspect=false): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') ||
        !$db->begin_transaction()) throw new RuntimeException('promotion_draft_preview_begin');
    try {
        $row=achbotPromotionDraftRead($db,$actor,$primary,$key);
        if (!$row) throw new DomainException('promotion_draft_missing');
        $facts=achbotPromotionDraftFacts($db,$row,$actor,$action,$now,false,$measure,$inspect);
        if (!$db->commit()) throw new RuntimeException('promotion_draft_preview_commit');
        return $facts;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}
/** Apply/activate only the exact reviewed revision. The final receipt
 * stays small; completed draft content is no longer needed. */
function achbotPromotionDraftApplyLocked(mysqli $db,int $actor,int $primary,string $key,string $action,string $token,int $now): int {
    $row=achbotPromotionDraftRead($db,$actor,$primary,$key,true);
    if (!$row) throw new DomainException('promotion_draft_missing');
    if ($row['state']==='applied' && is_string($row['completion_token']) &&
        hash_equals($row['completion_token'],$token) && $row['completion_action']===$action)
        return (int)$row['result_id'];
    $facts=achbotPromotionDraftFacts($db,$row,$actor,$action,$now,true);
    if (!hash_equals($facts['token'],$token)) throw new DomainException('promotion_preview_stale');
    $draft=$facts['draft'];
    if ($draft['mode']==='segment') {
        $s=achbotSegmentWriteLocked($db,$actor,$primary,$draft['id'],$draft['revision'],$draft['title'],$draft['definition'],$now);
        $id=$s['id'];
    } else {
        $source=hash('sha256','promotion_draft_source:'.$key.':'.$row['revision']);
        $input=hash('sha256','promotion_draft_input:'.$key.':'.$row['revision']);
        $id=!empty($draft['stage_only'])?$draft['id']:achbotPromotionAdminSaveLocked($db,$actor,$primary,$draft,$now,$source,$input);
        if ($action==='activate' && $draft['mode']!=='coupon') {
            $r=achbotPromotionAdminRule($db,$id,$draft['mode'],true);
            $preview=$r?achbotPromotionAdminPreview($db,$r,$now,true):null;
            if (!$preview) throw new DomainException('promotion_preview_stale');
            achbotPromotionAdminStateLocked($db,$actor,$primary,$id,'enable',$preview['token'],$now);
        }
        if ($draft['mode']==='campaign' && $facts['stage_plan']!==null)
            achbotCampaignStageApplyLocked($db,$actor,$primary,$id,$facts['stage_plan'],$now);
    }
    achbotPromotionDraftCompleteLocked($db,$key,$row['revision'],$action,$token,$id);
    return $id;
}
/** The final non-content receipt belongs to the common draft lifecycle.
 * The caller has already locked the exact actor-owned open revision. */
function achbotPromotionDraftCompleteLocked(mysqli $db,string $key,string $revision,string $action,string $token,int $id): void {
    $q=achbotProviderStatement($db,"UPDATE promotion_admin_drafts SET state='applied',payload=NULL,result_id=?,
        completion_token=?,completion_action=?,updated_at=UTC_TIMESTAMP(6) WHERE draft_key=? AND revision=? AND state='open'",
        'issss',[$id,$token,$action,$key,$revision]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('promotion_draft_apply');
}
function achbotPromotionDraftDiscardLocked(mysqli $db,int $actor,int $primary,string $key,string $expected): void {
    $row=achbotPromotionDraftRead($db,$actor,$primary,$key,true);
    if (!$row || !hash_equals($row['revision'],$expected)) throw new DomainException('promotion_draft_stale');
    if ($row['state']==='discarded') return;
    if ($row['state']!=='open') throw new DomainException('promotion_draft_stale');
    // A never-applied draft has no result or financial evidence. The actor
    // and editor transaction owns replay/stale rejection; retain applied receipts.
    $q=achbotProviderStatement($db,"DELETE FROM promotion_admin_drafts
        WHERE draft_key=? AND revision=? AND state='open'",'ss',[$key,$expected]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1) throw new RuntimeException('promotion_draft_discard');
}

function achbotPromotionEmit(array $view,bool $callback): void {
    global $from_id,$message_id;
    if ($callback) \AchBot\Telegram\Conversation\replaceTransient((int)$from_id,(int)$message_id,$view[0],$view[1]);
    else sendMessage($view[0],$view[1],'HTML');
}
function achbotPromotionEditorTransition(array $cached,array|Closure|null $editor,?callable $save=null,string $step='promoEdit'): bool {
    global $connection,$from_id,$admin,$update;
    $actor=(int)$from_id;$primary=(int)$admin;$event=$update->update_id??null;
    if (!is_int($event) || $event<=0) return false;
    if (in_array($cached['step']??'', ['promoEdit','broadcastCompose'],true) && \AchBot\Telegram\Conversation\editorOpeningGeneration($cached)===null) return false;
    $encode=static function(array $state) use($event): string {
        $state['update']=$event;$state['opened_at']=time();
        return achbotServiceJson($state);
    };
    $temp=$editor instanceof Closure?static fn()=>$encode($editor()):($editor===null?null:$encode($editor));
    return \AchBot\Telegram\Conversation\transitionEditor($connection,$actor,$cached,$editor===null?'none':$step,$temp,
        static function(mysqli $db,array $locked) use($actor,$primary,$save): void {
            achbotPromotionAdminRequireActor($db,$actor,$primary);
            if ($save!==null) $save($db,$locked);
        },$update)!==null;
}
