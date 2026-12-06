# Current source validation (PHP 8.5)

The project requires the GitHub Actions status `php85-validation` in
[.github/workflows/ci.yml](../.github/workflows/ci.yml). It validates
the current source, not an installed bot. The executable check roster,
required case names and invocation details are owned by
[`tools/ci_quick.py`](../tools/ci_quick.py); actual results and timings
belong to the exact Actions run. Do not maintain duplicate historical test
matrices or rerun previously validated unaffected behavior. Reused evidence must be explicitly linked and verified.

## Required gate

The workflow reports source validation; it does not itself configure GitHub
branch protection or authorize a merge. Platform enforcement is a separate
repository setting. A PR run validates its exact source HEAD/tree. When
the integration target advances and the resulting merge tree differs from
that source tree, the source PASS is not proof of the combined tree.
Reconcile the effective candidate and target through the existing
independent-review and Owner integration gates. On main, prior PR evidence
is reusable only for the matching original base and identical resulting
tree; otherwise the actual main change receives ordinary validation.

The workflow plans impact from the exact PR base/candidate or main push
before/after commit, using Git rather than commit-message claims.
[`tools/ci_impact.py`](../tools/ci_impact.py) owns the semantic module
and cross-module suite associations. Test-only changes follow transitive
local imports and named fixture references. Runtime paths also select
directly referencing suites and lightweight presentation/source audits.
The plan records both selected and skipped checks and affected lint files.

- Documentation-only changes (including the acceptance scenario guide)
  and identical trees execute no runtime tests. Existing explicitly
  opt-in benchmark/probe/simulator edits with no registered test consumer
  do not trigger unrelated product tests. Scenario JSON changes select
  the offline driver validation, including glob-discovered scenarios.
  Optional Telegram dependency changes select that same offline check;
  actual Telethon compatibility remains separately qualified when used.
  Existing ordinary full-line comments in shared Python CI tools also
  skip functional checks and packaging when exact non-comment text, AST
  including positions and type comments, file mode, and literal fixture-name
  dependencies are unchanged. Shebang, encoding and directive-like changes
  retain ordinary validation. Existing Python test and fixture tools can also
  skip ordinary comment-only edits (including inserted/deleted comment lines
  and inline comments) when masked source, AST, mode and dependencies agree.
  PHP token-equivalent comment/formatting
  changes and declarative catalog display-only value edits with the same keys, parameters and markup/URL
  structure also execute no functional suites. A runtime-byte change still builds
  and verifies the exact candidate ZIP. A docs-only PR follow-up with
  verified earlier evidence does not rebuild that unchanged runtime.
- The content classifier in `tools/ci_content.py` parses PHP tokens without
  executing the application. Text-command labels, structural catalog edits,
  executable changes and unrecognized syntax are not classified as harmless.
  Comment boundaries literally referenced by current fixtures retain normal
  validation if their presence, code-relative position, required literal
  newline prefix or lexical context changes (for example, a standalone
  boundary moved inside a block comment).
- Known runtime and test-tool changes run affected suites, with PHP and
  the SHA256-verified MariaDB fixture toolchain prepared only if required.
  Whole-catalog/source audits are selected for relevant presentation
  expressions, not every unrelated database or service change.
  Edits to unregistered standalone test drivers with no active suite
  dependency do not trigger product suites. A display-only label can change
  language, ordinary acronyms and literal punctuation without a functional
  test; labels consumed as input commands and actual template substitution
  markers are different behavioral dependencies. The behavioral catalog
  ownership map covers cancellation/back routing and the exact matching
  configuration-message template/removable section, including one-sided
  wording edits. The existing simple-server-display suite checks actual
  empty, hidden and visible config output against the current catalog.
- `tools/ci_previous.py` verifies a prior successful same-repository PR run,
  its required final job, exact source/tree, original comparison base,
  validator identity and report artifact. On the same PR, a proven
  ordinary comment-only validator delta also preserves validator identity;
  an executable or unproven validator change invalidates reuse. An
  ancestor's verified evidence is reused and only its delta is planned. On main, a merged PR's
  evidence is reused only when the resulting Git tree is identical and
  the original base matches the push's before SHA. Missing or mismatched
  evidence falls back to ordinary selection. The run and job head SHAs
  and artifact report bind historical source identity; GitHub may update
  the PR association to its latest head. Reuse is not a claim that
  skipped suites ran on the new commit. The plan separates the current
  package build from the inherited package obligation on main
  (`package_on_integration`); a skipped PR package must not erase that
  obligation when the identical tree is integrated.
- Shared contracts (database schema, bootstrap, ledger, checkout admission,
  shared Telegram transport and structural catalog changes), added/deleted
  runtime files, unknown paths/base and CI machinery changes not proven
  nonbehavioral fall back to the full current roster. A packager-only change
  runs the planner, installed-runtime verifier and payment readiness, then
  verifies the package against the independently enumerated tracked PHP paths.
  Manual workflow
  dispatch requests full validation explicitly.
- Broad plans partition the selected suites across independent hosted
  runners using observed suite-duration hints; small plans use one test
  runner and empty plans use none. Within each runner, the default
  worker count follows available CPU affinity up to the existing
  four-worker preference; `ACHBOT_CI_WORKERS` can override it. The final `php85-validation` job
  verifies every planned shard's exact head/tree, plan, successful status,
  disjoint complete roster and compatible PHP evidence, then packages
  when required. [Measured scheduling weights](../tools/ci_timings.json)
  are declarative: changing only these weights runs the planner tests, not
  the functional roster or package build. Their shape, registered suite
  identities and exact partition are checked. The planner needs history
  for comparison and prior evidence; only the schema-migration shard
  needs historical Git objects for execution. Other shards and the final
  gate use shallow exact-HEAD checkouts. The aggregate report records
  each shard duration and the longest shard elapsed time.
- Service execution is a semantic family with independent current-core
  (strict/nonthrowing MySQLi), commerce, name occupancy, original-payment
  actions, delivery identity, report revisions, large-report and payment
  matrix units, plus independent plan recovery, resolution and referral units.
  Common service engine changes cover the family; proven
  leaf routes and retention handlers select only the relevant sections.
  Shared storage policy/lease changes cover actual maintenance consumers.
  CI verifies each unit's section/mode and required named cases.
  [Matrix coverage](../tools/service_matrix.py) covers every payment-method
  and route pair with actual funded execution, fault recovery and delivery.
  Wallet exercises every route in both SQL modes (including abandoned
  draft retention); non-Wallet methods rotate modes across the two matrix
  sections. Independent dual-mode payment, ledger and failure suites remain.
  The original exhaustive diagnostic is available by running each matrix
  section explicitly in strict and off modes. The developer driver's
  default `all` runs the original non-matrix sections; CI runs the
  registered sections independently. Single-database fixtures initialize only the database used
  by their scenarios; actual cross-database tests retain both.
  Coordinator-only changes run the actual coordinator fixture; changes to
  warning/deletion and broadcast checkpoint worker bodies select the actual
  worker suites, not coordinator tests that replace those bodies with stubs.
- DELETE reconfirmation has independent callback, recovery, claims and
  scheduled-Cron units. Full invocation retains all 40 case occurrences;
  CI verifies each section's exact named multiset. Actual timeout cases
  remain; lost-ACK-only cases use real interrupted loopback responses.
- Gateway checks separate original-source differential evaluation from the
  current administrative editor. The composition suite additionally runs
  exact migration/recovery, existing-document roster evolution,
  source-registration extension with the actual Contact route, SQL-count
  and lock-scope measurements. The current editor suite owns prompt
  generation recovery and HTML-mode notice coverage (including literal
  administrator input), replacing retired gateway notice producers.
  All use private socket-only databases.
- Customer-route checks are independently selectable as checkout, content,
  catalogue administration and shared commerce. The original all-section
  diagnostic remains available. Customer, checkout and promotion scenarios share a separate route driver
  (not another suite's scenario file). Those scenarios and the referral,
  sales-discount and subscription-action fixtures use the same exact-source
  extraction helper. Extract required PHP functions once per fixture; each
  request still runs in an isolated PHP process on the real current route.
- Existing loopback bootstrap/privacy, per-install webhook authorization and
  direct backup-module denial checks are registered without database setup.
  Current subscription presentation covers the active provider, native
  parser/opaque auxiliary URL invariants and retired-provider denial.
- Source-real suites use disposable socket-only databases and owned
  loopback peers; never live merchants, Telegram, providers or customer
  databases. Initialize from the canonical schema. Keep the registered
  named cases, negative controls, actual SQL modes, isolated processes
  and explicit proof requirements in the executable roster, not another
  prose matrix. Current selection is conservative semantic ownership;
  update associations when moving behavior. An affected run is not full
  coverage and a skipped check is not a passed check.
- The rendered browser login fixture uses Node.js standard-library
  DOM/transport/timer doubles with current PHP JSON responses; no browser
  framework or historical byte snapshot. Copy approval belongs to source
  review. Preserve the current escaping, callbacks, semantic outcomes
  and original financial/Native/transport assertions.

- Build and verify the clean exact-head runtime ZIP, manifest and
  SHA256SUMS with `tools/package_current.py`; publish CI report and
  runtime artifact for that commit. Successful tests without required
  packaging are not a successful full gate.
- Retain current regressions, including the v0.12.7-to-current migration
  and populated restore rehearsal for still-deployed source schemas.
  Completed v0.12.5/v0.12.6/RC1 migration evidence and the old Native
  counterexample belong to immutable Git history, not recurring CI.
  Historical presentation hashes, prior source execution, retired-handler
  text inventories and duplicated fixture checks are not recurring gates.
  Current behavioral and source ownership checks remain active.

Discount changes require disposable current-schema route and funding
coverage: non-consuming application, last-slot contention, insufficient
Wallet, external hold/reopen/expiry, late settlement and replay, full
refund with no delivery, partial/uncertain resolution, stale controls,
admin allowance changes, and preservation of historical usage. Source
validation does not authorize a live migration or production test.

## Local use

Discover the current focused commands, proof modes and prerequisites directly
from the executable roster (no test execution or dependency installation):

```sh
python3 tools/ci_quick.py --list-suites
```

From a clean exact-source checkout with PHP 8.5, matching extensions,
MariaDB fixture binaries and Python 3 (Node.js is used only by the login
JavaScript fixture; the hosted image already provides it):

```sh
python3 tools/ci_quick.py --report /tmp/achbot-ci-quick.json
```

To inspect or execute the exact affected plan from a known base commit:

```sh
python3 tools/ci_quick.py --base "$BASE_SHA" --plan /tmp/achbot-ci-plan.json
python3 tools/ci_quick.py --base "$BASE_SHA" --report /tmp/achbot-ci-quick.json
```

Use full validation for release readiness and when the impacted scope
cannot be established. The artifact and workflow summary distinguish a
full current roster from an affected or no-runtime-change plan.

For a targeted high-risk or failing scenario, run its actual current
fixture and inspect its real output. Example:

```sh
python3 tools/test_wallet_first_manual.py --run-disposable
```

Inspect the fixture's current CLI and prerequisites before using it.
Keep additional tests focused on changed risk. Retired implementation
suites are not current acceptance targets. A failed test is evidence, not automatically a source
defect or a flaky result. Diagnose the specific case; only rerun when
supported by actual evidence and retain the original outcome. Review and
validation bind an exact source identity; docs-only deltas do not change
reviewed functional blobs.

## Optional real Telegram functional acceptance

Use the [acceptance scenario catalogue](../tools/ACCEPTANCE.md) to select
cross-layer journeys and fault variants. Keep actual installed evidence in
the active acceptance issue, not the product specification.

The opt-in [Telethon driver](../tools/telegram_e2e.py) tests text and
keyboard behavior through real user messages and callbacks, not fabricated
webhook updates. It complements the existing deterministic PHP/MariaDB
fixtures; it does not run on a live merchant/provider, replace the
ledger assertions or certify visual layout. Normal CI runs its offline
driver regressions without Telethon, credentials or network calls.

Use a dedicated, operator-owned, authorized test user and isolated bot
with a fresh disposable canonical-schema database, synthetic providers,
known actor roles and test plans, and no other concurrent chat activity.
The official [Telegram bot testing guide](https://core.telegram.org/bots/features#testing-your-bot)
describes a separate test bot in the main network and the isolated Test
Network. The latter requires an authenticated test-network user and bot,
plus verification of AChBot's environment-specific method/file transport.
Do not point the runner at Chili, Hell or Vivan as a substitute for that
isolated setup; any controlled installed acceptance is a distinct
Owner-approved operation.

Install the pinned test-only dependencies in an isolated Python 3.11+
environment; no runtime ZIP or database migration changes:

~~~sh
python3 -m venv .test-results/telegram-e2e-venv
.test-results/telegram-e2e-venv/bin/python -m pip install -r tools/telegram_e2e_requirements.txt
.test-results/telegram-e2e-venv/bin/python tools/test_telegram_e2e.py
python3 tools/telegram_e2e.py --validate-only tools/fixtures/telegram_e2e_admin_draft.json
~~~

The runner deliberately does not register or authenticate an account.
The operator supplies an already authorized Telethon session and its app
configuration through a private, operator-controlled local environment:
`ACHBOT_E2E_SESSION` (absolute existing .session file outside checkout,
0600), `ACHBOT_E2E_API_ID`, `ACHBOT_E2E_API_HASH`,
`ACHBOT_E2E_ACTOR_ID`, `ACHBOT_E2E_BOT_ID`, and `ACHBOT_E2E_BOT` (the
dedicated bot username). Do not paste credentials or session data into
chat, put them in commands/history/CI artifacts, or commit them. Protect
the containing directory and session sidecars; revoke the dedicated
session when no longer needed. A Web/Desktop login is not itself a
Telethon session.

Once the independently authorized test instance and actor exist:

~~~sh
.test-results/telegram-e2e-venv/bin/python tools/telegram_e2e.py tools/fixtures/telegram_e2e_admin_draft.json
.test-results/telegram-e2e-venv/bin/python tools/telegram_e2e.py tools/fixtures/telegram_e2e_customer_home.json
~~~

The first scenario requires a fresh operator draft fixture and tests
navigation, title, save and resume without activation; the second
requires a nonstaff, nonagent customer with ordinary onboarding
completed. Use separate actor configurations. Start with a clean fixture
for each replay; do not rerun a timed-out or partially applied journey
until its actual bot/database state has been reconciled.

Each scenario is an ordered JSON array of `action` (send/click),
`value` (literal text or exact visible button label) and `expect`
(contains/buttons, optional mode new/edit/either/callback).
The driver pins actor and bot identity, distinguishes fresh replies
from changes to the current message, checks expected text and buttons,
and reports an uncertain transport acknowledgement separately from
observed readback. It does not replay a failed action. Configure timeout
and poll interval for the actual test environment; explicit Telegram
rate-limit responses stop the journey rather than being hidden.
Output is structured step/message identity and text digest, not raw
chat, credentials or payment data.

The committed scenarios are initial functional probes, not proof of
the full campaign, commerce or reporting matrix. A successful runner
result is only the Telegram expectation result; correlate with the
existing source-owned database/ledger assertions, actual installed
version, Native observations and role-specific state before accepting
each business case. Extend only for real remaining scenarios, including
media/receipt and multi-actor flows; they can first be qualified in the isolated simulator.
Keep deterministic recovery/interleaving tests in their existing owners.

## Optional stateful Telegram simulator acceptance

Use [tgfake v1.6.0](https://github.com/EvilFreelancer/tgfake/tree/v1.6.0)
as the current qualified offline interaction backend for AChBot's existing
journeys. It preserves chat/message state,
supports real HTTP Bot API calls and webhook delivery with a secret, file
bytes, exact-label callbacks, and targeted response faults, including a
disconnect after the effect has been applied. No phone number, Telegram
account, BotFather token or real Telegram network is needed.

Obtain the versioned Linux binary from its publisher and verify the
archive against the release checksums. The evaluated linux-amd64 archive
SHA256 is `edb40e4e3a23119d5c46c0716da4ebf3befc1a128ec8bbaf86929943e82767d7`.
Use an owned isolated environment with PHP 8.5, its required extensions,
Python 3 and the MariaDB fixture toolchain. The simulator is not shipped
in the bot runtime ZIP and is not a mandatory normal-CI dependency.

```sh
python3 tools/test_telegram_simulator_e2e.py --run-disposable --simulator-binary /path/to/tgfake
```

The harness creates fresh socket-only canonical-schema databases and an
ephemeral runtime with synthetic configuration. Both HTTP listeners bind
to loopback. It registers a secret-authenticated webhook and exercises
actual `bot.php`, `config.php`, Telegram transport and database state;
the same JSON journey definitions are shared with Telethon. The initial
qualification covers customer navigation (two steps), admin draft save/
resume (eleven steps), actual ingress and webhook configuration, financial
state invariants, multipart upload and byte-exact file retrieval. The expanded
qualification also exercises two independent administrator identities, exact
original operation-detail messages, manual approval/rejection and ledger
invariants through authenticated webhooks. These are seeded receipt journeys,
not full customer checkout acceptance. Processes
and disposable fixtures are cleaned up after the run. No real customer,
provider, merchant, Telegram identity or production configuration belongs
in this environment. Keep the simulator control API private.

The simulator does not prove Telegram's actual rendering, HTML parser,
rate limits, network delivery, client semantics or provider behavior.
At v1.6.0 it does not implement `pinChatMessage`/`unpinChatMessage`;
preserve the existing deterministic broadcast regressions and do not
substitute generic success for missing API behavior. Use the simulator to
extend functional journeys, and keep real-network/installed acceptance
and existing deterministic ledger, concurrency and recovery tests separate.

### Acceptance evidence boundary

General-purpose Telegram tooling evaluation belongs outside AChBot. Keep
this guide limited to the bot's reproducible tests and their evidence.
The canonical [#252 continuation](https://github.com/ach1992/bot-refactor/issues/252#issuecomment-7267806084)
records current AChBot qualification, run identities and remaining bot-specific
acceptance. No additional normal-CI dependency or duplicate journey suite is
required. Pin/unpin and targeted fault recovery remain separate qualifications.

Distinguish the [official dedicated Test Network](https://core.telegram.org/bots/features#dedicated-test-environment)
(real Telegram test infrastructure, separate account/bot, test endpoint)
from the [official Local Bot API Server](https://core.telegram.org/bots/api#using-a-local-bot-api-server)
(real Telegram transport, not an offline simulator). Local Bot API
absolute file paths are not qualified by the current AChBot transport.
Telethon/real-client acceptance requires an independently authorized
test identity. Neither it nor a personal Telegram account is a
prerequisite for offline functional testing. Keep real Telegram,
installed Chili, simulator and R3 Native evidence separate.

## Package and operational boundary

From the clean committed source at the intended release commit, choose a
fresh private directory outside the checkout:

```sh
python3 tools/package_current.py create --output /private/release/achbot-runtime.zip
python3 tools/package_current.py verify \
  --zip /private/release/achbot-runtime.zip \
  --manifest /private/release/achbot-runtime.zip.manifest.json
(cd /private/release && sha256sum achbot-runtime.zip achbot-runtime.zip.manifest.json > SHA256SUMS)
```

The ZIP and manifest must match that commit/tree, every tracked executable
runtime member and the consolidated root `LICENSE`. The repository's
`LICENSE`, `LICENSES/` and `THIRD-PARTY-NOTICES.md` remain canonical source
inputs; the runtime ZIP includes only the combined `LICENSE`, containing
their verbatim documents with separate headings. Its manifest records
the source blob identities and the assembled file's digest, while
executable files retain exact Git-blob identity. License-notice-only
edits require an exact package but no functional test or PHP/MariaDB setup.
The preferred PHP QR Code source and merge tool are included in the matching
repository source, not the served runtime. The planner regression proof
rebuilds that library and checks byte-for-byte identity. When publishing
a release, accompany the runtime ZIP with access to its exact corresponding
source archive (including build scripts and component source), excluding
private configuration and customer data. Verify the archive and checksums
before release; do not rename or reuse another candidate's manifest as proof. Use [fresh installation](FRESH-INSTALL.md) and [installed-runtime
diagnostics](INSTALL-DIAGNOSTICS.md) for the selected release's matching
schema and source. Source test results never authorize a real financial,
Native, Telegram, Cron, migration or deployment effect. Maintain distinct
publication and installed acceptance in [#204](https://github.com/ach1992/bot-refactor/issues/204)
and [#183](https://github.com/ach1992/bot-refactor/issues/183).

Current subscription-action and agency tests cover both SQL reporting modes,
literal scoped search, actual private update identity and stale editor
ownership, verified/uncertain Native rotation with read-only recovery,
original credential delivery guards, original event recovery, concurrent
agency decisions, atomic rollback, and preserving independent discount
scopes. Onboarding covers the original notice's recipient-specific recovery
and no repeated completed event. These are disposable-source proofs, not
an installed Telegram or provider acceptance.

Current storage validation includes two independent databases on the same
MariaDB instance in MySQLi strict/off modes, and a synthetic, independently
restored pre-hygiene source projected into the consolidated current schema.
See [current storage and isolation](CURRENT-STORAGE-HYGIENE.md).
