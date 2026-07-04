### app/services/qr_service.py
import io
import qrcode
from qrcode.constants import ERROR_CORRECT_H, ERROR_CORRECT_L, ERROR_CORRECT_M, ERROR_CORRECT_Q

_EC_MAP = {
    "L": ERROR_CORRECT_L,
    "M": ERROR_CORRECT_M,
    "Q": ERROR_CORRECT_Q,
    "H": ERROR_CORRECT_H,
}


def generate_qr_png(
    url: str,
    size: int = 10,
    fill_color: str = "black",
    back_color: str = "white",
    error_correction: str = "M",
) -> io.BytesIO:
    qr = qrcode.QRCode(
        error_correction=_EC_MAP.get(error_correction, ERROR_CORRECT_M),
        box_size=size,
        border=4,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color=fill_color, back_color=back_color)

    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer