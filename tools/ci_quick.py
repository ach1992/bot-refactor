#!/usr/bin/env python3
"""Current Stable PHP 8.5 functional acceptance without pre-Stable execution.

The test roster covers representative *current* customer, operator, money,
subscription, Native and Telegram workflows. Tests use isolated disposable
socket-only MariaDB and loopback providers, not production resources.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import package_current
import ci_impact
import ci_content
import service_matrix

ROOT = Path(__file__).resolve().parents[1]

# Schedule long-running suites first (observed current CI runtimes), then the
# remaining suites. This is a priority order, not a dependency or selection
# rule: every suite still runs on its own disposable fixtures.
NATIVE_TESTS = (
    *((name, "test_wallet_first_service_execution.py") for name in ci_impact.SERVICE_VARIANTS),
    *((name, "test_current_customer_routes.py") for name in ci_impact.CUSTOMER_VARIANTS),
    ("current_promotion_commerce", "test_current_promotion_commerce.py"),
    *((name, "test_post_v9_delete_recovery.py") for name in ci_impact.DELETE_VARIANTS),
    ("wallet_first_manual", "test_wallet_first_manual.py"),
    ("current_referral_settings", "test_current_referral_settings.py"),
    ("broadcast_delivery", "test_post_v9_broadcast_delivery.py"),
    ("payment_ux", "test_post_v9_payment_ux_lifecycle.py"),
    ("current_wallet_promotions", "test_current_wallet_promotions.py"),
    *((name, "test_post_v9_gateway_rules.py") for name in ci_impact.GATEWAY_VARIANTS),
    ("payment_policy", "test_payment_policy.py"),
    ("manual_checkout_conversation", "test_manual_checkout_conversation.py"),
    ("wallet_first_hosted", "test_wallet_first_hosted.py"),
    ("current_sales_discount", "test_current_sales_discount.py"),
    ("pasarguard_http", "test_post_v9_pasarguard_client.py"),

    ("wallet_first_ledger", "test_wallet_first_ledger.py"),
    ("wallet_first_credit", "test_wallet_first_credit.py"),
    ("wallet_first_funding", "test_wallet_first_funding.py"),
    ("wallet_first_retirement", "test_wallet_first_retirement.py"),
    ("wallet_first_fresh_schema", "test_wallet_first_fresh_schema.py"),
    ("message_storage_migration", "test_message_storage_migration.py"),
    ("order_receipt_storage", "test_order_receipt_storage.py"),
    ("payment_storage_migration", "test_payment_storage_migration.py"),
    ("current_database_isolation", "test_current_database_isolation.py"),
    ("current_storage_integrity", "test_current_storage_integrity.py"),
    ("current_automatic_backup", "test_current_automatic_backup.py"),
    ("current_payment_readiness", "test_post_v9_payment_readiness.py"),
    ("current_audience_promotions", "test_current_audience_promotions.py"),
    ("current_support", "test_current_support.py"),
    ("current_channel_exemption", "test_current_channel_exemption.py"),
    ("current_subscription_actions", "test_current_subscription_actions.py"),
    ("renewal_consent", "test_renewal_consent.py"),
    ("native_import_name_reuse", "test_post_v9_import_name_reuse.py"),
    ("native_import_alias_duplicate", "test_post_v9_import_alias_duplicate.py"),
    ("operational_report_fanout", "test_operational_report_fanout.py"),
    ("operational_report_outbox", "test_operational_report_outbox.py"),
    ("direct_gift_native", "test_post_v9_direct_gift_native.py"),
    ("scheduled_gift_native", "test_post_v9_scheduled_gift_native.py"),
    ("indexed_payment_locks", "test_post_v9_payment_lock_scope.py"),
    ("admin_wallet", "test_post_v9_admin_wallet.py"),
    ("nonpaid_trial_bulk", "test_post_v9_nonpaid_routes.py"),
    ("subscription_status_copy", "test_post_v9_subscription_status_detail.py"),
    ("management_menu_context", "test_unified_management_menus.py"),
    ("payment_api_admin", "test_post_v9_payment_api_admin.py"),
    ("onboarding", "test_post_v9_onboarding.py"),
    ("agency_current", "test_post_v9_agency.py"),
    ("api_staff_permissions", "test_post_v9_api_staff_digest.py"),
    ("browser_feedback", "test_post_v9_browser_feedback.py"),
    ("broadcast_history_cleanup", "test_broadcast_history_cleanup.py"),
    ("storage_maintenance", "test_storage_maintenance.py"),
    ("broadcast_automation", "test_broadcast_automation.py"),
    ("broadcast_composer", "test_broadcast_composer.py"),
)

OTHER_TESTS = (
    ("phone_assurance", ("php", "tools/test_phone_assurance.php"), "stdout"),
    ("ci_impact", ("python3", "tools/test_ci_impact.py"), "stdout"),
    ("installed_runtime_verification", ("python3", "tools/test_verify_installed_runtime.py"), "stdout"),
    ("updater_foundation", ("php", "tools/test_updater_foundation.php"), "stdout"),
    ("updater_database", ("python3", "tools/test_updater_activation.py"), "stdout"),
    ("public_health", ("python3", "tools/test_post_v9_public_health.py"), "stdout"),
    ("bootstrap_privacy", ("python3", "tools/test_next_bootstrap_privacy.py"), "stdout"),
    ("webhook_config", ("python3", "tools/test_post_v9_webhook_config.py", "--run-disposable"), "stdout"),
    ("backup_http_privacy", ("python3", "tools/test_backup_hotfix_http.py"), "stdout"),
    ("telegram_e2e_driver", ("python3", "tools/test_telegram_e2e.py"), "stdout"),
    ("telegram_endpoint", ("php", "tools/test_telegram_endpoint.php"), "stdout"),
    ("current_native_provenance", ("python3", "tools/test_current_native_provenance.py"), "stdout"),
    ("simple_server_display", ("php", "tools/test_simple_server_display.php"), "stdout"),
    ("wallet_transfer", ("python3", "tools/test_post_v9_wallet_transfer.py",
        "--run-disposable"), "report"),
    ("evidence_http_privacy", ("python3", "tools/test_post_v9_evidence_http_diagnostics.py"), "report"),
    ("cron_runner", ("python3", "tools/test_post_v9_cron_runner.py"), "report"),
    ("payment_reference", ("python3", "tools/test_post_v9_payment_identity.py"), "stdout"),
    ("wallet_callback_dispatch", ("python3", "tools/test_post_v9_wallet_callback_dispatch.py"), "stdout"),
    ("telegram_log_privacy", ("php", "-n", "tools/test_post_v9_telegram_log_privacy.php"), "stdout"),
    ("telegram_presentation", ("php", "tools/test_post_v9_telegram_presentation.php"), "stdout"),
    ("telegram_html_callsite_parity", ("python3", "tools/test_post_v9_telegram_html_callsite_parity.py"), "stdout"),
    ("current_copy_ownership", ("python3", "tools/test_post_v9_current_copy_ownership.py"), "stdout"),
    ("current_context_parity", ("python3", "tools/test_post_v9_context_catalog_parity.py"), "stdout"),
    ("main_menu_wire_parity", ("python3", "tools/test_post_v9_main_menu.py"), "stdout"),
    ("current_web_copy_parity", ("python3", "tools/test_post_v9_web_copy_parity.py"), "stdout"),
    ("telegram_html_wallet_reports",
     ("python3", "tools/test_post_v9_telegram_html_wallet_reports.py"), "stdout"),
    ("telegram_html_composed_notices",
     ("python3", "tools/test_post_v9_telegram_html_composed_notices.py"), "stdout"),
    ("telegram_html_management_gift",
     ("python3", "tools/test_post_v9_telegram_html_management_gift.py"), "stdout"),
    ("telegram_html_plan_prompts",
     ("python3", "tools/test_post_v9_telegram_html_plan_prompts.py"), "stdout"),
)


# Replaced execution families must be covered by affirmative named cases,
# not merely removed from the roster. See docs/CI-VALIDATION.md.
SERVICE_REQUIRED_CASES = {
    'core': (
        'discount_subject_supersession_releases_original_hold',
        'missing_current_report_attempt_no_legacy_fallback',
        'actual_long_checkout_and_auto_renew_storage_bound',
        'current_schema_source_execution_without_migrations',
        'five_real_wallet_callbacks_owner_schema_and_replay_fences',
        'actual_low_wallet_callback_switch_to_manual',
        'invalid_native_names_never_debit_or_allocate',
        'retired_external_renewal_and_provider_denied',
        'actual_bulk_checkout_draft',
        'actual_custom_draft_and_review_completion_truth',
        'receipt_projection_original_funding_service_and_delivery',
        'service_report_original_receipt_and_wallet_debit',
        'part_temporary_rejection_auto_retries_without_replaying_siblings',
        'receipt_projection_resolved_original_never_reopened',
        'physical_change_retires_current_draft_not_historical_receipt',
        'funded_buy_allows_actual_credential_rotation',
        'pre_dispatch_native_target_equality_not_our_effect',
        'actual_renew_checkout_draft',
        'actual_scoped_day_manual_checkout_draft',
        'actual_scoped_volume_manual_checkout_draft',
        'historical_prepaid_claim_no_adoption_or_new_effect',
        'automatic_renewal_without_historical_table',
        'subject_entitlement_native_units_unknown_unlimited_and_exact_percent',
        'full_success_clock_atomic_replay',
        'full_success_activity_actual_auto_campaign_quote_admission_and_completion',
        'commercial_quote_auto_wallet_sufficiency_native_oracle',
        'automatic_renewal_alias_single_charge_original_notice',
        'terminal_automatic_renewal_and_low_wallet_report_retention',
        'historical_automatic_report_duplicate_original_restore_and_blocked_source',
        'paid_multipart_retention_requires_elapsed_retry_and_serial_history',
        'gateway_history_counts_only_actual_completed_automatic_renewal',
        'actual_auto_renewal_sales_once_despite_delivery_and_report_retries',
        'actual_external_sale_not_double_counted_as_wallet_or_delivery',
        'actual_full_refund_not_service_sale',
        'actual_partial_checkout_sale_uses_exact_original_refund',
        'actual_checkout_lifecycle_refund_and_retained_partial',
        'alias_fence_and_lost_put_absolute_addons',
        'local_commit_failure_recovery',
        'reset_ack_with_new_traffic_no_repeat_on_put_outage',
        'manual_rejection_cancels_original_and_recovers_notice_without_money',
        'actual_private_operator_delivery_and_report_confirmation_once',
        'unknown_delivery_part_visible_even_with_pending_aggregate',
    ),
    'subject-evidence': (
        'renewal_original_subject_proof_and_unknown_fallback',
        'renewal_original_receipt_subject_proof_and_replay',
        'success_payment_history_original_receipt_wallet_and_unknown',
        'payment_lifecycle_actual_receipt_and_retained_event_clocks',
        'service_payment_choice_actual_campaign_coupon_wallet_manual_hosted',
        'current_transaction_tier_original_quote_and_coupon_stage',
        'candidate_milestone_original_reservation_and_success',
        'service_reward_net_debit_milestone_independent_credit_recovery',
        'service_reward_actual_receipt_cancel_release_and_retry',
        'service_reward_subject_quota_hold_release_consumption',
        'service_reward_partial_item_exact_refund_and_credit_recovery',
        'service_reward_recovery_fairness_after_persistent_failure',
        'service_reward_concurrent_customer_milestone_original_admissions',
        'service_reward_concurrent_global_and_customer_allowances',
        'service_reward_import_origin_independent_lock_scope',
        'service_reward_physical_alias_allowance_and_ordinary_checkout',
        'service_reward_zero_commercial_fixed_percent_stack_and_replay',
        'service_reward_automatic_renewal_verified_net_debit',
        'retained_history_tiers_customer_and_subject',
        'same_subscription_history_actual_quote_admission_continuity',
        'verified_topup_original_credit_continuity_and_reconsent',
        'same_reference_explicit_route_reset_and_requalification',
        'same_reference_ended_entitlement_resets_and_requalifies',
        'exact_subject_conditions_manual_coupon_automatic_revalidation_and_unknown',
        'verified_current_cycle_purchase_renewal_extension_and_external_unknown',
    ),
    'plan-recovery': (
        'current_draft_scoped_to_own_plan_journal',
        'plan_prewrite_outage_and_abandoned_preparation_recover_without_manual_hold',
        'cancelled_plan_retention_preserves_original_identity_and_committed_evidence',
        'native_mutation_replay_history_has_no_lifetime_count_ceiling',
        'plan_lost_ack_recovers_with_current_rotated_credential',
        'plan_correction_prewrite_outage_does_not_consume_dispatch',
        'paid_selector_locked_eligibility_both_roles_and_independent_admin_authority',
        'unresolved_plan_intent_blocks_new_debit',
    ),
    'resolution': (
        'resolution_refund_after_logical_server_delete',
        'resolution_full_refund_once_and_reports',
        'stalled_funded_worker_visible_without_failure_code',
        'resolution_partial_buy_exact_allocation_and_delivery',
        'resolution_existing_native_blocks_refund_and_immediate_retry',
        'resolution_independent_native_state_and_unrelated_field',
        'resolution_close_releases_account_and_next_operation',
        'resolution_edit_refund_and_known_applied_fence',
        'resolution_auto_renewal_service_only_and_reenable',
    ),
    'referral': (
        'referral_excludes_current_agent',
        'referral_excludes_agent_bulk',
        'referral_customer_purchase_agent_inviter_eligible',
        'referral_actual_setting_route_purchase_completion',
        'referral_actual_funding_actor_common_audience',
    ),
    'commerce': (
        'campaign_bulk_native_entitlements_once_and_pinned_after_pause',
        'campaign_manual_renewal_and_addons_native_units',
        'promotion_managed_current_base_price_before_admission',
        'campaign_auto_renewal_uses_same_funding_and_native_pipeline',
        'zero_commercial_actual_checkout_native_delivery_reports',
        'actual_addon_current_agency_pricing_and_draft_guard',
        'positive_addons_shared_configured_method_eligibility',
        'addon_admin_semantic_conflicts_and_concurrent_writes',
        'positive_addon_admission_conflict_and_original_settlement',
        'ordinary_zero_commercial_origin_survives_demotion',
        'discounted_and_zero_allocated_bulk_commercial_origin',
        'managed_addon_policy_revocation_blocks_new_funding',
        'zero_managed_free_confirmation_no_monetary_methods',
        'actual_auto_renew_current_agency_policy',
        'manual_receipt_original_frozen_quote',
        'exact_subunit_wizard_checkout_native_delivery_renew_and_auto',
        'exact_subunit_agent_bulk_ratio_and_fixed_grants_reports',
        'exact_subunit_coupon_stack_remove_original_receipt_and_settlement',
    ),
    'names': (
        'physical_generated_name_collision_before_dispatch_only',
        'imported_physical_names_paid_explicit_generated_bulk_deleted_and_attachment',
        'import_create_physical_lock_read_committed_and_original_fence',
    ),
    'payment-actions': (
        'single_wallet_and_staff_dispatch_all_original_subjects',
    ),
    'delivery-identity': (
        'new_delivery_due_immediately_and_failed_preflight_yields',
        'customer_photo_text_ack_identity_and_independent_sibling',
    ),
    'reports': (
        'discount_terminal_report_before_first_send',
        'discount_report_funded_completion_delivery_same_message_retry',
        'discount_bulk_terminal_report',
        'terminal_customer_delivery_retention_preserves_conversion_reports_and_unknown_history',
        'discount_full_refund_restores_and_revises_report',
        'discount_zero_price_full_no_effect_restoration',
        'discount_partial_refund_keeps_consumption',
        'terminal_partial_buy_delivery_retention_preserves_original_refund',
        'terminal_service_edit_delivery_retention_preserves_original_audit',
        'discount_uncertain_then_404_keeps_consumption',
        'logical_report_final_before_first_send',
        'logical_report_exact_edit_recovers_and_keeps_same_identity',
        'logical_report_compact_predecessors_and_original_ack',
        'logical_report_deleted_message_replaced_once',
        'logical_report_unknown_send_isolated_from_service_and_peer',
        'logical_report_rate_limit_survives_multiple_revisions',
        'logical_report_transport_lease_independent_of_native',
        'historical_revision_original_predecessor_and_ack_binding',
    ),
}

DELETE_REQUIRED_CASES = {
    'callback': (
        'delete_lie_original_callback_held_and_original_native_attempt_once',
        'delete_lie_original_identity_resumed_without_duplicate_remote_delete',
        'delete_lie_repeated_callback_after_success_no_effect',
        'write_timeout_original_callback_held_and_original_native_attempt_once',
        'write_timeout_original_identity_resumed_without_duplicate_remote_delete',
        'write_timeout_repeated_callback_after_success_no_effect',
        'delete_lie_original_callback_held_and_original_native_attempt_once',
        'delete_lie_original_identity_resumed_without_duplicate_remote_delete',
        'delete_lie_repeated_callback_after_success_no_effect',
        'legacy_write_timeout_original_callback_held_and_original_native_attempt_once',
        'legacy_write_timeout_original_identity_resumed_without_duplicate_remote_delete',
        'legacy_write_timeout_repeated_callback_after_success_no_effect',
        'foreign_owner_cannot_delete_or_consume_native_intent',
        'concurrent_repeated_confirmation_waits_for_original_physical_account_lease',
    ),
    'recovery': (
        'created_verified_remote_deletion_retries_only_local_finalizer',
        'legacy_verified_remote_deletion_retries_only_local_finalizer',
        'replaced_incarnation_never_deleted_original_claim_resumes_once_restored',
        'zero_status_without_original_dispatched_deletion_cannot_trigger_native_delete',
        'native_permission_denied_requires_review_not_reconfirm_prompt',
        'post_delete_http200_foreign_native_incarnation_requires_review_not_retry',
        'shared_historical_physical_identity_blocks_before_order_fence_and_native_claim',
        'lost_remote_ack_and_failed_native_finality_recovered_without_second_delete',
    ),
    'claims': (
        'committed_claimed_before_dispatched_resumes_same_original_native_id',
        'committed_claimed_before_dispatched_resumes_already_absent',
        'failed_local_fence_rolls_back_uncommitted_native_claim_atomically',
        'manual_claimed_before_dispatch_owner_preserves_initial_capacity_pin',
        'manual_claimed_before_dispatch_admin_preserves_initial_capacity_pin',
        'cron_claimed_before_dispatch_owner_preserves_initial_capacity_pin',
        'cron_claimed_before_dispatch_admin_preserves_initial_capacity_pin',
        'old_unpinned_migrated_account_no_reserved_capacity_completes_without_slot',
        'old_unpinned_reserved_account_needs_proven_policy_before_recovery',
    ),
    'cron': (
        'ok_cron_original_in_flight_prevents_manual_duplicate_delete',
        'cron_success_finishes_once_without_user_duplicate_or_financial_effect',
        'delete_lie_cron_original_in_flight_prevents_manual_duplicate_delete',
        'delete_lie_cron_failure_requires_explicit_safe_reconfirmation_only',
        'write_timeout_cron_original_in_flight_prevents_manual_duplicate_delete',
        'write_timeout_cron_failure_requires_explicit_safe_reconfirmation_only',
        'cron_final_by_id_read_rejects_reactivated_native_before_remote_delete',
        'cron_native_deleted_sql_finality_failure_recovered_by_owner_without_capacity_change_or_second_delete',
        'cron_native_deleted_sql_finality_failure_recovered_by_admin_without_capacity_change_or_second_delete',
        'shared_physical_expiry_ok_finalizes_all_references_once',
        'shared_physical_expiry_write_timeout_finalizes_all_references_once',
        'shared_physical_expiry_local_failure_finalizes_all_references_once',
        'shared_physical_active_observation_prevents_expiry_deletion',
        'shared_physical_reactivated_final_read_and_recovery_do_not_delete',
        'shared_physical_expiry_secondary_funded_work_defers',
        'shared_physical_expiry_secondary_unpaid_work_retires_preserving_invoice',
    ),
}

REQUIRED_CURRENT_CASES = {
    "wallet_first_ledger": ("persisted_signed_openings_immutable_and_current_credit",),
    "wallet_first_fresh_schema": ("direct_addon_business_edits_generated_scope_and_conflict_isolation",
        "missing_discount_adjustment_input_unique_denied","missing_discount_recovery_index_denied","missing_origin_index_denied"),
    "current_storage_integrity": ("current_groups_and_original_sealed_identity",),
    "current_database_isolation": (
        "bot_states_cross_db_same_db","payment_keys_cross_db_same_db","panel_groups_cross_db_same_db",
        "server_display_cross_db_same_db","start_cross_db_same_db","writer_failure_release",
        "physical_journal_independence","selected_database_required",
        "actual_persisted_writers_own_scoped_lock","existing_execution_and_projection_lease_scope"),
    "current_subscription_actions": (
        "exact_owned","ambiguous_partial","literal_percent","literal_underscore",
        "my_scope","inactive","unauthorized_staff","staff_duplicate_exact",
        "stale_step","stale_temp","current_transition","protected_transition",
        "changed_subscription_url_not_original_success","revoked_provider_editor_can_cancel_own_draft",
    ),
    "agency_current": (
        "request_commits_before_send","independent_original_audience","request_known_failure_recovery_only",
        "callback_text_not_typed","decision_committed_with_original_notice","approval_notice_retry_only",
        "old_application_cannot_decide_new","unknown_not_blindly_resent","concurrent_exactly_one_decision",
        "request_outbox_failure_atomic","discount_preserves_other_scope","old_role_controls_cannot_cancel_pending",
        "same_actor_decline_retires_editor_independent_cleanup","decline_replay_no_second_notice_or_cleanup",
        "approval_cleanup_failure_does_not_block_result","stale_decline_retires_editor_without_false_rejection",
        "decline_preserves_unrelated_editor","stale_approval_preserves_newer_editor",
        "agency_original_generation_shared_at_creation","agency_original_generation_survives_retention",
        "agency_decision_uses_compacted_original_generation",
    ),
    "operational_report_outbox": (
        "independent_original_operational_duplicate_oracle",
        "operational_exact_duplicate_disposition_and_bytes",
        "operational_original_events_ack_and_replay_preserved",
        "operational_repeat_no_eligible_duplicate",
        "operational_tampered_duplicate_proof_fails_closed",
        "operational_restored_original_proof_is_terminal",
    ),
    "current_support": (
        "atomic_ticket_body_and_outbox_rollback",
        "durable_private_independent_audience_unknown_not_resent",
        "original_message_identity_and_private_ownership",
        "staff_reply_photo_ownership_and_rate_aware_retry",
        "closed_ticket_cannot_reopen_or_duplicate_rating_prompt",
        "customer_close_retires_matching_editor_despite_cleanup_failure",
        "other_actor_close_retires_obsolete_staff_reply_on_input",
        "staff_close_and_customer_obsolete_reply_only",
        "closed_ticket_preserves_unrelated_and_unavailable_editor",
        "bounded_stable_personal_and_staff_pagination",
        "current_recipient_revocation_skips_only_original_copy",
        "concurrent_submit_single_ticket",
        "concurrent_close_reply_linearization",
        "category_private_current_role_and_concurrent_create",
        "support_cancel_and_menu_do_not_clear_newer_editor",
        "legacy_attachment_and_long_history_preserved",
    ),
    "current_referral_settings": (
        "invalid_amount_cannot_enter_financial_policy","canonical_zero_positive_and_existing_money_bound",
        "cancel_and_reentry_fence_delayed_input","current_role_and_navigation",
        "delayed_old_update_cannot_consume_fresh_generation","idle_update_sequence_reset_does_not_expire_editor",
        "delayed_banner_input_preserves_fresh_generation",
        "concurrent_singleton_creation_one_setting","concurrent_same_editor_one_winner",
        "write_failure_and_ambiguous_existing_setting_not_success","banner_text_photo_and_stale_cancel_ownership",
        "old_cancel_home_and_panel_preserve_reentered_editors",
        "fresh_navigation_and_cleanup_failure_are_independent",
        "verified_home_replaces_owned_transient_after_editor_cleanup",
        "idle_reset_and_malformed_editor_escape","demoted_actor_can_leave_but_cannot_save",
        "replacement_editor_starts_share_opening_generation",
        "actual_ordinary_starts_require_admission_before_prompt",
        "failed_ordinary_start_never_publishes_prompt",
        "actual_typed_advances_require_current_editor",
        "panel_terminal_cleanup_exact_actor_and_idle_truth",
    ),
    "wallet_first_manual": (
        "attention_navigation_generation_replay_and_unknown_ack",
        "attention_publication_interleave_and_evidence_send_replay",
        "attention_cross_case_definite_rejection_keeps_active_projection",
        "attention_restored_admin_reopens_with_new_tracked_card",
        "bank_transfer_actual_issue_and_manual_approval",
        "actual_approver_owner_channel_reports_without_duplicate_money",
        "report_channel_malformed_financial_finality",
        "configured_username_case_normalization",
        "manual_rejection_dedup_owner_actor_channel_9001",
        "manual_rejection_dedup_owner_actor_channel_9002",
        "superseded_api_wallet_report_searchable_and_delivered",
        "gift_card_actual_issue_and_manual_approval",
        "manual_usdt_actual_issue_and_manual_approval",
        "manual_trx_actual_issue_and_manual_approval",
        "retired_timer_cannot_credit",
        "actual_bank_scan_without_staff_ack_service_invalidated",
        "bank_read_unavailable_persists_and_recovers_to_monitoring",
        "dispatched_bank_read_failure_retains_uncertain_effect",
        "gift_verify_unavailable_recovers_original_proof",
        "bank_review_horizon_remains_manual_not_unavailable",
        "actual_bank_outage_staff_distinction_shared_customer_view",
        "paid_receipt_terminal_projection_compaction_keeps_original_money_and_ack",
        "pinned_previous_source_roster_and_mixed_terminal_report_sources",
        "late_invalidated_operator_report_preserves_original_disposition",
        "issued_expired_storage_cutoff_preserves_late_money_once",
        "actual_gift_outage_staff_distinction_shared_customer_view",
        "receipt_outbox_atomic_rollback",
        "receipt_concurrent_original_winner",
        "receipt_late_ack_after_financial_commit",
        "receipt_rate_limit_and_independent_customer",
        "superseded_submitted_api_receipt_credits_without_service",
        "superseded_receiving_ack_and_recovery_all_photo_methods",
        "superseded_receipt_requires_verified_or_staff_approval",
        "typed_gift_claim_atomic_and_superseded_recovery",
        "superseded_unstarted_late_evidence_wallet_only_never_reopens",
        "pinned_deadline_nonextendable_grace_late_wallet_once",
        "source_issued_expiry_delayed_sms_exact_transfer_boundary_and_review",
        "superseded_started_receipt_preserves_original_family_and_money",
        "current_manual_approval_cooldown_preserves_configured_policy",
        "current_review_cooldown_does_not_block_original_recovery",
        "historical_payments_do_not_create_manual_cooldown",
        "api_maintenance_rotates_broken_pin_and_skips_historical_projection",
        "same_exact_sms_amount_with_competing_or_corrupt_original_never_auto_credits",
        "bank_filtered_search_resumes_after_page_budget",
        "superseded_unfunded_receipt_reject_without_archive",
        "actual_gift_proven_local_rollback_recovery_reject_denied",
        "bank_transfer_lost_receipt_ack_recovery_and_independent_report",
        "gift_card_lost_receipt_ack_recovery_and_independent_report",
        "manual_usdt_lost_receipt_ack_recovery_and_independent_report",
        "manual_trx_lost_receipt_ack_recovery_and_independent_report",
        "rejected_receipt_cannot_reopen_archive_callback_inert",
        "typed_gift_lost_receipt_ack_recovery",
    ),
    "wallet_first_hosted": (
        "hosted_paid_credit_retention_original_receipt",
        "hosted_bonus_retention_nextpay_preserves_original_receipt",
        "hosted_bonus_retention_zarinpal_preserves_original_receipt",
        "hosted_bonus_retention_nowpayments_preserves_original_receipt",
        "wallet_bonus_hosted_nextpay_verified_replay",
        "wallet_bonus_hosted_zarinpal_verified_replay",
        "wallet_bonus_hosted_nowpayments_verified_replay",
        "wallet_bonus_hosted_late_principal_only",
        "wallet_bonus_hosted_uncertain_retains_claim",
        "method_specific_hosted_bonus_selection_and_unknown_network",
        'discount_hosted_nextpay_funded_original_replay',
        'discount_hosted_zarinpal_funded_original_replay',
        'discount_hosted_nowpayments_funded_original_replay',
        'discount_hosted_late_original_replay',
        'discount_hosted_refused_original_replay',
        'discount_hosted_rejected_original_replay',
        'discount_hosted_uncertain_hold_and_no_reissue',
        "hosted_rejection_shared_outbox_late_verified_credit_no_service",
        "hosted_rejection_actual_actor_owner_channel",
        "hosted_rejection_preserves_independently_funded_service",
        "actual_public_nextpay_checkout_expiry_and_late_return",
        "actual_public_zarinpal_checkout_expiry_and_late_return",
        "actual_public_nowpayment_checkout_expiry_and_late_return",
        "actual_public_nextpay_cap_first_admission_and_original_settlement",
        "actual_public_zarinpal_cap_first_admission_and_original_settlement",
        "actual_public_nowpayment_cap_first_admission_and_original_settlement",
        "actual_public_nextpay_fallback_first_admission_and_original_settlement",
        "actual_public_zarinpal_fallback_first_admission_and_original_settlement",
        "actual_public_nowpayment_fallback_first_admission_and_original_settlement",
        "actual_browser_nowpayments_local_policy_validation_and_original_reopen",
        "actual_browser_current_config_not_request_snapshot_and_original_receipt",
        "signed_child_verified_exact_quote_once",
        "verified_hosted_payment_method_and_unknown_incoming_network",
        "verified_original_external_payment_distinct_from_topup_and_service_success",
        "actual_admission_lost_creation_original_secret_ipn_recovery_and_poll_once",
    ),
    "wallet_first_funding": (
        "duration_storage_boundary_before_wallet_debit",
        "custom_duration_overflow_refused",
        "trial_base_price_refused_at_issue_and_funding",
        "registered_native_gateway_same_engines_once",
        "registered_native_nonpaid_opaque_name_namespace",
        "registered_gateway_foreign_evidence_rejected_by_core",
        "registered_new_manual_method_same_credit_once",
    ),
    "wallet_first_retirement": (
        "checkout_command_schema_missing:wallet_schema_gate",
        "checkout_command_schema_partial:wallet_schema_gate",
        "checkout_command_schema_invalid:wallet_schema_gate",
        "accepted:schema_accepted",
    ),
}

# These suites expose single-scenario evidence rather than strict/off pairs.
REQUIRED_SCENARIOS = {
    "renewal_consent": (
        "migration_observed_baseline_and_fresh_schema",
        "continuous_fact_exact_boundary_and_unknown",
        "toggle_owner_cas_and_transaction_rollback",
        "re_enable_new_interval_and_independent_reference",
        "ordinary_change_preserves_and_clear_ends_interval",
        "service_success_clock_utc_and_rollback",
    ),
    "broadcast_composer": (
        "migration_rejects_conflict_and_preserves_admitted_unknown_history",
        "working_editor_does_not_create_draft_or_job",
        "private_preview_requires_ack_and_preserves_database",
        "approved_immediate_service_admitted_atomically",
        "dirty_exit_does_not_autosave",
        "explicit_save_resume_discard_and_physical_delete",
        "service_condition_rule_admission_without_draft_leak",
        "rule_edit_replaces_template_without_duplicate_rule",
        "preference_stats_readonly_and_explicit_restore",
        "exact_pre_p4_populated_schema_backup_restore_stage_and_financial_preservation",
        "actual_all_eight_purpose_mode_pairs_exact_private_approval_and_stale_replay",
        "obsolete_broadcast_authoring_callbacks_cannot_write",
        "actual_preview_retires_only_exact_old_controls_after_verified_new_approval",
        "current_composer_generation_editor_and_final_admission_atomic_rollback",
        "actual_media_forward_explicit_copy_and_exact_preview_ack",
        "named_group_identity_search_page_and_consumed_scoped_draft_return",
        "actual_occurrence_history_pagination_private_content_stop_and_future_edit",
        "rule_management_preserves_occurrence_cursor_and_exact_control_retirement",
        "rule_archive_retains_origin_search_list_after_state_change",
        "mixed_general_draft_cursor_exit_apply_and_physical_delete",
        "composer_role_and_actor_private_draft_approval_isolation",
        "legacy_dispatch_copy_preserves_only_explicit_supported_audience",
        "pre_cutover_pinned_maintenance_continues_without_reinterpreting_removed_target",
    ),
    "broadcast_automation": (
        "campaign_stage_adjacent_migration_preserves_independent_originals",
        "campaign_stage_atomic_draft_confirm_replay_and_native_queue",
        "campaign_stage_actual_ack_nonredemption_hold_restore_unknown_grace_post_end",
        "campaign_stage_copy_remaps_and_omitted_dependency_unresolved",
        "campaign_stage_parent_pause_resume_end_and_no_late_replay",
        "campaign_stage_missing_end_is_draft_only",
        "campaign_stage_completion_since_actual_ack_and_current_capacity",
        "campaign_stage_verified_original_success_ack_bounds_and_unknown_recipient_counts",
        "campaign_stage_cancel_in_flight_actual_ack_review_and_archived_removal",
        "campaign_stage_smart_deep_cleanup_retained_ack_and_unknown",
        "campaign_stage_waiting_edit_reconciles_grace_conditions_and_pause",
        "campaign_stage_group_dependencies_transitive_private_history_and_native_navigation",
        "campaign_stage_timeline_native_delivery_outcomes_and_compacted_history",
        "campaign_stage_native_composer_condition_tree_private_preview_and_atomic_confirm",
        "campaign_stage_copy_selection_review_and_stale_source",
        "oversized_broadcast_preview_exact_frozen_rows_purpose_revision_and_rollback",
        "oversized_marketing_group_exact_revision_and_recipient_policy",
        "oversized_automation_observe_true_false_unknown_review_and_atomic_occurrence",
        "oversized_automation_consumer_parameter_overhead_and_cooldown",
        "condition_episodes_consent_and_deep_cleanup_independence",
        "current_typed_working_save_revision_discard_confirm_replay_and_management",
        "typed_reviewed_future_condition_edit_preserves_existing_episode_and_occurrence",
        "current_discarded_future_edit_keeps_rule_and_prior_occurrence",
        "permanent_end_archive_and_independent_current_dispatch_stop",
        "terminal_automation_members_retention_preserves_occurrences_and_resume_fences",
        "terminal_automation_multiple_blocked_members_counted_as_records",
        "discarded_broadcast_draft_oracle_closure_horizon_replay_and_protected_history",
        "terminal_schedule_after_condition_edit_utc_cutoff_and_full_preservation",
    ),
    "current_channel_exemption": (
        "owner_operator_navigation","operator_add_remove_idempotent",
        "manager_revocation_before_write","support_customer_denied",
    ),
    "webhook_config": (
        "alpha_own_file_secret_global_config_pass",
        "beta_own_file_secret_global_config_pass",
        "cross_bot_shared_env_missing_wrong_denied_before_config",
        "non_post_denied_before_config",
        "invalid_or_absent_local_secret_fails_closed",
        "operational_log_excludes_secrets",
    ),
    "current_web_copy_parity": tuple(
        kind + ":" + case
        for kind in ("current", "synthetic")
        for case in ("html_context", "response_csrf_invalid", "response_login_denied",
            "response_register_received", "response_forgot_received", "response_action_unknown",
            "tab_and_link_switch_clear_previous_feedback", "password_visibility_round_trip",
            "all_forms_ajax_csrf_response_and_restore", "response_and_fallback_render_literal_text",
            "transport_and_decode_failure_restore_submission")
    ),
    "current_wallet_promotions": (
        "rich_wallet_gift_and_topup_mode_specific_terms_and_samples",
        "terminal promotion credit retention preserves exact report and receipt",
        "original held and later recovered promotion notice is not compacted",
        "all registered manual methods preserve nominal reward and original replay",
        "method-specific recharge selection admission settlement and replay",
        "method-specific recharge shared editor preview and exact saved terms",
        "tiered topup highest threshold capped original principal and replay",
        "historical topup tier original verified principal only and frozen replay",
        "topup_candidate_once_release_retry_earn_and_replay",
        "pending and recovered reward status, one truthful credit notice before or after recovery",
        "rate limited reward notice refreshes, unknown original never replays, recovery is separate",
        "direct gift, no fictitious payment/service, replay allowance and outbox",
        "top-up preview, exact admission, original receipt, principal+bonus and replay",
        "verified recharge activity principal actual UTC instant and unknown original evidence",
        "verified payment and recharge history method network and unknown proof",
        "verified credit calendar and consecutive success history",
        "original abandoned topup promotion payload compaction and preserved identity",
        "separate paid and promotional reporting",
        "stale quote denial and admitted policy immutability",
        "expired invoice releases allowance, late verified principal only",
        "principal survives overflow, fungible transfer, exact pending recovery",
        "top-up recovery fairness after persistent credit failure",
        "unknown prompt does not arm redemption",
        "concurrent final gift allowance",
        "gift guided draft, save/resume, preview, activate, pause, resume, end, archive",
        "top-up guided preview and activation",
        "guided audience cap priority and limits, pause preserves held invoice, archive preserves report",
        "invalid gift retry, coupon separation, overflow preserves allowance and back cancels",
        "wallet specific report filters, truthful labels and safe unused draft discard",
        "wallet allowance terminology is mode specific for new and saved rules",
        "legacy inline/classification and raw schedule retained; eligibility not broadened",
        "explicit legacy wallet expiry replacement agrees with preview, saved policy and admitted evidence",
        "wallet_inline_reference_graph_revision_original_gift_and_topup",
    ),
    "current_promotion_commerce": (
        "actual_oversized_automation_review_repeatable_snapshot_and_failure_ownership",
        "standalone_automation_routes_render_without_dispatch_management",
        "campaign_rich_settings_incomplete_copy_and_list_states",
        "campaign_large_composed_group_union_preview_and_activation",
        "campaign_large_catalogue_admission_historical_attribution_and_live_quota",
        "campaign_working_only_confirmed_selection_and_rollback",
        "campaign_explicit_save_resume_dirty_exit",
        "campaign_nested_group_stale_preview_and_atomic_activation",
        "campaign_explicit_resume_end_archive_and_retained_report",
        "campaign_upgrade_inventory_readonly_legacy_classification_and_inline",
        "campaign_native_tier_editor_exact_validation_preview_and_save",
        "campaign_guided_tier_threshold_effect_cap_cancel_remove_exact_parity",
        "campaign_guided_cycle_anchor_duration_cancel_exact_parity",
        "commercial_native_evaluation_current_proposed_selected_stale_authorization_readonly",
        "commercial_native_coupon_reward_evaluation_readonly",
        "commercial_native_all_service_routes_conditional_units_and_wallet_readonly",
        "commercial_native_evaluation_stale_original_returns_without_approval",
        "campaign_native_verified_history_basis_tier_editor",
        "campaign_native_candidate_cadence_cycle_editor",
        "reward_native_tier_editor_activation_and_empty_report",
        "group_schema_widen_preserves_live_data_and_unrelated_sessions",
        "group_every_condition_contextual_period_scope_edit_zero_and_preview_integrity",
        "group_equal_size_true_set_delta_restricted_search_readonly_stale_target",
        "group_explicit_draft_resume_resave",
        "group_numeric_selection_persian_dedup_paging_selected_only_search_and_exit_reset",
        "group_archived_similar_independent_creation",
        "group_large_working_selection_exceeds_legacy_text_capacity",
        "group_large_independent_predicates_preview_confirm_equal_delta_unknown",
        "group_oversized_composition_preview_confirm_saved_members_search_and_keyset",
        "group_verified_recharge_shared_editor_preview_confirm",
        "group_full_success_shared_editor_preview_confirm",
        "group_archive_complete_paginated_dependencies_restore_no_reactivation",
        "rich_nested_exact_history_windows_activity_counts_and_subscription_scope",
        "rich_commercial_full_literal_policy_forward_backward_sample_and_approval",
        "rich_unavailable_group_and_commercial_target_inspection_repair_no_mutation",
        "rich_coupon_mode_specific_financial_scope_and_legacy_projection",
        "rich_full_audience_paging_captured_count_stale_label_and_saved_detail",
        "actual_admin_group_builder_nested_conditions_and_permissions",
        "actual_admin_campaign_draft_preview_explicit_enable_and_stale_editor",
        "actual_typed_subject_transaction_editor_draft_preview_and_discard",
        "actual_editable_reward_preset_and_optional_campaign_association",
        "actual_reward_preset_persistence_reopen_and_edit",
        "catalogue_shared_eligible_projection_conditional_and_public_copy_without_holds",
        "actual_checkout_stacked_coupon_campaign_one_funding_and_report",
        "commercial_quote_strict_observation_identity_and_storage_failure_both_modes",
        "commercial_quote_missing_registry_identity_vs_known_rejection_both_modes",
        "commercial_quote_independent_policy_failures_and_shared_base",
        "coupon_unit_grants_independent_base_replace_remove_funding_and_report",
        "compatible_unit_coupon_on_zero_commercial_quote_no_debit",
        "cancelled_custom_draft_exact_cleanup_unknown_ack_and_truthful_replay",
        "campaign_last_slot_concurrent_hold_and_pause_preserves_issued",
        "campaign_priority_schedule_capacity_scope_and_no_silent_reprice",
        "campaign_full_saving_zero_money_commercial_order",
        "campaign_actual_report_filters",
        "campaign_custom_agent_price_stage_and_route_exclusion",
        "campaign_search_literal_term_and_current_editor",
        "campaign_full_refund_restores_both_rules_and_remaining_edit",
        "campaign_segment_revision_resume_end_archive_and_original_expiry",
        "promotion_first_admission_rechecks_standard_agency_bulk_custom_and_methods",
        "promotion_preview_revision_race_and_trial_only_fallback",
        "promotion_original_audience_attribution_overlap_history_limits_and_actual_report",
        "abandoned_purchase_original_terminal_nonfunding_and_shared_membership",
        "draft_retention_preserves_terminal_successor_statistics_projection_and_atomic_replay",
        "actual_inline_broadcast_prompt_generation_reuse_and_replacement_ack",
    ),
    "current_audience_promotions": (
        "oversized_subscription_scope_cartesian_exists_negation_and_locked_facts",
        "oversized_query_overhead_and_distinct_numeric_physical_row_identity",
        "individual_locked_and_set_selection_same_facts_and_keyset",
        "count_zero_window_unknown_and_registration_composition",
        "stored_local_valid_expiring_unlimited_and_exact_multi_scope",
        "net_sales_excludes_topups_and_unknown_windows",
        "reserved_trial_not_delivered_and_only_proven_abandoned",
        "recipient_moderation_independent_from_financial_membership",
        "malformed_policy_never_broadens_audience",
        "named_segment_authorized_cas_direct_edit_and_archive",
        "current_indexed_history_lock_serializes_only_relevant_customer",
        "integer_ratio_matches_unbounded_arithmetic_and_overflow",
        "current_transaction_tier_native_metric_boundaries_and_exact_labels",
        "combined_money_volume_days_exact_and_per_item",
        "explicit_caps_zero_unlimited_and_real_native_bound",
        "authoritative_commercial_routes_and_native_dimension_matrix",
        "advanced_fact_invalid_negation_rejected_before_text_not",
        "guided_promotion_frozen_condition_results_current_proposed_and_unknown",
        "full_success_history_original_routes_scope_time_net_quantity_and_unknown",
        "service_lifecycle_current_event_resolution_and_editor",
        "payment_lifecycle_typed_editor_and_invalid_boundary",
    ),
    "current_native_provenance": ("full_schema_shared_legacy_refs_and_native_identity",
        "historical_marzban_import_origin_survives_transfer","foreign_provider_origin_refused",
        "unlisted_historical_reference_denied","new_pasarguard_attachment_allowed_but_migration_anchor_immutable",
        "changed_owner_denied","tampered_historical_provenance_denied"),
    "current_storage_integrity": ("complete_source_dump_restores_original_evidence",
        "all_current_table_values_and_generated_columns_preserved",
        "identity_allocation_counters_preserved","all_declared_foreign_key_relationships_verified",
        "expired_spam_state_compacts_without_policy_change"),

    "current_automatic_backup": (
        "invalid_dump_junk_no_delivery_no_timestamp_advance",
        "invalid_dump_truncated_no_delivery_no_timestamp_advance",
        "invalid_dump_trailing_no_delivery_no_timestamp_advance",
        "invalid_dump_bad_hour_no_delivery_no_timestamp_advance",
        "invalid_dump_bad_minute_no_delivery_no_timestamp_advance",
        "invalid_dump_no_header_no_delivery_no_timestamp_advance",
        "invalid_dump_empty_no_delivery_no_timestamp_advance",
        "invalid_dump_failure_no_delivery_no_timestamp_advance",
        "current_native_archive_private_success",
        "current_space_hour_archive_private_success",
        "failed_delivery_no_advance_and_private_retry_cooldown",
        "future_schedule_no_early_send",
        "independent_scheduler_lock_and_successful_resume",
        "public_upload_boundary_and_unbounded_archive_plan",
        "multipart_actual_dump_reconstructs_exact_verified_zip",
        "multipart_partial_unknown_wrong_ack_and_rate_limit_resume_same_part",
        "multipart_complete_only_after_all_parts_acknowledged_and_private_cleanup",
        "multipart_destination_change_never_redirects_pending_archive",
        "multipart_same_size_corruption_never_acknowledged",
        "multipart_missing_archive_rebuilt_without_mixing_ids",
        "multipart_interrupted_staging_rebuilt_without_old_delivery",
        "multipart_unsafe_spool_rejected_without_outside_mutation",
        "multipart_actual_zip_above_50mb_default_limit_and_reconstruction",
        "multipart_manifest_invalid_json_rebuilds_and_completes",
        "multipart_manifest_invalid_structure_rebuilds_and_completes",
        "multipart_manifest_invalid_progress_rebuilds_and_completes",
        "multipart_manifest_read_preserves_checkpoint_and_completes",
        "multipart_manifest_short_preserves_checkpoint_and_completes",
        "multipart_checkpoint_write_preserves_checkpoint_and_completes",
        "multipart_checkpoint_rename_preserves_checkpoint_and_completes",
        "multipart_part_write_preserves_checkpoint_and_completes",
        "multipart_part_read_preserves_checkpoint_and_completes",
        "multipart_invalid_manifest_unsafe_child_preserved_until_resolution",
        "negative_control_detects_bypassed_validator",
        "negative_control_detects_bypassed_delivery",
    ),
    "direct_gift_native": (
        "changed_recipient_before_current_claim_no_effect",
        "same_authenticated_source_concurrent_current_claim_one_native_effect",
        "aliased_admin_claim_lockwait_repeatable_read",
        "aliased_admin_claim_lockwait_read_committed",
        "unresolved_native_write_hold_blocks_other_logical_order_admin",
        "completed_marker_reusable_only_after_distinct_authorized_wizard",
        "direct_gift_step_sql_failure_atomic_no_native_dispatch",
        "direct_gift_journal_sql_failure_atomic_no_native_dispatch",
    ),
    "scheduled_gift_native": (
        "r1a_interrupt_after_first_commit_durable_username_cursor",
        "r1a_insert_prepend_only_original_pending_username_edited",
        "r1a_late_added_user_explicitly_excluded",
        "r1a_reordered_final_cleanup_no_replay_and_no_orphans",
        "r1a_reorder_without_insertion_exactly_once_per_username",
        "r1a_deleted_pending_member_holds_without_substitution",
        "r1a_deleted_member_return_requires_operator_reconciliation",
        "r1a_legacy_cursor_reset_detected_by_independent_roster_progress",
        "r1a_legacy_inflight_without_snapshot_fails_closed",
        "r1a_ambiguous_provider_usernames_never_edited",
        "r1a_corrupt_roster_chunk_digest_no_external_replay",
        "r1a_large_roster_bounded_chunks_preserve_all_original_members",
        "r1a_parallel_cron_workers_one_remote_increment",
        "r1a_parallel_completion_lifecycle_consistent",
    ),

    "payment_api_admin": (
        "historical_revisions_all_current_fields_start_cancel_save_preserve_peers",
        "historical_revisions_preserve_aba_and_authenticated_source_watermark",
        "malformed_or_duplicate_revisions_denied_missing_legacy_map_supported",
        "chain_destination_validation_and_clear_manualUsdtWalletBEP20",
        "chain_destination_validation_and_clear_manualUsdtWalletERC20",
        "chain_destination_validation_and_clear_manualUsdtWalletTRC20",
        "chain_destination_validation_and_clear_manualTrxWallet",
        "payment_document_sql_failure_atomic_rollback",
        "payment_document_authentic_retry_after_rollback",
        "independent_payment_fields_read-committed",
        "independent_payment_fields_repeatable-read",
    ),

    "storage_maintenance": (
        "history_policy_default_off_legacy_independent_age_deep_confirmation",
        "automatic_smart_terminal_activity_horizon_atomic_checkpoint_pause_resume_manual_independence",
        "automatic_deep_explicit_revoke_and_retained_pin_uncertain_reports",
        "default_off_metadata_only_inventory_existing_roles",
        "storage_bot_settings_navigation_policy_generation_and_request_controls",
        "resumable_read_only_preview_pinned_horizon_actor_revision_and_contradictory_refs",
        "atomic_checkpoint_rollback_busy_payment_parallel_workers_and_exact_reports",
        "current_role_revocation_owner_cancel_and_history_keyset",
        "automatic_explicit_opt_in_revision_disable_and_no_duplicate_schedule",
        "same_database_lease_cross_database_independence",
        "malformed_advertising_evidence_blocks_only_its_own_target",
        "terminal_wallet_report_retention_keeps_original_ledger_ack_and_unknown",
        "historical_retry_lineage_rejects_each_contradiction_before_compaction",
        "historical_explicit_retry_after_accepts_elapsed_and_blocks_early_automatic_claim",
        "unrecognized_native_preparation_format_preserves_original_fields",
        "source_real_checkout_shape_and_ambiguous_originals_held",
        "source_real_whole_and_exact_draft_retention_and_protected_originals",
        "pinned_source_plan_phase_crash_resume_and_unknown_source_preserved",
        "cancelled_plan_preparation_busy_atomic_crash_horizon_and_explicit_automatic",
        "obsolete_import_preview_cache_atomic_delete_and_checkpoint_crash",
    ),
    "broadcast_history_cleanup": (
        "legacy_deep_reconfirmation_preserves_committed_prefix_and_smart_resumes",
        "smart_compaction_snapshot_exact_scope_and_restart_safe_preserved_management",
        "deep_compaction_preserves_report_and_unknown_exact_action_rejection",
        "cutoff_excludes_active_inflight_conflicting_and_newer_jobs",
        "private_telegram_preview_confirmation_and_cancelled_cohort_preservation",
        "cutoff_editor_validates_date_and_preserves_generation",
        "legacy_acknowledgement_kept_without_invented_denominator",
        "permission_revocation_stops_remaining_deletion_and_owner_reconfirms",
        "delete_and_progress_atomic_failure_recovery_no_financial_mutation",
        "ad_retention_atomic_bounded_exact_cohort_with_attribution_and_existing_deep_cleanup",
        "ad_retention_both_windows_unresolved_inconsistent_and_nonmeasurable_contracts",
        "ad_retention_original_ack_identity_and_resumed_cohort_after_deep",
        "ad_retention_partial_deep_finite_missing_ack_budget",
    ),
    "broadcast_delivery": (
        "retained_pin_deep_exact_unpin_then_ordinary_cleanup_preserves_unknown",
        "late_pin_rejection_reconfirms_changed_deep_scope",
        "definite_pin_rejection_preserves_prior_uncertainty",
        "pin_claim_and_uncertainty_marker_commit_or_rollback_together",
        "broadcast_edit_stale_or_replayed_generation_never_queues",
        "completed_edit_retention_keeps_cohort_counts_identity_and_management",
        "broadcast_edit_job_content_and_editor_commit_or_rollback_together",
        "broadcast_edit_current_role_and_real_caption_limit",
        "broadcast_edit_competing_staff_one_current_job",
        "broadcast_management_concurrent_same_action_one_job",
        "broadcast_named_group_revision_frozen_identity_and_current_moderation",
        "broadcast_shared_command_actor_content_job_bound_approval",
        "broadcast_marketing_consent_exact_actor_cas_purpose_and_dispatch_recheck",
        "broadcast_marketing_default_on_scoped_restore_provenance_and_fresh_optout",
        "broadcast_service_notice_independent_of_marketing_preference",
        "broadcast_marketing_text_default_purchase_without_optout_control",
        "broadcast_confirmation_authority_revoked_before_dispatch",
        "killed_after_outbound_before_ack_never_replays_recipient",
        "actual_html_text_and_raw_history_unchanged",
        "actual_media_caption_unknown_ack_not_retried_and_logged",
        "cancelled_job_cannot_claim_or_dispatch",
        "pause_cannot_rewind_durable_cursor",
        "all_ack_completion_committed_before_one_truthful_report",
        "zero_ack_forward_completion_not_misreported_as_success",
        "recipient_rejections_continue_with_only_recorded_ack_count",
        "recipient_exception_does_not_interrupt_other_recipients",
        "recipient_malformed_ack_does_not_interrupt_other_recipients",
        "recipient_malformed_id_does_not_interrupt_other_recipients",
        "recipient_wrong_recipient_ack_does_not_interrupt_other_recipients",
        "admin_notice_exception_cannot_stop_or_reopen_dispatch",
        "cancellation_during_dispatch_preserves_claim_and_no_completion",
        "rate_limit_checkpoint_survives_ticks_and_retries_exact_recipient",
        "explicit_rate_limit_without_wait_yields_one_tick_and_retries",
        "frozen_broadcast_truthful_ack_and_rejection_counts",
        "frozen_cancel_preserves_ack_and_classifies_unsent_recipients",
        "deferred_recipient_moderation_rechecked_before_retry",
        "ack_write_failure_isolated_strict",
        "database_claim_failure_recovers_without_unclaimed_send_strict",
        "failed_ack_count_cannot_report_zero_or_replay_strict",
        "ack_write_failure_isolated_nonthrowing",
        "database_claim_failure_recovers_without_unclaimed_send_nonthrowing",
        "failed_ack_count_cannot_report_zero_or_replay_nonthrowing",
        "completion_count_independent_of_current_audience_and_invalid_or_other_job_rows",
        "all_supported_media_use_original_file_caption_and_html",
        "shared_current_audience_progress_and_dispatch_all_groups",
        "actual_batch_boundary_resumes_all_405_recipients_once",
        "only_actual_blocked_user_marked_without_erasing_protected_steps",
        "all_current_message_actions_use_exact_original_target_and_html",
        "failed_unpin_never_falls_back_to_latest_message_and_continues",
        "edit_ack_must_identify_original_message",
        "confirmed_identical_edit_is_not_a_failure_or_a_resend",
        "message_action_killed_after_claim_recovers_next_without_replay",
        "message_action_cancellation_fences_every_recipient",
        "message_action_rate_limit_durable_pause_and_fifo_recovery",
        "message_action_failed_local_projection_isolated_strict",
        "message_action_failed_local_projection_isolated_nonthrowing",
        "invalid_or_historical_action_does_not_execute_or_starve_current_job",
        "message_action_failed_audience_read_recovers_strict",
        "message_action_failed_audience_read_recovers_nonthrowing",
        "message_action_inexact_claim_never_dispatches_strictsql_throwing",
        "message_action_full_unsigned_cursor_pause_finish_fifo_strictsql_throwing",
        "message_action_unsigned_kill_recovery_no_replay_strictsql_throwing",
        "message_action_inexact_claim_never_dispatches_strictsql_nonthrowing",
        "message_action_full_unsigned_cursor_pause_finish_fifo_strictsql_nonthrowing",
        "message_action_unsigned_kill_recovery_no_replay_strictsql_nonthrowing",
        "message_action_inexact_claim_never_dispatches_loosesql_throwing",
        "message_action_full_unsigned_cursor_pause_finish_fifo_loosesql_throwing",
        "message_action_unsigned_kill_recovery_no_replay_loosesql_throwing",
        "message_action_inexact_claim_never_dispatches_loosesql_nonthrowing",
        "message_action_full_unsigned_cursor_pause_finish_fifo_loosesql_nonthrowing",
        "message_action_unsigned_kill_recovery_no_replay_loosesql_nonthrowing",
        "message_action_unsigned_progress_routes_preserve_exact_identity",
        "named_broadcast_management_rows_native_pagination_and_original_content_preserved",
        "dispatch_private_content_truthful_current_edit_evidence",
        "dispatch_retained_management_counts_and_snapshot_group_identity",
    ),
    "nonpaid_trial_bulk": (
        "commercial_positive_price_denied_at_nonpaid_reservation",
        "actual_nonpaid_terminal_retention_preserves_original_trial_and_bulk_evidence",
        "actual_nonpaid_terminal_retention_keeps_recovered_unknown",
        "actual_nonpaid_retention_rejects_impossible_retry_delay_and_accepts_elapsed_retry",
        "trial_current_policy_and_entitlement_rechecked_before_reservation",
        "consumed_trial_entitlement_denied_at_reservation",
        "restricted_or_revoked_bulk_staff_denied_at_reservation",
        "actual_nonpaid_bulk_physical_name_collision_resolved_before_dispatch",
        "actual_trial_generated_name_collision_resolved_before_dispatch",
        "actual_exact_subunit_trial_native_delivery_and_replay",
        "strict_actual_nonpaid_imported_name_occupancy_alias_trial_and_bulk",
        "off_actual_nonpaid_imported_name_occupancy_alias_trial_and_bulk",
    ),
    "current_payment_readiness": (
        "fresh_empty_structure_ready_not_payment_configured",
        "select_only_account_cannot_write",
        "configured_current_methods_and_no_private_output_or_database_writes",
        "surplus_retired_and_generic_objects_warn_without_readiness_or_data_changes",
        "surplus_inventory_independent_of_required_schema_failure_and_reconciled_clean",
        "unavailable_database_inventory_distinguished_from_no_surplus",
        "retired_and_malformed_editor_history_diagnosed_without_payment_runtime_block",
        "explicit_exemptions_are_potential_not_actual_authorization",
        "explicit_positive_amount_alternative_is_potential_not_actual_authorization",
        "malformed_legacy_map_readiness_rejects_numeric_keys",
        "raw_policy_ambiguity_readiness_and_unrelated_method_isolation",
        "missing_check_nonunique_command_and_missing_foreign_key_block",
        "untrusted_manifest_commit_or_private_member_rejected_before_db",
        "tampered_and_symlinked_runtime_member_blocked",
        "unexpected_executables_and_index_shadow_rejected_without_reading_contents",
    ),
    "gateway_rules": (
        "current_service_history_funding_only_excluded_auto_renew_counted_once",
        "amount_caps_all_methods_inclusive_exemption_independent_and_bad_value_isolation",
        "amount_fallback_all_methods_inclusive_disabled_zero_identity_policy_and_exemptions",
        "malformed_active_legacy_map_denied_cap_fallback_exemption_and_modern_precedence",
        "no_financial_side_effects",
    ),
    "gateway_admin": (
        "canonical_admin_no_financial_side_effects",
        "canonical_amount_or_contact_real_admission_and_original_continuation",
        "canonical_admin_actual_editor_preview_save_stale_callbacks",
        "canonical_admin_named_staged_rule_create_cancel_confirm_dirty_exit",
        "canonical_admin_customer_subgroup_staged_confirm_cancel",
        "canonical_admin_rebase_requires_new_preview",
        "canonical_admin_support_cannot_edit_no_money_effect",
        "canonical_admin_nested_group_customer_phone_wizard",
        "canonical_admin_overlap_denied_and_explicit_discard",
        "canonical_admin_all_method_controls",
        "canonical_admin_typed_verification_path_explicit_mode_and_activation",
        "canonical_admin_authentic_source_current_role_and_target",
        "canonical_admin_transport_ack_replacement_cas_home",
        "canonical_admin_unconfirmed_form_refresh_never_consumes_input",
        "canonical_admin_unbound_preview_requires_positive_readback_and_cancel",
        "canonical_admin_literal_preview_and_saved_notice_html",
        "canonical_admin_numeric_ids_atomic_edit_and_full_preview",
        "canonical_admin_history_and_read_only_test",
        "canonical_saved_detail_test_and_quick_exemption_add_search_remove_no_money",
        "canonical_quick_exemption_explicit_paused_multiple_and_rebase",
        "canonical_quick_exemption_abandoned_activation_and_deleted_path_recreation",
        "canonical_quick_exemption_full_delta_across_paths_and_rebase",
        "canonical_quick_exemption_distinct_paginated_selection_exact_target",
        "canonical_duplicate_policy_raw_selector_first_admission_original_continuation",
        "canonical_duplicate_policy_locked_save_rejected_unrelated_write_preserves_raw",
        "canonical_duplicate_flag_isolated_and_unrelated_duplicate_members_preserved",
    ),
    "payment_ux": tuple(
        f"cancel_receipt_{mode}_{method}_{api}_actual_route"
        for mode in ("standard","custom","renew","day","volume","topup")
        for method,api in (("bank_transfer",0),("bank_transfer",1),
                           ("gift_card",0),("gift_card",1),("manual_usdt",0),("manual_trx",0))
    ) + ("delayed_typed_gift_unknown_ack_new_generation_fenced",),
    "manual_checkout_conversation": (
        "committed_topup_selector_recovery_exact_owner_no_second_draft",
        "completed_topup_is_not_cancelled_editor",
        "staff_monitoring_actions_and_original_evidence_negative_fence",
        "unified_method_issue_exact_owner_and_retained_invoice",
        "prompt_reuse_and_exact_cancel_no_financial_cancellation",
        "chronological_evidence_feedback_exact_ack_retires_only_previous_prompt",
        "owner_waiting_copy_survives_receipt_state_projection",
        "same_receipt_status_and_separate_actual_credit_notification",
        "definite_receipt_target_loss_explicit_recovery_no_blind_replay",
        "explicit_draft_cancel_closes_unissued_draft",
        "original_receipt_routes_to_staff_without_credit_or_human_delete",
        "committed_invoice_recovered_in_place_and_original_facts_preserved",
        "rate_limit_respected_by_cron_and_explicit_status_replay",
        "ambiguous_home_edit_cannot_revive_selector_or_admit_stale_payment",
        "status_send_unknown_replay_fenced_and_new_click_recovers",
        "contradictory_credit_keeps_original_recovery_and_never_reissues",
        "navigation_orders_after_concurrent_browser_admission",
        "cancelled_invoice_all_refs_stale_and_unknown_callbacks_fenced",
        "invoice_cancel_before_receipt_entry_fences_old_controls",
        "cancel_delete_rate_limit_and_unknown_markup_retry_never_revive",
        "cancel_recovery_unknown_ack_current_generation_and_stale_home_fenced",
        "cancel_and_original_receipt_admission_race_preserves_committed_winner",
        "cancel_current_generation_after_unknown_prompt_ack",
        "delayed_photo_unknown_ack_new_generation_fenced",
        "delayed_typed_cancel_and_home_new_generation_fenced",
        "replayed_recovery_cannot_replace_unrelated_editor_or_idle",
        "fresh_recovery_admits_only_new_receipt",
        "installed_acknowledged_rc_prompt_positive_compatibility",
        "recovery_edit_rate_limit_restart_retries_exact_target",
        "recovery_edit_definite_rejection_restart_retries_exact_target",
        "recovery_edit_unknown_non_delivery_restart_retries_exact_target",
        "recovery_send_unknown_before_receipt_fresh_home_rediscovery",
        "recovery_send_unknown_missing_prompt_fresh_home_rediscovery",
        "explicit_draft_cancel_fences_registered_and_unknown_duplicate_methods",
        "cancelled_committed_topup_never_represented_fresh_checkout_available",
        "ordinary_catalogue_back_preserves_other_selector_and_admission",
        "overlapping_receipt_cancel_first",
        "overlapping_receipt_admission_first",
    ),
    "current_customer_routes": (
        "phone_first_admission_locked_manual_wallet_hosted",
        "phone_contact_provenance_resume_and_original_receipt",
        "phone_policy_change_and_cancel_refresh_original",
        "phone_exemption_independent_of_gateway_access",
        "phone_all_eight_methods_three_modes_real_admission_and_provenance",
        "phone_condition_numeric_exemptions_independent_and_eligibility_first",
        "phone_distinct_service_route_exact_quote_resume_without_effect",
        "phone_changed_discount_quote_discards_contact_and_restores_current_selector",
        "phone_profile_correction_and_masked_readback",
        "phone_topup_exact_resume_and_admission",
        "phone_current_policy_wins_over_waiting_wallet_admission",
        "discount_malformed_historical_admin_view_preserves_evidence",
        "expired_unadmitted_current_draft_only_home_and_uncertain_retains_recovery",
        'discount_actual_hold_expiry_settlement_replay_and_full_unfulfilled_restore',
        'discount_invalid_replacement_remove_and_old_quote_denial',
        'discount_archive_single_parent_back_empty_populated_and_paginated',
        'discount_remove_edits_same_owned_selector_and_retires_duplicates',
        'discount_remove_replacement_requires_definite_old_target_loss',
        'discount_change_preserves_live_selector_until_result',
        'discount_reuses_all_registered_targets_and_preserves_canonical_after_cleanup_failure',
        'discount_unknown_replacement_send_restart_fence_and_exact_callback_recovery',
        'discount_browser_admission_first_original_receipt_and_projection',
        'discount_browser_prompt_first_preserves_exact_projection',
        'discount_browser_admission_overlaps_edit_send_and_redundant_cleanup',
        'discount_typed_success_appends_new_card_retires_all_old_selectors',
        'discount_typed_delete_unknown_or_rejected_retains_exact_recovery_target',
        'discount_typed_definite_send_rejection_retains_actual_same_draft_recovery',
        'discount_typed_rate_limit_preserves_actual_selector_without_immediate_transport',
        'discount_typed_send_uncertainty_uses_existing_durable_replacement_fence',
        'discount_browser_admission_overlaps_typed_selector_replacement',
        'discount_browser_admission_after_typed_unknown_ack_preserves_original_projection',
        'discount_concurrent_last_slot_one_original_hold',
        'discount_historical_allowance_grant_replay_and_insufficient_wallet_rollback',
        'discount_admin_exact_open_and_input_replay_concurrency_rollover_and_revocation',
        'discount_admin_remaining_edit_replay_after_intervening_consumption',
        'discount_admin_consumed_input_cannot_modify_other_rule',
        'discount_admin_toggle_aba_and_archive_confirmation_ownership',
        'discount_admin_edit_overlaps_hold_then_concurrent_consume_release',
        'discount_concurrent_same_user_allowance_across_distinct_families',
        'discount_presentation_cancel_does_not_release_hold',
        'discount_legacy_issued_receipt_without_facts_no_duplicate_accounting',
        'discount_manual_bank_transfer_shared_journal',
        'discount_manual_gift_card_shared_journal',
        'discount_manual_manual_usdt_shared_journal',
        'discount_manual_manual_trx_shared_journal',
        "actual_current_agency_discount_standard_bulk_custom_and_renewal",
        "actual_bulk_quantity_and_amount_fit_storage_without_coercion",
        "actual_capacity_entry_catalogue_share_current_native_saleability",
        "actual_standard_agent_single_and_bulk_discount_to_wallet_admission",
        "actual_custom_discount_uses_original_plan_units_and_name",
        "actual_full_discount_zero_price_wallet_admission_and_no_replay",
        "actual_invalid_discount_preserves_card_and_stale_target_consumes_nothing",
        "actual_shortcuts_and_callback_share_purchase_methods_and_entry_gates",
        "registered_direct_plan_shortcut_current_catalogue_agent_join_gate_and_no_quote",
        "terminal_reply_keyboard_removed_and_idle_cancel_not_false_success",
        "discount_admin_current_editor_atomic_commit_and_single_code",
        "order_agent_callback_namespace_and_idempotent_desired_state",
        "actual_owned_renewal_discount_and_subscription_shortcut",
        "recorded_paid_create_exact_origin_all_terminal_states_and_negative_controls",
        "recorded_paid_create_actual_detail_unlimited_renewal_and_single_wallet_funding",
        "change_plan_grouped_current_owner_prices_contextual_back_and_safe_replacement",
        "managed_trial_policy_and_revoked_draft_denied_before_effect",
        "actual_trial_only_and_mixed_catalogue_purpose_and_custom_gate",
        "actual_trial_conversion_refuses_existing_unfunded_standard_and_custom_drafts",
        "actual_zero_agent_single_bulk_and_primary_commercial_no_money_or_trial",
        "zero_commercial_catalogue_without_any_monetary_method",
        "zero_commercial_current_agency_authorization_rechecked_before_reservation",
        "zero_commercial_synchronized_role_plan_policy_revocation_before_reservation",
        "zero_custom_configured_rates_and_agency_without_monetary_methods",
        "sales_closure_denies_unissued_positive_quote_preserves_independent_trial_switch",
        "full_discount_zero_confirmation_without_wallet_or_gateway",
        "fresh_ordinary_agent_bulk_custom_discount_only_routes_atomic_partial_refusal",
        "current_audience_flag_and_credential_not_stale_request_snapshot",
        "fresh_renewal_full_discount_without_monetary_methods",
        "all_eight_configured_methods_positive_discount_and_crypto_audience_exactness",
        "malformed_payment_destinations_do_not_block_free_or_consume_partial_discount",
        "configured_methods_shared_by_independent_topup_no_wallet_self_payment",
        "topup_invalid_config_audience_and_quote_unavailable",
        "nowpayments_local_policy_quote_validation_atomic_discount_and_zero",
        "actual_crypto_submenu_and_manual_issuance_current_config_original_receipt",
        "actual_renewal_hosted_navigation_current_method_configuration",
        "staff_bulk_and_customer_single_catalogue_prompts_identical",
        "direct_standard_plan_edits_apply_to_fresh_quotes_preserve_original",
        "wallet_credit_shortcuts_preserve_evidence_and_current_entry_guards",
        "all_eight_method_caps_and_final_discount_inclusive_boundary",
        "fallback_actual_discount_bulk_total_and_locked_wallet_admission",
        "fallback_actual_topup_manual_admission_and_original_receipt",
        "malformed_active_legacy_map_actual_topup_display_and_admission_no_commitment",
        "bulk_total_and_locked_wallet_cap_with_exemption_and_stale_request",
        "topup_manual_cap_uses_invoice_amount_and_preserves_admitted_receipt",
    ),
    "customer_route_content": (
        'order_counts_and_list_scopes_preserve_historical_links',
        'actual_public_content_namespace_exact_and_no_private_values',
        'actual_content_deletion_scope_and_staff_capability',
        'disposable_home_reuses_screen_retained_home_preserves_record',
        'exemption_cancel_consumes_current_nonce_without_policy_change',
    ),
    "customer_route_catalogue_admin": (
        'actual_addon_admin_repair_direct_edit_noop_and_create',
        'actual_addon_admin_day_volume_edit_exact_scope_conflict_and_distinct_scope',
        'actual_category_actor_owned_drafts_concurrent_submit_and_revocation',
        'actual_category_delete_preserves_inactive_plan_references',
        'custom_rate_settings_explain_unset_zero_invalid_and_disabled',
        'plan_metadata_exact_prompt_and_completion_wire',
        'plan_metadata_numeric_and_retry_parity',
        'plan_metadata_missing_target_preserves_editor',
        'plan_metadata_committed_save_with_unavailable_details',
        'plan_metadata_manager_inactive_and_revoked_role',
        'plan_back_single_edit_and_no_plan_mutation',
    ),
    "customer_route_shared_commerce": (
        'shared_commerce_routes_exact_wire_and_global_capacity',
    ),
    "current_sales_discount": (
        'boundary:percent-cap',
        'boundary:fixed-cap',
        'boundary:percent-no-cap',
        'boundary:min-exact',
        'boundary:min-below',
        'boundary:fixed-over-price',
        'boundary:full-with-cap',
        'boundary:null-cap',
        'boundary:zero-cap',
        'boundary:exhausted',
        'boundary:per-user-exhausted',
        'boundary:per-user-open',
        'boundary:unlimited',
        'boundary:zero-fixed',
        'boundary:negative-fixed',
        'boundary:zero-percent',
        'boundary:invalid-percent',
        'boundary:negative-cap',
        'boundary:rounded-zero',
        'boundary:zero-user-limit',
        'boundary:malformed-type',
        "actual_sales_body_net_completed_value_wallet_origin_and_original_windows",
        "approved_sales_rich_grouping_and_rank_buttons",
        "stats_route_native_edit_back_and_existing_role_boundary",
        "report_native_length_pagination_and_literal_server_labels",
        "report_empty_collapsed_server_groups",
        "actual_payment_reports_preserve_incoming_receipts",
        "receipt_and_user_history_count_legacy_current_success_decline_once",
        "customer_inventory_and_wallet_stats_exclude_staff_not_early_customer_ids",
        "purchase_quantities_and_renewal_audits_exclude_noncommercial_and_addon_rows",
        "report_request_clock_tehran_midnight_inclusive_boundary",
        "coherent_rankings_all_periods_and_lossless_native_agent_plan_boundaries",
        "statistics_exclusions_editor_and_reports_preserve_original_facts",
        "scheduled_reward_report_independent_of_statistics_exclusions",
        "actual_custom_date_sales_and_receipt_count_are_distinct",
        "actual_scheduled_sales_report_uses_same_completed_value",
        "actual_discount_buyer_inverse_matches_completed_history_and_no_ineligible_consumption",
        "actual_discount_target_policy_preserved_at_consumption",
        "actual_discount_revalidates_buyer_history_under_owner_lock",
        "actual_shared_discount_concurrent_owners_both_eligible",
        "actual_discount_editor_stale_and_atomic_rollback",
    ),
}

def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def check_source_syntax(workers: int, names) -> dict:
    started = time.monotonic()

    def lint(name: str) -> str | None:
        proc = subprocess.run(["php", "-l", str(ROOT / name)],
                              capture_output=True, text=True, errors="replace")
        if proc.returncode:
            return name + ": " + (proc.stderr or proc.stdout)[-2000:]
        return None

    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(executor.map(lint, names))
    errors = [x for x in results if x is not None]
    result = {"name": "current_source_syntax",
              "status": "PASS" if not errors else "FAIL",
              "elapsed_seconds": round(time.monotonic() - started, 2),
              "cases": len(names)}
    if errors:
        result["error"] = "\n".join(errors[:12])
    return result


def validate_proof(name: str, raw: str) -> dict:
    try:
        proof = json.loads(raw)
    except (ValueError, TypeError) as error:
        raise ValueError(f"{name}: missing/invalid JSON test evidence") from error
    if not isinstance(proof, dict) or not proof:
        raise ValueError(f"{name}: empty test evidence")
    if (proof.get("complete") is False or proof.get("pass") is False
            or proof.get("status") in ("FAIL", "ERROR")
            or proof.get("result") in ("FAIL", "ERROR")):
        raise ValueError(f"{name}: explicit unsuccessful test evidence")
    if (proof.get("complete") is not True and proof.get("pass") is not True and
            proof.get("status") != "PASS" and proof.get("result") != "PASS"):
        raise ValueError(f"{name}: no affirmative current functional test result")
    if name == "payment_policy" and (
            proof.get("owned_database") is not True
            or type(proof.get("source_real_parity_cases")) is not int
            or proof["source_real_parity_cases"] <= 0
            or not isinstance(proof.get("migration_checks"),list)
            or "explicit_operator_cli_preview_apply_stale_noop_fresh_private_output_and_exact_recovery" not in proof["migration_checks"]
            or not isinstance(proof.get("extension_checks"),list)
            or set(proof["extension_checks"]) != {"source_registered_method_discovery_and_admission",
                "source_registered_condition_generic_editor","source_registered_requirement_generic_editor_and_proof_guard",
                "installed_registry_evolution_preserves_existing_policies_and_decisions",
                "registered_method_actual_selector_contact_and_back"}
            or not isinstance(proof.get("performance"),dict)
            or set(proof.get("raw_document_checks",[])) != {
                "duplicate_owner_and_escaped_name_equivalence",
                "raw_unchanged_members_and_unrelated_edit",
                "large_valid_escaped_document"}
            or set(proof.get("registry_identity_checks",[])) != {
                "registered_choice_tag_uniqueness",
                "registered_callback_prefix_uniqueness",
                "registered_hosted_query_key_uniqueness"}
            or set(proof.get("raw_decode_performance",{})) != {"default","near_storage_capacity"}
            or set(proof.get("lock_checks",[])) != {
                "actual_legacy_actor_history_and_settings_lock_scope",
                "actual_canonical_actor_history_and_settings_lock_scope"}
            or proof.get("lock_measurement") != {
                mode: {"unrelated_actor": "writable", "unrelated_history": "writable",
                       "unrelated_setting": "writable", "current_actor": "blocked",
                       "current_history": "blocked", "current_setting": "blocked"}
                for mode in ("legacy","canonical")}
            or proof.get("production_mutations") != 0 or proof.get("external_requests") != 0):
        raise ValueError("payment_policy: missing source-real migration/composition proof")
    if name in ci_impact.SERVICE_VARIANTS:
        section, mode = ci_impact.SERVICE_VARIANTS[name]
        modes = ["strict", "off"] if mode == "both" else [mode]
        reported = proof.get("checks")
        if (proof.get("section") != section or proof.get("mysqli_modes") != modes
                or not isinstance(reported, list) or not reported
                or any(not isinstance(case, str) for case in reported)
                or len(reported) != proof.get("cases")):
            raise ValueError(f"{name}: incorrect section/mode or missing named evidence")
        if section == "bulk":
            if reported != ["actual_large_buy_all_names_bounded_durable_owner_channel_reports",
                            "terminal_service_continuations_and_partial_refund_exact_original_deduplication"]:
                raise ValueError(f"{name}: missing large report proof")
        else:
            if any(not any(case.startswith(mode+"_") for mode in modes) for case in reported):
                raise ValueError(f"{name}: evidence includes an unexpected mode")
            if section in service_matrix.ROUTES:
                expected=service_matrix.case_names(section, modes)
                if Counter(reported)!=Counter(expected):
                    raise ValueError(f"{name}: missing, unexpected or duplicate matrix evidence")
                routes=service_matrix.ROUTES[section]
                metrics=proof.get("retention_metrics",[])
                if not isinstance(metrics,list) or any(not isinstance(v,dict) for v in metrics):
                    raise ValueError(f"{name}: missing actual abandoned checkout evidence")
                actual={(v.get("mode"),v.get("route")) for v in metrics if v.get("kind")=="abandoned_checkout" and
                    v.get("eligible_rows")==1 and v.get("repeat_eligible")==0 and type(v.get("saved_bytes")) is int and v["saved_bytes"]>0}
                if actual!={(mode,route) for mode in modes for route in routes}:
                    raise ValueError(f"{name}: incomplete original checkout compaction proof")
            else:
                expected = [mode+"_"+case for mode in modes
                            for case in SERVICE_REQUIRED_CASES[section]]
                if section in {"plan-recovery", "resolution", "referral", "subject-evidence"}:
                    if Counter(reported) != Counter(expected):
                        raise ValueError(f"{name}: incorrect focused case coverage")
                else:
                    for case in expected:
                        if case not in reported:
                            raise ValueError(f"{name}: missing {case}")
        return {"cases": len(reported), "case_names": reported}
    if name in ci_impact.DELETE_VARIANTS:
        section = ci_impact.DELETE_VARIANTS[name]
        reported = proof.get("checks")
        if (proof.get("section") != section or not isinstance(reported, list)
                or any(not isinstance(case, str) for case in reported)
                or len(reported) != proof.get("cases")
                or Counter(reported) != Counter(DELETE_REQUIRED_CASES[section])):
            raise ValueError(f"{name}: missing, extra or incorrect section/case evidence")
        return {"cases": len(reported), "case_names": reported}
    if name == "payment_storage_migration":
        expected = {"api_only_unreserved_wrong_key_rejected_atomically",
            "api_original_quote_pay_pin_and_gift_code_validation",
            "api_only_inactive_and_unpinned_original_identity_preserved",
            "original_transaction_external_identity_binding",
            "original_runtime_read_only_preview", "ddl_rejects_unmoved_profile",
            "wrong_preview_atomic_rollback", "wrong_key_preserves_original",
            "original_application_backup_restore", "unequal_original_invoice_facts_never_dropped",
            "unknown_authenticated_fact_not_discarded", "original_profile_invoice_operation_and_proof_identity",
            "canonical_invoice_facts_one_profile_no_raw_code_copy", "repeat_conversion_no_rewrite",
            "converted_application_backup_restore", "canonical_code_binding_rejects_drift",
            "canonical_parent_drift_cannot_credit", "transaction_mac_and_context_reject_changed_or_transplanted_body",
            "restored_proof_settlement_exactly_once", "original_pending_operation_resumes_once",
            "original_uncertain_bank_and_dispatched_gift_resume_after_restore",
            "recovered_operations_settle_exactly_once", "historical_remote_proof_not_only_status_delta",
            "historical_evidence_only_preserves_manual_credit",
            "restored_late_hosted_original_merchant_credit_once",
            "restored_signed_hosted_child_and_duplicate_callbacks",
            "restored_uncertain_hosted_issuance_original_secret_recovery",
            "representative_storage_query_and_matched_business_benchmark"}
        checks = proof.get("checks")
        metrics = proof.get("metrics")
        if (not isinstance(checks, list) or set(checks) != expected or len(checks) != len(expected)
                or proof.get("cases") != len(expected)
                or proof.get("owned_socket_only") is not True or proof.get("loopback_evidence") is not True
                or proof.get("production_effects") != 0
                or not isinstance(metrics, dict) or not metrics.get("profiles") or not metrics.get("transactions")
                or not 0 < metrics.get("logical_after", 0) < metrics.get("logical_before", 0)
                or not 0 < metrics.get("app_zip_after", 0) < metrics.get("app_zip_before", 0)):
            raise ValueError(f"{name}: missing canonical invoice, migration or original proof evidence")
        benchmark = proof.get("benchmark", {})
        for side in ("before", "after"):
            physical = benchmark.get("physical_"+side, {})
            perf = benchmark.get("performance_"+side, {})
            if set(physical) != {"payment_attempts", "payment_transactions", "pays"}:
                raise ValueError(f"{name}: missing physical measurement")
            for table in physical.values():
                for field in ("file_bytes", "allocated_bytes", "data_bytes", "index_bytes", "free_bytes"):
                    if not isinstance(table.get(field), int) or table[field] < 0:
                        raise ValueError(f"{name}: missing physical metric {field}")
            if set(benchmark.get("queries_"+side, {})) != {"hosted_invoice", "gift_code", "proof"}:
                raise ValueError(f"{name}: missing affected query plans")
            latency = perf.get("latency", {})
            if set(latency) != {"proof_ms", "gift_code_ms", "hosted_invoice_ms", "issue_ms", "reserve_ms", "settle_ms"}:
                raise ValueError(f"{name}: missing operational measurements")
            for sample in latency.values():
                if sample.get("n", 0) <= 0 or not 0 <= sample["p50_ms"] <= sample["p95_ms"] <= sample["p99_ms"]:
                    raise ValueError(f"{name}: invalid latency distribution")
        if (set(benchmark.get("migration_resources", {})) != {"preview", "apply", "ddl"}
                or benchmark["performance_before"]["business"] != benchmark["performance_after"]["business"]
                or benchmark.get("workload", {}).get("counts", [0,0,0])[1] < 60):
            raise ValueError(f"{name}: missing matched workload or migration-resource evidence")
        return {"cases": len(checks), "case_names": checks, "metrics": metrics, "benchmark": benchmark}
    if name == "message_storage_migration":
        from payment_readiness_preflight import schema_contract
        expected = {"actual_previous_writer_read_only_preview_preserves_every_original",
            "wrong_preview_rolls_back_entire_conversion",
            "exact_source_wire_digest_and_conversion_facts_preserved",
            "typed_gift_confidentiality_and_ordinary_photo_migration",
            "idempotent_conversion_no_rewrite_or_replay",
            "actual_sql_dump_restore_preserves_mixed_original_proofs",
            "unverifiable_original_blocks_without_mutation", "new_plain_shared_writer",
            "unknown_root_independent_recipient", "original_runtime_database_key_pairing_restores",
            "authenticated_unclassified_text_and_qr_packet_fields_block_atomic_conversion",
            "classified_keyless_text_and_qr_multipart_originals_preserved",
            "actual_application_zip_restores_original_and_converted_pairings",
            "restored_original_claim_rejection_explicit_recovery_and_terminal_replay",
            "real_checkout_native_restore_recovers_all_original_wire_and_journals",
            "combined_cutover_previews_receipts_schema_and_counters"}
        checks = proof.get("checks")
        metrics = proof.get("metrics")
        if (not isinstance(checks, list) or set(checks) != expected
                or proof.get("cases") != len(expected) or len(checks) != len(expected)
                or not isinstance(metrics, dict) or not metrics.get("rows")
                or not 0 < metrics.get("logical_after", 0) < metrics.get("logical_before", 0)
                or not 0 < metrics.get("gzip_after", 0) < metrics.get("gzip_before", 0)
                or not 0 < metrics.get("app_zip_after", 0) < metrics.get("app_zip_before", 0)
                or not isinstance(metrics.get("real_lifecycle"), dict)
                or not metrics["real_lifecycle"].get("rows")
                or not metrics["real_lifecycle"].get("wire_rows")
                or metrics["real_lifecycle"].get("receipt_rows_converted")!=2
                or metrics["real_lifecycle"].get("canonical_tables")!=len(schema_contract())
                or not all(metrics["real_lifecycle"].get(k) is True for k in
                    ("all_previews_read_only","final_previews_no_change","all_identity_counters_preserved",
                     "adjacent_consent_evidence_preserved"))):
            raise ValueError(f"{name}: missing original migration, recovery or storage evidence")
        return {"cases": len(checks), "case_names": checks, "metrics": metrics}
    if name == "order_receipt_storage":
        expected = {"exact_previous_reader_and_read_only_preview",
            "changed_plan_rolls_back_all_rows", "exact_order_role_duplicates_and_cross_payment_pairs_preserved",
            "opaque_unknown_duplicate_key_and_empty_originals_unchanged", "no_new_global_message_ownership_or_dispatch",
            "repeat_conversion_is_exact_noop", "both_nondefault_legacy_values_block_before_any_ddl",
            "retired_slots_exact_schema_and_all_surviving_values", "original_schema_backup_restores_retired_slots",
            "compact_receipt_backup_restores_exact_reader_targets",
            "adjacent_consent_baseline_and_backup_preserved",
            "actual_ack_journal_and_per_payment_target_authorization_preserved",
            "representative_matched_storage_query_and_resource_benchmark",
            "interrupted_legacy_ddl_recovers_original_backup"}
        checks = proof.get("checks")
        metrics = proof.get("metrics")
        if (not isinstance(checks, list) or set(checks) != expected
                or len(checks) != len(expected) or proof.get("cases") != len(expected)
                or proof.get("owned_socket_only") is not True or proof.get("production_effects") != 0
                or not isinstance(metrics, dict) or not metrics.get("converted")
                or not 0 < metrics.get("logical_after", 0) < metrics.get("logical_before", 0)
                or not 0 < metrics.get("gzip_after", 0) < metrics.get("gzip_before", 0)
                or not 0 < metrics.get("app_zip_after", 0) or not 0 < metrics.get("app_zip_before", 0)):
            raise ValueError(f"{name}: missing schema retirement, original receipt or restore evidence")
        benchmark = proof.get("benchmark", {})
        if (benchmark.get("workload", {}).get("synthetic_mirror_documents", 0) < 1000
                or set(benchmark.get("migration_resources", {})) != {"preview", "apply", "retire_legacy"}):
            raise ValueError(f"{name}: missing receipt workload or migration-resource evidence")
        for side in ("before", "after"):
            physical = benchmark.get("physical_"+side, {})
            if set(physical) != {"pays", "users", "orders_list", "payment_followup_intents", "payment_followup_attempts"}:
                raise ValueError(f"{name}: missing physical measurement")
            for table in physical.values():
                for field in ("file_bytes", "allocated_bytes", "data_bytes", "index_bytes", "free_bytes"):
                    if not isinstance(table.get(field), int) or table[field] < 0:
                        raise ValueError(f"{name}: missing physical metric {field}")
            if set(benchmark.get("query_plans_"+side, {})) != {"pay", "journal"}:
                raise ValueError(f"{name}: missing receipt query plans")
            latency = benchmark.get("performance_"+side, {})
            if set(latency) != {"read_targets_ms", "locked_authorization_ms"}:
                raise ValueError(f"{name}: missing reader/authorization measurements")
            for sample in latency.values():
                if sample.get("n") != 100 or not 0 <= sample["p50_ms"] <= sample["p95_ms"] <= sample["p99_ms"]:
                    raise ValueError(f"{name}: invalid latency distribution")
        return {"cases": len(checks), "case_names": checks, "metrics": metrics, "benchmark": benchmark}
    if name in REQUIRED_CURRENT_CASES:
        reported = proof.get("checks", proof.get("case_names", []))
        if not isinstance(reported, list):
            raise ValueError(f"{name}: missing named current cases")
        for case in REQUIRED_CURRENT_CASES[name]:
            for mode in ("strict", "off"):
                if f"{mode}:{case}" not in reported and f"{mode}_{case}" not in reported:
                    raise ValueError(f"{name}: missing {mode}:{case}")
    if name in REQUIRED_SCENARIOS:
        reported = proof.get("scenarios")
        if not isinstance(reported, list):
            raise ValueError(f"{name}: missing named scenarios")
        for case in REQUIRED_SCENARIOS[name]:
            if case not in reported:
                raise ValueError(f"{name}: missing {case}")
        if name in ci_impact.CUSTOMER_VARIANTS:
            if proof.get("section") != ci_impact.CUSTOMER_VARIANTS[name]:
                raise ValueError(f"{name}: incorrect customer route section")
            if Counter(reported) != Counter(REQUIRED_SCENARIOS[name]):
                raise ValueError(f"{name}: incorrect focused route coverage")
        if name in ci_impact.GATEWAY_VARIANTS:
            if (proof.get("section") != ci_impact.GATEWAY_VARIANTS[name]
                    or proof.get("source_real") is not True
                    or proof.get("owned_original_mariadb") is not True
                    or proof.get("php_runtime") is not True
                    or any(type(proof.get(key)) is not int or proof[key] != 0
                           for key in ("payment_effects", "telegram_calls", "provider_effects"))
                    or any(not isinstance(case, str) for case in reported)
                    or len(set(reported)) != len(reported)):
                raise ValueError(f"{name}: incorrect gateway section or effect proof")
        if name in set(ci_impact.CUSTOMER_VARIANTS) | set(ci_impact.GATEWAY_VARIANTS) | {"current_promotion_commerce","current_web_copy_parity","storage_maintenance"}:
            if len(reported) != proof.get("cases") or any(not isinstance(case,str) for case in reported):
                raise ValueError(f"{name}: invalid named scenario evidence")
            return {"cases": len(reported), "case_names": reported}
    if name == "updater_foundation" and (
            proof.get("owned_fixture") is not True or proof.get("production_mutations") != 0
            or not {"adjacent_stable", "immutable_repository_asset_endpoint",
                    "rename_and_transfer_preserve_pins", "replaced_asset_changes_pin",
                    "changed_asset_size_changes_pin", "changed_asset_digest_changes_pin",
                    "unpublished_asset_rejected", "duplicate_asset_name_rejected",
                    "corrupt_archive", "active_writer_drain",
                    "interrupted_mixed_runtime_resumed", "private_and_unknown_preserved",
                    "runtime_rollback_exact_modes", "third_version_not_overwritten",
                    "single_operation_lease", "independent_private_state",
                    "independent_local_credentials", "worker_survives_launch_process_exit",
                    "worker_log_private", "active_lease_preserves_artifacts",
                    "pending_activation_preserves_artifacts", "completed_artifacts_and_empty_orphan_retired",
                    "recovery_diagnostics_and_unknown_files_preserved", "artifact_cleanup_idempotent",
                    "exact_target_stage_rebuilt_before_rollback", "interrupted_stage_rebuild_resumes_exactly",
                    "stage_rebuild_refuses_unknown_member", "stage_rebuild_failure_preserves_unknown_and_no_fence",
                    "cleanup_failure_keeps_success_and_diagnostic", "cleanup_failure_retried_without_activation",
                    "retirement_receipt_cannot_override_recovery_pointer",
                    "superseded_recovery_retired_preserving_migration_evidence",
                    "abandoned_preparation_reconciled_without_losing_recovery",
                    "queued_worker_not_mistaken_for_abandonment",
                    "failed_operation_diagnostic_survives_pointer_replacement",
                    "predecessor_preservation_leaves_live_recovery_intact",
                    "predecessor_preservation_copies_unique_evidence_not_verified_duplicates",
                    "leaf_directory_sync_failure", "sync_failure_preserves_intent_and_no_fence",
                    "resumed_reconstruction_syncs_leaf_root_and_parent",
                    "resumed_retirement_keeps_changed_regular_member",
                    "resumed_retirement_finishes_verified_members",
                    "superseded_retirement_keeps_changed_regular_member",
                    "abandoned_partial_operation_retires_only_proven_members",
                    "pre_log_launch_error_retained_before_pointer_replacement",
                    "historical_recovery_does_not_overwrite_later_failure",
                    "receipt_updates_terminal_outcome_preserving_earlier_error",
                    "receipt_failure_carries_exact_diagnostic_without_veto",
                    "deferred_diagnostic_survives_failed_retry",
                    "deferred_diagnostic_durably_reconciled_without_cleanup_authority"} <= set(proof.get("checks", []))):
        raise ValueError("updater foundation evidence incomplete")
    if name == "updater_database" and (
            proof.get("owned_database") is not True or proof.get("production_mutations") != 0
            or proof.get("external_provider_calls") != 0
            or not {"actual_adjacent_ddl_dml", "actual_private_snapshot_restore",
                    "incompatible_rollback_unavailable"} <= set(proof.get("checks", []))):
        raise ValueError("updater database evidence incomplete")
    if name == "bootstrap_privacy" and (
            proof.get("cases") != 14 or proof.get("actual_bootstrap_prefix") is not True
            or proof.get("exception_and_nonthrowing_connection_charset") is not True
            or proof.get("owned_http_only") is not True
            or proof.get("real_database_or_provider_calls") != 0):
        raise ValueError(f"{name}: incomplete bootstrap privacy evidence")
    if name == "backup_http_privacy" and (
            proof.get("cases") != 1 or proof.get("direct_backup_php_status") != 404
            or proof.get("private_module_guard") is not True
            or proof.get("loopback_only") is not True):
        raise ValueError(f"{name}: incomplete direct-access denial evidence")
    if name == "wallet_first_fresh_schema" and not {
        "phone_286:exact_stable_off_mapping", "phone_286:customer_data_settings_preserved",
        "phone_286:unapproved_duplicate_repeat_rejected", "phone_286:backup_restored",
        "phone_286:locked_policy_decisions", "phone_286:unknown_fact_semantics",
        "phone_286:independent_access_exemption", "phone_286:rollback_verified",
    } <= set(proof.get("checks", [])):
        raise ValueError("wallet_first_fresh_schema: missing phone transition evidence")
    if name == "wallet_first_fresh_schema" and not {
        "pin_281:exact_stable_retention_transition", "pin_281:original_identities_flags_and_counters_preserved",
        "pin_281:historical_pin_uncertainty_conservative", "pin_281:legacy_deep_requires_reconfirmation",
        "pin_281:legacy_smart_and_terminal_requests_preserved", "pin_281:repeat_rejected_and_restore_verified",
    } <= set(proof.get("checks", [])):
        raise ValueError("wallet_first_fresh_schema: missing retained-pin transition evidence")
    if name == "wallet_first_fresh_schema" and not {
        "auto_281:exact_pre_auto_history_transition",
        "auto_281:legacy_unknown_terminal_observation_not_backdated",
        "auto_281:original_policy_and_manual_cleanup_preserved",
        "auto_281:repeat_rejected_and_restore_verified",
    } <= set(proof.get("checks", [])):
        raise ValueError("wallet_first_fresh_schema: missing automatic-history transition evidence")
    if name == "wallet_first_fresh_schema" and not {"promotion_populated_migration_dump_restore_exact","broadcast_fidelity_populated_qa_upgrade_preserves_original_evidence","full_older_schema_sequence_then_broadcast_cutover_preserves_admitted_and_financial_evidence"} <= set(proof.get("checks", [])):
        raise ValueError("Missing populated migration restore proof")
    if name == "native_import_alias_duplicate" and "pasarguard_legacy_cache_disposition_exact_preserves_aged_live_preview_and_source_replay" not in proof.get("checks", []):
        raise ValueError("Missing source-real import cache retention proof")
    if name == "wallet_first_fresh_schema" and "legacy_discard_bound_observed_not_backdated_original_rows_preserved" not in proof.get("checks", []):
        raise ValueError("Missing legacy discard bound proof")
    if name == "wallet_first_fresh_schema" and "lifecycle_stable_additive_migration_preserves_original_ad_evidence" not in proof.get("checks", []):
        raise ValueError(f"{name}: missing lifecycle additive upgrade rehearsal")
    if name == "wallet_first_fresh_schema" and not {
            "plan_native_units_exact_migration_and_preflight_guard",
            "strict_published_catalogue_backup_restore_and_interrupted_transition",
            "strict_published_catalogue_original_financial_native_delivery_replay",
            "strict_published_catalogue_new_exact_checkout_after_migration",
        } <= set(proof.get("checks", [])):
        raise ValueError(f"{name}: missing exact catalogue migration and published lifecycle continuity")
    if name == "wallet_first_fresh_schema" and "promotion_additive_upgrade_preserves_original_broadcast_and_coupon_evidence" not in proof.get("checks", []):
        raise ValueError(f"{name}: missing promotion additive upgrade rehearsal")
    cases = proof.get("cases")
    if type(cases) is int and cases <= 0:
        raise ValueError(f"{name}: empty test cases")
    return {"cases": cases if type(cases) is int else None}


def run_case(spec, output_dir: Path) -> dict:
    name, arguments, mode = spec
    started = time.monotonic()
    report = output_dir / (name + ".json")
    command = list(arguments)
    if mode != "stdout":
        command.extend(["--report", str(report)])
    environment = dict(os.environ)
    environment["TMPDIR"] = str(output_dir)
    try:
        proc = subprocess.run(command, cwd=ROOT, env=environment,
                              capture_output=True, text=True, errors="replace")
        if proc.returncode:
            raise RuntimeError(f"exit {proc.returncode}: {(proc.stderr or proc.stdout)[-7500:]}")
        proof = proc.stdout if mode == "stdout" else report.read_text(encoding="utf-8")
        details = validate_proof(name, proof)
        return {"name": name, "status": "PASS",
                "elapsed_seconds": round(time.monotonic() - started, 2), **details}
    except (OSError, ValueError, RuntimeError) as error:
        return {"name": name, "status": "FAIL",
                "elapsed_seconds": round(time.monotonic() - started, 2),
                "error": str(error)}


def roster():
    tests = []
    for name, script in NATIVE_TESTS:
        command = ("python3", "tools/" + script, "--run-disposable")
        if name in ci_impact.SERVICE_VARIANTS:
            section, mode = ci_impact.SERVICE_VARIANTS[name]
            command += ("--section", section, "--mysqli-mode", mode)
        if name in ci_impact.DELETE_VARIANTS:
            command += ("--section", ci_impact.DELETE_VARIANTS[name])
        if name in ci_impact.CUSTOMER_VARIANTS:
            command += ("--section", ci_impact.CUSTOMER_VARIANTS[name])
        if name in ci_impact.GATEWAY_VARIANTS:
            command += ("--section", ci_impact.GATEWAY_VARIANTS[name])
        tests.append((name, command, "report"))
    tests.extend(OTHER_TESTS)
    if len({spec[0] for spec in tests}) != len(tests):
        raise RuntimeError("Duplicate current regression test name")
    return tests


def suite_inventory():
    native = {name for name, _ in NATIVE_TESTS} - {"browser_feedback"}
    return [{"name": name, "command": list(command), "proof": mode,
             "requires_php": name not in ci_impact.NO_PHP,
             "requires_mariadb": name in native | ci_impact.OTHER_DB,
             "requires_history": name in ci_impact.HISTORY_SUITES,
             "weight_hint": ci_impact.suite_weight(name, native)}
            for name, command, mode in roster()]


def impact_plan(base=None, previous=None):
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    sources = {p: (ROOT / p).read_text(encoding="utf-8")
               for p in ci_impact.inventory()}
    native = {name for name, _ in NATIVE_TESTS} - {"browser_feedback"}
    runtime = package_current.members()
    tracked = ci_impact.git("ls-files", "-z").decode("utf-8").split("\0")
    if set(runtime) != {path for path in tracked if ci_impact.runtime_path(path)}:
        raise ValueError("packager executable inventory differs from tracked runtime")
    comparison = base
    if previous:
        if base is None or previous.get("base") != base:
            raise ValueError("prior validation has a different original base")
        if previous["kind"] == "merged_identical_tree":
            if previous["tree"] != tree:
                raise ValueError("merged prior tree differs")
            comparison = head
        elif previous["kind"] == "previous_pr_ancestor":
            comparison = previous["head"]
            if git("rev-parse", comparison + "^{tree}") != previous["tree"]:
                raise ValueError("prior validation tree differs")
        else:
            raise ValueError("unknown previous evidence kind")
    changed = ci_impact.changes(comparison, head) if comparison is not None else None
    inert, copy, presentation = {}, {}, None
    input_labels = set()
    if changed is not None:
        def before(path):
            return ci_impact.git("show", comparison + ":" + path).decode("utf-8")

        def after(path):
            return (ROOT / path).read_text(encoding="utf-8")

        inert, copy, presentation = ci_content.classify(changed, before, after, set(runtime), fixture_sources=sources)
        inert.update(ci_impact.python_comment_changes(
            changed, before, lambda path: ci_impact.git("show", head + ":" + path).decode("utf-8"),
            sources, same_mode=lambda path: ci_impact.same_regular_git_mode(comparison, head, path)))
        if copy:
            input_labels = ci_content.input_keys({
                p: (ROOT / p).read_text(encoding="utf-8")
                for p in runtime if p.endswith(".php") and p not in ci_content.CATALOGS})
    plan = ci_impact.make_plan(
        roster=roster(), native=native, runtime=runtime, changed=changed,
        sources=sources, full=base is None, base=base, head=head,
        inert=inert, copy=copy, input_labels=input_labels, presentation=presentation)
    plan.update(schema=2, tree=tree, comparison_base=comparison, previous=previous)
    apply_package_obligation(plan, previous)
    if previous and plan["mode"] == "none":
        plan["reason"] = "previous_validation_plus_nonbehavioral_delta"
    return plan


def apply_package_obligation(plan, previous):
    """Separate the current build from the original integration obligation."""
    plan["package_on_integration"] = plan["package"]
    if previous:
        plan["package_on_integration"] |= previous["package_on_integration"]
        if previous["kind"] == "merged_identical_tree":
            plan["package"] = plan["package_on_integration"]


def load_plan(path, base):
    """All shards consume the one plan made before environment setup."""
    plan = json.loads(path.read_text(encoding="utf-8"))
    if (plan.get("schema") != 2 or plan.get("base") != base
            or plan.get("head") != git("rev-parse", "HEAD")
            or plan.get("tree") != git("rev-parse", "HEAD^{tree}")):
        raise ValueError("plan identity differs from exact checkout")
    if (type(plan.get("package")) is not bool
            or type(plan.get("package_on_integration")) is not bool
            or (plan["package"] and not plan["package_on_integration"])):
        raise ValueError("plan package obligation mismatch")
    names = {name for name, _, _ in roster()}
    selected, skipped = plan["selected"], plan["skipped"]
    if len(selected + skipped) != len(names) or set(selected + skipped) != names:
        raise ValueError("plan roster differs from current registry")
    lint = plan["lint_files"]
    if len(set(lint)) != len(lint) or not set(lint) <= set(package_current.members()):
        raise ValueError("invalid plan lint files")
    native = {name for name, _ in NATIVE_TESTS} - {"browser_feedback"}
    if plan["shards"] != ci_impact.partition(selected, lint, native):
        raise ValueError("plan partition mismatch")
    if (plan["requires_php"] != any(s["requires_php"] for s in plan["shards"])
            or plan["requires_mariadb"] != any(s["requires_mariadb"] for s in plan["shards"])):
        raise ValueError("plan environment mismatch")
    return plan


def aggregate_reports(plan, reports, tree):
    """Attest every planned shard exactly once, with disjoint complete checks."""
    expected = {shard["id"]: shard for shard in plan["shards"]}
    by_id = {}
    checks = {}
    for report in reports:
        sid = report.get("shard")
        if sid not in expected or sid in by_id:
            raise ValueError("unexpected or duplicate shard evidence")
        shard = expected[sid]
        if (report.get("head") != plan["head"] or report.get("tree") != tree
                or report.get("coverage") != plan or report.get("status") != "PASS"):
            raise ValueError("shard identity, plan or status mismatch")
        if shard["requires_php"] and not 80500 <= (report.get("php_version_id") or 0) < 80600:
            raise ValueError("shard PHP version mismatch")
        wanted = set(shard["selected"])
        if shard["lint_files"]:
            wanted.add("current_source_syntax")
        rows = report.get("checks", [])
        if len(rows) != len(wanted) or {row["name"] for row in rows} != wanted:
            raise ValueError("shard check roster mismatch")
        for row in rows:
            if row["status"] != "PASS" or row["name"] in checks:
                raise ValueError("failed or duplicate check")
            checks[row["name"]] = row
        by_id[sid] = report
    if set(by_id) != set(expected):
        raise ValueError("missing shard evidence")
    names = (["current_source_syntax"] if plan["lint_files"] else []) + plan["selected"]
    if set(checks) != set(names):
        raise ValueError("incomplete aggregate coverage")
    versions = {row["php_version_id"] for row in reports if row.get("php_version_id")}
    if len(versions) > 1:
        raise ValueError("inconsistent PHP versions across shards")
    return {
        "mode": "stable-current-functional" if plan["mode"] == "full" else plan["mode"] + "-current-functional",
        "coverage": plan, "head": plan["head"], "tree": tree, "status": "PASS",
        "pre_stable_execution": False, "exhaustive_suite_claim": False,
        "php_version_id": next(iter(versions), None),
        "elapsed_seconds": max((row["elapsed_seconds"] for row in reports), default=0),
        "shard_elapsed_seconds": {sid: row["elapsed_seconds"] for sid, row in by_id.items()},
        "checks": [checks[name] for name in names],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--list-suites", action="store_true",
                        help="Show current focused commands and prerequisites without executing them")
    action.add_argument("--report", type=Path)
    action.add_argument("--aggregate", type=Path, help="Verify collected shard reports and write the combined report")
    parser.add_argument("--plan-file", type=Path, help="Consume the exact plan produced by the planning job")
    parser.add_argument("--previous", type=Path, help="Verified previous CI receipt from the planning job")
    parser.add_argument("--shard", help="Run a single planned shard")
    parser.add_argument("--shard-reports", type=Path, help="Directory of collected shard reports")
    action.add_argument("--plan", type=Path, help="Write the exact change-impact plan without executing tests")
    parser.add_argument("--base", help="Exact comparison commit; omit to run the full current roster")
    args = parser.parse_args()
    if args.list_suites:
        if any((args.base, args.plan_file, args.previous, args.shard, args.shard_reports)):
            parser.error("--list-suites does not consume a validation plan")
        print(json.dumps(suite_inventory(), indent=2, ensure_ascii=False))
        return 0
    if git("status", "--porcelain"):
        raise RuntimeError("CI requires the exact committed, clean checkout")
    output = args.plan or args.report or args.aggregate
    if output.resolve().is_relative_to(ROOT):
        raise ValueError("Evidence must live outside source checkout")

    if args.previous and not args.plan:
        parser.error("--previous is only used in the planning job")
    if args.plan and args.plan_file:
        parser.error("--plan cannot consume a plan")
    previous = json.loads(args.previous.read_text()) if args.previous else None
    plan = load_plan(args.plan_file, args.base) if args.plan_file else impact_plan(args.base, previous)
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.plan:
        output.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({k: plan[k] for k in ("mode", "reason", "selected", "requires_php",
                                                "requires_mariadb", "package")}))
        return 0

    if args.aggregate:
        if args.shard or args.shard_reports is None:
            parser.error("aggregation requires --shard-reports, without --shard")
        reports = [json.loads(path.read_text(encoding="utf-8"))
                   for path in sorted(args.shard_reports.rglob("ci-shard.json"))]
        data = aggregate_reports(plan, reports, git("rev-parse", "HEAD^{tree}"))
        output.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({"status": data["status"], "mode": data["mode"],
                          "elapsed_seconds": data["elapsed_seconds"],
                          "checks": len(data["checks"]), "shards": len(reports)}), flush=True)
        return 0

    scope = plan
    if args.shard is not None:
        matches = [shard for shard in plan["shards"] if shard["id"] == args.shard]
        if len(matches) != 1:
            parser.error("unknown shard for the exact impact plan")
        scope = matches[0]

    started = time.monotonic()
    php_id = None
    if scope["requires_php"]:
        php_id = int(subprocess.check_output(
            ["php", "-r", "echo PHP_VERSION_ID;"], text=True))
        if not 80500 <= php_id < 80600:
            raise RuntimeError("Current Stable acceptance requires PHP 8.5")

    available_cpus = (len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity")
                      else os.cpu_count() or 1)
    workers = int(os.getenv("ACHBOT_CI_WORKERS", str(min(4, available_cpus))))
    if workers < 1:
        raise ValueError("ACHBOT_CI_WORKERS must be positive")

    results = []
    if scope["lint_files"]:
        results.append(check_source_syntax(workers, scope["lint_files"]))
    tests = [spec for spec in roster() if spec[0] in scope["selected"]]
    # Start the measured longest independent checks first inside each shard,
    # not just when distributing them across hosted runners.
    native = {name for name, _ in NATIVE_TESTS} - {"browser_feedback"}
    tests.sort(key=lambda spec: -ci_impact.suite_weight(spec[0], native))
    if tests and all(item["status"] == "PASS" for item in results):
        temp_base = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir())
        with tempfile.TemporaryDirectory(prefix="achbot-ci-stable-", dir=temp_base) as folder:
            work = Path(folder)
            with ThreadPoolExecutor(max_workers=min(workers, len(tests))) as pool:
                futures = [pool.submit(run_case, spec, work) for spec in tests]
                executed = {x["name"]: x for task in as_completed(futures)
                            for x in [task.result()]}
            results.extend(executed[spec[0]] for spec in tests)

    expected = set(scope["selected"])
    if scope["lint_files"]:
        expected.add("current_source_syntax")
    success = ({item["name"] for item in results} == expected and
               all(item["status"] == "PASS" for item in results))
    data = {
        "mode": "stable-current-functional" if plan["mode"] == "full" else plan["mode"] + "-current-functional",
        "coverage": plan,
        "shard": args.shard,
        "pre_stable_execution": False,
        "exhaustive_suite_claim": False,
        "head": plan["head"],
        "tree": git("rev-parse", "HEAD^{tree}"),
        "php_version_id": php_id,
        "status": "PASS" if success else "FAIL",
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "checks": results,
    }
    output.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for case in results:
        print(f"{case['status']:4} {case['name']:23} {case['elapsed_seconds']:7.2f}s", flush=True)
        if case["status"] != "PASS":
            print(case.get("error", "Unknown failure"), file=sys.stderr, flush=True)
    print(json.dumps({"status": data["status"], "mode": data["mode"],
                      "elapsed_seconds": data["elapsed_seconds"],
                      "checks": len(results), "skipped": len(plan["skipped"]),
                      "reason": plan["reason"]}), flush=True)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
