# Sales campaign eligibility upgrade (#252)

Authority: [approved campaign contract](https://github.com/ach1992/bot-refactor/issues/252#issuecomment-7570299199), Decision 4. This is an operator procedure, not an automatic migration or permission to upgrade a deployment.

## Before an authorized upgrade

1. Inventory each installation separately with the read-only
   [SQL inventory](../tools/sales_campaign_252_inventory.sql). Keep private
   row-level results and original definitions in the protected recovery
   location; report only aggregate counts, status, verification results and
   unresolved rule identities to the project. Never assume an empty inventory.
2. Review all campaign lifecycle states, open drafts, referenced group
   identities/revisions, unavailable references and malformed definitions.
   Record the exact previous predicate, scope, dates, priority, capacity,
   status and draft revision. Do not treat an ended/archived rule as an
   active rule. Reconcile the author's open drafts individually; do not
   replace a saved revision with an unreviewed working copy.
3. Inventory integration dependencies read-only, not only database rows.
   Inspect the installed API contracts/routes and enabled integrations,
   automation definitions, scheduled jobs, imports/exports and operator
   scripts for consumers of campaign eligibility (including
   `audience_type`, `audience_user_id`, `rule_config.audience` and
   open-draft payloads). Record consumer identity, owner, actual installed
   version/configuration, affected read/write contract, and any queued
   operation or payload that could still use the retired representation.
   Distinguish immutable historical readers from future rule authors.
   Confirm absence with the inspected route/configuration/job inventory
   rather than assuming no consumers exist. Reconcile every affected
   consumer to the group-only contract, rehearse its interaction and
   preserve historical readers. An unavailable inventory or unresolved
   dependency is a cutover blocker. Do not publish credentials or customer
   payloads in the project record.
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
   Record the reviewed mapping per campaign and draft, integration dependency inventory and reconciliation evidence. No compatibility
   adapter or automatic conversion is part of the runtime.

## Authorized cutover

Fence admissions and administrative writes, drain active work, preserve the
existing coordinator and take a fresh private runtime/config/database
backup. Verify integrity and independent restore before changing data.
Apply only the reviewed rule/draft mappings using an authorized operator
procedure on the fenced installation. For campaigns using the retired
authoring path, store the selected named-group IDs in rule_config.segments,
remove rule_config.audience and normalize audience_type to all and
audience_user_id to NULL. Explicit all customers is valid only if the old
effective predicate was all customers. Keep the same rule identity, title,
benefits, schedule, remaining quota, priority, stack setting and lifecycle.
Advance the normal revision/state identity so stale previews cannot apply.
An incompatible open draft must be explicitly reconciled or recreated by
its authorized owner against the current rule revision; retain completion
receipts, never replay an applied draft. Clear only superseded campaign
editor navigation after preserving any required private working evidence.

Compare before/after configuration with the reviewed mapping. Repeat the
inventory (including API/automation/integration dependencies); resolve any remaining incompatible future rule, open draft or consumer.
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
