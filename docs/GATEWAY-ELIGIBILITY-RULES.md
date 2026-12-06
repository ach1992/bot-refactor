# Dynamic gateway and customer-category eligibility

Current Wallet-first contract for configuring and evaluating payment-method
access. See [readiness preflight](PAYMENT-READINESS-PREFLIGHT.md) before
authorizing installed tests.

## Scope and data model

Registered payment methods share `achbotCheckoutMethodAllowedLocked()` in
`src/Finance/CheckoutAdmission.php` for the original checkout amount and
`achbotPayUxAudienceAllowedInState()` for current audience and enable flags. The feature uses existing
`setting.type=BOT_STATES`, `users`, `pays` and `orders_list` rows and
existing indexed reads; **no new table, migration, provider network call or
historical backfill** for gateway eligibility itself. The independent phone-assurance feature below has its own reviewed schema transition.

- Methods: `nowpayments`, `zarinpal`, `nextpay`, `bank_transfer`,
  `gift_card`, `manual_usdt`, `manual_trx` and `wallet`.
- Categories: `all`, `agents`, `non_agents` (everyone without
  `is_agent=1`), `buyers`, `non_buyers`, `has_active_order`,
  `no_active_order`. The old `off` mode means **no one** rather than a
  matching user category, so an explicitly empty method rule array or
  all-disabled rules deny everyone.
- A method can have one rule per category; multiple enabled category rules
  are OR. Each rule always requires matching its named user category. The
  «اعمال همزمان قوانین» toggle controls the conditions within that
  category: ON means AND (all active age/history criteria), OFF means OR
  (at least one active criterion). With no configured age/history criteria,
  category-only behavior is unchanged. Existing policies without match_all
  default to ON/AND, preserving prior eligibility; the optional boolean
  match_all persists per category when toggled. Unknown transaction reads
  and invalid user identity fail closed in either mode.
- Optional BOT_STATES.gatewayRuleExemptUsers stores a strict per-method map
  of positive numeric Telegram user IDs (e.g. {"bank_transfer":[123,456]}).
  An exemption bypasses only the selected method's audience/category/history
  rules. The method's real ON/OFF flag, unique current user identity and
  all financial/provider controls remain mandatory. An invalid exemption
  document denies issuance rather than silently opening access. A missing
  optional exemption key means an empty list; an explicitly present JSON
  null is invalid and is rejected in previews, final payment authorization,
  administrator pages and authenticated policy writes without advancing
  their source watermark.
- Optional `BOT_STATES.gatewayMaxAmountToman` holds independent method
  amounts, e.g. `{"bank_transfer":500000}`. Positive integral Toman values
  (including decimal strings directly edited in JSON) are inclusive.
  Optional `BOT_STATES.gatewayAmountMode` holds per-method `cap` or
  `fallback`, e.g. `{"bank_transfer":"fallback"}`. Omission defaults to
  the established `cap` behavior, so existing configured ceilings remain
  effective. Invalid explicit amounts/modes deny the affected method;
  a malformed map denies new monetary checkout rather than silently
  bypassing configured policy.
  - Cap: eligible audience (including exempt users) AND amount at or
    below the limit. Missing/null/zero amount means no monetary cap.
  - Fallback: eligible audience (including exempt users) OR a positive
    final invoice amount at or below the explicitly positive threshold.
    Missing/null/zero disables only this alternative. Eligible customers
    have no monetary ceiling in this mode. Empty/paused category rules
    or audience `off` can still admit the explicit amount alternative;
    the real method enable flag remains mandatory. Neither alternative
    rescues malformed active policy, missing/ambiguous identity, or
    other financial/provider/checkout checks. Independently satisfied
    amount eligibility does not need a category/history query.
  Both modes use the final discounted original invoice amount (bulk
  total, recharge amount, renewal or extension), not the randomized
  bank transfer amount, converted currency or individual item price.
  Zero-price service paths remain nonmonetary. Display and first admission
  use the same locked current setting; a prior admitted/issued invoice
  retains original settlement eligibility. Hosted original-link reopens
  keep their existing current audience/flag recheck, including the new
  alternative when applicable; cap mode does not reapply a newly reduced
  ceiling to a previously issued link. Scheduled automatic renewal is a
  separate no-invoice wallet service command under its existing policy,
  not method selection.
- `BOT_STATES.gatewayRules` is optional and versioned:
  `{"version":1,"methods":{"wallet":[{"category":"non_agents","enabled":true,"registration_age_days":90,"metrics":{"buy":{"count":5,"days":90,"direction":"older"},"renew":{"count":0,"days":0,"direction":"older"},"volume":{"count":0,"days":0,"direction":"older"},"time":{"count":0,"days":0,"direction":"older"},"topup":{"count":0,"days":0,"direction":"older"}}}]}}`.
  **The example numbers are not defaults or UI limits.** All count and day
  values are freely entered nonnegative integers, with overflow validation.
- If `gatewayRules` or a method key is **absent**, the existing
  `gatewayAudience` for that method remains authoritative, including explicit
  `off`. An absent/empty legacy map or an omitted method in a valid map
  retains the `all` default. A nonempty list or numeric key in the active
  legacy map is structurally invalid and denies access before defaults,
  amount alternatives or exemptions; invalid individual string-keyed values
  remain method-local. An explicit modern method rule takes precedence over
  inactive legacy policy. A modern method key with an empty list denies the
  ordinary audience. A malformed explicit
  policy, unknown category/method, duplicate category, invalid number, ambiguous
  user or failed authoritative read fails closed. A newly added rule for a
  previously `off` method requires an explicit administrator action.

A local active-order category requires status=1 and either a future finite expiry or the established zero unlimited-time sentinel. Disabled, negative and expired records do not qualify. Both legacy category settings and dynamic rules use this same local classification in preview and locked final checks; it does not replace fresh native financial/effect verification.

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
disable only that metric. Registration age zero disables the age criterion.
The numeric editor does not embed example thresholds.

The same completed BUY history in `ServiceHistory.php` defines discount
buyer/non-buyer audiences. Discount redemption rechecks audience and target
under the definitive owner/draft/discount transaction, not just the earlier
preview. The separate discount stored-order audience retains its existing
meaning; it is not the gateway active-entitlement category.

## Persian Telegram operator path

From gateway settings select **«مدیریت دسترسی به روش‌های پرداخت»**. Choose
a method (availability displayed separately), then a customer category, and
explicitly add/activate the rule. Open its registration-age, purchase, renewal,
volume, time or top-up editor. Every count and day field accepts a free
nonnegative integer via a **new signed private Telegram message**, shows the
pending value without applying it, and requires **Save**. Cancel leaves the
old rule in force; invalid input preserves the wizard for correction.
Direction buttons select older/recent, the metric-disable button clears
count/days to zero, and a category rule can be enabled/paused. Removing a
rule requires a separate signed, nonce-bound confirmation; stale/replayed
confirmations and revoked/non-admin/wrong-chat actions fail closed.

The eligibility menu appears in the main administrator menu below the
operations-attention entry, for Owner, Manager and Operator (not
Support), independently of the Manager-only general gateway/settings menu.
Each method has a monetary amount row and the adjacent «حالت مبلغ» toggle.
The default «سقف برای همه» shows «سقف مبلغ پرداخت» and «بدون محدودیت» when
unset. Toggle to «دسترسی جایگزین» to show «دسترسی جایگزین تا» and «غیرفعال»
when unset. The toggle preserves the stored numeric amount. The page
explains the current interpretation. Open the amount row, enter a
nonnegative whole Toman amount (0 clears the amount condition, not the
mode); numeric input stages it and presents the existing bound Save/Cancel
confirmation. Save commits the exact normalized value and returns to the
current method menu; Cancel preserves the old amount. The separate clear
action removes the amount under the current interpretation. Both fields
share one method-local revision: a stale amount editor, toggle or clear
cannot overwrite a changed amount or mode, but direct edits and admins
working on different methods remain independent. An invalid individual
mode can be repaired to cap via the toggle; a malformed whole map cannot
be overwritten by a per-method action. No schema migration is required. Each payment method has a single «معاف کاربر از قوانین» button immediately
before Back. It opens a signed private input for one or more positive decimal
IDs separated by whitespace or commas; prefixing IDs with - removes them
from the same method's exemption list. Duplicates are ignored, invalid batches
are rejected atomically, and editing a different method never overwrites its
existing list. Completing or cancelling an exemption edit removes the temporary
reply keyboard and returns to that same payment method's rule menu; cancelling
never changes the saved exemptions. The exemption prompt shows only the ten
most recently added persisted IDs, but its count and the effective allowlist
still include every ID. New edits preserve insertion order; historical lists
previously stored in numeric order cannot reveal their original add times.
The category editor places the «اعمال همزمان قوانین» ON/OFF
control immediately above the existing rule enabled/disabled action.

New rules persist atomically with the global gateway `update_id` watermark,
the actor's private wizard step, and other administrators' independent fields.
Wizard save compares the current field against the value seen when editing
began (field-level compare-and-set): two admins editing **different** fields
can both save, while a stale editor cannot overwrite a newer value in the
**same** field. Rule deletion similarly checks the originally previewed
rule fingerprint. Every mutable Telegram control (toggle, time direction,
condition clearing, number editor) carries an expected **rule-state token**
from the UI that actually rendered it, checked against the most recent
persisted rule under the existing writer lock. This means a later Telegram
`update_id` alone cannot authorize an old Clear/Toggle/Direction action;
both current count and days must match the preview before Clear can apply.
On conflict, the administrator gets a Persian error and the current policy
keyboard, without a write. Old unversioned controls fail closed.
The token identifies a state snapshot, not a bearer-authentication secret:
webhook validation, actor identity and current permissions still apply.
The existing named settings writer lock plus current administrator row-PK
lock prevent lost updates and cached-privilege bypass. The visible preview is only
advisory; actual authorization re-reads the persisted `BOT_STATES` with an
indexed customer/transaction current read under the existing owner/payment
locks. A global gateway OFF flag remains OFF regardless of eligibility:
NOWPayments still has separate wallet-topup and other switches; USDT and TRX
remain independently eligible under their shared manual-crypto switch.

Rule changes affect only **NEW** payment-method selection and checkout
issuance. Prior verified or uncertain paid claims, manual receipts, wallet
effects and external service states remain evidence for recovery, never
retroactively cancelled or refunded.

## Verification

The current gate covers real audience-rule evaluation, live-setting admission
boundaries, permission and stale/replay rejection. See [CI validation](CI-VALIDATION.md).
New methods register their own configuration/proof in the shared adapter
boundary; there is no second eligibility engine.


## Per-method phone assurance

The version-1 `gatewayPhoneAssurance` document in `BOT_STATES` is independent of gateway eligibility, amount limits and gateway-access exemptions. Missing method policy defaults to `off`; invalid explicit configuration is not silently treated as disabled. Modes are `off`, `mobile` (the customer's own Telegram Contact in international number format), and `iran_mobile` (the same Contact with the +98 country code and a ten-digit national number). This is a deliberately approximate country-format check, not SIM ownership, carrier verification, OTP, or KYC; no external dependency is used.

Method-specific numeric user IDs and an optional typed customer expression exempt only the phone check, never grant gateway eligibility. The administrator uses the existing gateway-settings authority and the shared audience compiler/editor. A draft condition or ID change is saved explicitly against the current policy fingerprint; the native RTL preview includes all configured IDs and scopes, with paging instead of truncation. The ID editor explicitly requests numeric
IDs in the same chat, shows add/remove examples and the current method-specific
count/list, and offers the existing temporary cancel reply keyboard during
input. A valid input produces the unsaved preview and removes the temporary
keyboard; cancelling or leaving also removes it. Nested condition Back returns
to its parent, not to policy discard; the root alone owns discard.

Only otherwise eligible methods are offered; unsatisfied methods carry the verification marker and open a private own-contact keyboard. A current editor binds the actor, payment draft, selected method/network, quote fingerprint and policy fingerprint. Valid Contact saves canonical number and actual provenance/time; it does not issue an invoice, fund an operation, or debit Wallet. The customer returns to the selected original payment action. A changed draft or policy refreshes the selector; cancellation removes the temporary keyboard. Existing profile numbers without trusted provenance are not evidence of verification; account summaries show masked numbers and customers can reconfirm or correct their own Contact.

The common first positive checkout admission evaluates current phone policy under the existing actor/payment/settings locks, including direct hosted requests. Already issued/funded obligations, recovery, settlement, zero-price and automatic renewals are not newly gated. The reviewed migration is defined by `tools/phone_286_schema_plan.py` and tested by `tools/test_phone_assurance_migration.py`; it preserves existing numbers, normalizes safe legacy formats without inventing provenance, initializes all methods off for the approved legacy-off baseline, and refuses enabled/ambiguous historical policies pending an explicit mapping. Installed migration/activation is a separate authorization.


## One-time conversion to composed payment policies (Issue #296)

The composed policy candidate uses `gatewayPaymentPolicies` in the existing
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
