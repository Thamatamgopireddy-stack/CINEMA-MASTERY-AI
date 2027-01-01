import hashlib
from io import BytesIO

from PIL import Image, UnidentifiedImageError

MAX_REFERENCE_IMAGE_BYTES = 10 * 1024 * 1024
_MIME_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


def validate_reference_image(image_data: bytes) -> dict[str, str | int]:
    if not image_data:
        raise ValueError("The reference image is empty.")
    if len(image_data) > MAX_REFERENCE_IMAGE_BYTES:
        raise ValueError("Reference images must be 10 MB or smaller.")
    try:
        with Image.open(BytesIO(image_data)) as image:
            image_format = image.format or ""
            width, height = image.size
            image.verify()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise ValueError("The uploaded file is not a valid supported image.") from error
    media_type = _MIME_TYPES.get(image_format)
    if media_type is None:
        raise ValueError("Use a PNG, JPEG, or WEBP reference image.")
    if width < 1 or height < 1:
        raise ValueError("The reference image dimensions are invalid.")
    return {
        "media_type": media_type,
        "width": width,
        "height": height,
        "sha256": hashlib.sha256(image_data).hexdigest(),
    }
