<?php
declare(strict_types=1);

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    http_response_code(404);
    exit;
}
require_once __DIR__.'/../Wallet/Ledger.php';
require_once __DIR__.'/PaymentEvidence.php';
require_once __DIR__.'/PaymentLifecycle.php';
require_once __DIR__.'/ReceiptMethods.php';
require_once __DIR__.'/../Panel/ProviderStorage.php';

/**
 * Wallet-first money identity deliberately excludes mutable service state
 * and a later external child transaction ID. Actual amount and destination/issued quote
 * remain pinned. The caller is an authenticated issuer/verifier, NEVER raw
 * browser/Telegram input. No provider HTTP or service execution under SQL.
 */
function achbotCreditInvoiceFingerprint(array $pay,array $attempt): string {
    $payId=(int)($pay['id']??0);
    $provider=(string)($attempt['provider']??'');
    if ($payId<=0 || (int)($attempt['id']??0)<=0 ||
        (int)($attempt['pay_row_id']??0)!==$payId ||
        (int)($pay['user_id']??0)<=0 || (int)($pay['price']??0)<=0 ||
        (string)($pay['hash_id']??'')==='')
        throw new RuntimeException('payment_credit_invoice_identity');
    $method=achbotCreditMethodDefinition($provider);
    if ($method===null) throw new RuntimeException('payment_credit_method_unsupported');
    ($method['invoice'])($pay,$attempt);
    // Existing quote fingerprint includes immutable manual intent (except
    // submitted receipt_file_id), merchant reference and exact quote.
    // A later authenticated child does not change the issued invoice.
    unset($attempt['payment_id']);
    $facts=[
        $payId,(int)$pay['user_id'],(string)$pay['hash_id'],(int)$pay['price'],
        achbotPaymentEvidenceQuoteFingerprint($pay,$attempt),
        // Preserve the original fingerprint's two method-specific slots.
        // Both readers now share the one physical profile column.
        hash('sha256',isset($method['hosted'])?'':(string)($attempt['evidence_profile']??'')),
        hash('sha256',isset($method['hosted'])?(string)($attempt['evidence_profile']??''):''),
        (string)($attempt['minimum_settlement_amount']??'0'),
        (int)($attempt['service_operation_id']??0),
    ];
    if ($pay['type']==='INCREASE_WALLET') {
        require_once __DIR__.'/WalletPromotions.php';
        $bonus=achbotWalletTopupDraftFact($pay);
        if (achbotWalletTopupDraftOffers($pay)!==null) throw new RuntimeException('wallet_promotion_unselected_quote');
        if ($bonus!==null) {
            achbotWalletTopupVerifyMethod($bonus,$attempt);
            $facts[]=$bonus;
        }
    } else {
        require_once __DIR__.'/ServicePaymentOffers.php';
        if (achbotServicePaymentDraftOffers($pay)!==null)
            throw new RuntimeException('service_payment_unselected_quote');
        $choice=achbotServicePaymentOriginalChoice($pay);
        if ($choice!==null) {
            if (achbotOriginalReceiptMethodFacts($attempt)!==$choice)
                throw new RuntimeException('service_payment_original_method_conflict');
            $facts[]=$choice;
        }
    }
    return hash('sha256',json_encode($facts,JSON_THROW_ON_ERROR));
}

/** Owner -> pays -> attempt, in the caller's existing SQL transaction. */
function achbotCreditInvoiceLocked(mysqli $db,int $payId,int $userId): array {
    achbotWalletLockOwnerLocked($db,$userId);
    $q=$db->prepare('SELECT * FROM pays WHERE id=? FOR UPDATE');
    if (!$q) throw new RuntimeException('payment_credit_invoice_prepare');
    $q->bind_param('i',$payId);
    if (!$q->execute() || !($rows=$q->get_result()))
        throw new RuntimeException('payment_credit_invoice_read');
    $pay=$rows->fetch_assoc();$q->close();
    if (!$pay || (int)$pay['user_id']!==$userId)
        throw new RuntimeException('payment_credit_owner_mismatch');
    $q=$db->prepare('SELECT * FROM payment_attempts WHERE pay_row_id=? FOR UPDATE');
    if (!$q) throw new RuntimeException('payment_credit_attempt_prepare');
    $q->bind_param('i',$payId);
    if (!$q->execute() || !($rows=$q->get_result()))
        throw new RuntimeException('payment_credit_attempt_read');
    $attempt=$rows->fetch_assoc();$q->close();
    if (!$attempt || !array_key_exists('wallet_invoice_sha256',$attempt))
        throw new RuntimeException('payment_credit_attempt_or_schema_missing');
    return [$pay,$attempt];
}

/**
 * NEW issuer-only: the original INSERT must set wallet_invoice_sha256=''
 * (NULL is historical). Pin the bound reference before publishing it. Not a repair
 * command; migration must separately classify historical claims.
 */
function achbotCreditPinIssuedLocked(mysqli $db,int $payId,int $userId): void {
    [$pay,$attempt]=achbotCreditInvoiceLocked($db,$payId,$userId);
    if ($pay['state']!=='pending' || $attempt['stage']!=='pending' ||
        $attempt['wallet_invoice_sha256']!=='' ||
        $attempt['wallet_credit_entry_id']!==null ||
        ($pay['approved_by']??null)!==null)
        throw new RuntimeException('payment_credit_issue_not_new');
    require_once __DIR__.'/PaymentLifecycle.php';
    $attempt=achbotPayUxSealInvoiceLocked($db,$attempt,achbotPayUxCurrentStatesLocked($db)??[]);
    $fingerprint=achbotCreditInvoiceFingerprint($pay,$attempt);
    $id=(int)$attempt['id'];
    $q=$db->prepare("UPDATE payment_attempts SET wallet_invoice_sha256=?,issued_at_us=TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',UTC_TIMESTAMP(6))
        WHERE id=? AND wallet_invoice_sha256=''");
    if (!$q) throw new RuntimeException('payment_credit_pin_prepare');
    $q->bind_param('si',$fingerprint,$id);
    if (!$q->execute() || $q->affected_rows!==1)
        throw new RuntimeException('payment_credit_pin_write');
    $q->close();
}

/**
 * One common once-only credit. The domain entrypoint receives proof from
 * the existing authenticated verifier or current authorized staff callback.
 * No user-supplied proof is accepted by a web/Telegram endpoint.
 *
 * The caller owns the transaction: credit, receipt link, any admitted
 * service debit/capacity and durable continuations commit together.
 * On any exception roll back; on lost COMMIT ACK reread the original link.
 * Replays return original journal data, never another credit.
 */
function achbotPaymentCreditLocked(mysqli $db,int $payId,int $userId,
    string $basis,array $proof=[],int $actor=0,int $primary=0): array {
    [$pay,$attempt]=achbotCreditInvoiceLocked($db,$payId,$userId);
    $pin=$attempt['wallet_invoice_sha256'];
    if (!achbotCurrentReceiptPin($attempt) || !hash_equals($pin,achbotCreditInvoiceFingerprint($pay,$attempt)))
        throw new RuntimeException('payment_credit_unadmitted_or_changed_invoice');
    $amount=(int)$pay['price'];
    $method=achbotCreditMethodDefinition((string)$attempt['provider']);
    if ($method===null) throw new RuntimeException('payment_credit_method_unsupported');
    $aid=(int)$attempt['id'];
    $existing=null;
    if ($attempt['wallet_credit_entry_id']!==null) {
        // Do NOT recreate a missing journal or repair mismatched linkage.
        // Existing link is final even if a later callback has weaker evidence.
        $owner=achbotWalletLockOwnerLocked($db,$userId);
        $entry=achbotWalletFindEntryLocked($db,$owner['id'],$userId,'payment_credit',(string)$payId,0,$amount);
        if ($entry===null || $entry['id']!==(int)$attempt['wallet_credit_entry_id'] ||
            $attempt['wallet_credit_basis']===null)
            throw new RuntimeException('payment_credit_finality_conflict');
        $existing=$entry;
        if (!$method['additional_evidence'] || $proof===[])
            return $existing;
        // A verified additional child is retained as evidence, not a second
        // credit. A conflicting later response never reverses this journal.
    }
    if (isset($method['hosted']) && !empty($attempt['evidence_profile']) &&
        !hash_equals(hash('sha256',$attempt['evidence_profile']),(string)($proof['merchant_profile_sha256']??'')))
        throw new RuntimeException('payment_credit_merchant_proof_mismatch');
    $verify=$method['proofs'][$basis]??null;
    if ($verify===null) throw new InvalidArgumentException('payment_credit_basis_invalid');
    $tid=$verify($db,$pay,$attempt,$proof,$actor,$primary);
    if ($tid!==null) {
        if (!is_int($tid) || $tid<=0)
            throw new RuntimeException('payment_credit_proof_result_invalid');
        // Enforce the common receipt/evidence binding even for a future
        // adapter. Provider-specific proof semantics remain in its verifier.
        $q=$db->prepare('SELECT attempt_id,provider FROM payment_transactions WHERE id=? FOR UPDATE');
        if (!$q) throw new RuntimeException('payment_credit_proof_binding_prepare');
        $q->bind_param('i',$tid);
        if (!$q->execute() || !($rows=$q->get_result()))
            throw new RuntimeException('payment_credit_proof_binding_read');
        $evidence=$rows->fetch_assoc();$q->close();
        if (!$evidence || (int)$evidence['attempt_id']!==$aid ||
            $evidence['provider']!==$attempt['provider'])
            throw new RuntimeException('payment_credit_proof_binding_conflict');
    }
    if ($existing!==null) return $existing;
    $entry=achbotWalletApplyLocked($db,$userId,'payment_credit',(string)$payId,0,$amount,$actor);
    if ($entry['replayed']) throw new RuntimeException('payment_credit_orphan_entry');
    $id=$entry['id'];
    $q=$db->prepare("UPDATE payment_attempts SET wallet_credit_entry_id=?,
        wallet_credit_basis=?,wallet_credit_transaction_id=?,local_verified_at_us=TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',UTC_TIMESTAMP(6))
        WHERE id=? AND wallet_credit_entry_id IS NULL AND wallet_invoice_sha256=?");
    if (!$q) throw new RuntimeException('payment_credit_link_prepare');
    $q->bind_param('isiis',$id,$basis,$tid,$aid,$pin);
    if (!$q->execute() || $q->affected_rows!==1)
        throw new RuntimeException('payment_credit_link_write');
    $q->close();
    return $entry;
}

/** Read the original committed credit, not the current Wallet balance or
 * a later provider callback. Same owner -> invoice -> journal lock order. */
function achbotReceiptCreditEvidenceLocked(mysqli $db,int $payId,int $userId): array {
    [$pay,$attempt]=achbotCreditInvoiceLocked($db,$payId,$userId);
    $owner=achbotWalletLockOwnerLocked($db,$userId);
    $entry=achbotWalletFindEntryLocked($db,$owner['id'],$userId,
        'payment_credit',(string)$payId,0,(int)$pay['price']);
    $tid=$attempt['wallet_credit_transaction_id'];
    $transaction=$tid===null?null:achbotProviderRow($db,
        'SELECT id,attempt_id,provider FROM payment_transactions WHERE id=? FOR UPDATE','i',[(int)$tid]);
    return achbotReceiptCreditEvidenceFact($pay,$attempt,$owner['id'],$entry,$transaction);
}

/** One proof contract for report/replay and read-only commercial history.
 * The source reader establishes the current owner and original journal
 * source identity; no network call or monetary write belongs here. */
function achbotReceiptCreditEvidenceFact(array $pay,array $attempt,int $ownerRow,?array $entry,?array $transaction): array {
    $pin=$attempt['wallet_invoice_sha256']??null;
    $method=achbotCreditMethodDefinition((string)($attempt['provider']??''));
    $basis=(string)($attempt['wallet_credit_basis']??'');
    if ($ownerRow<=0 || $pay['state']!=='paid' || $attempt['stage']!=='done' ||
        !$method || !isset($method['proofs'][$basis]) || !achbotCurrentReceiptPin($attempt) ||
        !hash_equals($pin,achbotCreditInvoiceFingerprint($pay,$attempt)) ||
        !$entry || $entry['id']!==(int)$attempt['wallet_credit_entry_id'] ||
        !in_array($attempt['wallet_funding_result']??null,
            ['funded','wallet_only','already_funded','request_invalidated','capacity_unavailable','insufficient_funds'],true) ||
        $entry['after']-$entry['before']!==(int)$pay['price'] ||
        ($basis==='manual')!==($entry['actor']>0))
        throw new RuntimeException('payment_credit_report_evidence_conflict');
    $tid=$attempt['wallet_credit_transaction_id'];
    if ($tid!==null && (!$transaction || (int)$transaction['id']!==(int)$tid ||
        (int)$transaction['attempt_id']!==(int)$attempt['id'] || $transaction['provider']!==$attempt['provider']))
        throw new RuntimeException('payment_credit_report_transaction_conflict');
    $fingerprint=hash('sha256',json_encode([
        'invoice'=>$pin,'entry'=>$entry['id'],'owner_row'=>$ownerRow,
        'before'=>$entry['before'],'after'=>$entry['after'],'actor'=>$entry['actor'],
        'basis'=>$basis,'funding'=>$attempt['wallet_funding_result'],
        'transaction'=>$tid===null?null:(int)$tid,
    ],JSON_THROW_ON_ERROR));
    return ['pay'=>$pay,'attempt'=>$attempt,'entry'=>$entry,'fingerprint'=>$fingerprint];
}

/** Project only the original fields that the proof owner consumes into the
 * common activity stream. CAST DECIMAL and JSON-backed text to CHAR to
 * preserve original scale and bytes in the immutable fingerprint.
 * All fields/aliases are source-owned. */
function achbotCreditHistoryJson(string $alias,array $fields,array $asText=[]): string {
    $parts=[];
    foreach ($fields as $field) {
        $column=$alias.'.'.$field;
        $parts[]="'".$field."'";
        $parts[]=in_array($field,$asText,true)?'CAST('.$column.' AS CHAR)':$column;
    }
    return 'JSON_OBJECT('.implode(',',$parts).')';
}

function achbotReceiptActivityProjection(bool $includeCheckout=false): string {
    $fields=['id','user_id','hash_id','price','type','state','payid','checkout_draft_context','checkout_operation_id'];
    $text=['checkout_draft_context'];
    if ($includeCheckout) {
        array_push($fields,'server_id','plan_id','order_id','day','volume','description','agent_bought','agent_count',
            'provider_snapshot','addon_scope_snapshot');
        array_push($text,'provider_snapshot','addon_scope_snapshot');
    }
    $pay=achbotCreditHistoryJson('p',$fields,$text);
    $attempt=achbotCreditHistoryJson('a',['id','pay_row_id','provider','provider_reference','quote_amount',
        'quote_currency','settlement_currency','minimum_settlement_amount','checkout_url','stage',
        'evidence_profile','invoice_expires_at','receipt_grace_seconds','wallet_invoice_sha256',
        'wallet_credit_entry_id','wallet_credit_basis','wallet_credit_transaction_id',
        'service_operation_id','wallet_funding_result'],['quote_amount','minimum_settlement_amount','checkout_url','evidence_profile']);
    $entry=achbotCreditHistoryJson('w',['id','user_row_id','userid','delta_toman','balance_before','balance_after','actor_userid']);
    $transaction=achbotCreditHistoryJson('t',['id','attempt_id','provider']);
    return "JSON_OBJECT('pay',$pay,'attempt',$attempt,'entry',$entry,'owner',u.id,'transaction',$transaction)";
}
function achbotReceiptActivityJoins(): string {
    return " LEFT JOIN payment_attempts a ON a.pay_row_id=p.id
          LEFT JOIN wallet_entries w ON w.id=a.wallet_credit_entry_id AND w.source_kind='payment_credit'
            AND w.source_ref=CAST(p.id AS CHAR) AND w.leg=0
          LEFT JOIN payment_transactions t ON t.id=a.wallet_credit_transaction_id";
}
function achbotVerifiedReceiptActivitySource(bool $locked,bool $topupOnly): array {
    $from='pays p'.($locked?' FORCE INDEX (idx_pays_user_v1)':'').
        " LEFT JOIN users u ON u.userid=p.user_id".achbotReceiptActivityJoins();
    return ['from'=>$from,'owner'=>'p.user_id',
        'predicate'=>($topupOnly?"p.type='INCREASE_WALLET' AND ":"")."(p.state IN ('paid','approved','auto_cart_approved','paid_with_wallet')
            OR a.wallet_credit_entry_id IS NOT NULL)".($topupOnly?"":" AND (a.wallet_credit_entry_id IS NOT NULL OR p.state<>'paid_with_wallet')"),
        'date'=>"TIMESTAMPDIFF(SECOND,'1970-01-01 00:00:00',w.created_at)",
        'event_us'=>"TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',w.created_at)",'event_id'=>'p.id',
        'amount'=>'w.delta_toman','quantity'=>'NULL',
        'server'=>'NULL','plan'=>'NULL',
        'evidence'=>achbotReceiptActivityProjection()];
}

/** A paid-looking historical invoice without original committed credit
 * proof is UNKNOWN, not a positive credit and not a known absence. */
function achbotReceiptActivityEvidence(array $proof,bool $topupOnly=false): ?array {
    try {
        $pay=$proof['pay']??null;$attempt=$proof['attempt']??null;$owner=(int)($proof['owner']??0);
        if (!is_array($pay)||!is_array($attempt)||!is_array($proof['entry']??null)||$owner<=0) return null;
        if ($topupOnly && ($pay['type']!=='INCREASE_WALLET' || $pay['checkout_operation_id']!==null ||
            $attempt['service_operation_id']!==null || $attempt['wallet_funding_result']!=='wallet_only')) return null;
        $entry=achbotWalletEntryProjection($proof['entry'],$owner,(int)$pay['user_id'],(int)$pay['price']);
        return achbotReceiptCreditEvidenceFact($pay,$attempt,$owner,$entry,$proof['transaction']);
    } catch (RuntimeException|InvalidArgumentException|JsonException $e) {
        return null;
    }
}
function achbotVerifiedReceiptActivityFact(string $raw,bool $topupOnly): ?array {
    try {
        $proof=json_decode($raw,true,64,JSON_THROW_ON_ERROR);
        $e=is_array($proof)?achbotReceiptActivityEvidence($proof,$topupOnly):null;
        if ($e===null) return null;
        require_once __DIR__.'/PaymentMethodFacts.php';
        // A historical network may not be representable even though the
        // method and credit are valid. Preserve the proven amount/method.
        $method=achbotOriginalReceiptMethodFacts($e['attempt']);
        return ['amount'=>(int)$e['pay']['price'],'pay_id'=>(int)$e['pay']['id'],'credit_id'=>$e['entry']['id']]+$method;
    } catch (RuntimeException|InvalidArgumentException|JsonException $e) {
        return null;
    }
}
/** Both locked settlement reporting and the set-based success reader
 * require the original receipt that actually funded this service. */
function achbotServiceFundingReceiptMatches(array $op,array $e): bool {
    return (int)$op['price_toman']>0 && (int)$e['attempt']['service_operation_id']===(int)$op['id'] &&
        $e['attempt']['wallet_funding_result']==='funded' &&
        (int)$e['pay']['user_id']===(int)$op['userid'] &&
        (int)$e['pay']['price']===(int)$op['price_toman'];
}

/** The original receipt that actually admitted the operation, not a late
 * receipt for a service already paid by Wallet or an unrelated top-up. */
function achbotServiceFundingReceiptLocked(mysqli $db,array $op): ?array {
    $id=(int)$op['id'];$user=(int)$op['userid'];
    $s=achbotProviderStatement($db,"SELECT pay_row_id FROM payment_attempts
        WHERE service_operation_id=? AND wallet_funding_result='funded'
        ORDER BY id LIMIT 2 FOR UPDATE",'i',[$id]);
    $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
    if (!$rows) return null;
    if (count($rows)!==1 || (int)$op['price_toman']<=0)
        throw new RuntimeException('service_funding_receipt_conflict');
    $e=achbotReceiptCreditEvidenceLocked($db,(int)$rows[0]['pay_row_id'],$user);
    if (!achbotServiceFundingReceiptMatches($op,$e))
        throw new RuntimeException('service_funding_receipt_evidence_conflict');
    return $e;
}
