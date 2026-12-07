from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from datetime import datetime
from app.modules.auth.models import User
from app.modules.profile.models import RoundResult, GameHistory


class Stats(BaseModel):
    rounds_played: int
    total_score: int
    best_score: int | None
    average_score: float | None
    best_distance_km: float | None
    average_distance_km: float | None


def record_round(db: Session, user_id: int, mode: str, score: int, distance_km: float) -> None:
    """Save a finished round. Call it once per scored guess, from any game mode."""
    db.add(RoundResult(user_id=user_id, mode=mode, score=score, distance_km=distance_km))
    db.commit()


def stats_for(db: Session, user_id: int) -> Stats:
    count, total, best, avg, closest, avg_km = db.execute(
        select(
            func.count(RoundResult.id),
            func.coalesce(func.sum(RoundResult.score), 0),
            func.max(RoundResult.score),
            func.avg(RoundResult.score),
            func.min(RoundResult.distance_km),
            func.avg(RoundResult.distance_km),
        ).where(RoundResult.user_id == user_id)
    ).one()
    return Stats(
        rounds_played=count,
        total_score=total,
        best_score=best,
        average_score=round(avg, 1) if avg is not None else None,
        best_distance_km=round(closest, 3) if closest is not None else None,
        average_distance_km=round(avg_km, 3) if avg_km is not None else None,
    )


class HistoryEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    mode: str
    final_score: int
    rounds_played: int
    players: int
    placement: int | None
    won: bool
    created_at: datetime


def record_game(db: Session, user_id: int, mode: str, final_score: int, rounds_played: int,
                players: int = 1, placement: int | None = None, won: bool = False) -> None:
    db.add(GameHistory(user_id=user_id, mode=mode, final_score=final_score, rounds_played=rounds_played,
                       players=players, placement=placement, won=won))
    db.commit()


def history_for(db: Session, user_id: int, limit: int = 20) -> list[GameHistory]:
    return list(db.scalars(
        select(GameHistory).where(GameHistory.user_id == user_id)
        .order_by(GameHistory.created_at.desc(), GameHistory.id.desc()).limit(limit)
    ))

class LeaderboardEntry(BaseModel):
    rank: int
    username: str
    best_score: int
    games: int
    wins: int


def leaderboard(db: Session, mode: str = "single", user_ids: list[int] | None = None,
                limit: int = 50) -> list[LeaderboardEntry]:
    """Score modes: best final score, first to reach it wins ties. lobby: wins, then win rate, then games.
    user_ids limits it (friends board)."""
    query = (select(User.username, GameHistory.final_score, GameHistory.won)
             .join(User, User.id == GameHistory.user_id)
             .where(GameHistory.mode == mode)
             .order_by(GameHistory.created_at, GameHistory.id))
    if user_ids is not None:
        query = query.where(GameHistory.user_id.in_(user_ids))
    players: dict[str, dict] = {}
    for order, (name, score, won) in enumerate(db.execute(query)):
        p = players.setdefault(name, {"username": name, "best_score": score, "games": 0, "wins": 0, "reached": order})
        if score > p["best_score"]:
            p.update(best_score=score, reached=order)
        p["games"] += 1
        p["wins"] += won
    key = ((lambda p: (-p["wins"], -p["wins"] / p["games"], -p["games"], p["username"])) if mode == "lobby"
           else (lambda p: (-p["best_score"], p["reached"], p["username"])))
    return [LeaderboardEntry(rank=rank, **p) for rank, p in enumerate(sorted(players.values(), key=key)[:limit], start=1)]
