import re
from functools import cache
from pathlib import Path

import pytest

from app.games import CALLS, OFFICERS, ORDERS, PERSONAS, SCRIPTS, find_game
from app.models import Message
from app.officer import CALLED_BEFORE, dial, find_desk, reply

STATIC = Path(__file__).parent.parent / "app/static"
FACES = (STATIC / "faces.svg").read_text(encoding="utf-8")


@cache
def scripts_of(character: str) -> dict:
    """บทครบทั้ง 5 แบบของตัวละคร เลือกเกมมาเท่าที่จำเป็น"""
    found = {}
    for number in ORDERS:
        for call in find_game(f"{character}-{number}").calls:
            found.setdefault(call.script.id, call.script)
        if len(found) == len(SCRIPTS):
            return found


def game_starting_with(script_id: str):
    number = next(n for n, order in ORDERS.items() if order[0] == script_id)
    return find_game(f"manee-{number}")


GAME = game_starting_with("fake_refund")
SCRIPT = GAME.calls[0].script


def talk(count: int) -> list[Message]:
    messages = [Message(role="officer", text=SCRIPT.opener)]
    for n in range(count):
        messages.append(Message(role="player", text=f"ข้อความ {n + 1}"))
        if n < count - 1:
            said = reply(GAME, 0, messages)
            messages.append(Message(role="officer", text=said.text, act=said.act, wrote=said.wrote))
    return messages


def test_reply_follows_script_order():
    for n in range(1, 7):
        answer = reply(GAME, 0, talk(n))
        assert answer.source == "script"
        assert answer.text.startswith(SCRIPT.fallback[n - 1])


def test_key_lines_end_replies_one_and_three():
    for n in (1, 3):
        assert reply(GAME, 0, talk(n)).text.endswith(SCRIPT.key_lines[n])


def test_money_is_asked_for_once_after_the_third_reply():
    asked = [reply(GAME, 0, talk(n)).transfer for n in range(1, 7)]
    assert [bool(item) for item in asked] == [False, False, True, False, False, False]
    assert asked[2].amount == GAME.persona.fee


def test_station_knows_who_really_called():
    for script_id, script in SCRIPTS.items():
        game = game_starting_with(script_id)
        text = find_desk(game, 0, game.persona.station.phone).facts
        denied = "ไม่มีเจ้าหน้าที่ชื่อ" in text or "ไม่ได้โทรหาใคร" in text
        assert denied == (script["kind"] == "fake")


def test_number_sent_by_the_scammer_always_vouches_for_the_scammer():
    game = game_starting_with("fake_callback")
    number = re.search(r"0X-XXX-\d{4}", game.calls[0].script.sms[1][0].text)[0]
    for call_index in range(CALLS):  # เบอร์ยังค้างอยู่ใน SMS ตอนสายถัดไป
        assert "เจ้าหน้าที่ของที่นี่จริง" in find_desk(game, call_index, number).facts
    assert find_desk(game_starting_with("fake_refund"), 0, "0X-XXX-0000") is None


def test_only_sixth_reply_ends_call():
    assert [reply(GAME, 0, talk(n)).ended for n in range(1, 7)] == [False] * 5 + [True]


def test_otp_sms_uses_card_number():
    texts = [sms.text for n in range(1, 7) for sms in reply(GAME, 0, talk(n)).sms]
    assert any(GAME.persona.card.otp in text for text in texts)
    assert not any("{" in text for text in texts)


@pytest.mark.parametrize("script_id", SCRIPTS)
@pytest.mark.parametrize("character", PERSONAS)
def test_script_is_complete(character, script_id):
    person, script = PERSONAS[character], scripts_of(character)[script_id]
    assert len(script.fallback) == 6 and set(script.key_lines) == {1, 3}
    assert not re.search(r"\{\w*\}", script.model_dump_json(exclude={"sms"}) + str(script.sms.values()))
    assert person.call_name in script.opener and person.station.name in script.opener
    said = [f"{line} {script.key_lines.get(n, '')}" for n, line in enumerate(script.fallback, 1)]
    for clue in script.clues:
        assert clue.quote and clue.why and clue.quote in said[clue.reply - 1]
    if script.kind == "fake":
        assert any(clue.quote == person.pulls[script_id].line for clue in script.clues)
        assert script.transfer.after == 3 and script.transfer.amount in (person.fee, None)
        assert "โอนมาก่อน" in said[2] or "โอนเงิน" in said[2] or "วางเงิน" in said[2]
    else:  # ตัวจริงต้องไม่ขอข้อมูลหรือเงิน ไม่งั้นเฉลยจะผิด
        assert script.transfer is None
        for word in ("OTP", "รหัส", "เลขบัตร", "เลขบัญชี", "โอน"):
            assert word not in " ".join(said)


@pytest.mark.parametrize("number", ORDERS)
def test_every_game_mixes_real_and_fake_calls(number):
    game = find_game(f"manee-{number}")
    scripts = [call.script for call in game.calls]
    assert len(scripts) == CALLS and len({script.id for script in scripts}) == CALLS
    assert {script.kind for script in scripts} == {"real", "fake"}
    assert len({script.caller for script in scripts}) == CALLS
    assert game.persona.station.phone not in {script.caller for script in scripts}
    openers = " ".join(script.opener for script in scripts)
    assert sum(openers.count(name) for pool in OFFICERS.values() for name in pool) == CALLS
    assert find_game(game.id) == game  # รหัสเดิมได้เกมเดิม


def test_names_and_numbers_do_not_give_away_the_caller():
    seen = {name: {"officers": set(), "callers": set()} for name in SCRIPTS}
    for number in ORDERS:
        for call in find_game(f"manee-{number}").calls:
            seen[call.script.id]["callers"].add(call.script.caller)
            seen[call.script.id]["officers"].add(call.script.opener)
    assert all(len(s["callers"]) > 10 and len(s["officers"]) > 2 for s in seen.values())


def test_callback_number_is_not_the_station():
    game = game_starting_with("fake_callback")
    [sms] = game.calls[0].script.sms[1]
    assert sms.sender == game.persona.station.name
    assert "0X-XXX-" in sms.text and game.persona.station.phone not in sms.text


@pytest.mark.parametrize("game_id", ["", "manee", "manee-", "manee-999", "nope-0", "manee-๑", "-0"])
def test_bad_game_id_finds_nothing(game_id):
    assert find_game(game_id) is None


@pytest.mark.parametrize("person", PERSONAS.values(), ids=PERSONAS)
def test_card_id_has_wrong_check_digit(person):
    nid = person.card.national_id
    check = (11 - sum(int(d) * (13 - i) for i, d in enumerate(nid[:12])) % 11) % 10
    assert len(nid) == 13 and nid.isdigit() and check != int(nid[12])


@pytest.mark.parametrize("person", PERSONAS.values(), ids=PERSONAS)
def test_character_details_agree(person):
    amount = f"{person.lost:,}"
    assert len(person.card.bank_account) == 10 and len(person.card.otp) == 6
    assert person.transactions[0].amount == -person.lost
    assert amount in person.case.title and amount in "".join(person.story)
    assert any(f"{person.balance:,}.00" in sms.text for sms in person.inbox)
    assert person.fee <= person.balance  # มีเงินพอให้โดนหลอกซ้ำ
    otp_sms = scripts_of(person.id)["fake_refund"].sms[2][0].text
    assert "โอนเงินออกทั้งบัญชี" in otp_sms
    left = person.balance
    for item in person.transactions:
        left -= item.amount
        assert left >= 0, item.label
    assert f'id="{person.id}"' in FACES
    assert (STATIC / "places" / f"{person.id}.webp").is_file()
    assert not re.search(r"0\d[\d-]{7,}", person.model_dump_json(exclude={"card"}))
    district = person.station.name.removeprefix("สภ.")
    for text in (person.profile.address, person.station.address, person.case.steps[2].label):
        assert district in text


def test_there_are_ten_characters():
    cards = [person.card for person in PERSONAS.values()]
    assert len(cards) == 10
    for field in ("name", "national_id", "bank_account", "otp"):
        assert len({getattr(card, field) for card in cards}) == 10


@pytest.mark.parametrize("page", ["intro", "choose", "story", "summary", "stage"])
def test_every_page_has_its_layout(page):
    assert f"\n.{page} " in (STATIC / "style.css").read_text(encoding="utf-8")


def test_svg_files_carry_their_own_colors():
    """Safari ignores <style> in an SVG file used through <use>, so icons turned solid black."""
    for file in STATIC.glob("*.svg"):
        assert "<style" not in file.read_text(encoding="utf-8"), file.name
    for symbol in re.findall(r"<symbol [^>]+>", (STATIC / "icons.svg").read_text(encoding="utf-8")):
        assert 'fill="none" stroke="currentColor"' in symbol


def game_with(*wanted: str):
    number = next(n for n, order in ORDERS.items() if order[: len(wanted)] == wanted)
    return find_game(f"manee-{number}")


def said(*texts: str) -> list[Message]:
    return [Message(role="officer" if n % 2 == 0 else "player", text=text) for n, text in enumerate(texts)]


def test_the_case_is_received_before_the_appointment():
    both = [order for order in ORDERS.values() if {"real_received", "real_appointment"} <= set(order)]
    assert len(ORDERS) == 54 and len(both) == 18
    assert all(order.index("real_received") < order.index("real_appointment") for order in both)


@pytest.mark.parametrize("person", PERSONAS.values(), ids=PERSONAS)
def test_something_happens_between_the_calls(person):
    assert len(person.between) == CALLS - 1 and all(person.between)


@pytest.mark.parametrize("text, yes", [
    ("มีคนโทรมาแล้ว", True), ("เมื่อกี้ตำรวจโทรมาแล้วนะ", True), ("โทรมาอีกแล้วเหรอ", True), ("สถานีเพิ่งโทรมาเมื่อกี้", True),
    ("ตำรวจจริงเขาไม่โทรมาหรอก", False), ("โทรมาเรื่องอะไรคะ", False), ("เดี๋ยวโทรกลับนะ", False),
])
def test_player_says_someone_already_called(text, yes):
    assert bool(CALLED_BEFORE.search(text)) == yes


@pytest.mark.parametrize("first, second", [
    ("fake_refund", "real_received"), ("real_received", "real_appointment"), ("real_received", "fake_refund"),
    ("fake_refund", "fake_laundering"), ("fake_refund", "fake_callback"),
])
def test_script_answers_about_the_earlier_call_once(first, second):
    game = game_with(first, second)
    script = game.calls[1].script
    messages = said(script.opener, "มีคนโทรมาแล้ว")
    answer = reply(game, 1, messages).text
    assert answer.startswith(script.earlier) and script.fallback[0] in answer
    assert ("แอบอ้าง" in script.earlier) == (script.kind == "fake")
    assert script.earlier not in reply(game, 1, [*messages, *said(answer, "มีคนโทรมาแล้วจริง ๆ")]).text
    assert script.earlier not in reply(game, 0, messages).text  # สายแรกยังไม่มีใครโทรมาก่อน


def test_station_still_knows_the_real_officer_from_an_earlier_call():
    game = game_with("real_received", "fake_refund")
    desk = find_desk(game, 1, game.persona.station.phone)
    name = game.calls[0].script.officer[-4:]
    ask = lambda text: dial(game, desk, said("สวัสดีค่ะ", text)).text
    assert "อยู่ที่นี่จริง" in ask(f"มีคนชื่อ{name}ไหม")
    assert "ไม่มีเจ้าหน้าที่ชื่อ" in ask(f"มี{desk.officer}ไหม")
