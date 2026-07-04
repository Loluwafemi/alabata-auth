### README.md
# Telegram Session Manager API

FastAPI service for creating and managing Telegram user sessions (via Telethon),
with a webhook-driven Telegram bot front-end, outbound event webhooks, and QR
code generation. Built to run as **Vercel serverless functions** — no polling
loops, no long-running background processes, no in-memory state that needs to
survive between requests.

## Why Redis, and why not just memory

Serverless functions on Vercel are stateless and can be frozen or recycled
between invocations, and two calls in the same logical flow (e.g. send-OTP
then verify-OTP) may land on entirely different instances. Anything that must
survive between requests — sessions, `phone_code_hash`, pending logins — is
persisted in **Redis (Upstash)**, chosen specifically for its native `EXPIRE`/
TTL support, which maps cleanly onto "OTP window" and "session expiry"
semantics without extra scheduling logic. If you'd rather use Postgres
(Neon/Supabase), swap `app/storage/session_store.py` for a table-backed
implementation and enforce expiry via a `expires_at` column checked on read
plus the `/cleanup` sweep — you lose the automatic TTL eviction and take on
slightly more bookkeeping.

## Session expiry model

- Redis TTL evicts session keys automatically once `SESSION_EXPIRY_DAYS` has
  elapsed.
- Lazy check: `list_for_owner` treats an already-evicted key as gone and
  cleans up the owner index.
- Explicit sweep: `POST /api/v1/telegram/cleanup`, intended to be hit by
  **Vercel Cron** (see `vercel.json`, hourly by default) as a belt-and-braces
  catch for any session whose TTL didn't fire correctly.

## Telethon client lifecycle

`start_login` creates a throwaway `TelegramClient`, sends the OTP, saves the
pre-auth `StringSession` plus the `phone_code_hash` to Redis, and disconnects.
`complete_login` (called from either the REST endpoint or the bot's
`/verifyotp` handler) rebuilds an equivalent client from the stored session
string and hash — it never assumes the same process, let alone the same
in-memory client object, handled both calls.

## Project structure# alabata-auth
