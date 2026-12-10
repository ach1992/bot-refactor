# Commercial promotion eligibility and coupon scope upgrade (#252)

Authority: [approved campaign contract](https://github.com/ach1992/bot-refactor/issues/252#issuecomment-7570299199), Decision 4; [approved coupon contract](https://github.com/ach1992/bot-refactor/issues/252#issuecomment-7576686187), including the explicit retirement of obsolete execution and manual data reconciliation. This is an operator procedure, not an automatic migration or permission to upgrade a deployment.

## Before an authorized upgrade

1. Inventory each installation separately with the read-only
   [campaign SQL inventory](../tools/sales_campaign_252_inventory.sql) and
   [coupon SQL inventory](../tools/sales_coupon_252_inventory.sql). Keep private
   row-level results and original definitions in the protected recovery
   location; report only aggregate counts, status, verification results and
   unresolved rule identities to the project. Never assume an empty inventory.
2. Review all campaign and coupon lifecycle states, open drafts, referenced group
   identities/revisions, unavailable references and malformed definitions.
   Record the exact previous predicate, scope, dates, priority, capacity,
   status and draft revision. Do not treat an ended/archived rule as an
   active rule. Inventory affected pre-upgrade open legacy coupon drafts
   for disposal, not conversion, per the Owner's explicit migration
   disposition. For campaign drafts, follow the applicable campaign
   disposition; never replace a saved revision with an unreviewed working copy.
3. Inventory integration dependencies read-only, not only database rows.
   Inspect the installed API contracts/routes and enabled integrations,
   automation definitions, scheduled jobs, imports/exports and operator
   scripts for consumers of commercial eligibility (including
   `audience_type`, `audience_user_id`, `rule_config.audience` and
   open-draft payloads). Record consumer identity, owner, actual installed
   version/configuration, affected read/write contract, and any queued
   operation or payload that could still use the retired representation.
   Distinguish immutable historical readers from future rule authors.
   Confirm absence with the inspected route/configuration/job inventory
   rather than assuming no consumers exist. Preserve historical readers.
   Reconcile affected consumers and rehearse their interactions, except for
   the explicitly deferred CRM compatibility work (see below). An unavailable
   inventory or other unresolved dependency remains a cutover blocker. Do not publish
   credentials or customer payloads in the project record.
4. For an affected future rule, author equivalent reusable group definitions
   using the existing group engine. The former predicate is the AND of
   legacy classification/user, inline predicate, and the OR of referenced
   groups, omitting only genuinely absent constraints. Preserve nested
   operators, moving time windows and live dependencies. A current customer
   count is not proof of semantic equivalence. Do not flatten a dynamic
   predicate to a static customer list, merge unrelated reusable groups,
   silently widen to everyone, or silently change another rule's audience.
   Where exact equivalence cannot be maintained without changing another
   group's behavior, stop and obtain a migration decision from the Owner.
5. Rehearse the manual reconciliation on a private restored database and
   verify representative positives, negatives, overlapping groups, missing
   references, schedule boundaries and old/new evaluation equivalence.
   Record reviewed rule mappings, legacy coupon draft disposal scope, any
   applicable campaign draft mappings, integration dependency inventory and
   reconciliation evidence. No compatibility adapter or automatic conversion
   is part of the runtime.

## Coupon-specific mapping

- Preserve the original rule ID, code, monetary terms, start/end and effective
  expiry, active/archive state, remaining allowance, per-customer limit and
  usage evidence. For an original NULL policy, explicitly enter the original
  standard/custom/renew routes with stacking disabled; do not extend to volume
  or day add-ons merely because the new editor can offer them.
- Use named groups for the exact old eligibility. A personal user maps to an
  exact users group; buyer/non-buyer conditions use the historical buy-count
  predicate. Old has/no-active-order conditions mean stored subscription
  presence/absence, not the valid-subscription predicate. Preserve conjunctions
  with old inline conditions and existing groups. Do not convert pre-upgrade
  open legacy coupon drafts, including incomplete empty ANY/ALL drafts. The
  Owner explicitly approved their disposal at authorized migration.
- Reconcile old target_type/target_id into canonical scope, preserving any
  existing scope conjunction. Exact plan and category restrictions map to the
  corresponding IDs. The old server restriction used the plan's stored server;
  the new server dimension uses the actual checkout server. Do not equate them
  blindly. A snapshot of plan IDs is not dynamically equivalent if plans can
  change. Where the intended mapping is not equivalent, retain private original
  evidence and obtain explicit owner disposition before future use.
- Set legacy audience/target columns to neutral values only after the mapping
  is verified. All coupons needing future execution must have a valid explicit
  canonical rule_config. Reconcile historical/expired definitions before any
  reactivation; retain the historical evidence. Do not introduce a legacy
  execution branch. Clear superseded coupon editor sessions during migration;
  preserve applied receipts and other required operation evidence.
- Check external personal-offer discovery, notably CRM consumers of the former
  audience_type=user contract. Per the Owner's revised sequencing,
  [CRM #38](https://github.com/ach1992/achbot-growth-analytics/issues/38)
  owns compatibility and qualification after bot release publication. Hand
  off the released contract; do not make CRM compatibility a prerequisite
  for publishing the bot release or retain a legacy adapter for CRM. Record
  the known compatibility gap; do not claim CRM is already qualified.

## Authorized cutover

Fence admissions and administrative writes, drain active work, preserve the
existing coordinator and take a fresh private runtime/config/database
backup. Verify integrity and independent restore before changing data.
Apply only the reviewed rule mappings and approved draft dispositions using
an authorized operator procedure on the fenced installation. For campaigns
and coupons using the retired
authoring path, store the selected named-group IDs in rule_config.segments,
remove rule_config.audience and normalize audience_type to all and
audience_user_id to NULL. Explicit all customers is valid only if the old
effective predicate was all customers. Keep the same rule identity, title,
benefits, schedule, remaining quota, priority, stack setting and lifecycle.
Advance the normal revision/state identity so stale previews cannot apply.
Delete the inventoried affected pre-upgrade open legacy coupon drafts,
including create/edit drafts, and verify that none remain. Do not delete
new-format drafts, live rules, applied drafts or completion receipts; never
replay an applied draft. Other modes and applicable campaign draft
dispositions are unchanged. Clear only superseded commercial editor
navigation; no draft payload retention in the new editor is required. The
protected pre-upgrade recovery backup remains intact.

Compare before/after configuration with the reviewed mapping. Repeat the
inventory (including API/automation/integration dependencies); resolve any
remaining incompatible future rule or open legacy coupon draft and verify
other required consumer reconciliations. Record the deferred CRM handoff.
Keep historical rule evidence and original quote attribution, redemptions,
holds, invoices, service operations, financial ledger, adjustment and
delivery records intact; do not rewrite their predicates, identities or
amounts. Check exact row/digest equality for unaffected evidence while
fenced. Original admitted operations retain their sealed terms; an
unadmitted quote must be revalidated through the existing admission path.
Exercise the new workflow and existing purchase/renewal paths in isolated
QA. Confirm readiness and health before resuming admissions. An unresolved
migration, incorrect amount, widened audience or changed history blocks
reopening, not an automatic fallback to a legacy engine.

## Recovery

Before reopening admissions, restore the verified original runtime,
configuration and database together if reconciliation fails; recheck
readiness, original revisions and evidence before un-fencing. After
admissions have resumed, do not blindly restore an earlier financial
database snapshot: fence again, preserve new committed operations, and
use a reviewed recovery plan that reconciles post-cutover transactions.
Retain private backups, approved mappings, checksums and outcome evidence.
No production inventory, mapping approval, migration, release or cutover
is implied by implementation or this document.
