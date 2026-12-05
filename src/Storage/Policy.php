<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ProviderStorage.php';
require_once __DIR__.'/../Admin/Access.php';

/** One installation-local maintenance lease. Use short local transactions;
 * do not hold this lease across HTTP, Telegram, backup streaming or DDL.
 * The existing broadcast Cron is still the only background executor. */
function achbotStorageLease(mysqli $db,callable $action,array $busy): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0)
        throw new LogicException('storage_maintenance_nested_transaction');
    $name=achbotDatabaseLockName($db,'storage-maintenance');
    $r=achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$name]);
    if ($r['acquired']===null) throw new RuntimeException('storage_maintenance_lease_unknown');
    if ((int)$r['acquired']!==1) return $busy;
    try {return $action();}
    finally {
        $r=achbotProviderRow($db,'SELECT RELEASE_LOCK(?) AS released','s',[$name]);
        if ((int)($r['released']??0)!==1)
            throw new RuntimeException('storage_maintenance_lease_release');
    }
}

function achbotStorageAtomic(mysqli $db,callable $action): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
        !$db->begin_transaction()) throw new RuntimeException('storage_maintenance_begin');
    try {
        $r=$action();
        if (!$db->commit()) throw new RuntimeException('storage_maintenance_commit');
        return $r;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}

function achbotStorageCategories(): array {
    // Public policy categories are independent of their executable sources.
    // Source keys are durable plan identities: do not expand an existing
    // key to a different data family. A new source gets its own key/horizon.
    // These are internal registered SQL identifiers, never caller input.
    return [
        'broadcast_history'=>[
            'broadcast-history-smart-v2'=>['table'=>'send_list','handler'=>'broadcast_history','mode'=>1],
            'broadcast-history-deep-v2'=>['table'=>'send_list','handler'=>'broadcast_history','mode'=>2],
        ],
        'advertising'=>['advertising-v1'=>['table'=>'send_list','handler'=>'advertising']],
        'abandoned_checkout'=>['closed-draft-v1'=>['table'=>'pays','handler'=>'draft']],
        'delivery'=>[
            'terminal-reports-v1'=>['table'=>'payment_followup_intents','handler'=>'followup','paid_credit'=>false],
            'paid-credit-v1'=>['table'=>'payment_followup_intents','handler'=>'followup','paid_credit'=>true],
            'service-delivery-v1'=>['table'=>'payment_delivery_intents','handler'=>'service_delivery'],
            'nonpaid-delivery-v1'=>['table'=>'payment_delivery_intents','handler'=>'service_delivery','nonpaid'=>true],
            'completed-message-edit-v1'=>['table'=>'bc_jobs','handler'=>'action_history'],
            'ended-automation-members-v1'=>['table'=>'broadcast_automations','handler'=>'automation_members'],
            'discarded-broadcast-draft-v1'=>['table'=>'send_list','handler'=>'broadcast_draft'],
            'terminal-schedule-members-v1'=>['table'=>'broadcast_automations','handler'=>'automation_members','schedule'=>true],
            'operational-duplicate-v1'=>['table'=>'payment_followup_intents','handler'=>'followup','operational'=>true],
            'service-report-extras-v1'=>['table'=>'payment_followup_intents','handler'=>'followup','paid_credit'=>false,'extras'=>true],
        ],
        'service'=>[
            'cancelled-plan-preparation-v1'=>['table'=>'service_plan_changes','handler'=>'plan_preparation'],
            'obsolete-import-preview-v1'=>['table'=>'add_link','handler'=>'import_preview'],
        ],
    ];
}
function achbotStorageDefaults(): array {
    return ['days'=>['abandoned_checkout'=>7,'advertising'=>30,'delivery'=>90,'service'=>90],
        'automatic'=>['abandoned_checkout'=>false,'advertising'=>false,'delivery'=>false,'service'=>false],
        'interval_seconds'=>86400,'history'=>['mode'=>'off','days'=>90],'actor'=>0,'revision'=>null];
}
function achbotStoragePolicyValues(array $days,array $automatic,int $interval,?array $history=null): array {
    $defaults=achbotStorageDefaults();
    $history??=$defaults['history'];
    if (count($history)!==2 || !in_array($history['mode']??null,['off','smart','deep'],true) ||
        !is_int($history['days']??null) || $history['days']<0 || $history['days']>intdiv(PHP_INT_MAX,86400))
        throw new InvalidArgumentException('storage_history_policy_values');
    if (array_diff_key($days,$defaults['days']) || array_diff_key($defaults['days'],$days) ||
        array_diff_key($automatic,$defaults['automatic']) || array_diff_key($defaults['automatic'],$automatic) ||
        $interval<=0)
        throw new InvalidArgumentException('storage_policy_fields');
    foreach ($defaults['days'] as $key=>$_) {
        if (!is_int($days[$key]) || $days[$key]<0 || $days[$key]>intdiv(PHP_INT_MAX,86400) ||
            !is_bool($automatic[$key])) throw new InvalidArgumentException('storage_policy_values');
        // An unimplemented category is not scheduled by this source.
        // Its agreed age can already be configured; enabling its handler
        // belongs to the complete domain delivery, not an age-based fallback.
        if ($automatic[$key] && !isset(achbotStorageCategories()[$key]))
            throw new InvalidArgumentException('storage_policy_handler_missing');
    }
    return ['days'=>$days,'automatic'=>$automatic,'interval_seconds'=>$interval,'history'=>['mode'=>$history['mode'],'days'=>$history['days']]];
}

function achbotStorageRole(mysqli $db,int $actor,int $primary,bool $locked): string {
    $complete=false;
    $role=achbotAdminLevel($actor,$db,$primary,$locked,false,$complete);
    if (!$complete) throw new RuntimeException('storage_role_unconfirmed');
    return $role;
}
function achbotStorageCategoryAllowed(string $role,string $category): bool {
    return isset(achbotStorageCategories()[$category]) && achbotAdminLevelCan($role,'operations') &&
        ($category!=='abandoned_checkout' || achbotAdminLevelCan($role,'payments'));
}
function achbotStoragePolicyAllowed(string $role): bool {
    return achbotAdminLevelCan($role,'bot_settings') && achbotAdminLevelCan($role,'operations');
}

/** Existing settings table owns the single retention configuration. Do
 * not infer an enabled scheduler from absent or malformed configuration.
 * The maintenance lease serializes its own document writers; lock only the
 * located primary key, never a full-table locking scan on setting.type. */
function achbotStoragePolicyRow(mysqli $db,bool $locked): ?array {
    $q=achbotProviderStatement($db,"SELECT id,type,value FROM setting WHERE type='STORAGE_RETENTION' ORDER BY id LIMIT 2");
    $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    if (count($rows)>1) throw new RuntimeException('storage_policy_ambiguous');
    if (!$rows) return null;
    if (!$locked) return $rows[0];
    $r=achbotProviderRow($db,'SELECT id,type,value FROM setting WHERE id=? FOR UPDATE','i',[(int)$rows[0]['id']]);
    if (!$r || $r['type']!=='STORAGE_RETENTION') throw new RuntimeException('storage_policy_identity');
    return $r;
}
function achbotStoragePolicyRead(mysqli $db): array {
    $row=achbotStoragePolicyRow($db,false);
    if (!$row) return achbotStorageDefaults();
    $v=json_decode((string)$row['value'],true,32,JSON_THROW_ON_ERROR);
    if (!is_array($v) || !is_array($v['days']??null) || !is_array($v['automatic']??null) ||
        !is_int($v['interval_seconds']??null) || !is_int($v['actor']??null) || $v['actor']<=0 ||
        !is_string($v['revision']??null) || !preg_match('/^[a-f0-9]{32}$/D',$v['revision']))
        throw new RuntimeException('storage_policy_invalid');
    if (array_key_exists('history',$v) && !is_array($v['history'])) throw new RuntimeException('storage_policy_invalid');
    return achbotStoragePolicyValues($v['days'],$v['automatic'],$v['interval_seconds'],$v['history']??null)+
        ['actor'=>$v['actor'],'revision'=>$v['revision']];
}

/** Compare revision against the actual document, not a cached UI value.
 * Caller owns the maintenance lease and SQL transaction. The same writer
 * serves callback toggles and the atomic generation-bound settings editor. */
function achbotStoragePolicySaveLocked(mysqli $db,int $actor,int $primary,?string $expected,array $v): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS n')['n']!==1 ||
        (int)(achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS n','s',[achbotDatabaseLockName($db,'storage-maintenance')])['n']??0)!==1)
        throw new LogicException('storage_policy_requires_lease_transaction');
    if (!achbotStoragePolicyAllowed(achbotStorageRole($db,$actor,$primary,true)))
        return ['status'=>'denied'];
    $row=achbotStoragePolicyRow($db,true);
    $old=achbotStoragePolicyRead($db);
    if ($old['revision']!==$expected) return ['status'=>'stale'];
    $v=achbotStoragePolicyValues($v['days'],$v['automatic'],$v['interval_seconds'],$v['history']??$old['history']);
    $next=$v+['actor'=>$actor,'revision'=>bin2hex(random_bytes(16))];
    $json=json_encode($next,JSON_THROW_ON_ERROR);
    if ($row) $q=achbotProviderStatement($db,'UPDATE setting SET value=? WHERE id=?','si',[$json,(int)$row['id']]);
    else $q=achbotProviderStatement($db,"INSERT INTO setting(type,value) VALUES ('STORAGE_RETENTION',?)",'s',[$json]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('storage_policy_write');
    // A new policy revision supersedes the previous automatic
    // authority, including a paused job. Keep its committed history.
    $q=achbotProviderStatement($db,"UPDATE storage_maintenance SET state='revoked',
        control_version=control_version+1,finished_at=UTC_TIMESTAMP(6),last_reason='policy_changed'
        WHERE policy_revision IS NOT NULL AND state IN ('queued','paused_cleanup')");
    $q->close();
    // The same policy revision owns automatic child cleanup, never manual
    // history requests. Preserve committed counts and release its queue.
    $q=achbotProviderStatement($db,"UPDATE broadcast_history_cleanup c JOIN storage_maintenance m ON m.id=c.storage_request_id
        SET c.state='revoked',c.finished_at=UTC_TIMESTAMP(6)
        WHERE c.state='queued' AND m.policy_revision IS NOT NULL AND m.state='revoked'");
    $q->close();
    if ($db->warning_count!==0) throw new RuntimeException('storage_history_policy_revoke');

    return ['status'=>'saved','policy'=>$next];
}
function achbotStoragePolicySave(mysqli $db,int $actor,int $primary,?string $expected,array $days,array $automatic,int $interval,?array $history=null): array {
    $v=['days'=>$days,'automatic'=>$automatic,'interval_seconds'=>$interval];
    if ($history!==null) $v['history']=$history;
    return achbotStorageLease($db,static fn()=>achbotStorageAtomic($db,
        static fn()=>achbotStoragePolicySaveLocked($db,$actor,$primary,$expected,$v)),['status'=>'busy']);
}

function achbotStorageCutoff(int $days,int $now): int {
    if ($days<0 || $days>intdiv(PHP_INT_MAX,86400) || $now<=0)
        throw new InvalidArgumentException('storage_retention_age');
    return max(0,$now-$days*86400);
}
