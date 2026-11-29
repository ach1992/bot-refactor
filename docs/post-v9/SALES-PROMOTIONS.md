# Sales promotions and customer groups

The current source extends the existing discount and Wallet-first contracts
([product specification](../PROJECT-SPEC.md), #252 and #236). Use the
administrative hub «تخفیف‌ها و کمپین‌های فروش» with coupons, campaigns,
customer groups, reports and saved drafts. Campaign, advanced coupon and
group editors persist their working definitions in promotion_admin_drafts,
bound to the current authorized actor and actual user row. Telegram stores
only navigation and the draft identity/revision. Leaving the editor or
saving does not modify live rules. Resume from the paginated draft list.
Preview captures the proposed definition and referenced group revisions;
explicit confirmation atomically applies that exact revision (or activates
a new campaign). Stale drafts and changed group revisions require a fresh
preview; an altered original target requires a new draft based on the current
target. Discard removes only the draft payload after confirmation. Completion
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
- Title, start and end are independent. Enter `now` or a Gregorian date
  `YYYY-MM-DD HH:MM` in Asia/Tehran; end accepts an exact date, a duration
  from start such as `10h` or `3d`, or `none` for no end. Schedule instants
  are epoch seconds; eligibility is start-inclusive, end-exclusive, without
  relying on Cron.
- Monetary benefit: enter e.g. `20%` or `50000` Toman, optional minimum and
  monetary cap; zero means no configured effect or cap. Additional whole
  GB/days: `+10`, `50%` (extra), `2x` (total multiplier), optional
  space-separated cap on the extra units (e.g. `50% 20`). Fractional
  results round downward. Unsupported or overflowing grants are ineligible;
  unlimited dimensions are not converted to finite allowances.
- Routes: `standard`, `custom`, `renew`, `volume`, `day`, `auto_renew`
  (campaign only); comma/space separated or `all`. Standard covers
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
- Scope: use valid server/category/plan/segment IDs separated by commas,
  or `all`. Dimensions combine with AND, values inside each list with OR.
  Categories are exact. Named segment definitions and any inline condition
  must both match. Scope examples in the editor show the first 20
  available IDs, not a selection limit. Current target and group identities
  are checked during authoring and admission.
- Combination defaults off. Both the selected automatic campaign and
  entered coupon must permit stacking. Existing coupons retain their
  monetary rules and original standard/custom/renew routes until edited;
  use advanced targeting to enable other routes. The advanced coupon
  editor uses the shared monetary, volume and time effects, including a
  zero monetary amount when actual positive units are granted. Coupon
  auto-renewal is not part of this contract.

The preview captures the definition and named-segment revisions once for
its estimated audience and activation token. Activation revalidates those
revisions; membership may change without changing the definition.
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

Create a named group with a typed definition; the guided Telegram field
editor accepts one condition per line. `ALL` / `ANY` start a group and
`END` closes it. Top-level conditions default to AND. Examples:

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
coupons, gateway eligibility and broadcasts are preserved. Abandoned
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
and due time; ambiguous results never replay. Historical acceptance
is independent of later edit/pin/delete, and an unprovable legacy
denominator remains unknown. No campaign
activation automatically sends marketing.

New broadcasts explicitly preview and confirm either promotional or
necessary service notice purpose. Promotional recipient eligibility adds
a current affirmative customer preference, independently of the shared
financial audience definition. Missing preference remains unknown (not
consent). The same purpose is bound into approval and checked again just
before dispatch. A customer's private notification settings and the
opt-out button on supported marketing messages write the same actor-owned,
revisioned preference; forwarding cannot supply that button. This
preference does not affect ordinary payment/service notifications.
Switching purpose requires a new matching preview and confirmation;
necessary service notices are not an advertising bypass. Already admitted
legacy jobs preserve their original identity/authorization and do not
gain retrospective marketing classification. An unconfirmed legacy draft
requires the new purpose-bound preview before any admission.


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
The pending automation and advertising-attribution implementation must
extend the actual dependency checks for its retention windows, episode
dedupe and original conversion evidence before the full v0.13.0 package
is accepted. Do not enable compaction that would erase still-required
tracked or automated dispatch evidence. No automatic history deletion
or physical file rebuild is part of the feature.

## Reports and operational boundaries

Search campaign/group/report lists by literal name. Per-rule report
filters accept e.g. `last=30 route=standard server=2 plan=7 audience=12`
in any combination, or `all`. The time filter concerns reservation time.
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

## Upgrade and validation

The consolidated fresh schema is canonical. Existing v0.12.7 instances
require the separately approved additive transition printed by
`python3 tools/promotion_252_schema_plan.py`. It does not connect to or
modify any database. Follow [storage hygiene](CURRENT-STORAGE-HYGIENE.md)
and exact installed readiness/backup/restore proof. Do not install this
candidate or execute DDL without explicit Owner authorization.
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
