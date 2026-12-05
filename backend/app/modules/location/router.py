from collections import Counter
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.modules.auth.deps import get_current_user
from app.modules.location import storage

router = APIRouter(prefix="/location", tags=["location"])
logger = logging.getLogger(__name__)


class MapTag(BaseModel):
    tag: str
    source: storage.MapSource
    count: int


class UploadOut(BaseModel):
    id: UUID
    tag: list[str]
    image_url: str


@router.get("/tags", response_model=list[MapTag])
def list_tags(user=Depends(get_current_user)):
    try:
        records = storage.load_locations()
    except storage.LocationStorageError as exc:
        raise HTTPException(503, str(exc)) from None
    counts = Counter(("streetview", storage.normalize_tag(tag))
                     for spot in records if not spot.get("bUserUpload", False)
                     for tag in set(spot["tag"]))
    counts.update(("upload", tag) for spot in storage.uploaded_locations(records) for tag in spot.tag)
    return [MapTag(source=source, tag=tag, count=count)
            for (source, tag), count in sorted(counts.items())]


@router.post("/upload", response_model=UploadOut, status_code=201)
def upload_location(
    image: UploadFile = File(...),
    tag: str = Form(..., max_length=512),
    lat: float = Form(..., ge=-90, le=90, allow_inf_nan=False),
    lng: float = Form(..., ge=-180, le=180, allow_inf_nan=False),
    user=Depends(get_current_user),
):
    try:
        tags = storage.normalize_tags(tag.replace("，", ",").split(","))
        content = image.file.read(storage.MAX_IMAGE_BYTES + 1)
        if len(content) > storage.MAX_IMAGE_BYTES:
            raise HTTPException(413, "Choose an image no larger than 10 MB.")
        location = storage.save_location(content, tags, lat, lng, user.id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except OSError:
        logger.exception("Unable to save uploaded location")
        raise HTTPException(503, "Unable to save the location. Please try again.") from None
    return UploadOut(id=location.id, tag=location.tag, image_url=storage.image_url(location.id))


@router.get("/images/{location_id}")
def get_image(location_id: UUID):
    # Photos are shared assets. Metadata/coordinates are never served as static files.
    photo = storage.image_path(location_id)
    try:
        registered = any(spot.id == location_id for spot in storage.uploaded_locations())
    except storage.LocationStorageError as exc:
        raise HTTPException(503, str(exc)) from None
    if not photo.is_file() or not registered:
        raise HTTPException(404, "Image not found.")
    return FileResponse(photo, media_type="image/webp", headers={"X-Content-Type-Options": "nosniff"})
