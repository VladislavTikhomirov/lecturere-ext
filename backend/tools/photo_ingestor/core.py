import io
import os

from PIL import Image
from fastapi import UploadFile

from .config import (
    PHOTOS_BASE_DIR,
    THUMBNAIL_MAX_SIZE,
    PROCESSED_MAX_SIZE,
    OUTPUT_FORMAT,
    OUTPUT_QUALITY,
)
from .validators import validate_photo
from .processors import extract_exif, create_thumbnail, create_web_optimized, save_image
from .utils import generate_unique_filename, build_storage_paths


async def process_photo(file: UploadFile) -> dict:
    """
    Full photo ingestion pipeline: validate → extract metadata → store.

    Returns a dict with paths and metadata on success.
    Raises ValueError if validation fails.
    """
    # 1. Validate
    validated = await validate_photo(file)

    # 2. Open image (need to re-open because verify() closes it)
    img = Image.open(io.BytesIO(validated["content"]))

    # 3. Extract EXIF metadata
    metadata = extract_exif(img)

    # 4. Build storage paths
    unique_name = generate_unique_filename(validated["original_filename"])
    paths = build_storage_paths(PHOTOS_BASE_DIR, unique_name)

    # 5. Save original (raw bytes, no processing)
    os.makedirs(os.path.dirname(paths["original"]), exist_ok=True)
    with open(paths["original"], "wb") as f:
        f.write(validated["content"])

    # 6. Save web-optimized version
    web_img = create_web_optimized(img, PROCESSED_MAX_SIZE)
    save_image(web_img, paths["processed"], OUTPUT_FORMAT, OUTPUT_QUALITY)

    # 7. Save thumbnail
    thumb_img = create_thumbnail(img, THUMBNAIL_MAX_SIZE)
    # Ensure RGB for JPEG output
    if thumb_img.mode in ("RGBA", "P", "LA"):
        bg = Image.new("RGB", thumb_img.size, (255, 255, 255))
        if thumb_img.mode == "P":
            thumb_img = thumb_img.convert("RGBA")
        bg.paste(thumb_img, mask=thumb_img.split()[-1])
        thumb_img = bg
    elif thumb_img.mode != "RGB":
        thumb_img = thumb_img.convert("RGB")
    save_image(thumb_img, paths["thumbnail"], OUTPUT_FORMAT, OUTPUT_QUALITY)

    return {
        "original_path": paths["original"],
        "processed_path": paths["processed"],
        "thumbnail_path": paths["thumbnail"],
        "metadata": metadata,
        "original_filename": validated["original_filename"],
    }
