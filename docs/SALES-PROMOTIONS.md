# Sales promotions and customer groups

The current source extends the existing discount and Wallet-first contracts
([product specification](PROJECT-SPEC.md), #252 and #236). Use the
administrative hub «فروش و بازاریابی» with coupons, campaigns, customer groups, advertising,
reports and saved drafts. Campaign and customer-group editors share the explicit-save working-draft
foundation: private working state is separate from the durable snapshot.
Only explicit save or final confirmation writes a draft. Back from a dirty
editor requires confirmation; resuming a saved draft does not replace its
stored revision until save or apply. Coupon and other promotion modes retain
their existing interaction. All modes use the same actor-bound draft owner.
See [campaign upgrade reconciliation](SALES-CAMPAIGN-UPGRADE.md) for the
manual transition of legacy campaign eligibility before upgrade.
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
- Routes: `standard`, `custom`, `renew`, `volume`, `day`, `auto_renew`
  (campaign only); toggle each route or select all explicitly. Standard covers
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
  Categories are exact. Campaign customer eligibility is authored only through
  named customer groups (union/OR), or explicit all customers. Groups may
  contain nested dynamic conditions. Inline and legacy campaign classification
  are not accepted by the new campaign engine. Other promotion modes retain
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
  auto-renewal is not part of this contract. New coupon creation starts
  a durable draft; enter its code and choose the intended benefits, schedule,
  limits and scope. Confirming the exact preview creates the coupon once;
  saving or leaving the draft creates no live code. The old in-flight wizard
  and existing coupon editor share the same case-insensitive code insertion
  lease and validation owner. All newly opened coupon edits, including
  retired basic-edit callbacks on installed Telegram messages, enter the
  durable editor. Legacy input sessions already in progress can finish
  through the existing authorized owner; no new direct edit session is
  opened by the current route. Unrelated edits preserve the original
  expiry and legacy target/audience restrictions. An explicit change of
  schedule or clearing a legacy restriction is reviewed with the other
  draft changes. Remaining allowance uses the original adjustment journal
  and must not overwrite concurrent consumption or reserved capacity.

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
`ALL` / `ANY` begin a group and `END` closes it. Top-level conditions
default to AND. For example:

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
history/spend condition define a rolling time window. The in-bot prompt
lists the accepted syntax, status values and scope options. Unknown
evidence is not a proven zero. A locally date/status-valid subscription
is not a live provider-quota claim. Saved definitions have content-bound
revisions and stale edits are rejected. Existing audience meanings in
coupons, gateway eligibility and broadcasts are preserved. Group detail
lists referencing rules and draft/automation dependencies. Opening an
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
gain retrospective marketing classification. An unconfirmed legacy draft
requires the new purpose-bound preview before any admission.


## Scheduled and conditional advertising

All unadmitted drafts (including incomplete drafts and service notices) can
be reopened and revised: title, exact original content, audience, and the
applicable delivery settings. Creation uses a source-qualified request
identity; edits and discard are bound to the current draft revision. The
Telegram adapter retains private actor provenance and commits the editor
transition with the shared application command. Other trusted application
callers use those same actor-authorized transactional commands, not
Telegram-shaped inputs. Discard can only cancel an unadmitted draft;
stopping admitted work uses the existing independent dispatch command.
A confirmed discard immediately removes the entire unadmitted draft content, including the audience, title, media, controls, and schedule. Only the minimal revision and creation identity remain to reject stale callbacks and prevent replay from recreating it. These markers are excluded from dispatch history and outcome reports.
Missing admission evidence alone does not classify installed legacy jobs
as discarded drafts.

Immediate delivery uses the original confirmation and frozen audience.
Scheduled or condition-based activation requires its own exact preview and
confirmation. The private composer preview summarizes title, audience,
estimated recipients, actual purpose and delivery mode, purchase tracking,
and recipient button count/mode, including the actual automated approval
and reapproval summary. Native forward approval explicitly reports its
non-trackable state. Edit title/content/audience, manage
buttons, scheduling, tracking, purpose, refresh and discard are separate
applicable actions. The button editor distinguishes the authored label
from its destination/action; named edit controls identify each button,
including duplicate-label positions. Edit text or a custom URL independently,
or explicitly change the button action. Return to the originating draft
or review screen, retaining context across button pages and input edits.
Returning to review reads the current draft without sending content,
reusing old approval controls or presenting an obsolete recipient count;
refreshing the private content preview and obtaining valid approval remain
deliberate actions.
Restore default and remove all are
explicit replacements of the configured layout; the existing empty,
custom and inherited-default modes and stored button order remain intact.
Forwarded content does not gain custom buttons or tracking unless the
supported explicit copy alternative is chosen. Service notices retain
their immediate-only policy and no marketing tracking.
Operator-only preview presents the same original text, media or forward
transport and applicable recipient keyboard as dispatch, without minting
recipient tracking tokens, recipient claims or delivery evidence. An
identity-bound positive content ACK is required before approval controls;
the summary replies to that exact acknowledged content message.
The displayed policy and token come from one captured definition. A scheduled draft cannot be admitted
immediately: switching explicitly to immediate delivery clears the schedule
and invalidates the previous approval. The approved source becomes a
non-sendable template, and each occurrence becomes an ordinary broadcast
job with a unique (automation, occurrence) identity. No second queue or
separate sender exists. Preview never sends customer messages.

An existing active, paused or review-required rule can be edited through
one durable future-definition draft. Applying its exact reviewed content,
audience, schedule and tracking settings changes the existing rule/template
atomically. Active rules stay active; paused or review-required rules stay
paused until resumed. Earlier admitted occurrences and eligibility episode
checkpoints remain intact. Timing changes align to future non-duplicate
slots; content-only changes preserve the existing due cursor. Returning
from CTA management to the staged composer explains that only future
sends may change; the existing schedule is required and immediate
delivery is not offered. Ordinary scheduled drafts may still explicitly
switch to immediate delivery in the schedule editor. Discarding a
staged edit does not change the effective rule.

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
definition revision and marketing preference; dispatch also rechecks the
recipient and the original approving actor. This is Cron-observed eligibility,
not a continuous real-time detector.

### Optional tracked purchase entry

Supported text/photo advertising can include a recipient-specific opaque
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

Search campaign/group/report lists by literal name. Per-rule report
filters combine named route, server, plan and historical audience choices
with preset or custom time windows. Archived entities remain selectable.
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

The existing marketing editor supports gift codes and recharge rewards as
separate rule kinds, using the same audience, schedule, revision, priority
and allowance owners. Gift codes share the coupon namespace, default to
one redemption per customer, and credit the existing Wallet without
manufacturing a sale, service or payment. Both credit kinds are fungible.
A recharge reward uses the original nominal amount (not a bank transfer
suffix), with either a fixed amount or a floored percentage and optional
cap. Only one eligible reward is selected by priority; it is not stacked.
No-reward checkout presentation stays unchanged apart from explicitly
approved profile navigation.

Admission revalidates the displayed reward and reserves capacity for that
original payment. Changed quotes require deliberate reselection; issued
terms survive subsequent policy edits. Verified principal and reward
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

## Upgrade and validation

The consolidated fresh schema is canonical. For existing installations,
generate review-only migration plans from the exact target release checkout,
using the actual installed schema and not just the reported release label:

| Verified installed schema | Generate review-only SQL |
| --- | --- |
| v0.12.7 (37 tables) | `python3 tools/promotion_252_schema_plan.py`, then `python3 tools/lifecycle_281_schema_plan.py`, then `python3 tools/plan_282_schema_plan.py`, then `python3 tools/phone_286_schema_plan.py`, then `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| v0.13.0, v0.13.1 or v0.13.2 (45 tables, identical schema Git blob `84950802b91f22e805b0f477deeced587e0b5233`) | `python3 tools/promotion_252_schema_plan.py --from-qa-broadcast`, then `python3 tools/lifecycle_281_schema_plan.py`, then `python3 tools/plan_282_schema_plan.py`, then `python3 tools/phone_286_schema_plan.py`, then `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| v0.13.3 or v0.13.4 (verified post-promotion canonical schema, 45 tables) | `python3 tools/lifecycle_281_schema_plan.py`, then `python3 tools/plan_282_schema_plan.py`, then `python3 tools/phone_286_schema_plan.py`, then `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| v0.13.5 (46 tables, legacy FLOAT plan units) | `python3 tools/plan_282_schema_plan.py`, then `python3 tools/phone_286_schema_plan.py`, then `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| v0.13.6 (46 tables, native plan units, pre-phone/pre-retained-pin) | `python3 tools/phone_286_schema_plan.py`, then `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| Exact phone-assurance schema, pre-retained-pin | `python3 tools/broadcast_pin_281_schema_plan.py`, then `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| Exact retained-pin schema, pre-automatic-history | `python3 tools/broadcast_auto_281_schema_plan.py`, then `python3 tools/customer_group_252_schema_plan.py` |
| Exact automatic-history schema, pre-customer-group working capacity | `python3 tools/customer_group_252_schema_plan.py` |
| Already upgraded to the exact current canonical schema | No schema transition; verify actual structure and data. |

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
Check final canonical structure and data before resuming writers.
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
For existing legacy gateway settings, the separate
[one-time payment-policy conversion](GATEWAY-ELIGIBILITY-RULES.md#one-time-conversion-to-composed-payment-policies-issue-296)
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
