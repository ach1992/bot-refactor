# Move an existing bot to another server

The goal is the same bot, data and installed release on the new host.
Do not combine a server move with an unrelated version upgrade. Repeat
this procedure for each bot, keeping separate roots and databases.

**At a glance:** prepare → stop old writers → final backup → restore →
verify → switch traffic and Cron.

## 1. Prepare the new host

- Identify and verify the actual installed release with its
  [matching release diagnostics](INSTALL-DIAGNOSTICS.md). Record the bot
  URL, database identity, web/CLI/Cron accounts, scheduler environment
  and provider callback routes.
- Prefer the same public domain/path on the new IP. Prepare valid HTTPS.
  If the URL changes, plan Telegram webhook and outstanding payment/return
  callback routing. Check provider IP/host authorization and custom
  Telegram transport. Moving the bot does not move remote PasarGuard
  accounts or subscription infrastructure.
- Prepare the destination host and empty database using
  [Fresh installation: host setup](FRESH-INSTALL.md#1-prepare-the-installation).
  Obtain and verify the **same installed Stable runtime** using
  [package preparation](FRESH-INSTALL.md#2-match-and-verify-the-package).
  Reuse the original Telegram bot; skip BotFather creation and fresh schema
  initialization. Apply private-path denial. Keep destination business ingress
  and Cron disabled.

For older updater-free releases, use their exact supported instructions.
Move the matching version first; upgrade separately when appropriate.

## 2. Stop the old instance

Plan a short maintenance window for this bot.

1. Finish or reconcile any in-flight updater operation first. A planned
   move requires a known consistent installed version and no active or
   unresolved activation.
2. Disable the old bot's scheduled Cron task. Stop new business HTTP
   requests (Telegram and direct payment entrypoints); do not acknowledge
   unprocessed callbacks as successful. Verify that already admitted
   requests and Cron workers have drained. Do not remove lock files to
   force them to stop.

   For current updater-capable source on Nginx, an example temporary
   maintenance rule for the actual `/bot/` URL path is:

   ```nginx
   location ^~ /bot/bot.php { return 503; }
   location ^~ /bot/pay/ { return 503; }
   ```

   Use the actual paths and reconcile existing matching locations, proxy
   and alias routes. The prefix takes priority over a PHP regex handler.
   Test/apply the vhost configuration and verify the actual ingress fence.
   Do not start an updater operation during the move. Keep private-path
   denial in place.

3. Preserve pending Telegram updates and original payment/provider
   evidence. Check actual callback retry/delivery behavior, particularly
   for gateways that may not automatically retry failed deliveries.
4. Make and securely transfer the final
   [complete backup](BACKUP-RESTORE.md#2-make-a-complete-planned-backup).
   Retain the old runtime/config/data and earlier usable backup privately.

## 3. Restore the new instance

With the destination business writers still disabled:

- Extract the verified matching runtime into the empty destination bot
  directory. [Restore the complete DB](BACKUP-RESTORE.md#3-restore-the-database)
  into the new empty database. Do **not** import the fresh-install schema.
- Restore the original `baseInfo.php`, not the example. Change only
  genuinely changed host settings, e.g. `$dbName`, `$dbUserName`,
  `$dbPassword` and `$botUrl` (HTTPS root with trailing slash). Preserve
  bot identity, webhook secret, merchant secrets, updater credentials
  and applicable private settings. Restore actual instance-specific
  files/evidence required by the saved host record.
- If the coherent backup includes private updater state, restore all of
  it into the new bot root, after checksum verification and only if the
  destination does not already have an updater-state directory:

```sh
tar -C /absolute/new/bot/path -xzf /private/backup/updater-state.tar.gz
```

- Set the appropriate destination web filesystem ownership and private
  permissions for config and updater state, including nested recovery
  directories/files (see the [ownership example](FRESH-INSTALL.md#4-create-private-per-bot-configuration)).
  Preserve the archive's internal structure and original evidence. Do not copy old host-wide Cron locks as proof of
  new-host participation. Prepare the destination lock and **one**
  coordinator using the actual new paths and accounts:
  [Fresh installation: Cron](FRESH-INSTALL.md#6-configure-cron-and-its-private-lock).

## 4. Verify the new instance

Verify the exact runtime/manifest, restored DB and data continuity.
Use [installed diagnostics](INSTALL-DIAGNOSTICS.md) and
[read-only readiness](PAYMENT-READINESS-PREFLIGHT.md). Confirm the actual
new HTTPS/PHP handler, health and source/OPcache identity.

The configured HTTPS bot URL must reach **the new host** for health and
updater checks. If retaining the URL, switch DNS/reverse-proxy routing now,
with business ingress still fenced on both hosts, and verify the destination
route. Keep the old host fenced while DNS caches expire. If changing the URL,
verify the new one. Allow health/updater checks but keep Telegram/payment
maintenance rules and private-path denial. For an updater-capable release,
follow
[Updater: qualify the host](UPDATER.md#2-qualify-the-host).

- With restored adopted state, run doctor, Cron doctor and doctor under
  the actual new accounts. The old receipt identifies the old lock inode;
  it is not proof on a new host. Run status/check, not adopt. Expect the
  same installed tag/commit, `can_update:true`, no pending activation and
  the expected recovery state (if present). Status/check read saved state;
  they do not replace the independent runtime and DB checks above.
- With no updater state, and only when the exact consistent release and
  DB are known, follow [first adoption](UPDATER.md#3-adopt-or-resume).
  A missing prior rollback point cannot be reconstructed by adoption.

Log in to the new updater panel. Resolve any concrete diagnostic failure
before use. Keep old business writers stopped.

## 5. Switch traffic and resume

- Confirm the public URL routes to the new host. The old server must not
  process traffic during propagation. If the URL changed,
  register the Telegram webhook using the **original** secret, without
  dropping pending updates:
  [Webhook setup](FRESH-INSTALL.md#5-register-the-webhook-and-configure-the-bot).
  Preserve delivery of outstanding merchant callbacks on their original
  URLs through supported routing/provider arrangements. Verify actual
  getWebhookInfo and provider connectivity.
- Remove only the destination's temporary business maintenance rules and
  enable its one-minute Cron only when old writers are stopped and checks
  pass. Keep permanent private-path denial. Verify Owner access, normal user
  menus, existing account/subscription data and actual Cron logs.
  Qualify applicable provider/payment/callback continuity with authorized
  controlled subjects, not arbitrary real financial effects.
- Confirm no old business writers remain active. Keep the old host and
  backups protected until the new operating state is accepted.

### If cutover fails: return to the old server

Return to the unchanged old instance only if its recovery boundary is
still valid and no new business writes or external effects have occurred:

1. Fence the destination's business ingress, disable its Cron and verify
   that admitted requests/workers have drained. Keep both instances fenced
   while restoring routing; confirm the old runtime/DB is still consistent.
2. Restore the original DNS/reverse-proxy routes to the old host, including
   the original merchant callback/return routes and any changed provider
   host/IP authorization. If the URL stayed the same, the webhook URL
   normally needs no change. Keep the destination fenced during propagation.
3. If the Telegram webhook was changed, restore its original HTTPS URL
   using the old instance's private configuration and original secret,
   with `drop_pending_updates` false. Follow [Webhook setup](FRESH-INSTALL.md#5-register-the-webhook-and-configure-the-bot).
   In either URL case, verify the original webhook URL with private
   `getWebhookInfo`.
4. Verify the actual restored ingress/callback routing to the old host
   and expected HTTPS health before reopening old business ingress and
   enabling its single Cron coordinator. Keep permanent private-path
   denial. Verify Telegram delivery, provider callback continuity and Cron
   after resuming; reconcile delayed deliveries without blind replay.
   Keep the destination's business writers disabled.

After new effects or if their absence is uncertain, do not blindly
switch back to old data. Stop competing writers, reconcile actual effects
and use the latest consistent state in a controlled return or roll-forward.
For a lost server use [Disaster recovery](BACKUP-RESTORE.md#disaster-recovery).
