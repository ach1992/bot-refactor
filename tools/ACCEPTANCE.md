# AChBot acceptance scenarios

Test-only catalogue: journey selection, fixture requirements and acceptance
criteria. It does not define product behavior or modify PROJECT-SPEC.md.
Executable fixtures and the CI roster own detailed automated assertions;
the active acceptance issue owns installed results, exact identities and
unresolved findings. Do not copy changing results or private data here.

## Execution and evidence

1. Source: current affected/full CI, real PHP and disposable MariaDB;
   controlled loopback providers, deterministic interleavings and failures.
   Reuse exact-source validated reports, not a parallel implementation.
2. Webhook and transport: existing focused loopback ingress, transport,
   provider-fault and database checks. Verify actual installed authenticated
   webhook and byte-exact test file delivery separately in dedicated QA.
3. Real interaction: dedicated test bot, dedicated accounts, authorized
   test providers and synthetic payment evidence only. Use Telyx's
   declarative runner with unique run and operation IDs, observed exact
   message/button identity, checkpoint, assertions and backend readback;
   as the primary route. The existing opt-in telegram_e2e.py and its
   tools/fixtures/telegram_e2e_*.json are independent direct real-network
   utility/expectation fixtures. Use known fresh fixtures or
   reconcile the preceding state. Do not fabricate real webhook updates.
4. Rendered UX: inspect actual Telegram mobile and desktop screens, light/
   dark and appropriate text sizes, each distinct state. Telegram history
   verifies text/buttons/interaction, not rendered layout. Preserve
   approved behavior; obtain Owner approval for new visible changes.

For each applicable layer record PASS / FAIL / BLOCKED / NOT_RUN, exact
source/runtime identity, scenario, actor, fixture, executed action, original
message/ACK/effect IDs, before/after DB/ledger/native facts, and sanitized
diagnostic evidence. A source PASS is not a real or rendered PASS. An
unknown outcome is not evidence that nothing happened; reconcile original
state before retry. Distinguish fixture, transport, tool and product
failures; retain original failure and linked retest. No real funds, live
customer messaging, shared-provider fault injection or production mutation.
Keep designated environments until Owner requests removal; bot off idle.

## Business and UI journey catalogue

Instantiate applicable positive, negative, cancel/back, stale and repeated
variants. CI identifiers refer to tools/ci_quick.py. The expected visible
and persistent outcomes must BOTH hold; do not infer one from the other.

| ID | Actions and variants | Acceptance | Existing source checks |
|---|---|---|---|
| A01 | First/repeat /start, profile without username, long/mixed-script name, configured/default welcome, Help/Home, on/off | Correct role menu, one welcome/report, no duplicate placeholder, no dead end, off denies customer use, identity preserved | onboarding, main_menu_wire_parity, current_context_parity, customer_route_content |
| A02 | Contact verification, own/foreign/invalid phone, membership, ban/unban, referral/reward, invalid/self/duplicate invite | Clear prompts and cancel, verified identity, one earned reward, no invalid access | onboarding, current_referral_settings, customer_route_content |
| A03 | Owner/manager/operator/support/customer/agent; grant/edit/revoke while editor open; historical and foreign controls | Exactly allowed actions, denied unauthorized effects, correct reports | api_staff_permissions, management_menu_context, admin_wallet, payment_api_admin, gateway_admin, current_support, agency_current |
| C01 | Account, wallet and history; empty/active/expired/imported subscriptions; many items, search/pagination, back/refresh | Owned data, intelligible empty/loading/expired states, literal IDs and links, no unrelated mutation | current_subscription_actions, subscription_status_copy, simple_server_display, current_customer_routes |
| C02 | Both logical servers, category/plan, standard/custom/agent/bulk purchase, inactive/invalid catalogue, sales disabled, zero-price offer | Correct current offer/price/quantity, truthful reason, no effect before admission, exact Native group/entitlements and delivery | current_customer_routes, nonpaid_trial_bulk, service_execution_commerce, gateway_rules, agency_current, service_execution_matrix, service_execution_matrix_buy_variants |
| C03 | Wallet buy sufficient/insufficient, concurrent checkout, old selector, cancel, status repeat | One debit and one original service or no effect; exact delivery/readback | wallet_first_funding, wallet_first_ledger, service_execution_core_strict, service_execution_core_off, payment_ux |
| C04 | Trial eligible/used/disabled; admin free/bulk creation one/many/invalid count | Correct eligibility/one trial, precise account/group and individual/aggregate result, no payment | nonpaid_trial_bulk, service_execution_names, service_execution_bulk_report |
| C05 | Renew active/expired, confirm/cancel; increase day/volume; global/server/exact group scopes; changed price/identity, parallel edits | Accurate warning/quote, winning scope, one debit, verified reset/absolute quota/expiry and unchanged Native identity; successful edit notice opens same subscription in separate view and preserves receipt | service_execution_core_strict, service_execution_core_off, service_execution_commerce, current_subscription_actions, service_execution_matrix |
| C06 | Auto-renew toggle, due/not due, sufficient/insufficient funds, settings, concurrent manual renew/worker | One due original renewal, no premature debit, truthful low balance and setting, same-subscription success action | service_execution_core_strict, service_execution_core_off, current_subscription_actions, cron_runner |
| C07 | Config/QR, refresh/rotate links, external import duplicate/alias, transfer, plan change | Exact owned configuration and physical identity, no duplicate CREATE/debit; correct references and group | current_subscription_actions, native_import_name_reuse, native_import_alias_duplicate, current_native_provenance, simple_server_display |
| C08 | Delete/cancel/confirm, missing/already-deleted/changed native identity, alias, expiry warning/grace | Explicit confirmation and exact original identity, hold uncertainty, no blind replay | delete_reconfirmation_callback, delete_reconfirmation_recovery, delete_reconfirmation_claims, delete_reconfirmation_cron |
| P01 | Fixed/custom recharge, invalid number/locale/boundary, recovery/cancel/stale button | Current validation, useful error, no balance/ledger/invoice change on invalid/cancel | wallet_first_manual, current_customer_routes, wallet_callback_dispatch, telegram_e2e_driver |
| P02 | Bank quote exact randomized amount Toman/Rial, photo/wrong media, cancel before/after request, stale receipt, expiry | One coherent original quote/status, preserve admitted proof, canceled editor cannot revive | manual_checkout_conversation, payment_ux, wallet_first_manual |
| P03 | SMS exact amount/time/source, early/late/wrong amount/time/unit/source, duplicate/ambiguous invoice, provider read/consume failure, status repeat | Exact authenticated evidence once, valid late funds, no wrong/ambiguous credit, truthful pending/recovery | wallet_first_manual, wallet_first_credit, evidence_http_privacy, indexed_payment_locks |
| P04 | Gift valid/malformed/wrong game/value/amount, used/expired/revoked, duplicate code, verify/redeem lost response, review | Valid original proof once, understandable invalid/recovery, no duplicate consumption/credit | wallet_first_manual, wallet_first_credit, payment_api_admin |
| P05 | Staff receipt approve/reject/reason cancel, concurrent/stale decisions, already API confirmed | Authorized decision only, customer/staff cards converge, one ledger delta or none | wallet_first_manual, payment_ux, api_staff_permissions, operational_report_fanout, operational_report_outbox |
| P06 | Configured manual USDT BEP20/TRC20/ERC20 and TRX, rate/network/address, missing setting, cancel, staff proof | Correct configured amount/network, no unconfigured method, synthetic payment only | gateway_rules, wallet_first_manual, payment_api_admin, manual_checkout_conversation |
| P07 | NOWPayments browser create/return, pending/partial/finished, wrong/duplicate proof, provider fault/retry | Browser alone never credits; authenticated original settlement and truthful recovery; sandbox if available | wallet_first_hosted, browser_feedback, payment_reference, current_payment_readiness |
| P08 | Gateway enable/config, audience/amount cap and fallback/exemption, insufficient wallet, stale quote, concurrent setting | Only applicable methods, no invalid forced fallback, admitted original preserved, specific diagnostics | gateway_rules, gateway_admin, payment_api_admin, current_customer_routes, payment_ux |
| W01 | Wallet transfer valid/zero/negative/insufficient/self/unknown recipient, cancel/concurrent; admin credit/debit/debt confirmation | Exact paired ledger movements or none, correct balances/notices, audit actor, reports once | wallet_transfer, admin_wallet, wallet_first_ledger, wallet_first_credit |
| W02 | Wallet gift codes and top-up reward: valid/invalid/reused/expired/exhausted, eligibility, preview/activate/pause, late principal/reward recovery | Separate principal/bonus/gift ledger, one reward, no quota consumption without successful funding, accurate reports | current_wallet_promotions, current_promotion_commerce, wallet_first_credit |
| M01 | Server add/edit/disable/connection verification, plan/category CRUD, invalid group/referenced category, price changes | Valid native capabilities and references; clear errors; no stale quote confusion/unrelated write | management_menu_context, pasarguard_http, customer_route_catalogue_admin, service_execution_commerce, current_storage_integrity |
| M02 | Add-on Global/Server/Group-set CRUD, duplicate/malformed scopes, concurrent editor | Exact list/scope, specific error, retained editor, precedence and pinned quote | customer_route_catalogue_admin, service_execution_commerce, current_subscription_actions |
| M03 | Admin lookup/search/pagination, moderation, manual account/import, direct/scheduled gifts of day/volume, individual and batch | Scoped actor/account and exact effect, readback, truthful individual/aggregate counts and recovery | current_subscription_actions, direct_gift_native, scheduled_gift_native, nonpaid_trial_bulk, current_support |
| M04 | Bot settings, brand/text/buttons/tutorial, contact/support/referral, channel/report targets, keys, invalid input, cancel/reopen | Saved value reflected; other settings intact; private fields protected, correct permissions | onboarding, current_referral_settings, payment_api_admin, management_menu_context, customer_route_content, gateway_admin, current_context_parity |
| M05 | Attention inbox payment/service/delivery, unresolved original, authorized recovery and stale decision | Only actionable original evidence, truthful state, no financial replay | service_execution_payment_actions, wallet_first_manual, payment_ux, operational_report_outbox |
| S01 | Agent application/cancel/approve/reject/reapply, discount, single/bulk/custom/renew/add-on/search | Correct role and price, no unearned entitlement, reports consistent | agency_current, current_customer_routes, current_promotion_commerce |
| S02 | Coupon create/edit/preview/activate, apply/replace/remove; fixed Toman/percentage/full saving; minimum/maximum; fixed or ratio bonus days/volume, optional cap, combined/cross-dimension benefits | Correct quote and effective units, exact current card/buttons, no quota on preview, one use at funding; no hidden old coupon | current_sales_discount, current_promotion_commerce, current_customer_routes, wallet_first_funding, service_execution_commerce, service_execution_matrix, service_execution_matrix_buy_variants |
| S03 | Automatic campaign: same price/bonus variants including unit-only, overlap/priority, stack or forbid coupon, standard/custom/bulk/agent/renew/day/volume/auto-renew, server/plan/category scope | Exact eligible campaign and applied amount/units, correct priority/stacking, original terms pinned after pause/edit, Native readback, zero-price no fabricated debit | current_promotion_commerce, current_audience_promotions, service_execution_commerce, service_execution_core_strict, service_execution_core_off, service_execution_matrix, service_execution_matrix_buy_variants |
| S04 | Draft save/resume/discard, preview, activate, start/end dates, quota/per-user limit, pause/archive, last-slot concurrency, stale/changed preview | Preview nonmutating; exact current approval; disabled/expired/wrong audience not applied; original admission preserved; no double use | current_promotion_commerce, current_sales_discount, current_audience_promotions, wallet_first_funding |
| S05 | Audience: everyone, explicit users, customers/agents, registered age, wallet, spending/history, trial/referred/abandoned/inactive/active/expired subscription, server/plan/category and saved AND/OR segments | Exact recipient IDs, independent preview count and revision, distinguish zero/unknown, changes/archives handled, no silent widening | current_audience_promotions, current_promotion_commerce, broadcast_automation |
| B01 | Ordinary message to single user/selected group/all; text, formatting, photo/media/forward, link/CTA, preview/edit/cancel/confirm, immediate job, stop/resume, history edit/delete | Explicit content/recipient preview and frozen roster; exactly accepted/rejected/unknown/pending counts; no unintended send or replay; preserve essential originals | broadcast_delivery, broadcast_history_cleanup, operational_report_outbox |
| B02 | Campaign/advertising linked to rule/segment, marketing opt-out/in/owner restoration, immediate, once, repeating schedule, condition episode, preview/approve, pause/end/resume and edit future occurrence | Exact authorized audience/content; one occurrence and one episode per policy; no historical replay; attribution only from recorded delivery/eligible conversion | broadcast_automation, current_promotion_commerce, current_audience_promotions, broadcast_delivery |
| B03 | Delivery failures (blocked user, 400, 429 Retry-After, 5xx, disconnect before/after apply), duplicate worker, interrupted batch and changed audience, report filters | Correct per-recipient outcomes and resumable independent progress; no unknown send replay; counts reflect journal, no fabricated reach/conversion | broadcast_delivery, broadcast_automation, broadcast_history_cleanup, operational_report_outbox |
| H01 | Support ticket/category/create/media/list/reply/close, staff queue/permission, empty/cancel, notification preferences | Correct actor/thread/context, truthful state, private content protected | current_support, api_staff_permissions, current_customer_routes |
| R01 | Wallet/service/payment/promotion/broadcast reporting, owner/staff/channel, original human/API actor, retries, long/multipart, sent/failed/unknown | Exact original IDs/amounts/units/recipients/counters; truthful delivery and no finance replay | operational_report_fanout, operational_report_outbox, service_execution_reports, telegram_html_wallet_reports, service_execution_bulk_report |
| O01 | Fresh bootstrap, schema/config invalid, health, webhook secret/source/method, package/manifest, readiness, private file HTTP | Correct status, meaningful private diagnostic, no unauthorized state or credential disclosure | public_health, bootstrap_privacy, webhook_config, wallet_first_fresh_schema, installed_runtime_verification, current_payment_readiness |
| O02 | Cron coordinator, overlap, failed child, restart/locks, expiry/payment/gift/referral/ads maintenance | Independent progress, exact durable original, no duplicate effect, truthful errors and fresh health | cron_runner, scheduled_gift_native, broadcast_automation, delete_reconfirmation_cron |
| O03 | Backup creation/verify/isolated restore, multipart reconstruction, disk/upload/permission interruptions, invalid archive | Original state protected, byte-verified recovery, no public data or false delivery | current_automatic_backup, backup_http_privacy, current_storage_integrity, current_database_isolation |
| U01 | All distinct customer/staff screens, new/edit/delete/reply keyboard, long mixed Persian/LTR, money/dates/units, errors/alerts/empty/loading/success, stale keyboard and cancel | Findable next action, readable RTL labels/numbers, no duplicate/contradictory states, correct context, clear recovery, retained financial evidence. Rendered client review independent | telegram_endpoint, telegram_presentation, telegram_e2e_driver, payment_ux, current_copy_ownership, current_context_parity, telegram_html_callsite_parity, current_web_copy_parity, telegram_html_discount_compositions, telegram_html_wallet_reports, telegram_html_composed_notices, telegram_html_management_gift, telegram_html_plan_prompts, browser_feedback |

## Fault and recovery matrix

At each applicable boundary exercise actual read/write: Telegram webhook,
send/edit/delete/answer/file; DB begin/lock/commit; SMS list/consume,
Gift verify/redeem; hosted create/check; Native GET/CREATE/PUT/reset/delete;
Cron, backup, reports and broadcast. Reuse existing focused case reports,
add missing assertions to their owners. Never inject a fault into a shared
real remote service.

| ID | Fault / interleaving | Required observation |
|---|---|---|
| F01 | DNS, refused connection, TLS/auth failure, pre-apply disconnect, read timeout, unavailable endpoint | No invented success, useful diagnostic, independent work progresses, retry only as actual outcome allows |
| F02 | Applied effect then lost response, client disconnect, truncated/invalid JSON | Original identity retained; authoritative readback; no blind resend, credit, consume, Native create/modify/reset/delete |
| F03 | HTTP 400/401/403/404, 429 Retry-After, 5xx, semantic rejection | Distinguish definite rejection/ambiguity; no retry storm; accurate status and recovery |
| F04 | Unauthorized/invalid/duplicate webhook, out-of-order/stale callback, double click, foreign actor/chat, simultaneous action | Exact admission/ownership, no unexpected effect, original once-only result |
| F05 | DB down, rollback/commit ACK lost, lock timeout/deadlock/constraint conflict, concurrent writer | Atomic durable ledger and result; recover original after readback; no partial money/account effect |
| F06 | Worker killed before claim, after claim, after external effect, before finalization, after commit/before delivery | Original durable checkpoint, safe resume or review, independent job progress, no repeated side effect |
| F07 | Native GET down, identity/entitlement/group/credential drift, partial reset/modify or already created/deleted | Verified original physical identity and absolute entitlement, hold ambiguity, never guess/replay |
| F08 | Payment proof delayed/duplicate/expired, amount collision, consumption applied then disconnect, provider unavailable plus staff action | One authenticated proof and credit, correct late settlement, no duplicate consumption or effect |
| F09 | Telegram text/media/edit/delete/ACK failure, blocked recipient, HTML/long text, unknown delivery | Financial/native result unchanged, actual recipient delivery outcome, original evidence, safe navigation/recovery |
| F10 | Concurrent users, staff, workers, last discount slot, wallet insufficient, schedule overlap, batch partial failure | Exact locks/allowance/ledger, no duplicate, no starvation, accurate counts |
| F11 | Disk/permission/backup/upload/restore interruption, process termination and retention failure | Verified recoverable original, no data loss/private exposure, actionable diagnosis |
| F12 | Long/malformed Unicode, RTL/LTR, duplicate/empty input, cancel/back, time zone/calendar/currency boundary | Valid rendering/escaping, useful recovery, no stale destructive action, exact numbers/dates |

## Exit

Current required source gates PASS; real dedicated cases, provider-backed
assertions and rendered states individually proven or explicitly unresolved;
no unexplained unauthorized action, duplicate/lost money, wrong Native
entitlement, leaked data, unusable navigation or misleading status. Retest
affected cases and regressions after approved fixes. Keep independent
review and Owner integration/production gates separate.
