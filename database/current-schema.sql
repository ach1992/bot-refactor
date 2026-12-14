-- AChBot Wallet-first: complete EMPTY schema for first installation.
-- Use once in a dedicated empty database. Contains no tenant data, automatic upgrade or cleanup.
-- Based on the reviewed schema sequence through 034; five unused historical tables omitted.
/*M!999999\- enable the sandbox mode */
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*M!100616 SET @OLD_NOTE_VERBOSITY=@@NOTE_VERBOSITY, NOTE_VERBOSITY=0 */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `add_link` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `remark` varchar(100) NOT NULL,
  `token` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `added_by` bigint(20) NOT NULL,
  `created_at` datetime DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `added_by_idx` (`added_by`),
  KEY `remark_idx` (`remark`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `bc_jobs` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `broadcast_id` int(11) NOT NULL,
  `action` enum('pin','unpin','delete','edit') NOT NULL,
  `new_text` text DEFAULT NULL,
  `new_html` mediumtext DEFAULT NULL,
  `ok_cnt` int(11) NOT NULL DEFAULT 0,
  `fail_cnt` int(11) NOT NULL DEFAULT 0,
  `offset` bigint(20) unsigned NOT NULL DEFAULT 0,
  `state` tinyint(4) NOT NULL DEFAULT 1,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `updated_at` datetime DEFAULT NULL,
  `replacement_markup` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `unknown_markup_cnt` int(11) NOT NULL DEFAULT 0,
  `body_source_action_id` int(11) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_state` (`state`),
  KEY `idx_broadcast_action` (`broadcast_id`,`action`),
  KEY `idx_bc_state_updated_id` (`state`,`updated_at`,`id`),
  KEY `idx_bc_body_source` (`body_source_action_id`),
  CONSTRAINT `fk_bc_body_source` FOREIGN KEY (`body_source_action_id`) REFERENCES `bc_jobs` (`id`),
  CONSTRAINT `ck_bc_body_source` CHECK (`body_source_action_id` IS NULL OR (`state`=3 AND `action`='edit' AND `new_text` IS NULL AND `new_html` IS NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `bc_messages` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `broadcast_id` int(11) NOT NULL,
  `userid` bigint(20) NOT NULL,
  `message_id` int(11) NOT NULL,
  `pinned` tinyint(1) NOT NULL DEFAULT 0,
  `pin_uncertain` tinyint(1) NOT NULL DEFAULT 0,
  `deleted` tinyint(1) NOT NULL DEFAULT 0,
  `sent_at` datetime NOT NULL DEFAULT current_timestamp(),
  `pinned_at` datetime DEFAULT NULL,
  `deleted_at` datetime DEFAULT NULL,
  `reply_markup` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uniq_broadcast_user` (`broadcast_id`,`userid`),
  KEY `idx_broadcast` (`broadcast_id`),
  KEY `idx_userid` (`userid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `chats` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `user_id` bigint(20) NOT NULL,
  `create_date` int(11) NOT NULL,
  `title` varchar(1000) NOT NULL,
  `category` varchar(1000) NOT NULL,
  `state` int(11) NOT NULL,
  `rate` int(11) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_ticket_owner_queue` (`user_id`,`state`,`create_date`,`id`),
  KEY `idx_ticket_staff_queue` (`state`,`create_date`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `chats_info` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `chat_id` int(11) NOT NULL,
  `sent_date` int(11) NOT NULL,
  `msg_type` varchar(50) DEFAULT NULL,
  `text` text NOT NULL,
  `source_chat_id` bigint(20) DEFAULT NULL,
  `source_message_id` bigint(20) unsigned DEFAULT NULL,
  `content_kind` varchar(8) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_ticket_message_source` (`source_chat_id`,`source_message_id`),
  KEY `idx_ticket_history` (`chat_id`,`sent_date`,`id`),
  CONSTRAINT `ck_ticket_message_source` CHECK (`source_chat_id` is null and `source_message_id` is null and `content_kind` is null or `source_chat_id` is not null and `source_chat_id` > 0 and `source_message_id` is not null and `source_message_id` > 0 and `content_kind` is not null and `content_kind` in ('text','photo'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `customer_segments` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `title` varchar(255) NOT NULL,
  `definition` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `revision` char(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `archived_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_segment_active` (`archived_at`,`id`),
  CONSTRAINT `ck_segment_definition_json` CHECK (json_valid(`definition`))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `promotion_admin_drafts` (
  `draft_key` char(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `revision` char(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `actor` bigint(20) NOT NULL,
  `actor_row_id` int(11) NOT NULL,
  `mode` varchar(10) NOT NULL,
  `subject_id` int(11) DEFAULT NULL,
  `state` varchar(12) NOT NULL DEFAULT 'open',
  `payload` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `result_id` int(11) DEFAULT NULL,
  `completion_token` char(24) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `completion_action` varchar(8) DEFAULT NULL,
  `updated_at` datetime(6) NOT NULL DEFAULT current_timestamp(6),
  PRIMARY KEY (`draft_key`),
  KEY `idx_promotion_drafts_actor` (`actor_row_id`,`state`,`updated_at`,`draft_key`),
  CONSTRAINT `ck_promotion_drafts_identity` CHECK (`actor`>0 AND `actor_row_id`>0 AND `mode` IN ('campaign','coupon','segment','gift','topup','reward','broadcast') AND (`subject_id` IS NULL OR `subject_id`>0)),
  CONSTRAINT `ck_promotion_drafts_state` CHECK ((`state`='open' AND `payload` IS NOT NULL AND json_valid(`payload`) AND `result_id` IS NULL AND `completion_token` IS NULL AND `completion_action` IS NULL) OR (`state`='discarded' AND `payload` IS NULL AND `result_id` IS NULL AND `completion_token` IS NULL AND `completion_action` IS NULL) OR (`state`='applied' AND `payload` IS NULL AND `result_id` IS NOT NULL AND `result_id`>0 AND `completion_token` IS NOT NULL AND `completion_action` IS NOT NULL AND `completion_action` IN ('apply','activate')))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE `discounts` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `hash_id` varchar(100) NOT NULL,
  `type` varchar(10) NOT NULL,
  `amount` int(11) NOT NULL,
  `expire_date` int(11) NOT NULL,
  `expire_count` int(11) NOT NULL,
  `used_by` text DEFAULT NULL,
  `can_use` int(11) NOT NULL DEFAULT 1,
  `audience_type` varchar(32) NOT NULL DEFAULT 'all',
  `audience_user_id` bigint(20) DEFAULT NULL,
  `target_type` varchar(32) NOT NULL DEFAULT 'all',
  `target_id` int(11) DEFAULT NULL,
  `min_price` int(11) NOT NULL DEFAULT 0,
  `max_discount` int(11) DEFAULT NULL,
  `is_active` tinyint(1) NOT NULL DEFAULT 1,
  `archived_at` datetime(6) DEFAULT NULL,
  `admin_state_token` char(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT '0000000000000000',
  `rule_mode` varchar(10) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT 'coupon',
  `title` varchar(255) DEFAULT NULL,
  `rule_config` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `starts_at` bigint(20) unsigned NOT NULL DEFAULT 0,
  `ends_at` bigint(20) unsigned DEFAULT NULL,
  `priority` int(11) NOT NULL DEFAULT 0,
  `enabled_at` datetime(6) DEFAULT NULL,
  `ended_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_discount_code` (`hash_id`),
  KEY `idx_discount_mode_active` (`rule_mode`,`is_active`,`archived_at`,`id`),
  CONSTRAINT `ck_discount_mode` CHECK (`rule_mode` IN ('coupon','campaign','gift','topup','reward')),
  CONSTRAINT `ck_discount_rule_config` CHECK (`rule_config` IS NULL OR json_valid(`rule_config`)),
  CONSTRAINT `ck_discount_schedule` CHECK (`ends_at` IS NULL OR `ends_at`>`starts_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `gift_list` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `server_id` int(11) NOT NULL,
  `volume` int(11) NOT NULL,
  `day` int(11) NOT NULL,
  `offset` int(11) DEFAULT 0,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `increase_day` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `volume` float NOT NULL,
  `price` int(11) NOT NULL,
  `server_id` int(11) DEFAULT NULL,
  `group_ids` text CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `scope_hash` char(64) CHARACTER SET ascii COLLATE ascii_bin GENERATED ALWAYS AS (sha2(case when `server_id` is null and `group_ids` is null then 'G' when `server_id` is null or `server_id` <= 0 then NULL when `group_ids` is null then concat('S:',`server_id`) when json_valid(`group_ids`) then concat('P:',`server_id`,':',trim(both ']' from trim(both '[' from json_compact(`group_ids`)))) else NULL end,256)) STORED,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_addon_day_units_scope` (`volume`,`scope_hash`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `increase_order` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `userid` varchar(30) NOT NULL,
  `server_id` int(11) NOT NULL,
  `remark` varchar(100) NOT NULL,
  `amount` int(11) NOT NULL,
  `date` varchar(30) NOT NULL,
  `volume` int(11) DEFAULT NULL,
  `day` int(11) DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `increase_plan` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `volume` float NOT NULL,
  `price` int(11) NOT NULL,
  `server_id` int(11) DEFAULT NULL,
  `group_ids` text CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `scope_hash` char(64) CHARACTER SET ascii COLLATE ascii_bin GENERATED ALWAYS AS (sha2(case when `server_id` is null and `group_ids` is null then 'G' when `server_id` is null or `server_id` <= 0 then NULL when `group_ids` is null then concat('S:',`server_id`) when json_valid(`group_ids`) then concat('P:',`server_id`,':',trim(both ']' from trim(both '[' from json_compact(`group_ids`)))) else NULL end,256)) STORED,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_addon_volume_units_scope` (`volume`,`scope_hash`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `needed_sofwares` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `title` varchar(100) NOT NULL,
  `link` varchar(250) NOT NULL,
  `status` int(11) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `orders_list` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `userid` bigint(20) NOT NULL,
  `token` varchar(1000) NOT NULL,
  `fileid` int(11) NOT NULL,
  `server_id` int(11) NOT NULL,
  `remark` varchar(100) NOT NULL,
  `uuid` varchar(200) DEFAULT NULL,
  `expire_date` int(11) NOT NULL,
  `link` text NOT NULL,
  `amount` int(11) NOT NULL,
  `status` int(11) NOT NULL,
  `date` varchar(50) NOT NULL,
  `notif` int(11) NOT NULL DEFAULT 0,
  `agent_bought` int(11) NOT NULL DEFAULT 0,
  `autoRenew` varchar(10) DEFAULT 'off',
  `provider_effect_id` bigint(20) unsigned DEFAULT NULL,
  `provider_remote_user_id` bigint(20) unsigned DEFAULT NULL,
  `provider_remote_created_at` varchar(40) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `auto_renew_since_us` bigint(20) unsigned DEFAULT NULL,
  `auto_renew_start_known` tinyint(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`),
  KEY `idx_remark_userid` (`remark`,`userid`),
  KEY `idx_orders_status_notif` (`status`,`notif`),
  KEY `idx_orders_userid_v1` (`userid`),
  KEY `idx_order_provider_effect` (`provider_effect_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `payment_attempts` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `pay_row_id` int(11) NOT NULL,
  `provider` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `provider_reference` varchar(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `payment_id` varchar(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `checkout_url` varchar(2048) DEFAULT NULL,
  `quote_amount` decimal(24,8) NOT NULL,
  `quote_currency` varchar(16) NOT NULL,
  `settlement_currency` varchar(32) DEFAULT NULL,
  `minimum_settlement_amount` decimal(24,8) NOT NULL DEFAULT 0.00000000,
  `stage` varchar(32) NOT NULL DEFAULT 'pending',
  `provider_status` varchar(32) DEFAULT NULL,
  `last_checked_at` datetime DEFAULT NULL,
  `review_notice_claim_token` char(32) DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `evidence_profile` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `evidence_state` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `evidence_cursor_id` bigint(20) unsigned DEFAULT NULL,
  `evidence_claim_token` char(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `evidence_claimed_at` datetime DEFAULT NULL,
  `evidence_next_check_at` datetime DEFAULT NULL,
  `evidence_code` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `evidence_code_sha256` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `evidence_review_sent_at` datetime DEFAULT NULL,
  `evidence_projection_checked_at` datetime DEFAULT NULL,
  `wallet_invoice_sha256` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `wallet_credit_entry_id` bigint(20) unsigned DEFAULT NULL,
  `wallet_credit_basis` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `wallet_credit_transaction_id` bigint(20) unsigned DEFAULT NULL,
  `service_operation_id` bigint(20) unsigned DEFAULT NULL,
  `wallet_funding_result` varchar(48) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `invoice_expires_at` bigint(20) unsigned DEFAULT NULL,
  `receipt_grace_seconds` bigint(20) unsigned DEFAULT NULL,
  `receipt_started_at` bigint(20) unsigned DEFAULT NULL,
  `issued_at_us` bigint(20) unsigned DEFAULT NULL,
  `local_verified_at_us` bigint(20) unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_payment_attempt_pay_row` (`pay_row_id`),
  UNIQUE KEY `uq_payment_attempt_provider` (`id`,`provider`),
  UNIQUE KEY `uq_payment_attempt_ref` (`provider`,`provider_reference`),
  UNIQUE KEY `uq_payment_attempt_payment` (`provider`,`payment_id`),
  UNIQUE KEY `uq_wallet_credit_entry` (`wallet_credit_entry_id`),
  UNIQUE KEY `uq_wallet_credit_transaction` (`wallet_credit_transaction_id`),
  KEY `idx_payment_attempt_reconcile` (`provider`,`stage`,`last_checked_at`),
  KEY `idx_payment_evidence_due` (`provider`,`evidence_state`,`evidence_next_check_at`),
  KEY `idx_payment_service_operation` (`service_operation_id`),
  KEY `idx_attempt_deadline` (`stage`,`invoice_expires_at`,`pay_row_id`),
  CONSTRAINT `fk_payment_attempt_order` FOREIGN KEY (`pay_row_id`) REFERENCES `pays` (`id`),
  CONSTRAINT `fk_payment_service_operation` FOREIGN KEY (`service_operation_id`) REFERENCES `service_operations` (`id`),
  CONSTRAINT `fk_wallet_credit_entry` FOREIGN KEY (`wallet_credit_entry_id`) REFERENCES `wallet_entries` (`id`),
  CONSTRAINT `fk_wallet_credit_transaction` FOREIGN KEY (`wallet_credit_transaction_id`) REFERENCES `payment_transactions` (`id`),
  CONSTRAINT `ck_wallet_invoice_admission` CHECK (`wallet_invoice_sha256` is null or `wallet_invoice_sha256` = '' or `wallet_invoice_sha256` regexp '^[0-9a-f]{64}$'),
  CONSTRAINT `ck_wallet_credit_link` CHECK (`wallet_credit_entry_id` is null and `wallet_credit_basis` is null and `wallet_credit_transaction_id` is null or `wallet_invoice_sha256` is not null and `wallet_invoice_sha256` <> '' and `wallet_credit_entry_id` is not null and `wallet_credit_basis` is not null),
  CONSTRAINT `ck_payment_funding_result` CHECK (`wallet_funding_result` is null or `wallet_credit_entry_id` is not null)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `payment_delivery_attempts` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `intent_id` bigint(20) unsigned NOT NULL,
  `attempt_no` int(10) unsigned NOT NULL,
  `dispatch_token` char(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `actor_userid` bigint(20) NOT NULL DEFAULT 0,
  `result` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL DEFAULT 'dispatching',
  `started_at` datetime NOT NULL DEFAULT current_timestamp(),
  `finished_at` datetime DEFAULT NULL,
  `part_no` int(10) unsigned NOT NULL,
  `claim_state` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `telegram_error_code` smallint(5) unsigned DEFAULT NULL,
  `retry_after_seconds` int(10) unsigned DEFAULT NULL,
  `ack_chat_id` bigint(20) DEFAULT NULL,
  `ack_message_id` bigint(20) unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_delivery_attempt_no` (`intent_id`,`attempt_no`),
  UNIQUE KEY `uq_delivery_dispatch_token` (`dispatch_token`),
  KEY `idx_delivery_part_attempt` (`intent_id`,`part_no`,`attempt_no`),
  CONSTRAINT `fk_delivery_attempt_intent` FOREIGN KEY (`intent_id`) REFERENCES `payment_delivery_intents` (`id`),
  CONSTRAINT `fk_delivery_attempt_part` FOREIGN KEY (`intent_id`, `part_no`) REFERENCES `payment_delivery_parts` (`intent_id`, `part_no`),
  CONSTRAINT `ck_delivery_attempt_ack_identity` CHECK ((`ack_chat_id` is null and `ack_message_id` is null or `result` = 'acknowledged' and `ack_chat_id` is not null and `ack_chat_id` <> 0 and `ack_message_id` is not null and `ack_message_id` > 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `payment_delivery_intents` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `ordinal` int(10) unsigned NOT NULL,
  `effect_id` bigint(20) unsigned DEFAULT NULL,
  `order_id` int(11) NOT NULL,
  `user_id` bigint(20) NOT NULL,
  `server_id` int(11) NOT NULL DEFAULT 0,
  `source_digest` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `native_operation` char(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `native_target_key` varchar(48) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `sealed_payload` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `payload_sha256` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `state` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL DEFAULT 'pending',
  `attempt_count` int(10) unsigned NOT NULL DEFAULT 0,
  `dispatch_token` char(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `dispatched_at` datetime DEFAULT NULL,
  `acknowledged_at` datetime DEFAULT NULL,
  `last_actor` bigint(20) DEFAULT NULL,
  `last_result` varchar(36) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `service_operation_id` bigint(20) unsigned DEFAULT NULL,
  `part_count` int(10) unsigned NOT NULL,
  `next_attempt_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_delivery_effect` (`effect_id`),
  UNIQUE KEY `uq_delivery_service_ordinal` (`service_operation_id`,`ordinal`),
  KEY `idx_delivery_work` (`state`,`updated_at`),
  KEY `idx_delivery_due` (`state`,`next_attempt_at`,`id`),
  CONSTRAINT `fk_delivery_effect` FOREIGN KEY (`effect_id`) REFERENCES `service_effects` (`id`),
  CONSTRAINT `fk_delivery_service_operation` FOREIGN KEY (`service_operation_id`) REFERENCES `service_operations` (`id`),
  CONSTRAINT `ck_delivery_source_v2` CHECK ((`service_operation_id` is not null or `effect_id` is not null) and `part_count` > 0 and `order_id` > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `payment_delivery_parts` (
  `intent_id` bigint(20) unsigned NOT NULL,
  `part_no` int(10) unsigned NOT NULL,
  `payload_sha256` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `state` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL DEFAULT 'pending',
  `last_attempt_no` int(10) unsigned DEFAULT NULL,
  `next_attempt_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`intent_id`,`part_no`),
  CONSTRAINT `fk_delivery_part_intent` FOREIGN KEY (`intent_id`) REFERENCES `payment_delivery_intents` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `payment_followup_attempts` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `intent_id` bigint(20) unsigned NOT NULL,
  `attempt_no` int(10) unsigned NOT NULL,
  `dispatch_token` char(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `actor_userid` bigint(20) NOT NULL DEFAULT 0,
  `claim_state` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `wire_action` varchar(12) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `wire_recipient` varchar(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `wire_message_id` bigint(20) unsigned DEFAULT NULL,
  `result` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL DEFAULT 'dispatching',
  `telegram_error_code` smallint(5) unsigned DEFAULT NULL,
  `retry_after_seconds` int(10) unsigned DEFAULT NULL,
  `failure_reason` varchar(48) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `ack_chat_id` bigint(20) DEFAULT NULL,
  `ack_message_id` bigint(20) unsigned DEFAULT NULL,
  `started_at` datetime(6) NOT NULL DEFAULT current_timestamp(6),
  `finished_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_followup_attempt_no` (`intent_id`,`attempt_no`),
  UNIQUE KEY `uq_followup_attempt_token` (`dispatch_token`),
  CONSTRAINT `fk_followup_attempt_intent` FOREIGN KEY (`intent_id`) REFERENCES `payment_followup_intents` (`id`),
  CONSTRAINT `ck_followup_attempt_ack_identity` CHECK ((`ack_chat_id` is null and `ack_message_id` is null or `result` = 'acknowledged' and `ack_chat_id` is not null and `ack_chat_id` <> 0 and `ack_message_id` is not null and `ack_message_id` > 0)),
  CONSTRAINT `ck_followup_attempt_wire` CHECK ((`wire_action` = 'send' and `wire_message_id` is null or `wire_action` in ('edit_text','edit_keys') and `wire_message_id` is not null and `wire_message_id` > 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `payment_followup_intents` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `pay_row_id` int(11) DEFAULT NULL,
  `intent_key` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `stage` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `kind` varchar(8) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `role` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `recipient` varchar(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `message_id` int(11) DEFAULT NULL,
  `pay_fingerprint` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `sealed_payload` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `payload_sha256` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `state` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL DEFAULT 'pending',
  `attempt_count` int(10) unsigned NOT NULL DEFAULT 0,
  `dispatch_token` char(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `dispatched_at` datetime DEFAULT NULL,
  `acknowledged_at` datetime DEFAULT NULL,
  `last_result` varchar(36) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `service_operation_id` bigint(20) unsigned DEFAULT NULL,
  `next_attempt_at` datetime(6) DEFAULT NULL,
  `wallet_entry_id` bigint(20) unsigned DEFAULT NULL,
  `operational_ref` varchar(128) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `body_source_intent_id` bigint(20) unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_followup_pay_key` (`pay_row_id`,`intent_key`),
  UNIQUE KEY `uq_followup_service_key` (`service_operation_id`,`intent_key`),
  UNIQUE KEY `uq_followup_wallet_key` (`wallet_entry_id`,`intent_key`),
  UNIQUE KEY `uq_followup_operational_key` (`operational_ref`,`intent_key`),
  KEY `idx_followup_pending` (`state`,`updated_at`),
  KEY `idx_followup_due` (`state`,`next_attempt_at`,`id`),
  KEY `idx_followup_body_source` (`body_source_intent_id`),
  CONSTRAINT `fk_followup_body_source` FOREIGN KEY (`body_source_intent_id`) REFERENCES `payment_followup_intents` (`id`),
  CONSTRAINT `fk_followup_payment` FOREIGN KEY (`pay_row_id`) REFERENCES `pays` (`id`),
  CONSTRAINT `fk_followup_service` FOREIGN KEY (`service_operation_id`) REFERENCES `service_operations` (`id`),
  CONSTRAINT `fk_followup_wallet` FOREIGN KEY (`wallet_entry_id`) REFERENCES `wallet_entries` (`id`),
  CONSTRAINT `ck_followup_original_source` CHECK (`operational_ref` is null and (`wallet_entry_id` is null and (`pay_row_id` is not null or `service_operation_id` is not null) or `wallet_entry_id` is not null and `pay_row_id` is null and `service_operation_id` is null) or `operational_ref` is not null and `wallet_entry_id` is null and `pay_row_id` is null and `service_operation_id` is null),
  CONSTRAINT `ck_followup_body_source` CHECK (`body_source_intent_id` IS NULL OR (`kind`='send' AND `message_id` IS NULL AND (`sealed_payload` LIKE 'achpa1:%' OR `sealed_payload` LIKE 'achpm1:%' OR ((`operational_ref` IS NOT NULL OR (`service_operation_id` IS NOT NULL AND (`stage`='auto_renewal_report' OR `stage` REGEXP '^(service_completed|service_resolution)_p[1-9][0-9]{0,9}$'))) AND `state`='acknowledged'))))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `payment_message_refs` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `pay_row_id` int(11) NOT NULL,
  `chat_id` bigint(20) NOT NULL,
  `message_id` int(11) NOT NULL,
  `kind` varchar(8) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL DEFAULT 'text',
  `purpose` varchar(12) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL DEFAULT 'status',
  `last_status_update_id` bigint(20) unsigned DEFAULT NULL,
  `last_status_requested_at` datetime(6) DEFAULT NULL,
  `retired_reason` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `synced_digest` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `updated_at` datetime(6) NOT NULL DEFAULT current_timestamp(6) ON UPDATE current_timestamp(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_payment_message_chat` (`chat_id`,`message_id`),
  KEY `idx_payment_message_order` (`pay_row_id`,`retired_reason`,`updated_at`),
  CONSTRAINT `fk_payment_message_pay` FOREIGN KEY (`pay_row_id`) REFERENCES `pays` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `payment_transactions` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `attempt_id` bigint(20) unsigned NOT NULL,
  `provider` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `payment_id` varchar(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `observed_status` varchar(32) DEFAULT NULL,
  `received_at` datetime NOT NULL DEFAULT current_timestamp(),
  `evidence_state` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `evidence_operation` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `evidence_payload` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `evidence_dispatched_at` datetime DEFAULT NULL,
  `evidence_proven_at` datetime DEFAULT NULL,
  `merchant_checked_at` datetime(6) DEFAULT NULL,
  `merchant_verified_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_payment_transaction_reference` (`provider`,`payment_id`),
  UNIQUE KEY `uq_payment_evidence_operation` (`evidence_operation`),
  KEY `idx_payment_transaction_attempt` (`attempt_id`,`provider`),
  KEY `idx_merchant_due` (`provider`,`merchant_verified_at`,`merchant_checked_at`,`id`),
  CONSTRAINT `fk_payment_transaction_attempt` FOREIGN KEY (`attempt_id`, `provider`) REFERENCES `payment_attempts` (`id`, `provider`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `pays` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `hash_id` varchar(50) NOT NULL,
  `description` varchar(5000) DEFAULT NULL,
  `payid` varchar(500) DEFAULT NULL,
  `user_id` bigint(20) NOT NULL,
  `type` varchar(100) DEFAULT NULL,
  `plan_id` int(11) DEFAULT NULL,
  `server_id` int(11) DEFAULT NULL,
  `volume` int(11) DEFAULT NULL,
  `day` int(11) DEFAULT NULL,
  `price` int(11) NOT NULL,
  `request_date` int(11) NOT NULL,
  `state` varchar(255) NOT NULL,
  `agent_bought` int(11) NOT NULL DEFAULT 0,
  `agent_count` int(11) NOT NULL DEFAULT 0,
  `message_id` int(11) DEFAULT NULL,
  `chat_id` varchar(500) DEFAULT NULL,
  `order_id` int(11) DEFAULT NULL,
  `admins_messages` text DEFAULT NULL,
  `approved_by` bigint(20) DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  `provider_snapshot` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `addon_scope_snapshot` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `checkout_draft_context` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL CHECK (json_valid(`checkout_draft_context`)),
  `checkout_operation_id` bigint(20) unsigned DEFAULT NULL,
  `draft_expires_at` bigint(20) unsigned DEFAULT NULL,
  `local_transition_known` tinyint(1) NOT NULL DEFAULT 1,
  `local_expired_at_us` bigint(20) unsigned DEFAULT NULL,
  `local_declined_at_us` bigint(20) unsigned DEFAULT NULL,
  `local_declined_by` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `hash_id` (`hash_id`),
  UNIQUE KEY `uq_checkout_operation` (`checkout_operation_id`),
  KEY `idx_pays_state_type_v1` (`state`,`type`),
  KEY `idx_pays_user_v1` (`user_id`),
  KEY `idx_pays_price_v1` (`price`),
  KEY `idx_pays_state_updated_at` (`state`,`updated_at`),
  KEY `idx_pays_order_ref_v1` (`order_id`,`id`),
  KEY `idx_pays_type_ref_v1` (`type`,`id`),
  KEY `idx_pays_draft_deadline` (`state`,`draft_expires_at`,`id`),
  CONSTRAINT `fk_checkout_operation` FOREIGN KEY (`checkout_operation_id`) REFERENCES `service_operations` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `referral_awards` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `pay_row_id` int(11) NOT NULL,
  `buyer_userid` bigint(20) NOT NULL,
  `inviter_userid` bigint(20) NOT NULL,
  `amount_toman` int(10) unsigned NOT NULL,
  `state` varchar(20) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `before_balance` int(11) DEFAULT NULL,
  `after_balance` int(11) DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `confirmed_at` datetime DEFAULT NULL,
  `review_at` datetime DEFAULT NULL,
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `service_operation_id` bigint(20) unsigned DEFAULT NULL,
  `inviter_user_row_id` int(11) DEFAULT NULL,
  `wallet_entry_id` bigint(20) unsigned DEFAULT NULL,
  `next_attempt_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_referral_award_payment` (`pay_row_id`),
  UNIQUE KEY `uq_referral_service` (`service_operation_id`),
  UNIQUE KEY `uq_referral_wallet_entry` (`wallet_entry_id`),
  KEY `idx_referral_award_review` (`state`,`updated_at`),
  KEY `idx_referral_award_inviter` (`inviter_userid`,`created_at`),
  KEY `idx_referral_service_due` (`state`,`next_attempt_at`,`id`),
  CONSTRAINT `fk_referral_award_payment` FOREIGN KEY (`pay_row_id`) REFERENCES `pays` (`id`),
  CONSTRAINT `fk_referral_service` FOREIGN KEY (`service_operation_id`) REFERENCES `service_operations` (`id`),
  CONSTRAINT `fk_referral_wallet_entry` FOREIGN KEY (`wallet_entry_id`) REFERENCES `wallet_entries` (`id`),
  CONSTRAINT `ck_referral_service_claim` CHECK (`service_operation_id` is null or `state` = 'NOT_ATTEMPTED' and `inviter_user_row_id` is not null and `amount_toman` > 0 and `wallet_entry_id` is null and `next_attempt_at` is not null or `state` = 'CONFIRMED' and `inviter_user_row_id` is not null and `amount_toman` > 0 and `wallet_entry_id` is not null and `next_attempt_at` is null or `state` in ('DISABLED','NEEDS_REVIEW') and `wallet_entry_id` is null and `next_attempt_at` is null)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `send_list` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `offset` int(11) NOT NULL DEFAULT 0,
  `type` varchar(20) NOT NULL,
  `title` varchar(255) DEFAULT NULL,
  `text` text DEFAULT NULL,
  `text_html` mediumtext DEFAULT NULL,
  `chat_id` bigint(20) DEFAULT NULL,
  `message_id` int(11) DEFAULT NULL,
  `file_id` varchar(500) DEFAULT NULL,
  `state` int(11) NOT NULL DEFAULT 0,
  `target_group` varchar(10) DEFAULT 'all',
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  `updated_at` datetime DEFAULT NULL,
  `history_observed_at` datetime(6) DEFAULT NULL,
  `sample_userid` bigint(20) DEFAULT NULL,
  `sample_message_id` int(11) DEFAULT NULL,
  `audience_snapshot` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `audience_frozen_at` datetime(6) DEFAULT NULL,
  `confirmed_by` bigint(20) DEFAULT NULL,
  `delivery_purpose` varchar(16) DEFAULT NULL,
  `history_summary` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `automation_id` int(11) DEFAULT NULL,
  `occurrence_at` bigint(20) DEFAULT NULL,
  `automation_actor_row_id` int(11) DEFAULT NULL,
  `automation_draft_config` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `draft_revision` char(32) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `draft_create_key` char(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `edit_automation_id` int(11) DEFAULT NULL,
  `tracking_seconds` bigint(20) DEFAULT NULL,
  `attribution_seconds` bigint(20) DEFAULT NULL,
  `button_definition` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `copy_origin` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `ad_compacted_ack` bigint(20) unsigned NOT NULL DEFAULT 0,
  `ad_compacted_touched` bigint(20) unsigned NOT NULL DEFAULT 0,
  `discarded_not_after` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_broadcast_occurrence` (`automation_id`,`occurrence_at`),
  UNIQUE KEY `uq_broadcast_draft_create` (`draft_create_key`),
  UNIQUE KEY `uq_broadcast_rule_edit` (`edit_automation_id`),
  CONSTRAINT `fk_broadcast_rule_edit` FOREIGN KEY (`edit_automation_id`) REFERENCES `broadcast_automations` (`id`),
  KEY `idx_state_id` (`state`,`id`),
  KEY `idx_state_created` (`state`,`created_at`),
  KEY `idx_state_target` (`state`,`target_group`),
  KEY `idx_state` (`state`),
  KEY `idx_updated_at` (`updated_at`),
  KEY `idx_state_updated_id` (`state`,`updated_at`,`id`),
  CONSTRAINT `fk_broadcast_occurrence_rule` FOREIGN KEY (`automation_id`) REFERENCES `broadcast_automations` (`id`),
  CONSTRAINT `ck_broadcast_delivery_purpose` CHECK (`delivery_purpose` IS NULL OR `delivery_purpose` IN ('marketing','service')),
  CONSTRAINT `ck_broadcast_history_summary` CHECK (`history_summary` IS NULL OR (`state` IN (3,4) AND json_valid(`history_summary`))),
  CONSTRAINT `ck_broadcast_snapshot_json` CHECK (`audience_snapshot` IS NULL OR json_valid(`audience_snapshot`)),
  CONSTRAINT `ck_broadcast_frozen_owner` CHECK ((`audience_frozen_at` IS NULL AND `confirmed_by` IS NULL) OR (`audience_frozen_at` IS NOT NULL AND `audience_snapshot` IS NOT NULL AND `confirmed_by` IS NOT NULL AND `confirmed_by`>0)),
  CONSTRAINT `ck_broadcast_automation_draft` CHECK (`automation_draft_config` IS NULL OR json_valid(`automation_draft_config`)),
  CONSTRAINT `ck_broadcast_tracking` CHECK ((`tracking_seconds` IS NULL AND `attribution_seconds` IS NULL) OR (`tracking_seconds` IS NOT NULL AND `tracking_seconds`>0 AND `attribution_seconds` IS NOT NULL AND `attribution_seconds`>0 AND `delivery_purpose` IS NOT NULL AND `delivery_purpose`='marketing' AND `type` NOT IN ('draft','forwardall'))),
  CONSTRAINT `ck_broadcast_occurrence` CHECK ((`automation_id` IS NULL AND `occurrence_at` IS NULL AND `automation_actor_row_id` IS NULL) OR (`automation_id` IS NOT NULL AND `automation_actor_row_id` IS NOT NULL AND `automation_actor_row_id`>0 AND `occurrence_at` IS NOT NULL AND `occurrence_at`>0 AND `state` IN (1,2,3,4) AND `delivery_purpose` IS NOT NULL AND `delivery_purpose` IN ('marketing','service') AND `audience_frozen_at` IS NOT NULL)),
  CONSTRAINT `ck_broadcast_rule_edit` CHECK (`edit_automation_id` IS NULL OR (`state`=0 AND `automation_id` IS NULL)),
  CONSTRAINT `ck_broadcast_ad_compacted` CHECK (`ad_compacted_touched`<=`ad_compacted_ack` AND (`ad_compacted_ack`=0 OR (`state` IN (3,4) AND `audience_frozen_at` IS NOT NULL AND `tracking_seconds` IS NOT NULL AND `history_summary` IS NOT NULL)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `broadcast_history_cleanup` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `broadcast_id` int(11) NOT NULL,
  `mode` tinyint(3) unsigned NOT NULL,
  `eligibility_version` tinyint(3) unsigned NOT NULL DEFAULT 1,
  `actor` bigint(20) NOT NULL,
  `storage_request_id` bigint(20) unsigned DEFAULT NULL,
  `state` varchar(12) NOT NULL DEFAULT 'queued',
  `requested_at` datetime(6) NOT NULL DEFAULT current_timestamp(6),
  `finished_at` datetime(6) DEFAULT NULL,
  `planned_recipients` bigint(20) unsigned NOT NULL,
  `planned_messages` bigint(20) unsigned NOT NULL,
  `removed_recipients` bigint(20) unsigned NOT NULL DEFAULT 0,
  `removed_messages` bigint(20) unsigned NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`),
  KEY `idx_broadcast_cleanup_job` (`broadcast_id`,`state`,`id`),
  KEY `idx_broadcast_cleanup_queue` (`state`,`id`),
  KEY `idx_broadcast_cleanup_storage` (`storage_request_id`,`state`),
  CONSTRAINT `fk_broadcast_cleanup_job` FOREIGN KEY (`broadcast_id`) REFERENCES `send_list` (`id`),
  CONSTRAINT `ck_broadcast_cleanup_state` CHECK (`mode` IN (1,2) AND `eligibility_version` IN (1,2) AND `actor`>0 AND `removed_recipients`<=`planned_recipients` AND `removed_messages`<=`planned_messages` AND (`mode`=2 OR `planned_messages`=0) AND (`planned_recipients`>0 OR `planned_messages`>0) AND ((`state`='queued' AND `finished_at` IS NULL) OR (`state`='revoked' AND `finished_at` IS NOT NULL) OR (`state`='reconfirm' AND `mode`=2 AND `finished_at` IS NOT NULL) OR (`state`='done' AND `finished_at` IS NOT NULL AND `removed_recipients`=`planned_recipients` AND `removed_messages`=`planned_messages`)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `storage_maintenance` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `token` char(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `actor` bigint(20) NOT NULL,
  `category` varchar(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `policy_revision` char(32) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `state` varchar(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `control_version` bigint(20) unsigned NOT NULL DEFAULT 0,
  `retention_days` bigint(20) unsigned NOT NULL,
  `cutoff` bigint(20) unsigned NOT NULL,
  `source_plan` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`source_plan`)),
  `source_index` int(10) unsigned NOT NULL DEFAULT 0,
  `ceiling_id` bigint(20) unsigned NOT NULL,
  `cursor_id` bigint(20) unsigned NOT NULL DEFAULT 0,
  `cursor_time` datetime DEFAULT NULL,
  `target_id` bigint(20) unsigned NOT NULL DEFAULT 0,
  `entry_cursor` bigint(20) unsigned NOT NULL DEFAULT 0,
  `preview_eligible` bigint(20) unsigned NOT NULL DEFAULT 0,
  `preview_excluded` bigint(20) unsigned NOT NULL DEFAULT 0,
  `preview_blocked` bigint(20) unsigned NOT NULL DEFAULT 0,
  `preview_payload_bytes` bigint(20) unsigned NOT NULL DEFAULT 0,
  `processed_count` bigint(20) unsigned NOT NULL DEFAULT 0,
  `excluded_count` bigint(20) unsigned NOT NULL DEFAULT 0,
  `blocked_targets` bigint(20) unsigned NOT NULL DEFAULT 0,
  `payload_bytes` bigint(20) unsigned NOT NULL DEFAULT 0,
  `error_count` bigint(20) unsigned NOT NULL DEFAULT 0,
  `last_reason` varchar(48) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `requested_at` datetime(6) NOT NULL DEFAULT current_timestamp(6),
  `last_served_at` datetime(6) NOT NULL DEFAULT current_timestamp(6),
  `next_due` bigint(20) unsigned NOT NULL DEFAULT 0,
  `finished_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_storage_maintenance_token` (`token`),
  KEY `idx_storage_maintenance_work` (`state`,`next_due`,`last_served_at`,`id`),
  KEY `idx_storage_maintenance_category` (`category`,`state`,`id`),
  CONSTRAINT `ck_storage_maintenance_scope` CHECK (`actor`>0 AND `category`<>'' AND `cursor_id`<=`ceiling_id` AND `target_id`<=`ceiling_id` AND (`target_id`>0 OR `entry_cursor`=0)),
  CONSTRAINT `ck_storage_maintenance_state` CHECK ((`state` IN ('previewing','ready','queued','paused_preview','paused_cleanup') AND `finished_at` IS NULL) OR (`state` IN ('done','cancelled','revoked') AND `finished_at` IS NOT NULL)),
  CONSTRAINT `ck_storage_maintenance_auto` CHECK (`policy_revision` IS NULL OR `state` NOT IN ('previewing','ready','paused_preview'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `broadcast_automations` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `template_job_id` int(11) NOT NULL,
  `actor` bigint(20) NOT NULL,
  `actor_row_id` int(11) NOT NULL,
  `revision` char(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `approval_token` char(24) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `mode` varchar(12) NOT NULL,
  `start_at` bigint(20) NOT NULL,
  `period_seconds` bigint(20) NOT NULL,
  `grace_seconds` bigint(20) NOT NULL,
  `cooldown_seconds` bigint(20) NOT NULL,
  `next_due` bigint(20) DEFAULT NULL,
  `state` varchar(12) NOT NULL DEFAULT 'active',
  `reason` varchar(64) DEFAULT NULL,
  `skipped_occurrences` bigint(20) unsigned NOT NULL DEFAULT 0,
  `updated_at` datetime(6) NOT NULL DEFAULT current_timestamp(6),
  `campaign_id` int(11) DEFAULT NULL,
  `campaign_stage_key` char(32) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `campaign_stage_position` int(10) unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_broadcast_campaign_stage` (`campaign_id`,`campaign_stage_key`),
  CONSTRAINT `fk_broadcast_campaign_stage` FOREIGN KEY (`campaign_id`) REFERENCES `discounts` (`id`),
  CONSTRAINT `ck_broadcast_campaign_stage` CHECK ((`campaign_id` IS NULL AND `campaign_stage_key` IS NULL AND `campaign_stage_position` IS NULL) OR (`campaign_id` IS NOT NULL AND `campaign_id`>0 AND `campaign_stage_key` IS NOT NULL AND `campaign_stage_key` REGEXP '^[a-f0-9]{32}$' AND `campaign_stage_position` IS NOT NULL AND `mode`='schedule' AND `period_seconds`=0 AND `cooldown_seconds`=0)),
  UNIQUE KEY `uq_broadcast_automation_template` (`template_job_id`),
  KEY `idx_broadcast_automation_due` (`state`,`next_due`,`id`),
  CONSTRAINT `fk_broadcast_automation_template` FOREIGN KEY (`template_job_id`) REFERENCES `send_list` (`id`),
  CONSTRAINT `ck_broadcast_automation_mode` CHECK (`actor`>0 AND `actor_row_id`>0 AND `start_at`>0 AND `period_seconds`>=0 AND `grace_seconds`>=0 AND `cooldown_seconds`>=0 AND ((`mode`='schedule' AND `cooldown_seconds`=0) OR (`mode`='condition' AND `period_seconds`=0 AND `grace_seconds`=0))),
  CONSTRAINT `ck_broadcast_automation_state` CHECK ((`state` IN ('active','paused','review') AND `next_due` IS NOT NULL AND `next_due`>0) OR (`state` IN ('finished','ended','archived') AND `next_due` IS NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE `broadcast_automation_members` (
  `automation_id` int(11) NOT NULL,
  `user_row_id` int(11) NOT NULL,
  `userid` bigint(20) NOT NULL,
  `eligible` tinyint(1) NOT NULL DEFAULT 1,
  `sent_in_episode` tinyint(1) NOT NULL DEFAULT 0,
  `last_admitted_at` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`automation_id`,`user_row_id`),
  CONSTRAINT `fk_broadcast_automation_member_rule` FOREIGN KEY (`automation_id`) REFERENCES `broadcast_automations` (`id`),
  CONSTRAINT `ck_broadcast_automation_member` CHECK (`user_row_id`>0 AND `userid`>0 AND `eligible` IN (0,1) AND `sent_in_episode` IN (0,1) AND (`sent_in_episode`=0 OR (`eligible`=1 AND `last_admitted_at` IS NOT NULL)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE `broadcast_ad_entries` (
  `broadcast_id` int(11) NOT NULL,
  `user_row_id` int(11) NOT NULL,
  `userid` bigint(20) NOT NULL,
  `token_sha256` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `ack_at` bigint(20) NOT NULL,
  `track_until` bigint(20) NOT NULL,
  `last_touch_at` bigint(20) DEFAULT NULL,
  `last_message_id` bigint(20) DEFAULT NULL,
  `touch_until` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`broadcast_id`,`user_row_id`),
  UNIQUE KEY `uq_broadcast_ad_token` (`token_sha256`),
  KEY `idx_broadcast_ad_user` (`user_row_id`,`userid`,`last_touch_at`,`last_message_id`),
  CONSTRAINT `fk_broadcast_ad_entry_job` FOREIGN KEY (`broadcast_id`) REFERENCES `send_list` (`id`),
  CONSTRAINT `ck_broadcast_ad_entry` CHECK (`user_row_id`>0 AND `userid`>0 AND `ack_at`>0 AND `track_until`>`ack_at` AND ((`last_touch_at` IS NULL AND `last_message_id` IS NULL AND `touch_until` IS NULL) OR (`last_touch_at` IS NOT NULL AND `last_touch_at`>=`ack_at` AND `last_touch_at`<`track_until` AND `last_message_id` IS NOT NULL AND `last_message_id`>0 AND `touch_until` IS NOT NULL AND `touch_until`>`last_touch_at`)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE `broadcast_ad_attributions` (
  `service_operation_id` bigint(20) unsigned NOT NULL,
  `broadcast_id` int(11) NOT NULL,
  `user_row_id` int(11) NOT NULL,
  `touch_at` bigint(20) NOT NULL,
  `touch_message_id` bigint(20) NOT NULL,
  `admitted_at` bigint(20) NOT NULL,
  PRIMARY KEY (`service_operation_id`),
  KEY `idx_broadcast_ad_conversion` (`broadcast_id`,`user_row_id`,`service_operation_id`),
  CONSTRAINT `fk_broadcast_ad_operation` FOREIGN KEY (`service_operation_id`) REFERENCES `service_operations` (`id`),
  CONSTRAINT `fk_broadcast_ad_entry` FOREIGN KEY (`broadcast_id`,`user_row_id`) REFERENCES `broadcast_ad_entries` (`broadcast_id`,`user_row_id`),
  CONSTRAINT `ck_broadcast_ad_attribution` CHECK (`touch_at`>0 AND `touch_message_id`>0 AND `admitted_at`>=`touch_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE `broadcast_recipients` (
  `broadcast_id` int(11) NOT NULL,
  `user_row_id` int(11) NOT NULL,
  `userid` bigint(20) NOT NULL,
  `delivery_state` varchar(16) NOT NULL DEFAULT 'pending',
  `attempted_at` datetime(6) DEFAULT NULL,
  `resolved_at` datetime(6) DEFAULT NULL,
  `error_code` int(11) DEFAULT NULL,
  `content_fidelity` varchar(16) DEFAULT NULL,
  PRIMARY KEY (`broadcast_id`,`user_row_id`),
  UNIQUE KEY `uq_broadcast_recipient` (`broadcast_id`,`userid`),
  KEY `idx_broadcast_delivery_state` (`delivery_state`,`broadcast_id`,`user_row_id`),
  CONSTRAINT `ck_broadcast_delivery_state` CHECK ((`delivery_state`='pending' AND `attempted_at` IS NULL AND `resolved_at` IS NULL AND `error_code` IS NULL) OR (`delivery_state`='sending' AND `attempted_at` IS NOT NULL AND `resolved_at` IS NULL AND `error_code` IS NULL) OR (`delivery_state` IN ('acknowledged','unknown','skipped') AND `attempted_at` IS NOT NULL AND `resolved_at` IS NOT NULL AND `error_code` IS NULL) OR (`delivery_state`='rejected' AND `attempted_at` IS NOT NULL AND `resolved_at` IS NOT NULL AND `error_code` IS NOT NULL AND `error_code`>0 AND `error_code`<>429) OR (`delivery_state`='deferred' AND `attempted_at` IS NOT NULL AND `resolved_at` IS NOT NULL AND (`error_code` IS NULL OR `error_code`=429))),
  CONSTRAINT `ck_broadcast_content_fidelity` CHECK (`content_fidelity` IS NULL OR (`delivery_state`='acknowledged' AND `content_fidelity` IN ('emoji','plain'))),
  CONSTRAINT `fk_broadcast_recipient_job` FOREIGN KEY (`broadcast_id`) REFERENCES `send_list` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `server_categories` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `title` varchar(50) NOT NULL,
  `parent` int(11) NOT NULL DEFAULT 0,
  `active` int(11) NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `server_config` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `panel_url` varchar(1000) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `type` varchar(100) DEFAULT NULL,
  `username` varchar(100) NOT NULL,
  `password` text CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `sub_links` mediumtext DEFAULT NULL,
  `provider_connection_id` int(11) DEFAULT NULL,
  `provider_instance_key` char(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `provider_version` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `provider_enabled` tinyint(3) unsigned NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`),
  KEY `idx_server_provider_connection` (`provider_connection_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `server_info` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `title` varchar(200) NOT NULL,
  `ucount` varchar(20) NOT NULL,
  `remark` varchar(100) NOT NULL,
  `flag` varchar(100) NOT NULL,
  `panel_group_id` int(11) DEFAULT NULL,
  `active` int(11) NOT NULL DEFAULT 0,
  `state` int(11) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `server_plans` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `catid` int(11) NOT NULL,
  `server_id` int(11) NOT NULL,
  `title` varchar(150) NOT NULL,
  `duration_seconds` bigint(20) unsigned NOT NULL,
  `volume_bytes` bigint(20) unsigned NOT NULL,
  `price` int(11) NOT NULL,
  `descr` text NOT NULL,
  `active` int(11) NOT NULL DEFAULT 0,
  `date` varchar(50) NOT NULL,
  `provider_group_ids` text CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_server_plans_category` (`catid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `service_effects` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `pay_row_id` int(11) DEFAULT NULL,
  `source_kind` varchar(20) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `source_ref` varchar(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `actor_userid` bigint(20) DEFAULT NULL,
  `ordinal` int(10) unsigned NOT NULL,
  `reserved_count` int(10) unsigned NOT NULL DEFAULT 0,
  `operation_id` char(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `effect_kind` varchar(16) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL DEFAULT 'create',
  `target_server_id` int(11) NOT NULL,
  `target_group_id` int(11) DEFAULT NULL,
  `target_key` varchar(48) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `endpoint_sha256` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `plan_id` int(11) NOT NULL,
  `remote_username` varchar(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `requested_expire` bigint(20) NOT NULL,
  `requested_bytes` bigint(20) unsigned NOT NULL,
  `request_sha256` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `state` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL DEFAULT 'dispatching',
  `order_id` int(11) DEFAULT NULL,
  `verified_at` datetime DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `provider_snapshot` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `provider_reference_id` bigint(20) unsigned DEFAULT NULL,
  `provider_connection_id` int(11) DEFAULT NULL,
  `provider_remote_user_id` bigint(20) unsigned DEFAULT NULL,
  `provider_remote_created_at` varchar(40) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `provider_operation_marker` varchar(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `provider_entitlement_snapshot` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `provider_mutation_key` varchar(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `provider_mutation_snapshot` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `provider_state` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `provider_verified_at` datetime DEFAULT NULL,
  `provider_evidence_created_at` datetime DEFAULT NULL,
  `provider_evidence_updated_at` datetime DEFAULT NULL,
  `active_username` varchar(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin GENERATED ALWAYS AS (if(`state` = 'cancelled',NULL,`remote_username`)) VIRTUAL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_effect_operation` (`operation_id`),
  UNIQUE KEY `uq_effect_source_line` (`source_kind`,`source_ref`,`ordinal`),
  UNIQUE KEY `uq_effect_pay_line` (`pay_row_id`,`effect_kind`,`ordinal`),
  UNIQUE KEY `uq_effect_order` (`order_id`),
  UNIQUE KEY `uq_effect_provider_reference` (`provider_reference_id`),
  UNIQUE KEY `uq_effect_provider_remote` (`provider_connection_id`,`provider_remote_user_id`),
  UNIQUE KEY `uq_effect_target_username` (`target_key`,`active_username`),
  KEY `idx_effect_panel_username` (`target_server_id`,`remote_username`),
  KEY `idx_effect_review` (`state`,`updated_at`),
  KEY `idx_effect_physical_username` (`provider_connection_id`,`remote_username`),
  CONSTRAINT `fk_effect_pay` FOREIGN KEY (`pay_row_id`) REFERENCES `pays` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `service_mutations` (
  `service_operation_id` bigint(20) unsigned NOT NULL,
  `account_effect_id` bigint(20) unsigned NOT NULL,
  `previous_mutation_key` varchar(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `order_expire_before` int(11) NOT NULL,
  `phase` varchar(16) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `intent_payload` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `intent_sha256` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `dispatch_started_at` datetime(6) DEFAULT NULL,
  `reset_ack_at` datetime(6) DEFAULT NULL,
  `result_payload` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `result_sha256` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `audit_id` int(11) DEFAULT NULL,
  `created_at` datetime(6) NOT NULL DEFAULT current_timestamp(6),
  `updated_at` datetime(6) NOT NULL DEFAULT current_timestamp(6) ON UPDATE current_timestamp(6),
  PRIMARY KEY (`service_operation_id`),
  UNIQUE KEY `uq_service_mutation_audit` (`audit_id`),
  KEY `idx_service_mutation_account` (`account_effect_id`,`service_operation_id`),
  CONSTRAINT `fk_service_mutation_account` FOREIGN KEY (`account_effect_id`) REFERENCES `service_effects` (`id`),
  CONSTRAINT `fk_service_mutation_operation` FOREIGN KEY (`service_operation_id`) REFERENCES `service_operations` (`id`),
  CONSTRAINT `ck_service_mutation_phase` CHECK (`phase` in ('observe','reset','modify','verified','completed')),
  CONSTRAINT `ck_service_mutation_intent` CHECK (`phase` = 'observe' and `intent_payload` is null and `intent_sha256` is null or `phase` <> 'observe' and `intent_payload` is not null and `intent_sha256` is not null and json_valid(`intent_payload`)),
  CONSTRAINT `ck_service_mutation_result` CHECK (`phase` in ('verified','completed') and `result_payload` is not null and `result_sha256` is not null and json_valid(`result_payload`) or `phase` not in ('verified','completed') and `result_payload` is null and `result_sha256` is null),
  CONSTRAINT `ck_service_mutation_audit` CHECK (`phase` = 'completed' = (`audit_id` is not null)),
  CONSTRAINT `ck_service_mutation_dispatch` CHECK ((`phase` <> 'observe' or `dispatch_started_at` is null) and (`reset_ack_at` is null and `phase` not in ('verified','completed') or `dispatch_started_at` is not null))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `service_operations` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `command_kind` varbinary(32) NOT NULL,
  `command_ref` varbinary(128) NOT NULL,
  `user_row_id` int(11) NOT NULL,
  `userid` bigint(20) NOT NULL,
  `kind` varchar(16) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `quote_payload` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `quote_sha256` char(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `subject_order_id` int(11) GENERATED ALWAYS AS (cast(json_value(`quote_payload`,'$.request.order_id') as unsigned)) STORED,
  `target_server_id` int(11) GENERATED ALWAYS AS (cast(json_value(`quote_payload`,'$.request.server_id') as unsigned)) STORED,
  `price_toman` int(10) unsigned NOT NULL,
  `stage` varchar(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL DEFAULT 'awaiting_funds',
  `debit_entry_id` bigint(20) unsigned DEFAULT NULL,
  `reserved_count` int(10) unsigned NOT NULL DEFAULT 0,
  `next_attempt_at` datetime(6) DEFAULT NULL,
  `attempt_count` bigint(20) unsigned NOT NULL DEFAULT 0,
  `claim_token` char(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `claim_until` datetime(6) DEFAULT NULL,
  `failure_code` varchar(96) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `created_at` datetime(6) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `resolution_kind` varchar(16) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `resolved_by` bigint(20) DEFAULT NULL,
  `resolved_at` datetime(6) DEFAULT NULL,
  `refund_entry_id` bigint(20) unsigned DEFAULT NULL,
  `cancelled_count` int(10) unsigned NOT NULL DEFAULT 0,
  `successful_at_us` bigint(20) unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_service_command` (`command_kind`,`command_ref`),
  UNIQUE KEY `uq_service_debit` (`debit_entry_id`),
  UNIQUE KEY `uq_service_refund` (`refund_entry_id`),
  KEY `idx_service_due` (`stage`,`next_attempt_at`,`id`),
  KEY `idx_service_owner` (`userid`,`id`),
  KEY `idx_service_subject_stage` (`subject_order_id`,`stage`,`id`),
  KEY `idx_service_target_stage` (`target_server_id`,`stage`,`id`),
  CONSTRAINT `fk_service_debit` FOREIGN KEY (`debit_entry_id`) REFERENCES `wallet_entries` (`id`),
  CONSTRAINT `fk_service_refund` FOREIGN KEY (`refund_entry_id`) REFERENCES `wallet_entries` (`id`),
  CONSTRAINT `ck_service_kind` CHECK (`kind` in ('BUY','RENEW','ADD_VOLUME','ADD_TIME')),
  CONSTRAINT `ck_service_price` CHECK (`price_toman` <= 2147483647),
  CONSTRAINT `ck_service_quote` CHECK (json_valid(`quote_payload`) and `subject_order_id` is not null and `subject_order_id` >= 0 and `target_server_id` is not null and `target_server_id` > 0 and `kind` = 'BUY' = (`subject_order_id` = 0)),
  CONSTRAINT `ck_service_stage` CHECK (`stage` in ('awaiting_funds','funded','prepared','dispatching','applied','completed','cancelled')),
  CONSTRAINT `ck_service_unfunded` CHECK (`stage` <> 'awaiting_funds' or `debit_entry_id` is null and `reserved_count` = 0),
  CONSTRAINT `ck_service_funded` CHECK (`stage` not in ('funded','prepared','dispatching','applied','completed') or `price_toman` = 0 and `debit_entry_id` is null or `price_toman` > 0 and `debit_entry_id` is not null),
  CONSTRAINT `ck_service_resolution` CHECK (`resolution_kind` is null and `resolved_by` is null and `resolved_at` is null and `refund_entry_id` is null and `cancelled_count` = 0 or `resolution_kind` in ('closed','refunded') and `resolved_by` > 0 and `resolved_at` is not null and `stage` in ('completed','cancelled') and `next_attempt_at` is null and (`resolution_kind` = 'refunded' or `refund_entry_id` is null and `cancelled_count` = 0) and (`kind` <> 'BUY' or `resolution_kind` = 'refunded')),
  CONSTRAINT `ck_service_success_at` CHECK (`successful_at_us` is null or `successful_at_us` > 0 and `stage` = 'completed' and `resolution_kind` is null and `refund_entry_id` is null and `cancelled_count` = 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `discount_redemptions` (
  `discount_id` int(11) NOT NULL,
  `service_operation_id` bigint(20) unsigned DEFAULT NULL,
  `userid` bigint(20) NOT NULL,
  `state` enum('held','consumed','released','restored') NOT NULL,
  `held_at` datetime(6) NOT NULL,
  `consumed_at` datetime(6) DEFAULT NULL,
  `released_at` datetime(6) DEFAULT NULL,
  `restored_at` datetime(6) DEFAULT NULL,
  `terminal_reason` varchar(64) DEFAULT NULL,
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `wallet_pay_id` int(11) DEFAULT NULL,
  `gift_message_id` bigint(20) unsigned DEFAULT NULL,
  `wallet_owner_row_id` int(11) DEFAULT NULL,
  `wallet_facts` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `wallet_entry_id` bigint(20) unsigned DEFAULT NULL,
  `award_key` varchar(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `award_state` enum('reserved','earned','released') CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `award_active_key` varchar(64) CHARACTER SET ascii COLLATE ascii_bin GENERATED ALWAYS AS (if(`award_state` in ('reserved','earned'),`award_key`,NULL)) STORED,
  `service_reward_toman` bigint(20) unsigned DEFAULT NULL,
  `recovery_order_at` datetime(6) NOT NULL DEFAULT current_timestamp(6),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_discount_service` (`discount_id`,`service_operation_id`),
  UNIQUE KEY `uq_discount_wallet_pay` (`wallet_pay_id`),
  UNIQUE KEY `uq_discount_gift_message` (`wallet_owner_row_id`,`gift_message_id`),
  UNIQUE KEY `uq_discount_wallet_entry` (`wallet_entry_id`),
  UNIQUE KEY `uq_discount_award_active` (`award_active_key`),
  KEY `idx_discount_operation` (`service_operation_id`,`discount_id`),
  KEY `idx_discount_quota` (`discount_id`,`state`,`userid`),
  KEY `idx_discount_user_quota` (`discount_id`,`userid`,`state`),
  KEY `idx_discount_recovery` (`state`,`recovery_order_at`,`id`),
  CONSTRAINT `fk_discount_redemption_rule` FOREIGN KEY (`discount_id`) REFERENCES `discounts` (`id`),
  CONSTRAINT `fk_discount_redemption_service` FOREIGN KEY (`service_operation_id`) REFERENCES `service_operations` (`id`),
  CONSTRAINT `ck_discount_redemption_state` CHECK ( (`state`='held' AND `consumed_at` IS NULL AND `released_at` IS NULL AND `restored_at` IS NULL AND `terminal_reason` IS NULL) OR (`state`='consumed' AND `consumed_at` IS NOT NULL AND `released_at` IS NULL AND `restored_at` IS NULL AND `terminal_reason` IS NULL) OR (`state`='released' AND `consumed_at` IS NULL AND `released_at` IS NOT NULL AND `restored_at` IS NULL AND `terminal_reason` IS NOT NULL) OR (`state`='restored' AND `consumed_at` IS NOT NULL AND `released_at` IS NULL AND `restored_at` IS NOT NULL AND `terminal_reason` IS NOT NULL)),
  CONSTRAINT `fk_discount_redemption_wallet_pay` FOREIGN KEY (`wallet_pay_id`) REFERENCES `pays` (`id`),
  CONSTRAINT `fk_discount_redemption_wallet_entry` FOREIGN KEY (`wallet_entry_id`) REFERENCES `wallet_entries` (`id`),
  CONSTRAINT `ck_discount_award` CHECK ((award_key IS NULL AND award_state IS NULL) OR (award_key IS NOT NULL AND award_key REGEXP '^[a-f0-9]{64}$' AND award_state IS NOT NULL AND ((award_state IN ('reserved','earned') AND state IN ('held','consumed')) OR (award_state='released' AND state IN ('released','restored','consumed'))))),
  CONSTRAINT `ck_discount_redemption_source` CHECK ((service_operation_id IS NOT NULL AND wallet_pay_id IS NULL AND gift_message_id IS NULL AND wallet_owner_row_id IS NULL AND wallet_facts IS NULL AND ((service_reward_toman IS NULL AND wallet_entry_id IS NULL) OR (service_reward_toman IS NOT NULL AND service_reward_toman>0 AND service_reward_toman<=4294967295 AND ((state='consumed' AND wallet_entry_id IS NOT NULL) OR (state IN ('held','released') AND wallet_entry_id IS NULL))))) OR (service_operation_id IS NULL AND service_reward_toman IS NULL AND ((wallet_pay_id IS NULL) <> (gift_message_id IS NULL)) AND wallet_owner_row_id IS NOT NULL AND wallet_owner_row_id>0 AND wallet_facts IS NOT NULL AND json_valid(wallet_facts) AND ((state='consumed' AND wallet_entry_id IS NOT NULL) OR (state IN ('held','released') AND wallet_entry_id IS NULL))))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `discount_allowance_adjustments` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `discount_id` int(11) NOT NULL,
  `userid` bigint(20) DEFAULT NULL,
  `actor_userid` bigint(20) NOT NULL,
  `kind` enum('user_grant','remaining_edit') NOT NULL,
  `source_ref` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `input_ref` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `amount` bigint(20) NOT NULL,
  `previous_remaining` int(11) DEFAULT NULL,
  `created_at` datetime(6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_discount_allowance_source` (`source_ref`),
  UNIQUE KEY `uq_discount_allowance_input` (`input_ref`),
  KEY `idx_discount_allowance_user` (`discount_id`,`userid`,`kind`),
  CONSTRAINT `fk_discount_allowance_rule` FOREIGN KEY (`discount_id`) REFERENCES `discounts` (`id`),
  CONSTRAINT `ck_discount_allowance_kind` CHECK ((`kind`='user_grant' AND `userid` IS NOT NULL AND `amount`>0 AND `previous_remaining` IS NULL) OR (`kind`='remaining_edit' AND `userid` IS NULL AND `amount`>=-1 AND `previous_remaining` IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `service_plan_changes` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `lock_key` varchar(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `source_order_id` int(11) NOT NULL,
  `plan_id` int(11) NOT NULL,
  `server_id` int(11) NOT NULL,
  `provider` varchar(24) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `state` varchar(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT 'prepared',
  `intent_json` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `idx_shared_plan_lock_state` (`lock_key`,`state`,`id`),
  KEY `idx_shared_plan_order` (`source_order_id`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `setting` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `type` varchar(500) NOT NULL,
  `value` text NOT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_setting_type` (`type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `users` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `userid` bigint(20) NOT NULL,
  `name` varchar(100) NOT NULL,
  `username` varchar(100) NOT NULL,
  `wallet` int(11) NOT NULL DEFAULT 0,
  `date` varchar(50) NOT NULL,
  `phone` varchar(16) DEFAULT NULL,
  `phone_verification_source` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL,
  `phone_verified_at` datetime(6) DEFAULT NULL,
  `refered_by` bigint(20) DEFAULT NULL,
  `step` varchar(1000) NOT NULL DEFAULT 'none',
  `freetrial` varchar(10) DEFAULT NULL,
  `isAdmin` tinyint(1) NOT NULL DEFAULT 0,
  `first_start` varchar(10) DEFAULT NULL,
  `temp` longtext DEFAULT NULL,
  `is_agent` int(11) NOT NULL DEFAULT 0,
  `discount_percent` varchar(1000) DEFAULT NULL,
  `agent_date` int(11) NOT NULL DEFAULT 0,
  `spam_info` varchar(500) DEFAULT NULL,
  `marketing_consent` tinyint(1) DEFAULT NULL,
  `marketing_revision` bigint(20) NOT NULL DEFAULT 0,
  `marketing_changed_at` datetime(6) DEFAULT NULL,
  `marketing_reenabled_by` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `idx_users_userid_v1` (`userid`),
  KEY `idx_users_is_agent_v1` (`is_agent`),
  KEY `idx_users_date_v1` (`date`),
  KEY `idx_users_refered_by_v1` (`refered_by`),
  KEY `idx_users_wallet_v1` (`wallet`),
  CONSTRAINT `ck_users_marketing_preference` CHECK ((`marketing_consent` IS NULL AND `marketing_revision`=0 AND `marketing_changed_at` IS NULL) OR (`marketing_consent` IS NOT NULL AND `marketing_consent` IN (0,1) AND `marketing_revision`>0 AND `marketing_changed_at` IS NOT NULL)),
  CONSTRAINT `ck_users_marketing_reenabled` CHECK (`marketing_reenabled_by` IS NULL OR (`marketing_consent` IS NOT NULL AND `marketing_consent`=0 AND `marketing_reenabled_by`>0)),
  CONSTRAINT `ck_users_phone_verification` CHECK ((`phone_verification_source` IS NULL AND `phone_verified_at` IS NULL) OR (`phone_verification_source` IS NOT NULL AND `phone_verification_source`='telegram_contact' AND `phone_verified_at` IS NOT NULL AND `phone` IS NOT NULL AND `phone` REGEXP '^[+][1-9][0-9]{1,14}$'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `wallet_adjustments` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `source_type` varchar(32) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `source_id` varchar(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `entry_no` tinyint(3) unsigned NOT NULL,
  `actor_userid` bigint(20) NOT NULL,
  `target_userid` bigint(20) NOT NULL,
  `telegram_update_id` bigint(20) NOT NULL,
  `source_chat_id` bigint(20) NOT NULL,
  `source_message_id` bigint(20) NOT NULL,
  `adjustment_type` varchar(16) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `amount_toman` int(10) unsigned NOT NULL,
  `before_balance` int(11) NOT NULL,
  `after_balance` int(11) NOT NULL,
  `reason` varchar(500) NOT NULL,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_wallet_source_entry` (`source_type`,`source_id`,`entry_no`),
  UNIQUE KEY `uq_wallet_telegram_entry` (`telegram_update_id`,`entry_no`),
  KEY `idx_wallet_target` (`target_userid`,`created_at`),
  KEY `idx_wallet_actor` (`actor_userid`,`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `wallet_entries` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `source_kind` varbinary(32) NOT NULL,
  `source_ref` varbinary(128) NOT NULL,
  `leg` int(10) unsigned NOT NULL,
  `user_row_id` int(11) NOT NULL,
  `userid` bigint(20) NOT NULL,
  `delta_toman` bigint(20) NOT NULL,
  `balance_before` bigint(20) NOT NULL,
  `balance_after` bigint(20) NOT NULL,
  `actor_userid` bigint(20) NOT NULL,
  `created_at` datetime(6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_wallet_entry_source` (`source_kind`,`source_ref`,`leg`),
  KEY `idx_wallet_entry_user` (`userid`,`id`),
  CONSTRAINT `ck_wallet_entry_arithmetic` CHECK (`balance_after` = `balance_before` + `delta_toman`),
  CONSTRAINT `ck_wallet_entry_nonzero` CHECK (`delta_toman` <> 0 or `source_kind` = 'opening')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*M!100616 SET NOTE_VERBOSITY=@OLD_NOTE_VERBOSITY */;
