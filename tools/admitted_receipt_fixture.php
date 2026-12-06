<?php
declare(strict_types=1);

/** Test-only prepared-original drivers. These deliberately exercise the
 * real reservation/settlement primitives without a customer entrypoint.
 * Not in the runtime inventory. All callers own disposable test databases. */
function fixtureManualReceiptIssue(mysqli $db,int $payId,int $owner,string $method,
    ?int $operation,?string $network=null): array {
    if (!$db->begin_transaction()) throw new RuntimeException('fixture_manual_begin');
    try {
        $pay=achbotCheckoutPayLocked($db,$payId,$owner);
        $a=achbotProviderRow($db,'SELECT * FROM payment_attempts WHERE pay_row_id=? FOR UPDATE','i',[$payId]);
        $states=array_replace(achbotPayUxCurrentStatesLocked($db)??[],(array)($GLOBALS['botState']??[]));
        $result=achbotManualReceiptReserveLocked($db,$pay,$a,$method,$operation,$network,
            (array)($GLOBALS['paymentKeys']??[]),$states);
        if (!$db->commit()) throw new RuntimeException('fixture_manual_commit');
        return $result;
    } catch (Throwable $error) {$db->rollback();throw $error;}
}
function fixtureHostedReceiptIssue(mysqli $db,int $payId,int $owner,string $method,
    ?int $operation,array $quote,array $keys,string $botUrl,string $description,
    ?array $draftStates,?string $secret): array {
    if ($draftStates!==null) {
        $pay=achbotProviderRow($db,'SELECT hash_id FROM pays WHERE id=?','i',[$payId]);
        return achbotHostedReceiptIssue($db,$payId,$owner,$method,$botUrl,$description,$secret,(string)$pay['hash_id']);
    }
    $def=achbotHostedReceiptDefinition($method);
    if (!$def) throw new DomainException('hosted_method_unavailable');
    achbotHostedCallbackBase($botUrl);
    $lease=achbotOriginalDispatchLeaseBegin($db,$payId);
    if (!in_array($lease,['owned','borrowed'],true)) return ['status'=>'admission_busy'];
    try {
        if (!$db->begin_transaction()) throw new RuntimeException('fixture_hosted_begin');
        try {
            $r=achbotHostedReceiptReserveLocked($db,$payId,$owner,$method,$operation,$quote,
                (string)($keys[$def['credential_setting']]??''),$secret);
            if (!$db->commit()) throw new RuntimeException('fixture_hosted_commit');
        } catch (Throwable $error) {$db->rollback();throw $error;}
    } finally {achbotOriginalDispatchLeaseEnd($db,$payId,$lease);}
    return achbotHostedReceiptDispatchReserved($db,$payId,$owner,$r,$botUrl,$description);
}
