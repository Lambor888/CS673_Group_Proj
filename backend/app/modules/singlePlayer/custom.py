"""Tag-based single-player practice. No timers, match limits or leaderboard writes."""

from dataclasses import dataclass, field
from threading import Lock
from time import monotonic
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, field_validator

from app.modules.auth.deps import get_current_user
from app.modules.location.service import Location, LocationError, generate_location
from app.modules.location.storage import (
    LocationStorageError, MapSource, UploadedLocation, generate_uploaded_location, image_url, normalize_tag,
)
from app.modules.singlePlayer.router import Guess, Result

router = APIRouter(prefix="/singleplayer/custom", tags=["singleplayer"])


class StartMap(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tag: str
    source: MapSource = "upload"
    previous_round_id: UUID | None = None

    _tag = field_validator("tag")(normalize_tag)


class MapRoundOut(BaseModel):
    round_id: UUID
    tag: str
    source: MapSource
    image_url: str | None = None
    pano_id: str | None = None
    result: Result | None = None


@dataclass
class MapRound:
    location: UploadedLocation | Location
    tag: str
    source: MapSource
    previous_id: UUID | None = None
    id: UUID = field(default_factory=uuid4)
    result: Result | None = None
    created_at: float = field(default_factory=monotonic)

    def output(self) -> MapRoundOut:
        return MapRoundOut(round_id=self.id, tag=self.tag, source=self.source, result=self.result,
                           image_url=image_url(self.location.id) if isinstance(self.location, UploadedLocation) else None,
                           pano_id=self.location.pano_id if isinstance(self.location, Location) else None)


# Same development model as singleplayer: one active question per user, one worker.
rounds: dict[int, MapRound] = {}
round_lock = Lock()


@router.post("/round", response_model=MapRoundOut)
def start_map(body: StartMap, user=Depends(get_current_user)):
    with round_lock:
        for user_id, item in list(rounds.items()):
            if monotonic() - item.created_at > 7200:
                del rounds[user_id]
        current = rounds.get(user.id)
        same_map = current is not None and current.tag == body.tag and current.source == body.source
        if body.previous_round_id is None and same_map:
            return current.output()
        if body.previous_round_id is not None:
            if same_map and current.previous_id == body.previous_round_id:
                return current.output()
            if not same_map or current.id != body.previous_round_id:
                raise HTTPException(409, "Location expired or changed. Return to the map list and try again.")
            if current.result is None:
                raise HTTPException(409, "Submit your guess before loading another location.")
        try:
            if body.source == "upload":
                previous = current.location.id if same_map else None
                location = generate_uploaded_location(body.tag, previous)
            else:
                used = {current.location.pano_id} if same_map else set()
                location = generate_location(used, tag=body.tag, allow_repeat=True)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from None
        except (LocationError, LocationStorageError) as exc:
            raise HTTPException(503, str(exc)) from None
        new_round = MapRound(location=location, tag=body.tag, source=body.source,
                             previous_id=body.previous_round_id)
        rounds[user.id] = new_round
        return new_round.output()


@router.post("/round/{round_id}/guess", response_model=Result)
def guess_location(round_id: UUID, body: Guess, user=Depends(get_current_user)):
    with round_lock:
        current = rounds.get(user.id)
        if not current or current.id != round_id or monotonic() - current.created_at > 7200:
            raise HTTPException(404, "Location not found or expired. Return to the map list and try again.")
        if current.result is None:
            current.result = Result.for_location(current.location.lat, current.location.lng, body)
        # Reuse single-player scoring without recording practice in player history.
        return current.result
