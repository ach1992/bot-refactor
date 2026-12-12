<?php
declare(strict_types=1);

if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/Audience.php';
require_once __DIR__.'/../Admin/Access.php';

/** Each consumer pins the actual definition and revision it evaluated, not
 * just the current group ID. The content digest also observes direct SQL
 * edits to real business fields without a second maintenance command. */
function achbotSegmentSnapshot(array $row,int $now): array {
    $definition=json_decode((string)$row['definition'],true,512,JSON_THROW_ON_ERROR);
    if (!is_array($definition)) throw new DomainException('segment_definition_invalid');
    achbotAudienceValidate($definition,$now);
    $id=achbotAudienceInt((int)$row['id'],1);
    $title=(string)$row['title'];
    $revision=hash('sha256',json_encode([$id,$row['revision'],$title,$definition,$row['archived_at']],
        JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES));
    return ['id'=>$id,'title'=>$title,'revision'=>$revision,'definition'=>$definition];
}
function achbotSegmentRead(mysqli $db,int $id,int $now,bool $locked=false): ?array {
    $row=achbotProviderRow($db,'SELECT * FROM customer_segments WHERE id=? AND archived_at IS NULL'.
        ($locked?' FOR UPDATE':''),'i',[$id]);
    return $row===null?null:achbotSegmentSnapshot($row,$now);
}

/** Administrative inspection can read an archived definition, but ordinary
 * consumers always use achbotSegmentRead and never implicitly restore it. */
function achbotSegmentAdminRecord(mysqli $db,int $id,int $now,bool $locked=false): ?array {
    $row=achbotProviderRow($db,'SELECT * FROM customer_segments WHERE id=?'.($locked?' FOR UPDATE':''),'i',[$id]);
    return $row===null?null:achbotSegmentSnapshot($row,$now)+['archived'=>$row['archived_at']!==null];
}
function achbotSegmentRestoreLocked(mysqli $db,int $actor,int $primary,int $id,string $expected,int $now): void {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        !achbotAdminCanLocked($db,$actor,$primary,'operations')) throw new DomainException('segment_editor_unauthorized');
    $s=achbotSegmentAdminRecord($db,$id,$now,true);
    if (!$s || !$s['archived'] || !hash_equals($s['revision'],$expected)) throw new DomainException('segment_editor_stale');
    $q=achbotProviderStatement($db,'UPDATE customer_segments SET archived_at=NULL,revision=? WHERE id=? AND archived_at IS NOT NULL',
        'si',[bin2hex(random_bytes(16)),$id]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('segment_write_unconfirmed');
}

/** Storage owner for Telegram editor and direct reuse in commerce.
 * Call inside the existing actor/editor transaction. CAS is mandatory for
 * edits; an archive is an explicit revision, not a delete of evidence. */
function achbotSegmentWriteLocked(mysqli $db,int $actor,int $primary,?int $id,?string $expected,
    string $title,array $definition,int $now,bool $archive=false): array {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        !achbotAdminCanLocked($db,$actor,$primary,'operations'))
        throw new DomainException('segment_editor_unauthorized');
    $title=trim($title);
    // MariaDB's title field is 255 characters. No group count or number of
    // conditions limit; the compiler checks actual supported predicates.
    if ($title==='' || !mb_check_encoding($title,'UTF-8') || mb_strlen($title,'UTF-8')>255)
        throw new InvalidArgumentException('segment_title_invalid');
    achbotAudienceValidate($definition,$now);
    $json=json_encode($definition,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
    $revision=bin2hex(random_bytes(16));
    if ($id===null) {
        if ($archive || $expected!==null) throw new DomainException('segment_editor_stale');
        $q=achbotProviderStatement($db,'INSERT INTO customer_segments(title,definition,revision) VALUES (?,?,?)',
            'sss',[$title,$json,$revision]);
        $id=(int)$db->insert_id;
    } else {
        $current=achbotSegmentRead($db,$id,$now,true);
        if ($current===null || $expected===null || !hash_equals($current['revision'],$expected))
            throw new DomainException('segment_editor_stale');
        $q=achbotProviderStatement($db,'UPDATE customer_segments SET title=?,definition=?,revision=?,archived_at='.
            ($archive?'UTC_TIMESTAMP(6)':'NULL').' WHERE id=? AND archived_at IS NULL','sssi',[$title,$json,$revision,$id]);
    }
    $n=$q->affected_rows;$q->close();
    if ($n!==1 || $id<=0 || $db->warning_count!==0) throw new RuntimeException('segment_write_unconfirmed');
    $row=achbotProviderRow($db,'SELECT * FROM customer_segments WHERE id=? FOR UPDATE','i',[$id]);
    if (!$row) throw new RuntimeException('segment_write_missing');
    return achbotSegmentSnapshot($row,$now);
}
