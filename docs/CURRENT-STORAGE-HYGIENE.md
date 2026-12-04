# Current storage and isolation contract

The runtime targets only the current schema. PasarGuard is the current physical provider;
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

The [canonical schema](../database/current-schema.sql) defines the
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

## Schema transitions and installed recovery

Discount-allowance additions and collation normalization delivered through
v0.12.7 must not be replayed. Installed and recovery evidence belongs to
[#183](https://github.com/ach1992/bot-refactor/issues/183). The historical
[operator procedure](https://github.com/ach1992/bot-refactor/blob/a29efb2fecf6d5f46ad9b3d79996cab94e0478e1/docs/post-v9/CURRENT-STORAGE-HYGIENE.md)
and exact [discount DDL generator](https://github.com/ach1992/bot-refactor/blob/a29efb2fecf6d5f46ad9b3d79996cab94e0478e1/tools/discount_251_schema_plan.py)
and [collation DDL generator](https://github.com/ach1992/bot-refactor/blob/a29efb2fecf6d5f46ad9b3d79996cab94e0478e1/tools/storage_collation_plan.py)
remain available in the immutable v0.12.7 source. They are historical
evidence, not current upgrade commands. Do not replay completed DDL or
reactivate an incompatible earlier writer. Unknown historical allowance,
receipt and operation evidence must not be reset or inferred.

The database and table defaults are `utf8mb4 / utf8mb4_unicode_ci`.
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

## Domain retention representations (#281)

Development checkpoint; the retention coordinator and operator controls are
not yet connected. No authorization to activate cleanup or migrate any
installed instance is implied.

Advertising: original tracked ACK and unique-touch totals remain exact as
live entry counts plus the two compacted counters on the original
`send_list` row. `src/Broadcast/Retention.php` is the domain writer.
Only a positively finalized, frozen, measurable dispatch with consistent
original ACK evidence and a valid original outcome summary can be compacted.
Both pinned entry/touch windows must precede the caller's retention cutoff.
Original attribution relations and their referenced entries remain intact,
including for later funding/refund. Unknown or contradictory evidence is
not permission to delete. The job lock, bounded keyset entry locks, FK,
and atomic summary/counter/delete transaction preserve the facts. The
coordinator must commit progress in the same transaction. Existing manual
Smart/Deep cleanup reads the combined count for completeness, but reports
actually remaining tracking rows for physical cleanup preview.

Never-issued checkout: retain the original `pays` row (ID, hash, scope,
request and closure times, amount, customer, plan, server and other statistical
dimensions). A deleted successor can revive an older checkout and remove
abandonment facts. `src/Finance/DraftRetention.php` uses the existing positive
expired/no-evidence predicate plus a redemption exclusion, valid known
checkout context and closure cutoff. It removes description/provider/add-on
payloads and replaces the unissued draft context with the compact
`{"version":1,"retention":"closed_draft"}` marker. This is a closed-draft
tombstone, not a substitute for an original sealed invoice. Existing message
references are retained, including stale callback identities. The coordinator
must acquire the existing payment session lease before its transaction and
commit the locked owner/pay/evidence checks, mutation and progress together.
Issued invoices, settled payments, unresolved evidence, and unknown draft
families do not enter this path. No expiration, settlement or recovery
deadline changes.

The additive v0.13.4 transition is emitted offline by
`python3 tools/lifecycle_281_schema_plan.py`. Earlier supported upgrade
rehearsals apply the prior promotion transition and then the retention
transition, not the prior transition again on v0.13.4. Deployment requires
inspection, restorable backup, and separate authorization. After actual
compaction, older code that only counts live ad entries cannot correctly
interpret the new representation: rollback must preserve the complete
database/runtime pairing (restore verified pre-cleanup evidence or fix
forward), not simply downgrade the PHP files.

Disposable MariaDB verification: 137 fresh/migration checks, 11 broadcast
history scenarios, 47 current promotion/commerce scenarios. The advertising
benchmark (50,003 synthetic users, 10 terminal tracked occurrences plus one
active dispatch) removed 400,030 of 400,430 tracking rows; all exact reports,
protected table checksums, restored reports and 400 active entries were
preserved. Whole-fixture gzip dump fell from 25,043,202 to 6,426,768 bytes.
Tracking table physical allocation remained 134,217,728 bytes after logical
deletion and fell to 212,992 bytes only after a separate fixture-only rebuild.
These are synthetic measurements, not production projections; see #281 for
evidence locators and limitations.

Remaining: prove issued-payment, service, Native, delivery and notification
dependencies field by field. Original command fingerprints, replay, ACK,
recovery and current entitlement must not be invalidated by age. Finish
shared bounded/resumable coordinator, inventory/preview, approved settings
UI, authorization, cancellation, scheduling (off by default), backup/restore,
and separately authorized physical reclamation. No generic age-based
deletion or duplicate full-history archive.
