# Freedom Shop

A Persian-language PHP Telegram bot for VPN subscriptions, wallets, payments,
Native account management, staff operations and support. Wallet-first uses one
financial ledger, one funded service engine and independent delivery. PasarGuard
is the shipped Native adapter; additional providers and payment methods use the
same registered extension boundaries.

[Latest published release](https://github.com/ach1992/freedom-shop/releases/latest) · [Releases](https://github.com/ach1992/freedom-shop/releases) · [Issues](https://github.com/ach1992/freedom-shop/issues)

**This README describes current Wallet-first source.** The official release
line starts at [First Stable v0.10.0](https://github.com/ach1992/freedom-shop/releases/tag/v0.10.0).
For an installed earlier stable version, use its exact tag-matched
documentation. Release publication is not installation or activation. See
the [product contract](docs/PROJECT-SPEC.md) for the support boundary.

## License

AChBot's project-owned work is licensed under [AGPL-3.0-only](LICENSE).
Third-party components remain subject to their applicable original licenses;
see [third-party notices](THIRD-PARTY-NOTICES.md). Users and redistributors
are responsible for observing the applicable terms. The license does not
change existing third-party rights or earlier lawful grants. Obtain the
corresponding source from the exact release revision, not a moving branch.

## Requirements

- Linux, HTTPS, PHP web/CLI with mysqli/mysqlnd, curl, zip, gd, mbstring and OpenSSL (source CI: PHP 8.5). Enable SOAP for Zarinpal if used; see [installation prerequisites](docs/FRESH-INSTALL.md#1-prepare-the-installation).
- MariaDB and a dedicated database/account per bot.
- Telegram bot token, Owner numeric ID, private per-instance webhook secret.
- Authorized PasarGuard API and configured native subscription URL.
- One per-bot Cron coordinator, Linux /proc, PHP CLI posix_geteuid, flock,
  proc_open and a trusted private lock directory.

## Setup and operation

| I want to... | Guide |
| --- | --- |
| Install a new bot from zero | [Fresh installation](docs/FRESH-INSTALL.md) |
| Move an existing bot to another server | [Server migration](docs/SERVER-MIGRATION.md) |
| Back up or restore a bot, including server loss | [Backup and restore](docs/BACKUP-RESTORE.md) |
| Enable the updater, update or recover a release | [Updater](docs/UPDATER.md) |

Use the exact installed/published Stable, not moving main as a runtime
installer. Obtain its runtime ZIP, manifest, SHA256SUMS and matching
private setup source from [Releases](https://github.com/ach1992/freedom-shop/releases).
For a move/restore, retain the original private config, complete DB and
updater recovery state; never import fresh-install SQL over existing data.

For verification use [installed identity diagnostics](docs/INSTALL-DIAGNOSTICS.md)
and [read-only readiness](docs/PAYMENT-READINESS-PREFLIGHT.md).
These do not by themselves prove actual provider or customer acceptance.

For older supported Stable releases, use their exact tagged instructions.
Relevant older transitions are described in the
[storage cutover](docs/CURRENT-STORAGE-HYGIENE.md#coordinated-v0161-cutover-281),
[earlier upgrade paths](docs/SALES-PROMOTIONS.md#upgrade-and-validation),
[manual P5 settings mapping](docs/GATEWAY-ELIGIBILITY-RULES.md#manual-p5-settings-mapping-issue-252)
and distinct [historical six-key conversion](docs/GATEWAY-ELIGIBILITY-RULES.md#historical-six-key-conversion-issue-296).
Identify the actual baseline; do not replay historical workflows.
Unchanged schema does not imply compatible settings.

Plan creation/edit accepts whole GB/day or explicit MB/hour (for example,
500 MB and 12 h); amounts are stored in bytes/seconds.
For cancellation and genuine original-payment recovery, see
[payment checkout and message lifecycle](docs/PAYMENT-UX-LIFECYCLE.md).
Staff sales, user and subscription statistics use native Rich Message tables;
see [Telegram presentation](docs/TELEGRAM-PRESENTATION.md#staff-statistics-overviews).
Storage Management under Bot Settings provides category-specific retention
policy, inventory, preview, and confirmed cleanup; automatic cleanup is OFF
by default. See the [retention and recovery contract](docs/CURRENT-STORAGE-HYGIENE.md)
for protected evidence, migration, and separately authorized physical reclamation.


## Documentation

| Area | Start here |
| --- | --- |
| Product and architecture | [Product contract](docs/PROJECT-SPEC.md), [Wallet-first architecture](docs/WALLET-FIRST-ARCHITECTURE.md), [Current storage and isolation](docs/CURRENT-STORAGE-HYGIENE.md) |
| Payments and staff operations | [Checkout and configuration](docs/PAYMENT-UX-LIFECYCLE.md), [Sales and Wallet promotions and customer groups](docs/SALES-PROMOTIONS.md), [Gateway access](docs/GATEWAY-ELIGIBILITY-RULES.md), [API evidence](docs/API-PAYMENT-EVIDENCE.md), [Operations inbox](docs/OPERATIONS-INBOX.md), [Wallet adjustments and transfers](docs/ADMIN-WALLET-ADJUSTMENTS.md) |
| Native and services | [PasarGuard API](docs/PASARGUARD-CONTRACT.md), [Account identity](docs/SHARED-PROVIDER-STORAGE.md), [Service lifecycle and transfer](docs/UNIFIED-SERVICE-MANAGEMENT.md), [Scoped add-ons](docs/ADDON-SCOPES.md), [Auto renewal](docs/AUTOMATIC-RENEWAL-SAFETY.md), [Gifts](docs/DIRECT-GIFT-RECOVERY.md) |
| Telegram and support | [Subscription display](docs/SUBSCRIPTION-PRESENTATION.md), [Message catalogs](messages/README.md), [Telegram presentation and support](docs/TELEGRAM-PRESENTATION.md), [Telegram diagnostics](docs/TELEGRAM-DIAGNOSTICS.md) |
| Development and delivery | [Contributor rules](AGENTS.md), [CI and package verification](docs/CI-VALIDATION.md), [Security](docs/SECURITY.md) |

## Development and delivery

Use the current PHP 8.5 validation gate and independent review when required.
Build from a clean committed checkout using `tools/package_current.py`
(see the CI guide). Runtime membership and checksums come from the selected
commit, not a fixed historical inventory. Do not commit credentials, private
configuration, customer records, logs or generated release files.

Active release and installed-acceptance work lives in [GitHub Issues](https://github.com/ach1992/freedom-shop/issues).
Use [Releases](https://github.com/ach1992/freedom-shop/releases) for published
versions and their matching source and checksums.
