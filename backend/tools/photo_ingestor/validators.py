import io
import os
import re

from PIL import Image
from fastapi import UploadFile

from .config import ALLOWED_MIME_TYPES, ALLOWED_EXTENSIONS, MAX_FILE_SIZE_BYTES

_MAX_FILENAME_LEN = 120
_SAFE_CHARS = re.compile(r"[^a-zA-Z0-9._-]")


def _sanitize_filename(name: str) -> str:
    """Strip path components, collapse unsafe chars, and limit length."""
    name = os.path.basename(name)
    stem, ext = os.path.splitext(name)
    stem = _SAFE_CHARS.sub("_", stem)[:_MAX_FILENAME_LEN]
    ext = ext.lower()
    if ext not in ALLOWED_EXTENSIONS:
        ext = ".jpg"
    return f"{stem}{ext}"


async def validate_photo(file: UploadFile) -> dict:
    """
    Validate that the upload is a real image within size limits.

    Returns dict with content bytes and metadata on success.
    Raises ValueError with a human-readable message on failure.
    """
    # 1. MIME type check
    mime = (file.content_type or "").lower()
    if mime not in ALLOWED_MIME_TYPES:
        raise ValueError(
            f"Unsupported image type '{mime}'. "
            f"Allowed: {', '.join(sorted(ALLOWED_MIME_TYPES))}"
        )

    # 2. Read content and check size
    content = await file.read()
    if len(content) > MAX_FILE_SIZE_BYTES:
        size_mb = len(content) / (1024 * 1024)
        limit_mb = MAX_FILE_SIZE_BYTES / (1024 * 1024)
        raise ValueError(
            f"File too large ({size_mb:.1f} MB). Maximum is {limit_mb:.0f} MB."
        )

    # 3. Verify actual image data (catches renamed executables, corrupt files, etc.)
    try:
        img = Image.open(io.BytesIO(content))
        img.verify()  # checks integrity without fully decoding
    except Exception:
        raise ValueError("File is not a valid image or is corrupted.")

    # 4. Sanitize filename
    original_filename = _sanitize_filename(file.filename or "upload.jpg")

    return {
        "content": content,
        "original_filename": original_filename,
        "mime_type": mime,
        "size_bytes": len(content),
    }
