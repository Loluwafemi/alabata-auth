## Environment variables

See `.env.example` for the full list. Summary:

| Variable | Purpose |
|---|---|
| `BOT_TOKEN`, `API_ID`, `API_HASH` | Telegram bot + Telethon app credentials |
| `TELEGRAM_WEBHOOK_SECRET` | Sent by Telegram as `secret_token`; validated on every incoming update |
| `REDIS_URL` | Upstash (or any) Redis connection string |
| `API_SECRET_KEY` | Static API key required via `X-API-Key` on REST endpoints |
| `SESSION_ENCRYPTION_KEY` | Fernet key (generate with `Fernet.generate_key()`); encrypts session strings at rest |
| `SESSION_EXPIRY_DAYS` | Default 30 |
| `WEBHOOK_URL`, `WEBHOOK_SECRET` | Outbound event delivery target + HMAC signing secret |
| `RATE_LIMIT_*` | slowapi rate limit strings, e.g. `5/minute` |

None of these are hardcoded or logged anywhere in the codebase.

## Local development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # fill in real values
uvicorn app.main:app --reload --port 8000
```

For local Telegram webhook testing, tunnel with `ngrok http 8000` and register
the tunnel URL (see below).

## Registering the Telegram webhook

```bash
curl -X POST "https://api.telegram.org/bot$BOT_TOKEN/setWebhook" \
  -H "Content-Type: application/json" \
  -d '{
        "url": "https://your-deployment.vercel.app/api/v1/telegram/bot-webhook",
        "secret_token": "'"$TELEGRAM_WEBHOOK_SECRET"'"
      }'
```
## Use

```bash
curl -X POST "https://api.telegram.org/bot8609952815:AAFlUapJ6JpTCFLVofyLCDX3SULOQt2ldi4/setWebhook" \
  -H "Content-Type: application/json" \
  -d '{
        "url": "https://alabata-realtors.vercel.app/api/webhooks/telegram-sessions",
        "secret_token": "CvDQKiM3iBYPWj18T-pSoVfq89TKFa5KxZqDGn2GZis"
      }'
```




Telegram will echo this secret back on `X-Telegram-Bot-Api-Secret-Token` on
every update; `require_telegram_secret` rejects anything that doesn't match.

## Deployment (Vercel)

1. `vercel link` / `vercel env add` for every variable in `.env.example`.
2. `vercel --prod`.
3. Run the `setWebhook` call above against the deployed URL.
4. Confirm the cron job in the Vercel dashboard under **Settings → Cron Jobs**
   (defined declaratively in `vercel.json`).

**Cron auth caveat:** Vercel Cron cannot send custom headers, so the
`/cleanup` route as written (behind `X-API-Key`) won't authenticate a cron
hit out of the box. Either add a `CRON_SECRET` query-param check as an
alternate auth path on that one route, or place a tiny Edge Middleware in
front of it that injects `X-API-Key` from a Vercel env var. This is flagged
again as a known trade-off below.

## Testing

```bash
pytest app/tests -v
```

Tests mock Telethon/Redis/HTTP calls — no live Telegram or Redis connection
required to run the suite.

---

## Known trade-offs

- **Redis over Postgres**: chosen for native TTL; if you need relational
  querying (e.g. joins against a broader user table), switch to Postgres and
  reimplement expiry as an explicit column + sweep, per the note above.
- **REST sessions use a single fixed owner namespace (`rest-api`)**: the
  Telegram-bot side is properly scoped per Telegram user id, but REST-created
  sessions aren't yet scoped per API-key holder. Fine for a single trusted
  backend client; if multiple REST consumers need isolation, key the owner id
  off a per-caller identifier issued alongside their API key.
- **Cron endpoint auth**: `/cleanup` currently requires `X-API-Key`, which
  Vercel Cron can't supply natively — needs the query-param or middleware
  workaround described above before relying on the scheduled sweep in
  production.
- **Bot-triggered webhook dispatch uses `asyncio.create_task` rather than
  FastAPI's `BackgroundTask`**: aiogram command handlers aren't FastAPI
  request-scoped, so there's no `BackgroundTasks` object available there;
  this is a reasonable substitute but doesn't get FastAPI's guarantee that
  the task is awaited before the response is considered fully sent.
- **Rate limiting is per-IP** (via slowapi's default `get_remote_address`),
  not per-API-key or per-Telegram-user — adequate as a first line of defense,
  but for stricter abuse prevention layer in a per-identity limiter.
- **Single shared Redis client** (`app/core/dependencies.py`) is reused across
  warm invocations rather than opened/closed per-request; this is the
  standard pattern for serverless + redis-py, but be aware pooling behavior
  differs from a traditional long-running server.
- **No JWT/OAuth**: static API key only, as specified. Noted as the natural
  upgrade path in `core/security.py` for when multi-tenant REST access is
  needed.