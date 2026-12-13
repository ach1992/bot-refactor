<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Adjacent v0.18.3 transition. Existing automation/template/occurrence
 * identities and all original financial/delivery evidence stay in place.
 * Establish conservative subscription opt-in continuity and actual
 * future full-success evidence, without inventing historic event times. */
$check="((campaign_id IS NULL AND campaign_stage_key IS NULL AND campaign_stage_position IS NULL) OR (campaign_id IS NOT NULL AND campaign_id>0 AND campaign_stage_key IS NOT NULL AND campaign_stage_key REGEXP '^[a-f0-9]{32}$' AND campaign_stage_position IS NOT NULL AND mode='schedule' AND period_seconds=0 AND cooldown_seconds=0))";
$successCheck="(successful_at_us IS NULL OR successful_at_us>0 AND stage='completed' AND resolution_kind IS NULL AND refund_entry_id IS NULL AND cancelled_count=0)";
$inspect=static function(mysqli $db) use($check,$successCheck): string {
    $table=$db->query("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('broadcast_automations','orders_list','service_operations','pays','payment_attempts') AND ENGINE='InnoDB'")->fetch_row();
    if ((int)$table[0]!==5) return 'incompatible';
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
    if (!$columns && !$constraints && !$consent && !$success && $successClause===null && !$paymentClocks) return 'before';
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
    'apply'=>static function(mysqli $db) use($check,$successCheck):void {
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
