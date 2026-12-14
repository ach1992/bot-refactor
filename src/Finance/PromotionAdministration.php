<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionRules.php';
require_once __DIR__.'/../Admin/Access.php';
require_once __DIR__.'/../Telegram/Conversation.php';

/** Policy revision includes directly editable business values, not
 * counters that change as customers fund existing checkouts. */
function achbotPromotionRuleRevision(array $row): string {
    $keys=['id','hash_id','rule_mode','title','rule_config','type','amount','min_price','max_discount',
        'expire_date','can_use','audience_type','audience_user_id','target_type','target_id',
        'starts_at','ends_at','priority','is_active','enabled_at','ended_at','archived_at','admin_state_token'];
    return hash('sha256',json_encode(array_intersect_key($row,array_flip($keys)),JSON_THROW_ON_ERROR));
}
function achbotPromotionAdminRule(mysqli $db,int $id,string $mode,bool $locked=false): ?array {
    return achbotProviderRow($db,'SELECT * FROM discounts WHERE id=? AND rule_mode=?'.
        ($locked?' FOR UPDATE':''),'is',[$id,$mode]);
}
function achbotPromotionAdminDraft(?array $row,string $mode,int $now,bool $inspect=false): array {
    if (!in_array($mode,['campaign','coupon','gift','topup','reward'],true))
        throw new InvalidArgumentException('promotion_editor_kind');
    if ($row!==null && ($row['rule_mode']!==$mode || (!$inspect &&
        ($row['archived_at']!==null || $row['ended_at']!==null || ($mode!=='coupon' && achbotPromotionAdminStatus($row,$now)==='ended')))))
        throw new DomainException('promotion_editor_closed');
    $config=$row===null?(in_array($mode,['gift','topup'],true)?[]:['routes'=>['standard','custom','renew'],'stack'=>false]):achbotPromotionRuleConfig($row,$now);
    $end=isset($row['ends_at'])?(int)$row['ends_at']:null;
    if (in_array($mode,['coupon','gift','topup'],true) && (int)($row['expire_date']??0)>0) $end=$end===null?(int)$row['expire_date']:min($end,(int)$row['expire_date']);
    return ['id'=>$row===null?null:(int)$row['id'],'mode'=>$mode,'revision'=>$row===null?null:achbotPromotionRuleRevision($row),
        'title'=>(string)($row['title']??$row['hash_id']??''),'code'=>in_array($mode,['coupon','gift'],true)?(string)($row['hash_id']??''):'','config'=>$config,
        'type'=>$row['type']??'amount','amount'=>(int)($row['amount']??0),
        'min'=>(int)($row['min_price']??0),'cap'=>(int)($row['max_discount']??0),
        'start'=>(int)($row['starts_at']??0),'end'=>$end,'schedule_changed'=>false,
        'priority'=>(int)($row['priority']??0),'remaining'=>(int)($row['expire_count']??-1),
        'original_remaining'=>(int)($row['expire_count']??-1),'remaining_changed'=>false,'limit'=>(int)($row['can_use']??($mode==='gift'?1:-1)),
        'audience_type'=>$row['audience_type']??'all','audience_user_id'=>(int)($row['audience_user_id']??0),
        'target_type'=>$row['target_type']??'all','target_id'=>(int)($row['target_id']??0)];
}

/** Synthesize a validation row, not a second persistence model. Coupon
 * extensions preserve the original code, eligibility and quota fields. */
function achbotPromotionAdminValidationRow(array $draft,?array $current,int $now): array {
    // New relative starts describe activation, not the time the editor opened.
    // Resolve only a local candidate, leaving the preview token/draft stable.
    $startOnActivation=$draft['id']===null && $draft['start']===0;
    if ($startOnActivation) $draft['start']=$now;
    if (isset($draft['relative_duration'])) {
        $duration=achbotAudienceInt($draft['relative_duration'],1,PHP_INT_MAX-$draft['start']);
        $draft['end']=$draft['start']+$duration;
    }
    $mode=$draft['mode'];
    if (!in_array($mode,['coupon','campaign','gift','topup','reward'],true)) throw new InvalidArgumentException('promotion_editor_kind');
    if (achbotCommercialAudienceMigrationRequired($draft,$draft['config']))
        throw new InvalidArgumentException($mode==='coupon'?'promotion_coupon_audience_migration':'promotion_campaign_audience_migration');
    if ($mode==='coupon' && (achbotCouponTargetMigrationRequired($draft) ||
        ($current!==null && achbotCouponTargetMigrationRequired($current))))
        throw new InvalidArgumentException('promotion_coupon_target_migration');
    if ($mode==='campaign') {
        // Preserve known authoring intent independently of live counters.
        // Never infer initial quota or a relative date from a legacy row.
        $authoring=$current===null?[]:(achbotPromotionRuleConfig($current,$now)['authoring']??[]);
        if ($current===null) {
            if (is_int($draft['remaining'])) $authoring['initial_quota']=$draft['remaining'];
            $authoring['start_on_activation']=$startOnActivation;
            if (isset($draft['relative_duration'])) $authoring['relative_duration']=$draft['relative_duration'];
        } elseif (!empty($draft['schedule_changed'])) {
            if ((int)$current['starts_at']!==$draft['start']) $authoring['start_on_activation']=false;
            $oldEnd=$current['ends_at']===null?null:(int)$current['ends_at'];
            if ((int)$current['starts_at']!==$draft['start'] || $oldEnd!==$draft['end'])
                unset($authoring['relative_duration']);
        }
        unset($draft['config']['authoring']);
        if ($authoring) $draft['config']['authoring']=$authoring;
    }
    $config=json_encode($draft['config'],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
    if ($mode==='coupon' && $current!==null) {
        if ($current['rule_mode']!=='coupon') throw new DomainException('promotion_editor_closed');
        foreach (['amount','min','cap'] as $key) achbotAudienceInt($draft[$key],0,2147483647);
        foreach (['remaining','limit'] as $key) achbotAudienceInt($draft[$key],-1,2147483647);
        $row=$current;$row['rule_config']=$config;
        $row['type']=$draft['type'];$row['amount']=$draft['amount'];
        $row['min_price']=$draft['min'];$row['max_discount']=$draft['cap'];
        $row['title']=trim($draft['title']);$row['can_use']=$draft['limit'];
        if ($row['title']==='' || !mb_check_encoding($row['title'],'UTF-8') || mb_strlen($row['title'],'UTF-8')>255)
            throw new InvalidArgumentException('promotion_title');
        if (!empty($draft['schedule_changed'])) {
            achbotAudienceInt($draft['start']);
            if ($draft['end']!==null && (!is_int($draft['end']) || $draft['end']<=$draft['start']))
                throw new InvalidArgumentException('promotion_schedule');
            $row['expire_date']=0;$row['starts_at']=$draft['start'];$row['ends_at']=$draft['end'];
        }
        return $row;
    }
    $title=trim($draft['title']);
    if (in_array($mode,['coupon','gift'],true)) {
        if (!is_string($draft['code']??null) || !preg_match('/\A[A-Za-z0-9_]{1,100}\z/D',$draft['code'])) throw new InvalidArgumentException('discount_code_invalid');
        if ($title==='') $title=$draft['code'];
    }
    if ($title==='' || !mb_check_encoding($title,'UTF-8') || mb_strlen($title,'UTF-8')>255)
        throw new InvalidArgumentException('promotion_title');
    foreach (['amount','min','cap'] as $key) achbotAudienceInt($draft[$key],0,2147483647);
    if ($mode==='campaign' && $draft['id']===null && $draft['remaining']===null)
        throw new DomainException('promotion_copy_quota_unknown');
    foreach (['remaining','limit'] as $key) achbotAudienceInt($draft[$key],-1,2147483647);
    achbotAudienceInt($draft['priority'],-2147483648,2147483647);
    achbotAudienceInt($draft['start']);
    if ($draft['end']!==null && (!is_int($draft['end']) || $draft['end']<=$draft['start']))
        throw new InvalidArgumentException('promotion_schedule');
    $row=['rule_mode'=>$mode,'title'=>$title,'rule_config'=>$config,
        'starts_at'=>$draft['start'],'ends_at'=>$draft['end'],'priority'=>$draft['priority'],
        'type'=>$draft['type'],'amount'=>$draft['amount'],'min_price'=>$draft['min'],'max_discount'=>$draft['cap'],
        'expire_date'=>0,'expire_count'=>$draft['remaining'],'can_use'=>$draft['limit'],'used_by'=>null,
        'audience_type'=>'all','audience_user_id'=>null,'target_type'=>'all','target_id'=>null,
        'hash_id'=>in_array($mode,['coupon','gift'],true)?$draft['code']:($current['hash_id']??'draft'),'is_active'=>$current['is_active']??($mode==='coupon'?1:0),
        'archived_at'=>null,'ended_at'=>null];
    if ($current!==null && in_array($mode,['gift','topup'],true)) {
        // Existing legacy predicates and identity are not editable here. Preview
        // exactly the policy that the shared update command will retain.
        foreach (['hash_id','audience_type','audience_user_id','target_type','target_id','used_by'] as $key)
            $row[$key]=$current[$key];
        if (empty($draft['schedule_changed'])) {
            // An unrelated edit retains the exact original representation.
            $row['expire_date']=$current['expire_date'];
            $row['starts_at']=$current['starts_at'];$row['ends_at']=$current['ends_at'];
        }
        // An explicitly confirmed schedule replaces the effective legacy
        // cutoff, just as a coupon schedule edit does. No background migration.
    }
    return $row;
}
/** Validate selected target identities at authoring/activation, before
 * locking the rule (checkout locks plan before rule). The actual quote
 * still evaluates the exact target and current commercial capability. */
function achbotPromotionAdminTargets(mysqli $db,array $config,bool $locked,bool $inspect=false): array {
    if ($inspect && $locked) throw new LogicException('promotion_inspection_readonly');
    $references=[];$complete=true;
    foreach (['servers'=>'server_info','categories'=>'server_categories','plans'=>'server_plans'] as $key=>$table) {
        $ids=$config['scope'][$key]??[];
        sort($ids,SORT_NUMERIC);
        foreach ($ids as $id) {
            if (!$inspect) {
                if (!achbotProviderRow($db,"SELECT id FROM $table WHERE id=? AND active=1".($locked?' FOR UPDATE':''),'i',[$id]))
                    throw new DomainException('promotion_target_unavailable');
                continue;
            }
            // Use the same active=1 predicate; keep inactive metadata and
            // missing identities visible without changing locked admission.
            $row=achbotProviderRow($db,"SELECT title,active=1 AS available FROM $table WHERE id=?",'i',[$id]);
            $available=$row!==null && (int)$row['available']===1;
            $references[$key][]=['id'=>$id,'title'=>$row['title']??null,'available'=>$available];
            $complete=$complete && $available;
        }
    }
    // Optional campaign association is authoring/report metadata, never
    // a live service eligibility predicate. Archived/ended campaigns are
    // still legitimate historical identities; no campaign lock is needed.
    if (isset($config['campaign_id'])) {
        $id=$config['campaign_id'];
        $row=achbotProviderRow($db,"SELECT title FROM discounts WHERE id=? AND rule_mode='campaign'",'i',[$id]);
        if (!$inspect&&$row===null) throw new DomainException('promotion_target_unavailable');
        if ($inspect) {
            $references['campaignlink'][]=['id'=>$id,'title'=>$row['title']??null,'available'=>$row!==null];
            $complete=$complete&&$row!==null;
        }
    }
    return ['references'=>$references,'complete'=>$complete];
}
/** Same quota domain and journal as the existing coupon owner. Do not
 * overwrite a remaining count that changed while an editor was open. */
function achbotPromotionAdminRemainingValue(mysqli $db,array $row,array $draft,bool $locked): int {
    $id=(int)$row['id'];$current=(int)$row['expire_count'];
    if (!$draft['remaining_changed']) return $current;
    if ($current!==$draft['original_remaining']) throw new DomainException('promotion_capacity_changed');
    $remaining=$draft['remaining'];
    if ($remaining!==-1) {
        $held=achbotDiscountHeldLocked($db,$id,$locked);
        $consumed=(int)achbotProviderRow($db,"SELECT COUNT(*) AS n FROM discount_redemptions FORCE INDEX (idx_discount_quota)
            WHERE discount_id=? AND state='consumed'".($locked?' FOR UPDATE':''),'i',[$id])['n'];
        if ($remaining<$held || $remaining>2147483647-$consumed)
            throw new DomainException('promotion_capacity_below_holds_or_restore');
    }
    return $remaining;
}
function achbotPromotionAdminRemainingLocked(mysqli $db,array $row,array $draft,int $actor,string $source,string $input): int {
    $remaining=achbotPromotionAdminRemainingValue($db,$row,$draft,true);
    $current=(int)$row['expire_count'];
    if ($remaining!==$current)
        achbotDiscountAdjustmentWriteLocked($db,(int)$row['id'],$actor,'remaining_edit',null,$remaining,$current,$source,$input);
    return $remaining;
}
function achbotPromotionAdminRequireActor(mysqli $db,int $actor,int $primary): void {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        !achbotAdminCanLocked($db,$actor,$primary,'operations'))
        throw new DomainException('promotion_admin_unauthorized');
}
function achbotPromotionAdminSaveLocked(mysqli $db,int $actor,int $primary,array $draft,int $now,string $source,string $input): int {
    achbotPromotionAdminRequireActor($db,$actor,$primary);
    achbotDiscountRequireStorage($db);
    $id=$draft['id'];$mode=$draft['mode'];
    $current=$id===null?null:achbotPromotionAdminRule($db,$id,$mode);
    $candidate=achbotPromotionAdminValidationRow($draft,$current,$now);
    $terms=achbotPromotionTerms($candidate,$now);
    if ($terms===null) throw new DomainException('promotion_policy_invalid');
    $config=achbotPromotionRuleConfig($candidate,$now);
    achbotPromotionAdminTargets($db,$config,true);
    if ($id!==null) {
        $current=achbotPromotionAdminRule($db,$id,$mode,true);
        if (!$current || $current['archived_at']!==null || $current['ended_at']!==null || ($mode!=='coupon' && achbotPromotionAdminStatus($current,$now)==='ended') ||
            !hash_equals(achbotPromotionRuleRevision($current),(string)$draft['revision']))
            throw new DomainException('promotion_editor_stale');
        $candidate=achbotPromotionAdminValidationRow($draft,$current,$now);
        if (achbotPromotionTerms($candidate,$now)===null) throw new DomainException('promotion_policy_invalid');
    }
    if (achbotPromotionAudienceDefinition($db,$candidate,$config,$now,true)===null)
        throw new DomainException('promotion_group_unavailable');
    $revision=bin2hex(random_bytes(8));
    if ($id===null) {
        if ($mode==='coupon') return achbotDiscountInsertCouponLocked($db,$candidate);
        if ($mode==='gift') {
            $lease=achbotDiscountCodeLease($db,$candidate['hash_id']);
            if ((int)(achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS held','s',[$lease])['held']??0)!==1)
                throw new DomainException('discount_code_lease_required');
            if (achbotDiscountCodeConflict($db,$candidate['hash_id'],true))
                throw new DomainException('discount_code_exists');
        }
        $q=achbotProviderStatement($db,"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,
            min_price,max_discount,expire_date,expire_count,can_use,is_active,starts_at,ends_at,priority,admin_state_token)
            VALUES (?,?,?,?,?,?,?,?,0,?,?,0,?,?,?,?)",'sssssiiiiiiiis',[
                $mode==='gift'?$candidate['hash_id']:$mode.':'.bin2hex(random_bytes(16)),$mode,$candidate['title'],$candidate['rule_config'],$candidate['type'],
                $candidate['amount'],$candidate['min_price'],$candidate['max_discount'],$candidate['expire_count'],
                $candidate['can_use'],$candidate['starts_at'],$candidate['ends_at'],$candidate['priority'],$revision]);
        $id=(int)$db->insert_id;
    } elseif ($mode==='coupon') {
        $remaining=achbotPromotionAdminRemainingLocked($db,$current,$draft,$actor,$source,$input);
        $q=achbotProviderStatement($db,"UPDATE discounts SET title=?,rule_config=?,type=?,amount=?,min_price=?,max_discount=?,
            expire_count=?,can_use=?,expire_date=?,starts_at=?,ends_at=?,audience_type=?,audience_user_id=?,target_type=?,target_id=?,admin_state_token=?
            WHERE id=? AND rule_mode='coupon'",'sssiiiiiiiisisisi',[
            $candidate['title'],$candidate['rule_config'],$candidate['type'],$candidate['amount'],$candidate['min_price'],$candidate['max_discount'],
            $remaining,$candidate['can_use'],$candidate['expire_date'],$candidate['starts_at'],$candidate['ends_at'],
            $candidate['audience_type'],$candidate['audience_user_id'],$candidate['target_type'],$candidate['target_id'],$revision,$id]);
    } else {
        $remaining=achbotPromotionAdminRemainingLocked($db,$current,$draft,$actor,$source,$input);
        $q=achbotProviderStatement($db,"UPDATE discounts SET title=?,rule_config=?,type=?,amount=?,min_price=?,max_discount=?,
            expire_count=?,can_use=?,expire_date=?,starts_at=?,ends_at=?,priority=?,admin_state_token=? WHERE id=? AND rule_mode=?",
            'sssiiiiiiiiisis',[$candidate['title'],$candidate['rule_config'],$candidate['type'],$candidate['amount'],
                $candidate['min_price'],$candidate['max_discount'],$remaining,$candidate['can_use'],
                $mode==='campaign'?$current['expire_date']:$candidate['expire_date'],$candidate['starts_at'],
                $candidate['ends_at'],$candidate['priority'],$revision,$id,$mode]);
    }
    $n=$q->affected_rows;$q->close();
    if ($id<=0 || $n!==1 || $db->warning_count!==0) throw new RuntimeException('promotion_admin_write');
    return $id;
}
function achbotPromotionAdminStatus(array $r,int $now): string {
    if ($r['archived_at']!==null) return 'archived';
    if ($r['ended_at']!==null || ((int)$r['expire_date']>0 && (int)$r['expire_date']<=$now) ||
        ($r['ends_at']!==null && (int)$r['ends_at']<=$now)) return 'ended';
    if (!(int)$r['is_active']) return $r['enabled_at']===null && $r['rule_mode']!=='coupon'?'draft':'paused';
    if ((int)$r['starts_at']>$now) return 'scheduled';
    return 'active';
}
/** Read-only availability is distinct from the configured lifecycle.
 * No approval or admission rule is changed by this projection. */
function achbotPromotionAdminHealth(mysqli $db,array $r,int $now): array {
    $state=achbotPromotionAdminStatus($r,$now);$reasons=[];
    if (in_array($state,['active','scheduled'],true)) {
        $terms=achbotPromotionTerms($r,$now);
        if ($terms===null) $reasons[]='invalid_policy';
        else {
            try {
                $aud=achbotPromotionAudienceDefinition($db,$r,achbotPromotionRuleConfig($r,$now),$now,false,true);
                if ($aud===null || $aud['definition']===null) $reasons[]='unavailable_group';
                if (!achbotPromotionAdminTargets($db,$terms['config']??achbotPromotionRuleConfig($r,$now),false,true)['complete'])
                    $reasons[]='unavailable_target';
            } catch (DomainException|InvalidArgumentException|JsonException $e) {$reasons[]='invalid_policy';}
            $remaining=(int)$r['expire_count'];
            if ($remaining!==-1 && $remaining<=achbotDiscountHeldLocked($db,(int)$r['id'],false))
                $reasons[]=$remaining===0?'exhausted':'reserved';
        }
    }
    return ['state'=>$state,'reasons'=>$reasons];
}
/** Actual named-group consumers. Only open drafts and approved future rule
 * definitions are mutable dependencies. Admitted sends and redemptions
 * remain historical evidence, not dependent actions to cancel. */
/** Direct and transitive reverse references, from the existing definitions.
 * Walk each group once; historical jobs keep their frozen evidence and do
 * not become mutable dependencies. No persisted reverse membership index. */
function achbotPromotionSegmentDependencies(mysqli $db,int $id,int $now): array {
    $refs=[];$reverse=[];$groups=[];
    $q=achbotProviderStatement($db,'SELECT id,title,archived_at,definition FROM customer_segments ORDER BY id');
    try {
        $q->bind_result($groupId,$title,$archived,$json);
        while ($q->fetch()) {
            $gid=(int)$groupId;
            $groups[$gid]=['id'=>$gid,'kind'=>'segment','title'=>$title,'state'=>$archived===null?'active':'archived','future'=>$archived===null];
            foreach (achbotAudienceReferenceIds(json_decode($json,true,512,JSON_THROW_ON_ERROR)) as $child)
                $reverse[$child][]=$gid;
        }
    } finally {$q->close();}
    $affected=[$id=>true];$queue=[$id];
    for ($i=0;$i<count($queue);++$i) foreach ($reverse[$queue[$i]]??[] as $gid) {
        if (isset($affected[$gid])) continue;
        $affected[$gid]=true;$queue[]=$gid;$refs[]=$groups[$gid];
    }
    $uses=static function(array $config) use($affected):bool {
        foreach (is_array($config['segments']??null)?$config['segments']:[] as $gid)
            if (is_int($gid)&&isset($affected[$gid])) return true;
        if (is_array($config['audience']??null))
            foreach (achbotAudienceReferenceIds($config['audience']) as $gid) if (isset($affected[$gid])) return true;
        return false;
    };
    $groupUses=static function(mixed $group) use($affected):bool {
        return is_string($group) && preg_match('/^seg_([1-9][0-9]*)$/D',$group,$m) &&
            isset($affected[(int)$m[1]]);
    };
    $conditionUses=static function(mixed $condition) use($affected):bool {
        if (is_array($condition))
            foreach (achbotAudienceReferenceIds($condition) as $gid) if (isset($affected[$gid])) return true;
        return false;
    };
    $frozenUses=static function(mixed $definition) use($id,&$frozenUses):bool {
        if (!is_array($definition)) return false;
        if (($definition['kind']??null)==='segment_frozen')
            return array_key_exists($id,$definition['groups']);
        foreach ($definition['conditions']??[] as $child)
            if ($frozenUses($child)) return true;
        return false;
    };
    $campaignUses=[];
    $q=achbotProviderStatement($db,"SELECT id,rule_mode,title,hash_id,is_active,archived_at,ended_at,expire_date,ends_at,enabled_at,starts_at,rule_config
        FROM discounts WHERE rule_config IS NOT NULL ORDER BY id");
    try {
        foreach ($q->get_result() as $r) {
            $config=json_decode($r['rule_config'],true,512,JSON_THROW_ON_ERROR);
            if (!is_array($config)||!$uses($config)) continue;
            if ($r['rule_mode']==='campaign') $campaignUses[(int)$r['id']]=true;
            $state=achbotPromotionAdminStatus($r,$now);
            $refs[]=['id'=>(int)$r['id'],'kind'=>$r['rule_mode'],'title'=>$r['title']??$r['hash_id'],'state'=>$state,
                'future'=>!in_array($state,['ended','archived'],true)];
        }
    } finally {$q->close();}
    require_once __DIR__.'/../Broadcast/CampaignStages.php';
    $q=achbotProviderStatement($db,"SELECT a.id,a.state,a.campaign_id,s.title,
        JSON_VALUE(s.audience_snapshot,'$.id') AS group_id,
        IF(JSON_VALUE(s.audience_snapshot,'$.kind')='campaign_stage',s.audience_snapshot,NULL) AS audience_snapshot
        FROM broadcast_automations a JOIN send_list s ON s.id=a.template_job_id
        WHERE JSON_VALUE(s.audience_snapshot,'$.kind') IN ('segment','campaign_stage') ORDER BY a.id");
    try {
        foreach ($q->get_result() as $r) {
            $future=in_array($r['state'],['active','paused','review'],true);
            $linked=$r['audience_snapshot']!==null;
            $found=false;
            if (!$linked) $found=isset($affected[(int)$r['group_id']]);
            else {
                $snapshot=achbotBroadcastDraftSnapshot($r);
                $source=$snapshot['source'];
                // Captured graph evidence retains historical dependencies
                // even when the current group graph has since changed.
                $found=$frozenUses($snapshot['definition']) ||
                    $frozenUses($snapshot['eligibility']['definition']??null) ||
                    array_key_exists($id,$snapshot['dependencies']);
                foreach ([$snapshot['base'],$snapshot['eligibility']??[]] as $base) {
                    if (isset($base['id']) && (int)$base['id']===$id) $found=true;
                    foreach (['groups','dependencies'] as $key)
                        foreach ($base[$key]??[] as $dep)
                            if ((int)$dep['id']===$id) $found=true;
                }
                // Current authored references matter for future re-review,
                // never retrofit them onto already admitted history.
                if ($future && ($groupUses($source['group']) || $conditionUses($source['conditions']) ||
                    (isset($campaignUses[(int)$r['campaign_id']]) &&
                    ($source['group']==='campaign' || achbotCampaignStageHasKind($source['conditions'],'campaign_eligible'))))) $found=true;
            }
            if ($found) {
                $ref=['id'=>(int)$r['id'],'kind'=>'automation','title'=>(string)$r['title'],'state'=>$r['state'],'future'=>$future];
                if ($linked) $ref['campaign_id']=(int)$r['campaign_id'];
                $refs[]=$ref;
            }
        }
    } finally {$q->close();}
    // Count private drafts without projecting any actor, title or content.
    $drafts=0;
    $q=achbotProviderStatement($db,"SELECT mode,payload FROM promotion_admin_drafts WHERE state='open'");
    try {
        $q->bind_result($mode,$json);
        while ($q->fetch()) {
            $draft=json_decode($json,true,512,JSON_THROW_ON_ERROR);
            $found=is_array($draft['config']??null)&&$uses($draft['config']);
            if (!$found&&$mode==='segment'&&is_array($draft['definition']??null))
                foreach (achbotAudienceReferenceIds($draft['definition']) as $gid) if (isset($affected[$gid])) {$found=true;break;}
            if (!$found&&$mode==='broadcast') $found=$groupUses($draft['group']??null);
            if (!$found&&$mode==='campaign') foreach ($draft['stages']??[] as $stage) {
                if ($groupUses($stage['message']['group']??null) || $conditionUses($stage['conditions']??null)) {
                    $found=true;break;
                }
            }
            if ($found) ++$drafts;
        }
    } finally {$q->close();}
    return ['references'=>$refs,'private_drafts'=>$drafts];
}
/** Revision-bound operator preview; include referenced group revisions so
 * a changed definition cannot be implicitly enabled from an older screen. */
function achbotPromotionAdminPreview(mysqli $db,array $r,int $now,bool $locked=false,bool $measure=true,bool $inspect=false): ?array {
    $terms=achbotPromotionTerms($r,$now);
    if ($terms===null) return null;
    $config=achbotPromotionRuleConfig($r,$now);
    // Locked callers already validate targets before taking the rule lock.
    $targets=$locked?['references'=>[],'complete'=>true]:achbotPromotionAdminTargets($db,$config,false,$inspect);
    $aud=achbotPromotionAudienceDefinition($db,$r,$config,$now,$locked,$inspect);
    if ($aud===null) return null;
    $complete=$aud['definition']!==null;
    $approvable=$complete && $targets['complete'];
    $evidence=[achbotPromotionRuleRevision($r),$aud['segments']];
    if (!empty($aud['inline_dependencies'])) $evidence[]=$aud['inline_dependencies'];
    $identity=substr(hash('sha256',json_encode($evidence,JSON_THROW_ON_ERROR)),0,24);
    return ['token'=>$approvable?$identity:null,'identity'=>$identity,
        'count'=>$locked || !$measure || !$complete?null:achbotAudienceCount($db,$aud['definition'],$now),
        'count_available'=>$complete,'terms'=>$terms,'config'=>$config,
        'groups'=>$aud['references']??$aud['segments'],'required'=>$aud['required'],
        'targets'=>$targets['references'],'display_remaining'=>(int)$r['expire_count']];
}
function achbotPromotionAdminStateLocked(mysqli $db,int $actor,int $primary,int $id,string $action,string $expected,int $now): void {
    achbotPromotionAdminRequireActor($db,$actor,$primary);
    $before=achbotProviderRow($db,"SELECT * FROM discounts WHERE id=? AND rule_mode IN ('campaign','gift','topup','reward')",'i',[$id]);
    if (!$before || $before['archived_at']!==null) throw new DomainException('promotion_editor_closed');
    if ($action==='enable') achbotPromotionAdminTargets($db,achbotPromotionRuleConfig($before,$now),true);
    $r=achbotPromotionAdminRule($db,$id,$before['rule_mode'],true);
    if (!$r || $r['archived_at']!==null || achbotPromotionRuleRevision($before)!==achbotPromotionRuleRevision($r))
        throw new DomainException('promotion_editor_stale');
    $status=achbotPromotionAdminStatus($r,$now);
    $postEnd=false;
    if ($status==='ended' && $r['rule_mode']==='campaign') {
        require_once __DIR__.'/../Broadcast/CampaignStages.php';
        $postEnd=achbotCampaignStageHasFuture($db,$r);
    }
    if ($action==='enable') {
        $preview=achbotPromotionAdminPreview($db,$r,$now,true);
        if ($preview===null || ($status==='ended' && !$postEnd) || $preview['token']===null || !hash_equals($preview['token'],$expected))
            throw new DomainException('promotion_preview_stale');
        $set='is_active=1,enabled_at=COALESCE(enabled_at,UTC_TIMESTAMP(6))';
    } else {
        if (!hash_equals(substr(achbotPromotionRuleRevision($r),0,24),$expected))
            throw new DomainException('promotion_editor_stale');
        $set=match($action) {
            'pause'=>$status==='ended'&&!$postEnd?throw new DomainException('promotion_editor_closed'):'is_active=0',
            'end'=>$status==='ended'&&!$postEnd?throw new DomainException('promotion_editor_closed'):'is_active=0,ended_at=UTC_TIMESTAMP(6)',
            'archive'=>$status!=='ended'?throw new DomainException('promotion_editor_closed'):'is_active=0,archived_at=UTC_TIMESTAMP(6)',
            default=>throw new InvalidArgumentException('promotion_admin_action')
        };
    }
    $q=achbotProviderStatement($db,"UPDATE discounts SET $set,admin_state_token=? WHERE id=? AND rule_mode=?",
        'sis',[bin2hex(random_bytes(8)),$id,$before['rule_mode']]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1) throw new RuntimeException('promotion_admin_state');
    if ($r['rule_mode']==='campaign' && in_array($action,['end','archive'],true)) {
        require_once __DIR__.'/../Broadcast/CampaignStages.php';
        achbotCampaignStageEndAllLocked($db,$id);
    }
}


/** Existing coupon toggle semantics, shared by ordinary/detail/search views. */
function achbotDiscountAdminToggle(mysqli $db,int $actor,int $primary,int $id,int $expected,string $revision): void {
    if (!$db->begin_transaction()) throw new RuntimeException('discount_admin_begin');
    try {
        achbotPromotionAdminRequireActor($db,$actor,$primary);
        $rule=achbotProviderRow($db,"SELECT * FROM discounts WHERE id=? AND rule_mode='coupon' AND archived_at IS NULL FOR UPDATE",'i',[$id]);
        if (!$rule || (int)$rule['is_active']!==$expected || !hash_equals($rule['admin_state_token'],$revision) ||
            (!$expected && achbotPromotionTerms($rule,time())===null)) throw new DomainException('discount_editor_target_changed');
        $q=achbotProviderStatement($db,'UPDATE discounts SET is_active=?,admin_state_token=? WHERE id=?','isi',[1-$expected,bin2hex(random_bytes(8)),$id]);$q->close();
        if (!$db->commit()) throw new RuntimeException('discount_admin_commit');
    } catch (Throwable $e) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        throw $e;
    }
}
