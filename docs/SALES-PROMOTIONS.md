# Sales promotions and customer groups

The current source extends the existing discount and Wallet-first contracts
([product specification](PROJECT-SPEC.md), #252 and #236). Use the
administrative hub «فروش و بازاریابی» with coupons, campaigns, customer groups, advertising,
reports and saved drafts. Campaign, coupon, Wallet gift, recharge bonus, service-success reward and customer-group editors share the explicit-save working-draft
foundation: private working state is separate from the durable snapshot.
Only explicit save or final confirmation writes a draft. Back from a dirty
editor requires confirmation; resuming a saved draft does not replace its
stored revision until save or apply. All modes use the same actor-bound draft owner.
The compact commercial editor shows the effective benefit, conditions,
schedule and primary actions first. Conditions, timing/allowances and
advanced settings are grouped; all previously supported fields remain
reachable. Unset subject/transaction conditions do not impose an additional
predicate, and a descriptive campaign association is not eligibility.
The complete approval projection retains authored terms, including large
literal copy and referenced groups, with the existing Rich paging owner.
See [commercial promotion upgrade reconciliation](SALES-CAMPAIGN-UPGRADE.md) for the
manual transition of retired eligibility and coupon scope before upgrade.
Preview captures the proposed definition and referenced group revisions;
explicit confirmation atomically applies that exact revision (or activates
a new campaign or coupon). Stale drafts and changed group revisions require a fresh
preview; an altered original target requires a new draft based on the current
target. Discard removes the uncommitted draft record after confirmation. Save and exit keeps it available for later; navigating within the editor does not discard it. Completion
receipts retain the result identity and prevent duplicate application.
An active or scheduled campaign can be paused, resumed within its existing
window, ended permanently and archived. Archive retains rule identities,
original operations, reservations and adjustment evidence. Editing or
pausing is never a modification of an issued invoice or funded service.

## Configure a campaign

Campaign drafts can contain ordered, optional message stages. The same
advertising composer owns content, audience, purpose and tracking; the
campaign stage editor adds exact dates or signed offsets from campaign
start/end and an admission grace period. A reminder can reference an
earlier stage's acknowledged delivery and require no historical consumption
of this campaign. Holds do not count as consumption, while restored uses
still count as historical consumption. Optional conditions independently
test no successful selected service operation since the actual Telegram ACK
and current customer membership/capacity for this campaign (not a checkout
quote or a reservation). The reminder uses the same verified original
operation identity, quote, funding and resolution evidence as commercial
success history, including manual and automatic renewal. Compare the
original successful_at_us to the retained actual ACK; same-second ordering
is unknown. A verified legacy full success without an exact instant can
only be ordered by strict admission/terminal-record bounds, never by
treating updated_at as the success instant. Unbound paid-looking receipts,
invalid evidence and unresolved funded operations are unknown; confirmed
partial retention, refunds, cancellation and unfunded drafts are not full
successes. Compacted missing ACK evidence is not known zero. Conditions
use the shared tree; unknown evidence does not establish a positive match.

Private preview and saving never enqueue customer messages. Final campaign
confirmation materializes linked automation templates in the same transaction;
the native automation scheduler admits a one-shot occurrence and freezes its
audience using the actual prerequisite occurrence, not the template ID.
A stage can wait for a prerequisite until its grace expires. Editing an
unadmitted stage's grace or prerequisite condition reconciles its pending
evaluation with the revised window; the original occurrence slot and pause
state are preserved. Manual campaign
pause gates future admissions; permanent end stops future stages. Natural
commercial expiry alone does not stop a separately scheduled post-end message.
The campaign timeline distinguishes admission and delivery progress from
complete, partial or unknown delivery using the native outcome projection,
including compacted aggregates. It links to native automation details.
Preview shows
Tehran resolved dates (estimates for activation-relative anchors), elapsed
dates and after-expiry offer warnings without adding an admission restriction.
Cleanup preview identifies dependent future stages and their affected
occurrence IDs, with paging; the existing manual and automatic cleanup
policy is unchanged. Copy-as-new selects stages (all selected initially),
remaps included keys and flags omitted prerequisites for explicit review,
without copying occurrence or financial history. Copy source confirmation
includes the stage definition revisions. Independent condition automations
retain known start-on-activation intent in their reviewed template and
occurrence timing projection; legacy resolved dates are not guessed.

The additive schema transition from v0.18.3 preserves the existing
automation rows and adds nullable campaign association fields. The predecessor
does not understand linked-stage snapshots, so automatic source rollback
after this transition is not supported.

The campaign detail action «کپی به پیش‌نویس جدید» opens a fresh, actor-private
working definition using the existing campaign editor. No source rule, live
quota, redemption, reservation or activation is changed. Authored benefits,
customer copy, target and group references remain editable and are revalidated
before confirmation. New campaign authoring retains the original configured
quota and known relative scheduling intent in the campaign configuration;
subsequent consumption is not a new original limit. Legacy rows without that
provenance keep their resolved dates visible and require explicit quota entry,
not an inferred initial total from remaining capacity. Past dates are flagged.
Saving the new definition creates a draft only; final review and confirmation
use the normal activation owner.

- The administrative title is private; optional public title and description
  are displayed as literal customer copy for eligible offers. Catalogue
  previews use the same campaign calculation and batched membership/capacity
  reads without holds; custom/bulk previews are conditional until the
  actual quantity is known. Promoted checkout presents a single final
  payable amount and combined effective units from the original quote.
- Title, start and end are independent. Select now, an exact Gregorian date
  `YYYY-MM-DD HH:MM` in Asia/Tehran, a duration in hours/days, or no end as appropriate. Schedule instants
  are epoch seconds; a new rule set to start upon activation resolves its
  start and relative duration at activation, not when the draft was opened.
  Eligibility is start-inclusive, end-exclusive, without
  relying on Cron.
- Monetary benefit: choose percent or fixed Toman, then enter the value;
  optional minimum and monetary cap. Additional whole GB/days: choose
  fixed, extra percent, or total multiplier, with a separate optional cap.
  No benefit and no cap are explicit choices. Persian and Arabic digits
  are accepted for numeric entry. Fractional
  results round downward. Unsupported or overflowing grants are ineligible;
  unlimited dimensions are not converted to finite allowances.
- Optional benefit tiers: use **پلکان مزایا** in the same benefits
  editor. Choose a current metric (stage price, order quantity, purchased
  duration or purchased volume; recharge uses principal only) or a retained
  verified activity measure. Historical bases use the shared activity form
  for completed count, quantity, sum or streak, including the existing
  period, scope, verified funding and applicable reset options. Service
  tiers can use the same subscription or the verified top-up/continuous
  consent anchor; customer-wide history is also available for recharge.
  A numerical history basis has no separate Boolean comparison. By default
  only retained verified events count. An optional candidate projects the
  qualifying proposed action (service count, quantity or streak; recharge
  count, principal sum or streak), without recording it as completed history.
  Other pending operations never contribute; unknown evidence is not zero
  or a guessed lower bound. Add/edit/delete threshold rows, and
  optionally set a highest eligible metric value. Thresholds are inclusive, strictly ascending and unique.
  Select exactly the highest reached row, never accumulate earlier rows.
  Below the first threshold or above an authored ceiling, this rule offers
  no benefit; ordinary purchase and other eligible rules remain available.
  Row money accepts fixed Toman or integer percent and an optional cap;
  service rows can also use the ordinary fixed/ratio unit grants and caps.
  The existing rule-level monetary cap remains an additional ceiling.
  Seconds/bytes use native exact thresholds, not rounded catalogue labels.
  While tiers are selected, simple benefits are inactive; clearing the
  tiers restores the editable simple configuration. Nothing is activated
  by editing a draft or viewing an example. Campaign price precedes coupon
  price, and units are based on the original purchased dimensions. The
  original quote and recharge claim pin the chosen tier, exact metric
  value and effects; admission revalidates the selected offer. Issued
  terms and verified credits are not repriced or repeated after edits.
  A historical tier uses the exact retained or candidate-inclusive value at
  quote/admission; issued terms retain the original selected value.
  Optional cadence selects one award, every N qualifying occurrences, or
  exact authored milestones. Every N and exact milestones require a
  candidate-inclusive history. An optional explicitly anchored fixed-length
  cycle intersects the selected history period; without it the identity is
  lifetime. Rolling history, edits to tier effects and pause/resume do not
  reset a reserved or earned identity. Admission reserves the stable rule,
  beneficiary, selected subject scope, cycle and milestone; completion earns
  it, while terminal unearned cancellation releases it. Ordinary rule
  capacity still follows the existing funding/restoration contract.
  Recharge earns the identity on verified original principal even if
  credit recovery remains pending. Post-success service Wallet cashback
  uses the same cadence and verified history, including the projected
  final net service debit for a spending-sum tier. Managed-subscription
  quota and optional verified-item partial-delivery rewards reuse the
  same journal. Cashback-specific progress and presets are tracked in the combined work item.
- Routes: `standard`, `custom`, `renew`, `volume`, `day`, `auto_renew`
  (automatic renewal is supported by campaign and service-success reward, not coupon); toggle each route or select all explicitly. Standard covers
  ordinary and representative single/bulk buys. A paid add-on may grant
  a fixed bonus in the other dimension when the original authenticated
  PasarGuard observation establishes finite, representable entitlements.
  Ratios apply only to purchased units. A compatible cross grant is
  sealed in the original operation, rechecked at admission, and applied
  with both absolute entitlement targets in one provider modification.
  Recovery checks both targets and never replays a partial effect blindly.
  Local finalization records both granted units in one audit and reports
  the combined result. Existing single-dimensional quotes retain their
  original evidence and behavior.
- Higher priority wins; smaller rule ID breaks ties. Exhausted or
  ineligible candidates are skipped when creating a draft. One original
  checkout consumes one use, including bulk. Remaining and per-user
  limits accept -1 for unlimited or nonnegative counts. Price caps apply
  to the entire checkout; bonuses are per acquired subscription.
- Scope: choose current server/category/plan/segment names from searchable,
  paginated lists, or explicitly select all. Dimensions combine with AND, values inside each list with OR.
  Categories are exact. Campaign and coupon customer eligibility is authored only through
  named customer groups (union/OR), or explicit all customers. Groups may
  contain nested dynamic conditions. Inline and retired classification are not accepted by commercial
  promotion admission. Other promotion modes retain
  their existing audience behavior. Selection changes remain pending until
  confirmed; Back leaves the working definition unchanged. Pagination is not a selection limit. An incomplete empty selection cannot
  activate a policy and is never silently widened to all. Current target and group identities
  are checked during authoring and admission.
- Combination defaults off. Both the selected automatic campaign and
  entered coupon must permit stacking. Existing coupons retain their
  monetary rules and original standard/custom/renew routes until edited;
  select other routes explicitly to enable them. The shared coupon
  editor uses the shared monetary, volume and time effects, including a
  zero monetary amount when actual positive units are granted. Optional
  coupon public title and description render only after a valid applied
  coupon in the existing checkout summary; they do not advertise a code
  in browsing, expose the private title, or affect price or eligibility. Coupon
  auto-renewal is not part of this contract. New coupon creation opens
  the shared commercial working editor with code entry. The code is immutable
  after creation; code/title search and the separate coupon draft list use the
  same durable draft owner. Confirming the exact preview creates the coupon
  once under the case-insensitive code lease; explicit save keeps a draft only.
  Retired wizard, direct-edit callbacks and legacy eligibility/target execution
  are removed. Reconcile old live rule data and discard affected pre-upgrade
  open legacy coupon drafts during the authorized migration; follow the
  [upgrade runbook](SALES-CAMPAIGN-UPGRADE.md). Missing canonical
  configuration is not an implicit all-customers rule.
  Unrelated edits preserve the actual expiry and financial evidence.
  Remaining allowance uses the original adjustment journal and must not
  overwrite concurrent consumption or reserved capacity.

The preview captures the definition and named-segment revisions once for
its estimated audience and activation token. Activation revalidates those
revisions; membership may change without changing the definition.
Approval and saved-rule previews project the full captured typed audience,
including nested ALL/ANY groups, named segment definitions, all selected
target IDs and literal names (or the missing-ID label), complete policy
fields and the same count/sample. Read-only inspection retains selected
unavailable references and any known names. An incomplete named-group
definition has no audience estimate; a missing or inactive commercial
target or unresolved group suppresses approval/Enable under the existing
validation contract. Historical/absent predicate identities remain valid
where the compiler already accepts them. Zero/omitted activity windows
mean all history, with activity counts distinct from granted units and
subscription expiry expressed in future days. Native Rich blocks page long content
without truncating it. Saved campaign detail uses native fact tables for
identity, lifecycle and bounded policy values, with literal text and full
reference/condition pages for long details. A malformed policy retains its
known identity, status, stored quota and correction controls in native Rich
presentation without inventing a valid projection. The live countdown is
observation-only, not part of the approval or paging identity.
Navigation retains the captured count and checks
the reconstructed projection fingerprint and existing action identity;
a changed definition, label, sample or action requires a new preview.
Selected customer references use numeric IDs only, including IDs whose
customer rows are absent. A name or username change alone does not
invalidate a numeric-ID projection. The summary shows the selection count
and the last ten IDs in stored order; complete IDs remain available in
dedicated preview detail pages and are included in the fingerprint.
The existing activation/apply token remains the business revision gate,
and an operator need not visit every page. Existing-rule previews also show
only changed fields with their saved and proposed values before the full
proposal. Unchanged live allowance is not a draft change. Redundant
unrestricted legacy controls are omitted; actual legacy restrictions
remain visible and explicitly clearable. Compact editor buttons still
use display-only excerpts. No new stored preview copy or usage cap.
Where an applicable paid commercial catalogue plan is available, it displays a
one-item non-agent sample; for custom/add-on or absent compatible plan,
it uses a clearly labelled arithmetic example. A preview is not a promise
of individual eligibility, Native availability, capacity or delivery.
Actual checkout calculates the base/agency amount, campaign savings and
then any allowed coupon on the campaign-adjusted price. Both rules calculate
unit grants on the original purchased dimensions, not on each other's
grants. Validate the combined total against the actual intrinsic limits.
A zero monetary saving alone never consumes a use; a positive actual unit
grant is sufficient. Changing/removing a coupon recalculates the effective
units without retaining an earlier grant. The displayed quote is sealed
and revalidated at first admission, including the current effective base
amount calculated by the same standard/custom/agency/managed pricing policy
and current scope, rule revisions, audience, time and capacity. A changed
amount denies admission; no silent substitution or repricing.
A zero-price legitimate commercial confirmation does not create a fake
debit. Wallet recharge, trials, manual grants and unrelated operations
are not automatically promoted.

## Target subscription and transaction conditions

Campaigns and coupons can independently compose named customer groups,
the exact subscription subject and the proposed transaction. The same
condition tree supports AND, OR and NOT. In the optional subscription and
transaction sections, the shared editor renders the typed values rather
than a different eligibility engine. Their advanced structured input is
the canonical JSON tree (not the customer-audience text grammar).

`subject_conditions` includes ended/before-end, time/volume unlimited,
remaining seconds/bytes, remaining time/volume percentage, current
auto-renew opt-in, uninterrupted consent duration and consent since an
explicit instant. `transaction_conditions` includes quantity, original
stage price in toman and finite original purchased seconds/bytes (before
unit gifts). Numeric leaves use the existing at-least, at-most, exactly
and between operators; the same optional negation preserves UNKNOWN.
The Boolean leaves have an explicit true/false value. Transaction scope
is the particular proposed purchase or managed action, never the
customer's unrelated orders. These rules share the actual quote,
coupon and first-admission evaluation, including the existing price
stages and immutable original quote. A selected benefit that becomes
invalid before admission requires reconfirmation, not silent repricing.

Transaction method and incoming network predicates use the existing method
registry. For a service with method-dependent benefits the draft freezes
a separate campaign/coupon alternative per registered choice, with the
original base price and units. The existing selector shows each available
choice's actual price and additional units; payment availability and phone
policy are evaluated at that price. Choosing, changing or removing a coupon
preserves nonqualifying ordinary alternatives. No unchosen offer reserves
allowance. First admission locks and revalidates the selected alternative,
seals the method/network, amount and unit grants in the original operation,
and creates only the actual selected receipt or internal Wallet debit.
A stale chosen offer requires reconfirmation; issued receipts retain their
original terms. A zero-price service uses the existing free confirmation,
never a zero-value external receipt or a claim of external payment.
Automatic renewal evaluates the proposed Wallet method. Unknown hosted
incoming networks never satisfy network-dependent eligibility.

Subject facts use the existing authenticated lifecycle and physical
identity owner. Optional Native measurements occur outside the money
transaction. The time percentage is available only from the original
verified cycle and contiguous time-extension evidence described in
[AUTOMATIC-RENEWAL-SAFETY.md](AUTOMATIC-RENEWAL-SAFETY.md).
The exact current local consent may be evaluated without Native I/O.
Bulk read-only commercial previews never fan out provider reads; missing
live evidence makes the relevant quote conditional, and the audience
count is not the number of eligible subscription/transaction combinations.
Unknown conditions do not grant an optional benefit or prohibit the
ordinary service. No new global renewal threshold or mandatory payment
is introduced.

## Native read-only commercial quote and offer simulation

The optional scenario action in «ارزیابی، پیش‌نمایش و اجرا» is available
for service campaigns, coupons and service-success rewards from their
revision-bound native preview. Enter an actual customer and relevant local
plan/order/offer, quantity or custom units, with an optional payment choice
and explicit coupon. Ordinary and prospective observations compare the
existing payable amount, per-item effective units, conditional reward and
payment-method evidence. Results identify the selected local request and
distinguish add-on increments from a subscription's total entitlement;
unlimited renewal volume is not displayed as zero. Coupon outcomes are
shown without exposing the entered code, and conditional candidates are
not represented as definite applications. Missing live or historical facts
remain unknown; a conditional price is not a payable promise. Wallet
sufficiency and additional phone actions are displayed as such. Returning
to confirmation revalidates the original preview. A stale preview returns
to the working editor (or saved detail for a resume approval), invalidates
the old approval, and requires a fresh preview. Evaluation changes only private conversation navigation, not
saved drafts, allowance, rule state, service or Wallet balances.
Wallet gift and recharge rules continue to use their own amount/principal
and approval workflows; a service quotation is not a simulation of Wallet
credit.

The trusted application adapter can import
`src/Finance/CommercialQuote.php`. It exposes the following PHP read
contract; this is not a public HTTP endpoint, an admission token, a new
database or a separate pricing service. The caller supplies an authorized
bot-instance connection and its trusted primary administrator identity.
The normal checkout keeps ownership of all writes, reservation and
admission-time validation. There is no separate commercial HTTP or CLI
pricing contract in this repository: the existing payment API reconciles
receipts, and the existing CLI manages updates or storage migration. Future
trusted adapters consume this same read contract rather than a second engine.

- `achbotCommercialQuoteRead($db, $primary, $request, $scenario = null,
  $configuration = null)` returns one observed quote.
- `achbotCommercialQuoteVisit($db, $primary, $requests, $visit,
  $scenario = null, $configuration = null)` streams an iterable of
  requests to a callback and returns counts. It shares one consistent
  read-only SQL snapshot and the active campaign and reward lookups, reuses immutable
  observed campaign definitions, ordering, hold totals and normalized
  payment configuration within the snapshot. Internal work pages share
  native audience selection, unique owner reads, indexed allowance
  aggregation and matching plan lookups. Explicit coupon lookup and
  shared-code owner facts are reused only within the work page, retaining
  the Native code collation and ambiguity behavior. Each customer retains its own
  eligibility, price, capacity and payment evidence; repeated requests
  are returned in their original order. Page observations are released
  as the stream advances. An existing caller-owned transaction must
  already be a consistent read-only snapshot. The visitor may buffer an
  internal page of requests; it does not impose a record count limit or
  retain the results. A failing input iterator preserves the produced
  prefix and propagates the failure rather than returning a complete
  summary. The caller owns external
  delivery, authorization, pagination, deduplication and batch failure
  handling. Optional configuration is trusted local configuration, never
  a client-supplied credential; missing hosted evidence stays unknown.
- The observation creates no pay row, draft, invoice, order, operation,
  allowance hold, wallet movement or promotion rule. It does not call
  PasarGuard, Telegram or payment providers, even for add-ons and automatic
  renewal. No simulated ID is usable in a real checkout.

Example request (illustrative identities):

```json
{"customer_id":1001,"route":"standard","plan_id":7,"quantity":3,"purchase_mode":"much"}
```

Every request has the customer numeric ID and route. Standard uses an
actual saleable plan, optional exact server/category selectors, quantity
(default 1) and purchase mode (`none`, `one`, `much`; default
`much` for bulk, otherwise `none`). Custom additionally needs whole
positive `days` and `volume` in GB, and uses its native single-purchase
mode and configured rates. Renewal and automatic renewal use the
customer-owned `order_id`; the `day` and `volume` routes also need
the exact configured `offer_id`. `coupon_code` is optional and
explicit; the engine never silently searches for the best coupon and
automatic renewal cannot apply one. An optional proposed
`payment` object has the registry `method` and explicit `network`
(string or null), for example `{"method":"manual_usdt","network":"TRC20"}`.
Without that choice, method-dependent offers remain conditional when they
can change the outcome. With it, the same rule evaluation selects the
choice-specific price/units and reports `payment.selected` and
`payment.selected_availability`; this never proves actual settlement.
Automatic renewal accepts only its internal Wallet choice.

The response includes `observed_at`, `evaluated_at`, `ordinary`
and optionally `prospective`. Each result distinguishes:

- `qualified`: the price and benefits are known from current local
  source facts. This does not grant admission or prove payment/provider
  availability.
- `conditional`: a stated scenario or unavailable condition prevents
  an unconditional conclusion. `final_price_toman` is null when a
  missing fact can change the payable amount or units; a separately
  labeled `conditional_price_toman` is an illustrative candidate, not
  the final checkout price. Known local prices can still accompany
  automatic-renewal trigger uncertainty or explicit future-policy
  assumptions.
- `ineligible` or `unavailable`: respectively a rejected local
  condition or evidence that cannot be resolved. Invalid requests and
  invalid scenario definitions raise validation errors; source storage
  failure is not converted into a negative eligibility fact. A known
  unsupported/disabled offering is distinct from missing or inconsistent
  Native identity evidence; the latter remains unavailable. A failed
  storage observation interrupts the result stream rather than completing
  it with a false negative or an invented summary.

The quote projects base after native agency pricing, final amount,
catalogue reference, selected rule and group revisions, monetary savings,
configured caps that bind the calculated grant, and observed remaining
allowance/holds. Payment-method evidence distinguishes allowance,
additional action, denial and deferral. Units include per-item purchased,
effective and bonus duration in seconds and volume in bytes; bulk totals
are exact decimal strings so large aggregate units do not overflow.
Unlimited renewal volume is represented explicitly. Conditional units
and candidate campaigns/coupons are labeled. Private coupon codes,
provider connection data and payment hashes are not returned.

For an add-on, Native resolves the selected row and local scope
precedence. A price can be known when no possible stronger scope can
change that selection, while execution remains conditional on Native
entitlement. A possibly stronger group-specific offer or unresolved
cross-dimensional benefit makes the price conditional. No fabricated
Native observation is used to qualify that price. Payment projection
carries the same price qualification. Automatic renewal reports local
price and wallet sufficiency, not whether the actual renewal cycle is due or claimable. A valid
zero-price renewal needs no debit even for a customer with existing
signed debt; positive-price renewal requires sufficient Wallet balance.
Actual checkout/admission still obtains its required authenticated evidence
and revalidates all current policies. The read contract does not require
a separate provider check by the CRM.

The service-success reward is evaluated after the selected campaign and
explicit coupon, on the final candidate net debit and original purchased
units. It uses the same priority, stacking, typed history/tier, quota and
eligibility owners as Checkout. The response adds `reward`,
`reward_qualification` (`none`, `known_under_stated_terms` or
`conditional`), `rewards_considered` and `reward_conditional_reasons`.
A selected reward reports `maximum_reward_toman`, `net_debit_basis_toman`,
`delivery` (full operation or per verified item) and
`credit_status: not_earned`. This is an observed conditional benefit,
never a reservation, successful operation or Wallet credit. A missing
payment choice or target/history evidence can make reward selection
conditional without making the payable price unknown. When the price
itself is conditional, a relevant reward depending on the resulting
commercial terms also remains conditional.

A prospective campaign is supplied as an optional scenario; for example:

```json
{
  "mode": "campaign",
  "terms": {
    "title": "Illustrative proposal",
    "type": "percent",
    "amount": 30,
    "priority": 10,
    "remaining": 100,
    "limit": 1,
    "config": {"routes": ["standard"], "stack": true}
  },
  "prospective_group": {"kind": "users", "ids": [1001]}
}
```

The scenario uses the same authoring validation row and typed rule/group
owner. It may name an existing `rule_id` with optional
`expected_revision` to compare an edit against its current policy,
retaining original usage and holds. Existing coupon codes are immutable;
an ambiguous existing code remains ambiguous in the scenario, just as
in actual Checkout. New coupon scenarios use `mode: "coupon"` and a new `terms.code`,
entered explicitly in the quote request to apply. Accepted terms are the
native title, config, monetary type/amount/min/cap, schedule start/end,
priority and remaining/per-user limit. A new scenario may specify
`relative_duration` (seconds). Other terms retain their current/default
native values. `prospective_group` is an optional transient typed
definition OR-composed with the named groups; it creates no saved group.
The observation resolves its reachable saved-group definitions once.
`prospective_group_revisions` records their actual revisions (null for
unavailable dependencies); the scenario revision binds both named and
transitive prospective group evidence.
A service-success reward scenario uses `mode: "reward"` and the same native terms,
including the shared optional benefit pattern. A new campaign or reward has no persisted ID: when priorities tie, the scenario
assumes it sorts after existing rules. Optional future `evaluation_at`
uses current observed facts with hypothetical time, not a future
database snapshot or guarantee of eligibility.

Ordinary and prospective prices are independently evaluated at the same
instant with the same current inputs. `incremental_saving_toman` is null
when either final amount is unknown. `incremental_maximum_reward_toman`
compares the potential maximum rewards, not Wallet credits; it is null when
either reward selection is conditional or unavailable. Once the shared offering and
customer facts are resolved, an unavailable ordinary rule does not
prevent independent evaluation of the proposed terms, or vice versa.
A failed shared base remains unavailable or ineligible on both sides.
`offer_outcome` distinguishes an applied, displaced, ineligible, unknown
or not explicitly requested proposal, and includes eligibility evidence and binding caps. A higher
priority uncertain candidate is not misrepresented as a definitive
lower-priority winner. Stream counts count requests, not unique people;
each hypothetical request observes the same available allowance. They do
not allocate or promise collective capacity. CRM can aggregate price and
unit distributions from the stream without a second eligibility engine.

The disposable source-real regression is
`python3 tools/test_current_commercial_quote.py`, also part of the
commercial regression suite. It compares current quote output with the
real checkout, tests hypothetical rules and unknown evidence, and checks
business-table checksums using a SELECT-only source user. The CRM's
transport/discovery adapter is separately owned by its integration work.

## Build reusable audiences

Customer groups are reusable, dynamically evaluated definitions. The
group list includes creation, search, actor-private saved drafts and
archived groups. New creation prompts for a name and starts with implicit
everyone. Existing edits start from the live revision; similar-group
creation copies the saved conditions into a separate new definition.

Reusable-definition consumers use the same typed audience compiler and
execution planner.
A definition that exceeds the native prepared-statement parameter budget
(including each consumer's join, search, cursor and write parameters) is
evaluated in bounded, row-aligned pages, without limiting the configured
audience or materializing a second membership store. Ordinary definitions
retain the single-statement path. Subscription scope dimensions remain
AND-constrained on the same order; negative/expired-without-valid facts
apply to the complete existential scope. Eligible-member inspection
deduplicates numeric identities after matching the same physical row.
Broadcast recipient purpose, conditional episodes and cooldown, and
marketing-preference restoration remain separate consumer policies.
Partitioned admission writes stay in the original owning transaction;
failure rolls back all pages and their checkpoints.
Historical activity reads project only the evidence used by the selected
measure; monetary facts retain the original debit/refund proof, and
chronological measures retain ordered timestamps. Delivery history
batches selected originals and streams the three native ACK sources,
retaining one job's owner evidence at a time. Incomplete/compacted
history and conflicting delivery evidence remain UNKNOWN. All-time
promotion usage and unscoped subscription counts aggregate positive
originals at the indexed source; scoped or time-dependent observations
retain the evidence needed to distinguish UNKNOWN. Internal work pages
are not user-facing limits; definitive admission retains its source
locks and original result semantics.

Saved-group membership is a typed condition:
`{"kind":"segment_ref","segments":[12,34]}` matches ANY selected
group, with the same optional `negated: true` as other conditions.
Group authoring retains references, rejects direct/transitive cycles,
and binds previews to every reachable source revision. Archived or
missing dependencies yield UNKNOWN rather than a negative match.
Consumers resolve one consistent, compact graph of definitions and
revisions, batching sibling source reads during observation and reusing
shared subgraphs within evaluation. Definitive admission retains its
depth-first source locking order. Actual admission
uses the same evaluator under its owning transaction; admitted broadcast
snapshots and captured commercial revisions are historical evidence,
not retroactively updated memberships. The editable source definition
and resolved graph are distinct; no second membership table is needed.

- A working session belongs to the authorized actor's Telegram editor
  state. Only explicit temporary Save creates or replaces its persistent
  draft snapshot and returns to the list. Back within the editor keeps
  completed working edits. Exiting an unchanged session is direct;
  exiting with unsaved edits requires a second Back after the native
  warning. Any intervening change invalidates that confirmation. Reopening
  a saved draft uses that exact snapshot; leaving without saving keeps it
  intact. Saved-draft detail includes type and last save, resume and
  confirmed deletion of the draft alone. No new expiry or hard deletion
  of live groups. The superseded automatic-persistence editor has no
  legacy compatibility requirement; existing rows in the current domain
  format need no special adapter or migration.
- Each condition is typed and readable. The category screens offer
  customer type (including numeric identity and referral), membership
  age, wallet/net spend/successful recharge, successful buy/renew/volume/time,
  subscription status, delivered trial and conclusively abandoned purchase.
  Comparators, contextual input and all-history/rolling/custom periods
  use the existing predicate semantics. Subscription scope selects
  server/category/plan dimensions, omitted when unrestricted; dimensions
  combine with AND, identities within a dimension with OR.
- Numbered condition actions open the selected condition; individual
  type/comparator/value/period/scope edits preserve siblings and compatible
  fields. Deletion requires confirmation. Removing the last root condition
  restores implicit everyone. Nested ALL/ANY trees are staged in the
  working session and committed to the parent only on nonempty group
  confirmation. Back without confirmation leaves the original subtree
  intact. Shared commercial editors retain their existing advanced text
  editor and root-replacement behavior; the approved group flow uses the
  guided conditions editor.
- Numeric customer selection shows a count and offers add/remove/replace,
  selected-list removal, and search by numeric ID, name or username.
  Only confirmed selections update the working condition. Selected-list
  searches stay within that selection and display both the retained total
  and total matching the search. Exact absent positive IDs remain
  selectable as before; duplicate IDs are deduplicated. No customer account
  is deleted. Numeric IDs alone label customer choices. Named scope
  choices retain both reference ID and name. Pagination is not a selection
  limit, and copied numeric runs preserve exact identity in RTL text.
- Read-only membership checks use the shared evaluator; where saved and
  proposed conditions differ, both are evaluated independently against the
  same customer and local facts. The overall and per-condition outcomes
  distinguish true, false and unknown. Checking never admits an operation,
  reserves capacity, sends messages, or writes a saved draft.
- Creation and edit previews use the same compiler and a single read-only
  REPEATABLE READ snapshot. Each definition is evaluated separately in
  bounded pages, so combined parameters cannot impose a new membership
  limit. Edit shows actual differences of positively matched sets,
  not differences of counts. Unknown evidence is separate. A genuine zero
  count permits confirmation, while an unavailable count does not.
  Preview navigation retains captured counts and verifies the definition
  and named-reference projection. The eligible-customer list is read-only,
  dynamic, searchable only within matching customers, and links to the
  individual membership check. Explicit confirmation atomically applies
  the working definition through the existing draft/segment revision
  owners and completion receipt; changed target revisions are rejected.
- Saved active groups expose detail, eligible list, check, edit, copy,
  dependencies and archive. Archived groups retain read-only inspection,
  copy and restoration, without editing an archived definition. Archive
  and restore explain future effects, preserved definitions/history and
  recoverability. The confirmation paginates all named references and
  retains the existing dependency inspection and revision-bound contract.

The group working session uses the existing actor conversation field
(`users.temp`) widened to LONGTEXT so a large selection does not encounter
the former TEXT capacity. Fresh installs use the consolidated schema.
Existing instances require the separately authorized, backup-backed
review-only plan `tools/customer_group_252_schema_plan.py` before the
new runtime is installed; the plan widens the existing field and performs
no automatic business-data migration. Live group definitions, history and
other editors remain protected. No separate old group-draft migration or
adapter is required.

The shared commercial advanced text editor accepts one condition per line:
`ALL` / `ANY` begin a group and `END` closes it. `NOT` followed by
exactly one condition or subgroup and `END` inverts its result, preserving
UNKNOWN. Top-level conditions default to AND. For example:

    ALL
    age >= 30
    buy >= 1
    buy = 0 45
    ANY
    subscription valid
    wallet >= 100000
    END
    END

Available facts include everyone/agents/non_agents, explicit Telegram user
IDs, completed buy/renew/volume/time counts, top-up history, net service
spend, Wallet, registration age, trial evidence, abandoned purchases,
referrals and local subscription states. Optional days after a
history/spend condition define a rolling time window. The in-bot text
help covers these basic forms; the guided editor also exposes advanced
facts. Its structured definitions round-trip through the text editor as
`FACT ` followed by one compact JSON object per line. For example:

```text
FACT {"kind":"activity","metrics":["buy","renew"],"measure":"count","operator":"at_least","value":2,"period":{"kind":"rolling","seconds":7776000}}
NOT
FACT {"kind":"segment_ref","segments":[12,34]}
END
```

Native PHP consumers use the same typed objects (without the `FACT `
prefix) and `achbotAudienceValidate($definition, $now)` before evaluation.
The source validators in [ActivityFacts.php](../src/Customers/ActivityFacts.php),
[HistoryFacts.php](../src/Customers/HistoryFacts.php) and
[Audience.php](../src/Customers/Audience.php) own the supported fields,
comparators, and composition. Example advanced leaves include:

- `{"kind":"subscription_count","status":"valid","operator":"at_least","value":2}`
- `{"kind":"promotion_use","rules":[11],"status":"ever_consumed","operator":"at_least","value":1}`
- `{"kind":"broadcast_delivery","broadcasts":[21],"operator":"exactly","value":0}`

`activity` supports operation counts, purchased quantity (buy only),
net amounts/means, first/last request time or age, and purchase intervals.
A rolling period uses seconds; an absolute period uses inclusive Unix
seconds. Historical server/plan scope refers to the original recorded
identities; category scope uses the current category of the original plan,
not a fabricated historical category snapshot. Wallet credits are separate
from service expenditure. The existing `topup` metric retains its recorded
invoice-history meaning. Choose `credited_topup` in the same activity
editor when an actual recharge is required: only the original principal,
verified against the admitted invoice, original credit link and Wallet
journal, contributes. Its time is the actual journal credit instant (UTC),
not the invoice request date. Gifts, top-up bonuses, transfers, staff
adjustments and uncredited invoices do not contribute. A legacy paid-looking
invoice without verifiable original evidence is unknown, not a proven credit
or a proven zero. The same verified receipt source also provides
`credited_payment`: actual external credits, including direct-checkout
receipts, independently of later service completion. Internal Wallet
funding, promotional credits, and gift/transfer entries are not external
payments. A credit event and a successful service are separate facts;
do not aggregate overlapping representations as though they were two
payments. The existing activity editor supports optional `payment`
scope for `credited_topup` or `credited_payment` alone, with method and
incoming-network choices from the payment registry. Each selected set is
OR; method and network sets combine with AND. A manual receipt's network
comes from its validated original pinned intent. A hosted merchant payout
currency is not the customer's incoming chain. Unobserved network or
unverified original evidence stays UNKNOWN; a known mismatching method
excludes the event. Actual credit time and nominal credited amount retain
the existing proof semantics. A top-up rule can also combine current
principal, selected receipt method and incoming network using the shared
transaction condition tree (including nested AND/OR/NOT). The selector
advertises the reward for the actually available alternatives; a common
reward keeps the ordinary compact presentation. No allowance is held at
preview. At admission the selected alternative is re-evaluated under the
owner and rule locks, only its original reward is retained, and the
original invoice and held claim are issued atomically. Changed selected
terms require a fresh quote; unrelated choices with unchanged terms
remain available. The payment-bound reward verifies the original receipt
method/network, not a subsequently configured destination or an assumed
hosted incoming chain. Settlement/recovery uses the original principal
and held claim exactly once. These conditions do not restrict access to
payment methods. Neither credit-history measure supports service-target
scope. Direct method-specific service pricing is described above;
post-success service payout is distinct from the original price.
The same activity editor also offers verified full-original success:
`success_buy`, `success_manual_renew`, `success_auto_renew`,
`success_volume` and `success_time`. Each original service operation
contributes at most once, independently of the original receipt or message
delivery. Manual and automatic renewal can be selected separately or together.
Only full completion without administrative partial/refund resolution and
with a valid original quote, current owner and original debit binding
contributes. Zero-price successes count without a synthetic debit.
Amounts are verified net original service spending; purchase quantity is
the original full quantity. Time windows use the retained UTC full-success
instant (at the existing seconds resolution), not request, update or
message ACK time. An older complete original can prove all-time count and
amount without proving its exact success time. Unbound paid-looking legacy
receipts and contradictory originals are unknown, not successful or zero.
Known partial, refunded, cancelled and nonfinal operations are excluded.
Full-success metrics also accept a payment scope with registry methods,
incoming networks and funding origins (direct receipt, Wallet, automatic
renewal, or zero-price confirmation). The original completed checkout
must match its sealed quote and original funding proof. An external
receipt qualifies only if its verified credit actually funded that
operation; a later credit, an earlier recharge, or a receipt with an
unfunded/cancelled target does not attribute a successful service to a
gateway. Manual Wallet checkout is distinct from automatic renewal.
A zero-price success has no monetary method, even when it was confirmed
using the Wallet action. Missing or conflicting original funding proof
is unknown for scoped history, not absence. Unscoped full-success history
does not require this additional proof or load the payment joins.
Verified activity also supports consecutive-success history (`streak`) and
optional calendar filters. Choose an explicit IANA time zone, optional ISO
weekdays, and an optional half-open local time window; overnight hours
belong to the starting day, including across daylight-saving transitions.
The selected operation types, scope, and historical period define the
event stream. A proven success outside the selected payment or calendar
conditions breaks the consecutive suffix; a failed or partial operation
does not become a success. Optional maximum elapsed gap applies both
between successes and to the observation or historical period end.
Actual credit/completion instants determine ordering; equal instants use
the original durable operation identity. Missing chronological evidence
does not prove a streak. Known later breaks may resolve uncertainty from
earlier positioned events; an unpositionable possible event remains
unknown. Explicit successful reset metrics can extend the verified service
stream without counting those events: for example, an automatic-renewal
streak may explicitly reset on manual renewal. They use the same subject,
scope and period boundary; nonmatching other subscriptions are excluded.
These metrics are disjoint from the qualifying metrics, and do not turn
failed/partial/uncertain attempts into proven breaks. Ordinary counts
remain cumulative, independent of streak breaks.
The optional subscription-only `reset_on_end` policy additionally resets
the suffix to zero when the current authenticated entitlement has ended
by time or quota. A retained ended admission within the selected verified
success/reset stream resets the preceding suffix before that operation;
a successful qualifying operation can start a new suffix. Unknown end
evidence cannot prove uninterrupted history. Read-only previews without
Native evidence retain conditional terms when that uncertainty matters.
A proven current opt-out excludes all historical continuous-consent
anchors, even if an older event has no usable timestamp. This is optional
benefit eligibility, not a new renewal or purchase restriction.

Subscription conditions can also evaluate verified managed-service history
for the current owner and exact subscription. The reference scope requires
both the original local reference and the verified physical incarnation;
physical scope may include another reference to that same incarnation for
the same owner. The provider owns canonical incarnation comparison;
current credentials, labels, aliases and mutable endpoints are not identity.
Optional historical admission predicates use immutable entitlement evidence
from the successful operation (for example, renewal before expiry or quota
exhaustion). Continuous opt-in since a historical success uses the current
reference's exact consent clock; it cannot be inferred across physical
aliases. Missing evidence remains unknown. Read-only quotes perform no
Native requests, and definitive admission reuses the same activity reader
with the locked current target.

The subscription top-up continuity condition reuses verified Wallet top-up
activity. Its count, sum, interval or streak concerns the original credited
principal, filtered by the same payment, calendar and period predicates.
For each credit, compare its immutable Wallet journal posting instant to
the currently owned exact reference's uninterrupted consent interval.
An invoice created earlier does not disqualify a later credit; an uncredited
receipt, direct service funding, unrelated Wallet debit or migrated consent
observation after the credit cannot prove the condition. Opt-out/re-enable
starts a new consent interval. The normal service remains available without
the optional benefit. This condition neither reserves nor earmarks funds.

Do not select the historical and verified representation of the same
operation type in one measure; compose separate conditions if needed.
Existing history and sales reporting semantics are unchanged.
Promotion history distinguishes consumed,
ever-consumed and restored redemptions; advertising uses acknowledged
Telegram delivery, not message reading. Missing or compacted evidence
is not a proven zero. A locally date/status-valid subscription
is not a live provider-quota claim. Saved definitions have content-bound
revisions and stale edits are rejected. Existing audience meanings in
coupons, gateway eligibility and broadcasts are preserved. Group detail
lists referencing rules and draft/automation dependencies, including
campaign-linked stages with their captured and current direct/transitive
group references. Future linked stages remain future even after natural
campaign expiry; private drafts are counted once without exposing actor,
title or content. Opening an
advertising dependency preserves the group's originating list/search cursor
and dependency page in the actor's temporary navigation state, including
while editing its draft, including staged future automation edits. A
matching dependency origin takes priority over the ordinary automation-rule
return. Named advertising group choices and dependency controls preserve
the numeric reference even for duplicate or shortened titles. Advertising
opened from Sales & Marketing returns
there; the direct admin entry returns to the admin panel. Navigation does
not confer permission or change any stored business definition. Archiving retains
the definition and historical evidence but makes it unavailable for future
promotion evaluations. Restoration restores group availability without
activating paused or ended rules; automations with changed group revisions
require review. Archive and restore both use revision-bound confirmation.
Abandoned
purchase includes expired or explicitly cancelled unadmitted drafts and
issued original commercial buys conclusively closed without funding or
service effects. Waiting, uncertain, funded or delivered originals are not
abandoned. The same predicate serves individual and set-based selection.

Existing broadcast administration accepts the saved group. Preview produces
a token bound to the job, authenticated actor, content and audience
definition. Explicit confirmation revalidates those facts and freezes the
recipient identities for that job. Membership can change between preview
and confirmation, but policy or content changes require a new preview.
Definition edits or changing membership do not alter that frozen set;
dispatch rechecks operator authorization, recipient identity and current
moderation. The original queue and recipient journal atomically claim
each dispatch and retain acknowledged/rejected/unknown/skipped/deferred
outcomes. A definite Telegram 429 checkpoints the original recipient
and due time; ambiguous results never replay. Private per-recipient ACK
evidence retains the original keyboard markup for exact content edits.
When historical markup is unknown, default content editing skips those
messages. An informed operator may explicitly choose replacement markup
for unknown messages only; known markup remains unchanged. Historical
acceptance is independent of later edit/pin/delete, and an unprovable
legacy denominator remains unknown. No campaign activation automatically
sends marketing.

New broadcasts explicitly preview and confirm either promotional or
necessary service notice purpose. Promotional recipient eligibility adds
the current effective marketing preference, independently of the shared
financial audience definition. Unset preferences default to enabled; this
is not affirmative consent. Customers can withdraw at any time using
private settings or supported marketing-message opt-out buttons (forwarded
messages cannot include that button). Advertising operations can preview
and explicitly confirm restoring delivery for all users or an existing
customer segment, only where permission to contact the withdrawn recipients
has been re-established. The original customer choice remains distinct
from the restoring administrator, and a subsequent customer action clears
the restoration. The token binds the affected user identities/revisions
and segment revision; blocked/banned users are excluded. Restoration
itself creates no send or job; active approved automation uses its normal
current eligibility at future occurrences. No one-off bypass, new audience
engine or time-based override. Notify users of the changed default before
operational rollout and use marketing only where contact is permitted.
The same effective preference is checked at preview, admission and
dispatch. Essential payment/service notices remain independent.
Switching purpose requires a new matching preview and confirmation;
necessary service notices are not an advertising bypass. Already admitted
legacy jobs preserve their original identity/authorization and do not
gain retrospective marketing classification. The Package 4 cutover retires
obsolete unadmitted legacy drafts rather than migrating them into the new editor.

## Broadcasts and notifications

The same copy-to-new-draft action is available on independent dispatch and
automation details (including retained history). An automation copy takes the
current authored template and schedule; an occurrence copy takes that
occurrence's locally recorded content and configuration, not a later template
or remote message readback. It never carries delivery history, attributed
operations, previous recipients, confirmation identity or tracking tokens into
the new definition. Missing legacy audience/purpose or original scheduling
evidence remains unresolved for review; no automatic send or live rule change.
The existing actor-private composer owns editing, saving and confirmation.

The shared actor-private working composer opens without a durable draft or
dispatch. It edits title, original content, audience, purpose, delivery mode,
settings and recipient controls independently. Only explicit Save creates or
updates an open shared promotion draft, including incomplete work. Leaving a
dirty working draft requires confirmation; unsaved edits are discarded. The
same actor-owned draft appears in the broadcast and general promotion draft
browsers. Explicit deletion removes the saved row; applying a saved draft
consumes its payload in the same transaction as the admitted result.
Previously admitted jobs and historical records are not drafts.

Promotional and necessary service notices both support immediate, one-time,
repeating and condition-based delivery. Service notices never use marketing
purchase attribution; selecting service explicitly clears incompatible
tracking settings while retaining the common schedule. Marketing eligibility
and consent remain independent of financial audience criteria.

The private preview first sends the actual original content to the operator.
Only a positive identity-bound content ACK permits a separate native Rich
Message summary replying to that exact message. The summary includes the
captured audience and estimated count, purpose, mode, schedule and actual
recipient controls. The working generation and exact acknowledged summary
message bind final approval. Refresh replaces the approval only after a
positive replacement ACK. Preview never claims recipients, sends customers
messages or creates tracking evidence. Confirmation atomically admits an
immediate dispatch or registers the non-sendable automation template; each
admitted occurrence uses the existing dispatch queue and unique automation
occurrence identity.

Recipient controls support default, no buttons and ordered custom buttons.
The registered actions include buy, subscriptions, wallet, referral, URL
and an exact plan/category purchase destination. The latter uses the
existing catalogue, customer and agency purchase flow; it does not create
a separate price or checkout policy. Labels and destinations are distinct.
Native forwarded content has no custom keyboard or tracking; explicit
copy is available only for a supported, non-protected received message.
Tracking is off by default; independent entry and attribution windows default
to seven days when enabled. Preview uses ordinary links, not tracking tokens.

The root provides current dispatches, new composition, rules, dispatch history,
saved drafts and marketing preferences. Common dispatch details expose the
original purpose and mode when known, outcome evidence, retained content,
eligible management and cleanup actions, and measurable purchase reporting.
Historical content inspection projects the currently stored local body and
configured buttons, not a read of the recipient's current Telegram message.
Admission of a delivered-message Edit replaces the local body before the
worker runs; the original may no longer exist. The latest retained Edit
status and recorded outcomes describe that operation, not every remote body.
Message-management counts describe retained IDs only; queued/partial Deep
cleanup does not redefine immutable delivery totals or attribution. Audience
labels use the captured group identity and title. Rule inspection and
lifecycle/edit returns keep the originating search/list and occurrence cursor.
Preference statistics
are read-only; restoration is an independent explicit permission-bound action.

Existing active, paused or review-required rules can be opened into a working
future-definition draft without changing their effective definition. Applying
reviewed content, audience, timing and tracking updates the existing
rule/template atomically. Active rules stay active; paused or review-required
rules stay paused until resumed. Earlier admitted occurrences and eligibility
episode checkpoints remain intact. Timing changes align to future non-duplicate
slots; content-only edits preserve the due cursor. An existing rule cannot be
converted into an immediate dispatch through its future-definition editor.
Discarding an unadmitted edit does not alter the effective rule.

Dates are Gregorian with Tehran local time converted to UTC. A scheduled
rule supports once or repeating with a positive configurable interval and
configurable grace (the editor defaults to 24 hours for repetition and
five minutes of grace). Recovery admits at most the latest due occurrence
within grace, not a backlog of missed occurrences. A condition rule uses
the saved audience predicate, observed eligibility episodes, and an optional
cooldown; zero means once per observed continuous episode. Unknown evidence
does not establish a new eligible episode. The rule cursor, recipient freeze,
and episode checkpoints commit together; concurrent workers cannot admit a
duplicate occurrence. Pause prevents future occurrences, not work already
admitted. Permanent end prevents all subsequent occurrences; archive
retains rule identity and history without showing it among active rules.
Stopping an individual dispatch is a separately confirmed command and
never ends the recurrence. Occurrence history is paginated. Resume
requires a new review if the policy/actor has changed,
without resetting the rule identity or its prior occurrence/member history.
Each admission verifies current actor identity, operations permission,
definition revision and applicable marketing preference; dispatch also rechecks the
recipient and the original approving actor. This is Cron-observed eligibility,
not a continuous real-time detector.

### Optional tracked purchase entry

Supported non-forwarded advertising with a registered purchase action can include a recipient-specific opaque
purchase link, with configurable entry validity and attribution windows
(default seven days each; tracking is off until explicitly enabled).
Tracking is effective only when the dispatch actually contains a purchase
action, independently of its button label.
Forwarded messages and untracked sends have no measurable conversion rate.
Only an exact positive ACK for the actual recipient atomically records
the token hash with accepted delivery evidence. The authenticated private
entry path checks token, recipient identity, monotonic Telegram message
and event time, and expiry; it does not grant a purchase entitlement.
The first original checkout admission seals at most one advertising
association, selected from the most recent valid touch. Subsequent
funding, retries, late settlement and refunds retain that association;
unrelated later operations do not inherit an expired touch. Reports
separate accepted delivery, verified entry, admitted/funded/completed
orders, paid and zero orders, refunds and net value. Rates have explicit
denominators; unknown/unmeasurable is not zero. Attribution is observational,
not proof of causation.

## Explicit history storage management

Advertising history offers Smart (recommended) and Deep cleanup of an
individual terminal dispatch or dispatches created before the specified
Gregorian date at midnight Tehran time. Preview gives eligible jobs,
removable recipient/message rows, excluded jobs, and an approximate
allocated-space estimate (unknown if table statistics are unavailable).
Confirmation re-evaluates the same actor/mode/scope-bound plan under locks;
a stale plan requires a new preview. It commits the outcome summary and
durable per-dispatch cleanup request together, before deleting anything.
No remote messages are deleted. Legacy unknown denominators remain
unknown. Smart removes obsolete known recipient details and keeps ACK
message IDs. Deep additionally relinquishes management of removed IDs;
subsequent edit/pin/delete admission cannot falsely operate on the
incomplete set. Active dispatches, current message jobs, sending claims,
contradictory evidence and unresolved recipient rows are excluded or
retained. Wallet, order, refund and consent originals are untouched.

The existing broadcast Cron worker processes bounded transactions, each
committing deletion and progress together. A crash rolls back the
uncommitted batch; permission revocation stops remaining work and allows
a fresh authorized preview. The request history preserves actor, UTC
timestamps, mode, planned and removed row counts and terminal state.
Reports read the sealed summary rather than recount compacted rows.
Automation episode/member checkpoints and verified advertising entry and
original operation associations live independently of removable recipient
and message rows. Cleanup verifies the tracked ACK count against the
retained entry evidence and refuses inconsistent dispatches. Neither mode
deletes that evidence, including for late funding or refunds.
An independent default-OFF automatic history mode uses the same
coordinator and predicates, with explicit Deep confirmation, configurable
age and the existing interval. See [storage hygiene](CURRENT-STORAGE-HYGIENE.md#shared-maintenance-requests-and-policy)
for terminal-age evidence, request revocation and migration. No physical
file rebuild is part of ordinary cleanup.

## Reports and operational boundaries

Search campaign/group lists by literal name. The marketing report entry
separates campaigns, coupons, Wallet gifts and recharge bonuses, with an
advertising shortcut to the existing dispatch history. Per-kind report
lists include terminal and archived rules and support literal search by
name, numeric ID and (where applicable) code. Per-rule report filters
combine historical audience choices with preset or custom time windows;
route, server and plan apply only to commercial service rules. Archived
entities remain selectable.
Filter edits preserve the other choices; return to the originating
search/page from the report, retaining the selected filters when reopening
a report or selecting another rule in that list context. Optional advanced input accepts e.g.
`last=30 route=standard server=2 plan=7 audience=12` or `all`.
The time filter concerns reservation time.
Audience attribution uses the exact matching segment IDs and revisions
sealed at first admission, not present membership or all configured groups.
Use `audience=unknown` for older unattributed originals, or the supported
classification/inline/unsegmented filter. An original may match multiple
segments. Current remaining allowance, per-user limit and available
capacity refer to the whole rule, not the filtered set. Reports use the
original redemption journal, sealed service quote, matching debit/refund
ledger entries and local delivery/ACK evidence. Held, consumed, released,
restored, funded, completed, unique customer, recorded service and
acknowledged counts have distinct meanings. Historical coupon use arrays
are allowance baseline evidence, not attributed sales. Do not sum the
full order amounts across stacked rules; the same sale can appear in both
per-rule reports. Local delivery is not a current remote entitlement
check. Inconsistent evidence is counted separately. Do not infer causal
marketing uplift from the estimate or Telegram acknowledgements.

An issued original service can fund/recover after a campaign is paused or
archived. Definitive nonfunding releases a hold; verified full refund with
no retained service/no Native effect restores consumed capacity. Partial
or uncertain outcomes do not restore it.

## Wallet-only promotions

The marketing editor supports gift codes and recharge rewards as separate
rule kinds, using the common explicit-save working editor, named customer
group selector, revision-bound previews and existing financial owners.
Gift lists are code-centered, newest first, with copy/open and lifecycle
actions. Recharge lists are title-centered and sorted by descending
priority, then ascending ID; each shows its benefit and priority. Both
support literal search, pagination, dedicated drafts and archive. Creation
begins with code (gift) or name (recharge); existing gift codes are
immutable. Saved details distinguish current allowance and historical
credit evidence. Pause is explicit; reactivation requires a fresh
revision-bound preview. New eligibility uses named groups; existing
inline/legacy predicates and open drafts are retained for separately
authorized reconciliation, not silently removed or expanded. The group
selector distinguishes no named-group requirement from unrestricted
eligibility and displays any retained mandatory predicates. Unrelated
edits preserve the stored legacy expiry and schedule; an explicitly
confirmed schedule change replaces the effective cutoff using the shared
schedule representation. This is not an installed-data migration.
Gift codes share the coupon namespace, default to
one redemption per customer, and credit the existing Wallet without
manufacturing a sale, service or payment. Both credit kinds are fungible.
A recharge reward uses the original nominal amount (not a bank transfer
suffix), with either a fixed amount or a floored percentage and optional
cap, or the shared highest reached current-principal or retained verified
history tier. Historical recharge sums use the verified original credited
principal, not prior promotional credits. Only one eligible reward is
selected by priority; it is not stacked.
No-reward checkout presentation stays unchanged apart from explicitly
approved profile navigation.

Admission revalidates the displayed reward and reserves capacity for that
original payment. Retained inline saved-group conditions pin their exact
resolved graph and dependency revisions in the original Wallet promotion
fact, separately from the matched named-group attribution. Existing admitted
facts are not reconstructed from current group membership. Changed quotes
require deliberate reselection; issued terms survive subsequent policy edits. Verified principal and reward
have separate ledger sources. Definitive expiry/rejection releases the
reservation; later verified principal is credited without the expired
reward. Balance overflow retains a paid reward claim for local recovery
rather than losing it or rejecting otherwise valid principal. There is
no automatic deduction on provider refund signals. Actual external
refunds are handled by the existing authorized manual Wallet reduction
(with the existing explicit debt confirmation if needed). Preserve the
original payment and promotional history; adjustments are distinct
ledger movements. No separate refund or bonus clawback engine is needed.

The existing discount redemption journal now permits service, recharge,
or authenticated gift-message sources, preserving unique original
service identity and linking actual wallet credit. No separate balance
or allowance engine is introduced. Gift and recharge reports distinguish
verified principal, awarded and pending reward, and unique recipients.
Gift reports count successful credit-backed redemptions, not paid orders.
Current whole-rule capacity is separate from the filtered journal.
Inconsistent original evidence is unknown, not a confirmed zero-value
credit or a proven sale.

## Service-success Wallet rewards

The reward rule (`rule_mode=reward`) shares the commercial condition,
scope, schedule, priority, tier and cadence editor. It selects one
eligible reward after the original campaign/coupon price and agency
pricing are resolved. Fixed Toman and floored percentage rewards may use
an explicit cap; the financial base is the final original service debit,
not the external receipt amount or Wallet top-up. Stacking with an
immediate benefit is explicit in the reward rule. Method-bound offers
use the existing payment selector and the chosen original receipt;
a nonexistent zero-price external receipt never qualifies.

A displayed promise is not a ledger credit. Admission revalidates its
exact sealed rule revision, tier, beneficiary and scope, and reserves
the existing redemption journal entry. No claim is created for an
unselected offer. Normal funding does not consume the reward; full
verified service success earns the stable award identity. The separate
local settlement transaction verifies the original operation, exact
debit and payment binding, posts one `wallet_service_reward` movement
keyed by its original redemption, consumes allowance and stages the
existing outbox notification. A post-success credit failure or Wallet
overflow leaves the earned claim available for payment-maintenance
recovery without repeating Native service work. Unfunded cancellation,
definitive failure and nonqualifying terminal resolution release the
unearned hold. Full original success is the default. With the explicit
`reward_delivery=per_item` rule option, verified retained BUY items can
earn a reward on terminal partial resolution. The original tier and cap
remain pinned; fixed amounts multiply by the retained item count and
percentages use the exact retained allocated debit after the proven
refund. The cap and allowance apply once per original operation, not once
per item. The sealed quote preserves the maximum promise; the existing
redemption amount records the exact earned amount in the terminal
transaction. Missing or inconsistent original evidence cannot earn a
partial reward. Partial resolution does not become a full-success event
in the historical qualification stream. Actual credit is independently
recoverable after resolution, without repeating the service or refund.

An optional `subject_limit` on campaign, coupon or reward rules limits
managed renewals and extensions for each beneficiary and verified physical
subscription incarnation, independently of whole-rule and customer
allowances. Held and consumed journal entries count; released and restored
entries do not. The verified original target identity, not a mutable
subscription alias, determines the scope. Unset is unlimited, zero
disallows the scoped offer, and insufficient identity evidence is not an
empty usage history. New purchases continue to use the whole-rule and
customer allowances. This limits eligibility for the optional benefit,
not ordinary service access.

The read-only CommercialQuote reward projection uses the original selected
post-discount basis and supports hypothetical reward rules without
reserving or earning them. For a known candidate-inclusive count or streak,
`reward_progress` is an optional conditional observation with verified
count, next threshold and customer/subscription scope. It is suppressed
when required facts, capacity, award identity or the common price are
unavailable. No amount of progress guarantees a future payment or changes
a sealed quote. The existing checkout card displays a common reward even
for managed renewal or extension; method-specific promises remain beside
the original choices. A verified deferred settlement may stage one
customer outbox notice of the historical pending observation; later credit
uses its own original Wallet movement and confirmation. A deferred notice
never triggers another Native operation or a second credit. The existing
payment maintenance tick rotates pending top-up and service credits by
oldest recovery-order timestamp, initialized at claim creation (or at
migration for existing rows) and advanced on each recovery attempt. Failed
attempts remain eligible without blocking later claims or being permanently
starved by new ones. This timestamp is not financial evidence, a retry delay
or a new eligibility condition.

The shared benefit editor supports guided threshold, fixed/percentage
(or unit multiplier), cap and cycle-date/duration inputs with explicit
row/cycle confirmation, cancel and removal. The advanced compact input
uses the same typed row/cycle validation. A configured tier program owns
the effective benefit; changing a row or its ceiling is not a second
grant, and clearing the program restores the existing simple-term view.
The highest eligible tier, the final threshold and its separate monetary
cap remain distinct. Explicit cycle changes have the existing cycle
identity semantics; ordinary rule edits do not reset earned history.
Customer reward copy uses the selected rule's public title and literal
description, and progress identifies the observed metric and scope.

Editable draft presets use the same native pattern and condition tree
(e.g. order-value/quantity, cumulative spend, first purchase/top-up,
repeat or escalating same-subscription renewals, early streaks and
continuous auto-renewal). Explicit template selection pre-fills sample
routes and tiers; other fields are preserved and added subject conditions
are AND-composed. No template is an activation or financial default.
Coupon, gift, top-up and service reward rules may optionally retain
`campaign_id` as a descriptive association to an existing campaign.
It is not a second eligibility predicate and does not follow campaign
pause/end. Customer agent/non-agent, original transaction quantity,
price (including explicit zero), scope, stacking and method predicates
remain the shared configurable eligibility controls; ordinary valid
service is never restricted by the optional benefit.

Reports distinguish reserved before success, earned but pending credit,
actually credited, verified partial resolution, released and unknown
evidence. Reward report date filters use original reservation time in the
displayed Tehran time basis; current whole-rule allowance is separate
from filtered historical amounts. No automatic clawback or retroactive payout.

## Upgrade and validation

The consolidated fresh schema is canonical for new installations. For
routine updates use the next published Stable through the [Updater](UPDATER.md)
and its release-owned adjacent transition. This combined campaign, condition
and reward source declares v0.18.3 as its predecessor in
[transition.json](../update/transition.json). The updater verifies the exact
predecessor schema and stages the additive migration with the private recovery
point. The existing runtime cannot interpret the new linked-stage and award
evidence; source-only rollback is incompatible. Recover the verified matching
database/runtime pair or follow the supported forward recovery path. Do not
run the migration against a live installation outside the authorized update.

### Historical migration reference

The earlier promotion, lifecycle and coordinated v0.16.1 storage
transitions below document historical intermediate states, not current
upgrade commands or direct paths to the current schema. For a legacy
installation, establish its actual source, schema, original data and
conversion provenance and use the matching trusted intermediate release
source, following [Updater adoption](UPDATER.md#adopt-a-trusted-installation).
Never replay an earlier transition against a later or partially migrated
database or use the fresh schema to replace an existing database.

| Verified installed baseline | Applicable transition or review-only plan |
| --- | --- |
| v0.12.7 (37 tables) | `python3 tools/promotion_252_schema_plan.py`, then `python3 tools/lifecycle_281_schema_plan.py`, then `python3 tools/plan_282_schema_plan.py`, then `python3 tools/phone_286_schema_plan.py`, then `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| v0.13.0, v0.13.1 or v0.13.2 (45 tables, identical schema Git blob `84950802b91f22e805b0f477deeced587e0b5233`) | `python3 tools/promotion_252_schema_plan.py --from-qa-broadcast`, then `python3 tools/lifecycle_281_schema_plan.py`, then `python3 tools/plan_282_schema_plan.py`, then `python3 tools/phone_286_schema_plan.py`, then `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| v0.13.3 or v0.13.4 (verified post-promotion canonical schema, 45 tables) | `python3 tools/lifecycle_281_schema_plan.py`, then `python3 tools/plan_282_schema_plan.py`, then `python3 tools/phone_286_schema_plan.py`, then `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| v0.13.5 (46 tables, legacy FLOAT plan units) | `python3 tools/plan_282_schema_plan.py`, then `python3 tools/phone_286_schema_plan.py`, then `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| v0.13.6 (46 tables, native plan units, pre-phone/pre-retained-pin) | `python3 tools/phone_286_schema_plan.py`, then `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| Exact phone-assurance schema, pre-retained-pin | `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| Exact retained-pin schema, pre-automatic-history | `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| Exact automatic-history schema, pre-customer-group working capacity | `python3 tools/customer_group_252_schema_plan.py` |
| Exact pre-Package 4 canonical schema (SHA-256 `fbd234a29b130e7d55a7351be4e51cf037cf68a104c27ebc6b835bfd6762df82`) | `python3 tools/broadcast_252_schema_plan.py` |
| Verified v0.16.1 source/schema and original data | [Coordinated storage cutover (#281)](CURRENT-STORAGE-HYGIENE.md#coordinated-v0161-cutover-281); review all three previews and guarded transitions together, not runtime-only. |
| Already at the intended transition's target schema | No DDL replay; verify actual structure, data and conversion provenance (schema identity alone does not prove the data transition). |

The earlier applicable sequences must reach the exact pre-Package 4
canonical schema before generating the broadcast cutover plan. That plan
targets the published predecessor schema, not the latest consolidated DDL.
Reconcile the actual v0.16.1 source/schema/data and settings before selecting
the coordinated storage cutover. Do not assume that applying the older
schema plans establishes v0.16.1 data or runtime readiness.

The broadcast cutover requires an independently verified full backup and
restore rehearsal and an exclusive writer fence (webhook, Cron, administration
and other application writers stopped) covering inspection, DDL, deletion,
verification and runtime replacement. Its review-only SQL refuses conflicting
draft evidence before DDL. It updates the shared draft-mode and occurrence
constraints and removes only proven obsolete unadmitted drafts, staged edits
and known discarded-draft markers. It preserves ambiguous historical jobs,
admitted dispatches, rule templates, occurrences, existing shared drafts,
financial attribution, pinned messages and retained cleanup requests.
MariaDB DDL autocommits: on any unexpected failure stop the cutover and use
the verified backup to recover; do not resume writers on a partial schema.

The broadcast-only option name refers to its original verified QA baseline;
the same schema is present in the three listed published tags. It adds
six columns and updates/adds the two recipient constraints, preserving
original rows. The full v0.12.7 transition also extends the original
redemption journal with a surrogate key while preserving service uniqueness
and foreign keys. The generators print SQL without connecting to a database.
Rehearse the applicable sequence in order and verify each intermediate schema.
The plan-unit migration first rejects unsupported non-whole/out-of-domain
legacy values, then creates native columns, converts and verifies each stored
value exactly, and only then retires the old catalogue columns. Legacy zero
values are retained; no financial or original quote/evidence rows are rewritten.
Use the MariaDB client without --force and stop on error; DDL autocommits,
so a partially applied transition needs explicit reconciliation/recovery.
Check the exact intended intermediate schema and preserved data after each
transition; before resuming writers, verify the final target schema and
the corresponding runtime/data pairing.
The phone transition is only for the approved legacy-OFF mapping; enabled,
ambiguous or already converted phone policy requires its own disposition.
The retained-pin transition preserves recorded flags, historical action
counters and partial cleanup counts. It marks only surviving unpinned
identities in cohorts with evidence of possible past Pin execution as
uncertain and stops previously approved queued Deep requests for fresh
preview; no actual message or recipient is deleted by migration.
The full v0.12.7 promotion transition creates an empty current cleanup
table directly, which the retained-pin plan recognizes without replaying
its table transition. Follow the [storage contract](CURRENT-STORAGE-HYGIENE.md)
for the exact local retention and uncertainty semantics.
The automatic-history transition adds the coordinator's child-request
identity and a conservative terminal observation timestamp for historical
cancellation or missing terminal timestamps. Existing activity timestamps,
original reports and manual requests stay unchanged. Legacy uncertain ages
are bounded at the migration observation, never backdated. The existing
settings document, including absent policy, remains unchanged; automatic
history is OFF until explicitly enabled.
The table count alone is not a schema identity. Do not replay a full or
partial plan against an already-upgraded instance.
For any other or partially applied baseline, reconcile actual metadata
before selecting a transition; do not guess or apply fresh-install SQL.

Follow [storage hygiene](CURRENT-STORAGE-HYGIENE.md) and exact installed
readiness, verified backup and actual isolated restore/rehearsal proof.
Coordinate the authorized runtime cutover and schema transition with
instance-specific webhook/Cron fencing and rollback or forward recovery.
Publication does not authorize deployment or DDL. Preserve existing
financial and Native evidence, private configuration and historical
packets; do not transfer synthetic QA fixtures to production.
For existing three-section gateway policies, the separately authorized
[manual P5 settings mapping](GATEWAY-ELIGIBILITY-RULES.md#manual-p5-settings-mapping-issue-252)
is part of the coordinated runtime cutover even when no DDL is required.
The disposable PHP/MariaDB/loopback-provider suites test the original
command path, policy and delivery; [CI](CI-VALIDATION.md) and independent
review remain mandatory before integration.


### Disposable broadcast storage measurement (2026-11-29)

At checkpoint `dc2f3daa9a895361c93b8ae15ac824e7cd0b765a`, the source-backed
`tools/benchmark_broadcast_storage.py --run-disposable --users 50000 --jobs 10`
fixture used MariaDB 11.8.6, a 32 MiB InnoDB buffer pool, and no customer data
or network requests. It froze 50,003 synthetic recipients in each of 10
historical jobs and one active job, seeded mixed historical outcomes, and
exercised 400 actual local claim/ACK transactions for the active job.

| Measurement | Result |
|---|---:|
| Recipient rows | 550,033 |
| Acknowledged message rows | 400,430 |
| Recipient table physical | 88 MiB |
| Message table physical | 64 MiB |
| Preview median / p95 | 33.198 / 44.910 ms |
| Freeze median / p95 | 605.584 / 1184.442 ms |
| Report median / p95 | 198.022 / 372.861 ms |
| Batch select (400) | 1.367 ms |
| Claim + ACK median / p95 | 1.429 / 9.127 ms |
| Full SQL / gzip backup | 80,552,239 / 6,128,822 bytes |
| Dump / compression / restore | 3.201 / 3.396 / 28.439 s |

All four measured tables had identical row counts and checksums after
restoration. This is a local synthetic-storage result, not a production
throughput claim, retention guarantee, Telegram send rate or completed
automation benchmark. The job ID is `1795981269500205931`. The fixture
can be rerun at other sizes; no hard cap, automatic history deletion or
separate data service follows from these measurements. Preserve active
recipient evidence, ACK history and message-management identities.


### Two-mode compaction measurement

The same disposable fixture was extended with `--cleanup` and run
against the initial compaction implementation in job
`1795982103397941257`. It used 50,003 synthetic users, 10 historical
dispatches, one active dispatch, and 400 locally acknowledged active
recipients. Known historical recipients were 400,030; 100,000 uncertain
historical recipient rows were deliberately protected. Both modes
executed the actual preview, confirmation and chunked cleanup owners.

| Measurement | Before | Smart | Deep (after Smart) |
|---|---:|---:|---:|
| Recipient rows | 550,033 | 150,003 | 150,003 |
| Message rows | 400,430 | 400,430 | 400 |
| Gzip backup bytes | 6,135,767 | 4,043,666 | 1,097,363 |
| Cleanup processing seconds (continuous fixture) | — | 13.135 | 29.468 |
| Median batch transaction ms | — | 30.224 | 67.580 |

All historical outcome summaries matched exactly; the active dispatch
and 100,000 unknown recipient records were unchanged. Final backup
restore (4.538 s) verified row counts and checksums across the five
measured tables. Physical recipient/message .ibd allocations stayed
88/64 MiB: reclaimed space is internally reusable, not a guarantee of
OS-level disk shrink. Continuous processing times are not production
wall-clock promises; the real worker yields between maintenance slices.
No Telegram requests or production modifications occurred. Rerun:
`python3 tools/benchmark_broadcast_storage.py --run-disposable --users 50000 --jobs 10 --cleanup`.

### Tracked conditional-automation growth rehearsal

The same disposable benchmark supports `--tracked-automation`. In a
50,003-user cohort with five historical occurrences and one active
dispatch (300,018 recipients, 200,415 tracking-entry rows, 50,003 episode
member rows, 32 MiB InnoDB buffer pool on MariaDB 11.8.6), the synthetic
ACK/touch history was seeded for scale. The condition rule and occurrence
admissions, and 400 active claims/ACKs, used the actual command owners.
One preview took 11.253 ms; occurrence admission/freeze p95 was 2,288.284
ms and report p95 was 276.376 ms. No provider or Telegram requests were made.

| Backup / cleanup | Before | Smart | Deep (after Smart) |
|---|---:|---:|---:|
| Gzip backup bytes | 12,890,809 | 11,844,962 | 10,377,601 |
| Recipient rows removed | — | 200,015 | 0 |
| Message rows removed | — | 0 | 200,015 |
| Report p95 ms | 276.376 | 48.796 | 45.465 |

All tested reports, episode/attribution evidence checksums, 50,000
unknown historical rows and the active dispatch were preserved. The
final dump restored in 19.268 seconds with verified table checksums.
This workload contains no attributed service operations; paid/refunded
conversion continuity is covered by the original commerce tests instead.
The retained token/entry and episode rows explain the smaller compressed
reduction than the untracked fixture. It is not a production throughput
claim or a reason to discard required evidence. Rerun:
`python3 tools/benchmark_broadcast_storage.py --run-disposable --users 50000 --jobs 5 --tracked-automation --cleanup`.


### Service lifecycle conditions

The existing customer condition tree also supports `service_lifecycle`:
select a current state or an evidenced historical event, a count
comparison, optional service routes and original server/plan scope.
Historical event filters use the retained original admission, ledger debit,
full-success or operator resolution clock, as appropriate. A zero-price
funding event or uncharged cancellation without a retained event clock is
unknown for a time-window test; the mutable last-update timestamp is not
a historical event. Partial retained purchases and explicit refunds are
not full success, even if the original operation's stage is completed.
Legacy unlinked paid-looking receipts and inconsistent ownership/ledger
proof remain unknown. Evaluation is batched and read-only; the condition
does not change service availability or trigger any service operation.

### Payment lifecycle conditions

`payment_lifecycle` uses the same customer condition tree and count
comparisons. Scope is the original invoice's route, optional server/plan
and category (for service invoices), and the actual pinned receipt method
or network. It covers external receipts and clean unissued drafts;
internal Wallet-funded purchases and automatic renewals belong to the
service lifecycle, not to a fabricated external payment.

Current states include awaiting payment or receipt, review, uncertain or
invalid receipt, hosted waiting or confirming, locally closed/superseded/
expired drafts, and operator decline. Provider failure, partial-payment
and refund observations are labeled as observations, not as proof of
financial settlement or of a Wallet refund. Verified settlement and
credited Wallet principal are separate facts; a later provider observation
cannot undo a proven original credit.

Historical events include issued invoice, recorded receipt start, verified
settlement, credited principal, actual local timeout and operator decline.
The original issued pin, local acceptance, decline actor and deadline-close
writer retain UTC event clocks. Verified merchant/proof time takes precedence
over the local acceptance clock. A hosted creation reservation or recovered
signed creation is not proof of the original issuance timestamp. Replacement
or explicit cancellation of a draft alone is not a timeout event. A later
credit retains the earlier timeout or decline event; it changes only the
current state. The additive migration marks old rows' transition baseline
unknown, without backdating or inventing events. Missing event time makes
time-window membership unknown, even when all-time occurrence is proven.
A mutable invoice update, request time or provider check time never
substitutes for that clock. Provider observations remain current facts,
not reconstructed historical transitions. Missing or
contradictory original proof is unknown. No receipt is issued, verified or
credited by evaluating the condition; existing admission locks and
read-only batched evaluation are reused.
