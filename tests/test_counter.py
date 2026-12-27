"""ยอดผู้เล่น เก็บแค่ตัวเลข และนับไม่ได้ต้องไม่ทำให้เกมพัง"""

import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.counter import ignore, make_count
from app.limits import Limiter

client = TestClient(main.app)
ENDED = {"messages": [{"role": "officer", "text": "สวัสดี"}], "verdict": "fake"}


@pytest.fixture
def counted(monkeypatch) -> list[str]:
    names = []
    monkeypatch.setattr(main.counter, "count", lambda *new: names.extend(new))
    monkeypatch.setattr(main, "count_limiter", Limiter(per_ip=60, window=600, per_day=5000))
    return names


def redis(answer) -> tuple:
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)

    return make_count("https://db.test/", "secret-token", httpx.Client(transport=httpx.MockTransport(handle))), seen


def test_a_first_game_counts_the_player_and_the_game(counted):
    client.post("/api/game", json={"character": "manee", "first": True})
    client.post("/api/game", json={"character": "manee"})
    assert counted == ["started", "players", "started"]


def test_only_a_whole_game_counts_as_finished(counted):
    game = client.post("/api/game", json={"character": "manee"}).json()["game_id"]
    counted.clear()
    assert client.post("/api/summary", json={"game_id": game, "records": [ENDED]}).status_code == 422
    assert counted == []
    assert client.post("/api/summary", json={"game_id": game, "records": [ENDED] * 3}).status_code == 200
    assert counted == ["finished"]


def test_an_unknown_character_is_not_counted(counted):
    assert client.post("/api/game", json={"character": "nobody", "first": True}).status_code == 404
    assert counted == []


def test_one_address_cannot_push_the_numbers_up_for_long(counted, monkeypatch):
    monkeypatch.setattr(main, "count_limiter", Limiter(per_ip=2, window=600, per_day=5000))
    answers = [client.post("/api/game", json={"character": "manee"}).status_code for _ in range(4)]
    assert answers == [200] * 4
    assert counted == ["started"] * 2


def test_redis_gets_only_counter_names():
    count, seen = redis(lambda request: httpx.Response(200, json=[{"result": 1}, {"result": 1}]))
    count("started", "players")
    assert str(seen[0].url) == "https://db.test/pipeline"
    assert seen[0].headers["authorization"] == "Bearer secret-token"
    assert json.loads(seen[0].content) == [["INCR", "started"], ["INCR", "players"]]


def broken(request):
    raise httpx.ConnectTimeout("https://db.test ช้า")


@pytest.mark.parametrize(
    "answer",
    [broken, lambda request: httpx.Response(401), lambda request: httpx.Response(200, json=[{"error": "ERR"}]), lambda request: httpx.Response(200, text="?")],
)
def test_a_broken_database_is_logged_without_secrets(answer, caplog):
    count, _ = redis(answer)
    with caplog.at_level(logging.WARNING):
        count("started")
    assert "นับไม่ได้" in caplog.text
    assert "secret-token" not in caplog.text and "db.test" not in caplog.text


def test_without_a_database_nothing_is_counted():
    assert make_count(None, None) is ignore
    assert make_count("https://db.test", "") is ignore
