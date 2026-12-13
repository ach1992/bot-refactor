# Automatic renewal — current Wallet-first contract

This is the current Wallet-first renewal contract, not authorization to
change production schedules, reconcile historical claims or perform a live
renewal. For an installed earlier stable release use its exact tagged
documentation.

## Admission and scheduling

Use the single existing settings/cronRunner.php coordinator and its services
child (see [fresh installation](FRESH-INSTALL.md)). Do not schedule the renewal
module independently. src/Finance/AutomaticRenewal.php scans active orders
with per-order autoRenew enabled, when the global renewAutoState switch is
on. Warning delivery or a nonzero warning marker is not a prerequisite. Its
keyset cursor advances across the examined rows and wraps, including
temporarily unavailable accounts. The existing bounded sweep and physical
account lease remain in place.

src/Services/AutomaticRenewal.php admits the original renewal through the
common service engine. A managed Native account, current owner, plan,
server-commerce policy and supported adapter capabilities must match.
The current shipped Native adapter is PasarGuard. Authenticated current
Native observations determine eligibility and the expiry-based cycle;
the shared policy in src/Panel/ServiceLifecycle.php uses the per-instance
BOT_STATES settings autoRenewHours (default 2) and autoRenewGiB (default
0.2). Configure them via Bot Settings → automatic renewal settings. Values
are canonical nonnegative decimals; a positive value uses strictly below,
with exact native seconds/bytes comparison (GiB = 1073741824 bytes). Zero
means at finite expiry/exhaustion for that dimension, not disable. Either
finite dimension can trigger; unlimited dimensions never trigger. The warning
and grace policy is unchanged. A threshold exceeding the renewed entitlement
can make a later cycle due again. Unverified observations or malformed
explicit settings do not authorize a new command.

## Continuous per-subscription consent evidence

The existing on/off setting remains the scheduling authority. Native
customer/admin enable transitions record the actual UTC epoch-microsecond
start of the uninterrupted local opt-in. Explicit disable, low-wallet
refusal, refunded automatic renewal, deletion fences and plan transitions
that clear consent also clear the start evidence atomically. A renewal or
compatible change that retains consent does not restart the interval.
The adjacent upgrade records a conservative observation baseline for
already enabled active references, not an invented original enable date.
A requested earlier interval remains unknown unless the start is known.
The fact refers to the current owned reference; verified Native incarnation
is a separate requirement for a same-subscription incentive. The global
renewal switch, actual successful cycles and Wallet funding remain
separate facts. No change to the existing auto-renew thresholds or
ordinary renewal availability. Direct out-of-product edits to consent
state are not supported evidence of uninterrupted consent.

## Exact subscription entitlement evidence

The existing lifecycle owner also provides a read-only projection of current
entitlement from an authenticated, identity-pinned Native observation.
Numeric expiry and quota boundaries are shared with ordinary scheduling.
Current finite remaining seconds and bytes, unlimited flags and the exact
remaining-volume fraction are separate facts. Unverified, disabled or
on-hold observations cannot establish a positive before-end fact. An
expired/limited status inconsistent with positive boundaries does not prove
that the subject is still before end. Percentage comparisons use exact
integer arithmetic; unlimited and unknown dimensions have no percentage.
Time percentage remains unknown until the actual current cycle denominator
can be proved. A plan duration or original account creation date is not that
proof. The projection neither discovers the subject nor authorizes a renewal:
its caller must establish the current owner, reference and Native
incarnation. This foundation is not an enabled commercial condition or a
change to ordinary eligibility, scheduling or customer presentation.

## Funding and execution

Under the original physical account lease, revalidate owner, order, current
plan, account identity and the cycle. Recheck the current settings under
admission locks. Freeze the exact admitted thresholds in the original quote
(including the applicable agent discount), and use the same service_operations and
wallet_entries as manual funded renewals. The cycle has one current command
identity. Issue, fund and reserve the physical account together in a local
transaction. A positive price gets exactly one original wallet debit; a
zero-price approved quote has no fictitious debit. There is no additional
payment invoice, separate renewal journal or legacy execution mode.

If funds are insufficient, commit an unfunded cancelled refusal, disable
automatic renewal only on that subscription and stage its customer low-wallet
notice in the same transaction. No debit, capacity or Native effect is
created. The customer can top up and deliberately re-enable renewal; the
refusal does not consume a funded cycle.

## Recovery and finality

The common service maintenance worker resumes the same funded operation.
Keep the original account incarnation, quote, debit and frozen absolute
target. Reobserve before possible dispatch using the original admitted threshold
policy (historical quotes retain their original defaults), reconcile a possible Native
write with authenticated readback, and apply the existing operation-specific
retry semantics. Do not repeat a relative increment or charge again.
A provider error or timeout is not proof of failure. The local lease does
not guarantee cancellation of a delayed remote write: see the documented
existing-API limitation in [architecture](WALLET-FIRST-ARCHITECTURE.md).

After verified Native success, the common local completion records order
expiry, audit and durable customer delivery plus original staff/channel
reports. Notification failure never rolls back committed financial or
Native finality. The shared delivery and followup journals retry definite
failures and require explicit current actor-bound confirmation for unknown
acknowledgements; no payment or renewal is repeated merely to resend a
message. Original wallet before/after values and service reference come
from the frozen command and its ledger entry.

The [shared exception inbox](OPERATIONS-INBOX.md) permits the approved
continue, close without refund (where eligible), or cancel/refund decisions.
A refund releases the original owned work, uses the common wallet journal
and disables automatic renewal until deliberately enabled again. Do not
treat uncertainty as permission to refund or start a second renewal.

## Validation and operation

Use the single current-schema.sql and the [read-only preflight](PAYMENT-READINESS-PREFLIGHT.md).
No automatic_renewal_attempts table, old migration sequence, or Marzban
executor is required by this runtime. Historical unresolved claims and real
money are reconciled separately before a new installation is activated.

The required wallet_first_service_execution suite exercises actual scheduled
admission, same-account aliases, one debit, low-wallet notice, original
absolute target and retry, lost acknowledgements, local completion, durable
delivery/report, and automatic-renewal refund/re-enable. Source CI does not
establish real installed provider, payment, scheduler or Telegram acceptance.

### Original renewal subject evidence

Manual Wallet/receipt admission and automatic renewal share the provider's
identity-pinned observation capability and physical session lease. First
manual admission attempts one optional read before starting the financial
transaction; existing issued/funded originals do not re-observe. Under
the owner/order locks the proof must still match the same reference,
Native incarnation, target and session lease. The original quote seals
the normalized observation, UTC observation/admission instants and local
continuous-consent evidence. A read failure or changed subject leaves
optional evidence unknown without introducing a new ordinary-checkout
restriction. A full-success history reader uses the original sealed
observation and only exposes it as a successful fact after local finality.
No plan-derived duration ratio or retrospective measurement is inferred.
