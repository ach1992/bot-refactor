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
[#183](https://github.com/ach1992/freedom-shop/issues/183). The historical
[operator procedure](https://github.com/ach1992/freedom-shop/blob/a29efb2fecf6d5f46ad9b3d79996cab94e0478e1/docs/post-v9/CURRENT-STORAGE-HYGIENE.md)
and exact [discount DDL generator](https://github.com/ach1992/freedom-shop/blob/a29efb2fecf6d5f46ad9b3d79996cab94e0478e1/tools/discount_251_schema_plan.py)
and [collation DDL generator](https://github.com/ach1992/freedom-shop/blob/a29efb2fecf6d5f46ad9b3d79996cab94e0478e1/tools/storage_collation_plan.py)
remain available in the immutable v0.12.7 source. They are historical
evidence, not current upgrade commands. Do not replay completed DDL or
reactivate an incompatible earlier writer. Unknown historical allowance,
receipt and operation evidence must not be reset or inferred.

The database and table defaults are `utf8mb4 / utf8mb4_unicode_ci`.
Explicit `utf8mb4_bin` and `ascii_bin` identity columns retain their
semantics; `add_link.token` is binary and `add_link.remark` remains
case-insensitive. The [earlier upgrade paths](SALES-PROMOTIONS.md#upgrade-and-validation)
identify the historical intermediate schema transitions. The coordinated
v0.16.1 cutover described below is historical; for routine updates follow the
selected published release's adjacent transition through the [Updater](UPDATER.md).
Do not replay historical conversion plans on current installations.

## Message representation and v0.16.1 transition (#281)

Ordinary delivery and followup bodies use authenticated plaintext (`achpa1:`),
not application-level encryption. The existing private evidence key remains
required for integrity. This does not change current receipt authorization,
credential-rotation guards, original-recipient identity or delivery retry rules.
Actual merchant/API credentials and redeemable typed receipt evidence retain
confidentiality; their payment-source lifecycle is distinct from message storage.

Each original send retains its independent intent and attempt/ACK journal.
Exact identical bodies within one source, stage and fingerprint can use one
immutable root plus an authenticated direct `body_source_intent_id` reference
when that is smaller than a full body. Different content and edit targets are
not conflated. Root lifetime is governed by actual references, not the root's
own acknowledgement state. Referenced content is never erased while a live
or historical dependent still needs it. A customer delivery stores its original
binding and exact wire parts once, without the redundant rendering packet.
Historical packet conversion classifies the original text fields (with or
without the historical keyboard field) and the original six QR fields before
discarding the redundant packet. Owner identity and exact wire parts remain;
the legacy bot URL is renderer context, not a journaled wire effect.
An unclassified authenticated packet field blocks offline conversion rather
than being silently lost. This does not change ordinary runtime admission.

For an existing v0.16.1 database, review the constraint-only plan emitted by
`python3 tools/message_281_schema_plan.py`. The CLI
`php tools/message_storage_migrate.php preview` is a read-only conversion
preflight; `apply <plan_sha256>` requires the separately authorized exact
instance, original key, verified restorable private backup, reviewed constraint
transition, and quiesced webhook/Cron/other writers. Supply the actual local
connection and original key through the documented `ACHBOT_MIGRATION_DB_NAME`,
`ACHBOT_MIGRATION_DB_USER`, `ACHBOT_MIGRATION_DB_PASSWORD`, optional
`ACHBOT_MIGRATION_DB_SOCKET` and `ACHBOT_MIGRATION_WEBHOOK_SECRET` environment
inputs, using the existing private secret-loading mechanism, not command-line
secrets. Preview and apply use the same verified source representation and
compare the complete conversion digest. On failure roll back DML; do not
interpret a changed plan, unreadable historical record or missing key as
permission to delete data. The separate DDL is not transactional with DML.

Converted ordinary originals use `achpm1:` to authenticate the new body
with the unchanged historical `payload_sha256`. Old terminal attestations
and original identities stay valid; an older runtime is not a valid rollback
against the converted database. Preserve the verified pre-transition
runtime/database pairing for recovery. No second encrypted copy of migrated
ordinary content is stored. The old reader is still needed for actual
confidential records and verified historical restore; it is not a parallel
ordinary-message writer. After apply verify the same business facts, message
identities, attempt history and reports, and a no-change repeat preview.
No Telegram, provider or monetary operation is part of conversion.

## Canonical payment storage (#281)

`pays.hash_id` and `pays.price` own the original invoice identity and
Toman amount. `payment_attempts` is the optional one-to-one external
receipt/verification lifecycle; its exact provider quote and original
admission fingerprint remain separate facts. The former attempt
`order_hash` and `local_amount_toman` columns and redundant unique hash
index are retired. The original fingerprint's byte layout is unchanged:
both former values are read from their authoritative invoice. The existing
unique invoice hash, attempt-to-invoice FK and unique pay-row reference
provide the relational identity. Do not change an admitted invoice's
amount/hash; the original pin still detects a changed invoice. Direct
Wallet-funded drafts need not manufacture a provider attempt.

Mutually exclusive hosted merchant and bank/gift API snapshots use the
same `payment_attempts.evidence_profile` column, with their original
purpose separation and exact sealed bytes. The immutable snapshot still
owns the configuration at issuance, not today's mutable PAYMENT_KEYS.
Genuine credentials and gift codes remain protected with the existing
private evidence key. No new key lifecycle, table, column, vault or
settings-revision registry is introduced.

The `payment_transactions` journal owns original external operation,
identity, dispatch and outcome. Ordinary normalized evidence uses
authenticated plaintext in a versioned body; operation and actor come
from the bound original row/invoice, and the gift code is recovered from
the authenticated attempt code with its exact keyed digest. A remote
result stores a delta only when the exact original normalized result can
be reconstructed; different field layouts/values remain intact. Historical
conversion authenticates the unchanged original proof digest. Unclassified
originals remain evidence, never assumed removable. Independent Wallet
and provider transaction identities and provider-scoped uniqueness remain.

On an existing v0.16.1 database with the previous payment columns, use
`php tools/payment_storage_migrate.php preview` with the same private
connection/key inputs and separately authorized backup/writer fence
described above. Review the projected logical byte counts and conflicts;
`apply <plan_sha256>` moves the original merchant profile bytes, converts
classified evidence and verifies lossless readback in one DML transaction.
A non-equal old attempt hash or amount, conflicting profile, unclassified
or unverifiable original, or changed preview stops conversion without
discarding data. The separate `python3 tools/payment_281_schema_plan.py`
DDL is reviewed and applied only after successful conversion. It rechecks
exact byte/value equality with the invoice, and that no old merchant
profile remains, before the single ALTER removes the three columns.
Stop on any error; never bypass the guards. The DDL itself is not part
of the DML transaction. A final no-change preview and exact matching
runtime/schema preflight are required before writer activation. Earlier
runtime/database/key backups remain paired; do not activate an older
writer against the converted schema. No live API, credit, consumption or
message is performed by either storage conversion.

Preflight authenticates retained method-specific hosted and API profiles,
original quote/pay binding and any existing nonempty invoice pin. A NULL
pin is historical; an empty pin is an unfinished admission. Neither is
upgraded into an executable receipt by conversion. Inactive, declined and
superseded originals are not subjected to current checkout eligibility.
Protected gift-code ownership and digest and transaction/profile/invoice
identity are validated with the existing readers. Unverifiable originals
stop preview/apply; investigate with the original key and restorable
runtime/database pairing rather than rewriting the financial facts.

Run the shared source-real qualification with
`python3 tools/test_payment_storage_migration.py --run-disposable`.
For a volume qualification use `--benchmark-attempts 600 --report <path>`.
It restores the actual archived predecessor schema and writer, exercises
historical API and hosted originals, migrates with the real CLI and
guarded DDL, restores both application Backup ZIPs, then exercises
original settlement, duplicate callbacks, provider replay and interrupted
dispatch. The volume uses synthetic identities/values only. Its parent
invoice/attempt and transaction/attempt ratios approximate the aggregate
counts recorded in [#281's audit](https://github.com/ach1992/freedom-shop/issues/281#issuecomment-7609874946);
method/state mix is modeled, not a measured installed distribution.
It measures changed-field logical bytes, SQL and application ZIP bytes,
InnoDB metadata and separately sampled actual allocated filesystem
blocks on restored identical populations, affected query plans, and
nearest-rank latency percentiles for matched original/current reads,
mixed bank/gift issue/reservation and proven settlement. The read
samples are in-process; write/settlement samples include fixture process
and SQL client startup. Migration preview, apply and DDL are separately
sampled for subprocess CPU/RSS, MariaDB RSS and counters, and data/nondata
file allocation. The 25ms samples cannot establish unobserved short
peaks or unlinked file allocation. Results identify the exact tested
commit and tree; retain the representative run in PR qualification.
No extrapolated production reclaim or throughput is asserted.

## Current persisted data and integrity

Historical receipt mirrors in `pays.admins_messages` may use the versioned
`achrm1:` compact ordered numeric pair list. This format preserves per-payment
message identity, including duplicates and historical cross-payment collisions;
it does not assert global message ownership or authorize an ACK. Unrecognized,
opaque and ambiguous legacy documents remain unchanged. Current staff message
references continue to be recorded by the ACK journal, not a second mirror
writer. The offline operator CLI
`tools/order_receipt_281_migrate.php` uses explicit local database environment
variables, read-only `preview` and `apply <preview-sha256>`. It changes only
proven equivalent receipt mirrors in one transaction with exact readback.
Use it only in the separately authorized #281 migration, with writer fencing,
backup/restore and reader compatibility verification.

The current schema no longer has the obsolete constant writer slots
`users.refcode` and `orders_list.transid`. Referral ownership remains
`users.refered_by` and immutable wallet/referral history; original receipt
identity remains in the financial tables. For a previously installed schema,
`tools/legacy_281_schema_plan.py` checks both old columns before either
DDL statement; nondefault historical values stop the migration without
discarding them. Do not execute it against an unverified or active writer.
DDL autocommits; use the approved fenced restore/reconciliation procedure
on partial application. The original source/schema and backup remain the
recovery pairing. Historical migrations are tested against their original
target schemas rather than a moving latest-schema comparison.

For receipt/retirement qualification run
`python3 tools/test_order_receipt_storage.py --run-disposable --report <owned-report.json>`.
Use `--benchmark-mirrors 10000` for the larger synthetic workload (the default
CI workload uses 1000 ordinary mirrors). The pay/user/order counts and one/two
mirror mix approximate the audited aggregate ratios; they do not model exact
installed identity entropy, ACK distribution or concurrent throughput.
The fixture uses the exact preceding runtime and schema, original journal
writers with synthetic outcomes, matched target and locked-authorization
reads, actual application ZIP restores and separate restored filesystem/InnoDB
measurements. It compares all surviving values and untouched table checksums,
tests both DDL guards and original backup recovery after partial DDL, and
compares both historical transitions against the fresh canonical schema.
Migration resource sampling shares the existing 25ms fixture measurement;
report observed costs, not unobserved peak guarantees or production reclaim.

### Coordinated v0.16.1 cutover (#281)

The three representation transitions above form one installed cutover, not
three independently deployable runtime upgrades. With separately authorized
instance access and all writers quiesced, reconcile the actual installed
source/schema/key, verify a restorable private backup with its original
runtime, and review all three read-only previews on the original data before
any DDL. Evaluate both obsolete-column predicates from the legacy plan early.
On an untouched v0.16.1 source, the compact receipt marker must not be present:
the historical reader did not interpret it as a mirror list. Check the count
with `SELECT COUNT(*) FROM pays WHERE BINARY LEFT(admins_messages,7)=BINARY 'achrm1:'`.
If nonzero, reconcile exact conversion provenance against the prior verified
backup and completed migration evidence; do not silently reinterpret old
opaque documents as current references. Preview reports do not establish that
provenance themselves.

Use the reviewed message constraint transition, then its exact digest-bound
message apply; apply the reviewed payment conversion and its guarded DDL;
apply the receipt conversion and then the guarded obsolete-slot DDL. The
three previews must bind the actual fenced instance. Stop on changed plans or
any error; neither rerunning partially committed DDL nor enabling a mismatched
runtime is recovery. Verify no-change previews, exact canonical definitions,
surviving identities, original evidence and allocation counters before
activating the new writer. The [read-only readiness diagnostic](PAYMENT-READINESS-PREFLIGHT.md)
reports observed surplus schema objects; its readiness result is not a
substitute for the exact post-cutover definition and data comparison.
Reconcile and rehearse the original and converted backup/runtime/key pairings.
The actual installation and release are separate owner-authorized gates
under #183.

The existing `tools/test_message_storage_migration.py` qualification exercises
this combined sequence with the actual archived v0.16.1 checkout, its original
business writers and journal, legacy mirror documents, all three CLI
conversions, guarded DDL, application Backup ZIP restores, and matched old/new
recovery. The individual migration suites cover additional negative cases and
volume workloads. These are disposable synthetic tests, not proof of a live
installation.

Historical `orders_list.link` is original evidence, not a cache of the
currently verified Native link. It remains stored exactly; normal list/count
queries use only their required projections and reports use the existing
verified Native presentation. Expired `spam_info.banned` is compacted only
for the known three-field positive-integer writer shape on its ordinary
update. The existing active-ban comparison, counter, window, threshold and
ban duration remain unchanged; unknown extra fields and historical types
are not specially compacted. No background sweep or retention restriction
is introduced.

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
  [#26](https://github.com/ach1992/freedom-shop/issues/26) and
  [#157](https://github.com/ach1992/freedom-shop/issues/157).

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
schema. Review the complete migration plan against the actual installed baseline
and execute it only with separate Owner authorization.

## Domain retention representations (#281)

The shared request coordinator, existing Cron lane, Bot Settings entrypoint
and source-owned retention handlers below are available from v0.13.5.
See the [active retention acceptance record](https://github.com/ach1992/freedom-shop/issues/281)
for verified installed state and remaining acceptance. Release publication
does not authorize migration, activation or compaction of an installed instance.

Advertising: original tracked ACK and unique-touch totals remain exact as
live entry counts plus the two compacted counters on the original
`send_list` row. `src/Broadcast/Retention.php` is the domain writer.
Only a positively finalized, frozen, measurable dispatch with consistent
original ACK evidence and a valid original outcome summary can be compacted.
Match each available original recipient by both user-row and Telegram user ID
and its positive original message ACK, not an aggregate count alone. Before
the first page, reject contradictory cohort identities, including duplicate
Telegram users; subsequent pages validate their live identities and reconcile
live plus compacted ACK counts against the retained original summary. Previous
Smart/Deep deletions are accounted for by their committed removal counters
and the surviving original recipient/message evidence. The absence of a
legitimately removed identity does not invalidate that historical summary.
Each live tracking identity missing its recipient or message must fit the
corresponding finite committed removal allowance, including on resume; a
positive removal count cannot justify arbitrarily many missing identities.
Surviving contradictions are never overridden by removal counts. Smart/Deep
also verifies this boundary before removing original ACK evidence.
Both pinned entry/touch windows must precede the caller's retention cutoff.
Original attribution relations and their referenced entries remain intact,
including for later funding/refund. Unknown or contradictory evidence is
not permission to delete. The job lock, bounded keyset entry locks, FK,
and atomic summary/counter/delete transaction preserve the facts. The
coordinator must commit progress in the same transaction. Existing manual
Smart/Deep cleanup reads the combined count for completeness, but reports
actually remaining tracking rows for physical cleanup preview.

### Retained-pin scoped broadcast cleanup

Smart keeps the existing recipient-only cleanup. Deep deletes eligible
message identities only when locally unpinned and without unresolved
Pin execution evidence, in addition to the existing recipient/evidence
predicate. Preview and confirmation carry the versioned eligibility
contract and show recorded pinned and unresolved-pin counts separately.
After any Deep message deletion, full message management remains
unavailable; exact Unpin remains usable for surviving positively
recorded pinned, nondeleted message IDs. Queued cleanup still serializes
competing actions. Confirmed Unpin/delete clears the current pin marker;
a later Deep preview treats those rows like ordinary unpinned identities.
No permanent ever-pinned archive and no Telegram request from cleanup.

The existing Pin cursor claim and per-message uncertainty marker commit
together before dispatch. A confirmed Pin ACK records pinned; a definite
no-effect failure clears only that claim's newly introduced uncertainty,
never prior unresolved evidence. A lost dispatch, malformed ACK or failed
local result transaction retains uncertainty. The existing exact Unpin
and delete ACK clear the marker. Late confirmed state changes after
cancellation that make identities newly eligible stop a queued Deep
request for fresh preview instead of silently widening its approved scope.
The parent send-list lock serializes that transition with cleanup. Original
message/action counts, delivery summary and attribution are not rewritten;
management projections distinguish retained identity counts from original
send totals.

`tools/broadcast_pin_281_schema_plan.py` emits the separately authorized
transition. Historical Pin cohorts with evidence of possible attempts
retain surviving locally unpinned/nondeleted positive identities as
uncertain; aggregate historical counters cannot establish individual
outcomes. No claim of external/manual Telegram pin state. Legacy queued
Deep approvals move to reconfirm with their committed partial counters
unchanged; legacy Smart resumes its unchanged predicate. New requests
pin eligibility version 2. Completed old cleanup is not replayed or
reconstructed. Manual requests retain their independent confirmation
and worker lane. Automatic history is separately opt-in through the
shared maintenance policy described below; physical reclamation is separate.


Never-issued checkout: retain the original `pays` row (ID, hash, scope,
request and closure times, amount, customer, plan, server and other statistical
dimensions). A deleted successor can revive an older checkout and remove
abandonment facts. `src/Finance/DraftRetention.php` uses the existing positive
expired/no-evidence predicate plus a redemption exclusion, valid known
checkout context validated against the original source-owned shape and pinned evidence,
unique current owner, closure cutoff and absence of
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
deadline changes. Version-only or partially populated JSON is not sufficient
evidence: standard/custom/agency BUY, renewal, scoped day/volume and
top-up contexts have different original fields. The classifier verifies
their original quote/promotion arithmetic and provider-owned pin/identity,
scoped offer facts and optional top-up bonus. Combined promotions must satisfy
the original pinned stacking permission and the source-owned cross-addon
entitlement requirement: finite Native expiry and quota, coherent observation
within the original draft lifetime and safe combined units at the original
observation/creation boundary. It does not re-price from
today's catalogue, role, offer, Native state or settings. Unknown original
formats and contradictory/missing source evidence remain byte-for-byte
intact and are separately counted as blocked within the candidate horizon.
The exact closed-draft marker with no remaining source payload is skipped;
a marker alongside remaining source payload is not a proven compaction.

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
result. Original admitted receipts, rejection reports and original credential-bearing
delivery packets remain intact under this source. Operational and agency event
packets are not erased by this projection rule. Original row IDs,
routing, stage, timestamps, source fingerprint, payload SHA256 and every
attempt/ACK row remain unchanged. A dependent projection can release its body reference when its own original evidence qualifies. Replace `sealed_payload` with a
71-byte `achfr1:` proof authenticated by the existing evidence key, bound to
the original identity, terminal projection and digest of every ordered
attempt. This is not an encrypted message or a recoverable copy of the
discarded report body. The original packet decoder cannot read it. The
terminal and logical-revision readers explicitly verify the new proof;
later report revisions retain the original exact wire/ACK identity and
retry timing, and never send a compacted packet. Source rows and progress
commit under the original recipient/intent advisory lease and original
financial locks. Age refers to the original terminal timestamps, not the
time of compaction. The common historical journal validator checks original
claim state and actor class, each token, exact initial and retry wire,
chronological attempt order, definite rejection/ACK shape, and parent
dispatch/ACK/update bounds. A recorded explicit Telegram Retry-After must
have elapsed before a later automatic retry, including the inherited wait
of a logical revision. Missing historical server hints are not reconstructed
from today's clock or assumed to be explicit waits. Service revisions derive the initial wire
from earlier original revisions with the same source-owned wire reduction
as dispatch; do not infer a predecessor ACK from a later edit's own ACK.
An earlier UNKNOWN attempt prevents compacting that original packet; a
separate later revision may still use its predecessor's subsequently proven
ACK when the complete original predecessor journal remains intact. This
is retention evidence classification, not a new authorization/retry
restriction. The terminal proof itself needs no new table or column.

Operational delivery has its own pinned `operational-duplicate-v1` source.
An acknowledged original event may be the sole surviving historical evidence
of a deleted or changed business object. Only an old, positively acknowledged
send with the same original event reference, stage, fingerprint, authenticated
event and exact decoded content (including markup and media) as an earlier
positively acknowledged original can discard its duplicate sealed body.
Record the original source in `body_source_intent_id` (self-FK); preserve
each target's original identity, digest, routing and full attempt/ACK history.
The 71-byte `achfo1:` HMAC binds both original terminal journals and the
original source ID. Never compact a referenced source or create chains.
Any unknown or unconfirmed attempt, unresolved rejection, different body or
malformed evidence remains protected; definitively rejected earlier attempts
are retained and must prove the original subsequent retry admission. A uniquely retained body is not a disposable projection.
The original wire reader cannot decode the proof into a dispatch packet.
The replay reader verifies both histories, and the agency generation reader
uses authenticated historical event evidence without taking a conflicting
recipient lock. The original operational staging/dispatch rules, role checks,
business event admission, and attempt retry rules do not change.

The separately pinned `service-report-extras-v1` source covers original
`service_completed_pN` / `service_resolution_pN` continuation pages,
`auto_renewal_report`, `auto_renewal_low_wallet` and non-revision
`service_resolution` customer reports. Continuation pages are not
logical summary revisions: validate the exact original financial/service
source and terminal attempt history; only an exact duplicate of an earlier
authenticated acknowledged page for the same operation/stage/fingerprint
may become an `achfs1:` proof using the existing direct self-FK.
The canonical earlier body survives. Automatic renewal and customer
resolution notices can use `achfr1:` only when the source-owned original
rendering and authenticated original packet match exactly; retain distinct
original text and ambiguous journals. When identical historical automatic
renewal report bodies no longer equal the current rendering, use the same
direct immutable earlier-body `achfs1:` representation as continuation
pages; retain one authenticated original, every distinct body and all
recipient/attempt identities. Never compact a referenced original into a
projection, even if the catalogue later matches its old wording. Known
deterministic original auto-renewal financial-evidence failures block that
record, not the next eligible record; unknown execution/SQL failures
continue through the normal failure boundary.
The writer and retention use the same pure rendering helpers, with the
original source validator retaining all financial, service and routing
identity. No re-rendered message is sent. The current body-source CHECK includes the original terminal proof families and authenticated direct references.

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
It preserves the original immutable source binding in an authenticated
compact envelope, the original `payload_sha256` and
`source_digest`, and every original part/attempt row; the proof authenticates
the terminal parent metadata and the digest of that exact ordered journal.
Original QR/config URLs, text, reply markup and redundant part bodies are
discarded, not copied to an archive. The original binding is retained as authenticated data. The legacy encrypted
compact envelope is readable for migration and recovery. Retention must produce
an actual positive byte saving. No change to the delivery schema.

The paid source-owned candidate must be an old completed operation, with its
original quote/funding/discount evidence and, for a partial resolved BUY,
original refund and retained ordinal verified. For service edits the original
mutation result and local audit must still validate. The original authenticated
packet and every part digest are checked before replacement. Each part must
have a positive Telegram message/chat ACK, with a complete consistent
attempt sequence and no unresolved or previously UNKNOWN send. Parent
creation, dispatch, ACK and update times must be coherent; serial attempts
across all parts cannot overlap, and the same part's automatic retry must
respect its original persisted delay at the available timestamp precision.
Definite Telegram rejection code/delay combinations must match the original
part writer, including no automatic delay on code 400. A subsequent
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
compact envelopes and migrated originals for the page's service IDs, verifies
their authentication, original digest and original operation binding (including
terminal parent for compact proofs), and adds each valid line exactly once. Never count a marker by prefix or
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
Validate the recognized original v1 fields, physical target format 2,
provider/row identity, old peer identities, target groups and digest fields;
missing/unsupported format or unknown fields cannot establish positive
eligibility. Do not recompute historical target hashes from today's provider. contradictory original completion-report or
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
The independent `history` policy defaults to `{"mode":"off","days":90}`
when absent, including in existing four-category policy documents.
Smart retains all message IDs; Deep needs an explicit mode confirmation
and uses the same retained-pin predicate as manual cleanup. Changing the
age, mode or another setting changes the existing policy revision without
altering manual requests or the other configured category values.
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
plan to its first source for actual cleanup. No new scheduler or history archive. Automatic history links its existing
per-dispatch cleanup journal to the coordinator request by
`storage_request_id`; NULL denotes the existing manually confirmed lane.
The link is an execution identity, not a duplicate history or payload.
History retains the plan, not source payloads.

Counters use the source's record unit: individual ad-entry rows, automation
member rows, or one original journal/payload record for other sources.
A whole unconfirmed advertising dispatch or automation rule counts its
remaining candidate rows, not one artificial job record. A page with
multiple contradictory members counts each blocked member. Blocked is a
subset of excluded; processed/eligible and excluded partitions are
disjoint. Read-only preview and committed cleanup use the same
classification units; changing live state can legitimately change later
dispositions. Whole-target blocking may count more rows than one write
page but does not authorize any mutation of those rows.

A new source or material expansion to another data family must have a new
registered source identity. Existing requests never acquire later source
additions from the live registry. Keep the existing source contract for
resumable requests; unsupported or inconsistent pinned plans pause with
`source_plan_invalid` and remain cancellable rather than silently skipping
or expanding work. The delivery category currently has ten disjoint
source families: terminal Wallet/service reports and paid-credit projections
share the original followup-intent table and its retention/dispatch lease;
paid and nonpaid terminal customer delivery share the original delivery-intent
table and dispatch lease (paid additionally uses the service execution lease);
the completed-message-edit source uses the original action journal.
For the terminal message-action source, only an old completed edit with
positive counts, no failures/unknown markup, an exact original frozen ACK
cohort and matching last unsigned message cursor can discard its duplicate
raw/HTML bodies. The exact byte-identical surviving body must belong to an
earlier positively completed original action of the same broadcast and ACK
cohort, not the mutable current parent content. Record its original ID in
`body_source_action_id` (self-FK), never compact a referenced original or
create reference chains. A unique historical edit is not redundant even
when it matches today's display. Later actual edit admission cannot erase
the surviving history. The original action and broadcast identity, time, counters, cursor,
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
The discarded-broadcast-draft-v1 source covers legacy explicitly discarded,
never-admitted original drafts and discarded automation edit stages. It retains
its original meaning and source identity for existing pinned maintenance plans.
The shared broadcast composer now physically deletes explicitly discarded
saved drafts; it never creates this legacy marker. The authorized Package 4
cutover removes only positively identified obsolete unadmitted drafts and
known discarded markers, subject to its conflict guard. See the [broadcast
cutover](SALES-PROMOTIONS.md#upgrade-and-validation).
For legacy rows, the old discard transaction removed content and retained a
replay marker with discarded_not_after in UTC. The prior additive migration observes the
existing revision-bearing non-admitted discard markers and records the
current UTC observation as a conservative upper bound, never a fabricated
old exact closure timestamp. Creation age alone and cancelled state alone
cannot prove discard age. A missing/contradictory marker or a future
creation remains unconfirmed; the retention handler rechecks the original
facts and all references after the configurable period from the bound. Under the
original parent lock, recheck the terminal marker, revision, closure time,
absence of dispatch/ACK/attribution/cleanup/action/template references,
and zero delivery progress; contradictory records remain protected.
Only obsolete text/HTML, source media IDs, audience payload, button/copy
definition and automation draft configuration/windows are cleared. The
same ID, creation identity/hash, revision, original type/title/group/purpose,
state and times remain; stale callbacks and duplicate creation cannot revive
the discarded draft. Count actual removed variable-length bytes and eligible
rows, not estimated physical allocation. Current open shared drafts, admitted
cancelled jobs and unconfirmed legacy records keep their original content.
The existing 90-day configurable Delivery policy applies; no draft expiry
or automation admission rule changes. Both sources are additive pinned
families; no new UI, policy, scheduler, archive or automatic default.
The service category uses its original plan-journal table and physical lease.
The separately pinned obsolete-import-preview-v1 source handles the
transient add_link credential cache. Only the actual actor's current
users.temp import preview can authorize final attach; the original
authenticated Native proof and current ownership checks remain mandatory.
Original orders and adoption/attachment evidence live in orders_list,
service_effects and original order provenance, not add_link.
Explicit preview supersession and a successful attach clear the old
actor-owned cache in the same original actor-locked transaction as the
editor/attachment write, with rollback on failure. A valid preview may
remain usable indefinitely; neither age, role change nor provider status
expires it. Historical unused cache candidates are selected with the
existing configurable service age as a minimum age of the cache entry
(not an invented closure or credential expiry); under the same actor-first
lock compare the actual current preview's original parsed token and remark
using the adoption lookup's collation and byte-exact bearer comparison.
Preserve the oldest matching credential and remove only redundant older
cache entries, including duplicates, abandoned and orphan cache entries;
protect ambiguous/damaged import-shaped temp, missing matching credential,
unconfirmed dates and owner ambiguity. A newer backdated row is outside
the pinned request horizon. No cache content or bearer is logged.
Only count measured remark/token bytes and removed rows. This does not
introduce a new import deadline, policy category, UI or schema for the cache.
Each uses the same request, cursor/checkpoint and accounting machinery.
New automatic requests require explicit category opt-in. Automatic
broadcast history requires its separately selected Smart/Deep mode;
no physical DDL follows from either mode.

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
confirm/resume as that actor. Global Storage is exclusively a Bot Settings
destination: current Owners and Managers with bot_settings and operations
authority can view inventory/history, initiate or control maintenance and
edit its policy. The closed-checkout handler also retains its payment
capability check. Operators and Support see neither Bot Settings nor Storage
and cannot enter via old callbacks or editor input. Demotion revokes remaining
coordinator work through its existing transaction-bound role check.
History contains counts and request identities, not invoice or customer
payloads. Other settings actions keep their original capability. Storage routes use
the existing verified private callback and generation-bound editor admission,
with policy revision comparison and actor/authority revalidation inside the
same transaction as a typed change. Manual preview and control use the
existing coordinator, not transport inside a transaction. Inventory is
paginated metadata, previews are estimates, and progress shows the exact
source phase and committed counters, not an invented percentage. History,
last automatic run and explicit per-category automatic opt-in use the same
journal. Global broadcast-history cleanup, date-wide admission and request history
remain inside Storage, including valid old callbacks for settings-capable
actors. Existing individual-broadcast Smart/Deep and management actions
retain operations authority, with individual-broadcast return navigation
for Operators. Admitted manual cleanup journal rows remain independently
scoped to their broadcast and revalidate operations authority before each
chunk; no historical request is replayed or reinterpreted. Physical reclaim explains the distinct authorized maintenance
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

For automatic history the pinned source is `broadcast-history-smart-v2`
or `broadcast-history-deep-v2`, with the original send-list ID horizon
and cutoff. Age requires a proven terminal timestamp and no more recent
relevant action, message or recipient evidence. Creation alone is not
terminal evidence. Current cancellation writes its observation at the
terminal transition; cancelled action results also record later activity.
The additive transition records a conservative observation time for
legacy cancellation or missing terminal evidence without rewriting the
original activity times. A newly observed legacy unknown age therefore
does not authorize immediate deletion. UTC recipient timestamps and
database-clock action/message timestamps are compared in their own
time basis. Recheck current evidence under locks before each bounded
turn. Existing manual date scope remains unchanged.

Use the original scoped plan, sealed outcome and per-dispatch deletion
owner; one transaction commits the child counts and parent checkpoint.
The manual worker never executes an automatic child. A paused, revoked,
cancelled or superseded automatic request releases only its queued child,
preserving both committed journals. Resume re-plans the remainder under
the current unchanged policy; a change of policy starts a new request.
Automatic work cannot bypass a queued manual request or active action.
Reports show removed recipient/message rows and skipped dispatch counts;
logical bytes are not measured by this source and no physical disk
saving is implied.

The existing broadcast Cron child interleaves legacy scoped Smart/Deep
with this coordinator within its existing soft maintenance time budget,
giving each lane a bounded turn. One failed lane does not suppress the
other or later Cron children. No fifth scheduler and no external effect,
backup streaming or physical DDL inside a maintenance transaction.
Inventory reports MariaDB metadata estimates (row count, data/index
allocation and per-table DATA_FREE); DATA_FREE may describe shared space
and must not be summed as reclaimed disk. Actual physical allocation
requires separate authorized measurement and maintenance.

The additive transition from the v0.13.3/v0.13.4 canonical schema to
v0.13.5 is emitted offline by
`python3 tools/lifecycle_281_schema_plan.py`. Use the
[installed-baseline upgrade guide](SALES-PROMOTIONS.md#upgrade-and-validation)
for the ordered transitions from earlier supported schemas; do not replay
a completed promotion or retention migration. The versioned source-plan
columns are part of that same new journal's canonical CREATE, not a second
migration/table. Unreleased fixture layouts are not deployed compatibility
targets. Deployment requires inspection, restorable backup, and separate
authorization. After actual compaction, older code that only counts live ad entries or expects every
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
The corrected closed-draft benchmark uses the original insert/pin/seal
writer for all 3,000 positive drafts (10,000 pay rows), with synthetic
elapsed history and protected issued-reference unknowns. Original
dimensions, stale selectors, protected rows, reports and 46 restored
checksums match. Payload 3,626,400 -> 2,502,000 bytes, saving 1,124,400.
Whole-fixture gzip 321,905 -> 310,527 bytes. The pays file remained
17,825,792 bytes after logical compaction; fixture-only rebuild reduced
it to 7,340,032 bytes. Preview 8 turns / 0.303 s. The earlier synthetic
version-only context benchmark is superseded and must not be used as
positive proof or a production estimate. Actual per-payment transaction
and lease, bounded keyset and full pinned horizon remain. See #281 for
exact evidence locators and limitations.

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
a claim of full notification retention. Reproduce only when measuring a
changed retention path: the opt-in [draft](../tools/benchmark_draft_retention.py)
and [follow-up](../tools/benchmark_followup_retention.py) benchmarks each
require `--run-disposable` and support an explicit synthetic workload size
and report path. They are not routine acceptance gates.

## Physical reclamation and recovery — operator workflow

Logical cleanup makes old payload/row space reusable inside the engine.
It does not promise a smaller tablespace file or additional OS free space.
Physical reclamation is a separate, explicitly authorized maintenance
operation, never a Bot callback, automatic retention action or Cron DDL.
Do not rebuild every table merely because a cleanup request completed.
Use the actual installed engine/version, topology and measurable space
benefit. The following is a review/runbook contract, not a standing approval
to connect to or change any installed instance.

### 1. Identify and measure the exact target

- Record the target instance, active runtime release/manifest, database
  identity, MariaDB version, canonical schema state, retention request
  results, current writes and maintenance/replication topology. Use the
  existing installed identity/recovery record (#183). Resolve any drift
  before planning a rebuild.
- On the separately authorized target, select the exact database with
  the existing operator connection mechanism. Do not read or print bot
  credentials, SQL contents or private configuration. For MariaDB 10.6+,
  run the read-only [inventory query](../tools/storage_reclaim_inventory.sql).
  Inspect the selected_schema on every returned row and exact expected
  table roster. The InnoDB information_schema views require PROCESS;
  use the authorized operator's metadata access, not an expanded bot
  runtime grant. Missing permission, missing mapping, encoded/partitioned
  names and non-InnoDB layouts require separate evidence; never infer a
  tablespace from today's global default. The query is not an execution
  planner that authorizes a table rebuild.
- Inspect actual server settings (read-only):
```sql
SELECT DATABASE(), VERSION(), @@hostname, @@port, @@datadir;
SHOW GLOBAL VARIABLES WHERE Variable_name IN (
  'innodb_file_per_table','innodb_defragment',
  'innodb_optimize_fulltext_only','innodb_online_alter_log_max_size',
  'innodb_tmpdir','tmpdir','log_bin','binlog_format','read_only',
  'wsrep_on','lock_wait_timeout'
);
```
  Check replication/cluster role and actual backup/restore capabilities
  using the deployment's supported operational tools. A variable absent
  on that version is not a value of zero. The server connection metadata
  must match the authorized host; do not use remote paths on the client.
- Interpret inventory: FILE_SIZE is the apparent file length,
  ALLOCATED_SIZE the engine-reported allocated blocks; TABLE_ROWS,
  DATA_LENGTH, INDEX_LENGTH, DATA_FREE are metadata estimates. A positive
  SPACE with a confirmed individual file maps to an actual per-table
  tablespace; SPACE=0 is the shared system tablespace. Do not add shared
  DATA_FREE across tables or treat it as recoverable disk space. Use
  actual same-host file metadata and filesystem measurements, not
  sensitive file content. Resolve relative FILENAME against the confirmed
  datadir; honor absolute/external DATA DIRECTORY and mount mappings.
  Example GNU/Linux read-only commands, with paths taken from the
  verified inventory (never guessed):
```bash
stat --printf='size=%s blocks=%b block_size=%B device=%d\n' -- "$table_file"
df -P -B1 -- "$table_file" "$temporary_directory" "$backup_directory"
```
  Inspect every configured temporary directory/device, including
  innodb_tmpdir if separate, backup destination and actual binlog/redo
  storage. Account for device sharing, concurrent growth, sparse files,
  quotas and other reservations; do not count the same free space twice.
- For each candidate table, document why payload/rows were demonstrably
  retired, exact logical savings, observed physical allocation and
  reusable space, expected operational benefit and remaining uncertainty.
  Skip a rebuild when normal page reuse is preferable; this is a
  per-target engineering decision, not a fixed minimum age/size threshold.

### 2. Rehearse, choose method, and request exact approval

Restore a coherent current runtime/schema and an authorized representative
snapshot in an isolated environment with no webhook, Cron, external
settlement or provider execution. Record the backup's trusted digest,
schema/version, restore completeness, protected logical checksums,
reference/report/replay invariants and recovery timing. Sensitive real
backups remain in their authorized private recovery environment; never
copy them into development fixtures or Git. Use synthetic source-real
history for ordinary development.

Test the exact rebuild method on the matching engine version/layout.
For a confirmed InnoDB file-per-table layout, a table rebuild can release
unused file space; a system-tablespace rebuild does not shrink ibdata1
and can enlarge it. Current global innodb_file_per_table=ON alone does
not prove that an existing table has its own file. MariaDB OPTIMIZE can
be defragmentation-only on versions with innodb_defragment enabled, or
fulltext-only under the corresponding setting. Where supported, explicit
ALTER TABLE ... FORCE / ALGORITHM and LOCK options can make the rebuild
and concurrency semantics clear; verify the chosen syntax/behavior on
that exact version. Do not silently fall back to a blocking copy, change
server variables, rebuild shared storage, change binlog/replication
behavior or assume that online DDL has no exclusive metadata-lock phase.

Measure peak space per affected device (old file, new table/index,
temporary sort/change-log files, binlog/redo/backup and expected
concurrent growth), observed lock/wait and duration, resulting allocated
bytes and actual table data/reports. Base required headroom and
maintenance window on those measurements and local uncertainty, not an
arbitrary percentage or a guaranteed savings estimate. If the expected
benefit is not established, retain reusable space. The separate Owner
approval identifies exact instance/database/table(s), method, planned
write coordination/downtime, expected physical effect, headroom evidence,
backup/restore proof, replication behavior, recovery path and authority
for any consequential operational change. Do not equate release approval
or retention-policy opt-in with DDL approval.

### 3. Authorized execution and interrupted-work recovery

- Revalidate identity, table layout, current activity, free space,
  coherent recoverable backup and authority immediately before DDL.
  Coordinate application/webhook/Cron and external writers using the
  established maintenance procedure if the approved method needs it.
  Capture a pre-DDL consistent logical fingerprint and business
  invariants. A verified backup is useful only with a compatible runtime
  and an actual restored/readback proof. Preserve evidence of any newer
  financial or Native effects; do not overwrite them with an old snapshot.
- Execute only the approved table/method in the confirmed database;
  monitor metadata lock, progress, disk headroom, replication and
  application health. Keep actual statement result/warnings, safe
  correlation identity and before/after file metrics. A disconnected
  client does not prove completion or rollback. Do not automatically
  retry, delete temporary tablespace files or manipulate ibdata/.ibd files.
  Determine whether the original server operation is still running,
  inspect its safe diagnostics and table identity/readability, and
  remeasure. If active, observe it; if failed, verify intact original
  schema and data and resolve the actual cause before any approved retry.
- After completion, independently verify exact unchanged logical
  table/schema constraints and references, protected checksums/row facts,
  original financial/settlement/ACK/recovery/replay and historical
  reports (use a consistent snapshot or approved quiescent comparison).
  With authorized concurrent writes, reconcile the exact legitimate
  changes rather than compare unrelated points in time. Verify actual
  allocated blocks and filesystem availability on the same device,
  separate from logical payload savings. Validate health and the
  approved restoration of writer schedules/maintenance state. No external
  replay is needed for the isolated verification.
- If integrity or runtime compatibility cannot be established, keep
  affected writes stopped only within the authorized incident procedure;
  preserve current database/files, diagnostics, newer commits and
  backups. Choose verified fix-forward or coherent restore only after
  assessing later writes and effects. Restore into isolation first,
  compare all necessary facts and account/financial history, reconcile
  later committed work, then obtain applicable approval for any actual
  target recovery. Never use an old pre-cleanup PHP version against
  incompatible compacted data or replace live history blindly.
  Record final observed state, residual reusable/allocated space,
  unresolved anomalies and recovery references in the existing
  Issue/installed record, not a duplicate private data archive.

MariaDB authority: [actual tablespace IDs](https://mariadb.com/docs/server/reference/system-tables/information-schema/information-schema-tables/information-schema-innodb-tables/information-schema-innodb_sys_tables-table),
[tablespace file metadata](https://mariadb.com/docs/server/reference/system-tables/information-schema/information-schema-tables/information-schema-innodb-tables/information-schema-innodb_sys_tablespaces-table),
[shared-space and defragmentation behavior](https://mariadb.com/docs/server/ha-and-performance/optimization-and-tuning/optimizing-tables/defragmenting-innodb-tablespaces),
[online DDL locks and temporary files](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-online-ddl/innodb-online-ddl-overview),
[OPTIMIZE behavior and binary logging](https://mariadb.com/docs/server/ha-and-performance/optimization-and-tuning/optimizing-tables/optimize-table).
The current disposable Wallet benchmark executes the same inventory
query, compares real allocation to file metadata, checks all canonical
table checksums across a separate rebuild and tests a shared-space
probe with file_per_table subsequently ON. This is not installed
maintenance acceptance or a mixed-domain capacity forecast.

## Two-sided disposition and acceptance boundary

The table roster in Issue #281 is an inventory, not permission to erase every
field in an old row. The implementation now compacts only source-owned,
positively established disposable payloads. The final Master dependency
re-audit traces both the retained representation and the live consumers:

| Retained original or residual | Why retention is necessary / verification anchor |
| --- | --- |
| Issued, admitted, unknown, paid or review payment records, attempts, transactions, original checkout/provider/add-on scope | `CheckoutAdmission.php` binds original context and scope; `PaymentEvidence.php` binds payment identity and add-on evidence; `PasarGuardServiceTarget.php` validates original target. A late settlement, refund, review or recovery is not invalidated by age. The positively unissued closed-draft family alone drops obsolete editor payload. |
| Exact payment message references (including retired) | `PaymentMessages.php` preserves the unique chat/message identity, receipt cancellation, selector replacement, original receipt view, stale navigation and per-update status/recovery claims. `AttentionMessages.php` uses the same identity and update generation across deliberate attention rebinding. Keep the small original reason, status generation and acknowledged projection digest as the last-known presentation evidence, not another packet archive. |
| Service command, quote and funding/refund identity | `Services/Funding.php` verifies the original quote SHA, exact command replay and ledger debit. `Services/Ownership.php` validates original purchased-account provenance. `ServiceConversionFacts.php` verifies the quote; `ServiceHistory.php` reads original quantity and plan dimensions. Removing or rewriting the original quote would break these consumers, including old completed commands. |
| Native service effect and physical account evidence | `ProviderStorage.php` materializes the original Native identity, validates historical cutover/adoption and held mutation including consumed keys; `ProviderRuntime.php` resolves the pinned provider and reconciliation state; `PasarGuardServiceExecution.php` validates exact CREATE reservation. These snapshots are not disposable logs; current attachment, remote username or today's plan is not a substitute. |
| Service mutation intent/result and audit | `ServiceDelivery.php` checks both original byte digests, quote and target/result equality, original renewal reset ACK and matching increase-order audit for historical delivery; `PasarGuardServiceEdit.php` uses the original sealed phase evidence for recovery. Terminal customer delivery already retains a compact authenticated binding without deleting this origin. |
| Applied/committed/dispatched/corrective plan journals | `PhysicalService.php` verifies the immutable original, correction linkage, exact intent hash and physical target; `Ownership.php` protects unresolved plan work. Cancelled never-dispatched preparations alone lose obsolete preflight payload, with authenticated original identity/digest and target. Do not equate committed evidence with a never-applied preparation. |
| Unique operational/report content, unconfirmed attempts, identity mismatches and unresolved editor records | The original event may be the only surviving evidence; exact positively acknowledged duplicates can share one authenticated original, while unresolved/corrupt or different originals cannot. A legacy discard with an observed terminal bound can age safely; one without positively established closure or with contrary dependency evidence is not a disposable draft. |
| Promotion, cleanup and replay control records | Terminal promotion drafts already drop editor payload; completion IDs/tokens are replay fences. `broadcast_history_cleanup` and `storage_maintenance` retain original scope, actor, counters, state, cutoff and plan for auditable requests, history and automatic scheduling. Neither is a second copy of full business records. |

This disposition retains small, meaningful business facts and original
evidence, not arbitrary age-based full-history archives. It does not assert
that damaged or unidentified installed records can be automatically
classified without evidence. No provider call or financial effect belongs
to a storage worker. Independent review must verify these preservation
decisions and challenge any unnecessarily retained data.

The combined disposable workload is in
`tools/benchmark_mixed_retention.py`. It reuses the existing Wallet
writer/ACK dispatcher, broadcast admission/claim/ACK benchmark and checkout
writer-based history fixture on one database; old plan preparations and import-cache
history are explicitly synthetic. All four categories rotate concurrently,
one original payment lease forces a deferral, exact expected disposition is
derived from fixture origins, protected rows and all other tables are
checksummed, original dimensions and financial/advertising reports are
compared, repeat eligibility is zero, and restore checks all canonical
tables and retained Wallet replay. A separate physical rehearsal on the
owned fixture verifies actual table allocation and unchanged checksums.
The benchmark reports original/retained/eligible counts and measured
variable payload bytes by independent fixture-origin disposition,
including intentionally malformed checkout evidence and contradictory
attempt history. The source-domain suites cover paid/nonpaid delivery,
plan preflight/recovery, operational and service continuation reports,
automatic-renewal notices, historical revisions, discarded drafts,
completed edits and terminal condition/schedule membership with exact
original and retained evidence and protected-row checks. Fixed evidence
rows are counted separately, not represented as estimated payload savings.
Do not sum overlapping suite populations as a single dataset; this is
complementary domain evidence, not a claim that all families ran together
under mixed Native/provider traffic or installed capacity.

Exact integration CI and independent HIGH_ASSURANCE review establish
source evidence; they do not establish installed acceptance. Track the
separately authorized installed migration, readback, and target-specific
physical reclamation rehearsal in [#281](https://github.com/ach1992/freedom-shop/issues/281).
Never install a schema transition, execute cleanup on installed data,
or release merely because the isolated fixture passed.
