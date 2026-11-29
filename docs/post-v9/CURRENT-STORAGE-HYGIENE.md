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
