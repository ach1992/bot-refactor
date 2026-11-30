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

The 37 current tables belong to the following state owners. Preserve
their current columns, primary/unique identities, indexes, constraints,
generated columns, JSON state and current reader/writer contracts.

| Owner | Tables |
| --- | --- |
| Account, configuration and catalogue | users, setting, server_info, server_config, server_categories, server_plans, add_link, needed_sofwares |
| Subscriptions and entitlements | orders_list, increase_order, increase_day, increase_plan, gift_list, discounts |
| Discount allowance and operation history | discount_redemptions, discount_allowance_adjustments |
| Original money and attribution | pays, payment_attempts, payment_transactions, wallet_entries, wallet_adjustments, referral_awards |
| Payment delivery, receipts and projections | payment_delivery_intents, payment_delivery_attempts, payment_delivery_parts, payment_followup_intents, payment_followup_attempts, payment_message_refs |
| Native lifecycle and evidence | service_operations, service_effects, service_mutations, service_plan_changes |
| Support and communication | chats, chats_info, send_list, bc_jobs, bc_messages |

Current support history, chat/message identities, historical receipt text
and original Native evidence are data, not old runtime dependencies.
Unknown settings, unclassified history or unresolved business states
are not permission to delete or reinterpret them.

## Discount allowance upgrade from v0.12.5 (#251)

This is an **operator-only preparation contract**, not an installation
hook. For a separately authorized upgrade of an existing instance:

1. Verify the exact installed source/package, selected database, source
   schema and business state with the existing release-bound read-only
   preflight at the installed revision. Inspect duplicate discount code
   identities with the existing database collation, invalid numeric
   terms/audience/target, malformed or non-list historical usage, and
   boolean-only old discount drafts. Report counts and rule IDs, not raw
   payment secrets or customer usage lists. Duplicate rules need an
   explicit operator resolution; the new lookup denies ambiguous active
   names instead of guessing. A damaged historical usage value is not an
   empty allowance. Do not repair/reset historical data by inference.
2. Prepare a protected backup of the exact selected instance, test restore
   in an isolated database and record original table counts, rule IDs,
   remaining/usage values and financial/operation integrity evidence.
   Reconcile existing in-flight checkout/funding work and quiesce writers
   during the approved schema/runtime transition. Never run the new DDL
   while an incompatible old writer can append legacy uses.
3. Generate the three reviewed additive statements with
   `python3 tools/discount_251_schema_plan.py` from the exact approved
   candidate. The generator only prints canonical DDL; it does not
   connect to a database. Confirm all three additions are absent before
   starting (archive timestamp, admin state token, code index and the two journal tables).
   Apply the reviewed statements in order in the selected database;
   MariaDB DDL auto-commits. If interrupted, inspect actual metadata and
   complete only the missing additions against the exact plan; do not
   blindly re-run DDL or drop an existing journal. Run the new release
   preflight and discount storage gate before enabling new discount work.
4. Existing rule IDs, counters, used_by and original sealed operations,
   invoices/receipts are unchanged. New journals start empty. Historical
   boolean-only unadmitted quotes are refused at admission, including
   zero-price quotes; create a fresh quote instead. Do not rewrite old
   hashes, delete payment evidence or claim back ambiguous legacy uses.
   Previously issued operations without new coupon facts keep their
   original receipt/funding path. No artificial linkage or backfill.
5. Verify unchanged source rows and metadata against the backup/transfer
   evidence, then perform separately authorized staged smoke tests:
   quote/replacement, one hold, funding or terminal release, historical
   receipt replay, admin adjustment and report. If activation fails
   before any new discounted transaction, keep the old runtime inactive
   until the additive schema is complete or a verified recovery is chosen.
   Once a new hold/consumption exists, old coupon writers are incompatible;
   do not downgrade the runtime against this journal. Prefer roll-forward;
   restoring an earlier snapshot requires explicit recovery authority and
   reconciliation of any later money/service events.

The disposable fresh-schema suite rehearses the exact generated DDL on the
previous Stable schema, verifies table definitions and preservation of
historical records, and rejects missing journal identity/constraints.
No live migration is authorized by passing this suite.

## Collation normalization (#254)

The dedicated database and every table use `utf8mb4 / utf8mb4_unicode_ci`
defaults. Explicit `utf8mb4_bin` and `ascii_bin` columns retain their exact
identity semantics. `add_link.token` is explicitly binary: both existing
credential lookups already compare its bytes with `BINARY`. The
`add_link.remark` comparison remains case-insensitive, now with Unicode
rather than legacy general weights. No unique character index or character
foreign key is changed on the three affected tables.

For an independently approved existing v0.12.5/v0.12.6 installation, verify
the installed manifest/schema and actual database default and per-column
collations. A different database default is not a failed discount upgrade:
restore rehearsal must reproduce the **actual** source default first.
For v0.12.5, complete the verified #251 additive transition before applying
this separate collation plan. For v0.12.6, do not reapply #251 or clear journals.
Quiesce the selected instance's writers, retain and actually restore its
protected backup in a separate socket-only database. Use the exact
reviewed release's private setup checkout:

    python3 tools/storage_collation_plan.py --database ACTUAL_DB_NAME

This generator only prints DDL. Review the four statements against actual
metadata. It changes the database default and only the three legacy table
defaults; explicit MODIFY clauses are restricted to the five inherited
text/enum columns. It does not CONVERT all table columns or reset any
financial/operation/identity data. `bc_messages` has no text columns; only
its default changes. Test the exact statements against the restored data,
compare original values byte-for-byte (including NULL), original IDs,
column types/defaults, indexes and constraints, and all sealed financial
and Native evidence. Check the effect of Unicode weights on legitimate
credential remarks and broadcast actions before activation. MariaDB DDL
auto-commits; inspect actual metadata on interruption, complete only
missing intended changes. No automatic migration, drop or historical
replay. Do not overwrite live schema with the fresh-install dump. Verify
the final canonical collation metadata and readiness, preserve the
original Cron/webhook/config and restore service. Recovery material is
retained until separately authorized cleanup.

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
