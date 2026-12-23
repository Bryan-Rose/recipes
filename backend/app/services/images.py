"""Image files on disk. Each upload gets a fresh random name, so a URL never changes content."""

import base64
import io
import secrets
from pathlib import Path

from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from app.models.cookbook import Cookbook
from app.models.recipe import Recipe
from app.schemas.recipes import ImageUpload

# The files saved for one image, by suffix; GET /images/ serves only names matching these.
SUFFIXES = ("", "-thumb")

# What the browser makes of an upload (frontend/src/components/photos.ts): the longest side of each file, and its quality.
MAX_SIDE, THUMB_SIDE, QUALITY = 1600, 400, 85


class UnreadableImageError(Exception):
    pass


def to_upload(data: bytes) -> ImageUpload:
    """A picture in any common format as the two JPEGs a browser would send, for pictures that don't come from one."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGBA")
            # JPEG has no transparency; without this it would turn black.
            flat = Image.new("RGB", image.size, "white")
            flat.paste(image, mask=image)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise UnreadableImageError(str(exc)) from exc

    def jpeg(side: int) -> str:
        flat.thumbnail((side, side))  # keeps the shape, and never enlarges
        out = io.BytesIO()
        flat.save(out, "JPEG", quality=QUALITY)
        return base64.b64encode(out.getvalue()).decode()

    return ImageUpload(full=jpeg(MAX_SIDE), thumb=jpeg(THUMB_SIDE))


def save(directory: Path, upload: ImageUpload) -> str:
    """Writes both files and returns the name to store in the database."""
    directory.mkdir(parents=True, exist_ok=True)
    name = secrets.token_hex(16)
    try:
        for suffix, data in zip(SUFFIXES, (upload.full, upload.thumb), strict=True):
            (directory / f"{name}{suffix}.jpg").write_bytes(base64.b64decode(data))
    except Exception:
        delete(directory, name)  # e.g. disk full on the thumbnail: no row will name the full file
        raise
    return name


def delete(directory: Path, name: str | None) -> None:
    if name:
        for suffix in SUFFIXES:
            (directory / f"{name}{suffix}.jpg").unlink(missing_ok=True)


def commit(db: Session, directory: Path, new_image: str | None) -> None:
    """Commits, deleting the image files just written if the row that names them wasn't saved."""
    try:
        db.commit()
    except Exception:
        delete(directory, new_image)
        raise


def replace(db: Session, row: Recipe | Cookbook, directory: Path, upload: ImageUpload | None) -> None:
    """Replaces or (with None) removes the row's image; the old files go once the change is saved."""
    old = row.image
    row.image = save(directory, upload) if upload else None
    commit(db, directory, row.image)
    delete(directory, old)
    db.refresh(row)
