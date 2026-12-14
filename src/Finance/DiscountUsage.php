<?php
declare(strict_types=1);

if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/PromotionBenefits.php';
require_once __DIR__.'/../Panel/ProviderStorage.php';

/** Validate the transactional storage needed by the discount owner. Do not
 * require it for replay of original pre-upgrade operations without coupons. */
function achbotDiscountStorageReady(mysqli $db): bool {
    try {
        $tables=[
            'discounts'=>['id,hash_id,type,amount,expire_date,expire_count,used_by,can_use,audience_type,audience_user_id,target_type,target_id,min_price,max_discount,is_active,archived_at,admin_state_token,rule_mode,title,rule_config,starts_at,ends_at,priority,enabled_at,ended_at',
                ['PRIMARY'=>[true,['id']],'idx_discount_code'=>[false,['hash_id']],'idx_discount_mode_active'=>[false,['rule_mode','is_active','archived_at','id']]]],
            'discount_redemptions'=>['discount_id,service_operation_id,userid,state,held_at,consumed_at,released_at,restored_at,terminal_reason,id,wallet_pay_id,gift_message_id,wallet_owner_row_id,wallet_facts,wallet_entry_id,award_key,award_state,award_active_key,service_reward_toman,recovery_order_at',
                ['PRIMARY'=>[true,['id']],
                 'uq_discount_service'=>[true,['discount_id','service_operation_id']],
                 'uq_discount_wallet_pay'=>[true,['wallet_pay_id']],
                 'uq_discount_gift_message'=>[true,['wallet_owner_row_id','gift_message_id']],
                 'uq_discount_wallet_entry'=>[true,['wallet_entry_id']],
                 'uq_discount_award_active'=>[true,['award_active_key']],
                 'idx_discount_operation'=>[false,['service_operation_id','discount_id']],
                 'idx_discount_quota'=>[false,['discount_id','state','userid']],
                 'idx_discount_user_quota'=>[false,['discount_id','userid','state']],
                 'idx_discount_recovery'=>[false,['state','recovery_order_at','id']]]],
            'discount_allowance_adjustments'=>['id,discount_id,userid,actor_userid,kind,source_ref,input_ref,amount,previous_remaining,created_at',
                ['PRIMARY'=>[true,['id']],'uq_discount_allowance_source'=>[true,['source_ref']],
                 'uq_discount_allowance_input'=>[true,['input_ref']],
                 'idx_discount_allowance_user'=>[false,['discount_id','userid','kind']]]]
        ];
        $engines=[];
        $r=$db->query("SELECT TABLE_NAME,ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()
            AND TABLE_NAME IN ('discounts','discount_redemptions','discount_allowance_adjustments','service_operations')");
        if (!$r) return false;
        foreach ($r as $row) $engines[$row['TABLE_NAME']]=strtoupper((string)$row['ENGINE']);
        $r->free();
        if (($engines['service_operations']??'')!=='INNODB') return false;
        foreach ($tables as $table=>[$columns,$keys]) {
            if (($engines[$table]??'')!=='INNODB') return false;
            $s=achbotProviderStatement($db,"SELECT $columns FROM $table LIMIT 0");$s->close();
            $s=achbotProviderStatement($db,"SHOW INDEX FROM $table");$indexes=[];
            foreach ($s->get_result() as $row) {
                if ($row['Sub_part']!==null) continue;
                $indexes[$row['Key_name']]['unique']=(int)$row['Non_unique']===0;
                $indexes[$row['Key_name']]['fields'][(int)$row['Seq_in_index']]=$row['Column_name'];
            }
            $s->close();
            foreach ($keys as $name=>[$unique,$fields]) {
                $idx=$indexes[$name]??null;
                if (!$idx || $idx['unique']!==$unique) return false;
                ksort($idx['fields']);
                if (array_values($idx['fields'])!==$fields) return false;
            }
        }
        // SHOW CREATE TABLE is available with the existing SELECT-only
        // preflight privilege. MariaDB can hide TABLE_CONSTRAINTS rows
        // from that same principal. Verify both named checks and exact
        // foreign-key endpoints, without emitting raw DDL.
        $constraints=[
            'discounts'=>['ck_discount_mode'=>'CHECK\s*\(','ck_discount_rule_config'=>'CHECK\s*\(','ck_discount_schedule'=>'CHECK\s*\('],
            'discount_redemptions'=>[
                'ck_discount_redemption_state'=>'CHECK\s*\(',
                'ck_discount_redemption_source'=>'CHECK\s*\(',
                'ck_discount_award'=>'CHECK\s*\(',
                'fk_discount_redemption_wallet_pay'=>'FOREIGN KEY\s*\(`wallet_pay_id`\) REFERENCES `pays`\s*\(`id`\)',
                'fk_discount_redemption_wallet_entry'=>'FOREIGN KEY\s*\(`wallet_entry_id`\) REFERENCES `wallet_entries`\s*\(`id`\)',
                'fk_discount_redemption_rule'=>'FOREIGN KEY\s*\(`discount_id`\) REFERENCES `discounts`\s*\(`id`\)',
                'fk_discount_redemption_service'=>'FOREIGN KEY\s*\(`service_operation_id`\) REFERENCES `service_operations`\s*\(`id`\)'],
            'discount_allowance_adjustments'=>[
                'ck_discount_allowance_kind'=>'CHECK\s*\(',
                'fk_discount_allowance_rule'=>'FOREIGN KEY\s*\(`discount_id`\) REFERENCES `discounts`\s*\(`id`\)']
        ];
        foreach ($constraints as $table=>$expected) {
            $ddl=achbotProviderRow($db,'SHOW CREATE TABLE '.$table)['Create Table']??'';
            foreach ($expected as $name=>$definition)
                if (preg_match('/^\s*CONSTRAINT `'.preg_quote($name,'/').'` '.$definition.'/mi',$ddl)!==1)
                    return false;
        }
        return true;
    } catch (Throwable $e) {return false;}
}
function achbotDiscountRequireStorage(mysqli $db): void {
    if (!achbotDiscountStorageReady($db)) throw new RuntimeException('discount_schema_invalid');
}

/** Persist the attempt independently of settlement so one recoverable but
 * repeatedly failing credit cannot monopolize a bounded Cron batch. The column starts at claim creation (or migration for old rows). This
 * is ordering metadata, never a delay, eligibility gate or terminal state.
 * The coordinator owns scheduling; the original owner/claim transaction
 * still owns every financial effect. */
function achbotDiscountRecoveryAttempt(mysqli $db,int $id): void {
    $q=achbotProviderStatement($db,"UPDATE discount_redemptions SET recovery_order_at=NOW(6)
        WHERE id=? AND state='held'",'i',[$id]);
    $q->close();
}

/** Strict integer domains; the operator's explicit unlimited sentinel is
 * handled by the caller, never by coercing invalid values. */
function achbotDiscountInteger(mixed $value,int $min,int $max): ?int {
    if (!is_int($value) && (!is_string($value) || !preg_match('/\\A(?:0|[1-9][0-9]*|-1)\\z/D',$value))) return null;
    $n=filter_var($value,FILTER_VALIDATE_INT);
    return $n!==false && $n>=$min && $n<=$max?$n:null;
}

function achbotDiscountTerms(array $rule): ?array {
    $type=$rule['type']??null;
    if (!in_array($type,['percent','amount'],true)) return null;
    // Zero-money coupon terms require a unit benefit; actual admission
    // validates the canonical rule configuration and benefit.
    $allowsZero=($rule['rule_mode']??'coupon')==='campaign';
    if (!$allowsZero && is_string($rule['rule_config']??null)) {
        $config=json_decode($rule['rule_config'],true);
        $allowsZero=is_array($config) && (isset($config['volume']) || isset($config['days']) || isset($config['benefit_pattern']));
    }
    $amount=achbotDiscountInteger($rule['amount']??null,$allowsZero?0:1,$type==='percent' && !in_array($rule['rule_mode']??'coupon',['topup','reward'],true)?100:2147483647);
    $min=achbotDiscountInteger($rule['min_price']??0,0,2147483647);
    $max=achbotDiscountInteger($rule['max_discount']??0,0,2147483647);
    $expires=achbotDiscountInteger($rule['expire_date']??null,0,2147483647);
    $remaining=achbotDiscountInteger($rule['expire_count']??null,-1,2147483647);
    $limit=achbotDiscountInteger($rule['can_use']??null,-1,2147483647);
    if (in_array(null,[$amount,$min,$max,$expires,$remaining,$limit],true)) return null;
    return ['type'=>$type,'amount'=>$amount,'min'=>$min,'max'=>$max,'expires'=>$expires,
        'audience'=>(string)($rule['audience_type']??'all'),'audience_user'=>(int)($rule['audience_user_id']??0),
        'target'=>(string)($rule['target_type']??'all'),'target_id'=>(int)($rule['target_id']??0),
        'code'=>(string)$rule['hash_id']];
}

/** The shared durable editor serializes the case-insensitive code namespace.
 * Caller holds the lease through transaction commit. */
function achbotDiscountCodeLease(mysqli $db,string $code): string {
    require_once __DIR__.'/../Database/Lock.php';
    if (!preg_match('/\A[A-Za-z0-9_]{1,100}\z/D',$code)) throw new InvalidArgumentException('discount_code_invalid');
    return achbotDatabaseLockName($db,'discount-code:'.strtolower($code));
}
/** Observe the shared case-insensitive namespace without taking a
 * lease or mutating allowance. Creation still holds its existing lease
 * and uses the locking form at the definitive write. */
function achbotDiscountCodeConflict(mysqli $db,string $code,bool $locked=false): bool {
    return achbotProviderRow($db,"SELECT id FROM discounts WHERE hash_id=? AND rule_mode IN ('coupon','gift')
        AND archived_at IS NULL LIMIT 1".($locked?' FOR UPDATE':''),'s',[$code])!==null;
}
function achbotDiscountInsertCouponLocked(mysqli $db,array $c): int {
    $lease=achbotDiscountCodeLease($db,$c['hash_id']);
    if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==1 ||
        (int)(achbotProviderRow($db,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS held','s',[$lease])['held']??0)!==1)
        throw new DomainException('discount_code_lease_required');
    if (achbotDiscountTerms($c)===null) throw new DomainException('discount_configuration_invalid');
    if (achbotDiscountCodeConflict($db,$c['hash_id'],true))
        throw new DomainException('discount_code_exists');
    $q=achbotProviderStatement($db,"INSERT INTO discounts
        (hash_id,type,amount,expire_date,expire_count,can_use,audience_type,audience_user_id,target_type,target_id,min_price,max_discount,
         title,rule_config,starts_at,ends_at,priority,admin_state_token)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",'ssiiiisisiiissiiis',[
        $c['hash_id'],$c['type'],$c['amount'],$c['expire_date'],$c['expire_count'],$c['can_use'],
        $c['audience_type'],$c['audience_user_id'],$c['target_type'],$c['target_id'],$c['min_price'],$c['max_discount'],
        $c['title']??null,$c['rule_config']??null,$c['starts_at']??0,$c['ends_at']??null,$c['priority']??0,bin2hex(random_bytes(8))]);
    $id=(int)$db->insert_id;$n=$q->affected_rows;$q->close();
    if ($id<=0 || $n!==1 || $db->warning_count!==0) throw new RuntimeException('discount_insert');
    return $id;
}

/** Legacy entries are accounting allowance evidence only, never attributed
 * to operations. New entries use the indexed operation-bound journal. */
function achbotDiscountLegacyUses(array $rule): array {
    try {
        // Decode as JSON arrays, not objects with numeric property names.
        $uses=$rule['used_by']===null?[]:json_decode($rule['used_by'],false,64,JSON_THROW_ON_ERROR);
    } catch (JsonException $error) {
        throw new RuntimeException('discount_history_invalid',0,$error);
    }
    if (!is_array($uses) || !array_is_list($uses)) throw new RuntimeException('discount_history_invalid');
    foreach ($uses as $uid) {
        if ((!is_int($uid) && !is_string($uid)) || !preg_match('/\A[1-9][0-9]*\z/D',(string)$uid))
            throw new RuntimeException('discount_history_invalid');
    }
    return $uses;
}

function achbotDiscountLegacyCount(array $rule,int $userid): int {
    $count=0;
    foreach (achbotDiscountLegacyUses($rule) as $uid) {
        if ((string)$uid===(string)$userid) ++$count;
    }
    return $count;
}

/** Caller holds the rule row. Locking reads avoid stale repeatable-read
 * snapshots; all quota changes serialize on that same rule identity. */
function achbotDiscountHeldLocked(mysqli $db,int $rule,bool $locked=true): int {
    return (int)achbotProviderRow($db,"SELECT COUNT(*) AS n FROM discount_redemptions FORCE INDEX (idx_discount_quota)
        WHERE discount_id=? AND state='held'".($locked?' FOR UPDATE':''),'i',[$rule])['n'];
}
/** One read-only snapshot of whole-rule capacity, shared by settings
 * and reports. No reservation, adjustment or eligibility side effect. */
function achbotDiscountQuotaFacts(mysqli $db,int $id): ?array {
    $row=achbotProviderRow($db,"SELECT r.expire_count,r.can_use,
        (SELECT COUNT(*) FROM discount_redemptions FORCE INDEX (idx_discount_quota)
            WHERE discount_id=r.id AND state='held') AS held FROM discounts r WHERE r.id=?",'i',[$id]);
    if ($row===null) return null;
    $remaining=(int)$row['expire_count'];$held=(int)$row['held'];
    return ['remaining'=>$remaining,'held'=>$held,'available'=>$remaining===-1?-1:max(0,$remaining-$held),'user_limit'=>(int)$row['can_use']];
}
function achbotDiscountUserGrantLocked(mysqli $db,int $rule,int $uid,bool $locked=true): int {
    return (int)achbotProviderRow($db,"SELECT COALESCE(SUM(amount),0) AS n FROM discount_allowance_adjustments FORCE INDEX (idx_discount_allowance_user)
        WHERE discount_id=? AND userid=? AND kind='user_grant'".($locked?' FOR UPDATE':''),'ii',[$rule,$uid])['n'];
}
/** The same capacity decision for the original locked path and read-side
 * observations. Finite remaining allowance includes live holds; restored
 * or released entries do not use a customer's current allowance. */
function achbotDiscountGlobalCapacity(int $remaining,int $held): ?string {
    return $remaining!==-1&&$remaining<=$held?'discount_not_found':null;
}
function achbotDiscountUserCapacity(int $limit,int $used,int $grant): ?string {
    return $limit!==-1&&$used>=$limit&&$used-$limit>=$grant?'discount_user_limit':null;
}
function achbotDiscountCapacityLocked(mysqli $db,array $rule,int $uid,bool $locked=true,?int $observedHeld=null): ?string {
    if ($locked&&$observedHeld!==null) throw new LogicException('discount_observation_capacity');
    $id=(int)$rule['id'];$remaining=(int)$rule['expire_count'];$limit=(int)$rule['can_use'];
    if ($remaining!==-1 && ($reason=achbotDiscountGlobalCapacity($remaining,$observedHeld??achbotDiscountHeldLocked($db,$id,$locked)))!==null)
        return $reason;
    if ($limit===-1) return null;
    $used=(int)achbotProviderRow($db,"SELECT COUNT(*) AS n FROM discount_redemptions FORCE INDEX (idx_discount_user_quota)
        WHERE discount_id=? AND userid=? AND state IN ('held','consumed')".($locked?' FOR UPDATE':''),'ii',[$id,$uid])['n'];
    $used+=achbotDiscountLegacyCount($rule,$uid);
    $grant=achbotDiscountUserGrantLocked($db,$id,$uid,$locked);
    return achbotDiscountUserCapacity($limit,$used,$grant);
}

/** Independent managed-subscription capacity. Purchases create new
 * subscriptions and retain the ordinary operation/customer allowance.
 * For an existing subscription, both holds and consumed uses of the
 * same physical incarnation count. Never infer identity from a name or
 * current mutable order. The rule lock and current owner lock already
 * serialize all conflicting admissions/transitions. */
function achbotDiscountSubjectCapacity(mysqli $db,array $rule,int $uid,array $identity,int $limit,bool $locked): ?bool {
    if ($limit<0) return true;
    if ($limit===0) return false;
    require_once __DIR__.'/../Services/SubjectFacts.php';
    $s=achbotProviderStatement($db,"SELECT o.quote_payload,o.quote_sha256,o.userid,o.subject_order_id,o.kind,
            o.user_row_id,o.target_server_id,r.service_operation_id
        FROM discount_redemptions r FORCE INDEX (idx_discount_user_quota)
        JOIN service_operations o ON o.id=r.service_operation_id
        WHERE r.discount_id=? AND r.userid=? AND r.state IN ('held','consumed') AND o.subject_order_id>0".
        ($locked?' FOR UPDATE':''),'ii',[(int)$rule['id'],$uid]);
    $used=0;$unknown=false;
    try {
        foreach ($s->get_result() as $row) {
            try {
                if ((int)$row['userid']!==$uid||$row['kind']==='BUY'||
                    !hash_equals($row['quote_sha256'],hash('sha256',$row['quote_payload']))) {$unknown=true;continue;}
                $original=json_decode($row['quote_payload'],true,512,JSON_THROW_ON_ERROR);
                $q=$original['request']??null;
                if (!is_array($q)||($q['order_id']??null)!==(int)$row['subject_order_id']||
                    ($q['server_id']??null)!==(int)$row['target_server_id']||($q['kind']??null)!==$row['kind']||
                    !is_array($original['target']??null)) {$unknown=true;continue;}
                $historical=achbotServiceSubjectHistoryIdentity($original['target']);
                if ($historical===null) {$unknown=true;continue;}
                if ($historical===$identity && ++$used>=$limit) return false;
            } catch (InvalidArgumentException|JsonException|DomainException|RuntimeException $e) {
                if ($e instanceof AchbotProviderStorageException) throw $e;
                $unknown=true;
            }
        }
    } finally {$s->close();}
    return $unknown?null:true;
}

/** Observe a bounded page of independent customers in the caller's one
 * read-only snapshot. No counter is reserved or assigned to a request.
 * Aggregate the same indexed journal/grant facts once per rule and page. */
function achbotDiscountCapacityPage(mysqli $db,array $rule,array $uids,int $held,bool $locked=false): array {
    $remaining=(int)$rule['expire_count'];$limit=(int)$rule['can_use'];$id=(int)$rule['id'];
    $reason=achbotDiscountGlobalCapacity($remaining,$held);
    $result=array_fill_keys($uids,$reason);
    if (!$uids||$reason!==null||$limit===-1) return $result;
    require_once __DIR__.'/../Customers/Audience.php';
    [$where,$params]=achbotAudienceIn('userid',$uids);
    $values=[$id,...$params];$types=str_repeat('i',count($values));
    $used=array_fill_keys($uids,0);$grants=$used;
    $q=achbotProviderStatement($db,"SELECT userid,COUNT(*) AS n FROM discount_redemptions
        WHERE discount_id=? AND ".$where." AND state IN ('held','consumed') GROUP BY userid".($locked?' FOR UPDATE':''),$types,$values);
    try {foreach ($q->get_result() as $row) $used[(int)$row['userid']]=(int)$row['n'];}
    finally {$q->close();}
    foreach (achbotDiscountLegacyUses($rule) as $uid)
        if (array_key_exists((string)$uid,$used)) ++$used[(string)$uid];
    $q=achbotProviderStatement($db,"SELECT userid,COALESCE(SUM(amount),0) AS n FROM discount_allowance_adjustments
        WHERE discount_id=? AND ".$where." AND kind='user_grant' GROUP BY userid".($locked?' FOR UPDATE':''),$types,$values);
    try {foreach ($q->get_result() as $row) $grants[(int)$row['userid']]=(int)$row['n'];}
    finally {$q->close();}
    foreach ($uids as $uid) $result[$uid]=achbotDiscountUserCapacity($limit,$used[$uid],$grants[$uid]);
    return $result;
}

/** The quote policy is immutable and operation-bound, including for later
 * scheduled commerce without a pay row. No hold state lives in the quote. */
function achbotDiscountQuoteFacts(array $quote): array {
    $policy=$quote['request']['policy']??[];
    $facts=$policy['discounts']??[];
    if (!is_array($facts) || !array_is_list($facts) || count($facts)>1)
        throw new RuntimeException('discount_quote_invalid');
    foreach ($facts as $f) {
        if (!is_array($f) || !is_int($f['id']??null) || $f['id']<=0 ||
            !is_int($f['base']??null) || !is_int($f['saving']??null) ||
            $f['saving']<0 || $f['base']<$f['saving'] || !is_array($f['terms']??null) ||
            ($f['terms']['mode']??'coupon')!=='coupon')
            throw new RuntimeException('discount_quote_invalid');
        $units=achbotPromotionComposeUnits([$f]);
        if ($units!==null && (($f['terms']['mode']??null)!=='coupon' ||
            !is_array($f['terms']['config']??null) ||
            !(isset($f['terms']['config']['days']) || isset($f['terms']['config']['volume']) || isset($f['terms']['config']['benefit_pattern'])) ||
            !is_string($f['route']??null) || !is_array($f['segments']??null)))
            throw new RuntimeException('discount_quote_invalid');
        if ($f['saving']===0 && ($units===null ||
            ($units['days']===$units['base_days'] && $units['volume']===$units['base_volume'])))
            throw new RuntimeException('discount_quote_invalid');
    }
    if (isset($policy['campaign'])) {
        require_once __DIR__.'/PromotionRules.php';
        $campaign=achbotPromotionCampaignFact($policy['campaign']);
        if (isset($facts[0]) && $facts[0]['id']===$campaign['id'])
            throw new RuntimeException('discount_quote_duplicate_rule');
        $facts[]=$campaign;
    }
    usort($facts,static fn($a,$b)=>$a['id']<=>$b['id']);
    return $facts;
}

/** Admission owns the service command and prevalidated locked terms. */
function achbotDiscountHoldLocked(mysqli $db,int $operation,int $uid,array $facts): void {
    foreach ($facts as $f) {
        require_once __DIR__.'/BenefitPatterns.php';
        $key=achbotBenefitAwardKey($f,$uid);
        if ($key!==null&&!achbotBenefitAwardAvailable($db,$f,$uid,true))
            throw new DomainException('discount_quote_changed');
        $reward=($f['terms']['mode']??null)==='reward'?$f['reward']:null;
        $q=achbotProviderStatement($db,"INSERT INTO discount_redemptions
            (discount_id,service_operation_id,userid,state,held_at,award_key,award_state,service_reward_toman) VALUES (?,?,?,'held',NOW(6),?,?,?)",
            'iiissi',[$f['id'],$operation,$uid,$key,$key===null?null:'reserved',$reward]);
        $n=$q->affected_rows;$q->close();
        if ($n!==1) throw new RuntimeException('discount_hold_write');
    }
}

/** Replays verify the same durable accounting evidence, never reconsume. */
function achbotDiscountVerifyStateLocked(mysqli $db,array $op,array $quote,string|array $state): array {
    $states=[];
    foreach (achbotDiscountQuoteFacts($quote) as $f) {
        if (!achbotProviderRow($db,'SELECT id FROM discounts WHERE id=? FOR UPDATE','i',[$f['id']]))
            throw new RuntimeException('discount_original_rule_missing');
        $row=achbotProviderRow($db,'SELECT userid,state,award_key,award_state,award_active_key FROM discount_redemptions
            WHERE discount_id=? AND service_operation_id=? FOR UPDATE','ii',[$f['id'],(int)$op['id']]);
        if (!$row || (int)$row['userid']!==(int)$op['userid'] || !in_array($row['state'],(array)$state,true))
            throw new RuntimeException('discount_original_state_conflict');
        $awardStates=match($row['state']) {
            'held'=>['reserved'],
            'consumed'=>(($op['stage']??null)==='completed'&&($op['resolution_kind']??null)===null?['earned']:
                (($op['resolution_kind']??null)!==null?['released']:['reserved'])),
            'released','restored'=>['released']
        };
        achbotDiscountVerifyAward($f,(int)$op['userid'],$row,$awardStates);
        $states[$f['id']]=$row['state'];
    }
    if (isset($quote['request']['policy']['service_reward'])) {
        require_once __DIR__.'/ServiceRewards.php';
        // Independent reward finality can be earned and pending after
        // an explicitly eligible partial resolution. Its own exact claim
        // validator, not the immediate-discount state, owns this check.
        achbotServiceRewardClaimLocked($db,$op,$quote);
    }
    return $states;
}

/** Verify the independent milestone lifetime without changing the original
 * accounting state. Released rows retain their original key for evidence. */
function achbotDiscountVerifyAward(array $fact,int $uid,array $row,array $states): ?string {
    require_once __DIR__.'/BenefitPatterns.php';
    $key=achbotBenefitAwardKey($fact,$uid);
    $state=$row['award_state']??null;
    if (($row['award_key']??null)!==$key ||
        ($key===null?$state!==null:!in_array($state,$states,true)) ||
        ($row['award_active_key']??null)!==($state==='released'?null:$key))
        throw new RuntimeException('discount_award_original_conflict');
    return $key;
}
function achbotDiscountAwardStateLocked(mysqli $db,array $row,array $fact,int $uid,string $to): void {
    if (!in_array($to,['earned','released'],true)) throw new LogicException('discount_award_state');
    $key=achbotDiscountVerifyAward($fact,$uid,$row,['reserved',$to]);
    if ($key===null||$row['award_state']===$to) return;
    $s=achbotProviderStatement($db,"UPDATE discount_redemptions SET award_state=? WHERE id=? AND award_state='reserved' AND award_key=?",
        'sis',[$to,(int)$row['id'],$key]);
    $n=$s->affected_rows;$s->close();
    if ($n!==1) throw new RuntimeException('discount_award_transition');
}
/** Service funding is not a successful event. Both normal completion
 * branches and explicit terminal resolution share this lifetime writer. */
function achbotDiscountServiceAwardsFinalizeLocked(mysqli $db,array $op,array $quote,bool $earned): void {
    foreach (achbotDiscountQuoteFacts($quote) as $f) {
        require_once __DIR__.'/BenefitPatterns.php';
        if (achbotBenefitAwardKey($f,(int)$op['userid'])===null) continue;
        $rule=achbotProviderRow($db,'SELECT id FROM discounts WHERE id=? FOR UPDATE','i',[$f['id']]);
        $row=achbotProviderRow($db,'SELECT * FROM discount_redemptions WHERE discount_id=? AND service_operation_id=? FOR UPDATE',
            'ii',[$f['id'],(int)$op['id']]);
        if (!$rule||!$row||(int)$row['userid']!==(int)$op['userid']||
            ($earned?$row['state']!=='consumed':!in_array($row['state'],['consumed','restored'],true)))
            throw new RuntimeException('discount_award_original_conflict');
        achbotDiscountAwardStateLocked($db,$row,$f,(int)$op['userid'],$earned?'earned':'released');
    }
    if (isset($quote['request']['policy']['service_reward'])) {
        require_once __DIR__.'/ServiceRewards.php';
        achbotServiceRewardFinalizeLocked($db,$op,$quote,$earned);
    }
}
/** The rule lock owns allowance for every source (service or Wallet). */
function achbotDiscountMoveCapacityLocked(mysqli $db,array $rule,string $to): void {
    $id=(int)$rule['id'];
    $remaining=(int)$rule['expire_count'];
    if ($to==='consumed' && $remaining!==-1) {
        if ($remaining<=0) throw new RuntimeException('discount_held_capacity_conflict');
        $q=achbotProviderStatement($db,'UPDATE discounts SET expire_count=expire_count-1 WHERE id=?','i',[$id]);$q->close();
    } elseif ($to==='restored' && $remaining!==-1) {
        if ($remaining<0 || $remaining>=2147483647) throw new RuntimeException('discount_restore_capacity_overflow');
        $q=achbotProviderStatement($db,'UPDATE discounts SET expire_count=expire_count+1 WHERE id=?','i',[$id]);$q->close();
    }
}

/** Lifecycle changes execute only inside the original service transaction.
 * The caller proves the financial transition, not an arbitrary callback. */
function achbotDiscountTransitionLocked(mysqli $db,array $op,array $quote,string $to,string $reason=''): void {
    if (!in_array($to,['consumed','released','restored'],true) || ($to!=='consumed' && $reason===''))
        throw new LogicException('discount_transition_invalid');
    foreach (achbotDiscountQuoteFacts($quote) as $f) {
        $id=$f['id'];$operation=(int)$op['id'];$uid=(int)$op['userid'];
        try {
            $rule=achbotProviderRow($db,'SELECT * FROM discounts WHERE id=? FOR UPDATE','i',[$id]);
            $row=achbotProviderRow($db,'SELECT * FROM discount_redemptions WHERE discount_id=? AND service_operation_id=? FOR UPDATE',
                'ii',[$id,$operation]);
            if (!$rule || !$row || (int)$row['userid']!==$uid) throw new RuntimeException('discount_original_hold_missing');
            achbotDiscountVerifyAward($f,$uid,$row,$row['state']==='held'?['reserved']:
                ($row['state']==='consumed'?['reserved','earned','released']:['released']));
            if ($row['state']===$to) continue;
            if ($to!=='consumed'&&$row['award_state']==='earned')
                throw new RuntimeException('discount_award_already_earned');
            $from=$to==='restored'?'consumed':'held';
            if ($row['state']!==$from) throw new RuntimeException('discount_transition_conflict');
            achbotDiscountMoveCapacityLocked($db,$rule,$to);
            $sql=match($to) {
                'consumed'=>"state='consumed',consumed_at=NOW(6)",
                'released'=>"state='released',released_at=NOW(6),terminal_reason=?,award_state=IF(award_key IS NULL,NULL,'released')",
                'restored'=>"state='restored',restored_at=NOW(6),terminal_reason=?,award_state=IF(award_key IS NULL,NULL,'released')",
                default=>throw new LogicException('discount_transition_invalid')
            };
            $params=$to==='consumed'?[$id,$operation,$from]:[$reason,$id,$operation,$from];
            $q=achbotProviderStatement($db,"UPDATE discount_redemptions SET $sql WHERE discount_id=? AND service_operation_id=? AND state=?",
                $to==='consumed'?'iis':'siis',$params);
            $n=$q->affected_rows;$q->close();
            if ($n!==1) throw new RuntimeException('discount_transition_write');
        } catch (Throwable $error) {
            achbotDiagnosticEvent('achbot.finance.discount_transition_deferred',[
                'discount_id'=>$id,'service_operation_id'=>$operation,'actor_id'=>$uid,'stage'=>$to
            ]+achbotDiagnosticLocalFailure($error),'error');
            throw $error;
        }
    }
    if ($to==='released'&&isset($quote['request']['policy']['service_reward'])) {
        require_once __DIR__.'/ServiceRewards.php';
        achbotServiceRewardFinalizeLocked($db,$op,$quote,false);
    }
}

/** One durable adjustment writer, used by both coupon and campaign editors.
 * The caller has already locked the actor and rule and checked the domain. */
function achbotDiscountAdjustmentWriteLocked(mysqli $db,int $id,int $actor,string $kind,
    ?int $uid,int $amount,?int $previous,string $source,string $input): void {
    if (!preg_match('/\A[a-f0-9]{64}\z/D',$source) || !preg_match('/\A[a-f0-9]{64}\z/D',$input) ||
        achbotProviderRow($db,'SELECT id FROM discount_allowance_adjustments WHERE source_ref=? OR input_ref=?','ss',[$source,$input]))
        throw new DomainException('discount_editor_already_consumed');
    $q=achbotProviderStatement($db,"INSERT INTO discount_allowance_adjustments
        (discount_id,userid,actor_userid,kind,source_ref,input_ref,amount,previous_remaining,created_at)
        VALUES (?,?,?,?,?,?,?,?,NOW(6))",'iiisssii',[$id,$uid,$actor,$kind,$source,$input,$amount,$previous]);
    $n=$q->affected_rows;$q->close();
    if ($n!==1) throw new RuntimeException('discount_adjustment_write');
}
