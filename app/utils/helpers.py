### app/utils/helpers.py
import secrets
from datetime import datetime, timezone


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def generate_id(prefix: str = "sess") -> str:
    return f"{prefix}_{secrets.token_urlsafe(12)}"


def mask_phone(phone: str) -> str:
    """+2348012345678 -> +234***5678"""
    if not phone or len(phone) < 6:
        return "***"
    digits_tail = phone[-4:]
    lead = phone[:4] if phone.startswith("+") else phone[:3]
    return f"{lead}***{digits_tail}"