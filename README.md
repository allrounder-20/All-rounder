# Discord All-Rounder Bot

This upgrade preserves the existing prefix-command feature set and improves validation, permissions, logging, persistence, and Railway deployment. Commands still use `:` or `/` (for example `:help`).

## Railway deployment

1. Create a Railway project with a bot service from this GitHub repository and a PostgreSQL service in the same project.
2. In the bot service Variables, add `DISCORD_TOKEN` with a newly regenerated bot token.
3. Add a variable reference from the PostgreSQL service's `DATABASE_URL` to the bot service's `DATABASE_URL`.
4. Deploy with start command `python -u newfile.py` (already configured in `railway.json`).
5. In Discord Developer Portal, enable **Server Members Intent** and **Message Content Intent**.
6. Grant only required bot permissions. Put the bot role above roles it must assign/manage.

## Persistent data

When `DATABASE_URL` is configured, all bot state is stored in Railway PostgreSQL (`bot_state`, JSONB). On the first run, the existing `bot_data.json` is imported if the table is empty. PostgreSQL becomes authoritative afterwards. Local JSON is only a development fallback; Railway's ephemeral filesystem is not durable.

## Environment variables

- `DISCORD_TOKEN` — required bot token; never commit it.
- `DATABASE_URL` — required on Railway; reference the PostgreSQL service variable.
- `BOT_OWNER_IDS` — optional comma-separated global owner IDs.
- `DATA_FILE` — optional local JSON path for development.

## Existing feature behavior

Moderation, role management, autoroles, autoresponder, autoreact, emoji tools, snipe pagination, warning/strike records, Extra Owner, whitelist controls, and Anti-Nuke alerts are retained. Bulk DM remains disabled. Anti-Nuke is **detection and alerting**, not automatic bans, rollbacks, or permission changes; it needs the bot's **View Audit Log** permission. Audit-log delivery can be delayed, so test in a private server before relying on alerts.

## Validation

The package includes syntax/static checks, but a live Discord login, permissions check, PostgreSQL connection, and command-by-command server test must be completed after deployment with your own bot credentials.
