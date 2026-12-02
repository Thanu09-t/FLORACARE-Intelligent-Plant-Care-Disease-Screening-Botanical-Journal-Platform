"""Shared secure image validation, EXIF-stripping, WebP saving, and safe deletion."""

import io
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
SAFE_WEBP_FILENAME = re.compile(r"^[a-f0-9]{32}\.webp$")


async def sanitize_and_save_webp(
    file: UploadFile,
    *,
    upload_dir: Path,
    max_bytes: int,
    max_size: tuple[int, int],
    square_crop: bool = False,
) -> str:
    """Validate an uploaded image, strip EXIF metadata, resize, and store as WebP."""
    if file.content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image must be a JPEG, PNG, or WebP file.",
        )

    raw_bytes = await file.read(max_bytes + 1)
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image file is empty.",
        )
    if len(raw_bytes) > max_bytes:
        max_mb = round(max_bytes / (1024 * 1024))
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Image file must be {max_mb} MB or smaller.",
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as check_img:
            check_img.verify()

        with Image.open(io.BytesIO(raw_bytes)) as source_img:
            transposed = ImageOps.exif_transpose(source_img)
            converted = transposed.convert("RGBA" if "A" in transposed.getbands() else "RGB")

            if square_crop:
                processed = ImageOps.fit(
                    converted, max_size, method=Image.Resampling.LANCZOS
                )
            else:
                processed = converted.copy()
                processed.thumbnail(max_size, resample=Image.Resampling.LANCZOS)

            new_filename = f"{uuid.uuid4().hex}.webp"
            destination = upload_dir / new_filename
            processed.save(destination, format="WEBP", quality=88, method=6)
            return new_filename
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to process image file. Upload a valid photograph.",
        ) from exc


def remove_stored_webp(filename: str | None, upload_dir: Path) -> None:
    """Safely delete a stored WebP image inside the designated upload directory."""
    if not filename or not SAFE_WEBP_FILENAME.match(filename):
        return
    target = (upload_dir / filename).resolve()
    root = upload_dir.resolve()
    if root in target.parents and target.is_file():
        target.unlink(missing_ok=True)


def resolve_stored_webp(filename: str, upload_dir: Path) -> Path | None:
    """Return resolved file path strictly inside upload_dir, or None."""
    if not SAFE_WEBP_FILENAME.match(filename):
        return None
    target = (upload_dir / filename).resolve()
    root = upload_dir.resolve()
    if root in target.parents and target.is_file():
        return target
    return None
