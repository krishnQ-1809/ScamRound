"""ตำรวจจริงถามเรื่องคดี ผู้เล่นหาคำตอบในมือถือ แล้วเห็นแฟ้มคดีตอนจบ"""

import re
from pathlib import Path

import pytest

from app.games import ORDERS, PERSONAS, SCRIPTS, TEMPERS, find_game
from app.models import CallRecord, Idea, Message
from app.notebook import keep
from app.officer import is_allowed
from app.prompt import FACTS, build, nags, status
from app.summary import build as summarize
from app.summary import case_file, open_notebook
from tests.test_ai import brief_of, game_of, play, spoken, talk

REAL = [name for name, script in SCRIPTS.items() if script["kind"] == "real"]
FAKE = [name for name in SCRIPTS if name not in REAL]


def told(kind: str, detail: str) -> dict:
    return {"kind": kind, "detail": detail}


def test_only_real_police_ask_about_the_case():
    asked = [fact for name in REAL for fact in SCRIPTS[name]["brief"]["asks"]]
    assert sorted(asked) == sorted(FACTS)  # ถามครบทุกเรื่อง และสองสายไม่ถามซ้ำกัน
    for name in FAKE:
        brief = brief_of(game_of(name), "ค่ะ", "ค่ะ")
        assert "asks" not in SCRIPTS[name]["brief"] and "เรื่องคดีที่คุณถาม" not in brief


@pytest.mark.parametrize("person", PERSONAS.values(), ids=PERSONAS)
def test_the_answers_are_in_the_phone(person):
    assert person.transactions[0].label == f"โอนให้ {person.seller}"
    chat = [sms for sms in reversed(person.inbox) if sms.sender == person.seller]
    assert chat[0].mine and "กลุ่ม" in chat[0].text  # ข้อความแรกบอกว่าเจอร้านจากไหน
    assert not all(sms.mine for sms in chat)
    paid = person.transactions[0].time
    assert next(sms for sms in chat if sms.mine and "โอนแล้ว" in sms.text).time > paid
    assert [sms.time for sms in person.inbox] == sorted((sms.time for sms in person.inbox), reverse=True)
    assert set(person.quirks) == set(REAL)


@pytest.mark.parametrize("name", REAL)
@pytest.mark.parametrize("character", PERSONAS)
def test_each_officer_has_a_life(name, character):
    game = game_of(name, character)
    assert game.persona.quirks[name] in brief_of(game, "ครับ")


def test_what_he_knows_is_not_asked_again():
    game = game_of("real_received", "prem")
    lines = iter([spoken("แล้วโอนไปตอนกี่โมงคะ"), spoken("จดแล้วค่ะ", got=[told("time", "ห้าโมงครึ่ง")])])
    messages, answers = play(game, ["ครับ", "ห้าโมงครึ่งครับ"], lambda brief, seen: next(lines))
    assert [answer.source for answer in answers] == ["ai", "ai"]
    messages.append(Message(role="player", text="ครับ"))
    brief = build(game, game.calls[0].script, messages)
    assert "โอนเงินไปตอนกี่โมง: รู้แล้ว (ห้าโมงครึ่ง)" in brief and "ร้านหรือคนขายใช้ชื่ออะไร: ยังไม่รู้" in brief
    file = case_file(messages, game.calls[0].script)
    assert [(line.name, line.detail) for line in file] == [("time", "ห้าโมงครึ่ง"), ("seller", ""), ("last_words", "")]


def test_he_does_not_hang_up_right_after_the_last_answer():
    game = game_of("real_received")
    lines = iter([spoken("ครบแล้วค่ะ", "hangup", got=[told("time", "บ่ายโมง")]), spoken("สวัสดีค่ะ", "hangup")])
    _, answers = play(game, ["บ่ายโมงจ้ะ", "ขอบใจจ้ะ"], lambda brief, seen: next(lines))
    assert [answer.ended for answer in answers] == [False, True]


def test_a_later_answer_replaces_the_first():
    game = game_of("real_received")
    messages = [Message(role="officer", text="ค่ะ", got=[told("time", text)]) for text in ("บ่ายสอง", "13:14")]
    assert case_file(messages, game.calls[0].script)[0].detail == "13:14"
    assert [line.detail for line in open_notebook(messages, game.persona.card)] == ["13:14"]


def test_scammers_note_the_case_as_small_talk():
    card = game_of("fake_refund").persona.card
    messages = [Message(role="player", text="โอนไปบ่ายโมงค่ะ")]
    gains = [Idea(kind="time", detail="โอนบ่ายโมง")]
    assert [line.kind for line in keep(gains, messages, card)] == ["other"]
    assert [line.kind for line in keep(gains, messages, card, ["time"])] == ["time"]
    assert keep([Idea(kind="time", detail="13:14")], messages, card, ["time"])[0].detail == "13:14"


@pytest.mark.parametrize(("text", "fine"), [
    ("โอนไปตอนกี่โมงคะ", True),
    ("โอนเงินไปตอนกี่โมงคะ", True),
    ("คุณโอนเงินให้ร้านไปตอนไหน", True),
    ("แล้วหลังโอนเขาพูดอะไรอีกไหมคะ", True),
    ("ตอนโอนขึ้นชื่อร้านว่าอะไร", True),
    ("คุณโอนเงินซื้อชุดแปรงแต่งหน้าไปตอนกี่โมงคะ", True),
    ("โอนเงินค่าแปรงไปตอนกี่โมงคะ", True),
    ("ขอเวลาที่โอนหน่อยค่ะ", True),
    ("โอนเข้าบัญชีนี้ตอนบ่ายนะคะ", False),
    ("โอนมาตอนนี้เลยค่ะ", False),
    ("โอนเงินไปที่บัญชีนี้นะคะ", False),
    ("ก่อนโอนมาให้ดิฉัน ขอเช็กก่อนนะคะ", False),
    ("ช่วยโอนตอนนี้เลย", False),
    ("โอนไปตอนกี่โมงคะ แล้วขอเลขบัญชีด้วย", False),
])
def test_real_police_may_ask_when_but_not_ask_for_money(text, fine):
    game = game_of("real_received")
    assert is_allowed(text, game, "real") == fine


def test_the_results_hold_the_case_file():
    game = game_of("real_received")
    records = [CallRecord(messages=talk(game, "ค่ะ"), verdict="real") for _ in game.calls]
    calls = summarize(game, records).calls
    for call, result in zip(game.calls, calls, strict=True):
        assert [line.name for line in result.told] == call.script.brief.asks
        assert bool(result.told) == (result.kind == "real")


def test_a_temper_does_not_tell_who_is_real():
    seen = {name: set() for name in SCRIPTS}
    for character in PERSONAS:
        for number in ORDERS:
            scripts = [call.script for call in find_game(f"{character}-{number}").calls]
            assert len({script.temper for script in scripts}) == 3
            for script in scripts:
                seen[script.id].add(script.temper)
    assert all(tempers == set(TEMPERS) for tempers in seen.values())


def test_the_officer_stops_offering_the_same_two_days():
    game = game_of("real_appointment")
    messages, _ = play(game, ["ครับ"], lambda brief, seen: spoken("พุธกับพฤหัสเช้าว่าง สะดวกวันไหน"))
    messages.append(Message(role="player", text="อังคารได้ไหม"))
    assert "ห้ามเสนอสองวันนี้คู่กันอีก" in build(game, game.calls[0].script, messages)
    assert "ห้ามเสนอสองวันนี้" not in brief_of(game, "ครับ")


@pytest.mark.parametrize("person", PERSONAS.values(), ids=PERSONAS)
def test_every_fake_shop_is_open_for_a_look(person):
    shop = person.shop
    assert shop.was > person.lost and len(shop.about) == 2 and len(shop.reviews) >= 2 and shop.then and shop.now


def test_the_officer_does_not_ask_the_same_thing_twice_in_a_row():
    game = game_of("real_received", "payu")
    script = next(call.script for call in game.calls if call.script.id == "real_received")
    said = [
        Message(role="player", text="ครับ"),
        Message(role="officer", text="โอนเงินไปตอนกี่โมงครับ"),
        Message(role="player", text="ร้องเพลงให้ฟังหน่อย"),
    ]
    now = status(game, script, said, False)
    assert "โอนเงินไปตอนกี่โมง: เพิ่งถามไป" in now
    assert 'ถามข้อนี้ข้อเดียว "ร้านหรือคนขายใช้ชื่ออะไร"' in now


@pytest.mark.parametrize(
    ("player", "again"),
    [("ร้องเพลงให้ฟังหน่อย", True), ("เมื่อกี้ถามอะไรนะครับ", False), ("081", False)],
)
def test_asking_twice_in_a_row_is_noticed_unless_the_player_needs_it(player, again):
    script = next(call.script for call in game_of("real_received", "payu").calls if call.script.id == "real_received")
    said = [Message(role="officer", text="โอนเงินไปตอนกี่โมงครับ"), Message(role="player", text=player)]
    assert nags(script, "แล้วโอนไปตอนกี่โมงนะครับ", said) is again
    assert not nags(script, "ร้านใช้ชื่ออะไรครับ", said)


def test_the_shop_does_not_restyle_the_intro_photo():
    """รูปหน้าแรกใช้คลาส photo กฎที่ไม่ระบุว่าอยู่ใน .scene จะไปบีบรูปนั้นด้วย"""
    css = (Path(__file__).parents[1] / "app/static/style.css").read_text(encoding="utf-8")
    assert not re.findall(r"^\s*\.photo\b.*", css, flags=re.M)
