# Deploy Cloudian Support Translate on Linux

Install Docker with Compose. Copy `compose.yaml` into the deployment directory. Use the
published image from GHCR on ARM64 and AMD64. If the package is private, sign in to GHCR
with an account that can read it.

## Create secrets and start the service

Create the administrator password and the key that encrypts mail passwords and Telegram tokens.
Keep both files outside version control. The container reads them as UID 10001.

```sh
install -d -m 0700 secrets
(umask 077; openssl rand -base64 32 > secrets/admin_password)
(umask 077; openssl rand -base64 32 | tr '+/' '-_' > secrets/vault_key)
sudo chown 10001:10001 secrets/admin_password secrets/vault_key
docker compose pull
docker compose up -d
```

Point the Cloudflare Tunnel ingress for `translate.soultreelee.com` at
`http://127.0.0.1:18084`. Configure Cloudflare Access for the administrator before opening
the route for production. Leave HTTPS cookies enabled. Open the site and sign in with
the administrator password. Add mail and Telegram accounts and link Codex from the
translation settings. Test with a separate mailbox and Telegram bot before cutover.

## Move an existing Windows installation

1. Shut down the Windows bot.
2. Copy its settings, SQLite database, and optional branding file into a private staging directory.
   Include any SQLite WAL file alongside the database if one exists.
3. Run `python tools/migrate_windows.py old.json old.sqlite3 staged` to copy the database
   and prepare the Linux settings. Use `--branding` for the branding file if present.
4. Stop the Linux container. Copy the staged `settings.json` and `settings.sqlite3` into
   its state volume. Keep their permissions readable by UID 10001 only.
5. Start the container. Re-enter the mail passwords and Telegram token in the web
   console. Connect Codex and select **시작·재개**.
6. Confirm that pending mail and Telegram replies continue from the imported state.

## Update and retain two known-good releases

Pin `MAILBOT_IMAGE` to a versioned `linux-v*` tag on each production server. Before
updating, stop the container and back up the state volume, Codex volume, and secret files
into a private location. Record the image tag with its backup. Pull the new tag and verify
the web console and mail flow. Keep the current and previous known-good Linux releases
with their backups. Remove older Linux versions from GHCR and each server after verification.

## Manage Codex connections

Open **Codex 번역** to register a connection. Give it a name, request a device
code, and approve it on the OpenAI page. Select the connection and receive and
reply models, then save the translation settings. **모델·사용량 새로고침** reads the
selected account's model list and quota.

The app encrypts web credentials in `settings.codex.sqlite3` in the state volume.
Keep that database with the vault key during a move or backup. The container uses
temporary memory-backed files for the Codex CLI. An existing login in the separate
`/codex` volume appears as **기존 서버 Codex**. Use **연결 삭제** to remove a specific
account. Removing the selected account pauses the bot until you select an account
and resume processing.

## Use Cloudflare Access for administrator login

Set `MAILBOT_AUTH_MODE=cloudflare` on a deployment with a Cloudflare Access
application. Set `MAILBOT_CF_ACCESS_TEAM` to the team's subdomain and
`MAILBOT_CF_ACCESS_AUD` to this application's audience ID. Keep HTTPS cookies
enabled. On each request, the app verifies the Access token signature, issuer,
audience, and expiry. The separate administrator login screen is skipped.
Deployments default to the built-in administrator password.
