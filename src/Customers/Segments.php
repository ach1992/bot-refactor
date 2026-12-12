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
/** Resolve each reachable source definition once within the caller's
 * observation. Dependencies are source revisions, not cached memberships.
 * Missing/archived references freeze UNKNOWN, including under NOT. */
function achbotSegmentResolveGraph(mysqli $db,array $definition,int $now,bool $locked=false,?int $rootId=null): array {
    $visiting=$rootId===null?[]:[$rootId=>true];$groups=[];$revisions=[];$pending=[];
    $walk=static function(array $node) use($db,$now,$locked,&$visiting,&$groups,&$revisions,&$pending,&$walk):void {
        $ids=achbotAudienceReferenceIds($node);sort($ids,SORT_NUMERIC);
        // Batch sibling source reads only in the consistent observation.
        // Admission retains its original depth-first row locking order.
        // Pending rows are consumed once, even across a forward sibling
        // reference; only the actual reachable graph is retained.
        foreach (array_chunk($ids,$locked?1:128) as $chunk) {
            if (!$locked) {
                $unread=[];
                foreach ($chunk as $id)
                    if (!isset($visiting[$id])&&!array_key_exists($id,$groups)&&!array_key_exists($id,$pending))
                        $unread[]=$id;
                if ($unread) {
                    foreach ($unread as $id) $pending[$id]=null;
                    [$where,$params]=achbotAudienceIn('id',$unread);
                    $q=achbotProviderStatement($db,'SELECT * FROM customer_segments WHERE '.$where.' AND archived_at IS NULL',
                        str_repeat('i',count($params)),$params);
                    try {foreach ($q->get_result() as $row) $pending[(int)$row['id']]=$row;}
                    finally {$q->close();}
                }
            }
            foreach ($chunk as $id) {
                if (isset($visiting[$id])) throw new DomainException('segment_reference_cycle');
                if (array_key_exists($id,$groups)) continue;
                if ($locked) $row=achbotProviderRow($db,'SELECT * FROM customer_segments WHERE id=? FOR UPDATE','i',[$id]);
                else {$row=$pending[$id];unset($pending[$id]);}
                if (!$row||$row['archived_at']!==null) {
                    $revisions[$id]=null;$groups[$id]=null;
                    continue;
                }
                $source=achbotSegmentSnapshot($row,$now);
                $revisions[$id]=$source['revision'];$visiting[$id]=true;
                $walk($source['definition']);
                unset($visiting[$id]);
                $groups[$id]=$source['definition'];
            }
        }
    };
    $walk($definition);
    ksort($groups,SORT_NUMERIC);ksort($revisions,SORT_NUMERIC);$deps=[];
    foreach ($revisions as $id=>$rev) $deps[]=['id'=>$id,'revision'=>$rev];
    return ['definition'=>$groups?['kind'=>'segment_frozen','root'=>$definition,'groups'=>$groups]:$definition,
        'dependencies'=>$deps];
}
function achbotSegmentResolvedSnapshot(mysqli $db,array $row,int $now,bool $locked): array {
    $s=achbotSegmentSnapshot($row,$now);
    if (!achbotAudienceHasReferences($s['definition'])) return $s;
    $graph=achbotSegmentResolveGraph($db,$s['definition'],$now,$locked,$row['archived_at']===null?$s['id']:null);
    $s['definition']=$graph['definition'];$s['dependencies']=$graph['dependencies'];
    $s['revision']=hash('sha256',json_encode([$s['revision'],$s['dependencies']],JSON_THROW_ON_ERROR));
    return $s;
}
/** A frozen graph already carries its editable root. Do not duplicate it
 * in persisted consumer snapshots or promotion attribution evidence. */
function achbotSegmentSourceDefinition(array $snapshot): array {
    $definition=$snapshot['definition'];
    return $definition['kind']==='segment_frozen'?$definition['root']:$definition;
}
function achbotSegmentRecord(mysqli $db,int $id,int $now,bool $locked,bool $admin): ?array {
    $read=static fn()=>achbotProviderRow($db,'SELECT * FROM customer_segments WHERE id=?'.
        ($admin?'':' AND archived_at IS NULL').($locked?' FOR UPDATE':''),'i',[$id]);
    $row=$read();
    if (!$row) return null;
    $s=achbotSegmentSnapshot($row,$now);
    if (achbotAudienceHasReferences($s['definition'])) {
        // Re-read the root in the same snapshot as its descendants.
        $s=achbotAudienceConsistent($db,$locked,static function() use($db,$now,$locked,$read,$admin):?array {
            $row=$read();
            if (!$row) return null;
            $snapshot=achbotSegmentResolvedSnapshot($db,$row,$now,$locked);
            if ($admin) $snapshot['archived']=$row['archived_at']!==null;
            return $snapshot;
        });
    } elseif ($admin) $s['archived']=$row['archived_at']!==null;
    if ($admin&&isset($s['definition'])&&$s['definition']['kind']==='segment_frozen') {
        $s['resolved_definition']=$s['definition'];
        $s['definition']=achbotSegmentSourceDefinition($s);
    }
    return $s;
}
function achbotSegmentRead(mysqli $db,int $id,int $now,bool $locked=false): ?array {
    return achbotSegmentRecord($db,$id,$now,$locked,false);
}
/** Administrative inspection returns the editable definition, even when
 * archived. Consumer snapshots carry the compact resolved graph and source evidence. */
function achbotSegmentAdminRecord(mysqli $db,int $id,int $now,bool $locked=false): ?array {
    return achbotSegmentRecord($db,$id,$now,$locked,true);
}
function achbotSegmentRestoreLocked(mysqli $db,int $actor,int $primary,int $id,string $expected,int $now): void {
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        !achbotAdminCanLocked($db,$actor,$primary,'operations')) throw new DomainException('segment_editor_unauthorized');
    $s=achbotSegmentAdminRecord($db,$id,$now,true);
    if (!$s || !$s['archived'] || !hash_equals($s['revision'],$expected)) throw new DomainException('segment_editor_stale');
    // Restoring must not re-introduce a cycle through a currently live group.
    achbotSegmentResolveGraph($db,$s['definition'],$now,true,$id);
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
    if ($archive && $id!==null) {
        $stored=achbotSegmentAdminRecord($db,$id,$now,true);
        if (!$stored) throw new DomainException('segment_editor_stale');
        $definition=$stored['definition'];
    }
    achbotAudienceValidate($definition,$now);
    if (!$archive && achbotAudienceHasReferences($definition))
        achbotSegmentResolveGraph($db,$definition,$now,true,$id);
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
    return achbotSegmentResolvedSnapshot($db,$row,$now,true);
}
