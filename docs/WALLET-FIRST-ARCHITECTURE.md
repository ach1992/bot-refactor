# Wallet-first payment and service architecture

Current implementation contract. Receipt proof credits one Wallet ledger;
funded services and transport effects have separate durable identities.
PasarGuard is the only shipped Native adapter, not an architectural
restriction. The [product contract](PROJECT-SPEC.md) governs business
policy and permissions. Source integration, release and production installation are
separate gates; see [Issue #204](https://github.com/ach1992/freedom-shop/issues/204).

## Current baseline and retained evidence

Development continues from the current published Stable release and
database/current-schema.sql. Historical migration executors, dual-write,
old-schema mode and historical workflow replay are not product requirements.

The current draft version marker and immutable issued-receipt pin are
mandatory. Historical NULL/unsealed rows are evidence, not executable commands.
A funded current paid service uses its own original Wallet debit. A persisted
opening ledger entry represents the reconciled owner's exact balance, including
zero or intentional debt. Preserve authentic original references, capacity,
Native identity and entitlement. Never invent proof, repeat a terminal effect,
merge distinct identities or charge an already debited operation again.
Unknown claims stay isolated until reconciled. Actual financial exceptions
remain in [#26](https://github.com/ach1992/freedom-shop/issues/26) and
[#157](https://github.com/ach1992/freedom-shop/issues/157).
Installed acceptance and current baseline are recorded in
[#183](https://github.com/ach1992/freedom-shop/issues/183).
Any future live change requires its own authorization and verified recovery.

## Domain ownership and extension boundaries

| Owner | Inputs | Output | Must not do |
|---|---|---|---|
| Payments | immutable invoice, provider evidence, authenticated manual decision | confirmed receipt, credit transaction | Native calls, plan eligibility, service dispatch, referral reward |
| Wallet | authenticated domain command, stable source identity, integer Toman movement | durable ledger entry and balance | payment proof/HTTP, plan, delivery |
| Services | immutable quote/request, Wallet funding, local target, Provider capabilities | completed original operation and durable result | choose/verify payment method, use payment-specific recovery |
| Panel | Native identity, immutable request/target and single attempt | classified authoritative response | read payment provider, payment type/actor, set financial state |
| Delivery | committed source identity and intended payload | acknowledged/known failure/unknown | repeat money or service |
| Scheduler / UX | due operation or event, current authorization | invoke domain command, show projection | own a second settlement or service implementation |

All HTTP, Telegram and Cron routes call the same domain commands. Current
source-owned registries select actual adapters; no dynamic code loading or
second financial/service runtime. Keep the shared dependencies explicit and
do not add parallel orchestration layers.

### Application interfaces and future Mini App

The bot is one product with one business model. Keep transport provenance,
message ownership, conversation state and rendering in interface adapters;
pass authenticated actor, instance, typed command input and expected revision
to checked domain owners. Permission and concurrency checks stay inside the
same owned transactions as durable changes. Reports expose structured facts,
not values parsed from UI text. Existing Telegram adapters retain their
source and message-ownership checks. Broadcast preview/confirmation already
use the same commands with an explicit actor without requiring a Telegram
update; confirmation binds the job, actor, content and audience definition.

Apply this boundary to the changed sales, audience, catalogue, advertising
and reporting surfaces (#252); do not eagerly rewrite unrelated modules.
No second checkout, ledger, evaluator, scheduler or authorization model.
Do not build an unused HTTP API, web session store, Mini App frontend or
server for a hypothetical consumer. A future Mini App must validate
Telegram WebApp initData server-side, resolve the existing identity/instance,
and enforce the same authorization and replay rules. Transport/auth integration
and frontend delivery remain future separately authorized work.

### Provider and payment-method extension boundaries

Adding a future Native panel, payment gateway or payment method must not
require another implementation of service execution,
Wallet settlement, delivery or recovery. PasarGuard is the only Native adapter
shipped now, not a hardcoded provider in the shared engine. Keep a
source-owned, explicitly registered adapter boundary; no dynamic code loading,
fake compatibility adapters or generalized plugin framework.

- Native: select the adapter by the actual configured provider identity;
  keep account incarnation, physical-panel identity, provider-specific plan
  settings, naming limits, authentication/transport, unit conversion,
  readback and result classification in that adapter. The service engine
  owns original commands, immutable quotes, funding, scheduling, operation
  order, local finality and delivery. Admit only operations supported by the
  selected implemented adapter and actual configuration. Unknown/partial
  adapters must fail before funding or a remote effect. Pin the selected
  provider and target; do not silently switch on retry. The current registry is the extension point.
  Every create/link adapter must implement the original-delivery credential guard:
  verify that persisted delivery credentials are still safe to send, with
  provider-specific rotation/identity semantics. Reject an incomplete adapter
  at registration, not after funding or delivery. Nonpayment reservation resolves
  and locks the
  physical connection through the registered target adapter before effect-range
  reads. Its normalized `key` and `connection_id` feed the shared allocator;
  provider-private snapshots and key construction remain adapter-owned.
  The registered username validator preserves the local name/storage contract
  together with the provider's actual naming constraints.
- Payment: register source-owned method/gateway definitions and their
  issuer, verification/proof, callback/polling and configuration/UI metadata
  as needed. Manual confirmation, evidence APIs and hosted gateways have
  different actual proof rules; keep those rules inside their adapters.
  All use one local invoice identity, evidence consumption, credit and
  optional service-funding transaction. Receipt validity is independent of
  Native availability. A new method changes its adapter, registration,
  method-specific configuration/UI and tests, not Wallet arithmetic or
  service dispatch. No arbitrary provider/method ENUM or cross-product
  switch tables in shared storage/engine; retain real field/protocol limits,
  stable method identifiers and merchant-account-scoped evidence.
- Acceptance: add a test-only registered Native adapter and payment method
  in isolated source fixtures, using the actual common admission/credit/
  funding commands and nonpayment reservation. Prove extension by
  adapter/registration only, including refusal of unregistered methods,
  a distinct physical name namespace without a PasarGuard snapshot, and
  no duplicate financial effect. Such fixtures do not claim another
  production provider is implemented. Later
  actual adapters require source-real protocol and failure-path tests.

## Wallet and receipt ownership

Use existing `pays`, `payment_attempts`, `payment_transactions` as the external
invoice/evidence owners; new external payment issuance is a funding invoice,
not the authority for a Native mutation. A checkout can refer to an optional
original service operation; it must not be required for credit. Original amount,
currency quote, invoice/payment identities, human actor or provider proof are
pinned. Scope merchant references by actual receiving provider account where
needed; preserve existing uniqueness and consumption evidence. For multiple
callbacks/children of one settled invoice use one credit source keyed by its
local invoice ID. One evidence item cannot fund two invoices. Manual decisions
require currently authorized staff, exact original invoice and genuine proof;
retry of the same approval returns the result, not another movement. Rejected,
unpaid, expired invoice and late actually received payment are distinct;
expiry/cancellation of a service request cannot erase authenticated received
money. Historical archived/ambiguous claims require explicit migration
classification; never reinterpret Archive as payment proof or refund.

The single `wallet_entries` journal uses a unique
`(source_kind, source_ref, leg)`, exact user row/Telegram identity, signed
integer Toman delta, before/after balances, original actor and time. Financial
amounts are integers, never floats. Keep `users.wallet` as the synchronized
current balance projection, not a second independent writer. Preserve
the signed INT range of the actual column; widen only as an audited schema
change if needed. Use locking current reads on the uniquely resolved user,
check exact replay identity and return the original entry even if current
balance has since moved. Conflicting reuse is an invariant violation.
Caller owns one local transaction: receipt/proof claim + movement + receipt
finality (and durable funding continuation) commit together. Likewise operation
funding + one debit + capacity claim when needed; no network within SQL locks.
Use a consistent lock order, deterministic user order for transfers; audit
inversion against every migrated route. Commit ACK lost => reread unique
persisted source, never infer rollback. The current schema uniquely identifies each userid. Reject duplicate source
identities before transfer; never silently merge distinct users.

Movement sources: opening balance, payment credit, service debit, service
compensation, transfer (two atomic legs), purchase referral, onboarding
referral, authorized admin adjustment, direct wallet gifts, top-up bonuses,
and service-success cashback.
Wallet promotions use the existing ledger and shared discount redemption lifecycle.
An admitted reward retains its original rule facts; a held reward is not a second
balance. External refunds use authorized manual wallet adjustment, not a new
reversal subsystem. The `wallet_adjustments` and `referral_awards` domain evidence is retained;
current monetary effects use the common journal; never dual-write balances. Zero-cost service
is explicitly funded at zero (no fake payment/credit). Credit can reduce
existing debt; ordinary debit cannot deepen debt. The current authorized
administrator-debt policy is unchanged. Refund/compensation refers to the
original debit/line, once only; never compensate an uncertain external write
as if proven absent. Apply the original funded-operation resolution policy; no arbitrary new caps or expiry.

## Original service operations

The durable `service_operations` header is independent of payment attempts:
stable ID, unique original command namespace/reference (Telegram update,
scheduled cycle), user, kind, fixed quote
(price, quantity/plan, units, provider/panel/account identity, policy snapshot),
funding/debit reference, stage, due-at/attempt metadata, and last classified
failure. A full verified completion commits the original UTC epoch microsecond
timestamp `successful_at_us` with local effects and final stage, independently
of later Telegram acknowledgement. Replay never changes it. A partially
retained BUY after resolution is not full success, and previous operations
without an original clock retain NULL rather than an invented timestamp.
Existing reporting windows and historical evidence keep their own semantics.
A mutable menu is not the quote authority. New orders are BUY, RENEW,
ADD_VOLUME, ADD_TIME. RENEW operates on an existing local PasarGuard
subscription; Marzban-only external RENEW_SCONFIG is retired.
A recurring renewal has one unique account/cycle command; no separate debit
or renewal executor. Preserve manual and auto renewal timing semantics.

Catalogue plans persist exact unsigned `duration_seconds` and `volume_bytes`
(the runtime validates actual integer and expiry representability). The shared
`src/Plans/Units.php` codec preserves every existing canonical whole-day/GiB
integer quote scalar byte-for-byte; a non-whole quantity is a canonical
`s:<seconds>` or `b:<bytes>` string in the same immutable field. Exact
whole native quantities use only the original integer encoding, never a second
equivalent tagged value. All original hashes, payment/discount facts and
delivery evidence remain intact; no quote rewriting. Decode once at the
provider, arithmetic, comparison or presentation boundary. Standard
purchase/renewal, auto renewal and trial share the catalogue; custom purchase,
gift and add-on inputs retain their existing whole-unit contract. Existing
zero/unlimited and route-specific eligibility semantics stay unchanged.
Whole-unit promotion grants and ratio-floor policy are unchanged: calculate
additional whole GB/days from exact base quantities, then add exactly in
native units, with existing price, cap and stacking rules.


Use `service_effects` CREATE/physical identity rows for each original
ordinal using source_kind/source_ref + ordinal rather than coupling to pay_row_id.
Preserve existing unique operation ID, username/physical target, linked order,
provider instance, marker and remote incarnation (id/created_at where supported).
For new edits keep one before/target/dispatch/result journal per operation,
with exact physical identity. A prepared observation may be refreshed until
the first possible Native dispatch; then the intent is immutable. Do not use an ever-growing consumed_keys JSON
or fixed 4096 limit: a durable unique operation record prevents replay. Preserve historical consumption evidence offline; do not replay old claims. Account-level ownership
must cover paid, free, gift, change, deletion and other conflicting local
mutations and all aliases of the physical subscription, not just order_id.
Immutable imported-order origin is read under a current shared lock on its
exact setting-type index range, not an exclusive scan of unrelated settings.
The nonunique index preserves all historical rows; duplicate or malformed
origin and failed reads remain explicit failures, not evidence of legacy origin.
Independent databases managing the same Native user are outside one local
transaction boundary. Reuse existing configured ownership and shared physical
identity within AChBot; diagnose actual conflicting ownership rather than add
a cross-installation service, require a new provider coordination API, or
pretend local locks cover external writers.

The operation and effect journals distinguish awaiting funds, funded work,
sealed preparation, possible dispatch, verified application and local
completion/resolution. Their actual persisted state transitions are owned by
`src/Services/Execution.php`, `Funding.php` and `Resolution.php`, not inferred
from an error string or a Telegram response. A completed operation is never
reopened for message delivery. Partial BUY retains each completed ordinal;
cancellation and any remaining compensation commit together.

Retry/wait are scheduling metadata (reason, dependency, next attempt),
not an independent state that discards the previous phase. Use due-time/indexed
fair work selection, small local transaction claims and recoverable leases.
Serialize conflicting bot-owned writes to the same physical account while the
original operation is unresolved, using the existing API recovery contract
below. A stale worker must not finalize another worker's claim. Do not make an
unavailable remote fencing API or proof of perpetual remote quiescence a
prerequisite for ordinary work.
No arbitrary global lock or per-order operator confirmation for a known safe
retry. Keep payment verification and service processing independently progressable.

Checkout: fund and enqueue the original service operation using the common
Wallet transaction. Credit receipt independently even if service can no
longer be admitted; no losing money on Native/plan/capacity failure. If funding
is possible, reserve/debit it for that original request without a concurrent
wallet spend stealing it. Retain current visible payment amount choices until
approved otherwise; optional future mixed/shortfall checkout is not needed for
this refactor. For an invalidated/cancelled request keep the received value
available according to accepted cancellation policy, never silently fund a
different plan. Use immutable original amount for any subsequent debit.

## Discount quote and operation-bound allowance

The discount draft records rule identity, exact terms, pre-discount price
(after agency pricing), saving and final amount. Application is not
redemption. First admission locks the current owner, original draft,
target, policy and rule; a stale or unavailable quote cannot authorize a
different charge. The original service policy seals the facts. The
`discount_redemptions` journal has one identity per rule and service
operation, independent of payment method or UI.

Automatic promotions extend the same rule/journal contract. The sealed
draft retains an independent campaign fact and optional coupon fact:
the base after agency pricing, actual monetary saving, exact purchased
and effective units, configured scope, schedule, and matched group
snapshots. Both rules must explicitly permit stacking. Lock rule rows in
ascending ID order when admitting multiple rules. Current eligibility and
exact selected facts are rechecked before any effect; execution and
recovery use the original pinned effective units. One bulk command
consumes one allowance per rule while granting the bonus per item.
Automatic renewal uses the same issue/fund/hold path and an opt-in route;
insufficient-funds refusal does not reserve or consume a campaign.
No separate financial or Native job exists. See [sales promotions](SALES-PROMOTIONS.md).

External invoice admission holds capacity before issuance. Wallet and
zero-effective confirmation hold and consume in the funding transaction.
The rule row serializes allowance writes. A finite remaining count includes
unfunded holds: available capacity is remaining minus holds; a funding
transition decrements remaining exactly once, release does not increment
it, and a verified eligible restoration increments it once. Unlimited
(-1) is explicit; zero is a finite exhausted allowance. Per-user capacity includes historical baseline, held
and consumed uses less explicit grants. Restored/released rows remain
durable evidence. Optional cadence adds a distinct milestone reservation
to that same journal: a stable award key, reserved/earned/released state,
and a nullable generated unique active key. Funding a service consumes
ordinary allowance but does not earn the milestone. Verified service
completion earns it within the terminal transaction; terminal non-success
releases the unearned key without erasing the original journal. For
recharge, verified principal earns it independently of any pending reward
credit. Existing rows retain NULL award fields; no historic milestones
are inferred. Optional managed-subscription limits count held and
consumed entries for the original verified subscription incarnation and
beneficiary; they are independent of whole-rule and customer limits.
New BUY operations keep the existing whole-rule/customer allowance.
Service cashback retains the hold until actual Wallet credit; earning
and posting are separate recoverable facts. Full original success is the
default. An explicitly configured per-item reward uses only verified
retained BUY items and the exact original allocated debit less the
verified refund, with a single original-operation cap and allowance.
The original sealed quote retains the promised maximum; terminal
resolution records the exact earned amount in the same redemption
journal. The unique credit source prevents replay, including after a
post-resolution credit failure. Partial delivery is not a historical
full-success event. A stale UI or presentation-only cancellation cannot
release an unresolved external claim. Late money for an invalidated
original service retains the existing Wallet-only recovery path.

A full terminal refund is not itself proof of non-delivery. Only the
original service resolution with positive no-effect evidence and no
retained service can restore quota. No restoration on partial delivery,
uncertain Native evidence or non-refund closure. Original consumption,
resolution and timestamps remain inspectable. Archived rules retain
identity for original operations. Admin adjustments record the original
authenticated callback identity and submitted private message identity,
both unique within the instance, and before/after remaining capacity (or
explicit per-user grant). Processing time, mutable rule fingerprints and
Telegram update-ID sequence are not command identities. An active-state
token prevents a previously used toggle after an ABA change; archive
confirmation belongs to its current editor generation. Original savings
and rule identity remain visible in every operational report revision;
a terminal report identifies an actual journal restoration separately.
Historical uses are not deleted, and code and receipt secrets are not
copied into diagnostic events.

## Native execution and recovery

All operations use the same coordinator and typed Adapter outcomes:
known success, definite non-application/rejection, unavailable/transient,
outcome uncertain, identity/entitlement conflict. Capture useful provider
HTTP/reason/identity evidence; distinguish authentication/authority failure,
valid not-found, malformed response, rate limit and connection failure.
Do not treat 404/409 indiscriminately as safe retry.

**BUY:** reserve capacity exactly once, persist original naming/username,
ordinal and marker before POST. Before creating a new effect, resolve a local
generated-name collision within the existing five-digit naming shape on the
same physical target; explicit single names are never changed. Paid BUY and
nonpayment creation share the allocator. Local import and first CREATE
reservation serialize on the same current physical-panel rows, across
logical aliases. Both use the originating-account occupancy predicate,
independent of the import effect's `target_key`. Attachments are not separate
physical claims; deleted imported incarnations without active local references
do not permanently exclude a name. Deleted incarnations with active references
remain a conflict, and the existing CREATE target-key uniqueness fence is
preserved. The fresh schema indexes `(provider_connection_id, remote_username)`
for exact and suffix-range occupancy reads. Once reserved, the exact name and
marker are immutable. Exhaustion or an explicit-name conflict is classified;
a foreign remote identity is not a reason to allocate another name.
Use authenticated GET by exact username/identity;
adopt only matching original account incarnation and entitlement. For
PasarGuard the reviewed upstream has unique username, by-username and by-id
GET, and note marker; same-name original POST and 409->GET can converge under
tested provider semantics. Never generate a new username as an uncertain-write
fallback or recreate an account already proven created and later deleted.
Foreign same-name account is a real conflict, not evidence of success.
Multi-account only executes missing original ordinals. Complete local
Order/intent exactly once per account.

**RENEW:** exact original account, reset usage and set fixed absolute plan
quota and expiry. Freeze renewal period anchor at the first valid dispatch
preparation (preserve accepted renewal policy; do not recalculate every retry).
Owner accepts repeated reset during unresolved original full renewal, not
after terminal success and not another debit/audit/invoice. Record sub-step
results; valid reset ACK plus subsequent traffic is not a reset failure.
No repeated reset once verified merely because local SQL or delivery failed.
Keep disabled/account/group/business rules; do not unintentionally enable or
change groups. Test reset succeeded/PUT failed, expired/limited, unlimited
supported renewal, lost ACK and real traffic progress.

**ADD_VOLUME / ADD_TIME:** calculate once from fresh authenticated state
after claiming physical-account ownership. Persist target data_limit or expiry
(in exact Native units, with original expired-account arithmetic policy).
Use an absolute set of only the necessary field(s) and no reset; preserve
other entitlement, identity, group and administrative status. GET first on
retry: if target observed and original proof matches, finalize; if original
baseline confirmed unchanged, retry the same fixed target under the existing
API recovery contract below, not another delta; divergent state requires
actual reconciliation, not overwrite or second relative increment. Next
operation calculates its target after the previous operation completes.
No repeated DAY/VOLUME arithmetic on retry.

Existing-API recovery contract (Owner clarification, 2026-11-24): keep the
smallest practical bot-side coordination. Persist immutable targets and
original identity, serialize conflicting local writes, classify real API
responses, use authenticated readback after ambiguous outcomes and retry
recoverable original operations only under their original semantics. Never
start another money movement, relative increment, new CREATE identity or
terminal renewal/reset because of a timeout or local finalization/delivery
failure. A genuine identity/entitlement conflict or insufficient evidence for
an affected mutation gets a specific diagnosis; a normal timeout/outage is not
by itself a permanent manual-review condition. Use only capabilities actually
exposed by the existing provider API. Do not require provider modifications,
new remote coordination components, arbitrary wait-as-proof, speculative
version gates or indefinite holds merely because a stronger hypothetical API
does not exist.

Same-value PUT is idempotent in isolation, not an atomic compare-and-set
against concurrent writers. A delayed older request can arrive after a later
update; a local lock or readback cannot fence the remote server. Exactly-once
local funding/finality remains mandatory; do not promise exactly-once physical
execution or prove remote quiescence from HTTP status, pre-write GET or elapsed
time. Regression coverage must characterize delayed stale PUT, competing writers,
delete/recreate, foreign identity, API scope drift and account aliases.
Detect/reconcile genuine divergence using current authorized observations and
original operation evidence; do not blindly reassert completed entitlements
over legitimate later mutations. Record any residual limitation of the
existing API and the actual recovery behavior in final independent review
and Owner acceptance. Absence of a stronger remote API is not a blanket
development or release prerequisite; unresolved material correctness defects
must still be disclosed and resolved or explicitly accepted before any authorized affected live operation.
[PasarGuard reviewed source](https://github.com/PasarGuard/panel/blob/eba70d68eaa5a89e34ffebb47c8fd5ce054d0e43/app/db/crud/user.py#L1254-L1317);
[Koinon external-effect contract](https://github.com/AChWorks/koinon/blob/main/docs/contracts/external-effect-safety.md).
Do not version-gate adapters based on the reviewed reference commit.

## Recovery and terminal disposition

The approved recovery contract is recorded in [Issue #204](https://github.com/ach1992/freedom-shop/issues/204#issuecomment-7135092291). A new operation observes the actual Native entitlement; a completed prior operation is not an entitlement precondition. While an operation is in flight, only its owned fields, physical identity, and applicable authorization are frozen for replay/readback. Unrelated Native changes do not invalidate an otherwise valid add-on.

The common service attention surface is keyed by service operation, including scheduled renewals with no payment row. Retry continues the original operation immediately without another debit. Closing without a refund is available only for edits. Cancellation/refund is an explicit terminal decision: BUY retains each successfully recorded ordinal and its delivery intent, and returns only the unfulfilled original allocation through the common wallet ledger. Each ordinal is finalized before attempting the next. No refund may conceal an existing unrecorded Native account; reconcile it first. An uncertain outcome requires an explicit operator assertion based on external verification, not an assumption of failure. Remote requests are not guaranteed to be quiescent merely because a local request timed out. Automatic renewal refund disables automatic renewal until deliberately enabled again.

Resolution, refund entry, capacity release, physical ownership release and reports are committed together. No archive action or state remains for receipts or services. Unverified receipts use explicit approval/rejection or evidence recheck; unresolved funded operations remain visible until an actual resolution. Subsequent verified receipts may credit the wallet but must not resurrect a resolved operation. Delivery and report recovery reuses immutable payloads, with a fresh actor-bound confirmation for an unknown send.

Physical lifecycle changes (plan, transfer and deletion) use the same
service ownership decision. Funded or unfinished Native work holds the
account; an unpaid or independently verified receipt does not own Native.
A verified subject change retires only current awaiting-funds operations and
sealed current checkout drafts bound to that exact subject. Preserve
historical unsealed rows, receipt proof and ledger history unchanged.
Subsequent authentic proof credits the original Wallet without reviving
the retired service. The canonical indexed subject locking read remains
scoped to the affected orders; no old pay/attempt stage classifier or
second scheduled-deletion ownership engine is required.

Payment evidence, service-effect table and shared plan journal are mandatory current storage; both receipt archive columns are retired. Missing schema cannot authorize a mutation. Only current fresh-install plan intent format 2 is executable; earlier plans are not replayed. Its immutable target identifies the connection instance, endpoint and Native account, not replaceable credentials.

## Payment proof and independent delivery

Bank SMS matches actual source, amount, time/reference and one-time consumption;
missing receipt waits, API outage retries; ambiguous genuine evidence is
not a manufactured payment. Gift verifies/redeems with original code/reference;
recover uncertain redemption only from authenticated evidence, no blind second
redeem. Manual methods retain authorized receipt approval/rejection. Hosted
NOWPayments/NextPay/Zarinpal preserve exact merchant finality and issued quote,
callback authentication/verification and provider transaction identity.
All adapters call the same credit command, never CREATE/RENEW.
API proof may succeed while panel is down; receipt still credits exactly once.
No time-only payment proof. Every receipt requires authenticated evidence
or authorized staff confirmation.

NOWPayments `finished` requires authenticated original invoice/order,
exact USD invoice quote and local Toman amount, collision checks and
merchant proof; there is no additional estimated received/payout threshold.
Nonfinal or partial settlement never auto-fulfills. Browser/Telegram
status is not payment proof.

Receipt submission and service validity are separate. Original photo or
sealed typed-code evidence, its admitted state, the customer receipt notice,
and the intended staff notice packets commit together under the original
invoice lock. Neither Telegram success nor a staff message ID authorizes
admission or credit. API verification and authorized staff decisions use the
same admitted original evidence. A superseded invoice can retain valid
original proof and credit Wallet once without reviving the invalidated
service; existing expiry and submission eligibility still apply.
Each destination dispatches independently through the existing followup
journal. Definite rate-limit rejection retries when due; ambiguous new
sends are not repeated automatically. An authenticated private staff view
uses the original evidence and a stable Telegram update identity. No
opt-out or role change permits unauthorized delivery.
Receipt edits use exact acknowledged targets and the shared target lease.
Approval/rejection owns financial terminal markup, not Native completion.
A staff acknowledgement arriving after the financial decision stages an
exact terminal edit; a later send projects the already committed outcome.
Older pending customer admission notices are superseded by a terminal
outcome, without pretending an earlier unknown send was never delivered.

Existing receipt payloads, claim fields and known chat/message references
remain original evidence. Reconcile unresolved receiving attempts under a
separately authorized current-data plan; never infer admission or Telegram
success from an expired lease or resend an unknown send blindly. Previously
sealed completion edits remain valid only for their original source and proven
target; new terminal receipt edits belong to the financial decision.

Configured receipt cooldowns are evaluated on current admitted manual
receipts and actual manual credit basis. They do not turn historical
states, automatic settlements or original evidence recovery into new
manual-payment restrictions. Polling and message-projection scheduling
rotate pre-claim failures and malformed current contexts without deleting
evidence, asserting success or imposing lifetime retry limits. Historical
unpinned records are not executable projection work. Bank SMS search
advances the existing cyclic cursor across both exact amount/unit
filters, with a bounded per-tick page budget; it never treats a long
result set as permanent proof failure. A demonstrably unsupported
external API filter contract uses the bounded unfiltered lookup, subject
to the same original proof and uniqueness checks. Hosted polling
derives its single-reference and child-transaction selectors from the
validated receipt registry.


The shared delivery and followup journals own independent transport effects. New delivery identity is stable source (payment credit or service
operation or verified nonpaid effect) plus purpose/ordinal/audience as needed.
Payment and Native evidence remain with their original owners. The current
customer delivery journal does not carry old pay/attempt columns or require a
fake external attempt. Complete service and create durable first delivery in the
same local commit. Render existing catalog/packet without changing native
config bytes; send outside transaction. Known failures retry; ACK loss remains
unknown (Telegram send does not provide server-side client idempotency).
Use existing message edit target when valid; preserve explicit original
delivery retry policy until Owner approves changed duplicate-message behavior.
Customer can view the completed same subscription independently of delivery.
No new money/native action on repeated retrieval. Referral/reports follow
completed purchase/credit exactly once with existing eligibility policy.

## Reporting and sales projections

Original Wallet movements and actual service operations stage reports for
the primary owner, configured report channel and actual authorized human actors.
A receipt funding a service belongs to the logical service report; retained
credit or a standalone Wallet movement remains a separate report. Each
service/destination summary has immutable funded, completed, delivered or
resolved revisions. Before first dispatch, the latest eligible revision
supersedes untouched or proven-rejected older summaries without deleting
their evidence. When a summary was acknowledged, update that exact numeric
chat/message; only a definite missing/uneditable target permits replacement
in the pinned chat. Customer delivery acknowledgement is independent of local
completion. Never claim delivery from an aggregate projection alone. Original
receipt markup is a separate retained record; a missing receipt is skipped,
not recreated. Bulk continuation pages retain all original account names and
order IDs without dropping the summary's financial facts. All money amounts,
ledger IDs, receipt basis, original actors and local Tehran presentation dates
derive from frozen source evidence. Compose each report by semantic fact,
not by concatenating overlapping complete notices. Purchase referral reports
show the buyer and ledger beneficiary (inviter) once, one award amount,
original balance movement, Wallet entry/date, and a single payment/hash/service
reference. A funding actor remains a distinct role even when it is the same
person. Preserve sealed historical packets and distinct accounting facts.

The durable report audience is recorded from committed membership and
notification preferences, without acquiring locks on unrelated staff rows.
A contended role or preference writer must not silently remove an intended
recipient. Before transport, use the existing current authorization check;
a transient unreadable role defers only its recipient, while a committed
revocation or opt-out skips the original intent. The snapshot is a staging
input, never permission to disclose a report.

Identical source-owned report bodies may share an immutable direct body root
at staging, while every destination keeps its own routing, authorization,
lease and attempt/ACK journal. Ordinary messages are authenticated plaintext;
only actually confidential typed evidence requires encryption. Customer delivery
retains the original binding and exact wire parts without a second rendering
copy. The original source and digest remain stable during historical conversion.
See the [message representation transition](CURRENT-STORAGE-HYGIENE.md#message-representation-and-v0161-transition-281).

Each logical summary/destination has its own transport lease, rather than
holding a payment or Native service lease across Telegram I/O. Ordinary
operational report destinations use independent intent leases; batch compaction
is protected by its source lease and locks/validates every affected SQL row.
SQL claim/finish transactions are separate from the external call. A failing
projection, service step, customer delivery or report in the request fast path
does not abort another independent stage; the durable worker continues work
outside the fast-path budget.

Verified trial, administrator bulk, import, direct/scheduled gift, plan change,
transfer and deletion use the same operational followup source, not fake
payments. Paid and nonpaid CREATE customer packets are durably bound to their
actual operation/effect and original order. Gift notices are bound to the
actual subscription attachment. A changed/removed attachment is terminally
skipped; transient failures defer. Current multipart delivery and followup
attempts preserve original source and recipient, known rejection versus unknown
ACK, rate-limit recovery, and explicit original-packet redrive. Customer delivery and followup
attempts persist the actual acknowledged numeric chat and message id;
a configured channel username must match the returned chat username before
pinning its numeric identity. A success without matching message identity is
unknown, not an automatic resend. An explicit identical-edit rejection can
acknowledge only an exact numeric chat/message target. The sealed intent
target and previous attempt evidence remain unchanged. Preserve original intents, attempts and ACK evidence; never guess missing
message IDs or replay historical delivery. Prior customer ACKs without proven message
identity remain historical ACK evidence; new customer ACKs require exact
recipient and positive returned message id, including QR parts. Superseded legacy funded-credit/separate
delivery-notice presentations are not active runtime alternatives. A verified
prior logical summary ACK may anchor a current revision only after exact source,
recipient and message reconciliation; otherwise retain audit evidence without
inventing a target. Large bulk and
partial-retained reports use bounded sealed continuation pages; compaction can
only replace untouched packets, never an attempted message. Interrupted
compaction leaves the individual verified creation reports deliverable.

Missing/invalid channel configuration does not veto valid financial effects.
The configured rewardChannel is resolved to the actual chat; no redirect of
sealed packets after settings/permission changes. A definitively ineligible
recipient is terminally skipped, without invented acknowledgement or later
automatic reactivation. An incomplete authorization read defers; other
recipients continue. A known pre-request cURL failure with actual zero request/upload bytes
is safe to retry. Both report and customer delivery workers honor explicit
429 hints, use bounded exponential backoff if absent, and retry definite
401/403/404/409 rejections (permission/configuration can recover). Exact
idempotent report edits retry on unknown outcomes; an unknown first send
remains isolated, with explicit authorized recovery when needed. There is
no retry-count cutoff. Other malformed/permanent request rejections retain
diagnostics; a valid newer report can supersede a rejected body. Attempts
record actual wire action, recipient, edit target, failure reason and verified
ACK identity. Customer delivery parts retain their existing independent
journal, so only the failed due part is retried. No report exposes private
receipt images, credentials or subscription links in public summaries.

`src/Finance/ServiceHistory.php` owns completed commercial sales and buyer
history. One completed original operation counts once (bulk is not many
sales); value is the verified debit less its original compensation, with
zero for a legitimate free command. Cancelled operations are not sales;
partially retained BUY counts only retained value. Automatic renewals count
once without a synthetic receipt. Server/plan attribution uses the frozen
original quote; date windows use original request/command time. Historical
unbound terminal non-top-up payment evidence retains reporting value but is
not executable. Wallet-origin sales distinguish direct Wallet checkout/auto
renewal from externally funded service commands. Incoming payment sums,
successful payment counts and stored-order inventory remain separate measures.
All receipt and incoming-payment reports share the terminal states paid,
approved, and auto_cart_approved; declined is a rejected payment,
not expiry or abandonment. Wallet spending is not another incoming payment.
All aggregate reports in the Statistics menu
exclude the configured owner, current staff and explicitly excluded
Telegram user IDs, not arbitrary early database IDs. The authorized
Statistics menu edits the complete per-instance exclusion list in
`BOT_STATES.statisticsExcludedUserIds`. It accepts normalized positive
decimal IDs, deduplicates them, and clears the explicit list with zero.
The current list applies to historical and current aggregates, before
grouping, ranking and limiting. It does not change individual customer
history, financial facts, payment eligibility, actual operational reports,
scheduled reward reports, backup or merchant maintenance, or infrastructure counts. New-purchase statistics use one combined purchase count: current completed
BUY operations contribute the original frozen quantity less cancelled
ordinals, while historical unbound successful BUY invoices contribute the
recorded requested quantity (at least one). The latter is the accepted
historical purchase proxy, not independently verified delivery: older
settlement paths could credit the Wallet instead of provisioning. Retain the
existing report labels and combined totals, without reconstructing missing
historical associations or separating historical rows. This reporting
assumption is not financial or provider-execution evidence. Stored
references, trials, imports and administrative provisioning do not create
additional purchase counts. Renewal audits have neither add-on unit
dimension. Preserve historical evidence without replaying it.
Abandoned purchase counts distinct users with expired/cancelled BUY requests
and no completed original purchase.

## Source boundaries and validation

Wallet funding (`pw_`) and staff approval (`pa_`) each use one original-invoice callback.
The locked persisted invoice determines its subject; authorization and idempotency
are enforced at the business boundary. Customer Wallet actions never reset an
unrelated conversation before admission. Old subject-specific callbacks are not
accepted. Existing actionable receipt buttons must be reprojected or reopened
through the current operator inbox during installed reconciliation.

Manual receipt cancellation retires the exact owner's issued instruction and
status controls under the current editor/invoice transaction and payment lease.
Cancelled message references remain tombstones even when Telegram deletes them;
the existing bounded projector removes obsolete instructions or disables their
keyboards without reviving them. Cancellation is not a refund, rejection or
financial settlement. A separate, current-generation previous-payment review
action can admit genuine original payment evidence; old receipt and status
callbacks cannot reopen the cancelled interaction. Already-admitted receipt
records and independent actual money settlement remain authoritative.
Receipt editors persist the authenticated opening update and time separately
from the prompt acknowledgement. Delayed input and cancellation cannot consume
a newer generation, and a previous-payment review consumes its current marker's
update sequence without replacing an unrelated active editor. Failed recovery
notice edits remain exact, restart-safe projection targets; a new ordinary
Home action (including /start) can rediscover a missing notice after a failed
or uncertain send. Cron does not blindly resend unknown sends. Explicit draft
Cancel closes the entire still-unadmitted draft under its admission lock and
fences duplicate selectors; ordinary catalogue Back retires only its own view.
Previously admitted financial evidence is never invalidated by draft cancellation.

No legacy compatibility executor or old callback replay. Only current
fresh-schema journals and registered adapters authorize effects. The
canonical current schema are described in [fresh installation](FRESH-INSTALL.md).
Keep financial/service/Native/Telegram evidence separate and use private
reason/correlation logs. Local once-only funding does not prove remote
exactly-once or remote quiescence.

[CI validation](CI-VALIDATION.md) owns the current automated gate; the
[operator inbox](OPERATIONS-INBOX.md) owns the actionable disposition
surface. [Project spec](PROJECT-SPEC.md) owns user-facing policy; [payment
UX](PAYMENT-UX-LIFECYCLE.md), [Native API](PASARGUARD-CONTRACT.md) and
[service management](UNIFIED-SERVICE-MANAGEMENT.md) own specialized contracts.
[Issue #204](https://github.com/ach1992/freedom-shop/issues/204) owns outstanding
delivery, not a second implementation roadmap. The approved implementation
and historical design trail are available in [PR #234](https://github.com/ach1992/freedom-shop/pull/234)
and its Git history.

### Subscription credentials and user event boundary

The current subscription view reads verified Native data under the existing
physical account lease. The original purchase's stored links and sealed
delivery packet are historical evidence, not a mutable current-link cache.
A verified rotation records the canonical proxy-state digest in its
existing provider mutation journal. Re-entering the exact verified
rotation can recover a current read-only view only while the original
identity and resulting proxy state still match; an uncertain write never
authorizes a second rotation. The adapter-owned original delivery guard
prevents a superseded credential packet from being delivered after a
verified rotation. Actual current detail rendering uses the proven packet.
Presentation failure is not a provider failure and does not repeat a write.

Welcome and agency notices are source-specific original user events in
the existing sealed operational followup journal, bound to the actual
user row and, for an application, the original request generation.
They share classified independent-recipient dispatch/recovery, not the
payment/service mutation state machine. Unresolved agency applications retain their actual state; old decision
buttons are not current executable commands. Any pending historical application
without a current original event needs authorized current re-entry or
separately approved reconciliation. Previously sent historical welcome/report states are not replayed.

### Current storage and database isolation

The [current storage contract](CURRENT-STORAGE-HYGIENE.md) owns the canonical current schema, database-scoped writer leases and retained original evidence.
