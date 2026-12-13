<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Adjacent v0.18.3 transition. Existing automation/template/occurrence
 * identities and all original financial/delivery evidence stay in place. */
$check="((campaign_id IS NULL AND campaign_stage_key IS NULL AND campaign_stage_position IS NULL) OR (campaign_id IS NOT NULL AND campaign_id>0 AND campaign_stage_key IS NOT NULL AND campaign_stage_key REGEXP '^[a-f0-9]{32}$' AND campaign_stage_position IS NOT NULL AND mode='schedule' AND period_seconds=0 AND cooldown_seconds=0))";
$inspect=static function(mysqli $db) use($check): string {
    $table=$db->query("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='broadcast_automations' AND ENGINE='InnoDB'")->fetch_row();
    if ((int)$table[0]!==1) return 'incompatible';
    $columns=$db->query("SELECT COLUMN_NAME,COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,COLLATION_NAME FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='broadcast_automations' AND COLUMN_NAME IN
        ('campaign_id','campaign_stage_key','campaign_stage_position') ORDER BY COLUMN_NAME")->fetch_all(MYSQLI_ASSOC);
    $constraints=$db->query("SELECT CONSTRAINT_NAME,CONSTRAINT_TYPE FROM information_schema.TABLE_CONSTRAINTS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='broadcast_automations' AND CONSTRAINT_NAME IN
        ('uq_broadcast_campaign_stage','fk_broadcast_campaign_stage','ck_broadcast_campaign_stage') ORDER BY CONSTRAINT_NAME")->fetch_all(MYSQLI_ASSOC);
    if (!$columns && !$constraints) return 'before';
    if (count($columns)!==3 || count($constraints)!==3) return 'partial';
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
    'apply'=>static function(mysqli $db) use($check):void {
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
