# Current source validation (PHP 8.5)

The required GitHub Actions status is `php85-validation` in
[.github/workflows/ci.yml](../../.github/workflows/ci.yml). It validates
the current source, not an installed bot. The executable check roster,
required case names and invocation details are owned by
[`tools/ci_quick.py`](../../tools/ci_quick.py); actual results and timings
belong to the exact Actions run. Do not maintain duplicate historical test
matrices or claim that a previous run proves a changed candidate.

## Required gate

- Check out the exact candidate commit. One PHP 8.5 runner and a
  SHA256-verified MariaDB fixture toolchain run source-real tests using
  disposable socket-only databases and owned loopback peers. No live
  merchant, Telegram, provider or customer database.
- Exercise current ledger, opening balances, receipt credit/funding,
  hosted/manual/SMS/gift evidence, immutable quotes, discounts/eligibility,
  shared Native/service operations, original identity, recovery and
  independent delivery. Include original once-only effects, uncertain
  response/commit, concurrency, historical workflow retirement and
  registered test-only extensions. Do not require retired executor drivers.
- Initialize disposable fixtures directly from the canonical current schema;
  verify the current table roster and mandatory
  indexes/constraints, omitted tables/columns, strict/nonthrowing
  MySQLi modes and current settings defaults. Readiness tests bind the
  exact manifest/installed source and structural prerequisites, not
  private keys or actual remote availability.
- Cover current nonpaid provisioning, import/name occupancy/aliases,
  deletion, scoped access/plan changes, lifecycle, wallet adjustments/
  transfers, staff and actor permissions, reporting, Cron isolation,
  admin/customer route behavior, browser output and Telegram projection.
  Preserve exact approved Persian catalog/Telegram wire behavior with
  explicit current amendments and negative parity controls.
- Preserve named current regressions for direct-gift claim serialization,
  physical-alias holds and atomic SQL failure; scheduled-gift frozen membership,
  restart/hold, bounded chunks and concurrent worker completion; automatic
  database backup dump validation, native ZIP, private files and credentials,
  failed delivery/retry scheduling and process locks, real default-size multipart
  reconstruction, stable partial-progress recovery, destination isolation, invalid-manifest retirement, uncertain read/write and checkpoint retry;
  manual receipt cancellation across all six checkout families and six receipt
  variants, delayed photo/typed input, opening-generation ownership, recovery notice restart, duplicate draft selectors, transport failures and both ordered overlapping admission/cancellation outcomes; and payment editor
  chain-address validation, atomic failure/retry and independent field writes.
  Use the real current PHP routes/workers on disposable canonical-schema
  databases, with loopback Native/Telegram fixtures where needed.
- Build and verify the clean exact-head runtime ZIP, manifest and
  SHA256SUMS with `tools/package_current.py`; publish CI report and
  runtime artifact for that commit. Successful tests without required
  packaging are not a successful full gate.
- Only the workflow's proven `README.md` and `docs/**/*.md` documentation-only
  diff can skip runtime checks. Unknown changes and other paths
  (including AGENTS.md) run the normal gate. No obsolete tests are
  revived merely to preserve historic compatibility.

Discount changes require disposable current-schema route and funding
coverage: non-consuming application, last-slot contention, insufficient
Wallet, external hold/reopen/expiry, late settlement and replay, full
refund with no delivery, partial/uncertain resolution, stale controls,
admin allowance changes, and preservation of historical usage. Source
validation does not authorize a live migration or production test.

## Local use

From a clean exact-source checkout with PHP 8.5, matching extensions,
MariaDB fixture binaries and Python 3:

```sh
python3 tools/ci_quick.py --report /tmp/achbot-ci-quick.json
```

For a targeted high-risk or failing scenario, run its actual current
fixture and inspect its real output. Example:

```sh
python3 tools/test_wallet_first_manual.py --run-disposable
```

Inspect the fixture's current CLI and prerequisites before using it.
Keep additional tests focused on changed risk; do not repeatedly run old
V0–V9/RC suites. A failed test is evidence, not automatically a source
defect or a flaky result. Diagnose the specific case; only rerun when
supported by actual evidence and retain the original outcome. Review and
validation bind an exact source identity; docs-only deltas do not change
reviewed functional blobs.

## Optional real Telegram functional acceptance

The opt-in [Telethon driver](../../tools/telegram_e2e.py) tests text and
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
as the current primary offline interaction backend. Complementary tool selection
remains provisional pending their acceptance and measured benefit. It preserves chat/message state,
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

### Complementary tools and evidence boundary

Pinned source and release comparison (2026-12-01):

| Tool | Verified source behavior | Practical qualification and role |
| --- | --- | --- |
| [tgfake v1.6.0](https://github.com/EvilFreelancer/tgfake/tree/v1.6.0) (89fc22be) | Explicit stateful method handlers; unsupported methods rejected; secret-authenticated webhooks, media/file bytes, targeted response faults including after-apply disconnect. No pin/unpin. | AChBot 19/19 at c5b6b03f. Primary functional backend; targeted after-apply fault still needs an end-to-end AChBot test. |
| [Simula v0.1.2](https://github.com/laraXgram/Simula/tree/v0.1.2) (19627df4; pre-release) | Rust API, SQLite state, React client, secret header delivery and retry; pin handlers update non-private chat state. No deterministic after-apply fault mechanism established. | Publisher binary smoke: two private users, send/edit/delete, edit after delete and unknown method rejected; valid private pin rejected (400). Candidate for complementary browser and group-chat testing, not a replacement for tgfake. |
| [telegym v0.11.0](https://github.com/kolomiichenko/telegym/tree/v0.11.0) (25a2a1b7) | Stateful explicit handlers and secret webhooks; k6, metrics, configurable rate limits/latency and random faults. [Generic dispatcher](https://github.com/kolomiichenko/telegym/blob/v0.11.0/pkg/mock/dispatcher.go) returns generic successes without store mutations. | Publisher binary smoke: nonexistent pin and unknown method return success; nonexistent forward returns a fabricated message ID absent from the message store. Use only qualified explicit methods for load tests if a workload justifies it. |
| [telegram-sandbox](https://github.com/Cookiebot-Team/telegram-sandbox/tree/a405a6867b9ab43d7b0b70ea24602a388827be28) | Its webhook registration returns success but intentionally does not deliver webhooks; polling-only. | Source only; incompatible with current AChBot webhook acceptance without adaptation. |
| [tg-mock v0.2.2](https://github.com/watzon/tg-mock/tree/v0.2.2) | Generated API responses and contracts. | Source only; no demonstrated advantage for these stateful journeys. |

The published Simula and telegym archives were SHA256-verified. Both
smokes used fresh loopback-only processes, synthetic users and disposable
state; neither establishes complete AChBot acceptance. Raw smoke results
are retained in the dedicated simulator guest at
`/home/achbot-sim/runtime/comparison/{simula,telegym}-smoke.json`.
The canonical execution state and run identities are in
[#252 continuation](https://github.com/ach1992/bot-refactor/issues/252#issuecomment-7267806084).
No additional normal-CI dependencies, runtime frameworks or duplicate
journey suites are required. Browser fidelity, comparative load/resource
benchmarks, complete method/side-effect coverage and additional fault
recovery remain open. Pin/unpin in actual private chats still requires
separate genuine Telegram acceptance or deterministic focused coverage.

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

The ZIP and manifest must match that commit/tree and every tracked runtime
member. Verify the archive and checksums before release; do not rename or
reuse another candidate's manifest as proof. Use [fresh installation](FRESH-INSTALL.md) and [installed-runtime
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
