"""Shared location metadata and browser-safe image storage."""

import json
import logging
import os
import random
import unicodedata
from contextlib import contextmanager
from io import BytesIO
from typing import Literal
from uuid import UUID, uuid4

from filelock import FileLock, Timeout
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import settings

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
MapSource = Literal["streetview", "upload"]
logger = logging.getLogger(__name__)


class LocationStorageError(OSError):
    pass


@contextmanager
def _locations_lock():
    # A separate lock file also protects concurrent uploads in different processes.
    try:
        with FileLock(str(settings.location_data_file) + ".lock", timeout=10):
            yield
    except (OSError, Timeout, ValueError) as exc:
        raise LocationStorageError("Unable to access the location dataset. Please try again.") from exc


def _read_locations() -> list[dict]:
    records = json.loads(settings.location_data_file.read_text(encoding="utf-8"))
    if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
        raise ValueError("The location dataset must be a JSON array of objects.")
    return records


def load_locations() -> list[dict]:
    """Read the shared dataset afresh so uploads appear without a server restart."""
    with _locations_lock():
        return _read_locations()


def _write_locations(records: list[dict]) -> None:
    # Called with the lock held. Replace only after the complete JSON is on disk.
    path = settings.location_data_file
    temporary = path.with_name(path.name + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as output:
            output.write("[\n")
            output.write(",\n".join("  " + json.dumps(row, ensure_ascii=False, allow_nan=False) for row in records))
            output.write("\n]\n")
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def normalize_tag(value: str) -> str:
    value = " ".join(unicodedata.normalize("NFKC", value).split()).upper()
    if not 1 <= len(value) <= 32 or not all(c.isalnum() or c in " -_" for c in value):
        raise ValueError("Tags must be 1–32 characters: letters, numbers, spaces, - or _.")
    return value


def normalize_tags(values: list[str]) -> list[str]:
    tags = list(dict.fromkeys(normalize_tag(value) for value in values))
    if not 1 <= len(tags) <= 8:
        raise ValueError("Provide between 1 and 8 tags.")
    return tags


class UploadedLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    tag: list[str]
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False)
    bUserUpload: Literal[True] = True
    uploadImagePath: str
    uploaded_by: int

    _tags = field_validator("tag")(normalize_tags)


def append_uploaded_locations(locations: list[UploadedLocation]) -> None:
    """Append uploads atomically; repeated imports of the same IDs are harmless."""
    with _locations_lock():
        records = _read_locations()
        by_id = {row.get("id"): row for row in records}
        changed = False
        for location in locations:
            record = location.model_dump(mode="json")
            existing = by_id.get(record["id"])
            if existing is not None:
                if existing != record:
                    raise ValueError("A different location already uses this ID.")
                continue
            records.append(record)
            by_id[record["id"]] = record
            changed = True
        if changed:
            _write_locations(records)


def image_path(location_id: UUID):
    # Only server-generated UUIDs are used in paths, never tags or original filenames.
    return settings.location_upload_dir / "images" / f"{location_id}.webp"


def image_url(location_id: UUID) -> str:
    return f"/location/images/{location_id}"


def prepare_image(content: bytes) -> bytes:
    if not content or len(content) > MAX_IMAGE_BYTES:
        raise ValueError("Choose an image no larger than 10 MB.")
    try:
        with Image.open(BytesIO(content)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP", "GIF", "BMP"}:
                raise ValueError("Supported images: JPEG, PNG, WebP, GIF and BMP.")
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValueError("Choose an image with no more than 16 million pixels.")
            # Decode, apply camera orientation, and copy pixels into a fresh image.
            # This removes EXIF/GPS and other metadata that could reveal the answer.
            # Animated images use their first frame.
            oriented = ImageOps.exif_transpose(image).convert("RGBA")
            clean = Image.new("RGBA", oriented.size)
            clean.paste(oriented)
            output = BytesIO()
            clean.save(output, format="WEBP", quality=90)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("The file is not a valid supported image.") from exc


def save_location(content: bytes, tags: list[str], lat: float, lng: float, user_id: int) -> UploadedLocation:
    location_id = uuid4()
    location = UploadedLocation(id=location_id, tag=tags, lat=lat, lng=lng,
                                uploadImagePath=f"images/{location_id}.webp", uploaded_by=user_id)
    encoded = prepare_image(content)
    photo = image_path(location_id)
    photo.parent.mkdir(parents=True, exist_ok=True)
    try:
        photo.write_bytes(encoded)
        # Publish the JSON entry last, after the image is ready to serve.
        append_uploaded_locations([location])
    except OSError:
        photo.unlink(missing_ok=True)
        raise
    return location


def uploaded_locations(records: list[dict] | None = None) -> list[UploadedLocation]:
    locations = []
    for record in load_locations() if records is None else records:
        if not record.get("bUserUpload", False):
            continue
        try:
            location = UploadedLocation.model_validate(record)
            if location.uploadImagePath == f"images/{location.id}.webp" and image_path(location.id).is_file():
                locations.append(location)
        except (OSError, ValueError):
            logger.warning("Skipping invalid uploaded location metadata: %s", record.get("id"))
    return locations


def generate_uploaded_location(tag: str, previous_id: UUID | None = None) -> UploadedLocation:
    selected_tag = normalize_tag(tag)
    candidates = [location for location in uploaded_locations() if selected_tag in location.tag]
    if not candidates:
        raise LookupError("No uploaded locations are available for this tag.")
    alternatives = [location for location in candidates if location.id != previous_id]
    return random.choice(alternatives or candidates)
