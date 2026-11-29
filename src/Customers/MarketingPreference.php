<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ProviderStorage.php';

/** Authenticated application actor only. Unknown is never an opt-in.
 * This is a delivery preference, not a marketing audience or account gate. */
function achbotMarketingPreference(mysqli $db,int $actor,bool $locked=false): ?array {
    if ($actor<=0) return null;
    $u=achbotProviderRow($db,'SELECT marketing_consent,marketing_revision,marketing_changed_at FROM users WHERE userid=?'.
        ($locked?' FOR UPDATE':''),'i',[$actor]);
    if (!$u) return null;
    return ['enabled'=>$u['marketing_consent']===null?null:(int)$u['marketing_consent']===1,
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
        if ($current['enabled']!==$enabled) {
            $stmt=achbotProviderStatement($db,'UPDATE users SET marketing_consent=?,marketing_revision=marketing_revision+1,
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
