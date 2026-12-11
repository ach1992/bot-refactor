# Server, plan and subscription lifecycle

This is the Owner-approved management and user-visible lifecycle contract
([original management decisions](https://github.com/ach1992/bot-refactor/issues/37),
[physical transfer #112](https://github.com/ach1992/bot-refactor/issues/112)).
The Wallet-first implementation ships PasarGuard only; source-owned provider
registration keeps common server/plan/account workflows extensible.

## Management

- Keep the familiar unified server and plan menus. Provider-specific
  entitlement inputs come only from the selected adapter. Validate actual
  read-only Native capability before admitting new supported offerings.
  Server/plan wizards are actor-isolated and revision-bound; cancel/back
  recover the current flow. Group selection, deselection and pagination
  edit the existing bot message; fresh typed input gets the next prompt.
- Preserve incoming administrator-authored Telegram messages (including
  passwords/keys, invalid input, cancellation text and media). Bot-authored
  menu and scheduled outgoing-message cleanup remain distinct. Keep
  credentials out of feedback and general logs.
- Mutation checks current unique actor, role, owned draft and actual
  target under lock; stale or previous-flow callbacks cannot overwrite a
  newer draft. A fresh cancel from an older revision of the same flow
  closes that flow, not a different nonce. Server deletion is not an
  authorization to overwrite a conflicting financial/wizard step.
- Confirmed server removal can retain dependent historical records. Do
  not invent a compatibility route, reassign capacity or recreate removed
  server data. Categories referenced by any plan, including inactive
  plans, cannot be deleted.
- Plan creation and edit retain the existing stages. Bare positive
  integers retain their GB/day meaning; explicit MB (binary MiB) and hours
  permit small plans, with Persian/Arabic digits supported. Display exact
  readable units rather than rounded fractional GB/day. See the shared
  [native-unit codec](WALLET-FIRST-ARCHITECTURE.md#original-service-operations);
  other purchase inputs and unlimited policies are unchanged.
- Physical Panel Groups, linked-reference transfer and verified plan
  assignment follow [physical service transfer and plan access](#physical-service-transfer-and-plan-access).

## Physical service transfer and plan access

Current Wallet-first service-management contract. Physical Panel Groups
are administrator declarations, not Native access Groups or ownership
proof. The shared [architecture](WALLET-FIRST-ARCHITECTURE.md) owns paid
operation and physical-account conflict rules.

### Transfer administrator workflow

- An authorized administrator assigns, reassigns or clears a logical
  server's physical Panel Group through the current settings. Assignment
  validates the group, supported server and actor, and changes only
  `server_info.panel_group_id`. It does not change orders, plans, financial
  records, provider credentials or Native accounts. Existing work and
  different API URLs/keys do not by themselves forbid declaring a group.
  The administrator is responsible for the declaration; each later
  consumer still verifies actual physical identity and authority.
- Transfer remains available in administrator order details, including a
  clear no-destination state. Only a verified same-physical-panel target
  is eligible. Reassign every active local reference to that exact
  subscription; clear old plan references and disable automatic renewal
  consent on resulting planless orders. No Native move, clone or delete.
- Selecting an active destination plan applies its actual Native Group
  set once, then synchronizes the plan/server of every active linked order.
  If verified access is already identical, commit local selection without
  a PUT. Neither path is a purchase, reset, extension or new debit.
- A confirmed hard-delete of server/plan data retains historical evidence
  as defined by current management rules. A later authorized compensation
  restores original inventory only if the original server exists.

### Ownership and recovery

The common physical-account lease and durable Native/service/plan intent
serialize conflicting service work, import attachment and deletion. Funded
or unresolved Native work must reach completion or authorized resolution
before a conflicting transfer/plan change. Unfunded receipts do not own
Native. Successful subject changes supersede only affected current
unfunded drafts/operations; retain submitted proof, original monetary
evidence and unrelated requests. A subsequent verified receipt credits
Wallet and never executes the superseded service.

Prepared journals have no possible Native dispatch. Commit the dispatch
journal and Native mutation fence together at the last reversible pre-PUT
boundary. Abandoned pre-write preparations may be cancelled under the
lease while preserving evidence; an ambiguous PUT retains the original
hold. An explicitly authorized correction uses the original target;
a failed preflight cannot consume the correction. Authenticate requests
with current credentials, including rotation during recovery. The sealed
intent binds stable physical connection/endpoint, account and desired
Groups, not a replaceable API key. A fresh write requires a currently
eligible plan; verified already-applied readback can finalize even if the
plan is no longer offered.

Readback and local finalization must verify all current original references
and the matching Native incarnation before the common transaction commits.
Never mark a journal settled based on a partial or untrusted response.
Missing current schema or incompatible state requires evidence-based
diagnosis, not an old migration or a synthetic success.

### Transfer verification

Use the [fresh schema](FRESH-INSTALL.md), [Native API contract](PASARGUARD-CONTRACT.md)
and [CI validation](CI-VALIDATION.md). The [installed acceptance #183](https://github.com/ach1992/bot-refactor/issues/183)
owns separately authorized operator/provider validation.

## Import and subscription views

Keep the supplied-link → preview → confirm → local order journey. A
customer or authorized administrator-selected recipient can add a verified
existing subscription; independent customer references to the same
physical account are allowed. Do not allow a second active registration
for the same recipient and exact physical incarnation, including after
logical transfer. A supplied URL/token is not proof by itself; see
[Native import proof](PASARGUARD-CONTRACT.md). No extra user step, proxy
rewrite, account creation, payment or capacity reservation.

Record actual remote incarnation, authentic import/adoption evidence,
zero paid amount, planless reference and automatic renewal off. Native
NULL expiry maps to the local zero sentinel; the Native observation stays
NULL. Later permitted plan selection, link refresh, regeneration and
deletion do not require a fabricated initial plan. A verified import
does not acquire trial eligibility or reserved capacity.

Use one fresh normalized Native observation per page for status, usage
and expiry; no cross-request cache or stale local fallback authorizes
payments or actions. Known unlimited quota/time is «نامحدود»; unknown
or malformed evidence is not unlimited, and finite zero remaining quota
is not unknown. Tehran Jalali dates retain ASCII digits. Display native
subscription/config bytes exactly; see [presentation](SUBSCRIPTION-PRESENTATION.md).

A previously fulfilled commercial subscription remains a commercial
subject after changing its current plan, price or representative role.
In addition to current completed BUY journal lines and verified imported/
migrated origins, retain the pre-Wallet-first paid CREATE relationship:
an exact linked local order/Native account, a recorded CREATE ordinal,
and its own settled original BUY_SUB row with the same original owner,
plan and target. NULL source_kind alone is not a purchase; inconsistent,
unsettled, trial and foreign evidence must not grant it. This is read-only
origin validation of an existing entitlement, never execution or replay of
a historical purchase, fabricated adoption, or financial migration.

The existing selected finite-day plan may have unlimited volume (zero).
Manual renewal, automatic consent/renewal and eligible time extensions
share that plan rule. Actual Native entitlement controls add-on admission;
zero-volume new catalogue purchase and zero incremental units remain
invalid. No volume extension is allowed against unlimited actual quota.

Planless imports can use supported management actions and a later plan
selection; new automatic renewal requires an eligible paid plan. Existing
consent remains withdrawable when a plan/global setting or provider
observation no longer permits new consent. Relative time extensions need
a supported finite baseline; volume cannot be added to unlimited total
quota. Full renewal may replace unlimited expiry with a valid finite
whole-days plan, preserving other entitlement rules.

## Scheduled lifecycle and capacity

Current quota/expiry warning thresholds are 36 hours or 0.5 GiB; automatic
renewal uses the independently configurable policy (defaults: 2 hours or 0.2 GiB)
trigger values. Genuine imported subscriptions receive normal warnings,
including while planless; true free trials retain their established silent
warning policy. Failed warning delivery does not prevent a verified expiry/
exhaustion from starting the full 10-day deletion grace. The approved
customer warning wording is three days, independent of that actual grace.
Change neither timing nor copy without Owner approval. A positive deletion deadline must be valid and after
the original order creation; unknown observations or unresolved ownership
defer. Scheduled traversal rotates deferred rows so they cannot starve
other eligible work. Never turn a notification flag into permission to
charge or delete. Administrator stage/deadline is read-only.

Automatic renewal uses one consenting funded claimant for a physical cycle,
the same service engine and current agency pricing. The actual readback,
ownership, original journal and reservation decide all effects; see
[automatic renewal](AUTOMATIC-RENEWAL-SAFETY.md) and [Native API](PASARGUARD-CONTRACT.md).
DELETE removes the actual verified remote account when permitted, not a
silent transfer/detachment. An ended PasarGuard physical account with a
matured existing deletion grace is claimed once regardless of how many
intentional local subscriber references share it. Under the physical
lease, lock and verify every current reference, retire unpaid subject work,
defer unsettled funded/provider work, and pin the exact shared set in the
original Native claim and local fences. Verify the original remote absence,
then remove all pinned local order references and stage their reports in
one transaction. An interrupted shared expiry may resume through an
authorized original reference, not silently expand the claim or convert
it to deletion of a reactivated account. Preserve financial history,
Native provenance, replay evidence and the original scheduled no-capacity-
restoration decision. Explicit manual deletion of a shared active account
retains its existing protection. Import does not reserve capacity and
cannot restore an unreserved slot. Nonpaid provisioning retains its own actor/entitlement
and capacity rules without fictitious invoices.

## Verification

The current [CI contract](CI-VALIDATION.md) covers onboarding,
provider/account identity, management permissions, stale updates, import
aliases, ownership, lifecycle, scoped plans and presentation. The [installed
acceptance work item](https://github.com/ach1992/bot-refactor/issues/183)
owns actual operator/Native/Telegram proof.
