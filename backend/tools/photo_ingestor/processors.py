import os
from PIL import Image, ExifTags


def extract_exif(img: Image.Image) -> dict:
    """
    Extract useful EXIF metadata into a JSON-serialisable dict.

    Returns {} if no EXIF data is present.
    """
    meta = {
        "width": img.width,
        "height": img.height,
        "mode": img.mode,
    }

    try:
        raw_exif = img.getexif()
        if not raw_exif:
            return meta

        tag_names = {v: k for k, v in ExifTags.TAGS.items()}

        for tag_id, value in raw_exif.items():
            tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
            if tag_name in ("Make", "Model", "DateTime", "Software"):
                meta[tag_name.lower()] = str(value)

        # GPS info
        gps_ifd = raw_exif.get_ifd(ExifTags.IFD.GPSInfo)
        if gps_ifd:
            meta["has_gps"] = True
    except Exception:
        pass  # EXIF extraction is best-effort

    return meta


def strip_exif(img: Image.Image) -> Image.Image:
    """Return a copy of the image with EXIF data removed."""
    data = list(img.getdata())
    clean = Image.new(img.mode, img.size)
    clean.putdata(data)
    return clean


def create_thumbnail(img: Image.Image, max_size: tuple) -> Image.Image:
    """Create an aspect-ratio-preserving thumbnail."""
    thumb = img.copy()
    thumb.thumbnail(max_size, Image.LANCZOS)
    return thumb


def create_web_optimized(img: Image.Image, max_size: tuple) -> Image.Image:
    """
    Resize to fit within max_size, convert to RGB, and strip EXIF.

    Suitable for display in the web app.
    """
    optimized = img.copy()

    # Resize only if larger than max_size
    if optimized.width > max_size[0] or optimized.height > max_size[1]:
        optimized.thumbnail(max_size, Image.LANCZOS)

    # Convert palette/RGBA to RGB for JPEG output
    if optimized.mode in ("RGBA", "P", "LA"):
        background = Image.new("RGB", optimized.size, (255, 255, 255))
        if optimized.mode == "P":
            optimized = optimized.convert("RGBA")
        background.paste(optimized, mask=optimized.split()[-1])
        optimized = background
    elif optimized.mode != "RGB":
        optimized = optimized.convert("RGB")

    return strip_exif(optimized)


def save_image(img: Image.Image, path: str, fmt: str, quality: int) -> None:
    """Save image to disk, creating parent directories as needed."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, format=fmt, quality=quality)
