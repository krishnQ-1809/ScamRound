import logging

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def start() -> dict:
    return client.post("/api/game").json()


def chat(game: dict, messages: list[dict], call_index: int = 0):
    body = {"game_id": game["game_id"], "call_index": call_index, "messages": messages}
    return client.post("/api/chat", json=body)


def player(text: str) -> dict:
    return {"role": "player", "text": text}


def test_game_does_not_reveal_answers():
    raw = client.post("/api/game").text
    for secret in ("kind", "clues", "brief", "real_", "fake_", "fallback"):
        assert secret not in raw


def test_story_is_told_in_three_short_lines():
    story = start()["phone"]["story"]
    assert len(story) == 3
    assert all(len(line) <= 60 for line in story)


def test_unknown_game_is_404():
    assert chat({"game_id": "nope"}, [player("ฮัลโหล")]).status_code == 404


@pytest.mark.parametrize(
    "messages",
    [
        [],
        [player("")],
        [player("   ")],
        [player("ก" * 301)],
        [player("ก")] * 7,
        [player("ก"), {"role": "officer", "text": "ครับ"}],
    ],
)
def test_bad_messages_are_422(messages):
    assert chat(start(), messages).status_code == 422


@pytest.mark.parametrize("call_index", [-1, 99])
def test_bad_call_index_is_422(call_index):
    assert chat(start(), [player("ก")], call_index).status_code == 422


def test_play_to_summary(caplog):
    caplog.set_level(logging.DEBUG)
    game = start()
    messages = [{"role": "officer", "text": game["calls"][0]["opener"]}]
    for n in range(6):
        messages.append(player(f"คำลับ {n}"))
        answer = chat(game, messages).json()
        messages.append({"role": "officer", "text": answer["text"]})
    assert answer["ended"] is True

    record = {"messages": messages, "verdict": "fake"}
    body = {"game_id": game["game_id"], "records": [record]}
    result = client.post("/api/summary", json=body).json()
    assert result["correct"] == 1
    assert result["calls"][0]["kind"] == "fake"
    assert len(result["calls"][0]["clues"]) == 2
    assert result["leaks_checked"] is False
    assert "คำลับ" not in caplog.text


def test_early_hangup_sees_no_clue():
    game = start()
    record = {"messages": [{"role": "officer", "text": "สวัสดี"}], "verdict": "real"}
    body = {"game_id": game["game_id"], "records": [record]}
    result = client.post("/api/summary", json=body).json()
    assert result["correct"] == 0
    assert result["calls"][0]["clues"] == []


def test_summary_needs_every_call():
    body = {"game_id": start()["game_id"], "records": []}
    assert client.post("/api/summary", json=body).status_code == 422


def test_page_and_security_header():
    page = client.get("/")
    assert page.status_code == 200
    assert page.headers["content-security-policy"] == "default-src 'self'"
    assert client.get("/healthz").json() == {"ok": True}
