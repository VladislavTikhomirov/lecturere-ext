import os

ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

THUMBNAIL_MAX_SIZE = (200, 200)
PROCESSED_MAX_SIZE = (1920, 1080)

OUTPUT_FORMAT = "JPEG"
OUTPUT_QUALITY = 85

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PHOTOS_BASE_DIR = os.path.join(_BACKEND_DIR, "uploads", "photos")
