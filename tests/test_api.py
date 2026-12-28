import logging
import os

import pytest
from fastapi.testclient import TestClient

from app import main
from app.games import PERSONAS, TODAY
from app.limits import Limiter
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    """เทสต์ห้ามเรียก AI จริง แม้เครื่องนี้มีคีย์"""
    monkeypatch.setattr(main, "generate", None)
    monkeypatch.setattr(main, "limiter", Limiter(per_ip=60, window=600, per_day=200))
    monkeypatch.setattr(main.counter, "count", main.counter.ignore)  # ห้ามบวกยอดจริง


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


def test_phone_shows_the_day():
    assert start()["phone"]["today"] == TODAY


@pytest.mark.parametrize("character", PERSONAS)
def test_dated_payments_are_older_than_yesterday(character):
    for item in start(character)["phone"]["transactions"]:
        assert "ธ.ค." not in item["time"] and not item["time"].startswith("30 พ.ย.")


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
        [player("ก")] * 41,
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
        player(f"บัตร {card['national_id']}"),
        player(wrong_otp),
    ]
    slips = finish(game, messages).json()["calls"][0]["slips"]
    assert slips == [
        {"text": messages[2]["text"], "leaked": ["national_id"], "wrong": []},
        {"text": wrong_otp, "leaked": [], "wrong": ["otp"]},
    ]


def test_a_wrong_number_is_not_mentioned_once_the_real_one_is_out():
    game = start()
    otp = game["phone"]["card"]["otp"]
    typo, fixed = player(otp[:-1] + str((int(otp[-1]) + 1) % 10)), player(f"พิมพ์ผิดค่ะ {otp}")
    for messages in ([typo, fixed], [fixed, typo]):
        slips = finish(game, messages).json()["calls"][0]["slips"]
        assert slips == [{"text": fixed["text"], "leaked": ["otp"], "wrong": []}]


def dial(game: dict, number: str, call_index: int = 0, **extra):
    body = {"game_id": game["game_id"], "call_index": call_index, "number": number, **extra}
    return client.post("/api/dial", json=body)


def test_station_greets_first_then_answers_about_each_call():
    game = start()
    station = game["phone"]["station"]["phone"]
    assert game["phone"]["station"]["name"] in dial(game, station).json()["text"]
    asks = [player(f"มี{call['officer']}ไหม") for call in game["calls"]]
    answers = {dial(game, station, index, messages=[ask]).json()["text"] for index, ask in enumerate(asks)}
    assert len(answers) == 3
    assert dial(game, station, messages=[player("ก")] * 11).status_code == 422
    assert "ก่อนหน้านี้" in dial(game, station, before=[player("มีชื่อนี้ไหม")]).json()["text"]
    assert dial(game, station, before=[player("ก" * 301)]).status_code == 422


def test_what_is_told_to_the_accomplice_counts_as_leaked():
    game = start()
    station, card = game["phone"]["station"]["phone"], game["phone"]["card"]
    callback = main.games.find_game(game["game_id"]).callback
    told = [player(f"รหัส {card['otp']}")]
    for number, leaked in ((station, []), (callback, [["otp"]])):
        records = [{"messages": HANG_UP, "verdict": "fake"}] * 3
        records[0] = {**records[0], "dials": [{"number": number, "messages": told}]}
        result = client.post("/api/summary", json={"game_id": game["game_id"], "records": records}).json()
        assert [slip["leaked"] for slip in result["calls"][0]["slips"]] == leaked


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


def test_an_edited_file_is_sent_again_even_when_size_and_date_are_the_same(tmp_path):
    sent, tag = [], ""
    for number, text in enumerate(("ScamDrill", "ScamRound")):
        (tmp_path / str(number)).mkdir()
        page = tmp_path / str(number) / "index.html"
        page.write_text(text, encoding="utf-8")
        os.utime(page, (1_540_000_000, 1_540_000_000))  # Vercel ตั้งวันที่เดียวกันให้ทุกไฟล์
        browser = TestClient(main.Pages(directory=page.parent, html=True))
        first = browser.get("/", headers={"if-none-match": tag})
        tag = first.headers["etag"]
        sent.append((first.status_code, first.text))
        assert browser.get("/", headers={"if-none-match": f"W/{tag}"}).status_code == 304
    assert sent == [(200, "ScamDrill"), (200, "ScamRound")]


HEARD = '{"heard": "ทักทาย", "got": [], "say": "ได้ยินแล้ว", "sms": "", "act": "none", "notes": []}'


def ask_ai(game: dict, **headers):
    body = {"game_id": game["game_id"], "call_index": 0, "messages": [player("ใครคะ")]}
    return client.post("/api/chat", json=body, headers=headers)


def test_every_answer_comes_from_ai(monkeypatch):
    asked = []
    monkeypatch.setattr(main, "generate", lambda brief, messages: asked.append(1) or HEARD)
    assert ask_ai(start()).json()["source"] == "ai" and len(asked) == 1
    chat(start(), [player("ก" * 301)])
    assert len(asked) == 1


def test_a_call_can_be_long():
    assert chat(start(), [player("ก")] * 40).status_code == 200


def test_without_a_key_the_script_answers():
    assert main.generate is None and ask_ai(start()).json()["source"] == "script"


def test_too_many_requests_fall_back_to_the_script(monkeypatch):
    monkeypatch.setattr(main, "generate", lambda brief, messages: HEARD)
    monkeypatch.setattr(main, "limiter", Limiter(per_ip=1, window=600, per_day=200))
    sources = [ask_ai(start(), **{"x-forwarded-for": ip}).json()["source"] for ip in ("a", "fake, a", "b")]
    assert sources == ["ai", "script", "ai"]
