from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from PIL import Image
import pytest

from app.main import app
from app.modules.auth.deps import get_current_user
from app.modules.location import service, storage
from app.modules.profile.models import GameHistory, RoundResult
from app.modules.singlePlayer import custom
from app.scoring import MAX_ROUND_SCORE, single_player_round_score


@pytest.fixture(autouse=True)
def isolate_uploads(tmp_path, monkeypatch):
    # Tests must never append to the real, versioned location dataset.
    presets = [spot for spot in storage.load_locations() if not spot.get("bUserUpload", False)]
    data_file = tmp_path / "locations.json"
    data_file.write_text(json.dumps(presets), encoding="utf-8")
    monkeypatch.setattr(storage.settings, "location_data_file", data_file)
    monkeypatch.setattr(storage.settings, "location_upload_dir", tmp_path / "locations")
    custom.rounds.clear()
    yield
    custom.rounds.clear()


def authenticate(user_id=1):
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=user_id)


def image_bytes(format="PNG"):
    out = BytesIO()
    Image.new("RGB", (32, 24), "red").save(out, format=format)
    return out.getvalue()


def upload(client, tags="usa, Ny, USA", lat=40, lng=-74, content=None, filename="photo.png"):
    return client.post("/location/upload", data={"tag": tags, "lat": lat, "lng": lng},
                       files={"image": (filename, content if content is not None else image_bytes(), "image/png")})


@pytest.mark.parametrize("format", ["JPEG", "PNG", "WEBP", "GIF", "BMP"])
def test_upload_formats_and_shared_tags(client, format):
    authenticate()
    response = upload(client, content=image_bytes(format))
    assert response.status_code == 201, response.text
    saved = response.json()
    assert saved["tag"] == ["USA", "NY"]
    assert set(saved) == {"id", "tag", "image_url"}
    record = next(row for row in storage.load_locations() if row["id"] == saved["id"])
    assert record["bUserUpload"] is True
    assert record["lat"] == 40 and record["lng"] == -74
    assert record["uploadImagePath"] == f"images/{saved['id']}.webp"
    assert not list(storage.settings.location_upload_dir.glob("*.json"))
    authenticate(2)
    tags = client.get("/location/tags").json()
    assert {"source": "upload", "tag": "NY", "count": 1} in tags
    assert {"source": "upload", "tag": "USA", "count": 1} in tags
    image = client.get(saved["image_url"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/webp"
    assert Image.open(BytesIO(image.content)).size == (32, 24)
    # The image endpoint cannot be used to read a metadata JSON or another server file.
    assert client.get(f"/location/images/{saved['id']}.json").status_code == 422


def test_actual_content_is_validated_not_filename_or_mime(client):
    authenticate()
    for content in [b"not an image", b'<svg xmlns="http://www.w3.org/2000/svg"></svg>', b""]:
        assert upload(client, content=content).status_code == 422
    assert not storage.uploaded_locations()


def test_metadata_removed_and_orientation_applied():
    photo = Image.new("RGB", (32, 24), "blue")
    exif = Image.Exif()
    exif[274] = 6  # 90 degree camera orientation
    exif[270] = "Private location information"
    original = BytesIO()
    photo.save(original, format="JPEG", exif=exif)
    converted = Image.open(BytesIO(storage.prepare_image(original.getvalue())))
    assert converted.size == (24, 32)
    assert not converted.getexif()
    assert "exif" not in converted.info


@pytest.mark.parametrize("tags", ["", "   ", "USA,", "../NY", "x" * 33, ",".join(str(i) for i in range(9))])
def test_invalid_tags_rejected(client, tags):
    authenticate()
    assert upload(client, tags=tags).status_code == 422
    assert not storage.uploaded_locations()


@pytest.mark.parametrize("lat,lng", [(91, 0), (0, -181), ("nan", 0), (0, "inf")])
def test_invalid_coordinates_rejected(client, lat, lng):
    authenticate()
    assert upload(client, lat=lat, lng=lng).status_code == 422


def test_oversized_image_rejected(client, monkeypatch):
    authenticate()
    monkeypatch.setattr(storage, "MAX_IMAGE_BYTES", 10)
    assert upload(client).status_code == 413
    monkeypatch.setattr(storage, "MAX_IMAGE_BYTES", 1024)
    monkeypatch.setattr(storage, "MAX_IMAGE_PIXELS", 100)
    assert upload(client).status_code == 422


def test_auth_required(client):
    assert client.get("/location/tags").status_code == 401
    assert upload(client).status_code == 401
    assert client.post("/singleplayer/custom/round", json={"tag": "NY"}).status_code == 401


def test_concurrent_uploads_and_reload_keep_all_locations():
    presets = storage.load_locations()
    content = image_bytes()
    def save(user):
        return storage.save_location(content, ["nY"], 40, -74, user)
    with ThreadPoolExecutor(max_workers=4) as executor:
        created = list(executor.map(save, range(8)))
    # Reading from disk again simulates a new process: no cached index to lose updates.
    assert {spot.id for spot in storage.uploaded_locations()} == {spot.id for spot in created}
    assert all(spot.tag == ["NY"] for spot in storage.uploaded_locations())
    assert storage.load_locations()[:len(presets)] == presets


def save_in_process(data_file, upload_dir, user_id):
    storage.settings.location_data_file = Path(data_file)
    storage.settings.location_upload_dir = Path(upload_dir)
    return str(storage.save_location(image_bytes(), ["NY"], 40, -74, user_id).id)


def test_separate_process_uploads_preserve_all_records():
    presets = storage.load_locations()
    with ProcessPoolExecutor(max_workers=3) as executor:
        jobs = [executor.submit(save_in_process, str(storage.settings.location_data_file),
                                str(storage.settings.location_upload_dir), user) for user in range(8)]
        ids = {job.result(timeout=30) for job in jobs}
    records = storage.load_locations()
    assert records[:len(presets)] == presets
    assert {row["id"] for row in records[len(presets):]} == ids
    assert len(records) == len(presets) + 8


def test_import_uploads_preserves_presets_and_is_idempotent():
    presets = storage.load_locations()
    imported = [storage.UploadedLocation(id=uuid4(), tag=["NJIT"], lat=40, lng=-74,
                                        uploadImagePath="images/example.webp", uploaded_by=1)]
    storage.append_uploaded_locations(imported)
    storage.append_uploaded_locations(imported)
    assert storage.load_locations() == presets + [imported[0].model_dump(mode="json")]
    conflicting = imported[0].model_copy(update={"lat": 41})
    with pytest.raises(storage.LocationStorageError):
        storage.append_uploaded_locations([conflicting])
    assert storage.load_locations() == presets + [imported[0].model_dump(mode="json")]


@pytest.mark.parametrize("broken", ["not json", "{}", "[1]"])
def test_broken_dataset_is_not_overwritten(client, broken):
    authenticate()
    storage.settings.location_data_file.write_text(broken, encoding="utf-8")
    assert upload(client).status_code == 503
    assert storage.settings.location_data_file.read_text(encoding="utf-8") == broken
    assert not list(storage.settings.location_upload_dir.rglob("*.webp"))


def test_failed_json_replace_preserves_dataset_and_removes_new_photo(client, monkeypatch):
    authenticate()
    before = storage.settings.location_data_file.read_bytes()
    def fail_replace(*args):
        raise PermissionError("Dataset is not writable")
    monkeypatch.setattr(Path, "replace", fail_replace)
    assert upload(client).status_code == 503
    assert storage.settings.location_data_file.read_bytes() == before
    assert not list(storage.settings.location_upload_dir.rglob("*.webp"))
    assert not storage.settings.location_data_file.with_suffix(".json.tmp").exists()


def test_image_requires_entry_in_shared_dataset(client):
    authenticate()
    photo = upload(client).json()
    records = [row for row in storage.load_locations() if row["id"] != photo["id"]]
    storage.settings.location_data_file.write_text(json.dumps(records), encoding="utf-8")
    assert client.get(photo["image_url"]).status_code == 404


def test_photo_guess_retries_and_no_profile_writes(client, db_session, monkeypatch):
    authenticate()
    upload(client, tags="NY", lat=0, lng=0)
    upload(client, tags="NY", lat=0, lng=0)
    upload(client, tags="CA", lat=50, lng=50)
    def no_google(*args, **kwargs):
        pytest.fail("Photo maps must not call Google for a location")
    monkeypatch.setattr(service, "lookup_location", no_google)
    authenticate(2)
    start_body = {"source": "upload", "tag": " ny "}
    response = client.post("/singleplayer/custom/round", json=start_body)
    assert response.status_code == 200, response.text
    first = response.json()
    assert first["tag"] == "NY" and first["image_url"] and first["pano_id"] is None
    assert first["result"] is None and "lat" not in first and "lng" not in first
    assert client.post("/singleplayer/custom/round", json=start_body).json() == first
    next_body = {**start_body, "previous_round_id": first["round_id"]}
    assert client.post("/singleplayer/custom/round", json=next_body).status_code == 409
    path = f"/singleplayer/custom/round/{first['round_id']}/guess"
    authenticate(1)
    assert client.post(path, json={"lat": 0, "lng": 0}).status_code == 404
    authenticate(2)
    result = client.post(path, json={"lat": 0, "lng": 1}).json()
    assert result["distance_km"] == pytest.approx(111.195, abs=0.001)
    assert result["score"] == single_player_round_score(result["distance_km"])
    assert client.post(path, json={"lat": 70, "lng": 1}).json() == result
    second = client.post("/singleplayer/custom/round", json=next_body).json()
    assert second["image_url"] != first["image_url"]
    assert client.post("/singleplayer/custom/round", json=next_body).json() == second
    assert client.post(path, json={"lat": 0, "lng": 0}).status_code == 404
    assert db_session.query(RoundResult).count() == 0
    assert db_session.query(GameHistory).count() == 0


def test_single_location_can_be_played_again_without_round_limit(client):
    authenticate()
    upload(client, tags="NJIT", lat=40, lng=-74)
    body = {"tag": "njit"}
    for _ in range(6):
        question = client.post("/singleplayer/custom/round", json=body).json()
        result = client.post(f"/singleplayer/custom/round/{question['round_id']}/guess",
                             json={"lat": 40, "lng": -74}).json()
        assert result["score"] == MAX_ROUND_SCORE
        body["previous_round_id"] = question["round_id"]


def test_unknown_tag_never_falls_back_to_other_locations(client):
    authenticate()
    upload(client, tags="NY")
    assert client.post("/singleplayer/custom/round", json={"tag": "UNKNOWN"}).status_code == 404


def test_default_and_tagged_streetview_exclude_uploads(monkeypatch):
    records = [
        {"lat": 1, "lng": 1, "tag": ["USA", "NY"], "bUserUpload": False},
        {"lat": 2, "lng": 2, "tag": ["USA", "CA"], "bUserUpload": False},
        {"lat": 3, "lng": 3, "tag": ["USA", "NY"], "bUserUpload": True},
    ]
    storage.settings.location_data_file.write_text(json.dumps(records), encoding="utf-8")
    calls = []
    def lookup(lat, lng):
        calls.append(lat)
        return service.Location(pano_id=str(lat), lat=lat, lng=lng)
    monkeypatch.setattr(service, "lookup_location", lookup)
    assert service.generate_location(tag=" nY ").lat == 1
    assert calls == [1]
    calls.clear()
    with pytest.raises(service.LocationError):
        service.generate_location({"1", "2"})
    assert set(calls) == {1, 2}
    assert service.generate_location({"1"}, tag="NY", allow_repeat=True).lat == 1
    with pytest.raises(service.LocationError):
        service.generate_location(tag="UNKNOWN")


def test_streetview_map_forwards_tag_and_keeps_original_game_separate(client, monkeypatch):
    authenticate()
    seen = []
    def generate(used, *, tag, allow_repeat):
        seen.append((used, tag, allow_repeat))
        return service.Location(pano_id="ny-pano", lat=0, lng=0)
    monkeypatch.setattr(custom, "generate_location", generate)
    question = client.post("/singleplayer/custom/round", json={"source": "streetview", "tag": "ny"}).json()
    assert seen == [(set(), "NY", True)]
    assert question["pano_id"] == "ny-pano" and question["image_url"] is None
    result = client.post(f"/singleplayer/custom/round/{question['round_id']}/guess", json={"lat": 0, "lng": 0}).json()
    assert result["score"] == MAX_ROUND_SCORE
