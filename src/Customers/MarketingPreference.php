<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ProviderStorage.php';
require_once __DIR__.'/Segments.php';

/** Default-on delivery preference, not a claim of affirmative consent.
 * Keep the customer's withdrawal distinct from a subsequent staff
 * restoration based on renewed permission. All broadcast paths use this
 * predicate; financial audiences and essential notices do not. */
function achbotMarketingEnabledSql(): string {
    return '(u.marketing_consent IS NULL OR u.marketing_consent=1 OR u.marketing_reenabled_by IS NOT NULL)';
}

function achbotMarketingPreference(mysqli $db,int $actor,bool $locked=false): ?array {
    if ($actor<=0) return null;
    $u=achbotProviderRow($db,'SELECT u.marketing_consent,u.marketing_revision,u.marketing_changed_at,u.marketing_reenabled_by, '.achbotMarketingEnabledSql().' AS enabled FROM users u WHERE u.userid=?'.
        ($locked?' FOR UPDATE':''),'i',[$actor]);
    if (!$u) return null;
    return ['enabled'=>(int)$u['enabled']===1,
        'choice'=>$u['marketing_consent']===null?null:(int)$u['marketing_consent']===1,
        'reenabled_by'=>$u['marketing_reenabled_by']===null?null:(int)$u['marketing_reenabled_by'],
        'revision'=>(int)$u['marketing_revision'],'changed_at'=>$u['marketing_changed_at']];
}

/** Explicit desired state and CAS prevent stale controls from opting a
 * customer back in. A versionless opt-out is deliberately always valid. */
function achbotMarketingSetPreference(mysqli $db,int $actor,bool $enabled,?int $expected): ?array {
    if ($actor<=0 || ($expected===null && $enabled) || ($expected!==null && $expected<0)) return null;
    $begun=false;
    try {
        if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 || !$db->begin_transaction()) return null;
        $begun=true;
        $current=achbotMarketingPreference($db,$actor,true);
        if (!$current || ($expected!==null && $expected!==$current['revision'])) {
            $db->rollback();return null;
        }
        // A fresh withdrawal also invalidates any earlier restoration preview,
        // even if the customer was already disabled when pressing opt-out.
        if (!$enabled || $current['choice']!==$enabled || $current['reenabled_by']!==null) {
            $stmt=achbotProviderStatement($db,'UPDATE users SET marketing_consent=?,marketing_reenabled_by=NULL,marketing_revision=marketing_revision+1,
                marketing_changed_at=UTC_TIMESTAMP(6) WHERE userid=? AND marketing_revision=?','iii',[(int)$enabled,$actor,$current['revision']]);
            $n=$stmt->affected_rows;$stmt->close();
            if ($n!==1) throw new RuntimeException('marketing_preference_unconfirmed');
        }
        $result=achbotMarketingPreference($db,$actor);
        if (!$result || !$db->commit()) throw new RuntimeException('marketing_preference_commit_unconfirmed');
        return $result;
    } catch (Throwable $e) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        error_log('achbot_marketing_preference_deferred actor='.$actor.' class='.get_class($e));
        return null;
    }
}

/** Exact existing segment or everyone. The preview token binds the staff
 * actor, current definition and affected user revisions, not just a count.
 * Blocked/banned users are excluded from restoration. */
function achbotMarketingGroupPlan(mysqli $db,int $actor,int $scope,int $now,bool $locked=false): array {
    $segment=$scope===0?null:achbotSegmentRead($db,$scope,$now,$locked);
    if ($scope<0 || ($scope!==0 && !$segment)) throw new DomainException('marketing_group_unavailable');
    $definition=$segment['definition']??['kind'=>'everyone'];
    $filter=$locked?achbotAudienceRecipientPredicate().' AND NOT '.achbotMarketingEnabledSql():'1';
    $fields='u.marketing_revision, '.achbotMarketingEnabledSql().' AS enabled, '.achbotAudienceRecipientPredicate().' AS eligible';
    $plan=achbotAudienceExecutionPlan($definition,$now,$locked,0);
    $enabled=0;$excluded=0;$ids=[];
    $hash=hash_init('sha256');
    hash_update($hash,json_encode([$actor,$scope,$segment['revision']??null],JSON_THROW_ON_ERROR));
    $observe=static function(array $row) use(&$enabled,&$excluded,&$ids,$hash):void {
        if (!(int)$row['eligible']) {$excluded++;return;}
        if ((int)$row['enabled']) {$enabled++;return;}
        $ids[]=(int)$row['id'];
        hash_update($hash,json_encode([(int)$row['id'],(int)$row['userid'],(int)$row['marketing_revision']],JSON_THROW_ON_ERROR));
    };
    if (isset($plan['compiled'])) {
        [$where,$params]=$plan['compiled'];
        $s=achbotProviderStatement($db,'SELECT u.id,u.userid, '.$fields.' FROM users u WHERE ('.$where.') AND ('.$filter.') ORDER BY u.id'.($locked?' FOR UPDATE':''),
            str_repeat('i',count($params)),$params);
        try {
            $rows=$s->get_result();
            if (!$rows) throw new RuntimeException('marketing_group_read_failed');
            while ($row=$rows->fetch_assoc()) $observe($row);
            $rows->free();
        } finally {$s->close();}
    } else achbotAudienceVisit($db,$definition,$now,['where'=>$filter,'fields'=>$fields],
        static function(array $page) use($observe):bool {
            foreach ($page as $row) if ($row['matched']===true) $observe($row);
            return true;
        },$locked);
    return ['title'=>$segment['title']??null,'enabled'=>$enabled,'disabled'=>count($ids),
        'excluded'=>$excluded,'ids'=>$ids,'token'=>substr(hash_final($hash),0,24)];
}
function achbotMarketingGroupPreview(mysqli $db,int $actor,int $primary,int $scope): ?array {
    if (!achbotAdminCanFor($db,$actor,$primary,'operations')) return null;
    try {return achbotMarketingGroupPlan($db,$actor,$scope,time());}
    catch (Throwable $e) {
        error_log('achbot_marketing_group_preview_failed actor='.$actor.' scope='.$scope.' class='.get_class($e));
        return null;
    }
}

/** Staff confirms restored recipient permission for the exact previewed
 * cohort. Preserve the customer's prior explicit choice and record the
 * real operator; this command creates no broadcast or delivery intent. */
function achbotMarketingGroupRestore(mysqli $db,int $actor,int $primary,int $scope,string $token): array {
    $begun=false;
    try {
        if (!preg_match('/^[a-f0-9]{24}$/D',$token) ||
            (int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
            !$db->begin_transaction()) return ['status'=>'denied'];
        $begun=true;
        if (!achbotAdminCanLocked($db,$actor,$primary,'operations')) throw new DomainException('marketing_group_denied');
        $p=achbotMarketingGroupPlan($db,$actor,$scope,time(),true);
        if (!$p['ids'] || !hash_equals($p['token'],$token)) {
            $db->rollback();return ['status'=>'stale'];
        }
        // Batches bound SQL parameter count, not the operator's audience.
        foreach (array_chunk($p['ids'],1000) as $ids) {
            $s=achbotProviderStatement($db,'UPDATE users SET marketing_reenabled_by=?,
                marketing_revision=marketing_revision+1,marketing_changed_at=UTC_TIMESTAMP(6)
                WHERE marketing_consent=0 AND marketing_reenabled_by IS NULL AND id IN ('.
                implode(',',array_fill(0,count($ids),'?')).')',
                str_repeat('i',count($ids)+1),[$actor,...$ids]);
            $changed=$s->affected_rows;$s->close();
            if ($changed!==count($ids) || $db->warning_count!==0)
                throw new RuntimeException('marketing_group_write_unconfirmed');
        }
        if (!$db->commit()) throw new RuntimeException('marketing_group_commit_unconfirmed');
        return ['status'=>'restored','count'=>$p['disabled']];
    } catch (Throwable $e) {
        if ($begun) try {$db->rollback();} catch (Throwable $ignored) {}
        if (!($e instanceof DomainException))
            error_log('achbot_marketing_group_restore_failed actor='.$actor.' scope='.$scope.' class='.get_class($e));
        return ['status'=>'denied'];
    }
}
