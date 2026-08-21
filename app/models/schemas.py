### app/models/schemas.py
from typing import Any, Literal
from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    error: str
    detail: str


class CreateSessionRequest(BaseModel):
    phone_number: str = Field(..., examples=["+2348012345678"])
    telegram_chat_id: int = Field(
        ...,
        description=(
            "The Telegram chat ID the OTP will be delivered to. The user must "
            "already have started a conversation with the bot (Telegram forbids "
            "bots from messaging users who haven't initiated contact first)."
        ),
    )


class CreateSessionResponse(BaseModel):
    session_id: str
    phone_masked: str
    status: Literal["otp_sent"]


class VerifyOTPRequest(BaseModel):
    session_id: str
    code: str


class VerifyOTPResponse(BaseModel):
    session_id: str
    status: Literal["verified"]
    phone_masked: str
    expires_at: str
    session_token: str = Field(
        ..., description="Opaque verification token, returned once. Store it; it isn't retrievable again."
    )


class SessionInfo(BaseModel):
    session_id: str
    phone_masked: str
    status: Literal["pending", "verified", "expired"]
    created_at: str
    expires_at: str


class SessionListResponse(BaseModel):
    sessions: list[SessionInfo]


class CleanupResponse(BaseModel):
    swept: int


class WebhookEventPayload(BaseModel):
    event_type: Literal[
        "session.created",
        "session.otp.sent",
        "session.verified",
        "session.expired",
        "session.deleted",
    ]
    session_id: str
    phone: str
    timestamp: str
    data: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    storage: Literal["ok", "unreachable"]