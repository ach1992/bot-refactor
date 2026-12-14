"""Current-source change impact, separate from regression execution.

Path ownership covers semantic cross-module dependencies; imported fixture
and literal file dependencies supplement it. Unknown changes, shared
bootstrap/storage contracts, and CI machinery changes use the full roster.
A selected run never claims full acceptance.
"""
from __future__ import annotations

import ast
import io
import json
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
import re
import subprocess
import tokenize

from package_current import NOTICE_FILES

ROOT = Path(__file__).resolve().parents[1]

# One semantic service family with independently executable scenario units.
# Core tests run each real MySQLi reporting mode in its own disposable DB.
# The remaining groups retain their existing mode coverage and case ownership.
SERVICE_FAMILY = "wallet_first_service_execution"
SERVICE_VARIANTS = {
    "service_execution_core_strict": ("core", "strict"),
    "service_execution_core_off": ("core", "off"),
    "service_execution_subject_evidence": ("subject-evidence", "both"),
    "service_execution_commerce": ("commerce", "both"),
    "service_execution_matrix": ("matrix", "both"),
    "service_execution_matrix_buy_variants": ("matrix-buy-variants", "both"),
    "service_execution_names": ("names", "both"),
    "service_execution_reports": ("reports", "both"),
    "service_execution_payment_actions": ("payment-actions", "both"),
    "service_execution_delivery": ("delivery-identity", "both"),
    "service_execution_bulk_report": ("bulk", "strict"),
    "service_execution_plan_recovery": ("plan-recovery", "both"),
    "service_execution_resolution": ("resolution", "both"),
    "service_execution_referral": ("referral", "both"),
}

# Verified leaf routes and maintenance handlers from the suite's explicit
# PHP dispatch branches. These are not boundaries for the shared engines.
SERVICE_ROUTE_SECTIONS = {
    "src/Finance/Routes/PaymentActions.php": {"core", "payment-actions"},
    "src/Broadcast/AdvertisingReports.php": {"reports"},
    "src/Finance/Routes/AutomaticGatewayReview.php": {"core"},
    "src/Finance/Routes/ServiceAttention.php": {"core", "resolution"},
    # Explicit resolution/refund calls occur in these sections; the other
    # service sections merely load the common fixture driver.
    "src/Services/Resolution.php": {"core", "resolution", "reports", "bulk"},
    "src/Finance/Routes/RenewalCheckout.php": {"commerce", "matrix"},
    "src/Finance/Routes/Extensions.php": {"commerce", "matrix"},
    "src/Plans/Intervals.php": {"commerce", "matrix"},
    "src/Finance/DraftRetention.php": {"matrix", "matrix-buy-variants"},
    "src/Services/PlanRetention.php": {"plan-recovery"},
    "src/Storage/Maintenance.php": {"core", "reports", "plan-recovery"},
    "src/Storage/Policy.php": {"core", "reports", "plan-recovery"},
    "src/Storage/DomainLease.php": {"core", "reports", "plan-recovery"},
}


CUSTOMER_VARIANTS = {
    "current_customer_routes": "checkout",
    "customer_route_content": "content",
    "customer_route_catalogue_admin": "catalogue-admin",
    "customer_route_shared_commerce": "shared-commerce",
}

GATEWAY_VARIANTS = {
    "gateway_rules": "policy",
    "gateway_admin": "admin",
}

DELETE_FAMILY = "delete_reconfirmation"
DELETE_VARIANTS = {
    "delete_reconfirmation_callback": "callback",
    "delete_reconfirmation_recovery": "recovery",
    "delete_reconfirmation_claims": "claims",
    "delete_reconfirmation_cron": "cron",
}
# The actual coordinator test copies the coordinator/catalogs but replaces
# worker bodies. Literal paths of synthetic stand-ins are not runtime coverage.
CRON_FIXTURE_RUNTIME = {"settings/cronRunner.php", "settings/CronExecution.php",
                        "src/Updater/Gate.php", "src/Updater/CronQualification.php"}
# The single deletion driver contains the actual warning route only in Cron.
DELETE_ROUTE_SECTIONS = {"src/Notifications/Warnings.php": {"cron"}}


def expand_families(names):
    if SERVICE_FAMILY in names:
        names = (names - {SERVICE_FAMILY}) | set(SERVICE_VARIANTS)
    if DELETE_FAMILY in names:
        names = (names - {DELETE_FAMILY}) | set(DELETE_VARIANTS)
    return names


# Modules that define the shared runtime contract rather than a leaf feature.
SHARED = (
    "bot.php", "botRuntime.php", "config.php", "baseInfo.example.php", "database/*",
    "src/Database/*", "src/Admin/Access.php", "messages/loader.php",
    "src/Telegram/UpdateBindings.php", "src/Telegram/Conversation.php",
    "src/Telegram/UserProfile.php", "src/Telegram/Transport.php",
    "src/Telegram/Response.php", "src/Telegram/Messages.php",
    "src/Telegram/Markup.php", "src/Panel/ProviderStorage.php",
    "src/Purchase/Core.php", "src/Finance/CheckoutAdmission.php",
    "src/Finance/PaymentLifecycle.php", "src/Wallet/Ledger.php",
    "src/Services/Ownership.php", "src/Services/Funding.php",
    ".github/*", "tools/ci_quick.py", "tools/ci_impact.py",
    "tools/ci_content.py", "tools/ci_previous.py", "tools/package_current.py",
    "tools/service_matrix.py", ".gitignore",
    ".gitattributes",
)

# An exact isolated handler is not automatically owned by the broad
# engine directory around it. Literal test-driver references still apply.
LEAF_OWNERS = {
    "src/Services/PlanRetention.php": {
        "storage_maintenance", "service_execution_plan_recovery",
        "native_import_alias_duplicate",
    },
    # Both transfer callers exercise the actual route; the shared Wallet
    # ledger and reporting engine keep their broader ownership.
    "src/Finance/Routes/WalletTransfer.php": {
        "wallet_transfer", "current_wallet_promotions", "telegram_html_composed_notices",
    },
    "src/Finance/WalletTransferFlow.php": {
        "wallet_transfer", "current_wallet_promotions", "current_payment_readiness",
        "telegram_html_composed_notices",
    },
    "src/Finance/WalletAdjustments.php": {
        "admin_wallet", "wallet_transfer", "current_wallet_promotions",
        "current_payment_readiness", "wallet_first_fresh_schema",
    },
    "src/Subscription/ChangePlan.php": {
        "current_customer_routes", "current_subscription_actions", "telegram_html_callsite_parity",
    },
    "src/Admin/RenewalSettings.php": {
        "current_referral_settings", "management_menu_context", "telegram_html_callsite_parity",
    },
    "src/Finance/Routes/AdminWallet.php": {
        "admin_wallet", "current_referral_settings", "telegram_html_wallet_reports",
    },
    # Rule editing is separate from evaluating rules during admission.
    "src/Finance/GatewayRuleAdmin.php": {
        "gateway_admin", "payment_api_admin", "payment_ux",
        "current_database_isolation",
    },
    "src/Finance/PaymentApiAdmin.php": {
        "payment_api_admin", "api_staff_permissions", "gateway_admin", "payment_ux",
        "current_referral_settings", "current_database_isolation", "current_payment_readiness",
    },
    "src/Plans/Administration.php": {
        "customer_route_catalogue_admin", "current_referral_settings", "management_menu_context",
        "telegram_html_plan_prompts",
    },
    "src/Plans/Wizard.php": {
        "service_execution_commerce", "management_menu_context", "customer_route_catalogue_admin",
        "wallet_first_fresh_schema", "current_referral_settings", "telegram_html_plan_prompts",
    },
    "src/Plans/AddonAdmin.php": {
        "customer_route_catalogue_admin", "customer_route_shared_commerce", "service_execution_commerce",
        "management_menu_context", "telegram_html_composed_notices", "wallet_first_fresh_schema",
    },
    "src/Plans/Categories.php": {
        "customer_route_catalogue_admin", "current_support", "management_menu_context",
    },
    "src/Purchase/TrialCatalogue.php": {
        "current_customer_routes", "nonpaid_trial_bulk", "subscription_status_copy",
    },
    "src/Purchase/TrialProvision.php": {
        "nonpaid_trial_bulk", "current_customer_routes", "current_storage_integrity",
    },
    "src/Purchase/BulkReport.php": {
        "service_execution_core_strict", "service_execution_core_off",
        "service_execution_commerce", "service_execution_matrix_buy_variants",
        "service_execution_bulk_report", "service_execution_reports",
        "service_execution_referral", "service_execution_resolution", "service_execution_payment_actions",
        "nonpaid_trial_bulk", "current_customer_routes", "current_promotion_commerce",
    },
    "src/Broadcast/ButtonRoutes.php": {
        "current_promotion_commerce", "broadcast_automation",
    },
    "src/Broadcast/AutomationRoutes.php": {
        "current_promotion_commerce", "broadcast_automation",
    },
    "src/Broadcast/Buttons.php": {
        "current_promotion_commerce", "broadcast_delivery",
        "broadcast_automation", "broadcast_history_cleanup",
    },
    "src/Broadcast/AdvertisingReports.php": {
        "current_promotion_commerce", "broadcast_history_cleanup",
        "storage_maintenance", "service_execution_reports",
        "broadcast_automation",
    },
    "src/Broadcast/ActionRetention.php": {
        "storage_maintenance", "broadcast_history_cleanup", "broadcast_delivery",
    },
    "src/Broadcast/AutomationRetention.php": {
        "storage_maintenance", "broadcast_automation",
    },
    "src/Broadcast/DraftRetention.php": {
        "storage_maintenance", "broadcast_automation", "current_promotion_commerce",
    },
    "src/Subscription/LinkActions.php": {
        "current_subscription_actions", "current_customer_routes", "subscription_status_copy",
    },

}

# Each row is a semantic owner or a cross-cutting dependency boundary,
# not a list of changed-file exclusions. Overlap is intentional.
# Names refer to the existing runner roster, checked on every plan.
GROUPS = (
    # The actual gateway editor parses and validates the same rule document
    # as admission. A change to that common owner must still cover both.
    ("src/Finance/PaymentKeyAdmin.php src/Finance/PaymentPolicyAdmin.php src/Finance/PaymentPolicyEditor.php",
     "gateway_admin"),
    ("src/Admin/InstanceContent.php src/Presentation/* src/Telegram/Presentation.php src/Telegram/UserEvents.php src/Admin/ManagementFlow.php src/Admin/Roles.php src/Admin/Bans.php src/Admin/Unban.php",
     "customer_route_content customer_route_catalogue_admin customer_route_shared_commerce"),
    ("src/Plans/Addons.php src/Plans/Units.php src/Panel/ProviderAdmin.php src/Plans/Intervals.php",
     "customer_route_catalogue_admin customer_route_shared_commerce"),
    ("src/Finance/Routes/DiscountAdministration.php src/Finance/Discounts.php src/Finance/PromotionRules.php src/Finance/CommercialConditions.php src/Finance/PromotionBenefits.php src/Finance/PromotionReports.php src/Finance/Routes/PromotionAdministration.php src/Customers/Audience.php src/Customers/Segments.php src/Purchase/* src/Finance/CheckoutRoutes.php src/Finance/Routes/Checkout.php src/Plans/Addons.php src/Panel/ProviderRuntime.php src/Panel/ProviderStorage.php src/Services/Funding.php src/Services/Ownership.php",
     "customer_route_shared_commerce"),
    ("src/Backup/*",
     "current_automatic_backup"),
    ("src/Backup/Database.php src/Backup/Multipart.php",
     "backup_http_privacy"),
    ("settings/jdf.php",
     "bootstrap_privacy"),
    ("src/Support/*",
     "current_support"),
    ("src/Support/Routes.php",
     "customer_route_content"),
    ("src/Admin/ReferralSettings.php src/Finance/ReferralReward.php src/Finance/ServicePurchaseReferral.php",
     "current_referral_settings wallet_first_service_execution current_sales_discount current_customer_routes"),
    ("src/Admin/ManagementFlow.php src/Admin/ServerWizard.php src/Admin/IntentSafety.php src/Admin/Roles.php src/Admin/Bans.php src/Admin/Unban.php",
     "management_menu_context agency_current current_support current_channel_exemption onboarding admin_wallet payment_api_admin current_referral_settings"),
    ("src/Admin/InstanceContent.php src/Presentation/* src/Telegram/Presentation.php src/Telegram/UserEvents.php",
     "current_context_parity main_menu_wire_parity telegram_presentation telegram_html_composed_notices current_customer_routes current_subscription_actions onboarding management_menu_context agency_current subscription_status_copy current_support"),
    ("src/Agent/* src/Purchase/AgentPricing.php src/Finance/AgentDiscounts.php",
     "agency_current current_customer_routes current_promotion_commerce wallet_first_service_execution gateway_rules current_sales_discount current_referral_settings main_menu_wire_parity nonpaid_trial_bulk"),
    ("src/Customers/Audience.php src/Customers/Segments.php src/Customers/ActivityFacts.php src/Finance/AudienceConditionEditor.php",
     "current_audience_promotions current_promotion_commerce current_customer_routes current_wallet_promotions gateway_rules broadcast_delivery broadcast_automation current_sales_discount wallet_first_service_execution"),
    ("src/Customers/Marketing* src/Broadcast/PreferenceRoutes.php",
     "current_promotion_commerce current_audience_promotions broadcast_delivery broadcast_automation broadcast_composer onboarding"),
    ("src/Broadcast/* src/Jobs/BroadcastSend.php src/Jobs/MessageActions.php",
     "broadcast_delivery broadcast_history_cleanup broadcast_automation broadcast_composer current_promotion_commerce storage_maintenance"),
    ("src/Broadcast/Attribution.php src/Broadcast/AdvertisingReports.php src/Finance/ServiceConversionFacts.php",
     "current_promotion_commerce current_sales_discount current_customer_routes wallet_first_service_execution"),
    ("src/Finance/DraftRetention.php",
     "current_promotion_commerce payment_ux current_audience_promotions current_wallet_promotions storage_maintenance"),
    ("src/Finance/PaymentEvidence.php src/Finance/FollowupOutbox.php src/Finance/FollowupRetention.php src/Finance/OperationalRetention.php src/Finance/OperationalReports.php src/Finance/ReceiptNotices.php src/Finance/ServiceConversionFacts.php src/Finance/ServiceDelivery.php src/Finance/DeliveryParts.php src/Finance/DeliveryRetention.php",
     "message_storage_migration"),
    ("src/Finance/PaymentEvidence.php src/Finance/PaymentCredit.php src/Finance/HostedReceipt.php src/Finance/ReceiptMethods.php src/Finance/PaymentLifecycle.php",
     "payment_storage_migration"),
    ("src/Finance/DeliveryRetention.php",
     "storage_maintenance current_promotion_commerce wallet_first_manual wallet_first_service_execution nonpaid_trial_bulk"),
    ("src/Finance/FollowupRetention.php src/Finance/FollowupOutbox.php src/Finance/OperationalRetention.php src/Telegram/UserEvents.php",
     "storage_maintenance wallet_first_service_execution operational_report_outbox wallet_first_manual wallet_first_hosted current_wallet_promotions agency_current current_support onboarding"),
    ("src/Storage/*",
     "storage_maintenance cron_runner"),
    # The shared maintenance policy/lease are required by the actual
    # coordinator and source-real retention invocations, even where the
    # fixture includes Maintenance.php rather than its internal dependencies.
    ("src/Storage/Maintenance.php src/Storage/Policy.php src/Storage/DomainLease.php",
     "storage_maintenance wallet_first_service_execution wallet_first_fresh_schema wallet_first_manual wallet_first_hosted broadcast_delivery broadcast_automation operational_report_outbox agency_current native_import_alias_duplicate nonpaid_trial_bulk current_wallet_promotions"),
    ("src/Jobs/Checkpoint.php",
     "broadcast_delivery"),
    ("settings/cronRunner.php settings/CronExecution.php src/Updater/Gate.php src/Updater/CronQualification.php",
     "cron_runner"),
    ("src/Notifications/Warnings.php",
     "delete_reconfirmation_cron"),
    ("settings/rewardReport.php src/Finance/ServiceHistory.php src/Finance/ServiceReports.php src/Finance/PromotionReports.php",
     "current_sales_discount wallet_first_service_execution current_promotion_commerce current_referral_settings"),
    # Actual operations of the shared customer-route driver. A path used
    # by one switch branch is not a dependency of every driver consumer.
    ("src/Finance/PaymentPolicy*.php src/Finance/CheckoutPolicy.php src/Presentation/ConditionTree.php src/Finance/ReceiptMethods.php src/Finance/ServiceHistory.php src/Customers/Audience.php src/Customers/PhoneIdentity.php src/Finance/CheckoutAdmission.php src/Finance/PaymentLifecycle.php",
     "payment_policy gateway_rules gateway_admin current_payment_readiness"),
    ("src/Customers/PhoneIdentity.php",
     "phone_assurance"),
    ("src/Finance/PhoneCheckout.php src/Finance/Routes/PhoneAssurance.php src/Customers/PhoneIdentity.php",
     "current_customer_routes gateway_admin gateway_rules wallet_first_manual wallet_first_hosted wallet_first_funding current_promotion_commerce payment_ux manual_checkout_conversation current_wallet_promotions"),
    ("src/Finance/ReceiptNotices.php", "order_receipt_storage"),
    ("src/Finance/PromotionReports.php src/Finance/Routes/PromotionAdministration.php",
     "current_promotion_commerce current_wallet_promotions"),
    ("src/Finance/Routes/ManualCheckout.php src/Finance/Routes/PrePayment.php src/Finance/ManualReceipt.php src/Finance/ReceiptNotices.php src/Finance/FundingCheckout.php",
     "current_wallet_promotions"),
    ("src/Services/Resolution.php",
     "current_customer_routes current_promotion_commerce"),
    ("src/Finance/FollowupOutbox.php",
     "current_customer_routes current_promotion_commerce manual_checkout_conversation"),
    ("src/Finance/ApiPayments.php",
     "manual_checkout_conversation"),
    ("src/Finance/PromotionAdministration.php src/Finance/PromotionDrafts.php src/Finance/PromotionEditor.php src/Finance/PromotionGuidedEditor.php src/Finance/PromotionPresentation.php src/Finance/PromotionPatternEditor.php src/Finance/Routes/PromotionAdministration.php src/Finance/Routes/PromotionEvaluation.php src/Finance/Routes/CommercialPromotions.php src/Finance/CommercialQuote.php",
     "current_promotion_commerce current_audience_promotions current_wallet_promotions"),
    # The exact typed audience projection is also used by the phone-policy
    # administrator route. A narrow future projection edit must cover it.
    ("src/Finance/PromotionGuidedEditor.php","current_customer_routes gateway_admin"),
    ("src/Finance/PromotionRules.php src/Finance/CommercialConditions.php src/Finance/PromotionBenefits.php src/Finance/Discount* src/Finance/Routes/Discount*",
     "current_sales_discount current_promotion_commerce current_customer_routes current_audience_promotions current_wallet_promotions wallet_first_service_execution wallet_first_funding wallet_first_manual wallet_first_hosted"),
    ("src/Finance/ServiceRewards.php src/Finance/ServicePaymentOffers.php src/Finance/BenefitPatterns.php",
     "current_promotion_commerce current_sales_discount current_audience_promotions current_wallet_promotions wallet_first_service_execution wallet_first_funding wallet_first_manual wallet_first_hosted operational_report_outbox telegram_html_wallet_reports"),
    ("src/Finance/WalletPromotions.php src/Finance/Routes/WalletGift.php src/Finance/Routes/WalletRecharge.php src/Finance/WalletStart.php",
     "current_wallet_promotions wallet_first_credit wallet_first_funding wallet_first_manual wallet_first_hosted current_customer_routes gateway_rules manual_checkout_conversation current_promotion_commerce admin_wallet"),
    ("src/Finance/WalletAdjustments.php src/Finance/WalletReports.php src/Finance/Routes/AdminWallet.php src/Finance/WalletTransferFlow.php src/Finance/Routes/WalletTransfer.php",
     "wallet_first_ledger wallet_first_credit admin_wallet wallet_transfer current_wallet_promotions operational_report_outbox wallet_first_service_execution telegram_html_wallet_reports"),
    ("src/Finance/PaymentCredit.php src/Finance/PaymentMethodFacts.php src/Finance/FundingCheckout.php src/Finance/ServiceEffects.php src/Finance/PaymentEvidence.php",
     "wallet_first_credit wallet_first_funding wallet_first_manual wallet_first_hosted wallet_first_service_execution current_wallet_promotions current_customer_routes current_promotion_commerce manual_checkout_conversation evidence_http_privacy payment_ux indexed_payment_locks"),
    ("src/Finance/Manual* src/Finance/Receipt* src/Finance/AttentionMessages.php src/Finance/PaymentMessages.php src/Finance/Routes/Manual* src/Finance/Routes/PaymentActions.php src/Finance/Routes/PrePayment.php",
     "wallet_first_manual manual_checkout_conversation payment_ux wallet_first_funding wallet_first_hosted wallet_first_service_execution current_customer_routes current_promotion_commerce indexed_payment_locks api_staff_permissions wallet_callback_dispatch payment_reference operational_report_outbox telegram_html_composed_notices"),
    ("src/Finance/ApiPayment* src/Finance/PaymentApiAdmin.php src/Finance/PaymentKeyAdmin.php src/Finance/Gateway* src/Finance/Hosted* src/Finance/Routes/AutomaticGatewayReview.php pay/*",
     "gateway_rules payment_api_admin api_staff_permissions wallet_first_hosted wallet_first_manual wallet_first_funding current_customer_routes current_promotion_commerce payment_ux wallet_first_service_execution current_payment_readiness evidence_http_privacy browser_feedback"),
    ("src/Finance/PaymentPage.php index.php",
     "browser_feedback current_web_copy_parity"),
    ("src/Finance/CheckoutRoutes.php src/Finance/Routes/Checkout.php src/Finance/Routes/RenewalCheckout.php src/Finance/Routes/Extensions.php src/Purchase/* src/Plans/*",
     "current_customer_routes current_promotion_commerce current_sales_discount wallet_first_service_execution wallet_first_funding wallet_first_manual wallet_first_hosted gateway_rules payment_ux manual_checkout_conversation nonpaid_trial_bulk wallet_first_retirement wallet_first_fresh_schema management_menu_context telegram_html_plan_prompts"),
    ("src/Finance/Routes/ServiceAttention.php",
     "wallet_first_service_execution wallet_first_manual operational_report_outbox api_staff_permissions"),
    ("src/Finance/AutomaticRenewal.php src/Services/AutomaticRenewal.php",
     "wallet_first_service_execution current_customer_routes current_promotion_commerce current_sales_discount delete_reconfirmation"),
    ("src/Services/* src/Panel/* src/Subscription/PhysicalService.php",
     "wallet_first_service_execution current_subscription_actions current_native_provenance current_storage_integrity current_database_isolation pasarguard_http native_import_name_reuse native_import_alias_duplicate nonpaid_trial_bulk direct_gift_native scheduled_gift_native delete_reconfirmation subscription_status_copy"),
    ("src/Subscription/AccountDeletion.php",
     "delete_reconfirmation wallet_first_service_execution current_subscription_actions"),
    ("src/Subscription/AccountDetails.php src/Subscription/CustomerRoutes.php src/Subscription/ConfigRefresh.php src/Subscription/LinkActions.php src/Subscription/Presentation.php src/Subscription/Search.php src/Subscription/ServerDisplaySettings.php src/Subscription/SubLinkSettings.php",
     "current_subscription_actions current_customer_routes subscription_status_copy simple_server_display management_menu_context"),
    ("src/Subscription/AccountTransfers.php src/Subscription/OrderManagement.php src/Subscription/ManualAccounts.php src/Subscription/ExternalAccounts.php src/Subscription/ImportPreview.php src/Subscription/ImportRetention.php",
     "current_subscription_actions current_customer_routes wallet_first_service_execution native_import_name_reuse native_import_alias_duplicate nonpaid_trial_bulk storage_maintenance"),
    ("src/Subscription/DirectGift.php src/Subscription/GiftBatch.php settings/gift2all.php",
     "direct_gift_native scheduled_gift_native current_storage_integrity wallet_first_service_execution telegram_html_management_gift"),
    ("src/Subscription/Delivery.php src/Finance/Delivery* src/Finance/ServiceDelivery.php src/Finance/Followup* src/Finance/OperationalReports.php",
     "wallet_first_service_execution operational_report_fanout operational_report_outbox wallet_first_credit wallet_first_funding wallet_first_manual wallet_first_hosted current_wallet_promotions direct_gift_native scheduled_gift_native delete_reconfirmation nonpaid_trial_bulk admin_wallet current_support current_payment_readiness"),
    ("src/Diagnostics/*",
     "evidence_http_privacy telegram_log_privacy wallet_first_service_execution wallet_first_manual wallet_first_hosted current_payment_readiness"),
    ("phpqrcode/*",
     "telegram_presentation subscription_status_copy wallet_first_service_execution nonpaid_trial_bulk direct_gift_native"),
    ("settings/jdf.php",
     "current_context_parity current_sales_discount current_referral_settings current_promotion_commerce current_customer_routes"),
    ("health.php",
     "current_payment_readiness public_health"),
)

# Cheap cross-cutting source assertions detect changed direct calls, literal
# copy ownership and HTML call-site regressions even in an unexpected module.
SOURCE_AUDITS = {"current_copy_ownership", "telegram_html_callsite_parity"}
# The catalogs contain shared copy consumed by many real routes. Structural
# or behavioral value changes must not be treated as documentation changes.
CATALOG = "messages/fa/*"
# These catalog values participate in actual behavior. Cancellation is
# shared by customer, financial, operator and broadcast editors; the two
# config-message entries must agree on the removable CONNECT-LINK section.
BEHAVIORAL_CATALOG_SUITES = {
    "legacy_buttons.cancel": {"current_customer_routes", "customer_route_content", "customer_route_catalogue_admin", "customer_route_shared_commerce", "current_support",
        "management_menu_context", "manual_checkout_conversation", "payment_ux",
        "current_referral_settings", "current_subscription_actions",
        "service_execution_commerce", "payment_api_admin", "gateway_admin",
        "current_promotion_commerce", "current_wallet_promotions",
        "wallet_transfer", "admin_wallet", "agency_current",
        "broadcast_history_cleanup", "broadcast_delivery", "nonpaid_trial_bulk",
        "wallet_callback_dispatch"},
    "legacy_buttons.back_to_main": {"current_customer_routes", "customer_route_content", "current_support",
        "management_menu_context", "manual_checkout_conversation", "payment_ux"},
    "legacy_messages.config_details_message": {
        "simple_server_display", "current_customer_routes", "subscription_status_copy"},
    "subscription.presentation.config_message.text.2953f9a4ad": {
        "simple_server_display", "current_customer_routes", "subscription_status_copy"},
}
NO_PHP = {"telegram_e2e_driver", "installed_runtime_verification"}
# Only the listed non-native checks actually use a MariaDB fixture.
OTHER_DB = {"wallet_transfer", "current_native_provenance", "updater_database"}


# Declarative scheduling weights do not change test selection or proof
# semantics. Only the planner test consumes a timing-data-only change.
TIMING_DATA = "tools/ci_timings.json"
# Include transitive historical-schema fixtures: broadcast automation
# imports campaign stage migration, and renewal consent imports the
# released original schema and its matching seed.
HISTORY_SUITES = {"wallet_first_fresh_schema", "message_storage_migration", "order_receipt_storage",
                  "payment_storage_migration", "broadcast_composer", "broadcast_automation", "renewal_consent"}

# Existing opt-in tools are not production or registered regression inputs.
# A real transitive suite dependency always takes precedence over this fallback.
OPTIONAL_TOOLS = {
    "tools/benchmark_broadcast_storage.py", "tools/benchmark_draft_retention.py",
    "tools/benchmark_followup_retention.py", "tools/benchmark_mixed_retention.py",
    "tools/probe_pasarguard_native.php",
    "tools/storage_reclaim_inventory.sql",
}
TELEGRAM_SCENARIOS = "tools/fixtures/telegram_e2e_*.json"


def timing_hints(raw):
    values = json.loads(raw)
    if not isinstance(values, dict) or any(
            not isinstance(name, str) or type(value) is not int or value < 1
            for name, value in values.items()):
        raise ValueError("Invalid CI scheduling weights")
    return values


TIMING_HINTS = timing_hints((ROOT / TIMING_DATA).read_text(encoding="utf-8"))


def suite_weight(name, native):
    return TIMING_HINTS.get(name, 15 if name in native or name in OTHER_DB else 3)


def partition(selected, lint, native):
    """Balanced independent runners for broad changes; one for small plans."""
    if not selected and not lint:
        return []
    native = set(native) | OTHER_DB
    weights = {name: suite_weight(name, native) for name in selected}
    # Measured suite-seconds on a four-worker hosted runner. Aim for a
    # materially shorter critical path without spinning up extra small jobs.
    # This is only a scheduling preference, not a test or usage restriction.
    count = min(3, max(1, (sum(weights.values()) + 649) // 650), max(1, len(selected)))
    bins = [[] for _ in range(count)]
    loads = [0] * count
    for name in sorted(selected, key=lambda name: -weights[name]):
        pos = min(range(count), key=lambda index: (loads[index], index))
        bins[pos].append(name)
        loads[pos] += weights[name]
    return [
        {"id": str(index + 1), "selected": [name for name in selected if name in members],
         "lint_files": list(lint) if index == 0 else [],
         "requires_php": bool((lint if index == 0 else []) or set(members) - NO_PHP),
         "requires_mariadb": bool(set(members) & native),
         "requires_history": bool(set(members) & HISTORY_SUITES)}
        for index, members in enumerate(bins)
    ]


def matches(path, patterns):
    return any(fnmatchcase(path, pattern) for pattern in patterns)


def docs_only(path):
    return (path in {"README.md", "AGENTS.md", "messages/README.md", "third_party/phpqrcode/README.md",
                     "tools/ACCEPTANCE.md"}
            or path.startswith("docs/") and path.endswith(".md"))


def runtime_path(path):
    return path.endswith(".php") and (path in {
        "bot.php", "botRuntime.php", "config.php", "baseInfo.example.php", "index.php", "health.php"}
        or path.startswith(("src/", "pay/", "settings/", "messages/", "phpqrcode/", "update/")))


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def changes(base, head):
    if not re.fullmatch(r"[0-9a-f]{40}", base or "") or base == "0" * 40:
        return None
    try:
        # A rename is a deletion plus an addition; both paths matter.
        git("cat-file", "-e", base + "^{commit}")
        raw = git("diff", "--name-status", "--no-renames", "-z", base, head, "--")
        fields = raw.decode("utf-8").split("\0")[:-1]
        if len(fields) % 2:
            return None
        result = [(status, path) for status, path in zip(fields[::2], fields[1::2])]
        if any(status not in {"A", "M", "D"} or not path or
               PurePosixPath(path).is_absolute() or ".." in PurePosixPath(path).parts
               for status, path in result):
            return None
        return result
    except (subprocess.CalledProcessError, UnicodeError):
        return None


def python_comment_equivalent(before, after, tool_paths, *, preserve_positions=True):
    """Prove ordinary Python comments changed, not general code equivalence.

    Shared validators keep their original strict position-preserving proof.
    Ordinary test/fixture tools also allow inserted/deleted full-line and
    inline comments: exact non-comment text, AST and raw dependency names
    must still agree. Encoding/shebang, type comments and directives stay
    exact. Python string literals (including embedded PHP) are not comments.
    """
    if before == after:
        return False

    def masked(source):
        lines = io.StringIO(source).readlines()
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            row, col = token.start
            if (token.type == tokenize.COMMENT and row > 2
                    and (not preserve_positions or not lines[row - 1][:col].strip())
                    and token.string.startswith("# ")):
                # Current tooling consumes Python source and type comments,
                # not arbitrary lint pragmas. Keep directive-like lines exact.
                content = token.string[2:].lstrip()
                if not content or not content[0].isalpha() or re.match(
                        r"(?:type\b|noqa\b|pragma\b|nosec\b|pylint\b|ruff\b|mypy\b|"
                        r"pyright\b|fmt\b|isort\b|flake8\b|coverage\b|coding\b|[\w.-]+\s*[:=])",
                        content, re.I):
                    continue
                prefix, suffix = lines[row - 1][:col], lines[row - 1][token.end[1]:]
                if preserve_positions:
                    lines[row - 1] = prefix + "#" + suffix
                elif prefix.strip():
                    lines[row - 1] = prefix.rstrip(" \t") + suffix
                else:
                    lines[row - 1] = ""
        return "".join(lines)

    try:
        if masked(before) != masked(after):
            return False
        if ast.dump(ast.parse(before, type_comments=True), include_attributes=preserve_positions) != ast.dump(
                ast.parse(after, type_comments=True), include_attributes=preserve_positions):
            return False
        # The existing dependency graph also scans literal tool basenames
        # in raw source, so equivalent syntax alone is not sufficient.
        names = {PurePosixPath(p).name for p in tool_paths}
        return all((name in before) == (name in after) for name in names)
    except (SyntaxError, ValueError, tokenize.TokenError, IndexError):
        return False


def python_comment_changes(changed, before, after, sources, *, same_mode):
    """Existing regular Python tools only; shared validators retain strict proof."""
    result = {}
    for status, path in changed or ():
        if (status != "M" or path not in sources or not path.startswith("tools/")
                or not path.endswith(".py")):
            continue
        try:
            strict = matches(path, SHARED)
            if (same_mode(path) and python_comment_equivalent(
                    before(path), after(path), sources, preserve_positions=strict)):
                result[path] = "python_ci_comments" if strict else "python_comments"
        except (OSError, UnicodeError, subprocess.SubprocessError):
            pass
    return result


def same_regular_git_mode(base, head, path):
    """Reject mode/type changes even when the text is otherwise equivalent."""
    def entry(ref):
        raw = git("ls-tree", "-z", ref, "--", path)
        parts = raw.split(b"\0")
        if len(parts) != 2 or not parts[0] or parts[1]:
            return None
        meta, name = parts[0].split(b"\t", 1)
        mode, kind, _ = meta.split()
        if name.decode("utf-8") != path or kind != b"blob" or mode not in (b"100644", b"100755"):
            return None
        return mode
    before, after = entry(base), entry(head)
    return before is not None and before == after


def inventory():
    # Read only committed files. A dirty checkout is rejected by the runner.
    paths = git("ls-files", "-z").decode("utf-8").split("\0")
    return sorted(p for p in paths if p.startswith("tools/") and
                  p.endswith((".py", ".php", ".js", ".json", ".txt")))


def tool_dependencies(paths, sources):
    """Transitive helper dependencies for test-only changes.

    Python local imports plus literal file references cover the current
    fixture conventions, including subprocess drivers and JSON contracts.
    Unknown tool paths fall back to full rather than silently skipping.
    """
    modules = {p.removeprefix("tools/").removesuffix(".py").replace("/", "."): p
               for p in paths if p.endswith(".py")}
    basenames = {}
    for p in paths:
        basenames.setdefault(PurePosixPath(p).name, []).append(p)
    graph = {}
    for path, source in sources.items():
        direct = {p for name, candidates in basenames.items() if name in source
                  for p in candidates if p != path}
        if path.endswith(".py"):
            for node in ast.walk(ast.parse(source, filename=path)):
                names = []
                if isinstance(node, ast.Import):
                    names = [n.name for n in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                    names += [(node.module or "") + "." + n.name for n in node.names]
                for name in names:
                    name = name.removeprefix("tools.")
                    if name in modules and modules[name] != path:
                        direct.add(modules[name])
        graph[path] = direct
    return graph


def closure(start, graph):
    pending = list(start)
    seen = set()
    while pending:
        item = pending.pop()
        if item not in seen:
            seen.add(item)
            pending.extend(graph.get(item, ()))
    return seen


def prepare_dependencies(roster, sources):
    graph = tool_dependencies(sources.keys(), sources)
    dependencies = {}
    for name, command, _ in roster:
        roots = [arg for arg in command if arg in sources]
        if not roots:
            raise ValueError("suite has no tracked test driver: " + name)
        # Planner unit tests import the registry to inspect the roster, not
        # to execute its suite drivers. Those are not its test dependencies.
        if name == "ci_impact":
            dependencies[name] = set(roots) | {
                "tools/ci_quick.py", "tools/ci_impact.py", "tools/ci_content.py",
                "tools/ci_previous.py", "tools/package_current.py", "tools/catalog_fixture.py",
                "tools/source_fixture.py", "tools/source_scan.php", TIMING_DATA}
        else:
            dependencies[name] = closure(roots, graph)
            if name == "telegram_e2e_driver":
                # The test discovers journey files with a glob; literal
                # filename scanning alone misses new and non-required journeys.
                dependencies[name].update(p for p in sources if fnmatchcase(p, TELEGRAM_SCENARIOS))
    return dependencies


def make_plan(*, roster, native, runtime, changed, sources, full=False, base=None, head=None, dependencies=None, inert=None, copy=None, input_labels=(), presentation=None):
    """Pure planner, with no test execution or service dependencies."""
    names = {name for name, _, _ in roster}
    groups = [(patterns.split(), expand_families(set(owners.split()))) for patterns, owners in GROUPS]
    known = set().union(*(owners for _, owners in groups), SOURCE_AUDITS)
    known.update(set().union(*BEHAVIORAL_CATALOG_SUITES.values(), *LEAF_OWNERS.values()))
    if not known <= names:
        raise ValueError("impact references unregistered suites: " + repr(sorted(known - names)))
    if not TIMING_HINTS.keys() <= names or not HISTORY_SUITES <= names:
        raise ValueError("CI scheduling/history data references an unregistered suite")
    if dependencies is None:
        dependencies = prepare_dependencies(roster, sources)
    runtime = set(runtime)
    inert = inert or {}
    copy = copy or {}
    selected = set()
    lint = set()
    package = False
    reason = "affected"
    if full or changed is None:
        reason = "explicit_full" if full else "base_unavailable"
    else:
        for status, path in changed:
            if path in NOTICE_FILES:
                package = True
                continue
            if (path == "third_party/phpqrcode/VERSION" or
                    matches(path, ("third_party/phpqrcode/lib/full/*.php",
                                   "third_party/phpqrcode/tools/*.php"))):
                # The current planner proof also rebuilds the QR library from
                # preferred source. Its editable inputs are not runtime files.
                selected.add("ci_impact")
                continue
            if docs_only(path):
                continue
            if path in inert:
                package = package or path in runtime
                continue
            if path in copy:
                package = True
                behavioral = set(copy[path]) & (set(input_labels) | BEHAVIORAL_CATALOG_SUITES.keys())
                if behavioral:
                    if not behavioral <= BEHAVIORAL_CATALOG_SUITES.keys():
                        reason = "unmapped_input_command:" + path
                        break
                    selected.update(set().union(*(BEHAVIORAL_CATALOG_SUITES[key] for key in behavioral)))
                    lint.add(path)
                continue
            if path == "tools/package_current.py" and status == "M":
                selected.update({"ci_impact", "installed_runtime_verification",
                                 "current_payment_readiness"})
                package = True
                continue
            if matches(path, SHARED) or matches(path, (CATALOG,)):
                reason = "shared_contract:" + path
                break
            if runtime_path(path):
                if status != "M" or path not in runtime:
                    reason = "runtime_membership_changed:" + path
                    break
                owners = (LEAF_OWNERS[path] if path in LEAF_OWNERS else
                          set().union(*(owners for patterns, owners in groups
                                        if matches(path, patterns))))
                # Literal references in the actual suite driver supplement
                # the semantic ownership map. Transitive helper references
                # are for *test-file* changes: a shared helper may contain
                # routes or preflight probes that this suite never executes.
                direct = {name for name, command, _ in roster
                          if name not in NO_PHP and name != "ci_impact" and
                          (name != "cron_runner" or path in CRON_FIXTURE_RUNTIME) and
                          any(path in sources[p] for p in command if p in sources)}
                if not owners and not direct:
                    reason = "unmapped_runtime:" + path
                    break
                audits = SOURCE_AUDITS if presentation is None or path in presentation else set()
                affected = (owners | direct) - SOURCE_AUDITS | audits
                if path in SERVICE_ROUTE_SECTIONS:
                    affected -= {name for name,(section,_) in SERVICE_VARIANTS.items()
                                 if section not in SERVICE_ROUTE_SECTIONS[path]}
                if path == "src/Finance/GatewayRuleAdmin.php":
                    # The policy driver and editor share a test file, but
                    # only the editor loads/uses this actual route.
                    affected.discard("gateway_rules")
                if path in DELETE_ROUTE_SECTIONS:
                    affected -= {name for name,section in DELETE_VARIANTS.items()
                                 if section not in DELETE_ROUTE_SECTIONS[path]}
                selected.update(affected)
                lint.add(path)
                package = True
                continue
            if path.startswith("tools/"):
                affected = {name for name, deps in dependencies.items() if path in deps}
                if fnmatchcase(path, TELEGRAM_SCENARIOS) or path == "tools/telegram_e2e_requirements.txt":
                    affected.add("telegram_e2e_driver")
                if affected:
                    selected.update(affected)
                    continue
                if status == "M" and path in OPTIONAL_TOOLS:
                    inert[path] = "known_opt_in_tool"
                    continue
                if (status in {"A", "M"} and path.startswith("tools/test_")
                        and path.endswith((".py", ".php")) and path in sources):
                    # Standalone operator/optional test drivers do not change
                    # the application or any registered regression suite.
                    inert[path] = "unregistered_test_only"
                    continue
            reason = "unmapped_change:" + path
            break

    if reason != "affected":
        selected = names
        lint = runtime
        package = True
        mode = "full"
    else:
        mode = "affected" if selected or lint else "none"
        if mode == "none":
            reason = "nonbehavioral_runtime_change" if package else "no_runtime_or_test_change"
    selected = [name for name, _, _ in roster if name in selected]
    return {"mode": mode, "reason": reason, "base": base, "head": head,
            "changed_paths": None if changed is None else [list(row) for row in changed],
            "selected": selected,
            "nonbehavioral_paths": inert, "copy_keys": copy,
            "skipped": [name for name, _, _ in roster if name not in selected],
            "lint_files": sorted(lint), "package": package,
            "shards": partition(selected, sorted(lint), native),
            "requires_php": bool(lint or set(selected) - NO_PHP),
            "requires_mariadb": bool(set(selected) & (set(native) | OTHER_DB))}
