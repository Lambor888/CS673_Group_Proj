from types import SimpleNamespace
from uuid import UUID

import pytest

from app.modules.location import service, storage
from app.modules.rounds.service import SinglePlayerGame


def test_every_location_is_valid():
    locations = [spot for spot in storage.load_locations() if not spot.get("bUserUpload", False)]
    names = [spot["name"] for spot in locations]
    assert len(names) == len(set(names)) >= 500
    assert len({UUID(spot["id"]) for spot in locations}) == len(names)
    assert len({(spot["lat"], spot["lng"]) for spot in locations}) == len(names)
    for spot in locations:
        assert len(spot["tag"]) == 1 and spot["tag"][0] == spot["tag"][0].upper()
        assert spot["bUserUpload"] is False and spot["uploadImagePath"] == ""
        assert -90 <= spot["lat"] <= 90 and -180 <= spot["lng"] <= 180


def test_no_repeats_until_every_location_is_used(monkeypatch):
    locations = [spot for spot in storage.load_locations() if not spot.get("bUserUpload", False)]
    monkeypatch.setattr(service, "lookup_location",
                        lambda lat, lng: service.Location(pano_id=f"{lat},{lng}", lat=lat, lng=lng))
    used = set()
    for _ in locations:
        used.add(service.generate_location(used).pano_id)
    assert len(used) == len(locations)
    with pytest.raises(service.LocationError, match="No new"):
        service.generate_location(used)


def test_game_excludes_every_earlier_round():
    seen = []

    def make_location(used_panos):
        seen.append(set(used_panos))
        return SimpleNamespace(pano_id=f"pano{len(seen)}", lat=0.0, lng=0.0)

    game = SinglePlayerGame.start(1, make_location)
    for number in range(1, 5):
        game.current.finished = True
        game.start_next(number, make_location)
    assert seen[-1] == {"pano1", "pano2", "pano3", "pano4"}
