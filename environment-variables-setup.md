# Environment Variable Setup Guide

This guide walks through collecting every value required by `.env.example`, putting them into a working local `.env` file, and connecting them to Vercel for deployment.

---

## Overview of variables

| Variable | Where it comes from | Secret? |
|---|---|---|
| `BOT_TOKEN` | Telegram — BotFather | Yes |
| `API_ID` | Telegram — my.telegram.org | Yes |
| `API_HASH` | Telegram — my.telegram.org | Yes |
| `TELEGRAM_WEBHOOK_SECRET` | You generate it | Yes |
| `REDIS_URL` | Upstash (or your Redis provider) | Yes |
| `API_SECRET_KEY` | You generate it | Yes |
| `SESSION_ENCRYPTION_KEY` | You generate it (Fernet) | Yes |
| `SESSION_EXPIRY_DAYS` | You choose (default `30`) | No |
| `WEBHOOK_URL` | Your webhook receiver's URL | No |
| `WEBHOOK_SECRET` | You generate it | Yes |
| `RATE_LIMIT_*` | You choose (defaults provided) | No |
| `ENVIRONMENT` | You choose (`development`/`production`) | No |
| `LOG_LEVEL` | You choose (`INFO`, `DEBUG`, etc.) | No |

---

## Step 1 — Create your local `.env` file

```bash
cd alabata-auth
cp .env.example .env
```

You'll fill in each value in the steps below, then never commit this file. Confirm it's ignored:

```bash
echo ".env" >> .gitignore
```

---

## Step 2 — Get Telegram bot credentials (`BOT_TOKEN`)

1. Open Telegram and message **[@BotFather](https://t.me/BotFather)**.
2. Send `/newbot` (or `/mybots` → select an existing bot → **API Token** if you already have one).
3. Follow the prompts to name your bot and choose a username ending in `bot`.
4. BotFather replies with a token that looks like:
   ```
   123456789:AAExampleTokenStringHere
   ```
5. Paste it into `.env`:
   ```bash
   BOT_TOKEN=123456789:AAExampleTokenStringHere
   ```

---

## Step 3 — Get Telethon app credentials (`API_ID`, `API_HASH`)

1. Go to **[my.telegram.org](https://my.telegram.org)** and log in with the phone number that will manage the app.
2. Click **API development tools**.
3. Fill in the short form (app title, short name — anything descriptive works, e.g. "alabata-auth").
4. Submit. You'll be given:
   - `App api_id` → a number
   - `App api_hash` → a 32-character hex string
5. Paste both into `.env`:
   ```bash
   API_ID=123456
   API_HASH=abcdef1234567890abcdef1234567890
   ```

⚠️ Keep `API_HASH` private — it's tied to your Telegram account, not just this app.

---

## Step 4 — Generate `TELEGRAM_WEBHOOK_SECRET`

This is a random string only you and Telegram will know. It's checked on every incoming webhook update to confirm the request really came from Telegram.

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Paste the output into `.env`:

```bash
TELEGRAM_WEBHOOK_SECRET=<generated-value>
```

You'll pass this same value to Telegram's `setWebhook` call later (Step 9).

---

## Step 5 — Set up Redis (`REDIS_URL`)

Using **Upstash** (recommended — serverless-friendly, generous free tier):

1. Go to **[upstash.com](https://upstash.com)** and sign up / log in.
2. Click **Create Database**.
3. Choose a region close to where your Vercel functions will run (check your Vercel project's region).
4. Once created, open the database and copy the **Redis connection string** — it looks like:
   ```
   redis://default:AbC123XyZ@us1-example-12345.upstash.io:6379
   ```
5. Paste it into `.env`:
   ```bash
   REDIS_URL=redis://default:AbC123XyZ@us1-example-12345.upstash.io:6379
   ```

Test the connection locally:

```bash
python3 -c "
import redis
r = redis.from_url('paste-your-redis-url-here')
print(r.ping())
"
```

You should see `True`.

---

## Step 6 — Generate `API_SECRET_KEY`

This protects your REST endpoints (`X-API-Key` header).

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

```bash
API_SECRET_KEY=<generated-value>
```

---

## Step 7 — Generate `SESSION_ENCRYPTION_KEY` (Fernet key)

This must be a valid Fernet key — 32 url-safe base64-encoded bytes — or the app will fail to start.

```bash
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

```bash
SESSION_ENCRYPTION_KEY=<generated-value>
```

---

## Step 8 — Set up your outbound webhook target (`WEBHOOK_URL`, `WEBHOOK_SECRET`)

`WEBHOOK_URL` is wherever *your* system wants to receive session events (`session.created`, `session.verified`, etc.).

1. If you already have a receiving endpoint, use its URL:
   ```bash
   WEBHOOK_URL=https://your-service.example.com/webhooks/telegram-sessions
   ```
2. If you're testing locally, use a tool like **[webhook.site](https://webhook.site)** to get a temporary inspectable URL.
3. Generate the HMAC signing secret so your receiver can verify payloads:
   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
   ```bash
   WEBHOOK_SECRET=<generated-value>
   ```

If you don't have a receiver yet, leave `WEBHOOK_URL` blank — the app checks for this and simply skips dispatch (see `webhook_service.py`) rather than failing.

---

## Step 9 — Set the remaining plain-value variables

These don't need to be "collected" from anywhere — just choose values:

```bash
SESSION_EXPIRY_DAYS=30
RATE_LIMIT_CREATE_SESSION=5/minute
RATE_LIMIT_VERIFY_OTP=10/minute
RATE_LIMIT_BOT_WEBHOOK=30/minute
ENVIRONMENT=development
LOG_LEVEL=INFO
```

Use `ENVIRONMENT=production` and `LOG_LEVEL=INFO` (or `WARNING`) once deployed.

---

## Step 10 — Verify your local `.env` is complete

```bash
cd alabata-auth
python3 -c "
from app.config import get_settings
s = get_settings()
print('Loaded OK. Environment:', s.environment)
"
```

If any required variable is missing, `pydantic-settings` will raise a validation error naming exactly which field is missing — fill it in and re-run.

Then start the app locally:

```bash
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

Check the health endpoint confirms Redis connectivity:

```bash
curl http://localhost:8000/health
# {"status":"ok","storage":"ok"}
```

---

## Step 11 — Connect variables to Vercel

You have two options — the dashboard (easiest) or the CLI (scriptable).

### Option A — Vercel dashboard

1. Go to your project on **[vercel.com](https://vercel.com)**.
2. Open **Settings → Environment Variables**.
3. Add each variable from your `.env` file one at a time — name and value — and select which environments it applies to (**Production**, **Preview**, **Development**).
4. Click **Save** after each one.

### Option B — Vercel CLI

```bash
npm i -g vercel
vercel login
vercel link
```

Then push each variable (repeat for each, or script it):

```bash
vercel env add BOT_TOKEN production
vercel env add API_ID production
vercel env add API_HASH production
vercel env add TELEGRAM_WEBHOOK_SECRET production
vercel env add REDIS_URL production
vercel env add API_SECRET_KEY production
vercel env add SESSION_ENCRYPTION_KEY production
vercel env add SESSION_EXPIRY_DAYS production
vercel env add WEBHOOK_URL production
vercel env add WEBHOOK_SECRET production
vercel env add RATE_LIMIT_CREATE_SESSION production
vercel env add RATE_LIMIT_VERIFY_OTP production
vercel env add RATE_LIMIT_BOT_WEBHOOK production
vercel env add ENVIRONMENT production
vercel env add LOG_LEVEL production
```

Each command prompts you to paste the value interactively — this avoids the value ending up in your shell history.

Pull them back down locally at any time to confirm what's set (values are masked in the dashboard but this confirms the keys exist):

```bash
vercel env ls
```

---

## Step 12 — Deploy and register the Telegram webhook

```bash
vercel --prod
```

Once deployed, register your webhook URL with Telegram, using the **same** `TELEGRAM_WEBHOOK_SECRET` you set in Step 4:

```bash
curl -X POST "https://api.telegram.org/bot$BOT_TOKEN/setWebhook" \
  -H "Content-Type: application/json" \
  -d '{
        "url": "https://your-deployment.vercel.app/api/v1/telegram/bot-webhook",
        "secret_token": "'"$TELEGRAM_WEBHOOK_SECRET"'"
      }'
```

Confirm it registered correctly:

```bash
curl "https://api.telegram.org/bot$BOT_TOKEN/getWebhookInfo"
```

You should see your deployed URL under `"url"` and no `"last_error_message"`.

---

## Step 13 — Confirm the cron job picked up its environment

1. In the Vercel dashboard, go to **Settings → Cron Jobs** and confirm `/api/v1/telegram/cleanup` is listed (from `vercel.json`).
2. Remember the caveat from the project README: Vercel Cron can't send custom headers, so `/cleanup`'s `X-API-Key` requirement needs either a `CRON_SECRET` query-param path or an Edge Middleware injecting the header — set that up now if you haven't already, using the same variable-connection steps above (Step 11) for whatever secret you choose.

---

## Quick reference — regenerate any secret later

| Secret | Command |
|---|---|
| `TELEGRAM_WEBHOOK_SECRET` / `API_SECRET_KEY` / `WEBHOOK_SECRET` | `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `SESSION_ENCRYPTION_KEY` | `python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |

If you rotate `SESSION_ENCRYPTION_KEY`, note that any **already-encrypted** session strings in Redis become undecryptable — sessions created before rotation will need to be re-authenticated.