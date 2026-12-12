# AChBot product contract

AChBot is a Persian-language Telegram bot for VPN subscriptions, Native
account management, wallets, payments, staff operations, scheduled maintenance
and support. The Wallet-first runtime uses one financial ledger, one
funded-service engine and independent message delivery. PasarGuard is the
shipped Native adapter; new providers and payment methods reuse the shared
engines rather than introduce parallel executors.

## Product and data invariants

- Preserve genuine customer identity, balances (including intentional debt),
  subscriptions, credentials, Native incarnations, entitlements and original
  financial/Native evidence. Never invent money, discard authentic evidence
  or blindly replay an uncertain remote effect. Use authorized provider APIs,
  not provider-internal modifications.
- A local order refers to a verified physical subscription. Multiple
  authorized local references may share one physical account; permissions
  and notices remain distinct. Manage conflicting mutations using shared
  original identity, authenticated readback and durable recovery.
- Receipt verification, Wallet credit, funded-service execution, local
  finality and Telegram delivery are distinct. Preserve immutable admitted
  amounts, original effects and recoverable late payment. Current eligible
  requests use actual configuration; stale unissued quotes must be
  refreshed rather than silently repriced.
- Pricing, promotion, gateway eligibility and audience rules share the
  existing domain owners. Keep trial, commercial purchase, administrative
  provisioning, automatic renewal and advertising authorization distinct.
  Retain legitimate zero-effective commercial confirmation and scoped
  administrator adjustments; do not invent arbitrary restrictions.
- Preserve approved user and staff permissions, wording, navigation, naming,
  reporting and meaningful human-authored history. New user-visible changes
  require prior Owner approval. Cleanup must preserve necessary evidence,
  active work and valid recovery; never infer a remote effect from local
  history removal.

## Canonical domain references

Each guide owns its detailed contract; do not repeat those rules here.

| Domain | Authoritative guide |
| --- | --- |
| Shared finance, execution, recovery and reports | [Wallet-first architecture](WALLET-FIRST-ARCHITECTURE.md) |
| Plans, imports, transfers, subscriptions and lifecycle | [Service management](UNIFIED-SERVICE-MANAGEMENT.md), [Native API](PASARGUARD-CONTRACT.md), [scoped add-ons](ADDON-SCOPES.md), [automatic renewal](AUTOMATIC-RENEWAL-SAFETY.md), [gifts](DIRECT-GIFT-RECOVERY.md) |
| Sales, checkout and original-payment presentation | [Payment UX](PAYMENT-UX-LIFECYCLE.md), [gateway rules](GATEWAY-ELIGIBILITY-RULES.md), [API evidence](API-PAYMENT-EVIDENCE.md), [operations inbox](OPERATIONS-INBOX.md) |
| Promotions, audience, broadcasts and notifications, advertising and history | [Sales promotions](SALES-PROMOTIONS.md), [storage lifecycle](CURRENT-STORAGE-HYGIENE.md) |
| Telegram, support and subscription display | [Telegram presentation](TELEGRAM-PRESENTATION.md), [subscription presentation](SUBSCRIPTION-PRESENTATION.md), [message catalogs](../messages/README.md) |
| Wallet adjustment and transfer | [Administrator Wallet adjustments](ADMIN-WALLET-ADJUSTMENTS.md) |

## Supported baseline and delivery

[First Stable v0.10.0](https://github.com/ach1992/freedom-shop/releases/tag/v0.10.0)
starts the official release line. Develop and validate the current stable
architecture. Earlier stable versions use exact tag-matched documentation
for their actual installation or recovery. Pre-stable implementations are
not current distribution, migration or compatibility targets; this neither
promises direct upgrades between arbitrary releases nor invalidates genuine
persisted evidence or third-party rights. Historical retired-provider work
may be retired without replay, never by misclassifying migrated PasarGuard
accounts or discarding original money/evidence.

Use the [fresh installation](FRESH-INSTALL.md) and [security](SECURITY.md)
contracts. Existing installations preserve data and require separate
authorization for deployment or schema changes. The fresh schema is not
an upgrade script. The [per-instance updater](UPDATER.md) preserves the
installation, uses adjacent published Stable transitions and does not
blindly restore old financial or Native data. Source validation, independent review, integration,
publication, installation and live acceptance are distinct gates.

[Contributor rules](../AGENTS.md) own development and delivery requirements;
[CI validation](CI-VALIDATION.md) owns the executable validation contract.
Unresolved work belongs in [Issues](https://github.com/ach1992/freedom-shop/issues),
published history in [Releases](https://github.com/ach1992/freedom-shop/releases).
