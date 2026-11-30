#!/usr/bin/env python3
"""Canonical empty install, current table contract and runtime gates."""
import argparse
import json
from pathlib import Path
import subprocess

import database_fixture as owned

ROOT=Path(__file__).resolve().parents[1]
RETIRED={'admins','black_list','servers','bank_buy_invoice_claims','automatic_renewal_attempts'}
PHP=r'''<?php
mysqli_report($argv[3]==='strict'?MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT:MYSQLI_REPORT_OFF);
$GLOBALS['telegramWebhookSecret']='Synthetic_Fresh_Schema_Only_2026';
require $argv[1].'/src/Finance/CheckoutAdmission.php';
require_once $argv[1].'/src/Finance/ServiceDelivery.php';
require_once $argv[1].'/src/Finance/FollowupOutbox.php';
require_once $argv[1].'/src/Services/EditFinalization.php';
$db=new mysqli('localhost','root','','fresh_single',0,$argv[2]);
if (($argv[4]??'')==='discount_contract') {
    echo achbotDiscountStorageReady($db)?'READY':'REJECTED';exit;
}
if (($argv[4]??'')==='missing_delivery_contract') {
    echo achbotServiceDeliverySchemaReady($db)?'UNSAFE':'REJECTED';exit;
}
if (($argv[4]??'')==='missing_followup_index') {
    echo achbotFollowupSchemaReady($db)?'UNSAFE':'REJECTED';exit;
}
if (($argv[4]??'')==='addon_catalog') {
    require_once $argv[1].'/src/Plans/Addons.php';
    function must($value,string $reason): void {
        if (!$value) throw new RuntimeException($reason);
    }
    $context=['server_id'=>18,'order_id'=>41,'remark'=>'fixture','provider'=>'pasarguard',
        'groups'=>[2,5],'pg_groups_checked'=>[2,5],'identity'=>str_repeat('a',64)];
    $order=['id'=>41,'server_id'=>18,'remark'=>'fixture'];
    $db->begin_transaction();
    foreach (['day'=>'increase_day','volume'=>'increase_plan'] as $kind=>$table) {
        $db->query("INSERT INTO $table(id,volume,price,server_id,group_ids) VALUES
            (1,5,30000,NULL,NULL),(2,50,250000,NULL,NULL),(3,100,450000,18,'[ 5,2,2 ]'),
            (4,5,50000,16,'not-json')");
        $offers=static fn()=>array_column(achbotAddonCatalog($db,$kind,$context),'id','volume');
        must($offers()===[5=>1,50=>2,100=>3],'direct_global_and_normalized_groups');
        $row=$db->query("SELECT * FROM $table WHERE id=2")->fetch_assoc();
        $rev=achbotAddonOfferRevision($kind,$row);
        must($row['scope_hash']===hash('sha256','G'),'initial_generated_global_key');
        $quote=achbotAddonQuote($order,$context,$kind,achbotAddonOfferById($db,$kind,$context,2),250000);
        // The operator touches ONLY real business fields.
        $db->query("UPDATE $table SET volume=51,price=260000,server_id=18,group_ids='[2,5]' WHERE id=2");
        $row=$db->query("SELECT * FROM $table WHERE id=2")->fetch_assoc();
        must($row['scope_hash']===hash('sha256','P:18:2,5'),'direct_edit_key_is_derived');
        must(achbotAddonOfferRevision($kind,$row)!==$rev,'direct_edit_invalidates_only_stale_editor');
        $new=achbotAddonOfferById($db,$kind,$context,2);
        must($new['volume']===51 && $new['price']===260000 && $new['scope_groups']===[2,5],
            'fresh_quote_uses_current_direct_edits');
        $old=json_decode($quote,true,32,JSON_THROW_ON_ERROR);
        must($old['units']===50 && $old['final_price']===250000 &&
            $old['scope_hash']===hash('sha256','G'),'original_quote_unchanged');
        $db->query("UPDATE $table SET group_ids='[5, 2]' WHERE id=2");
        must(achbotAddonOfferById($db,$kind,$context,2)['scope_hash']===$new['scope_hash'],
            'equivalent_group_order_does_not_change_semantic_scope');
        $db->query("INSERT INTO $table(id,volume,price,server_id,group_ids) VALUES
            (5,51,999999,18,'[2,5]'),(6,5,1,18,'broken')");
        must($offers()===[100=>3],'conflict_and_bad_scope_isolate_quantities');
        // Fixing the underlying configuration directly is sufficient.
        $db->query("UPDATE $table SET volume=52 WHERE id=5");
        $db->query("UPDATE $table SET server_id=16 WHERE id=6");
        must($offers()===[5=>1,51=>2,52=>5,100=>3],'direct_edit_restores_only_affected_rows');
        $db->query("UPDATE $table SET server_id=NULL,group_ids=NULL WHERE id=2");
        must($db->query("SELECT scope_hash FROM $table WHERE id=2")->fetch_row()[0]===hash('sha256','G'),
            'direct_scope_removal_recomputes_global');
        // JSON objects are not Group lists even when object keys are numeric.
        $db->query("UPDATE $table SET group_ids='{\"0\":2,\"1\":5}' WHERE id=3");
        must($offers()===[5=>1,51=>2,52=>5],'invalid_object_not_misread_as_group_array');
    }
    $db->rollback();
    echo 'PASS';exit;
}
if (($argv[4]??'')==='settings_menu') {
    set_error_handler(static function($severity,$message){
        if ($severity & (E_WARNING|E_NOTICE|E_USER_WARNING))
            throw new ErrorException($message,0,$severity);
        return true;
    });
    $root=$argv[1];$connection=$db;
    require_once $root.'/tools/source_scan.php';
    require_once $root.'/src/Admin/InstanceContent.php';
    require_once $root.'/src/Finance/PaymentKeyAdmin.php';
    foreach (['achbotBotToggleDefinitions','achbotBotToggleValue','getBotSettingKeys','getGateWaysKeys','achbotMutateBotStates','setSettings'] as $name)
        eval(str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name)));
    $before=(int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM setting')['n'];
    foreach ([false,true] as $configured) {
        if ($configured) $db->query("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{\"cartToCartAutoAcceptState\":\"on\",\"botState\":\"off\"}')");
        foreach (['getBotSettingKeys','getGateWaysKeys'] as $name) {
            $rows=json_decode($name(),true,512,JSON_THROW_ON_ERROR)['inline_keyboard'];
            $buttons=[];
            foreach ($rows as $row) {
                if (!$row) throw new RuntimeException('empty_keyboard_row');
                foreach ($row as $button) {
                    if (isset($button['callback_data'])) {
                        if (strlen($button['callback_data'])>64) throw new RuntimeException('callback_length');
                        $buttons[$button['callback_data']]=$button['text'];
                    }
                }
            }
            foreach (['changeBotchangeProtocolState','changeUpdateConfigLinkState','changeBotcartToCartAutoAcceptState','changeBotcartToCartAutoAcceptType','editcartToCartAutoAcceptTime'] as $old)
                if (isset($buttons[$old])) throw new RuntimeException('retired_settings_button');
            if ($name==='getBotSettingKeys') {
                if ($buttons['changeBotbotState']!==achbotMessage($configured?'legacy_buttons.off':'legacy_buttons.on') ||
                    $buttons['changeBotchangePlanState']!==achbotMessage('legacy_buttons.on'))
                    throw new RuntimeException('bot_settings_current_defaults');
            } else {
                foreach (['walletState','nextpay','zarinpal','giftCardState','cartToCartState','smsApiVerifyState','giftApiVerifyState'] as $field)
                    if ($buttons['changeGateWays'.$field]!==achbotMessage('legacy_buttons.off'))
                        throw new RuntimeException('unconfigured_gateway_enabled');
            }
        }
    }
    if ((int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM setting')['n']!==$before+1)
        throw new RuntimeException('menu_mutated_settings');
    $db->query("DELETE FROM setting WHERE type='BOT_STATES'");
    // Exercise the actual toggle route and writer on the empty document.
    // No real webhook or Telegram requests leave the disposable harness.
    $source=file_get_contents($root.'/bot.php');
    $start=strpos($source,'if(($data=="botSettings"');
    $end=strpos($source,'if(($data=="gateWays_Channels"',$start);
    if ($start===false || $end===false) throw new RuntimeException('settings_route_missing');
    $route=substr($source,$start,$end-$start);
    $admin=$from_id=9001;$message_id=92;$userInfo=['isAdmin'=>1];$callbackId='fixture';$botState=[];
    $GLOBALS['settings_events']=[];
    function answerCallbackQuery(...$args) {$GLOBALS['settings_events'][]='denied';}
    function editText(...$args) {$GLOBALS['settings_events'][]='edited';}
    $data='changeBotchangeProtocolState';eval($route);
    if ($GLOBALS['settings_events']!==['denied'] || setSettings('updateConnectionState','site') ||
        setSettings('switchLocationState','on') || setSettings('cartToCartAutoAcceptState','on') || (int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM setting')['n']!==$before)
        throw new RuntimeException('retired_settings_writer');
    $data='changeBotbotState';eval($route);
    if ($botState!==['botState'=>'off'] || $GLOBALS['settings_events']!==['denied','edited'])
        throw new RuntimeException('first_robot_toggle_does_not_disable');
    eval($route);
    if ($botState!==['botState'=>'on'] || $GLOBALS['settings_events']!==['denied','edited','edited'])
        throw new RuntimeException('second_robot_toggle_does_not_enable');
    $db->query("DELETE FROM setting WHERE type='BOT_STATES'");
    echo 'PASS';exit;
}
achbotCheckoutRequireSchema($db);
achbotProviderRequireSchema($db);
foreach (['achbotWalletLedgerReady','achbotPaymentEvidenceSchemaReady','achbotServiceDeliverySchemaReady',
    'achbotFollowupSchemaReady','achbotServiceMutationSchemaReady','achbotAddonSchema','achbotDiscountStorageReady'] as $check) {
    if (!$check($db)) throw new RuntimeException($check);
}
echo 'PASS';
'''

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-disposable',action='store_true',required=True)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    checks=[]
    with owned.owned_database() as (work,env):
        cli=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),
             '-uroot','--default-character-set=utf8mb4','--batch','--skip-column-names']
        def sql(db,q):
            result=subprocess.run(cli+([db] if db else []),input=q,encoding='utf-8',env=env,
                capture_output=True,timeout=30)
            if result.returncode:
                raise RuntimeError('Isolated schema SQL failed: '+result.stderr[:600])
            return result.stdout.strip()
        sql(None,'CREATE DATABASE fresh_single CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
        sql('fresh_single',(ROOT/'database/current-schema.sql').read_text())
        new=set(sql('fresh_single','SHOW TABLES').splitlines())
        expected={'broadcast_automations','broadcast_automation_members','broadcast_ad_entries','broadcast_ad_attributions','promotion_admin_drafts', 'customer_segments', 'broadcast_recipients', 'broadcast_history_cleanup', 'add_link', 'bc_jobs', 'bc_messages', 'chats', 'chats_info', 'discounts', 'discount_redemptions', 'discount_allowance_adjustments', 'gift_list', 'increase_day', 'increase_order', 'increase_plan', 'needed_sofwares', 'orders_list', 'payment_attempts', 'payment_delivery_attempts', 'payment_delivery_intents', 'payment_delivery_parts', 'payment_followup_attempts', 'payment_followup_intents', 'payment_message_refs', 'payment_transactions', 'pays', 'referral_awards', 'send_list', 'server_categories', 'server_config', 'server_info', 'server_plans', 'service_effects', 'service_mutations', 'service_operations', 'service_plan_changes', 'setting', 'users', 'wallet_adjustments', 'wallet_entries'}
        assert new==expected and not (new & RETIRED),(new-expected,expected-new)
        assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE()")=='598'
        assert sql('fresh_single',"SELECT COUNT(*) FROM (SELECT TABLE_NAME,INDEX_NAME FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() GROUP BY TABLE_NAME,INDEX_NAME) AS indexes")=='176'
        assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=DATABASE() AND CONSTRAINT_TYPE='CHECK'")=='51'
        assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.REFERENTIAL_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=DATABASE()")=='38'
        checks.append('current_schema_structure_counts')
        checks.append('exact_current_table_set')
        db='fresh_single'
        assert sql(db,"SELECT COLUMN_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND ((TABLE_NAME='bc_jobs' AND COLUMN_NAME='offset') OR (TABLE_NAME='bc_messages' AND COLUMN_NAME='id')) ORDER BY TABLE_NAME").splitlines()==['bigint(20) unsigned']*2
        assert sql(db,"SELECT COLUMN_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND ((TABLE_NAME='send_list' AND COLUMN_NAME='offset') OR (TABLE_NAME='users' AND COLUMN_NAME='id')) ORDER BY TABLE_NAME").splitlines()==['int(11)']*2
        checks.append('message_action_cursor_matches_full_unsigned_message_identity')
        for table in sorted(new):
            assert sql('fresh_single','SELECT COUNT(*) FROM `'+table+'`')=='0',table
            checks.append('empty:'+table)
        assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='service_operations' AND COLUMN_NAME='historical_pay_id'")=='0'
        assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='payment_followup_attempts' AND COLUMN_NAME IN ('ack_chat_id','ack_message_id')")=='2'
        assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=DATABASE() AND TABLE_NAME='payment_followup_attempts' AND CONSTRAINT_NAME='ck_followup_attempt_ack_identity'")=='1'
        checks.append('followup_attempt_identity_schema')

        assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='userid' AND NON_UNIQUE=0")!='0'
        checks+=['no_historical_funding_column','unique_wallet_owner']
        retired_columns=['review_notified_at', 'evidence_review_claim_token', 'evidence_review_claimed_at', 'evidence_report_digest', 'evidence_fulfillment_state', 'evidence_fulfillment_payload','review_archived_at','review_archived_by','evidence_invoice_chat_id','evidence_invoice_message_id','evidence_invoice_digest']
        for column in retired_columns:
            assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='payment_attempts' AND COLUMN_NAME='"+column+"'")== '0',column
            checks.append('retired_payment_column:'+column)
        for table,columns in {
            'gift_list':['server_offset'],
            'server_categories':['server_id','step'],
            'server_config':['port_type','reality','ip','sni','header_type','request_header','response_header','security','tlsSettings'],
            'server_plans':['dest','serverNames','spiderX','limitip','rahgozar','flow','custom_path','custom_port','custom_sni','fileid','acount','protocol','type','pic','step'],
        }.items():
            for column in columns:
                assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='"+table+"' AND COLUMN_NAME='"+column+"'")=='0',(table,column)
                checks.append('retired_native_column:'+table+'.'+column)
        for column in ('pay_row_id','attempt_id','pay_type','pay_fingerprint'):
            assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='payment_delivery_intents' AND COLUMN_NAME='"+column+"'")=='0'
            checks.append('retired_delivery_column:'+column)
        for table,columns in [('payment_delivery_intents',['part_count','order_id']),
                              ('payment_delivery_attempts',['part_no','claim_state'])]:
            for column in columns:
                assert sql('fresh_single',"SELECT IS_NULLABLE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='"+table+"' AND COLUMN_NAME='"+column+"'")=='NO'
                checks.append('required_delivery_column:'+table+'.'+column)
        for column in ('ack_chat_id','ack_message_id'):
            assert sql('fresh_single',"SELECT IS_NULLABLE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='payment_delivery_attempts' AND COLUMN_NAME='"+column+"'")=='YES'
            checks.append('historical_delivery_identity_nullable:'+column)
        path=work/'fresh.php';path.write_text(PHP)
        for mode in ('strict','off'):
            p=subprocess.run(['php',str(path),str(ROOT),str(work/'mysql.sock'),mode],
                env=env,capture_output=True,text=True,timeout=20)
            assert p.returncode==0 and p.stdout=='PASS' and not p.stderr,(p.stdout,p.stderr)
            checks.append(mode+':current_schema_gates')
            p=subprocess.run(['php',str(path),str(ROOT),str(work/'mysql.sock'),mode,'settings_menu'],
                env=env,capture_output=True,text=True,timeout=20)
            assert p.returncode==0 and p.stdout=='PASS' and not p.stderr,(p.stdout,p.stderr)
            checks.append(mode+':fresh_and_partial_settings_menus_and_current_toggle_routes')
            p=subprocess.run(['php',str(path),str(ROOT),str(work/'mysql.sock'),mode,'addon_catalog'],
                env=env,capture_output=True,text=True,timeout=20)
            assert p.returncode==0 and p.stdout=='PASS',(p.stdout,p.stderr)
            diagnostics=[json.loads(line[len('[AChBot] '):]) for line in p.stderr.splitlines() if line.startswith('[AChBot] ')]
            assert len(diagnostics)==6 and all(x['event']=='achbot.addon.catalog_deferred' for x in diagnostics),p.stderr
            assert {x['reason'] for x in diagnostics}=={'addon_catalog_ambiguous','addon_scope_groups_invalid'},diagnostics
            checks.append(mode+':direct_addon_business_edits_generated_scope_and_conflict_isolation')
        # Rehearse the exact additive operator plan on the actual previous
        # Stable schema. No legacy executor or production data is loaded.
        from discount_251_schema_plan import statements
        old_schema=subprocess.check_output(['git','show','1f9d8282920b51669e05ba48d09a3440cad18c52:database/current-schema.sql'],cwd=ROOT,text=True)
        old_db='discount_upgrade_fixture'
        sql(None,'CREATE DATABASE '+old_db+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
        sql(old_db,old_schema)
        sql(old_db,"INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,can_use,used_by) VALUES (10,'fixture-old','percent',25,0,3,1,'[1001,1002]'),(11,'fixture-old','amount',50,0,-1,-1,NULL)")
        def original_rule_rows():
            return sql(old_db,"SELECT id,hash_id,type,amount,expire_date,expire_count,can_use,used_by FROM discounts ORDER BY id")
        before=original_rule_rows()
        # A boolean-only draft is intentionally not guessed or recounted.
        sql(old_db,"INSERT INTO pays(id,hash_id,user_id,type,price,request_date,state,checkout_draft_context) VALUES (81,'old-draft',1001,'BUY_SUB',75,1700000000,'pending','{\"version\":1,\"discount_applied\":true}')")
        before_draft=sql(old_db,"SELECT id,hash_id,price,state,checkout_draft_context FROM pays WHERE id=81")
        for statement in statements():sql(old_db,statement)
        assert original_rule_rows()==before
        assert sql(old_db,"SELECT id,hash_id,price,state,checkout_draft_context FROM pays WHERE id=81")==before_draft
        assert sql(old_db,"SELECT COUNT(*) FROM discount_redemptions")=='0'
        assert sql(old_db,"SELECT COUNT(*) FROM discount_allowance_adjustments")=='0'
        sql(None,'CREATE DATABASE discount_reference CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
        sql('discount_reference',subprocess.check_output(['git','show','a29efb2fecf6d5f46ad9b3d79996cab94e0478e1:database/current-schema.sql'],cwd=ROOT,text=True))
        for table in ('discounts','discount_redemptions','discount_allowance_adjustments'):
            fresh=sql('discount_reference','SHOW CREATE TABLE '+table).split(' ENGINE=')[0]
            migrated=sql(old_db,'SHOW CREATE TABLE '+table).split(' ENGINE=')[0]
            # Column ordering is not a contract; the operator addition is
            # appended after the existing last rule field.
            assert fresh==migrated,(table,fresh,migrated)
        checks.append('discount_additive_upgrade_preserves_legacy_rows_and_drafts')
        # Normalize both previously deployed shapes. Use the exact prior
        # tagged schemas and the actual different database default, without
        # exporting any production data. Verify byte identity and metadata.
        import re
        from storage_collation_plan import statements as collation_statements
        def table_definitions(database):
            return {table:re.sub(r" AUTO_INCREMENT=\d+",'',sql(database,"SHOW CREATE TABLE "+table))
                    for table in sql(database,'SHOW TABLES').splitlines()}
        stable_schema=subprocess.check_output(['git','show','a29efb2fecf6d5f46ad9b3d79996cab94e0478e1:database/current-schema.sql'],cwd=ROOT,text=True)
        sql(None,'CREATE DATABASE stable_reference CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
        sql('stable_reference',stable_schema)
        canonical=table_definitions('stable_reference')
        assert sql('fresh_single',"SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_COLLATION<>'utf8mb4_unicode_ci'")=='0'
        assert sql('fresh_single',"SELECT COLLATION_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='add_link' AND COLUMN_NAME='token'")=='utf8mb4_bin'
        for tag,source in [('v0125',old_schema),('v0126',subprocess.check_output(['git','show','cd5914368bba43e85df824595677f733e2fbd92a:database/current-schema.sql'],cwd=ROOT,text=True))]:
            legacy='collation_'+tag
            sql(None,'CREATE DATABASE '+legacy+' CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci')
            sql(legacy,source)
            sql(legacy,"INSERT INTO add_link(id,remark,token,added_by) VALUES (1,'کاربر😀','AbC',42),(2,'کاربر😀','abc',42),(3,'Straße','opaque-é',43)")
            sql(legacy,"INSERT INTO bc_jobs(id,broadcast_id,action,new_text,new_html) VALUES (1,19,'edit','متن فارسی😀','<b>نمونه</b>'),(2,19,'pin',NULL,NULL)")
            sql(legacy,"INSERT INTO bc_messages(id,broadcast_id,userid,message_id) VALUES (1,19,42,88),(2,19,43,89)")
            def rows_bytes():
                return [sql(legacy,q) for q in (
                    "SELECT id,HEX(remark),HEX(token),added_by,created_at FROM add_link ORDER BY id",
                    "SELECT id,broadcast_id,action,HEX(new_text),HEX(new_html),state,created_at,updated_at FROM bc_jobs ORDER BY id",
                    "SELECT * FROM bc_messages ORDER BY id",
                )]
            before_bytes=rows_bytes()
            # Verify the source fixtures contain the intended UTF-8 bytes,
            # not merely that a misdecoded client string survives conversion.
            assert sql(legacy,"SELECT HEX(remark) FROM add_link WHERE id=1")=='کاربر😀'.encode('utf-8').hex().upper()
            assert sql(legacy,"SELECT HEX(new_text) FROM bc_jobs WHERE id=1")=='متن فارسی😀'.encode('utf-8').hex().upper()
            before_unchanged=table_definitions(legacy)
            if tag=='v0125':
                for statement in statements():sql(legacy,statement)
            for statement in collation_statements(legacy):sql(legacy,statement)
            assert rows_bytes()==before_bytes
            assert sql(legacy,"SELECT DEFAULT_COLLATION_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=DATABASE()")=='utf8mb4_unicode_ci'
            assert sql(legacy,"SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_COLLATION<>'utf8mb4_unicode_ci'")=='0'
            assert sql(legacy,"SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND COLLATION_NAME='utf8mb4_general_ci'")=='0'
            assert sql(legacy,"SELECT COUNT(*) FROM add_link WHERE added_by=42 AND BINARY token=BINARY 'AbC'")=='1'
            assert sql(legacy,"SELECT COUNT(*) FROM add_link WHERE added_by=42 AND token='AbC'")=='1'
            assert sql(legacy,"SELECT COUNT(*) FROM bc_jobs WHERE action='EDIT'")=='1'
            actual=table_definitions(legacy)
            assert actual==canonical,[(name,actual[name],canonical[name]) for name in actual if actual[name]!=canonical[name]]
            for name in before_unchanged:
                if name not in ('add_link','bc_jobs','bc_messages','discounts') or (name=='discounts' and tag=='v0126'):
                    assert before_unchanged[name]==actual[name],name
            checks.append('collation_normalization_preserves_'+tag+'_bytes_and_exact_schema')
        # New additive transition rehearsed separately from the actual
        # deployed Stable, preserving every old broadcast and coupon value.
        from promotion_252_schema_plan import statements as promotion_statements
        upgrade='promotion_upgrade_fixture'
        sql(None,'CREATE DATABASE '+upgrade+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
        sql(upgrade,stable_schema)
        sql(upgrade,"INSERT INTO send_list(id,type,state,`offset`,title,text,text_html,target_group) VALUES "
            "(81,'text',2,77,'ارسال فعال','متن','متن','has'),"
            "(82,'text',3,91,'ارسال تمام','نمونه','نمونه','all'),"
            "(83,'draft',0,0,'پیش‌نویس','','', 'agents')")
        sql(upgrade,"INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,can_use,used_by) VALUES (90,'existing-code','percent',25,0,3,1,'[1001]')")
        sql(upgrade,"INSERT INTO users(userid,name,username,refcode,date,wallet) VALUES (1001,'fixture','fixture','fixture','1700000000',12345)")
        # Actual historical service-bound redemptions, including active holds
        # and terminal evidence, must survive the primary-key transition.
        for op in range(101,105):
            payload=json.dumps({'request':{'order_id':0,'server_id':2}})
            import hashlib
            sql(upgrade,f"INSERT INTO service_operations(id,command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at) VALUES ({op},'checkout','fixture-{op}',1,1001,'BUY','{payload}','{hashlib.sha256(payload.encode()).hexdigest()}',0,'cancelled',NOW(6),NOW(6))")
        sql(upgrade,"INSERT INTO discount_redemptions(discount_id,service_operation_id,userid,state,held_at,consumed_at,released_at,restored_at,terminal_reason) VALUES "
            "(90,101,1001,'held','2026-01-01',NULL,NULL,NULL,NULL),"
            "(90,102,1001,'consumed','2026-01-01','2026-01-02',NULL,NULL,NULL),"
            "(90,103,1001,'released','2026-01-01',NULL,'2026-01-03',NULL,'unfunded'),"
            "(90,104,1001,'restored','2026-01-01','2026-01-02',NULL,'2026-01-04','verified_refund')")
        old_rows=lambda database=upgrade:[sql(database,q) for q in (
            "SELECT id,type,state,`offset`,HEX(title),HEX(text),HEX(text_html),target_group FROM send_list ORDER BY id",
            "SELECT id,userid,HEX(name),HEX(username),HEX(refcode),date,wallet FROM users ORDER BY id",
            "SELECT id,hash_id,type,amount,expire_date,expire_count,used_by,can_use,audience_type,audience_user_id,target_type,target_id,min_price,max_discount,is_active,archived_at,admin_state_token FROM discounts ORDER BY id",
            "SELECT discount_id,service_operation_id,userid,state,held_at,consumed_at,released_at,restored_at,terminal_reason FROM discount_redemptions ORDER BY service_operation_id",
            "SELECT id,command_kind,command_ref,user_row_id,userid,quote_sha256,stage FROM service_operations ORDER BY id")]
        before=old_rows()
        for stmt in promotion_statements():sql(upgrade,stmt)
        assert old_rows()==before
        assert sql(upgrade,"SELECT COUNT(*) FROM discount_redemptions WHERE id>0 AND wallet_pay_id IS NULL AND gift_message_id IS NULL AND wallet_owner_row_id IS NULL AND wallet_facts IS NULL AND wallet_entry_id IS NULL")=='4'
        assert sql(upgrade,"SELECT COUNT(DISTINCT id) FROM discount_redemptions")=='4'
        assert sql(upgrade,"SELECT COUNT(*) FROM information_schema.REFERENTIAL_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=DATABASE() AND TABLE_NAME='discount_redemptions'")=='4'
        assert sql(upgrade,"SELECT COUNT(*) FROM send_list WHERE audience_snapshot IS NULL AND audience_frozen_at IS NULL AND confirmed_by IS NULL")=='3'
        assert sql(upgrade,"SELECT COUNT(*) FROM users WHERE marketing_consent IS NULL AND marketing_revision=0 AND marketing_changed_at IS NULL")=='1'
        assert sql(upgrade,"SELECT COUNT(*) FROM send_list WHERE delivery_purpose IS NULL")=='3'
        assert sql(upgrade,"SELECT COUNT(*) FROM customer_segments")=='0'
        assert sql(upgrade,"SELECT COUNT(*) FROM promotion_admin_drafts")=='0'
        assert sql(upgrade,"SELECT COUNT(*) FROM broadcast_recipients")=='0'
        assert sql(upgrade,"SELECT COUNT(*) FROM broadcast_history_cleanup")=='0'
        for table in ('broadcast_automations','broadcast_automation_members','broadcast_ad_entries','broadcast_ad_attributions'):
            assert sql(upgrade,f"SELECT COUNT(*) FROM {table}")=='0'
        assert sql(upgrade,"SELECT COUNT(*) FROM send_list WHERE history_summary IS NULL AND draft_revision IS NULL AND draft_create_key IS NULL AND edit_automation_id IS NULL")=='3'
        assert table_definitions(upgrade)==table_definitions('fresh_single')
        checks.append('promotion_additive_upgrade_preserves_original_broadcast_and_coupon_evidence')
        restored='promotion_restore_fixture'
        snapshot=subprocess.run(['mariadb-dump','--no-defaults','--protocol=SOCKET',
            '--socket='+str(work/'mysql.sock'),'-uroot','--single-transaction',
            '--skip-lock-tables','--default-character-set=utf8mb4',upgrade],
            env=env,capture_output=True,encoding='utf-8',timeout=30,check=True).stdout
        sql(None,'CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
        sql(restored,snapshot)
        assert old_rows(restored)==before
        assert sql(restored,'SELECT * FROM discount_redemptions ORDER BY id')==sql(upgrade,'SELECT * FROM discount_redemptions ORDER BY id')
        assert table_definitions(restored)==table_definitions(upgrade)
        checks.append('promotion_populated_migration_dump_restore_exact')
        rc='promotion_rc1_preference_fixture'
        rc_schema=subprocess.check_output(['git','show',
            'b5d82af84f883e0feb4c636d3b34864e2a542b20:database/current-schema.sql'],
            cwd=ROOT,text=True)
        sql(None,'CREATE DATABASE '+rc+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
        sql(rc,rc_schema)
        sql(rc,"INSERT INTO users(userid,name,username,refcode,date,wallet,marketing_consent,marketing_revision,marketing_changed_at) VALUES "
            "(1001,'Default','fixture','0','1700000000',12345,NULL,0,NULL),"
            "(1002,'Opted out','fixture','0','1700000000',900,0,1,'2026-01-01'),"
            "(1003,'Opted in','fixture','0','1700000000',800,1,1,'2026-01-02')")
        original="SELECT userid,wallet,marketing_consent,marketing_revision,marketing_changed_at FROM users ORDER BY userid"
        rc_before=sql(rc,original)
        for stmt in promotion_statements(from_rc1=True):sql(rc,stmt)
        assert sql(rc,original)==rc_before
        assert sql(rc,"SELECT COUNT(*) FROM users WHERE marketing_reenabled_by IS NULL")=='3'
        assert table_definitions(rc)==table_definitions('fresh_single')
        checks.append('installed_rc1_preference_addition_preserves_customer_choice_and_wallet')




        for name,drop,restore in (
            ('discount_adjustment_unique','ALTER TABLE discount_allowance_adjustments DROP INDEX uq_discount_allowance_source','ALTER TABLE discount_allowance_adjustments ADD UNIQUE INDEX uq_discount_allowance_source(source_ref)'),
            ('discount_adjustment_input_unique','ALTER TABLE discount_allowance_adjustments DROP INDEX uq_discount_allowance_input','ALTER TABLE discount_allowance_adjustments ADD UNIQUE INDEX uq_discount_allowance_input(input_ref)'),
            ('discount_redemption_check','ALTER TABLE discount_redemptions DROP CONSTRAINT ck_discount_redemption_state',None),
        ):
            sql('fresh_single',drop)
            for mode in ('strict','off'):
                p=subprocess.run(['php',str(path),str(ROOT),str(work/'mysql.sock'),mode,'discount_contract'],
                    env=env,capture_output=True,text=True,timeout=20)
                assert p.returncode==0 and p.stdout=='REJECTED' and not p.stderr,(p.stdout,p.stderr)
                checks.append(mode+':missing_'+name+'_denied')
            if restore:sql('fresh_single',restore)
        for table,key,columns in (
            ('payment_delivery_intents','uq_delivery_effect','effect_id'),
            ('payment_delivery_intents','uq_delivery_service_ordinal','service_operation_id,ordinal'),
            ('payment_delivery_attempts','uq_delivery_attempt_no','intent_id,attempt_no'),
            ('payment_delivery_attempts','uq_delivery_dispatch_token','dispatch_token'),
        ):
            sql('fresh_single',f'ALTER TABLE {table} ADD INDEX fixture_fk ({columns}); ALTER TABLE {table} DROP INDEX {key}')
            for mode in ('strict','off'):
                p=subprocess.run(['php',str(path),str(ROOT),str(work/'mysql.sock'),mode,'missing_delivery_contract'],
                    env=env,capture_output=True,text=True,timeout=20)
                assert p.returncode==0 and p.stdout=='REJECTED' and not p.stderr,(p.stdout,p.stderr)
                checks.append(mode+':missing_'+key+'_denied')
            sql('fresh_single',f'ALTER TABLE {table} ADD UNIQUE INDEX {key} ({columns}); ALTER TABLE {table} DROP INDEX fixture_fk')
        sql('fresh_single','ALTER TABLE payment_delivery_intents DROP CONSTRAINT ck_delivery_source_v2')
        for mode in ('strict','off'):
            p=subprocess.run(['php',str(path),str(ROOT),str(work/'mysql.sock'),mode,'missing_delivery_contract'],
                env=env,capture_output=True,text=True,timeout=20)
            assert p.returncode==0 and p.stdout=='REJECTED' and not p.stderr,(p.stdout,p.stderr)
            checks.append(mode+':missing_delivery_source_constraint_denied')
        for table,key,columns in (
            ('payment_followup_intents','uq_followup_wallet_key','wallet_entry_id,intent_key'),
            ('payment_followup_intents','uq_followup_operational_key','operational_ref,intent_key'),
            ('payment_followup_attempts','uq_followup_attempt_no','intent_id,attempt_no'),
        ):
            sql('fresh_single',f'ALTER TABLE {table} ADD INDEX fixture_fk ({columns}); ALTER TABLE {table} DROP INDEX {key}')
            for mode in ('strict','off'):
                p=subprocess.run(['php',str(path),str(ROOT),str(work/'mysql.sock'),mode,'missing_followup_index'],
                    env=env,capture_output=True,text=True,timeout=20)
                assert p.returncode==0 and p.stdout=='REJECTED' and not p.stderr,(p.stdout,p.stderr)
                checks.append(mode+':missing_'+key+'_denied')
            sql('fresh_single',f'ALTER TABLE {table} ADD UNIQUE INDEX {key} ({columns}); ALTER TABLE {table} DROP INDEX fixture_fk')
        sql('fresh_single','ALTER TABLE payment_followup_attempts DROP CONSTRAINT ck_followup_attempt_wire')
        for mode in ('strict','off'):
            p=subprocess.run(['php',str(path),str(ROOT),str(work/'mysql.sock'),mode,'missing_followup_index'],
                env=env,capture_output=True,text=True,timeout=20)
            assert p.returncode==0 and p.stdout=='REJECTED' and not p.stderr,(p.stdout,p.stderr)
            checks.append(mode+':missing_followup_wire_constraint_denied')
        sql('fresh_single','ALTER TABLE payment_followup_attempts DROP CONSTRAINT ck_followup_attempt_ack_identity')
        for mode in ('strict','off'):
            p=subprocess.run(['php',str(path),str(ROOT),str(work/'mysql.sock'),mode,'missing_followup_index'],
                env=env,capture_output=True,text=True,timeout=20)
            assert p.returncode==0 and p.stdout=='REJECTED' and not p.stderr,(p.stdout,p.stderr)
            checks.append(mode+':missing_followup_ack_constraint_denied')
        sql('fresh_single','ALTER TABLE payment_followup_attempts DROP COLUMN ack_message_id')
        for mode in ('strict','off'):
            p=subprocess.run(['php',str(path),str(ROOT),str(work/'mysql.sock'),mode,'missing_followup_index'],
                env=env,capture_output=True,text=True,timeout=20)
            assert p.returncode==0 and p.stdout=='REJECTED' and not p.stderr,(p.stdout,p.stderr)
            checks.append(mode+':missing_followup_ack_column_denied')
    result=dict(complete=True,status='PASS',cases=len(checks),tables=len(new),
                checks=checks,external_requests=0)
    if args.report:args.report.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
if __name__=='__main__':main()
