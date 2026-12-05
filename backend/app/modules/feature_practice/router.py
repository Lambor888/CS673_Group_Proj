import random
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
import random
from app.modules.auth.deps import get_current_user
from app.modules.auth.models import User

router = APIRouter(prefix="/features", tags=["feature practice"])

IMAGE_ROOT = Path(__file__).resolve().parent / "images"
FEATURES = ["rooftops", "vegetation", "people", "car", "poles"]
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


class ImageInfo(BaseModel):
    id: str
    url: str


class ImageList(BaseModel):
    images: list[ImageInfo]


@router.get("/{ind}/images", response_model=ImageList)
def list_images(ind: int, user: User = Depends(get_current_user)):
    if ind < 0 or ind >= len(FEATURES):
        raise HTTPException(404, "Unknown feature.")
    feature = FEATURES[ind]
    folder = IMAGE_ROOT / feature
    if not folder.is_dir():
        return ImageList(images=[])

    files = [p for p in folder.iterdir() if p.suffix.lower() in EXTENSIONS]
    random.shuffle(files)
    img_lst = [ImageInfo(id=p.name, url=f"/features/{ind}/images/{p.name}") for p in files]
    sub_lst = random.sample(img_lst, 10)
    return ImageList(images=sub_lst)


@router.get("/{ind}/images/{name}")
def get_image(ind: int, name: str):
    if ind < 0 or ind >= len(FEATURES):
        raise HTTPException(404, "Unknown feature.")
    folder = (IMAGE_ROOT / FEATURES[ind]).resolve()
    path = (folder / name).resolve()
    if path.parent != folder or path.suffix.lower() not in EXTENSIONS or not path.is_file():
        raise HTTPException(404, "No such image.")
    print(path)
    return FileResponse(path)