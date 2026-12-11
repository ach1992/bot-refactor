# Composed payment-method access policies

The Wallet-first checkout uses a single typed policy document and a common
locked admission decision. See [readiness preflight](PAYMENT-READINESS-PREFLIGHT.md)
before authorizing installed tests.

## Scope and data model

`BOT_STATES.gatewayPaymentPolicies` is the sole persisted access policy:
initial roster version 1, with a complete `methods` map for that revision
of the source-owned checkout registry. Each method has:

- `mandatory`: named, individually enabled rules, all of which must pass.
  An empty list or all-paused rules adds no condition.
- `access`: the same named, individually enabled rule structure, evaluated
  as alternatives. At least one enabled path must pass; an empty list or
  all-paused paths denies new admission.

Each rule has a stable ID (unique within its section), name, enabled state
and expression. Both sections support nested ALL/ANY groups of the same
source-registered typed leaves: everyone/nobody, shared customer conditions,
final Toman amount, route, history count/window and actionable phone proof.
Empty groups, unknown types, invalid arguments, duplicate rule IDs,
unknown methods and incomplete method documents are invalid. Paused rules
are validated too. Values are structured data, not executable code or SQL.
The registry revision tracks method identity, not the editor format. P5
requires the two-section representation for every registered method; the
superseded three-section document is invalid and is not read or converted
by the runtime.

For example, the bank-transfer method can grant ordinary customer access
OR access for an amount at or below 750000 Toman OR access after own-contact
verification. An independently enabled mandatory phone rule still applies
to every access path. A cap is another mandatory rule. A direct match
wins over an unnecessary proof; a decisive disqualifier or an unknown
mandatory fact prevents a misleading challenge. These example amounts
are not defaults or limits.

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

The method list shows actual availability and active-access-path counts.
Opening a method displays the saved rules and availability without opening
an editor draft. Edit opens a separate unsaved draft with active/paused
counts for mandatory rules and alternative access paths. With no actual
changes, Back exits to saved detail; after a change, Discard presents an
explicit confirmation and Back preserves the working draft. Add Path and
Add Mandatory Rule request a name first, then open a transient empty ALL
condition tree. The new path is absent from the draft until its explicit
confirmation; a single completed leaf retains its ordinary simple-path
shape, while an authored multi-condition expression retains its grouping.
New rules start paused unless explicitly enabled. No implicit everyone or
nobody condition is inserted. Back abandons an unconfirmed construction
and restores the original section and page. The common typed tree controls
support nested groups, customer selection, amount/history values, route
and phone conditions. New subgroups are staged independently until a valid
explicit group confirmation; Back abandons that subgroup without changing
its parent. The embedded customer-condition guide uses the same staged
group behavior as the customer group editor. The existing ALL/ANY toggle
changes only the current group connective; intentional leaf-to-group
conversion and subgroup creation retain the initial ALL/ANY choice.
Pause/enable, rename, remove, preview, Save and discard are distinct
actions. Removing a cap rule removes that cap; zero is literally zero,
not an unlimited sentinel. Back returns to the actual preceding step or
parent and its page; read-only test results return through route and input
before leaving the test. Final policy Save still requires an explicit
validated preview.

The saved detail also provides quick numeric Telegram ID exemptions and
a selected-path ID list with search, add and remove. This edits ordinary
independent customer/users access rules, never a separate bypass or user
record. If there are multiple such paths, select one explicitly using
its access-section coordinate, status, name and membership summary; the
selected list retains every ID. A paused path requires an explicit choice
to enable the entire path or create a separate active path. The activation
choice belongs only to that Add form; Back abandons it, and Remove cannot
enable a path. Compound paths remain unchanged. Removing the last ID
ends that simple path's identity; a later Add creates an active path
rather than resurrecting a removed paused rule. Duplicate additions and
missing removals are no-ops unless a status change was explicitly chosen.
Preview compares all affected simple paths against the saved baseline,
including additions, removals, creation, deletion and status transitions.
An accepted rebase refreshes that baseline; an already-converged edit
does not require another Save. The complete delta and proposed policy are
previewed before explicit Save. An access exemption does not bypass mandatory rules,
method/route availability, identity or admission controls.

Customer selections use numeric IDs only; whitespace and commas support
batches, and the shared numeric selection editor also supports minus-prefix
removal. Invalid input leaves the draft unchanged. Full preview detail
pages retain all IDs, including currently absent users. Generated numeric
display runs preserve RTL ordering; copied ID runs preserve identities.
Search remains within the selected scope. Presentation paging introduces
no business or membership cap.

Read-only testing accepts an actor, amount and route and never creates
a payment or service obligation. A test from saved detail uses only the
saved policy; a test from a draft separately shows saved/proposed overall
decisions and individual conditions using the same evaluator. Nonnegative
amounts include zero to inspect boundaries; no real admission is simulated
or authorized. Paused rules are shown but do not count. Save and discard
return to fresh saved method detail.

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
without deleting its expression. Mandatory rule-specific exemptions are ANY alternatives inside that rule,
not bypasses of alternative access or other mandatory rules.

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
without inventing verification provenance. See the manual P5 mapping below for the current settings contract.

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

## Manual P5 settings mapping (Issue #252)

P5 supersedes the three-section representation introduced by #296. The
Owner transfers existing settings manually during a separately authorized
upgrade; there is no P5 compatibility reader, automatic converter, dual
writer, or new settings table. Do not run the historic six-key converter
on a P5-incompatible three-section document.

For **each** method in the existing roster, retain `version` and the method
key, and map the old method object as follows:

| Previous field | Current representation |
| --- | --- |
| `first_admission_constraints[i]` | Add an enabled rule to `mandatory`: assign a unique nonempty ID (for example `mandatory_constraint_1`, avoiding existing requirement IDs), a descriptive name or empty string, `enabled: true`, and the unchanged expression. |
| `global_requirements[i]` | Append to `mandatory` with the exact existing ID, name, enabled flag and expression. |
| `access` | Copy the entire ordered array unchanged, including paused paths and IDs. |

Remove both old section keys. Keep empty sections as arrays. Preserve
nested ALL/ANY connectives, integer values/units, customer IDs, proof
mode, and all availability flags. For example, an old cap expression
`{"kind":"amount","args":{"operator":"at_most","amount":750000}}`
becomes an enabled mandatory rule with that same expression; a paused
phone rule remains paused. An existing `access_exempt_users` path stays
in access. Never move an access alternative into mandatory or broaden an
exemption. Example IDs/amounts are illustrative, not a migration default.

Before any live cutover:

1. Inventory outstanding/uncertain obligations and capture the exact prior
   code, complete raw settings row (including row ID/absence), hashes and
   private recovery evidence. Preserve receipts, balances, service history,
   phone identity and provenance, admitted operations, and unrelated settings.
2. Rehearse the manual mapping in a disposable copy. Validate all method
   documents against the target registry and typed definitions, actual
   `BOT_STATES.value` column capacity in bytes, and the exact intended
   before/after policy (including paused rules and literal IDs). Compare
   decisions and proof choices at boundaries for representative actual
   actors, routes, and configurations, without performing payment. A
   definitive disqualifier in a combined policy may now take precedence over
   an unknown fact; neither is an authorization or proof challenge.
   The source-real fixture `tools/test_payment_policy.php` tests explicit
   paired mappings, original-source parity and actual setting capacity.
3. Under a separately approved cutover, fence all application, scheduler
   and direct SQL writers. Recheck exact target identity, source revision,
   original raw hash, mapped bytes and capacity. Coordinate the reviewed
   settings-only change with the matching runtime and discard any
   incompatible transient policy-edit drafts using the existing owner
   cancellation path. Read back the exact result and verify readiness and
   acceptance before reopening traffic. Do not run an automatic converter
   for the three-section format. No manual live transfer is implied by
   development or test approval.

For recovery before incompatible subsequent edits, re-establish the fence,
confirm the expected after-hash, and restore the exact prior settings row
and matching code together. Never restore the entire database over later
financial activity just to reverse settings. If policies were edited after
cutover, preserve them and all admitted obligations and obtain a separate
recovery/roll-forward decision.

## Historical six-key conversion (Issue #296)

The historical operator tool is retained for explicitly authorized
upgrades from the older six separate gateway setting keys, not for the
three-section P5 manual transfer. Its target is the sole current shape.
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
