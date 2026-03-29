import os
from datetime import datetime
from uuid import uuid4


def generate_unique_filename(original_name: str) -> str:
    """Return a collision-proof filename based on UUID + original stem."""
    stem, ext = os.path.splitext(original_name)
    return f"{uuid4().hex}_{stem}{ext}"


def get_date_based_path(base_dir: str) -> str:
    """Return base_dir/YYYY/MM/DD for today's date."""
    return os.path.join(base_dir, datetime.now().strftime("%Y/%m/%d"))


def build_storage_paths(base_dir: str, filename: str) -> dict:
    """
    Build the full storage paths for original, processed, and thumbnail.

    Returns:
        {
            "original":  ".../YYYY/MM/DD/original/<filename>",
            "processed": ".../YYYY/MM/DD/processed/<filename>",
            "thumbnail": ".../YYYY/MM/DD/processed/thumb_<filename>",
        }
    """
    date_dir = get_date_based_path(base_dir)
    stem, ext = os.path.splitext(filename)
    # Thumbnails and processed always save as .jpg
    out_name = f"{stem}.jpg"
    thumb_name = f"thumb_{stem}.jpg"

    return {
        "original": os.path.join(date_dir, "original", filename),
        "processed": os.path.join(date_dir, "processed", out_name),
        "thumbnail": os.path.join(date_dir, "processed", thumb_name),
    }
