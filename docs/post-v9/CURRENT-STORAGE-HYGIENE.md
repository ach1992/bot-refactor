# Current storage and isolation contract

Scope: current Stable product and storage contract ([#236](https://github.com/ach1992/bot-refactor/issues/236)). The runtime
targets only the current schema. PasarGuard is the current physical provider;
historical Native evidence is not an executable legacy provider.

## Database resources and state ownership

MariaDB advisory locks are instance-wide, not database-wide. Settings
documents (BOT_STATES, payment keys, referral settings, server display),
physical panel-group creation, signup, discount writers, report and followup
leases use actual selected database identity plus resource identity.
Physical operations and original-credential delivery use the same
database-scoped account lease. The existing immutable physical journal key
is an account identity, distinct from the session lock name. Never rewrite
it in a sealed intent. Payment-hosted, delivery and service execution
leases already use actual database identity and their respective numeric
resource IDs; the service scheduler's SQL free-lock predicate must agree
with its PHP name. Cron and backup filesystem locks remain installation
scoped. SQL row locks and transaction ordering remain resource-specific.

Separate bots must have separate databases. This isolation does not grant
two independent bots authority to mutate the same remote account, nor
provide a remote compare-and-swap. The Native delayed-write counterexample
remains an acknowledged limitation of the provider contract; a passing
characterization test is not proof that it has been solved.

The [canonical schema](../../database/current-schema.sql) defines the
current table roster, columns, identities, constraints and indexes.
The following state owners explain the important ownership boundaries;
preserve their current reader/writer contracts.

| Owner | Tables |
| --- | --- |
| Account, configuration and catalogue | users, setting, server_info, server_config, server_categories, server_plans, add_link, needed_sofwares |
| Subscriptions and entitlements | orders_list, increase_order, increase_day, increase_plan, gift_list, discounts |
| Promotions, audience and original discount allowance | customer_segments, promotion_admin_drafts, discount_redemptions, discount_allowance_adjustments |
| Original money and attribution | pays, payment_attempts, payment_transactions, wallet_entries, wallet_adjustments, referral_awards |
| Payment delivery, receipts and projections | payment_delivery_intents, payment_delivery_attempts, payment_delivery_parts, payment_followup_intents, payment_followup_attempts, payment_message_refs |
| Native lifecycle and evidence | service_operations, service_effects, service_mutations, service_plan_changes |
| Support and communication | chats, chats_info, send_list, bc_jobs, bc_messages |
| Broadcast recipients, cleanup, automation and advertising evidence | broadcast_recipients, broadcast_history_cleanup, broadcast_automations, broadcast_automation_members, broadcast_ad_entries, broadcast_ad_attributions |

Current support history, chat/message identities, historical receipt text
and original Native evidence are data, not old runtime dependencies.
Unknown settings, unclassified history or unresolved business states
are not permission to delete or reinterpret them.

## Completed historical migrations (#251, #254)

The discount-allowance additions and collation normalization were delivered
through v0.12.7. Their actual installed and recovery evidence belongs to
[#183](https://github.com/ach1992/bot-refactor/issues/183). The historical
[operator procedure](https://github.com/ach1992/bot-refactor/blob/a29efb2fecf6d5f46ad9b3d79996cab94e0478e1/docs/post-v9/CURRENT-STORAGE-HYGIENE.md)
and exact [discount DDL generator](https://github.com/ach1992/bot-refactor/blob/a29efb2fecf6d5f46ad9b3d79996cab94e0478e1/tools/discount_251_schema_plan.py)
and [collation DDL generator](https://github.com/ach1992/bot-refactor/blob/a29efb2fecf6d5f46ad9b3d79996cab94e0478e1/tools/storage_collation_plan.py)
remain available in the immutable v0.12.7 source. They are historical
evidence, not current upgrade commands. Do not replay completed DDL or
reactivate an incompatible earlier writer. Unknown historical allowance,
receipt and operation evidence must not be reset or inferred.

The current database and table defaults are `utf8mb4 / utf8mb4_unicode_ci`.
Explicit `utf8mb4_bin` and `ascii_bin` identity columns retain their
semantics; `add_link.token` is binary and `add_link.remark` remains
case-insensitive. The current supported additive upgrade from the installed
v0.12.7 baseline is described below.

## Current persisted data and integrity

- Discount rule identity is preserved on archival. Existing `used_by`
  values remain frozen historical allowance evidence; do not infer
  completed purchases or manufacture operation links. New uses are
  operation-bound, with separate durable adjustment and terminal history.
  Existing-instance activation of the new schema requires a separately
  authorized migration and preflight; never reset counters or rewrite
  already admitted quotes. Unadmitted legacy discount drafts without
  verifiable rule identity require a fresh quote.


- Physical panel groups use the ACHBOT_PANEL_GROUP discriminator and actual
  setting row ID. Retain server_info.panel_group_id and the group membership.
- The sealed gift reference and plan fingerprint formats retain their original
  zero slot even though the former inbound_id columns are absent. Never rehash
  original evidence or change the sealed data representation.
- Preserve current payment configuration, source watermark, current field
  revisions, actor identity and unclassified history. Well-formed historical
  revisions do not block active editors or authorize retired callbacks.
- Preserve orders_list.uuid, original provider origin, and persisted effect,
  mutation, operation, plan and delivery identities. Historical financial
  opening entries, debt and original ledger/receipt evidence remain valid data.
  Never resurrect retired providers, invent proof or replay old effects.
- Actual unresolved financial exceptions remain tracked in
  [#26](https://github.com/ach1992/bot-refactor/issues/26) and
  [#157](https://github.com/ach1992/bot-refactor/issues/157).

Fresh installations use database/current-schema.sql. Existing databases are
not fresh installations. Before any authorized future database change verify
the exact schema, source identity, authentic state and restorable private
backup; protect IDs, allocation counters, values, generated columns, foreign
keys, and current business evidence. Current CI exercises a disposable
same-schema restore and current group/sealed identity access in both MySQLi
modes, and two separate databases on the same MariaDB instance. This does
not establish readiness of an uninspected live instance.

See [CI validation](CI-VALIDATION.md) and
[Wallet-first architecture](WALLET-FIRST-ARCHITECTURE.md).


## Sales promotion rules, saved segments and confirmed audiences (#252)

The additive plan in `python3 tools/promotion_252_schema_plan.py` is
generated from current canonical schema declarations. It adds
`customer_segments` and actor/revision-bound `promotion_admin_drafts`,
campaign/schedule/scope fields and an active-rule index on the existing
`discounts` table, audience snapshot, delivery purpose and retained summary
fields on `send_list`, recipient evidence in `broadcast_recipients`,
`broadcast_history_cleanup` and customer marketing preference fields.
The same plan adds durable advertising draft configuration, tracking windows
and occurrence identity on `send_list`; `broadcast_automations` and
`broadcast_automation_members` own rule and episode checkpoints;
`broadcast_ad_entries` and `broadcast_ad_attributions` retain verified
ACK/entry and original checkout associations independently of removable
message/recipient history. The automation FK is added after both referenced
tables exist. The plan never
connects to a database. Existing v0.12.7 coupon rules, usage journals and
broadcast payloads remain intact. Existing rules default to coupon mode
with their original commercial routes and no campaign stacking; the
existing redemption and allowance-adjustment journals remain authoritative.
Existing jobs have no invented audience
snapshot: retain their original cursor and admission semantics, without
replaying a recipient. New confirmations pin the actual definition and
recipient set. The fresh-schema test rehearses the additive change on
the exact v0.12.7 schema and compares preserved source data and the new
schema. The final candidate's complete migration plan must be reviewed
against the actual installed baseline and executed only with separate
Owner authorization; this development does not migrate live databases.
