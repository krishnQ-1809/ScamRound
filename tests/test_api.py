import logging

import pytest
from fastapi.testclient import TestClient

from app.games import PERSONAS
from app.main import app

client = TestClient(app)


def start(character: str = "manee") -> dict:
    return client.post("/api/game", json={"character": character}).json()


def chat(game: dict, messages: list[dict], call_index: int = 0):
    body = {"game_id": game["game_id"], "call_index": call_index, "messages": messages}
    return client.post("/api/chat", json=body)


def player(text: str) -> dict:
    return {"role": "player", "text": text}


HANG_UP = [{"role": "officer", "text": "สวัสดี"}]


def finish(game: dict, first: list[dict]):
    """จบเกมโดยคุยแค่สายแรก สายที่เหลือวางเลย และทายว่าปลอมทุกสาย"""
    records = [{"messages": messages, "verdict": "fake"} for messages in (first, HANG_UP, HANG_UP)]
    return client.post("/api/summary", json={"game_id": game["game_id"], "records": records})


def test_game_does_not_reveal_answers():
    for character in PERSONAS:
        raw = client.post("/api/game", json={"character": character}).text
        for secret in ("kind", "clues", "brief", "real_", "fake_", "fallback", "hook", "fee", "pulls", "voice", "dial", "transfer", "callback"):
            assert f'"{secret}' not in raw


def test_three_different_characters_are_offered():
    seen = set()
    for _ in range(60):
        offered = [person["id"] for person in client.get("/api/characters?skip=manee").json()]
        assert len(set(offered)) == 3
        seen.update(offered)
    assert seen == set(PERSONAS) - {"manee"}


def test_offer_does_not_include_bank_or_otp():
    raw = client.get("/api/characters").text
    assert "otp" not in raw and "bank_account" not in raw


def test_unknown_character_is_404():
    assert client.post("/api/game", json={"character": "nope"}).status_code == 404


@pytest.mark.parametrize("character", PERSONAS)
def test_story_is_told_in_a_few_short_lines(character):
    story = start(character)["phone"]["story"]
    assert len(story) in (3, 4)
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

    result = finish(game, messages).json()
    kinds = [call["kind"] for call in result["calls"]]
    assert set(kinds) == {"real", "fake"}
    assert result["correct"] == kinds.count("fake")
    assert len(result["calls"][0]["clues"]) >= 2
    assert result["calls"][0]["slips"] == []
    assert "คำลับ" not in caplog.text


def test_early_hangup_sees_no_clue():
    game = start()
    result = finish(game, HANG_UP).json()
    assert result["calls"][0]["clues"] == []


def test_summary_reports_leaks_from_player_only():
    game = start()
    card = game["phone"]["card"]
    otp, wrong_otp = card["otp"], card["otp"][:-1] + str((int(card["otp"][-1]) + 1) % 10)
    messages = [
        {"role": "officer", "text": f"รหัส {otp}"},
        player("ไม่บอก"),
        player(f"รหัส {otp} บัตร {card['national_id']}"),
        player(wrong_otp),
    ]
    slips = finish(game, messages).json()["calls"][0]["slips"]
    assert slips == [
        {"text": messages[2]["text"], "leaked": ["national_id", "otp"], "wrong": []},
        {"text": wrong_otp, "leaked": [], "wrong": ["otp"]},
    ]


def dial(game: dict, number: str, call_index: int = 0):
    body = {"game_id": game["game_id"], "call_index": call_index, "number": number}
    return client.post("/api/dial", json=body)


def test_station_answers_about_each_call():
    game = start()
    station = game["phone"]["station"]["phone"]
    answers = {dial(game, station, index).json()["text"] for index in range(3)}
    assert len(answers) == 3


def test_bad_dials_are_refused():
    game = start()
    station = game["phone"]["station"]["phone"]
    assert dial(game, "0X-XXX-0000").status_code == 404
    assert dial(game, station, 3).status_code == 422
    assert dial({"game_id": "nope"}, station).status_code == 404


def test_summary_needs_every_call():
    body = {"game_id": start()["game_id"], "records": []}
    assert client.post("/api/summary", json=body).status_code == 422


def test_page_and_security_header():
    page = client.get("/")
    assert page.status_code == 200
    assert page.headers["content-security-policy"] == "default-src 'self'"
    assert client.get("/icons.svg").headers["cache-control"] == "no-cache"
    assert client.get("/healthz").json() == {"ok": True}
