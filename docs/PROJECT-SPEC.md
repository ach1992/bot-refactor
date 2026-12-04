# AChBot product contract

AChBot is a Persian-language Telegram bot for VPN subscriptions, Native
account management, wallets, payments, staff operations, scheduled maintenance
and support. The current Wallet-first runtime uses the consolidated empty
schema and the PasarGuard adapter. Adding a future provider or method must
reuse the shared engines. [First Stable v0.10.0](https://github.com/ach1992/bot-refactor/releases/tag/v0.10.0)
is the start of the official product release line. Develop, validate and
document current behavior; superseded stable releases use their own exact
tag-matched source and documentation when needed for an actual installation
or recovery. Pre-stable implementations are not distribution, migration,
compatibility or acceptance targets. This does not establish direct upgrade
compatibility between arbitrary releases or invalidate real persisted data,
original financial/Native evidence, or applicable third-party rights.

Preserve actual customers: existing subscription/config URLs and credentials,
verified account incarnations, active entitlements, identity, signed Wallet
balances, original invoices and financial/Native evidence. Use existing
authorized provider APIs only, without modifying provider internals. The
[architecture](WALLET-FIRST-ARCHITECTURE.md) owns shared technical
invariants and current persisted-data integrity. Historical Marzban-targeted
unfinished work may be retired without replay, never by discarding
authentic funds/evidence or treating a migrated PasarGuard account as retired.

## Service and Native behavior

- Each local order is a customer's reference to a physical subscription.
  Several customers may register the same verified physical account; local
  permissions/notices remain distinct. Import does not create an account,
  charge money, reserve capacity or rewrite entitlement. Native current
  observations determine display and allowed mutations.
- PasarGuard access uses plan-specific Native Group IDs, not inherited
  server defaults or retired transport metadata. An administrator-declared
  physical Panel Group can span logical servers with different credentials;
  it does not waive actual identity/authority. Transfer and plan selection
  synchronize the affected active references after appropriate verified
  readback. An already-matching access set does not require a PUT.
- Preserve approved five-digit generated names. Choose an unused suffix
  only before the first durable CREATE, under shared physical occupancy
  (including imported accounts and aliases). Explicit names and committed
  effect identity never change to work around an uncertain effect.
- Current scoped offers, renewal, import, gifts and lifecycle follow
  [service management](UNIFIED-SERVICE-MANAGEMENT.md),
  [plan/transfer](UNIFIED-SERVICE-MANAGEMENT.md#physical-service-transfer-and-plan-access) and
  [scoped add-ons](ADDON-SCOPES.md). Gifts are independent of
  original plan and apply once to the verified physical account, with a
  notice for each eligible linked customer.
- Keep the actual ten-day expiry/deletion grace independent of the
  approved customer warning wording (three days). Change neither timing
  nor copy without approval. Unknown Native evidence never authorizes
  deletion. Native subscription/config output is literal and unchanged.

## Sales, pricing and customer eligibility

- Valid direct administrator edits to current catalogue and configuration
  (quantity, duration, price, scope and other ordinary settings) are a
  supported operational workflow. Fresh requests use actual current business
  fields without a separate manually maintained hash, revision counter,
  restart or cache reset. Derive redundant index keys automatically. Isolate
  invalid or ambiguous offers to their affected quantities/context rather
  than breaking unrelated valid offers. Protect an already-issued original
  quote, financial journal, Native identity/effect and historical evidence;
  refresh stale unissued quotes rather than silently repricing them.
  Concurrent editors must not overwrite a newer relevant business value.
  [Owner decision #236](https://github.com/ach1992/bot-refactor/issues/236#issuecomment-7227556409).

- Each registered checkout payment method has an optional inclusive final
  invoice amount in Toman and a selectable amount mode. The default cap
  mode intersects audience eligibility (including exemptions) with the
  configured ceiling; zero or missing means no cap. Explicit fallback mode
  admits an eligible audience OR a positive final amount within a positive
  configured threshold; zero or missing disables only that alternative.
  Eligible users have no ceiling in fallback mode. Both modes preserve
  the actual method enable flag, valid policy, identity and financial/provider
  checks, and use the original discounted invoice total at display and first
  admission. Already admitted receipts remain settleable; the independent
  no-invoice scheduled renewal policy is unchanged. See
  [gateway rules](GATEWAY-ELIGIBILITY-RULES.md) and
  [Owner refinement #236](https://github.com/ach1992/bot-refactor/issues/236#issuecomment-7230152069).
- Positive base-price plans are commercial offerings; zero-base-price
  plans are dedicated to trials. Ordinary, custom, bulk and representative
  commercial offerings use the actual eligible current catalogue.
  Admin noncommercial provisioning has its own permission/entitlement.
  The service-availability view shows remaining server capacity, saleable
  plan and server, not retired inbound availability. Its optional Home
  button is visible only to active agents and staff; ordinary customers
  use the saleable catalogue. The existing availability route and sale
  eligibility are unchanged.
- Sales, trial and automatic-renewal switches are independent. Closing
  sales denies new ordinary commercial purchases, manual renewal and
  time/volume add-ons at draft and first method/confirmation admission,
  including legitimate zero-effective prices and stale unissued drafts.
  Main menu, welcome, direct entry and catalogue share the existing
  primary-owner-only ordinary-purchase exception. Trial and automatic
  renewal retain their own switches; authorized administrative provisioning
  is separate. Issued evidence and funded work retain their original
  recovery contract.
- During open sales, payment-method availability cannot hide eligible
  standard/custom/representative catalogues or the existing discount
  route. A valid discount quote producing zero, or another legitimately
  authorized zero-effective commercial command, offers the existing free
  confirmation/navigation without Wallet debit, external invoice or
  monetary-method audience gate. It is not a free trial.
- A positive residual needs a current enabled, configured, audience-
  eligible monetary option at the locked discount-application boundary.
  Without one, retain the exact original draft and usage counters and
  show the approved discount-only explanation. Shared current method
  eligibility and one payment keyboard govern checkout, add-ons, renewal,
  manual crypto and recharge; Wallet cannot fund its own recharge. Show the
  amount in the message, not in payment-method labels.
  First invoice issuance revalidates actual persisted configuration and
  local quote rules, without a merchant probe. Issued quotes retain their
  original terms. Eligibility is not a guarantee of funds or external
  merchant acceptance.
- Applying a code is a non-consuming draft quote. Replacement/removal changes
  the draft checkout identity; stale payment buttons cannot authorize its
  new price. First admission revalidates the rule, its exact terms and
  available capacity. The immutable original service operation owns any
  resulting hold. Durable funding consumes it exactly once; proven
  terminal no-funding releases it. Full refund restores an entitlement
  only with affirmative evidence of no delivered service or Native effect.
  Partial/uncertain outcomes do not restore quota. Historical unlinked
  usage is retained as an allowance baseline, not counted as verified sales.
- Plan creation and edit use the existing stages. Bare positive integers
  retain their GB/day meaning; explicit MB (binary MiB) and hours permit
  small plans, with Persian/Arabic digits supported. Display the exact
  quantity in readable units, not a rounded fractional GB/day. Native
  byte/second arithmetic and the original quote contract are specified in
  [Wallet-first architecture](WALLET-FIRST-ARCHITECTURE.md#original-service-operations).
  Other purchase inputs and unlimited policies are unchanged.
- Sales promotions share the original discount rule identity, allowance
  journal and Wallet-first command. One automatic campaign is selected by
  priority (ascending ID breaks ties) after agency pricing; the optional
  coupon is applied to the campaign-adjusted price only if both policies
  allow combination. New draft admission verifies the pinned rule and
  named-group revisions, current effective commercial base amount, target,
  audience, time and capacity; it never silently substitutes another
  campaign or reprices an existing draft. Preview and activation token share
  one captured definition/revision snapshot. First admission seals actually
  matched segment identities/revisions for historical report filtering;
  older unknown attribution stays unknown. Issued work retains its
  original sealed terms. Price caps are per checkout, quota uses are per
  original operation, and extra whole GB/days are per purchased item.
  Campaigns and coupons share the same monetary and unit benefit engine.
  Each compatible rule calculates additional units from the original
  purchased units; combine grants additively, not multiplicatively.
  A coupon with zero monetary saving must grant actual positive units.
  Replacement/removal recalculates the draft from the original units.
  Automatic renewal is explicitly selected. A compatible paid add-on can
  grant a fixed bonus in the other dimension after authenticated Native
  compatibility checks; both absolute entitlements use one verified
  mutation and one original financial operation. Ratios apply only to
  original purchased units. Business drafts persist independently of
  Telegram navigation; explicit revision-bound preview/confirmation applies
  them through the existing rule and segment owners. All newly opened
  coupon edits use staged confirmation, preserving legacy scope and
  expiry unless explicitly changed; quota changes use the allowance
  journal. Named report filters project the original financial facts.
  Free trials, top-ups and noncommercial
  provisioning are not campaign sales. Wallet-only promotions share rule
  ownership and allowance but report actual credits separately from sales.
  Direct gift codes create ordinary transferable Wallet credit without a
  payment or service. Recharge rewards pin one eligible rule at admission;
  verified principal and reward are separate ledger movements. Terminal
  nonpayment releases allowance; late verified principal still credits
  normally. A reward that cannot fit the balance remains recoverable.
  External refunds use the existing authorized manual Wallet adjustment;
  no separate reversal or automatic promotional clawback is introduced.
  A campaign cannot activate a broadcast. See [sales promotion administration](SALES-PROMOTIONS.md).
- Customer audience facts are shared by coupon, payment-method and broadcast
  eligibility. A stored order and a locally date/status-valid subscription
  remain different predicates; neither claims a live Native quota check.
  Completed commercial activity and net service spend reuse the existing
  original service-history and ledger facts. The common typed condition
  compiler supports explicit AND/OR, exact multi-target scopes, counts and
  windows (including proven zero), with parameterized individual locked
  reads and set-based count/keyset selection. Unknown dated evidence cannot
  silently satisfy a zero-in-window condition. Abandoned commercial buys
  require conclusive unadmitted expiry/cancellation or an admitted original
  closed without funding/service effects; uncertainty and funded originals
  are excluded. Advertising moderation is
  separate from financial eligibility. The effective marketing preference
  defaults to enabled and supports customer withdrawal and explicit scoped
  administrator restoration with independent provenance and renewed contact
  permission; see [Sales and promotions](SALES-PROMOTIONS.md).
- Saved customer segments own a validated typed definition, stable identity
  and content-bound revision. Authorized edits use a current-revision
  check; archiving does not destroy historical evidence. Confirmation
  of a broadcast binds the exact previewed job, authenticated actor,
  content and audience definition/revision and atomically records the
  recipient identities. Future segment edits or membership changes do
  not expand or shrink that confirmed audience. At dispatch, the current
  operator authorization and recipient identity/moderation are checked.
  Each newly admitted recipient has an independent durable dispatch state.
  Claim the recipient and cursor atomically; a definite 429 defers the exact
  recipient and queue together, while a lost/uncertain response is never
  replayed. Accepted message identity must match the original chat.
  Historical acceptance survives message deletion. Legacy cohorts without
  frozen membership have unknown totals, not invented denominators.
  Counts of selected, pending, accepted, rejected, unknown and cancelled
  recipients are distinct.
  Explicit Smart/Deep history compaction operates only on eligible
  terminal dispatches after a fresh actor/scope-bound preview. Capture
  truthful immutable outcome totals before deleting redundant recipient
  details. Smart retains message-management IDs; Deep may discard them
  with explicit warning and then rejects incomplete message management.
  Neither mode sends or deletes Telegram messages. Preserve unresolved
  evidence, active work, essential attribution/dedupe dependencies and
  financial originals. Audit and resume bounded local deletion batches
  through the existing Cron owner; no automatic purge or implicit DDL.
  Campaign policy may consume these facts but must not grant messaging
  authorization or automatically schedule an advertisement.
  Independently approved advertising rules admit ordinary broadcast jobs
  once, on a recurring schedule or on observed audience conditions.
  Tehran input resolves to UTC; missed schedules admit only the latest
  occurrence within grace. Rule identity, next due, occurrence and
  recipient episode checkpoints commit atomically, and pause stops
  future admission without cancelling existing jobs. Permanent end/archive
  are distinct from stopping one admitted dispatch; a scheduled draft
  cannot be confirmed as immediate without explicitly switching mode.
  Immediate and automated drafts share ordered CTA definitions: inherited
  purchase button, explicitly authored buttons, or no buttons. The private
  preview shows the actual layout and admitted occurrences retain their
  own definition independently of future template edits. Forward remains
  native; an eligible received source may explicitly be switched to native
  copy with buttons, never reconstructed to bypass protected content.
  Private per-recipient ACK evidence retains original keyboard markup for
  exact content edits. If historical markup is unknown, default content
  editing skips those messages; an informed operator may explicitly select
  a replacement for unknown messages only. Tracking is effective only when
  a purchase action exists, independently of its label.
  CTA tracking binds an opaque token hash to an exact acknowledged
  recipient; authenticated entry is not a service entitlement. At most
  one valid advertising touch is sealed at first original checkout
  admission. Funding, refunds, unknown delivery and cleanup cannot
  rewrite attribution. Reporting uses original financial and delivery
  evidence, not inferred conversions or causal claims.
- Agency pricing requires `agencyState=on` and `users.is_agent=1`.
  Apply one configured percentage policy, with the accepted plan/server
  overrides, to ordinary/single/bulk/custom purchase, manual/automatic
  renewal and time/volume. Stored `agent_bought` is a classification, not
  current discount entitlement. Categories referenced by any plan,
  including inactive plans, cannot be deleted.

## Payments and Wallet

- One owned customer message registry projects manual/API and hosted
  invoices and status. Promote a selector in place, retain receipt evidence,
  retire obsolete navigation before editing, and never blindly resend on
  an unknown transport outcome. Service progress and delivery use the
  original durable evidence, not a payment state alone. Explicit Cancel
  revokes the whole unadmitted draft or current issued receipt interaction;
  old actions cannot reopen it. Preserve actual original invoice and
  financial evidence, admitted receipts and genuine late-payment review
  through the separate authorized recovery action. Ordinary Back remains
  navigation, not financial cancellation. See
  [payment message lifecycle](PAYMENT-UX-LIFECYCLE.md).

- Receipt proof and Wallet credit are separate from funded service
  completion and message delivery. All methods enter the same original
  settlement transaction and shared service engine. Recover original
  current work automatically where safe; no blind replay of uncertain
  external writes and no assertion of universal remote exactly-once.
- NOWPayments `finished` uses authenticated original invoice/order,
  exact USD invoice quote/local Toman amount and collision/merchant proof,
  not an extra estimated received/payout threshold. Nonfinal or partial
  settlement never auto-fulfills. Browser/Telegram status is not proof.
- Bank and gift-card receipt methods retain optional authenticated
  SMS/gift evidence and legitimate staff review. Manual USDT
  BEP20/TRC20/ERC20 and TRX TRON remain supported. One shared USDT/
  NOWPayments rate and independent TRX rate govern new quotes;
  invalid settings disable the affected option, not other methods.
  See [payment configuration](PAYMENT-UX-LIFECYCLE.md) and
  [gateway rules](GATEWAY-ELIGIBILITY-RULES.md).
- Only an authorized administrator may deliberately create/deepen
  signed Wallet debt through the explicit audited confirmation. Ordinary
  debit cannot deepen debt. Protect original balance/amount/actor and
  never fabricate historical money, refund or settlement.
- Unrelated stale drafts do not block new eligible work. Verified
  subject change retires only affected unfunded current commands;
  authenticated later funds credit the original Wallet without reviving
  the retired service. Conflicting funded/uncertain work keeps its actual
  ownership boundary. The single [operations inbox](OPERATIONS-INBOX.md)
  exposes actionable receipt, service and delivery work; no Archive
  action/state. Failed Telegram edits/sends do not change financial or
  Native finality.

## Staff, text and reporting

- Owner, Manager, Operator and Support have distinct established
  capabilities. Only primary Owner ID belongs in private configuration;
  manage other staff in the bot. Report receiving does not grant authority.
  All genuinely authorized staff retain approved manual receipt review.
  Preserve incoming human-authored Telegram messages, regardless of role,
  and retain issued invoice evidence, admitted receipts, reports and valuable
  history. Retire only exact obsolete bot-owned payment instructions/controls
  after committed cancellation or receipt admission.
- Two [audience catalogs](../messages/README.md) own static Persian copy;
  per-instance branding, welcome, purchase text, channels and settings
  remain persisted. First-start welcome and menu are one message when they
  fit Telegram's limit; otherwise retain both texts and only one menu.
  Preserve literal/copyable subscription URLs, IDs
  and credentials. Per-server purchase and order display/QR policies are
  independent; see [subscription presentation](SUBSCRIPTION-PRESENTATION.md).
- Every actual Wallet movement and completed service report identifies
  the original effect/entry. Primary Owner, configured report channel
  and actual human actor receive the applicable auditable report without
  duplicate destinations; optional notification preferences do not suppress
  the acting operator. Automatic confirmation has no invented actor.
  Each service/destination report uses the latest eligible immutable revision,
  updating its proven prior message rather than sending separate funding,
  completion and delivery notices. Standalone Wallet credit, original receipt
  records and necessary continuation pages remain distinct. Delivery recovery
  reuses original packets and never repeats money or Native changes. Known
  nonapplication and exact idempotent edits recover automatically with
  rate-aware backoff; uncertain first sends are isolated. Transport leases
  do not hold financial or service-execution locks during report I/O.
  See the architecture for durable reporting and sales metric ownership.
  The three staff statistics overviews use the approved native Rich tables
  and unchanged report facts/access/navigation; see
  [statistics presentation](TELEGRAM-PRESENTATION.md#staff-statistics-overviews).
- Broadcast/forward processing continues past individual recipient failures
  and resumes after interruption using the original durable cursor. Do not
  replay uncertain sends or treat processing completion as universal Telegram
  acceptance. Report recorded acknowledgements only and keep the shared Cron
  available for other jobs; see [Telegram presentation](TELEGRAM-PRESENTATION.md).
- New user-/admin-visible text, menu, interaction, naming, timing and
  reporting changes require explicit prior Owner approval.

## Installation, engineering and acceptance

Use the [fresh installation](FRESH-INSTALL.md) requirements and
[CI contract](CI-VALIDATION.md). One per-bot Cron coordinator owns
its four ordered child jobs and private lock. No live-effect smoke by
accident. The first-install schema is not an automatic upgrade. Existing
instances continue from the current Stable schema and require separate
approval for any future schema change.

Source, review, integration, publication, file transfer, database
preparation, installation, Cron/webhook activation and real acceptance
are distinct gates. Preserve actual financial/Native state, verify
backup/restore and source identity before any authorized change. Historical implementation evidence remains in Git history, not the active setup or CI contract.
The [contributor rules](../AGENTS.md), [security](SECURITY.md),
[Issues](https://github.com/ach1992/bot-refactor/issues) and
[Releases](https://github.com/ach1992/bot-refactor/releases) own engineering,
unresolved work and publication respectively.

## Support

- Preserve actual ticket/message history and attachment content. Current
  private text/photo submission is atomic with its original recipient intents;
  duplicate incoming messages do not create duplicate ticket history.
- Current ticket ownership and staff authority govern actions; a closed
  ticket cannot be reopened by a delayed reply. General staff notification
  preferences and the existing audience policy remain unchanged.
- The existing followup worker independently delivers private support notices;
  no financial or public reporting destination is added. Queue pages,
  historical attachment retrieval and editor exit use the shared support
  contract in [Telegram presentation](TELEGRAM-PRESENTATION.md).
