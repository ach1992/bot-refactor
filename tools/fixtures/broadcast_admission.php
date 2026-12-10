<?php
declare(strict_types=1);

// Disposable test setup for the internal transient-row admission contract.
// All real authoring and review use the working editor; never install this file.
require_once __DIR__.'/../../src/Broadcast/WorkingDraft.php';

function fixtureBroadcastPrepare(mysqli $db,int $actor,int $primary,int $id,?string $purpose=null): ?array {
    $job=achbotBroadcastReadDraft($db,$id);
    if (!$job) return null;
    $d=achbotBroadcastWorkingDraft();
    $snapshot=achbotBroadcastDraftSnapshot($job);
    $d['title']=$job['title']?:'Synthetic fixture';
    $d['group']=$snapshot===null?($job['target_group']??'all'):achbotBroadcastSnapshotGroup($snapshot);
    $d['purpose']=$purpose??$job['delivery_purpose']??'marketing';
    $d['content']=array_intersect_key($job,$d['content']);
    $d['buttons']=achbotBroadcastButtonDefinition($job['button_definition']);
    $d['schedule']=achbotAutomationDraftConfig($job);
    if ($d['purpose']==='marketing') {
        $d['tracking']=$job['tracking_seconds'];
        $d['attribution']=$job['attribution_seconds'];
    }
    try {
        $facts=achbotBroadcastWorkingPreview($db,$actor,$primary,achbotPromotionWorkingState($d),time());
    } catch (DomainException|InvalidArgumentException $e) {return null;}
    $projection=$facts['job'];
    // Seed the reviewed snapshot on an existing synthetic row so tests can
    // deliberately vary content/revision/permission before calling the lock owner.
    $revision=$job['draft_revision'];
    foreach (['audience_snapshot','delivery_purpose','tracking_seconds','attribution_seconds'] as $key)
        if ($job[$key]!==$projection[$key]) {$revision=null;break;}
    achbotBroadcastQuery($db,'UPDATE send_list SET audience_snapshot=?,delivery_purpose=?,tracking_seconds=?,attribution_seconds=?,draft_revision=? WHERE id=? AND state=0',
        [$projection['audience_snapshot'],$projection['delivery_purpose'],$projection['tracking_seconds'],$projection['attribution_seconds'],$revision??bin2hex(random_bytes(16)),$id]);
    $row=achbotBroadcastReadDraft($db,$id);
    return ['count'=>$facts['count'],'snapshot'=>$facts['snapshot'],'purpose'=>$d['purpose'],
        'token'=>achbotBroadcastConfirmToken($row,$facts['snapshot'],$actor),'job'=>$row,
        'windows'=>achbotAdDispatchWindows($row)];
}

function fixtureBroadcastAdmit(mysqli $db,int $actor,int $primary,int $id,?string $token): string {
    $db->begin_transaction();
    try {
        $result=achbotBroadcastConfirmDraftLocked($db,$actor,$primary,$id,$token,time());
        if ($result==='confirmed') $db->commit();else $db->rollback();
        return $result;
    } catch (Throwable $e) {$db->rollback();return 'denied';}
}

function fixtureAutomationApproval(mysqli $db,int $actor,int $primary,int $id,array $config,int $now): array {
    $db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ');
    $db->begin_transaction(MYSQLI_TRANS_START_READ_ONLY|MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT);
    try {
        $facts=achbotAutomationFacts($db,$actor,$primary,$id,$config,$now,false);
        $db->commit();return $facts;
    } catch (Throwable $e) {$db->rollback();throw $e;}
}
