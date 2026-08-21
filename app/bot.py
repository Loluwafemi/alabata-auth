### app/bot.py
"""aiogram v3 bot, driven entirely by Telegram webhooks. No polling.

New: /link <phone_number> lets a user register their phone number against
this chat *without* creating a session or sending an OTP -- this is what
makes the website's phone-only login possible for someone who has never
run /createsession in the bot before. /createsession (and REST
create-session, once a link exists) also refresh this same mapping, so
returning users don't need to /link again.
"""
import asyncio

from aiogram import Bot, Dispatcher, Router
from aiogram.filters import Command
from aiogram.types import Message

from app.config import get_settings
from app.core.dependencies import get_redis
from app.models.schemas import WebhookEventPayload
from app.services import telegram_service
from app.services.telegram_service import TelegramServiceError
from app.services.webhook_service import dispatch_webhook
from app.storage.session_store import SessionStore
from app.utils.helpers import iso_now, mask_phone

settings = get_settings()

bot = Bot(token=settings.bot_token)
dispatcher = Dispatcher()
router = Router()
dispatcher.include_router(router)


def _store() -> SessionStore:
    return SessionStore(get_redis())


def format_otp_message(code: str) -> str:
    return f"Your verification code is: {code}\nIt expires in {settings.otp_ttl_minutes} minutes."


async def deliver_otp(chat_id: int, code: str) -> None:
    await bot.send_message(chat_id=chat_id, text=format_otp_message(code))


async def _dispatch_bot_event(event_type: str, session_id: str, phone_number: str) -> None:
    await dispatch_webhook(
        WebhookEventPayload(
            event_type=event_type,
            session_id=session_id,
            phone=phone_number,
            timestamp=iso_now(),
            data={"source": "bot"},
        )
    )


@router.message(Command("link"))
async def cmd_link(message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) != 2:
        await message.reply(
            "Usage: /link <phone_number>\n"
            "This lets you log in on the website using just your phone number."
        )
        return

    phone_number = parts[1].strip()
    chat_id = str(message.chat.id)

    store = _store()
    await store.link_phone(phone_number, chat_id)

    await message.reply(
        f"Linked {mask_phone(phone_number)} to this Telegram account. "
        "You can now request a code from the website using this number."
    )


@router.message(Command("createsession"))
async def cmd_create_session(message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) != 2:
        await message.reply("Usage: /createsession <phone_number>")
        return

    phone_number = parts[1].strip()
    chat_id = str(message.chat.id)

    try:
        session_id, _masked, code = await telegram_service.start_login(
            _store(), owner_id=chat_id, phone_number=phone_number, telegram_chat_id=chat_id
        )
    except Exception as exc:  # noqa: BLE001
        await message.reply(f"Could not create session: {exc}")
        return

    await message.reply(
        f"{format_otp_message(code)}\nReply with /verifyotp {session_id} <code> to complete verification."
    )

    for event_type in ("session.created", "session.otp.sent"):
        asyncio.create_task(_dispatch_bot_event(event_type, session_id, phone_number))


@router.message(Command("verifyotp"))
async def cmd_verify_otp(message: Message):
    parts = message.text.split(maxsplit=2)
    if len(parts) != 3:
        await message.reply("Usage: /verifyotp <session_id> <code>")
        return

    _, session_id, code = parts
    store = _store()

    try:
        expires_at, _session_token = await telegram_service.complete_login(store, session_id, code)
    except TelegramServiceError as exc:
        await message.reply(f"Verification failed: {exc}")
        return

    record = await store.get(session_id)
    phone = record.get("phone_number", "") if record else ""
    asyncio.create_task(_dispatch_bot_event("session.verified", session_id, phone))

    await message.reply(f"Session {session_id} verified. Expires at {expires_at}.")


@router.message(Command("dropsession"))
async def cmd_drop_session(message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) != 2:
        await message.reply("Usage: /dropsession <session_id|all>")
        return

    target = parts[1].strip()
    chat_id = str(message.chat.id)

    count = await telegram_service.drop_session(_store(), chat_id, target)
    if count:
        asyncio.create_task(_dispatch_bot_event("session.deleted", target, ""))

    await message.reply(f"Deleted {count} session(s).")


@router.message(Command("listsessions"))
async def cmd_list_sessions(message: Message):
    chat_id = str(message.chat.id)
    sessions = await telegram_service.list_sessions(_store(), chat_id)
    if not sessions:
        await message.reply("You have no active sessions.")
        return

    lines = [
        f"• {s['session_id']} — {s['phone_masked']} — {s['status']} — expires {s['expires_at'] or 'N/A'}"
        for s in sessions
    ]
    await message.reply("Your sessions:\n" + "\n".join(lines))