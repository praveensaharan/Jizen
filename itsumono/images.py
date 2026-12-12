"""Phone-photo normalisation: EXIF transpose, HEIC support, long side <= 2000 px, JPEG out."""
from __future__ import annotations

import io

import pillow_heif
from PIL import Image, ImageOps

pillow_heif.register_heif_opener()

MAX_SIDE = 2000


def normalize_image(data: bytes, content_type: str) -> bytes:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    longest = max(img.size)
    if longest > MAX_SIDE:
        scale = MAX_SIDE / longest
        img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=90)
    return out.getvalue()
