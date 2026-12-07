# Composed payment-method access policies

The Wallet-first checkout uses a single typed policy document and a common
locked admission decision. See [readiness preflight](PAYMENT-READINESS-PREFLIGHT.md)
before authorizing installed tests.

## Scope and data model

`BOT_STATES.gatewayPaymentPolicies` is the sole persisted access policy:
initial roster version 1, with a complete `methods` map for that revision
of the source-owned checkout registry. Each method has:

- `first_admission_constraints`: conditions which must all pass, such as an
  inclusive maximum final amount. An empty list imposes no constraint.
- `access`: named, individually enabled paths. At least one enabled path
  must pass. An empty list or all paused paths denies new admission.
- `global_requirements`: named, individually enabled expressions which must
  all pass in addition to an access path. A requirement can contain a typed
  exemption condition as an ANY alternative to the proof.

Every path has a stable ID, name, enabled state and expression. Expressions
are nested ALL/ANY groups of source-registered typed leaves. Supported
leaves include everyone/nobody, shared customer conditions, final Toman
amount, route, history count/window and actionable phone proof. Empty
groups, unknown types, invalid arguments, duplicate path IDs, unknown
methods and incomplete method documents are invalid. Paused paths are
validated too. Conditions cannot hide actionable requirements inside the
first-admission constraints. Values are structured data, not executable
code or SQL.

For example, the bank-transfer method's policy can grant ordinary
customer access OR access for amounts at or below 750000 Toman OR access
after an own-contact verification. An independently enabled global phone
requirement still applies to every path. A cap is instead a mandatory
first-admission constraint. A direct match wins over an unnecessary proof
challenge; an impossible or indeterminate path cannot trigger a misleading
challenge. An indeterminate path does not defeat another definite match.
These example values are not defaults or limits.

The final discounted original invoice amount is used (bulk total, recharge,
renewal, extension), not the randomized bank transfer amount, converted
currency or individual item price. A method's own enable flag, route
capability, network/destination configuration, identity and financial
controls remain mandatory. NOWPayments has independent top-up and service
flags; USDT and TRX have independent policies under their shared flag.
Wallet cannot top itself up. Zero-price service and automatic renewal retain
their separate non-payment-method contracts.

Only when none of the old or canonical policy keys exists does the runtime
use the explicit registered default (ordinary access for everyone, no
additional constraint or requirement). Mixed, unmigrated and malformed
documents do not grant new monetary access. The converter and historical
parsers are operator/test tools, not part of the packaged runtime.

Raw duplicate member names (including equivalent escaped names) in the
canonical or legacy policy fields invalidate new payment authorization;
ordinary PHP last-member decoding cannot resolve that ambiguity. A duplicate
method-availability flag affects only methods using that flag. Other
settings remain readable and unrelated edits remain possible: unchanged
duplicate-bearing members are retained as raw bytes rather than silently
normalized. A policy Save or ambiguous flag change cannot resolve conflicting
values automatically. Repair the actual affected setting explicitly using
the existing operator maintenance path; a valid document works immediately,
without a new lockout state. Already admitted originals remain independent.
Migration continues to reject all duplicate object members before rewriting
the document. Readiness identifies payment-policy ambiguity without
printing settings values.

`CheckoutPolicy.php` supplies the common policy snapshot, decision and
admission guard. Actor, original payment, settings and facts are read under
the existing transaction locks. The method selector shares one snapshot
and memoizes customer/history facts within that snapshot only. Decisions
are ALLOW, DENY, NEEDS_ACTION or DEFERRED. Existing provider adapters still
own actual configuration, quote, issuance, proof and recovery. No external
requests or money movement occur in the policy evaluator.

A local active-order condition requires status=1 and a future finite expiry
or the established zero unlimited-time sentinel. Disabled, negative and
expired records do not qualify. This classification is not a live provider
entitlement check.

## Exact meanings of dates and counts

The five history dimensions count one original confirmed wallet recharge or completed service command. Retained successful unbound payment rows remain historical evidence. Current checkout rows use the following original invoice types:

| Criterion | Matching `pays.type` |
|---|---|
| Initial purchase | `BUY_SUB` |
| Renewal | `RENEW_ACCOUNT` |
| Volume extension | `INCREASE_VOLUME_*` |
| Time extension | `INCREASE_DAY_*` |
| Wallet recharge | `INCREASE_WALLET` |

Only `paid`, `approved`, `auto_cart_approved` and `paid_with_wallet`
count. Pending, declined, review, unresolved and processing states do not.
A bulk invoice does not become multiple purchases based on the quantity of
subscriptions. For a current linked checkout, a terminal receipt alone is not successful service history: its original matching service operation must be completed. Automatic renewal counts a completed original automatic-renewal service operation without a synthetic invoice; refused, funded-only and cancelled operations do not count. Its original creation time is the request-time anchor. A partially fulfilled BUY resolved with retained accounts counts as one original purchase. The historical `pays.request_date` is the **request creation
timestamp** and must not be called payment settlement or service delivery.
Original `users.date` is Unix registration time as a string.

Evaluation uses current rolling Unix seconds: `days*86400`. For a
**positive-days window**, a request timestamp must be positive and no later
than now; future/nonpositive timestamps are excluded. An **all-history**
`days=0` count instead relies solely on successful state/type/user identity,
including successful historical records with zero or future request timestamps.
The `buyers` and `non_buyers` customer categories use exactly this all-history
BUY_SUB success definition, preserving their original semantics; this matters
for blocking a previous buyer from incorrectly entering the non-buyer cohort.
`count>0,days=0` requires that number of all-time successes;
`count>0,days>0` requires successes recorded on the selected
**older-than or recent** side of the inclusive time cutoff; `count=0,days>0`
requires at least one corresponding successful event in that window; both zero
disabled that legacy metric. Conversion omits inactive zero/zero metrics; the
canonical editor removes a condition explicitly rather than assigning a
magic numeric value. Registration age zero was likewise inactive.
The numeric editor does not embed example thresholds.

The same completed BUY history in `ServiceHistory.php` defines discount
buyer/non-buyer audiences. Discount redemption rechecks audience and target
under the definitive owner/draft/discount transaction, not just the earlier
preview. The separate discount stored-order audience retains its existing
meaning; it is not the gateway active-entitlement category.

## Persian Telegram operator path

Owner, Manager and Operator can open the payment access editor from the
administrator menu; Support cannot. This authority is separate from
general gateway credential/availability administration.

Choose the method, then edit constraints, alternative access paths and
global requirements. The shared typed editor supports nested groups,
customer selection, amount and history values, route and phone conditions.
Explicit pause/enable, remove, preview, save and discard are distinct
actions. Removing a constraint leaves no cap from that constraint; a
canonical maximum of zero is literally zero, not an unlimited sentinel.
Customer selections use numeric IDs only, with a count and compact
summary in the editor; full selections can be browsed separately.
Numeric IDs may be added or removed in batches using whitespace or commas,
with a minus prefix for removal. Invalid input leaves the draft unchanged;
duplicate IDs are ignored and dedicated preview detail pages retain all
IDs, including currently absent users. Generated numeric display runs retain their
order in RTL; complete copied ID runs are accepted without altering identities.
Selection search stays within
the active selected-only scope. The shared condition editor explains the
meaning of each group and the input's units, scope and comparison;
mandatory conditions, alternative paths and global requirements are
distinct. Nested Back returns to the parent and preserves the page;
discard is explicit. No business eligibility or capacity limit is
introduced by presentation paging. Read-only policy testing uses a selected actor, amount and route
and never creates a payment or service obligation. The test accepts a
nonnegative amount, including zero to inspect exact numeric boundaries;
this does not authorize or simulate real checkout admission. It shows saved and
proposed overall results separately from each condition's own result,
including unknown facts, using the same policy evaluator. Disabled paths
are shown but do not count toward eligibility.

Saving requires a current preview and an authenticated private source,
current role, owned editor step, token and exact prompt identity. The
acknowledged Telegram message is bound using an exact temporary-state CAS,
including an edit to the same message. A rejected or uncertain delivery
does not authorize typed input or Save under an unseen form. A verified
callback from the exact current token on the bot-owned keyboard can recover
the prompt (including an acknowledged-lost replacement ID). A later
operator input or verified old button can refresh the known card without
consuming the input or sending a duplicate form; successful refresh fences
earlier updates. Home/Cancel remains available; stale callbacks cannot commit
abandoned drafts. The existing named settings writer and actor row
locks serialize writes. Independent methods are preserved; disjoint
section edits can rebase only with a new preview. Overlapping changes
require explicit discard or a new draft; stale values never overwrite the
current setting. The final document is validated and unrelated JSON fields
are preserved.

## Actionable own-contact proof

The registered phone requirement supports `mobile` (own Telegram Contact,
international-format number) and `iran_mobile` (+98 and ten-digit national
number). It is not SIM ownership, OTP or KYC. A requirement can be paused
without deleting its expression. Global exemptions are ANY alternatives
inside that requirement, not bypasses of the method's access paths or
mandatory conditions.

A feasible unproven path may be offered with the existing verification
marker. Its editor binds actor, original draft, selected method/network,
quote and policy fingerprints. Valid own Contact records canonical number,
actual provenance and time; it does not issue an invoice, fund an
operation or debit Wallet. The customer returns to the original selection
and current admission is re-evaluated. Changed draft/policy refreshes the
selector. Profile numbers without trusted provenance are not proof.

New admission checks current policy, including direct hosted requests.
Already admitted manual/hosted invoices and wallet obligations retain
their original identity and continuation/recovery contract; later access
changes are not retroactive revocation, refunds or evidence deletion.
Unissued historical hosted drafts do not acquire a new issuance executor.
Historical actual outstanding exceptions are an operator cutover concern.

The separate reviewed phone-column migration is defined by
`tools/phone_286_schema_plan.py` and tested by
`tools/test_phone_assurance_migration.py`. It preserves existing numbers
without inventing verification provenance. See the settings conversion
below for the subsequent canonical policy migration.

## Extension and verification

Register method capabilities and presentation metadata in
`ReceiptMethods.php`; its actual adapter supplies configuration, invoice
and proof behavior. A registration declares its immutable `policy_since`
roster revision and explicit `policy_default` (everyone/nobody). For a new
method, advance the roster revision; do not edit older introduction
revisions. The eight initial methods are revision 1. A previous document
must contain exactly its historical roster with valid policies before any
later method receives its source default. An incomplete current revision,
unknown revision or unexpected key remains invalid. A new method still
needs its availability flag and actual configured adapter; registry
expansion does not toggle it on. Expansion is read-only until explicit
policy Save or an operator preview/apply of the evolved document. Removal
or a change to historical method identity requires a separately designed
migration, not silent key loss. Compact phone choices use source-registered
unique alphanumeric tags (the existing `back` action is reserved). Register typed leaves in `PaymentPolicyFacts.php` with
validation, evaluation and editor metadata. Generic expression evaluation
and editor navigation need no method-specific or leaf-specific changes.
A new actionable proof also needs an actual supported customer transport
before it can be offered. Unknown executable definitions cannot be loaded
from the settings document.

The isolated checks cover typed composition, original-source differential
evaluation, migration/recovery, current editor and customer admission.
See [CI validation](CI-VALIDATION.md); a synthetic test is not installed
acceptance.

## One-time conversion to composed payment policies (Issue #296)

The composed payment-policy runtime uses `gatewayPaymentPolicies` in the existing
`BOT_STATES` settings row. Conversion removes the six old policy keys only;
unrelated settings, provider flags, receipts, Wallet entries, admitted
operations, and actual phone identity/provenance are not converted or deleted.
This is a settings migration, not the historical phone-column migration.

### Operator procedure

Use the exact reviewed source checkout (including `tools/`), not an extracted
runtime ZIP. Run the following only for an explicitly authorized target. The
preview uses a read-only transaction and reports method/path counts, exact
before/after SHA-256 hashes and encoded capacity/size, never the settings
document or customer IDs. The CLI reads `ACHBOT_MIGRATION_DB_NAME`,
`ACHBOT_MIGRATION_DB_USER`, `ACHBOT_MIGRATION_DB_PASSWORD` and optional
`ACHBOT_MIGRATION_DB_SOCKET` from the operator's private environment; use
the installation host's local database/socket, and keep credentials out of
command arguments, shell history, shared logs and reports.

```sh
php tools/payment_policy_migrate.php preview
```

A BLOCK result is not a partial conversion: resolve the ambiguous/malformed
setting from original evidence and review any necessary mapping. No silent
default-open repair or schema change is performed. A PASS is a proposed
conversion, not authorization to apply or proof of production readiness.
Before actual cutover:

1. Inventory real outstanding/uncertain payment and service obligations using
   anonymized counts and status. Keep the financial evidence; resolve actual
   historical Hosted exceptions under separate Owner authority.
2. Verify a recoverable private snapshot of the exact previous code and
   settings row (including whether the row existed, its ID and original raw
   bytes), and preserve the installed/release record. Fence *all* application,
   scheduler and direct SQL writers for the cutover.
3. Repeat the preview in the fenced target. Confirm target identity, source
   revision, before/after hashes, encoded capacity and migration approval.
   Apply using the two exact hashes from that preview:

```sh
php tools/payment_policy_migrate.php apply BEFORE_SHA256 AFTER_SHA256
```

The named settings writer lock and exact-row transaction coordinate the
application writer; they do not fence an independent SQL client. Apply
recalculates the conversion under lock, compares both hashes, writes the
canonical document and verifies raw readback before commit. A stale preview
is rejected. A second preview of an already converted document has identical
before/after hashes; apply is then a no-op. A reported uncertain commit must
be reconciled by read-only inspection before any repeat attempt. Keep the
writer fence until the separately authorized runtime deployment and acceptance
checks have succeeded.

For recovery before any subsequent policy edits or other incompatible
changes, re-establish the fence, confirm the actual stored document matches
the expected after-hash and verify the snapshot. Restore the exact prior
settings row (including absence, if applicable) and matching code as a
coordinated operation, then verify the raw before-hash and runtime readiness
before reopening traffic. Never restore the entire database over later
financial activity just to reverse a settings conversion. If advanced
policies were edited, the new configuration may not be representable in
the old format: preserve it and all admitted obligations, and obtain an
explicit recovery/roll-forward decision rather than silently down-converting.
