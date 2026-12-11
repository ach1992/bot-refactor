<?php
declare(strict_types=1);
/** Offline conversion of legacy receipt mirrors; the current ACK journal
 * remains the only writer of new staff message references. */
if (PHP_SAPI!=='cli') {http_response_code(404);exit;}
require_once __DIR__.'/../src/Finance/ReceiptNotices.php';

function achbotReceiptMirrorCompact(string $saved): array {
    if (str_starts_with($saved,'achrm1:')) {
        $pairs=achbotReceiptMirrorPairs($saved);
        if (!$pairs || 'achrm1:'.json_encode($pairs,JSON_THROW_ON_ERROR)!==$saved)
            throw new RuntimeException('receipt_mirror_compact_invalid');
        return ['value'=>$saved,'disposition'=>'already_current'];
    }
    if ($saved==='' || $saved==='[]') return ['value'=>$saved,'disposition'=>'empty'];
    // Only the exact old writer shape is eligible. Unknown fields, malformed
    // documents, historical numeric coercions and opaque originals stay intact.
    try {$old=json_decode($saved,false,512,JSON_THROW_ON_ERROR|JSON_BIGINT_AS_STRING);}
    catch (JsonException $e) {return ['value'=>$saved,'disposition'=>'preserved_unknown'];}
    if (!is_array($old) || !$old) return ['value'=>$saved,'disposition'=>'preserved_unknown'];
    // Reject duplicate object keys and unusual lexical encodings rather
    // than silently discarding an unclassified original. Whitespace outside
    // strings is immaterial to the historical JSON writer.
    $normalized=preg_replace('/"(?:[^"\\\\]|\\\\.)*"(*SKIP)(*F)|\\s+/s','',$saved);
    if ($normalized!==json_encode($old,JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES|JSON_UNESCAPED_UNICODE))
        return ['value'=>$saved,'disposition'=>'preserved_unknown'];
    $pairs=[];
    foreach ($old as $item) {
        if (!$item instanceof stdClass) return ['value'=>$saved,'disposition'=>'preserved_unknown'];
        $fields=get_object_vars($item);
        if (count($fields)!==2 || !array_key_exists('chat_id',$fields) || !array_key_exists('message_id',$fields))
            return ['value'=>$saved,'disposition'=>'preserved_unknown'];
        $pair=[];
        foreach (['chat_id','message_id'] as $field) {
            $value=$fields[$field];
            if ((!is_int($value) && !is_string($value)) || (int)$value<=0 ||
                (string)(int)$value!==(string)$value)
                return ['value'=>$saved,'disposition'=>'preserved_unknown'];
            $pair[]=(int)$value;
        }
        $pairs[]=$pair;
    }
    $compact='achrm1:'.json_encode($pairs,JSON_THROW_ON_ERROR);
    $legacy=array_map(static fn(array $p):array=>[(int)$p[0],(int)$p[1]],achbotReceiptMirrorPairs($saved));
    if ($pairs!==$legacy || achbotReceiptMirrorPairs($compact)!==$legacy)
        throw new RuntimeException('receipt_mirror_conversion_conflict');
    if (strlen($compact)>=strlen($saved)) return ['value'=>$saved,'disposition'=>'unchanged_smaller'];
    return ['value'=>$compact,'disposition'=>'converted'];
}

/** One conversion transaction, with a matching read-only preview hash.
 * Never claim a global unique message owner from legacy per-pay history. */
function achbotOrderReceiptMirrorMigrate(mysqli $db,?string $expected=null): array {
    $apply=$expected!==null;
    if ($apply && !preg_match('/^[a-f0-9]{64}$/D',$expected))
        throw new RuntimeException('receipt_mirror_preview_invalid');
    achbotPaymentEvidenceRequireAutocommit($db);
    $name=achbotProviderRow($db,'SELECT DATABASE() AS name')['name'];
    $digest=hash_init('sha256');hash_update($digest,"AChBot/receipt-mirrors/v1\n".$name."\n");
    $stats=['rows'=>0,'before_bytes'=>0,'after_bytes'=>0,'dispositions'=>[]];
    if (!$db->begin_transaction(MYSQLI_TRANS_START_WITH_CONSISTENT_SNAPSHOT|($apply?0:MYSQLI_TRANS_START_READ_ONLY)))
        throw new RuntimeException('receipt_mirror_begin');
    try {
        $after=0;
        do {
            $q=achbotProviderStatement($db,"SELECT id,chat_id,message_id,admins_messages,updated_at
                FROM pays WHERE id>? AND admins_messages IS NOT NULL
                ORDER BY id LIMIT 256".($apply?' FOR UPDATE':''),'i',[$after]);
            $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
            foreach ($rows as $row) {
                $after=(int)$row['id'];$old=$row['admins_messages'];
                $converted=achbotReceiptMirrorCompact($old);$new=$converted['value'];$kind=$converted['disposition'];
                $stats['rows']++;$stats['before_bytes']+=strlen($old);$stats['after_bytes']+=strlen($new);
                $stats['dispositions'][$kind]=($stats['dispositions'][$kind]??0)+1;
                $identity=$row;$identity['admins_messages']=hash('sha256',$old);
                hash_update($digest,json_encode([$identity,hash('sha256',$new),$kind],JSON_THROW_ON_ERROR)."\n");
                if ($apply && $old!==$new) {
                    $s=achbotProviderStatement($db,'UPDATE pays SET admins_messages=?,updated_at=updated_at
                        WHERE id=? AND BINARY admins_messages=BINARY ?','sis',[$new,$after,$old]);
                    $n=$s->affected_rows;$s->close();
                    if ($n!==1 || $db->warning_count!==0) throw new RuntimeException('receipt_mirror_write_conflict');
                    $row['admins_messages']=$new;
                    $readback=achbotProviderRow($db,'SELECT id,chat_id,message_id,admins_messages,updated_at FROM pays WHERE id=?','i',[$after]);
                    if ($readback!==$row) throw new RuntimeException('receipt_mirror_readback_conflict');
                }
            }
        } while (count($rows)===256);
        $plan=hash_final($digest);
        if ($apply && !hash_equals($expected,$plan)) throw new RuntimeException('receipt_mirror_preview_changed');
        if ($apply) {
            if (!$db->commit()) throw new RuntimeException('receipt_mirror_commit_unconfirmed');
        } else $db->rollback();
        return ['status'=>'PASS','mode'=>$apply?'apply':'preview','plan_sha256'=>$plan,'stats'=>$stats];
    } catch (Throwable $e) {
        try {$db->rollback();} catch (Throwable $ignored) {}
        throw $e;
    }
}
