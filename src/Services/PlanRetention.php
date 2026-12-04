<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../Panel/ProviderStorage.php';
require_once __DIR__.'/../Finance/PaymentEvidence.php';
require_once __DIR__.'/../Panel/PasarGuard.php';
require_once __DIR__.'/../Subscription/PhysicalService.php';

/** Only cancelled, never-dispatched original v1 preparations qualify.
 * Committed/dispatched and corrective journals retain their original
 * audit and recovery evidence. The plan row remains the original ID. */
function achbotPlanRetentionNext(mysqli $db,int $cutoff,int $ceiling,int $after): ?array {
    if ($cutoff<=0) return null;
    return achbotProviderRow($db,"SELECT id,lock_key FROM service_plan_changes
        WHERE id>? AND id<=? AND state='cancelled' AND provider='pasarguard'
        AND updated_at<=FROM_UNIXTIME(?)
        AND intent_json NOT LIKE '{\"version\":2,\"retention\":\"cancelled_preparation\",%'
        ORDER BY id LIMIT 1",'iii',[$after,$ceiling,$cutoff]);
}
function achbotPlanRetentionLeaseName(mysqli $db,array $target): ?string {
    $key=$target['lock_key'];
    return is_string($key) && preg_match('/^achbot-(?:edit|plan)-[a-f0-9]{40}$/D',$key)?
        achbotPhysicalSessionLockName($db,$key):null;
}
function achbotPlanRetentionFactLocked(mysqli $db,array $target,int $cutoff,bool $preview): array {
    $skip=['eligible'=>false,'payload_bytes'=>0,'reason'=>null];
    $blocked=$skip;$blocked['reason']='plan_preparation_evidence_unconfirmed';
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS n')['n']!==1)
        throw new LogicException('plan_retention_transaction');
    $name=achbotPlanRetentionLeaseName($db,$target);
    if ($name===null) return $blocked;
    if ((int)(achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS owned','s',[$name])['owned']??0)!==1)
        throw new LogicException('plan_retention_lease_missing');
    $r=achbotProviderRow($db,"SELECT * FROM service_plan_changes WHERE id=? AND state='cancelled'
        AND provider='pasarguard' AND updated_at<=FROM_UNIXTIME(?) FOR UPDATE",
        'ii',[(int)$target['id'],$cutoff]);
    if (!$r) return $skip;
    if ($r['lock_key']!==$target['lock_key']) return $blocked;
    try {$v=json_decode($r['intent_json'],true,64,JSON_THROW_ON_ERROR);}
    catch (JsonException $e) {return $blocked;}
    if (($v['version']??null)===2 && ($v['retention']??null)==='cancelled_preparation') return $skip;
    if (!is_array($v) || !achbotPhysicalTargetFormatRecognized($v) ||
        array_diff(array_keys($v),['version','provider','lock_key','source_order_id','selected_server_id',
            'new_plan_id','plan_sha256','physical_target_sha256','pg_identity_sha256','old_rows',
            'native_target','created_at','physical_target_format']) ||
        ($v['version']??null)!==1 || ($v['provider']??null)!==$r['provider'] ||
        ($v['lock_key']??null)!==$r['lock_key'] ||
        ($v['source_order_id']??null)!==(int)$r['source_order_id'] ||
        ($v['selected_server_id']??null)!==(int)$r['server_id'] ||
        ($v['new_plan_id']??null)!==(int)$r['plan_id'] ||
        !is_array($v['old_rows']??null) || !array_is_list($v['old_rows']) || !$v['old_rows'] ||
        !is_array($v['native_target']??null) || array_keys($v['native_target'])!==['groups'] ||
        !is_array($v['native_target']['groups']) || !$v['native_target']['groups'] ||
        !is_string($v['created_at']??null) || $v['created_at']==='' ||
        $r['created_at']>$r['updated_at']) return $blocked;
    try {
        if (achbotPgGroupsCanonical($v['native_target']['groups'])!==$v['native_target']['groups']) return $blocked;
    } catch (RuntimeException $e) {
        if ($e->getMessage()==='pg_groups_invalid') return $blocked;
        throw $e;
    }
    foreach (['plan_sha256','physical_target_sha256','pg_identity_sha256'] as $key)
        if (!is_string($v[$key]??null) || !preg_match('/^[a-f0-9]{64}$/D',$v[$key])) return $blocked;
    $seen=[];
    foreach ($v['old_rows'] as $old) {
        if (!is_array($old) || !is_int($old['id']??null) || $old['id']<=0 || isset($seen[$old['id']]) ||
            !is_int($old['server_id']??null) || $old['server_id']<=0 || !is_int($old['fileid']??null) ||
            array_diff(array_keys($old),['id','server_id','fileid']) ||
            ($old['id']===(int)$r['source_order_id'] && $old['server_id']!==(int)$r['server_id'])) return $blocked;
        $seen[$old['id']]=true;
    }
    if (!isset($seen[(int)$r['source_order_id']])) return $blocked;
    // A report or correction for a cancelled original contradicts its
    // never-dispatched classification. Preserve it rather than infer.
    if (achbotProviderRow($db,"SELECT id FROM payment_followup_intents WHERE operational_ref=? LIMIT 1 FOR UPDATE",
        's',['plan:'.$r['id']])) return $blocked;
    $q=achbotProviderStatement($db,"SELECT intent_json FROM service_plan_changes
        WHERE source_order_id=? AND lock_key=? AND provider='pasarguard_correction' FOR UPDATE",
        'is',[(int)$r['source_order_id'],$r['lock_key']]);
    try {
        foreach ($q->get_result() as $c) {
            try {$a=json_decode($c['intent_json'],true,64,JSON_THROW_ON_ERROR);}
            catch (JsonException $e) {return $blocked;}
            if (!is_int($a['corrects_journal_id']??null) || $a['corrects_journal_id']===(int)$r['id']) return $blocked;
        }
    } finally {$q->close();}
    // Keep useful requested target facts, identity and original digest.
    // The obsolete peer-row preparation is not an applied result.
    $summary=['version'=>2,'retention'=>'cancelled_preparation','original_sha256'=>hash('sha256',$r['intent_json']),
        'native_target'=>$v['native_target'],'created_at'=>$v['created_at']];
    $identity=[];
    foreach (['id','lock_key','source_order_id','plan_id','server_id','provider','state','created_at','updated_at'] as $field)
        $identity[]=(string)$r[$field];
    $summary['proof']=hash_hmac('sha256',json_encode([$identity,$summary],JSON_THROW_ON_ERROR),achbotPaymentEvidenceKey());
    $compact=json_encode($summary,JSON_THROW_ON_ERROR);
    $bytes=strlen($r['intent_json'])-strlen($compact);
    if ($bytes<=0) return $skip;
    if (!$preview) {
        $q=achbotProviderStatement($db,"UPDATE service_plan_changes SET intent_json=?,updated_at=updated_at
            WHERE id=? AND state='cancelled'",'si',[$compact,(int)$r['id']]);
        $n=$q->affected_rows;$q->close();
        if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('plan_retention_write');
    }
    return ['eligible'=>true,'payload_bytes'=>$bytes,'reason'=>null];
}
