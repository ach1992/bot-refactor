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

Development checkpoint: the shared request coordinator, existing Cron lane,
Bot Settings entrypoint and source-owned retention handlers below are
implemented in the unreleased development branch. No authorization to
migrate, activate or compact any installed instance is implied.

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
checkout context, unique current owner, closure cutoff and absence of
contradictory payment-message evidence. Only original text selector,
replacement and cancellation references owned by that customer are
compatible with this compact path. It removes description/provider/add-on
payloads and replaces the unissued draft context with the compact
`{"version":1,"retention":"closed_draft"}` marker. This is a closed-draft
tombstone, not a substitute for an original sealed invoice. Existing message
references are retained, including stale callback identities. The coordinator
must acquire the existing payment session lease before its transaction and
commit the locked owner/pay/evidence checks, mutation and progress together.
Issued invoices, settled payments, unresolved evidence, and unknown draft
families do not enter this path. No expiration, settlement or recovery
deadline changes.

Terminal report delivery: `src/Finance/FollowupRetention.php` compacts only
old acknowledged Wallet-movement and paid-credit report projections, and
acknowledged or provably superseded logical service-report revisions from
finalized operations.
The original financial and service source validates the sealed packet and
the complete attempt journal before compaction. A pending/rejected/unknown
intent, any historical UNKNOWN attempt, incomplete identity, changed
recipient authorization, unresolved service, or contradictory evidence
does not qualify. Paid-credit projections require the original paid invoice,
settlement/ledger proof, recipient authorization and exact acknowledged
attempt history. The original staff/channel/actor report for an invalidated
request stays intact: its historical disposition can distinguish an originally
superseded service from other invalidations that share the same current funding
result. Original admitted receipts, rejection reports, operational-event, agency
and original credential-bearing delivery packets remain intact. Original row IDs,
routing, stage, timestamps, source fingerprint, payload SHA256 and every
attempt/ACK row remain unchanged. Replace only `sealed_payload` with a
71-byte `achfr1:` proof authenticated by the existing evidence key, bound to
the original identity, terminal projection and digest of every ordered
attempt. This is not an encrypted message or a recoverable copy of the
discarded report body. The original packet decoder cannot read it. The
terminal and logical-revision readers explicitly verify the new proof;
later report revisions retain the original exact wire/ACK identity and
retry timing, and never send a compacted packet. Source rows and progress
commit under the original recipient/intent advisory lease and original
financial locks. Age refers to the original terminal timestamps, not the
time of compaction. No schema change is required for this representation.

Issued-payment dependency boundary: locally expired issued invoices are not
never-issued drafts. Original pay description, provider/add-on snapshots and
checkout context can participate in original command validation. Attempt invoice
URL/reference, evidence and merchant profiles, typed gift evidence, original
transaction evidence payload and exact message identities remain necessary
for original invoice validation, late settlement, recovery or receipt delivery.
Do not erase these by age. The current paid-credit retention path removes only
proven redundant report bodies; original pay, attempt, transaction, wallet and
receipt evidence remain unchanged. Original message references are replay
and callback-identity evidence, not age-based deletion targets. A paid
Wallet top-up notice with a held bonus or with an original sealed body
different from its verified current bonus projection is preserved, including
a previously pending notice after recovery. The seven-day storage cutoff
is not an expiry or settlement deadline.

### Terminal customer delivery

A customer delivery packet is not a redundant staff report: the original
sealed binding, packet/part digests, account identity, and acknowledgement
journal are also consumed by historical service/receipt and conversion
readers. `src/Finance/DeliveryRetention.php` owns a distinct, non-executable
`achdr1:` representation for positively acknowledged paid and nonpaid customer delivery.
It preserves the original immutable source binding in an authenticated,
encrypted compact envelope, the original `payload_sha256` and
`source_digest`, and every original part/attempt row; the proof authenticates
the terminal parent metadata and the digest of that exact ordered journal.
Original QR/config URLs, text, reply markup and redundant part bodies are
discarded, not copied to an archive. The original binding can contain
sensitive account identity, so it stays encrypted. Retention must produce
an actual positive byte saving. No change to the delivery schema.

The paid source-owned candidate must be an old completed operation, with its
original quote/funding/discount evidence and, for a partial resolved BUY,
original refund and retained ordinal verified. For service edits the original
mutation result and local audit must still validate. The original encrypted
packet and every part digest are checked before replacement. Each part must
have a positive Telegram message/chat ACK, with a complete consistent
attempt sequence and no unresolved or previously UNKNOWN send. A subsequent
positive ACK does not erase evidence of a previous UNKNOWN. Historical ACK
without a proven message identity, damaged source/attempt evidence, pending,
rejected or unknown delivery, recent service/ACK, and other unproven families
retain their originals. The original delivery and service-execution session
leases precede the SQL transaction. Cleanup never invokes Native or Telegram,
changes money, entitlement, account ownership, or rewrites original digests.

Detailed historical completion and receipt readers validate the authenticated
binding and exact retained journal. The executable packet reader deliberately
cannot decode this representation. Normal/explicit dispatch recognizes
retained evidence before attempting any claim or recovery, returning only
terminal/no-replay or deferred for conflicting proof. Current account
credentials or later entitlement changes are not historical packet evidence.

Advertising and promotion conversion statistics preserve their original
checksum-based SQL projection for untouched packets. In the same repeatable
read report snapshot, one indexed query per existing report page retrieves
only compact envelopes for the page's service IDs, verifies their AEAD,
original digest, terminal parent and original operation binding, and adds
each valid retained line exactly once. Never count a marker by prefix or
by a recomputed original hash. The detailed report reader additionally
checks the original part/attempt journal; conversion retains its existing
parent-level integrity semantics, not a new definition of delivered revenue.
No secret is sent to SQL. No duplicate aggregate table or per-operation
query.

Nonpaid Trial and administrator-bulk CREATE use the same terminal envelope,
attempt/part attestation, and original dispatch lease, with a separate pinned
source identity `nonpaid-delivery-v1`. Their source authority is the original Native effect,
not a fabricated pay/service operation: compare the authenticated v3 binding
with the verified, local-recorded original Native effect (source kind/ref,
ordinal, actor, original order/server, physical operation/target, request
digest, account incarnation and original username/expiry). Validate the
original provider identity; require old verified creation and all old
positive ACKs with no prior UNKNOWN. Current order ownership, plan, live
attachment, provider credentials and entitlement are not the original
delivery evidence. No live account lookup or transport is required.
Keep unresolved provider mutations, incomplete evidence, original effect
rows, current accounts, capacity, and complete delivery journals unchanged.
The existing trial-received audience predicate and all Native once-only
source fences remain unchanged. Earlier pinned delivery plans do not
acquire the new nonpaid source.

### Cancelled plan preparation and Native ownership

`src/Services/PlanRetention.php` implements the first source of the approved
90-day service category, `cancelled-plan-preparation-v1`. Only the existing
current PasarGuard original v1 preparation in terminal `cancelled` state
qualifies: the plan workflow can retire only `prepared` rows, and commits
`dispatching` before any possible Native write. The physical session lease
and locked re-read of the exact original row precede the replacement.
Validate the original provider/row identity, old peer identities, target
groups and digest fields; contradictory original completion-report or
correction references block retention. Keep the row ID, lock/account/order,
plan/server, provider, terminal state, timestamps and requested native
target; replace obsolete never-applied peer/preparation details with the
version-2 `cancelled_preparation` summary, original intent SHA256 and keyed
attestation bound to the same row metadata. Only a positive byte saving is
eligible. Version 2 is not an executable/recoverable v1 intent even if a
damaged state claims dispatching. No Native GET/PUT, funds or entitlement
changes. Preserve prepared, dispatched, committed, corrective, recent and
unconfirmed journal bodies. The policy age is not a plan-operation deadline.

The other Native journals are not technical logs that can be deleted by age:
`service_effects` carries the unique CREATE source/physical incarnation and
active username/order fences, provider snapshot/entitlement and original
mutation history. The exact consumed keys in the provider mutation snapshot
are live replay and credential-rotation/deletion evidence; do not truncate
them or replace them with a guessed cutoff. `service_operations` holds the
original unique command/quote, wallet/debit, resolution and statistical
dimensions. `service_mutations` retains original intent/result hashes and
payloads, exact audit and Native evidence used by completion/receipt/renewal
report readers. Committed/corrective plan journals retain original recovery
and audit evidence. Operational reports can themselves contain unique
historical facts about removed or changed accounts. Further compaction
requires a source-owned dependency analysis and equivalent readers or proof
of genuinely redundant information; the implemented service handler does
not imply all these rows are disposable.

### Shared maintenance requests and policy

`storage_maintenance` is a small per-request journal, not a history archive
or a second business data source. `src/Storage/Policy.php` owns the existing
`setting` discriminator `STORAGE_RETENTION`; absence means automatic OFF,
with the approved 7/30/90/90-day ages. A current settings administrator can
explicitly configure automatic categories and the interval (daily default).
The registered handlers cover advertising, never-issued closed checkout,
the positively verified subsets of terminal report and paid/nonpaid customer
delivery, positively completed duplicate message edit payloads, and cancelled original plan preparation. Both service and
delivery categories deliberately expose only their proven registered
sources, not blanket cleanup of all service or notification data.
These are storage ages only, not any invoice/receipt/settlement deadline.

`src/Storage/Maintenance.php` uses an instance-local advisory lease, a
small transaction per slice, the original domain locks, and current
authorization. A policy category is not a table or an execution cursor.
At admission, manual preview or an explicitly enabled automatic request
pins the category, age cutoff and ordered versioned source plan
(`source_plan`), with the maximum original target ID of each table. Sources
sharing a table share one MAX(id) observation. The active `source_index`
and `ceiling_id` are validated projections of that durable plan; the current
cursor is local to that source. Both preview and execution use that exact
ordered plan. At a source boundary, reset all source-local cursors and
advance atomically, preserving the aggregate counters. Ready resets the
plan to its first source for actual cleanup. No separate job hierarchy,
archive, or scheduler. History retains the plan, not source payloads.

A new source or material expansion to another data family must have a new
registered source identity. Existing requests never acquire later source
additions from the live registry. Keep the existing source contract for
resumable requests; unsupported or inconsistent pinned plans pause with
`source_plan_invalid` and remain cancellable rather than silently skipping
or expanding work. The delivery category currently has eight disjoint
source families: terminal Wallet/service reports and paid-credit projections
share the original followup-intent table and its retention/dispatch lease;
paid and nonpaid terminal customer delivery share the original delivery-intent
table and dispatch lease (paid additionally uses the service execution lease);
the completed-message-edit source uses the original action journal.
For the terminal message-action source, only an old completed edit with
positive counts, no failures/unknown markup, an exact original frozen ACK
cohort and matching last unsigned message cursor can discard its duplicate
raw/HTML bodies. Both bodies must equal the current broadcast's authoritative
content. The original action and broadcast identity, time, counters, cursor,
replacement markup, all message IDs and broadcast report stay intact.
Active, failed, incomplete, unknown and different historical edit bodies
are not removed. The parent lock serializes admission and conflicting
history operations; completed actions cannot be dispatched again.
For an old permanently ended or archived condition automation, only episode
checkpoints are disposable. The rule-first lock excludes further admissions;
keyset pages recheck the terminal rule, original template and frozen occurrence
identity. Contradictory member times remain protected. The original rule,
template, all occurrences, frozen recipients, ACK and attribution remain intact,
including already admitted active delivery. Paused/review/active rules retain
their checkpoints. Member row counts are reported without guessing physical bytes.
The separately registered terminal-schedule-members-v1 source handles
condition membership retained through a reviewed mode change to schedule,
then ended/archived or finished as a once-only schedule. A resumable
schedule can later return to condition, so active/paused/review membership
is still necessary. Use the same terminal-rule lock and paging; the
original six-source plan cannot acquire this source retroactively.
Terminal automation writers store UTC DATETIME, so compare the pinned
epoch cutoff as UTC and derive the terminal epoch without session-timezone
conversion. Do not change the session timezone globally or reinterpret
other domains' source-owned clocks.
The discarded-broadcast-draft-v1 source covers explicitly discarded,
never-admitted original drafts and discarded automation edit stages.
The original discard transaction records discarded_at in UTC; the additive
migration leaves historical rows without a known closure timestamp NULL.
Neither creation age nor a cancelled state proves discard age. Under the
original parent lock, recheck the terminal marker, revision, closure time,
absence of dispatch/ACK/attribution/cleanup/action/template references,
and zero delivery progress; contradictory records remain protected.
Only obsolete text/HTML, source media IDs, audience payload, button/copy
definition and automation draft configuration/windows are cleared. The
same ID, creation identity/hash, revision, original type/title/group/purpose,
state and times remain; stale callbacks and duplicate creation cannot revive
the discarded draft. Count actual removed variable-length bytes and eligible
rows, not estimated physical allocation. Active/open drafts, admitted
cancelled jobs and undated legacy records keep their original content.
The existing 90-day configurable Delivery policy applies; no draft expiry
or automation admission rule changes. Both sources are additive pinned
families; no new UI, policy, scheduler, archive or automatic default.
The service category uses its original plan-journal table and physical lease.
Each uses the same request, cursor/checkpoint and accounting machinery.
New automatic requests still require the existing explicit category opt-in;
no unapproved new category, Deep cleanup or physical DDL follows from it.

The worker walks the same source eligibility using keyset pages and records
estimated eligible/excluded counts, blocked targets, and exact removable
draft/report payload bytes where measurable. The estimate does not reserve
a live row or promise physical bytes. Confirmation binds the actor, request
token and current control revision; the worker rechecks actual eligibility
within the same fixed cutoff and per-source horizons. Newer IDs are excluded
even if backdated. Changes in current eligibility can affect the final counts,
and the UI must distinguish the estimate from the committed result.
No destructive work in preview or confirmation.

Paused work preserves its cursor. Cancel stops the remaining work,
without undoing earlier committed mutations. Revocation stops new chunks.
A settings administrator can pause/cancel another actor's work but cannot
confirm/resume as that actor. Existing operations capability (and payment
capability for the closed-checkout handler) owns manual maintenance;
policy edits require existing bot_settings and operations capabilities.
History contains counts and request identities, not invoice or customer
payloads. The Bot Settings landing projection exposes only Storage and Back
to Operators; Owners and Managers retain their existing settings controls.
Other settings actions keep their original capability. Storage routes use
the existing verified private callback and generation-bound editor admission,
with policy revision comparison and actor/authority revalidation inside the
same transaction as a typed change. Manual preview and control use the
existing coordinator, not transport inside a transaction. Inventory is
paginated metadata, previews are estimates, and progress shows the exact
source phase and committed counters, not an invented percentage. History,
last automatic run and explicit per-category automatic opt-in use the same
journal. The former global broadcast cleanup destination remains reachable
from Storage (including valid old callbacks); per-broadcast scoped actions
remain in place. Physical reclaim explains the distinct authorized maintenance
workflow and does not execute DDL.

Advertising pages use original dispatch and entry IDs; draft history uses
the existing (state, updated_at) index and its primary-key suffix, with
the original closure time and ID as cursor. Already compacted drafts are
not reprocessed. Before a payment mutation, obtain the original payment
session lease outside the transaction; re-use its existing indexed owner
lock and evidence predicates. Report delivery uses original intent-ID
keyset traversal, omits already compacted packets, and obtains the original
followup lease for both preview and cleanup. Customer delivery uses the original
intent ID and delivery lease (with the original service-execution lease for
paid). Cancelled preparation uses original plan ID and physical lease.
The shared `src/Storage/DomainLease.php` helper acquires existing domain
leases nonblocking before the transaction and releases them in reverse
order. Domain mutations and counters/cursor commit together. Lost process/connection rolls back the incomplete transaction.
Busy payments and transient database contention defer the request; other
unexpected failures pause it for explicit resume, preserving the committed
cursor and a diagnostic reason. Malformed advertising configuration or
summary is a blocked target, not permission to erase it or stop other valid
jobs. A changed automatic policy revision revokes its queued and paused
predecessors; current actor/authority and policy are checked before each
automatic chunk. No automatic scheduling from invalid or missing policy.

The existing broadcast Cron child interleaves legacy scoped Smart/Deep
with this coordinator within its existing soft maintenance time budget,
giving each lane a bounded turn. One failed lane does not suppress the
other or later Cron children. No fifth scheduler and no external effect,
backup streaming or physical DDL inside a maintenance transaction.
Inventory reports MariaDB metadata estimates (row count, data/index
allocation and per-table DATA_FREE); DATA_FREE may describe shared space
and must not be summed as reclaimed disk. Actual physical allocation
requires separate authorized measurement and maintenance.

The additive v0.13.4 transition is emitted offline by
`python3 tools/lifecycle_281_schema_plan.py`. Earlier supported upgrade
rehearsals apply the prior promotion transition and then the retention
transition, not the prior transition again on v0.13.4. The versioned
source-plan columns are part of that same new journal's canonical CREATE,
not a second migration/table. #281 has not been released or installed;
unreleased fixture layouts are not deployed compatibility targets.
Deployment requires inspection, restorable backup, and separate authorization. After actual
compaction, older code that only counts live ad entries or expects every
followup to contain its original encrypted body cannot correctly
interpret the new representations: rollback must preserve the complete
database/runtime pairing (restore verified pre-cleanup evidence or fix
forward), not simply downgrade the PHP files.

Disposable MariaDB verification: 138 fresh/migration checks (46 tables),
11 broadcast history scenarios, eight shared maintenance scenarios,
102 Cron checks and five payment-lock checks. The maintenance scenarios
exercise preview-only invariants, pinned scope, both control and current
role checks, fair request rotation, original payment lease deferral,
process exit before checkpoint, rollback on checkpoint constraint failure,
parallel workers, auto OFF/revision revocation and cross-database isolation, and actual Owner/Manager/Operator/Support/customer
capability distinctions. The advertising
benchmark (50,003 synthetic users, 10 terminal tracked occurrences plus one
active dispatch) removed 400,030 of 400,430 tracking rows; all exact reports,
protected table checksums, restored reports and 400 active entries were
preserved. Whole-fixture gzip dump fell from 25,043,202 to 6,426,768 bytes.
Tracking table physical allocation remained 134,217,728 bytes after logical
deletion and fell to 212,992 bytes only after a separate fixture-only rebuild.
The closed-draft benchmark (3,000 synthetic customers, 10,000 original pay
rows including 3,000 compactable drafts and 3,000 issued-reference unknowns)
retained every row, original reporting dimension, stale-selector outcome
and protected row byte-for-byte. Removed 18,444,000 payload bytes:
20,946,000 -> 2,502,000. Whole-fixture gzip dump 823,104 -> 323,311 bytes.
All 46 restored table checksums and original reports matched. The pays
file stayed at 41,943,040 bytes after logical compaction; a separate
fixture-only rebuild reduced it to 7,340,032 bytes. The indexed closure
keyset used state, updated_at and primary-key ID in its range access.
Set-based read-only preview pages reduced 6,002 turns / 13.359 s to
8 turns / 0.188 s; the repeated no-removable-data preview fell from
3,002 turns / 5.896 s to 5 turns / 0.046 s. Actual payment mutation
retains its original per-payment lease and transaction; final run took
21.630 s for 6,002 turns. Timings are local fixture observations, not
a hardware-independent speed gate. The benchmark's query-plan sample
uses a representative bounded ID range, separate from the actual full
request horizon. See #281 for evidence locators and limitations.

Terminal-report verification: 28 service-report scenarios (strict/off),
176 outbox checks, 8 shared-coordinator scenarios and 102 Cron checks.
These include actual revision selection after predecessor compaction,
changed proof and changed ACK rejection, modification of an earlier
rejected attempt, inherited rate limits, original refund/report facts,
and crash rollback at the coordinator checkpoint. A synthetic Wallet
outbox benchmark with 1,000 intents (700 old acknowledged, 100 recent
acknowledged, 100 pending, 100 unknown) reduced total sealed payload bytes
from 1,134,572 to 390,080, preserving all original intent dimensions,
protected packets, ledger and attempt checksums. Whole-fixture gzip dump
1,034,994 -> 465,773 bytes; all 46 restored table checksums matched and
700 compacted replays verified with zero transport calls. Preview took
1.787 s, cleanup 1.883 s (702 turns each), and a repeated preview 0.003 s.
Logical compaction did not change the 11,534,336-byte physical table file;
a separate disposable-only rebuild reduced it to 3,145,728 bytes.
These are fixture measurements, not production capacity estimates or
a claim of full notification retention.

Remaining: independently resolve ambiguous historical discarded drafts and other
terminal editor records where closure provenance is absent, operational
notification, finalized service-effect/mutation/operation and issued-payment technical-field reductions against their actual consumers.
The original command, financial/replay, physical incarnation, audit, ACK,
recovery and current entitlement evidence is not disposable by age.
Existing source-owned terminal customer delivery representations already
preserve original binding, digest, ACK and conversion/service/receipt readers.
Complete representative combined large-history/restore and contention
benchmarks, exact-candidate CI and independent review, and separately
authorized physical reclamation/installed acceptance. No generic age-based
deletion or duplicate full-history archive.
