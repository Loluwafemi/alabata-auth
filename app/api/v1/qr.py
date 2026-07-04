### app/api/v1/qr.py
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.core.security import require_api_key
from app.models.schemas import QRGenerateRequest
from app.services.qr_service import generate_qr_png

router = APIRouter(prefix="/api/v1/qr", tags=["qr"], dependencies=[Depends(require_api_key)])


@router.post("/generate")
async def generate_qr(body: QRGenerateRequest):
    buffer = generate_qr_png(
        url=body.url,
        size=body.size,
        fill_color=body.fill_color,
        back_color=body.back_color,
        error_correction=body.error_correction,
    )
    return StreamingResponse(buffer, media_type="image/png")