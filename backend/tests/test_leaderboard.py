from datetime import datetime

from sqlalchemy import select

from app.modules.auth.models import User, UserFriend
from app.modules.profile.models import GameHistory


def account(client, name):
    client.post("/auth/register", json={"username": name, "email": f"{name}@example.com", "password": "password123"})
    token = client.post("/auth/login", data={"username": name, "password": "password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def game(db, user_id, score, mode="single", won=False, day=None):
    db.add(GameHistory(user_id=user_id, mode=mode, final_score=score, rounds_played=5, players=1, won=won,
                       **({"created_at": datetime(2026, 1, day)} if day else {})))
    db.commit()


def setup(client, db):
    headers = {name: account(client, name) for name in ("alice", "bob", "carol")}
    ids = {u.username: u.id for u in db.scalars(select(User))}
    game(db, ids["alice"], 9000)
    game(db, ids["alice"], 12000)
    game(db, ids["bob"], 15000)
    game(db, ids["carol"], 11000)
    game(db, ids["carol"], 99999, mode="lobby")
    game(db, ids["bob"], 7, mode="flags")
    return headers, ids


def rows(response):
    assert response.status_code == 200
    return [(e["rank"], e["username"], e["best_score"], e["games"]) for e in response.json()]


def test_global_board_ranks_each_players_best_game(client, db_session):
    headers, _ = setup(client, db_session)
    assert rows(client.get("/profile/leaderboard", headers=headers["alice"])) == [
        (1, "bob", 15000, 1), (2, "alice", 12000, 2), (3, "carol", 11000, 1)]


def test_friends_board_shows_only_you_and_your_friends(client, db_session):
    headers, ids = setup(client, db_session)
    db_session.add(UserFriend(user_id=ids["alice"], friend_id=ids["carol"]))
    db_session.commit()
    assert rows(client.get("/profile/leaderboard?scope=friends", headers=headers["alice"])) == [
        (1, "alice", 12000, 2), (2, "carol", 11000, 1)]


def test_board_is_per_mode_and_needs_login(client, db_session):
    headers, _ = setup(client, db_session)
    assert rows(client.get("/profile/leaderboard?mode=lobby", headers=headers["bob"])) == [(1, "carol", 99999, 1)]
    assert rows(client.get("/profile/leaderboard?mode=flags", headers=headers["bob"])) == [(1, "bob", 7, 1)]
    assert client.get("/profile/leaderboard?mode=flag", headers=headers["bob"]).status_code == 422
    assert client.get("/profile/leaderboard").status_code == 401


def test_friends_board_works_with_a_mode(client, db_session):
    headers, ids = setup(client, db_session)
    game(db_session, ids["alice"], 5, mode="flags")
    db_session.add(UserFriend(user_id=ids["carol"], friend_id=ids["alice"]))
    db_session.commit()
    assert rows(client.get("/profile/leaderboard?mode=flags&scope=friends", headers=headers["carol"])) == [
        (1, "alice", 5, 1)]


def test_score_ties_go_to_whoever_reached_the_best_score_first(client, db_session):
    headers, ids = setup(client, db_session)
    game(db_session, ids["alice"], 20000, day=3)
    game(db_session, ids["bob"], 20000, day=2)
    game(db_session, ids["bob"], 20000, day=5)
    assert rows(client.get("/profile/leaderboard", headers=headers["alice"]))[:2] == [
        (1, "bob", 20000, 3), (2, "alice", 20000, 3)]


def test_lobby_board_ranks_by_wins_then_win_rate_then_games(client, db_session):
    headers = {name: account(client, name) for name in ("alice", "bob", "carol", "dave", "erin")}
    ids = {u.username: u.id for u in db_session.scalars(select(User))}
    for name, wins, losses in (("alice", 2, 2), ("bob", 2, 0), ("carol", 3, 7), ("dave", 0, 1), ("erin", 0, 2)):
        for i in range(wins + losses):
            game(db_session, ids[name], 1000 * len(name), mode="lobby", won=i < wins)
    board = client.get("/profile/leaderboard?mode=lobby", headers=headers["alice"]).json()
    assert [(e["username"], e["wins"], e["games"]) for e in board] == [
        ("carol", 3, 10), ("bob", 2, 2), ("alice", 2, 4), ("erin", 0, 2), ("dave", 0, 1)]


def test_feature_practice_results_and_capitals_have_their_own_boards(client, db_session):
    headers, ids = setup(client, db_session)
    game(db_session, ids["carol"], 4000, mode="capitals")
    post = lambda ind, body, h=headers["alice"]: client.post(f"/features/{ind}/result", json=body, headers=h).status_code
    assert post(0, {"correct": 7}) == post(4, {"correct": 10}) == post(1, {"correct": 3}) == 204
    assert post(2, {"correct": 11}) == post(2, {"correct": -1}) == post(2, {}) == 422
    assert post(5, {"correct": 5}) == post(-1, {"correct": 5}) == 404
    assert post(0, {"correct": 5}, {}) == 401
    assert rows(client.get("/profile/leaderboard?mode=features", headers=headers["bob"])) == [(1, "alice", 10, 3)]
    assert rows(client.get("/profile/leaderboard?mode=capitals", headers=headers["bob"])) == [(1, "carol", 4000, 1)]
