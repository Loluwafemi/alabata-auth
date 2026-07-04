### app/bot.py
"""aiogram v3 bot, driven entirely by Telegram webhooks (see bot_webhook.py).
No Dispatcher.start_polling() anywhere — that would require a persistent
process, which serverless functions cannot provide."""
from aiogram import Bot, Dispatcher, Router
from aiogram.filters import Command
from aiogram.types import Message

from app.config import get_settings
from app.core.dependencies import get_redis
from app.services import telegram_service
from app.services.telegram_service import TelegramServiceError
from app.storage.session_store import SessionStore

settings = get_settings()

bot = Bot(token=settings.bot_token)
dispatcher = Dispatcher()
router = Router()
dispatcher.include_router(router)


def _store() -> SessionStore:
    return SessionStore(get_redis())


@router.message(Command("createsession"))
async def cmd_create_session(message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) != 2:
        await message.reply("Usage: /createsession <phone_number>")
        return

    phone_number = parts[1].strip()
    owner_id = str(message.from_user.id)
    try:
        session_id, masked = await telegram_service.start_login(_store(), owner_id, phone_number)
    except Exception as exc:  # noqa: BLE001
        await message.reply(f"Could not send code: {exc}")
        return

    await message.reply(
        f"Code sent to {masked}. Use /verifyotp {session_id} <code> to complete login."
    )
    # Note: bot-created sessions emit the same webhook events as REST-created
    # ones via telegram_service — dispatched here rather than as a
    # BackgroundTask since aiogram handlers aren't FastAPI request scopes.
    from app.services.webhook_service import dispatch_webhook
    from app.models.schemas import WebhookEventPayload
    from app.utils.helpers import iso_now
    import asyncio

    for event_type in ("session.created", "session.otp.sent"):
        asyncio.create_task(
            dispatch_webhook(
                WebhookEventPayload(
                    event_type=event_type,
                    session_id=session_id,
                    phone=phone_number,
                    timestamp=iso_now(),
                    data={"source": "bot"},
                )
            )
        )


@router.message(Command("verifyotp"))
async def cmd_verify_otp(message: Message):
    parts = message.text.split(maxsplit=2)
    if len(parts) != 3:
        await message.reply("Usage: /verifyotp <session_id> <code>")
        return

    _, session_id, code = parts
    try:
        expires_at = await telegram_service.complete_login(_store(), session_id, code)
    except TelegramServiceError as exc:
        await message.reply(f"Verification failed: {exc}")
        return

    await message.reply(f"Session {session_id} verified. Expires at {expires_at}.")


@router.message(Command("dropsession"))
async def cmd_drop_session(message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) != 2:
        await message.reply("Usage: /dropsession <session_id|all>")
        return

    target = parts[1].strip()
    owner_id = str(message.from_user.id)
    count = await telegram_service.drop_session(_store(), owner_id, target)
    await message.reply(f"Deleted {count} session(s).")


@router.message(Command("listsessions"))
async def cmd_list_sessions(message: Message):
    owner_id = str(message.from_user.id)
    sessions = await telegram_service.list_sessions(_store(), owner_id)
    if not sessions:
        await message.reply("You have no active sessions.")
        return

    lines = [
        f"• {s['session_id']} — {s['phone_masked']} — expires {s['expires_at']}"
        for s in sessions
    ]
    await message.reply("Your sessions:\n" + "\n".join(lines))