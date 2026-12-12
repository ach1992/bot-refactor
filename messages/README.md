# AChBot message editing

Only **two files contain editable bot/PHP payment-page copy**:

- `fa/user.php`: customer and agent messages, customer buttons and harmless shared labels/date words.
- `fa/admin.php`: administrator controls, operational reports and administrator-only diagnostics.

Both files have named topic sections. Search for the current sentence, then edit its value in place. Keep the stable key, parameter names and placeholders unchanged (for example: {amount}, USER-ID, PRICE-TOMAN or CONNECT-LINK). The former global $mainValues and $buttonValues runtime arrays are removed. PHP consumers resolve source copy through `messages/loader.php` and its lazy `achbotCurrentMessage()` entrypoint, which delegates per-installation copy to `src/Admin/InstanceContent.php`. Neither is an additional editable text source. The obsolete `settings/values.php` facade remains removed.

Classify editing placement from the actual recipient, including forwarded support reports and shared controls; a route filename alone is not an audience. Choose status/action emoji from the complete outcome and action, not an isolated word such as success, unsuccessful, delete or duplicate.

File placement does not authorize a recipient. Existing actor/owner checks and explicit destinations decide whether a message may reach a user or administrator. A harmless shared label lives once in `user.php`, even when administrators also see it. Shared administrator-only labels live under the same logical `labels` topic in `admin.php`. Reuse an existing semantic owner for genuinely equivalent labels/templates, preserving exact wording, parameters and parse mode. Identical text alone does not establish equivalence: input-command captions, independent business statuses, and context-specific fragments may have different owners. Never move an operational diagnostic into a customer message to help troubleshooting.

## Presentation conventions

- Use spaced em dash (—) for titles/qualifiers and item/status labels,
  spaced pipe (|) for parallel compact facts, and directional arrows only
  for actual navigation or direction. Preserve punctuation, syntax, URLs,
  literal data and operator-authored content; never globally replace dots.
- Use ASCII digits (`0`–`9`) in bot-owned visible numbers and examples. Keep dates, amounts, IDs and units meaningful; never rewrite customer-supplied names/messages or protocol payloads merely for appearance.
- A complete message or control may start with one relevant emoji. Reuse the same cue for the same task: `💰` wallet, `💳` payment, `📋` subscriptions/plans, `📦` volume, `📅` time, `💬` support, `🔎` search, `🔙` back, `♻️` renewal, `🔄` refresh, `✅` confirmed success, `⚠️` uncertainty or a problem, `❌` cancel and `⛔️` access denial.
- Use 🎫 شناسه عددی for numeric Telegram identities (not invoice IDs or
  subscription identifiers). Report presentation uses Asia/Tehran while
  retaining original technical timestamps and log evidence.
- Do not stack emoji, decorate both ends of a heading, or add emoji to date words, units, continuation fragments, URLs or data labels indiscriminately. A flag or joined emoji is one glyph and must remain intact.
- Telegram text and captions use HTML, escaping dynamic values once. Buttons and callback alerts remain plain text. Use `<b>` for headings/important amounts and `<code>` for copyable IDs/addresses only in HTML messages. Many entries are fragments; check the complete message before changing tags. See [Telegram presentation](../docs/TELEGRAM-PRESENTATION.md) for shared rendering.
- Keep Owner-approved wording and intentional deterrence/expectation-setting messages unchanged, including the five-subscription warning, the 3/30-minute review guidance and receipt/referral warnings. Preserve their use in applicable live presentation paths, not just their catalog values. Do not infer a new hard limit, SLA or automatic enforcement from such copy. Use the same established customer receipt-review message for automatic and manual processing, including recoverable API outages; keep backend status distinctions in staff/diagnostic views, and expose only customer-relevant outcomes or next actions. Any change to established visible wording or formatting requires the Owner’s specific approval of the exact before/after and reason; semantic sharing with unchanged output is allowed. A payment or delivery with an unknown result remains under review; never imply confirmed success, rollback or refund without evidence. The v0.12.1 installed acceptance amendment in #236 authorizes the shared independent wallet top-up result with the exact Owner-approved text/two evidence-safe navigation actions, consistent staff report fact-line emoji, shared bulk selection prompts, and the QR-guidance emoji change. An unavailable pre-dispatch API check no longer appends a redundant status row to an actionable manual receipt; the private evidence and attention inbox remain authoritative.

## Runtime API and evidence

Require `messages/loader.php` once. It needs no private config, database or bootstrap. It loads only the two fixed audience files, rejects duplicate cross-file keys and retains the existing logical `topic.stable_key` API:

```php
achbotMessage('topic.stable_key', ['amount' => $displayAmount]);
achbotMessages('legacy_messages');
achbotMessageTopics(); // Logical sections; independent of physical filenames.
```

Substitution is explicit and one-pass. Missing/extra parameters and unknown keys are programming errors. Existing callers retain escaping and dynamic expressions. `achbotMessageHtml` escapes every supplied value and is suitable only when all parameters are untrusted; already escaped display values use `achbotMessage` to avoid double escaping. The loader performs no automatic emoji, digit or customer-content rewrite.

Wording approval is recorded in the reviewed source diff and Owner decisions,
not in a second catalog of text hashes. CI classifies declarative value-only
edits with unchanged keys, placeholder signatures and markup/URL structure
as nonbehavioral, so they do not run functional suites. Syntax and shape are
checked during impact classification. Text-command labels are exceptions:
their values participate in incoming text routing. Changes to those labels
exercise the relevant conversation routes. The exact removable section in
`legacy_messages.config_details_message` and
`subscription.presentation.config_message.text.2953f9a4ad` must stay in
agreement; edit the matching section in both values together. These are
behavioral catalog dependencies, not ordinary display-only copy.
Runtime artifacts still bind
the exact changed source.

Current source ownership and behavioral checks validate key references,
parameter contracts, actual keyboard callback identity, rendering and
escaping. Historical relocation proofs and approved wording remain in Git
history; they are not repeated in CI.

## Current Stable source ownership audit

`python3 tools/test_post_v9_current_copy_ownership.py` checks the current
runtime membership from `tools/package_current.py`, validates
source-literal catalog references, duplicate declared keys, both legacy
array bindings and dynamic-key prefixes, and rejects uncatalogued Persian
PHP literals in the bot and finance runtime (except two explicitly classified
non-copy locale/protocol constants). It verifies current PasarGuard selector and actual catalog ownership. Negative fixtures verify detection of missing keys and unowned literals. It runs in current `php85-validation` CI.

The standalone `index.php` web-login page uses the `web_login` topic.
Its current test checks forms, CSRF and JSON response semantics, then
executes the actual rendered script against current form markup using an
isolated Node.js fixture. It verifies tab/link navigation, password
visibility, AJAX submission, literal feedback, recovery and HTML/JS
escaping with current and synthetic special-character catalog values,
without executing an older page or pinning output bytes.

The global "$mainValues" and "$buttonValues" mutable runtime bindings are
removed. Static source lookups use achbotMessage() with the original
legacy_messages/legacy_buttons keys directly. Ten context-sensitive messages
resolve through the loader entrypoint and existing instance content module;
saved BOT_STATES.instanceMessages retains its HTML format and per-bot precedence.
Finite payment/receipt/wallet/admin key producers resolve through the same
catalog API without legacy array copies. A pure local-array formatter in
src/Presentation/Text.php remains for template interpolation, not as a global
message store.

The subscription status test resolves current catalog labels and exercises actual customer and administrator detail routes. Token-based source audits
reject undeclared copy, new orphaned keys, unrelated quoted-name impostors,
missing direct bindings and unbounded new dynamic producers. Source-real
context, subscription, finance and static HTML contracts verify behavior.
Staff/customer-authored broadcasts, tickets and invites are stored data, not
editable fixed copy; their original parse modes are preserved.
