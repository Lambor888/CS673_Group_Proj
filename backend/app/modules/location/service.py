import json
import random
import re
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from pydantic import BaseModel, Field, ValidationError

from app.config import settings
from app.modules.location.storage import LocationStorageError, load_locations, normalize_tag


class LocationError(Exception):
    pass


class Location(BaseModel):
    pano_id: str = Field(min_length=1)
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False)


class CapitalPoint(BaseModel):
    name: str = Field(min_length=1)
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False)


class CapitalLocation(BaseModel):
    code: str = Field(min_length=2, max_length=2)
    country: str = Field(min_length=1)
    capitals: list[CapitalPoint] = Field(min_length=1)


CAPITALS = tuple(CapitalLocation.model_validate(row) for row in json.loads(
    (Path(__file__).parent / 'capitals.json').read_text(encoding='utf-8')))


def generate_capital_location(used_countries=()) -> CapitalLocation:
    """Return a country and its capital coordinates, without calling Google.

    Reuse the full pool after every country has appeared, allowing unlimited rounds.
    """
    candidates = [country for country in CAPITALS if country.code not in used_countries]
    return random.choice(candidates or CAPITALS)


def lookup_location(lat: float, lng: float) -> Location | None:
    key = settings.google_maps_api_key.strip()
    if not key:
        raise LocationError("Configure GOOGLE_MAPS_API_KEY in backend/.env before starting a round.")
    query = urlencode({"location": f"{lat},{lng}", "key": key, "radius": 200, "source": "outdoor"})
    try:
        with urlopen("https://maps.googleapis.com/maps/api/streetview/metadata?" + query, timeout=4) as response:
            data = json.load(response)
    except (URLError, TimeoutError, OSError, ValueError):
        # Never expose the request URL: it contains the server API key.
        raise LocationError("Unable to reach Google Street View. Please try again.") from None
    if not isinstance(data, dict):
        raise LocationError("Google returned invalid street-view metadata.")
    status = data.get("status")
    if status in ("ZERO_RESULTS", "NOT_FOUND"):
        return None
    if status != "OK":
        messages = {
            "REQUEST_DENIED": "Google denied the request. Check the server key and enable Street View Static API.",
            "OVER_QUERY_LIMIT": "Google Street View request limit reached. Please try later.",
        }
        raise LocationError(messages.get(status, "Google Street View is unavailable. Please try again."))
    # Metadata may select contributor panoramas even for outdoor requests.
    # Accept only unambiguous Google attribution; this does not guarantee tile availability.
    attribution = data.get("copyright", "")
    if not isinstance(attribution, str) or not re.fullmatch(
        r"(?:©\s*)?(?:\d{4}\s+)?Google", attribution.strip(), re.IGNORECASE
    ):
        return None
    try:
        return Location(pano_id=data["pano_id"], lat=data["location"]["lat"], lng=data["location"]["lng"])
    except (KeyError, TypeError, ValidationError):
        raise LocationError("Google returned invalid street-view metadata.") from None


def generate_location(used_panos=(), *, tag: str | None = None, allow_repeat: bool = False) -> Location:
    """Select official Street View only, optionally within a case-insensitive tag."""
    selected_tag = normalize_tag(tag) if tag is not None else None
    try:
        records = load_locations()
    except LocationStorageError as exc:
        raise LocationError(str(exc)) from exc
    candidates = [spot for spot in records if not spot.get("bUserUpload", False)
                  and (selected_tag is None or selected_tag in spot.get("tag", []))]
    if not candidates:
        raise LocationError("No street-view locations are available for this tag.")
    fallback = None
    for spot in random.sample(candidates, len(candidates)):
        location = lookup_location(spot["lat"], spot["lng"])
        if location is not None and location.pano_id not in used_panos:
            return location
        if location is not None:
            fallback = location
    # Practice maps may contain a single location. Existing game modes still forbid repeats.
    if allow_repeat and fallback is not None:
        return fallback
    raise LocationError("No new street view found. Please try again.")
