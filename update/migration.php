<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Adjacent v0.18.3 transition. Existing automation/template/occurrence
 * identities and all original financial/delivery evidence stay in place.
 * Establish conservative subscription opt-in continuity and actual
 * future full-success evidence, without inventing historic event times. */
$check="((campaign_id IS NULL AND campaign_stage_key IS NULL AND campaign_stage_position IS NULL) OR (campaign_id IS NOT NULL AND campaign_id>0 AND campaign_stage_key IS NOT NULL AND campaign_stage_key REGEXP '^[a-f0-9]{32}$' AND campaign_stage_position IS NOT NULL AND mode='schedule' AND period_seconds=0 AND cooldown_seconds=0))";
$successCheck="(successful_at_us IS NULL OR successful_at_us>0 AND stage='completed' AND resolution_kind IS NULL AND refund_entry_id IS NULL AND cancelled_count=0)";
$awardCheck="((award_key IS NULL AND award_state IS NULL) OR (award_key IS NOT NULL AND award_key REGEXP '^[a-f0-9]{64}$' AND award_state IS NOT NULL AND ((award_state IN ('reserved','earned') AND state IN ('held','consumed')) OR (award_state='released' AND state IN ('released','restored','consumed')))))";
$rewardSource="((service_operation_id IS NOT NULL AND wallet_pay_id IS NULL AND gift_message_id IS NULL AND wallet_owner_row_id IS NULL AND wallet_facts IS NULL AND ((service_reward_toman IS NULL AND wallet_entry_id IS NULL) OR (service_reward_toman IS NOT NULL AND service_reward_toman>0 AND service_reward_toman<=4294967295 AND ((state='consumed' AND wallet_entry_id IS NOT NULL) OR (state IN ('held','released') AND wallet_entry_id IS NULL))))) OR (service_operation_id IS NULL AND service_reward_toman IS NULL AND ((wallet_pay_id IS NULL) <> (gift_message_id IS NULL)) AND wallet_owner_row_id IS NOT NULL AND wallet_owner_row_id>0 AND wallet_facts IS NOT NULL AND json_valid(wallet_facts) AND ((state='consumed' AND wallet_entry_id IS NOT NULL) OR (state IN ('held','released') AND wallet_entry_id IS NULL))))";
$rewardModes="(rule_mode IN ('coupon','campaign','gift','topup','reward'))";
$inspect=static function(mysqli $db) use($check,$successCheck,$awardCheck,$rewardSource,$rewardModes): string {
    $table=$db->query("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('broadcast_automations','orders_list','service_operations','pays','payment_attempts','discount_redemptions','setting') AND ENGINE='InnoDB'")->fetch_row();
    if ((int)$table[0]!==7) return 'incompatible';
    $columns=$db->query("SELECT COLUMN_NAME,COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,COLLATION_NAME FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='broadcast_automations' AND COLUMN_NAME IN
        ('campaign_id','campaign_stage_key','campaign_stage_position') ORDER BY COLUMN_NAME")->fetch_all(MYSQLI_ASSOC);
    $constraints=$db->query("SELECT CONSTRAINT_NAME,CONSTRAINT_TYPE FROM information_schema.TABLE_CONSTRAINTS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='broadcast_automations' AND CONSTRAINT_NAME IN
        ('uq_broadcast_campaign_stage','fk_broadcast_campaign_stage','ck_broadcast_campaign_stage') ORDER BY CONSTRAINT_NAME")->fetch_all(MYSQLI_ASSOC);
    $consent=$db->query("SELECT COLUMN_NAME,COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,COLLATION_NAME FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='orders_list' AND COLUMN_NAME IN
        ('auto_renew_since_us','auto_renew_start_known') ORDER BY COLUMN_NAME")->fetch_all(MYSQLI_ASSOC);
    $success=$db->query("SELECT COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,COLLATION_NAME FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='service_operations' AND COLUMN_NAME='successful_at_us'")->fetch_assoc();
    $successClause=$db->query("SELECT CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS
        WHERE CONSTRAINT_SCHEMA=DATABASE() AND TABLE_NAME='service_operations' AND CONSTRAINT_NAME='ck_service_success_at'")->fetch_row()[0]??null;
    $paymentClocks=$db->query("SELECT TABLE_NAME,COLUMN_NAME,COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,COLLATION_NAME
        FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND
        ((TABLE_NAME='pays' AND COLUMN_NAME IN ('local_transition_known','local_expired_at_us','local_declined_at_us','local_declined_by'))
        OR (TABLE_NAME='payment_attempts' AND COLUMN_NAME IN ('issued_at_us','local_verified_at_us')))
        ORDER BY TABLE_NAME,COLUMN_NAME")->fetch_all(MYSQLI_ASSOC);
    $awards=$db->query("SELECT COLUMN_NAME,COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,COLLATION_NAME,EXTRA,GENERATION_EXPRESSION
        FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='discount_redemptions'
        AND COLUMN_NAME IN ('award_key','award_state','award_active_key') ORDER BY COLUMN_NAME")->fetch_all(MYSQLI_ASSOC);
    $awardIndex=$db->query("SELECT NON_UNIQUE,COLUMN_NAME,SEQ_IN_INDEX,SUB_PART FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='discount_redemptions' AND INDEX_NAME='uq_discount_award_active'")->fetch_all(MYSQLI_ASSOC);
    $awardClause=$db->query("SELECT CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS
        WHERE CONSTRAINT_SCHEMA=DATABASE() AND TABLE_NAME='discount_redemptions' AND CONSTRAINT_NAME='ck_discount_award'")->fetch_row()[0]??null;
    $rewardColumn=$db->query("SELECT COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,COLLATION_NAME FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='discount_redemptions' AND COLUMN_NAME='service_reward_toman'")->fetch_assoc();
    $recoveryColumn=$db->query("SELECT COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,COLLATION_NAME FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='discount_redemptions' AND COLUMN_NAME='recovery_order_at'")->fetch_assoc();
    $recoveryIndex=$db->query("SELECT NON_UNIQUE,COLUMN_NAME,SEQ_IN_INDEX,SUB_PART FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='discount_redemptions' AND INDEX_NAME='idx_discount_recovery'
        ORDER BY SEQ_IN_INDEX")->fetch_all(MYSQLI_ASSOC);
    $originIndex=$db->query("SELECT NON_UNIQUE,COLUMN_NAME,SEQ_IN_INDEX,SUB_PART FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='setting' AND INDEX_NAME='idx_setting_type'")->fetch_all(MYSQLI_ASSOC);
    $rewardClauses=[];
    foreach ($db->query("SELECT CONSTRAINT_NAME,CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS
        WHERE CONSTRAINT_SCHEMA=DATABASE() AND CONSTRAINT_NAME IN ('ck_discount_mode','ck_discount_redemption_source','ck_promotion_drafts_identity')") as $r)
        $rewardClauses[$r['CONSTRAINT_NAME']]=$r['CHECK_CLAUSE'];
    $rewardChanged=str_contains($rewardClauses['ck_discount_mode']??'','reward') ||
        str_contains($rewardClauses['ck_discount_redemption_source']??'','service_reward_toman') || str_contains($rewardClauses['ck_promotion_drafts_identity']??'','reward');
    if (!$columns && !$constraints && !$consent && !$success && $successClause===null && !$paymentClocks &&
        !$awards && !$awardIndex && $awardClause===null && !$rewardColumn && !$rewardChanged && !$recoveryColumn && !$recoveryIndex && !$originIndex) return 'before';
    if (!$recoveryColumn||count($recoveryIndex)!==3||count($originIndex)!==1) return 'partial';
    $origin=$originIndex[0];
    if ((int)$origin['NON_UNIQUE']!==1||$origin['COLUMN_NAME']!=='type'||(int)$origin['SEQ_IN_INDEX']!==1||$origin['SUB_PART']!==null)
        return 'incompatible';
    if ($recoveryColumn['COLUMN_TYPE']!=='datetime(6)'||$recoveryColumn['IS_NULLABLE']!=='NO'||
        strtolower((string)$recoveryColumn['COLUMN_DEFAULT'])!=='current_timestamp(6)'||$recoveryColumn['COLLATION_NAME']!==null) return 'incompatible';
    foreach (['state','recovery_order_at','id'] as $i=>$field) {
        $r=$recoveryIndex[$i];
        if ((int)$r['NON_UNIQUE']!==1||$r['COLUMN_NAME']!==$field||(int)$r['SEQ_IN_INDEX']!==$i+1||$r['SUB_PART']!==null) return 'incompatible';
    }
    if (count($awards)!==3||count($awardIndex)!==1||$awardClause===null) return 'partial';
    $normalizeAward=static fn(string $s):string=>strtolower(preg_replace('/[\s\`]+/','',$s));
    foreach ($awards as $c) {
        $generated=$c['COLUMN_NAME']==='award_active_key';
        $state=$c['COLUMN_NAME']==='award_state';
        if ($c['COLUMN_TYPE']!==($state?"enum('reserved','earned','released')":'varchar(64)') ||
            $c['IS_NULLABLE']!=='YES'||$c['COLLATION_NAME']!=='ascii_bin')
            return 'incompatible';
        if ($generated) {
            if (!str_contains(strtoupper($c['EXTRA']),'STORED GENERATED') ||
                $normalizeAward((string)$c['GENERATION_EXPRESSION'])!=="if(award_statein('reserved','earned'),award_key,null)") return 'incompatible';
        } elseif (!in_array($c['COLUMN_DEFAULT'],[null,'NULL'],true)||$c['GENERATION_EXPRESSION']!==null) return 'incompatible';
    }
    $index=$awardIndex[0];
    if ((int)$index['NON_UNIQUE']!==0||$index['COLUMN_NAME']!=='award_active_key'||(int)$index['SEQ_IN_INDEX']!==1||$index['SUB_PART']!==null ||
        $normalizeAward($awardClause)!==$normalizeAward("award_key IS NULL AND award_state IS NULL OR award_key IS NOT NULL AND award_key REGEXP '^[a-f0-9]{64}$' AND award_state IS NOT NULL AND (award_state IN ('reserved','earned') AND state IN ('held','consumed') OR award_state='released' AND state IN ('released','restored','consumed'))")) return 'incompatible';
    if (!$rewardColumn || !$rewardChanged || !str_contains($rewardClauses['ck_promotion_drafts_identity']??'','reward')) return 'partial';
    if ($rewardColumn['COLUMN_TYPE']!=='bigint(20) unsigned' || $rewardColumn['IS_NULLABLE']!=='YES' ||
        !in_array($rewardColumn['COLUMN_DEFAULT'],[null,'NULL'],true) || $rewardColumn['COLLATION_NAME']!==null ||
        $normalizeAward($rewardClauses['ck_discount_mode']??'')!==$normalizeAward(substr($rewardModes,1,-1)) ||
        $normalizeAward($rewardClauses['ck_discount_redemption_source']??'')!==$normalizeAward("service_operation_id IS NOT NULL AND wallet_pay_id IS NULL AND gift_message_id IS NULL AND wallet_owner_row_id IS NULL AND wallet_facts IS NULL AND (service_reward_toman IS NULL AND wallet_entry_id IS NULL OR service_reward_toman IS NOT NULL AND service_reward_toman>0 AND service_reward_toman<=4294967295 AND (state='consumed' AND wallet_entry_id IS NOT NULL OR state IN ('held','released') AND wallet_entry_id IS NULL)) OR service_operation_id IS NULL AND service_reward_toman IS NULL AND wallet_pay_id IS NULL <> (gift_message_id IS NULL) AND wallet_owner_row_id IS NOT NULL AND wallet_owner_row_id>0 AND wallet_facts IS NOT NULL AND json_valid(wallet_facts) AND (state='consumed' AND wallet_entry_id IS NOT NULL OR state IN ('held','released') AND wallet_entry_id IS NULL)")) return 'incompatible';
    if (count($columns)!==3 || count($constraints)!==3 || count($consent)!==2 || !$success || $successClause===null || count($paymentClocks)!==6) return 'partial';
    foreach ($paymentClocks as $c) {
        [$type,$nullable,$default]=match($c['COLUMN_NAME']) {
            'local_transition_known'=>['tinyint(1)','NO','1'],
            'local_declined_by'=>['bigint(20)','YES','NULL'],
            default=>['bigint(20) unsigned','YES','NULL']
        };
        if ($c['COLUMN_TYPE']!==$type || $c['IS_NULLABLE']!==$nullable ||
            (string)($c['COLUMN_DEFAULT']??'NULL')!==$default || $c['COLLATION_NAME']!==null) return 'incompatible';
    }
    $normalizedCheck=static fn(string $s):string=>strtolower(preg_replace('/[\s`]+/','',$s));
    if ($success['COLUMN_TYPE']!=='bigint(20) unsigned' || $success['IS_NULLABLE']!=='YES' ||
        !in_array($success['COLUMN_DEFAULT'],[null,'NULL'],true) || $success['COLLATION_NAME']!==null ||
        $normalizedCheck($successClause)!==$normalizedCheck(substr($successCheck,1,-1))) return 'incompatible';
    $consentExpected=['auto_renew_since_us'=>['bigint(20) unsigned','YES','NULL'],
        'auto_renew_start_known'=>['tinyint(1)','NO','0']];
    foreach ($consent as $c) {
        [$type,$nullable,$default]=$consentExpected[$c['COLUMN_NAME']];
        if ($c['COLUMN_TYPE']!==$type || $c['IS_NULLABLE']!==$nullable ||
            (string)($c['COLUMN_DEFAULT']??'NULL')!==$default || $c['COLLATION_NAME']!==null) return 'incompatible';
    }
    $expected=['campaign_id'=>['int(11)',null],'campaign_stage_key'=>['char(32)','ascii_bin'],
        'campaign_stage_position'=>['int(10) unsigned',null]];
    foreach ($columns as $c) {
        [$type,$collation]=$expected[$c['COLUMN_NAME']];
        if ($c['COLUMN_TYPE']!==$type || $c['IS_NULLABLE']!=='YES' ||
            !in_array($c['COLUMN_DEFAULT'],[null,'NULL'],true) || $c['COLLATION_NAME']!==$collation) return 'incompatible';
    }
    if (array_column($constraints,'CONSTRAINT_TYPE','CONSTRAINT_NAME')!==[
        'ck_broadcast_campaign_stage'=>'CHECK','fk_broadcast_campaign_stage'=>'FOREIGN KEY',
        'uq_broadcast_campaign_stage'=>'UNIQUE']) return 'incompatible';
    $keys=$db->query("SELECT CONSTRAINT_NAME,COLUMN_NAME,REFERENCED_TABLE_NAME,REFERENCED_COLUMN_NAME
        FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='broadcast_automations'
        AND CONSTRAINT_NAME IN ('uq_broadcast_campaign_stage','fk_broadcast_campaign_stage')
        ORDER BY CONSTRAINT_NAME,ORDINAL_POSITION")->fetch_all(MYSQLI_NUM);
    if ($keys!==[
        ['fk_broadcast_campaign_stage','campaign_id','discounts','id'],
        ['uq_broadcast_campaign_stage','campaign_id',null,null],
        ['uq_broadcast_campaign_stage','campaign_stage_key',null,null]]) return 'incompatible';
    $clause=$db->query("SELECT CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS
        WHERE CONSTRAINT_SCHEMA=DATABASE() AND TABLE_NAME='broadcast_automations' AND CONSTRAINT_NAME='ck_broadcast_campaign_stage'")->fetch_row()[0]??null;
    $normalize=static fn(string $s):string=>strtolower(preg_replace('/[\s`]+/','',$s));
    if (!is_string($clause) || $normalize($clause)!==$normalize(str_replace(['(',')'],'',$check))) return 'incompatible';
    $bad=$db->query("SELECT a.id FROM broadcast_automations a LEFT JOIN discounts c ON c.id=a.campaign_id
        JOIN send_list s ON s.id=a.template_job_id
        WHERE a.campaign_id IS NOT NULL AND (c.id IS NULL OR c.rule_mode<>'campaign' OR s.state<>5
        OR NOT COALESCE(JSON_VALUE(s.audience_snapshot,'$.kind')='campaign_stage'
            AND JSON_VALUE(s.audience_snapshot,'$.campaign_id')=a.campaign_id
            AND JSON_VALUE(s.audience_snapshot,'$.stage_key')=a.campaign_stage_key,0)) LIMIT 1")->fetch_row();
    return $bad?'incompatible':'after';
};
return [
    'inspect'=>$inspect,
    'apply'=>static function(mysqli $db) use($check,$successCheck,$awardCheck,$rewardSource,$rewardModes):void {
        // The local consent baseline is observed at upgrade, not backdated
        // to account creation. Complete it before the final stage DDL so
        // interrupted migration is detected as partial, never as complete.
        $db->query("ALTER TABLE orders_list
            ADD COLUMN auto_renew_since_us bigint(20) unsigned DEFAULT NULL,
            ADD COLUMN auto_renew_start_known tinyint(1) NOT NULL DEFAULT 0");
        $db->query("UPDATE orders_list
            SET auto_renew_since_us=TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',UTC_TIMESTAMP(6))
            WHERE status=1 AND BINARY autoRenew='on'");
        // A previous completed operation has no exact full-success clock
        // unless the original transaction recorded it. Never backfill from
        // mutable updated_at, receipt creation or message ACK time.
        $db->query("ALTER TABLE service_operations
            ADD COLUMN successful_at_us bigint(20) unsigned DEFAULT NULL,
            ADD CONSTRAINT ck_service_success_at CHECK ".$successCheck);
        // Old terminal rows may have an unrecorded earlier local transition.
        // New rows have a known observation baseline from their creation.
        $db->query("ALTER TABLE pays
            ADD COLUMN local_transition_known tinyint(1) NOT NULL DEFAULT 0,
            ADD COLUMN local_expired_at_us bigint(20) unsigned DEFAULT NULL,
            ADD COLUMN local_declined_at_us bigint(20) unsigned DEFAULT NULL,
            ADD COLUMN local_declined_by bigint(20) DEFAULT NULL");
        $db->query("ALTER TABLE pays ALTER COLUMN local_transition_known SET DEFAULT 1");
        $db->query("ALTER TABLE payment_attempts
            ADD COLUMN issued_at_us bigint(20) unsigned DEFAULT NULL,
            ADD COLUMN local_verified_at_us bigint(20) unsigned DEFAULT NULL");
        // Existing redemptions have no authored milestone identity.
        // Preserve every row and give only new claims a unique active key.
        $db->query("ALTER TABLE discount_redemptions
            ADD COLUMN award_key varchar(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
            ADD COLUMN award_state enum('reserved','earned','released') CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
            ADD COLUMN award_active_key varchar(64) CHARACTER SET ascii COLLATE ascii_bin GENERATED ALWAYS AS (IF(award_state IN ('reserved','earned'),award_key,NULL)) STORED,
            ADD COLUMN service_reward_toman bigint(20) unsigned DEFAULT NULL,
            ADD COLUMN recovery_order_at datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
            ADD KEY idx_discount_recovery (state,recovery_order_at,id),
            DROP CONSTRAINT ck_discount_redemption_source,
            ADD CONSTRAINT ck_discount_redemption_source CHECK ".$rewardSource.",
            ADD UNIQUE KEY uq_discount_award_active (award_active_key),
            ADD CONSTRAINT ck_discount_award CHECK ".$awardCheck);
        $db->query("ALTER TABLE discounts DROP CONSTRAINT ck_discount_mode, ADD CONSTRAINT ck_discount_mode CHECK ".$rewardModes);
        $db->query("ALTER TABLE promotion_admin_drafts DROP CONSTRAINT ck_promotion_drafts_identity, ADD CONSTRAINT ck_promotion_drafts_identity CHECK (actor>0 AND actor_row_id>0 AND mode IN ('campaign','coupon','segment','gift','topup','reward','broadcast') AND (subject_id IS NULL OR subject_id>0))");
        // Keep existing settings, including duplicates, exactly as they are.
        // Scope current import-origin reads to their own type range.
        $db->query("ALTER TABLE setting ADD INDEX idx_setting_type (type)");
        $db->query("ALTER TABLE broadcast_automations
            ADD COLUMN campaign_id int(11) DEFAULT NULL,
            ADD COLUMN campaign_stage_key char(32) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
            ADD COLUMN campaign_stage_position int(10) unsigned DEFAULT NULL,
            ADD UNIQUE KEY uq_broadcast_campaign_stage (campaign_id,campaign_stage_key),
            ADD CONSTRAINT fk_broadcast_campaign_stage FOREIGN KEY (campaign_id) REFERENCES discounts(id),
            ADD CONSTRAINT ck_broadcast_campaign_stage CHECK ".$check);
    },
    // The predecessor does not understand linked stages or their audience
    // snapshot. Never let a schema-only rollback treat them as independent.
    'rollbackCompatible'=>static fn(mysqli $db):bool=>false,
];
