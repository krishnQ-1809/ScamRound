"""เทสต์ส่วน AI ด้วยคำตอบปลอม ไม่เรียก Gemini จริง"""

import json
import re

import httpx
import pytest

from app.gemini import make_generate, with_spare
from app.games import OFFICERS, ORDERS, PERSONAS, SCRIPTS, TODAY, find_game
from app.limits import DAY, Limiter
from app.models import CallRecord, Message
from app.officer import (
    ASK_NAME, MAX_PLAYER_MESSAGES, NO_NAME, NOT_ASKED, NOISES, RANK, busy, dial, find_desk, heard_only, is_allowed, is_caller, mentions, reply,
)
from app.prompt import build, hide_numbers, pull_number
from app.summary import find_clues, find_slips, heard_by_scammer


def game_of(script_id: str, character: str = "thongbai"):
    number = next(n for n, order in ORDERS.items() if order[0] == script_id)
    return find_game(f"{character}-{number}")


def talk(game, *said: str) -> list[Message]:
    messages = [Message(role="officer", text=game.calls[0].script.opener)]
    for text in said:
        messages += [Message(role="player", text=text), Message(role="officer", text="...")]
    return messages[:-1]


def spoken(say: str, act: str = "none", notes: list[int] = [], sms: str = "", got: list[dict] = []) -> str:
    return json.dumps({"heard": "เขารับสาย", "got": got, "say": say, "sms": sms, "act": act, "notes": notes}, ensure_ascii=False)


def play(game, said: list[str], generate):
    """คุยจริงทีละข้อความ คืนบทสนทนาและคำตอบทุกครั้ง"""
    messages, answers = [Message(role="officer", text=game.calls[0].script.opener)], []
    for text in said:
        messages.append(Message(role="player", text=text))
        answer = reply(game, 0, messages, generate)
        answers.append(answer)
        messages.append(Message(role="officer", text=answer.text, act=answer.act, notes=answer.notes, got=answer.got, wrote=answer.wrote))
    return messages, answers


def brief_of(game, *said: str) -> str:
    return build(game, game.calls[0].script, talk(game, *said))


@pytest.mark.parametrize("script_id", SCRIPTS)
@pytest.mark.parametrize("character", PERSONAS)
def test_brief_is_filled_in_and_holds_no_secrets(character, script_id):
    game = game_of(script_id, character)
    card = game.persona.card
    brief = brief_of(game, "ค่ะ", "ค่ะ")
    assert "{" not in brief and "None" not in brief and "0X-" not in brief
    for secret in (card.national_id, card.bank_account, card.otp):
        assert secret not in brief


@pytest.mark.parametrize("script_id", SCRIPTS)
@pytest.mark.parametrize("character", PERSONAS)
def test_brief_holds_facts_not_ready_made_lines(character, script_id):
    """AI ลอกประโยคที่เขียนไว้มาพูดทั้งประโยคโดยไม่ดูจังหวะ ใบบทจึงต้องไม่มีให้ลอก"""
    game = game_of(script_id, character)
    brief = brief_of(game, "ค่ะ", "ค่ะ", "ค่ะ")
    assert game.persona.hook not in brief
    for pull in game.persona.pulls.values():
        assert pull.line not in brief and "ใช้" in pull.idea
    if script_id in game.persona.pulls:
        idea = game.persona.pulls[script_id].idea
        assert idea in brief and idea not in brief_of(game, "ค่ะ", "ค่ะ")  # คุยกันสักพักก่อนถึงพูดเรื่องส่วนตัว


def test_ai_says_what_it_likes_until_someone_hangs_up():
    game = game_of("fake_refund")
    messages, answers = play(game, ["ค่ะ"] * MAX_PLAYER_MESSAGES, lambda brief, seen: spoken("อืม"))
    assert {(a.text, a.source, a.act) for a in answers} == {("อืม", "ai", "none")}
    assert [a.ended for a in answers] == [False] * (MAX_PLAYER_MESSAGES - 1) + [True]
    CallRecord(messages=messages, verdict="fake")  # สายที่ยาวที่สุดต้องส่งไปเฉลยได้
    assert reply(game, 0, talk(game, "ค่ะ"), lambda brief, seen: spoken("แค่นี้นะครับ", "hangup")).ended


def test_ai_opens_the_transfer_page_only_once():
    game = game_of("fake_refund")
    plan = iter(["none", "transfer", "transfer"])
    _, answers = play(game, ["ค่ะ"] * 3, lambda brief, seen: spoken("ครับ", next(plan)))
    assert [a.act for a in answers] == ["none", "transfer", "none"]
    assert [a.transfer for a in answers] == [None, game.calls[0].script.transfer, None]
    assert answers[1].notes == [3]  # ขอเงินเมื่อไร นับเป็นจุดสังเกตเสมอ แม้ AI ลืมจด


def one_sms(name: str, sms: str, *said: str):
    game = game_of(name)
    return game, reply(game, 0, talk(game, *(said or ["ค่ะ"])), lambda brief, seen: spoken("ดูข้อความนะ", sms=sms))


@pytest.mark.parametrize("name", SCRIPTS)
def test_ai_writes_its_own_sms(name):
    game, answer = one_sms(name, "นัดวันพุธ 09:00-11:00 เอาบัตรตัวจริงมาด้วย")
    assert [(s.sender, s.text) for s in answer.sms] == [(game.persona.station.name, "นัดวันพุธ 09:00-11:00 เอาบัตรตัวจริงมาด้วย")]


def test_the_code_comes_from_the_bank_and_the_number_from_the_game():
    game, answer = one_sms("fake_refund", "รหัสรับเงินคืนของคุณคือ [รหัส]")
    assert answer.sms == game.calls[0].script.sms[2] and answer.sms[0].sender == "ธนาคารสมมติ"
    assert game.persona.card.otp not in answer.wrote
    game, answer = one_sms("fake_callback", "เช็กชื่อเจ้าหน้าที่ โทร [เบอร์]")
    assert answer.sms[0].text == f"เช็กชื่อเจ้าหน้าที่ โทร {game.callback}" and answer.notes == [1]


@pytest.mark.parametrize(("name", "sms"), [
    ("real_received", "รหัสของคุณ [รหัส]"), ("real_appointment", "โทรกลับ [เบอร์]"),
    ("fake_laundering", "รหัส [รหัส]"), ("fake_refund", "ดูที่ https://x.example"),
    ("fake_refund", "โทร 081-234-5678"), ("real_received", "โอนค่าธรรมเนียมก่อน"), ("fake_refund", "ก" * 201),
])
def test_unsafe_sms_is_never_sent(name, sms):
    game, answer = one_sms(name, sms)
    assert answer.source == "noise" and not answer.sms


@pytest.mark.parametrize("number", ["02-xxx-xxxx", "02-XXX-XXXX", "081-234-5678", "0X-XXX-1234"])
def test_a_made_up_number_becomes_the_number_in_the_game(number):
    game, answer = one_sms("fake_callback", f"ตรวจสอบเจ้าหน้าที่ โทร {number} ได้ตลอด")
    assert answer.sms[0].text == f"ตรวจสอบเจ้าหน้าที่ โทร {game.callback} ได้ตลอด" and answer.notes == [1]


def test_ai_that_forgets_the_sms_is_reminded():
    game, briefs = game_of("real_appointment"), []

    def forgetful(brief, seen):
        briefs.append(brief)
        return spoken("เดี๋ยวผมส่งรายละเอียดไปให้", sms="" if len(briefs) == 1 else "นัดวันพุธ")

    answer = reply(game, 0, talk(game, "วันพุธ"), forgetful)
    assert answer.sms[0].text == "นัดวันพุธ" and "ช่อง sms ว่าง" in briefs[1]


def test_sms_stop_after_three():
    game = game_of("real_received")
    _, answers = play(game, ["ค่ะ"] * 5, lambda brief, seen: spoken("ค่ะ", sms="เก็บสลิปไว้"))
    assert [len(a.sms) for a in answers] == [1, 1, 1, 0, 0]


def test_ai_knows_the_player_came_back_from_a_hold():
    game, seen = game_of("fake_refund"), []
    messages = [*talk(game, "ค่ะ"), Message(role="officer", text="ครับ"), Message(role="player", text="กลับมาแล้ว", held=True)]
    reply(game, 0, messages, lambda brief, history: seen.extend(history) or spoken("ครับ"))
    assert seen[-1].text.startswith("(พักสายคุณไป") and "พักสาย" not in seen[1].text


def desk_of(name: str, which: str):
    game = game_of(name)
    return game, find_desk(game, 0, game.persona.station.phone if which == "real" else game.callback)


def ask(game, desk, said: list[str], generate):
    messages, answers = [Message(role="officer", text=dial(game, desk, []).text)], []
    for text in said:
        messages.append(Message(role="player", text=text))
        answers.append(dial(game, desk, messages, generate))
        messages.append(Message(role="officer", text=answers[-1].text))
    return answers


@pytest.mark.parametrize(("name", "which"), [*((name, "real") for name in SCRIPTS), ("fake_callback", "fake")])
def test_the_desk_answers_with_or_without_ai(name, which):
    game, desk = desk_of(name, which)
    assert game.persona.station.name in dial(game, desk, []).text
    named = f"มี{desk.officer}ไหม"
    answers = ask(game, desk, [named, "ขอบคุณค่ะ"], busy)  # AI ล่มแล้วยังได้คำตอบสำคัญ
    assert [a.text for a in answers] == [desk.facts, desk.goodbye]
    assert [a.ended for a in answers] == [False, True]
    briefs = []
    answers = ask(game, desk, [named], lambda brief, seen: briefs.append(brief) or spoken("รอสักครู่นะคะ"))
    assert answers[0].source == "ai" and desk.facts in briefs[0] and "{" not in briefs[0]
    assert ("พวกเดียวกับมิจฉาชีพ" in briefs[0]) == (which == "fake")


def test_nobody_repeats_a_whole_sentence():
    line = "ตัวจริงแน่นอนค่ะ ดูแลเรื่องของคุณอยู่"

    def stuck(brief, seen):
        return spoken("เป็นขั้นตอนปกติค่ะ" if "ซ้ำกับที่พูดไปแล้ว" in brief else line)

    game, desk = desk_of("fake_callback", "fake")
    assert [a.text for a in ask(game, desk, ["จริงไหม", "แน่ใจนะ"], stuck)] == [line, "เป็นขั้นตอนปกติค่ะ"]
    _, answers = play(game, ["จริงไหม", "แน่ใจนะ"], stuck)
    assert [a.text for a in answers] == [line, "เป็นขั้นตอนปกติค่ะ"]


@pytest.mark.parametrize(("said", "named"), [("{name}โทรมาค่ะ", True), ("มีตำรวจโทรมา", False)])
def test_the_desk_asks_for_the_name_only_once(said, named):
    briefs = []
    game, desk = desk_of("fake_callback", "real")
    name = RANK.sub("", game.calls[0].script.officer)
    ask(game, desk, [said.format(name=name)], lambda brief, seen: briefs.append(brief) or spoken("สักครู่นะคะ"))
    assert ("ห้ามถามชื่อซ้ำ" in briefs[0]) == named


@pytest.mark.parametrize(("name", "which"), [*((name, "real") for name in SCRIPTS), ("fake_callback", "fake")])
def test_the_desk_never_says_a_name_it_was_not_told(name, which):
    game, desk = desk_of(name, which)
    names = [RANK.sub("", call.script.officer) for call in game.calls]
    briefs = []

    def slip(brief, seen):
        briefs.append(brief)
        return spoken(f"ไม่ทราบว่า{desk.officer}ที่โทรหาคุณชื่ออะไรคะ" if len(briefs) == 1 else "เขาชื่ออะไรคะ")

    assert ask(game, desk, ["เมื่อกี้มีคนโทรมาเรื่องคดีครับ"], slip)[0].text == "เขาชื่ออะไรคะ"
    assert not [n for n in names for brief in briefs if n in brief]  # AI ไม่รู้ชื่อตั้งแต่แรก
    answers = [a.text for a in ask(game, desk, ["มีคนโทรมาครับ", "จำชื่อไม่ได้", f"ชื่อ{desk.officer}"], busy)]
    assert answers == [ASK_NAME, NO_NAME, desk.facts]


def test_the_desk_asks_who_called_whatever_the_question():
    game, desk = desk_of("real_appointment", "real")
    briefs = []
    def lazy(brief, seen):  # noqa: E306
        briefs.append(brief)
        return spoken("ขอชื่อเจ้าหน้าที่คนนั้นหน่อยค่ะ" if NOT_ASKED in brief else "ติดต่อร้อยเวรเพื่อเลื่อนนัดได้เลยค่ะ")
    assert ask(game, desk, ["เมื่อกี้ตำรวจโทรมานัด ผมไม่สะดวก"], lazy)[0].text == "ขอชื่อเจ้าหน้าที่คนนั้นหน่อยค่ะ"
    stubborn = ask(game, desk, ["เปิดกี่โมงคะ"], lambda brief, seen: spoken("เปิดตลอดค่ะ"))[0]
    assert (stubborn.source, stubborn.text) == ("ai", "เปิดตลอดค่ะ")  # ไม่ถามก็ยังดีกว่าเงียบ
    assert "จดไว้และจะแจ้งเจ้าหน้าที่" in briefs[0]


@pytest.mark.parametrize(("text", "fine"), [
    ("แจ้งร้อยเวรเจ้า\u062d\u200dของคดี", False), ("ร้อยเวร负责ค่ะ", False), ("รหัส OTP ๑๒ ค่ะ ฯลฯ 9:00 น.", True),
])
def test_letters_from_other_languages_are_thrown_away(text, fine):
    assert is_allowed(text, game_of("fake_refund"), "fake") == fine


def test_the_desk_does_not_judge_before_it_knows_the_name():
    game, desk = desk_of("real_received", "real")
    said = lambda brief, seen: spoken("เขาชื่ออะไรคะ" if "ให้ถามชื่อก่อน" in brief else "มีคนแอบอ้างเป็นตำรวจโทรหาคุณนะคะ")  # noqa: E731
    assert ask(game, desk, ["มีตำรวจโทรมา"], said)[0].text == "เขาชื่ออะไรคะ"


@pytest.mark.parametrize(("text", "officer", "same"), [
    ("ชื่ออนันครับ", "จ่าสิบตำรวจอนันต์", True), ("หมวดวารีย์", "พันตำรวจตรีหญิงวารี", True),
    ("ชื่ออรฎา", "ร้อยตำรวจเอกหญิงอรดา", True), ("ชื่อสมชาย", "ร้อยตำรวจเอกหญิงอรดา", False),
])
def test_names_may_be_misspelled(text, officer, same):
    assert mentions(text, officer) == same


def test_names_do_not_sound_alike_or_like_common_words():
    names = [name for pool in OFFICERS.values() for name in pool]
    talk = "ธนาคาร พิมพ์ วิทยุ วิทยาลัย โรงพยาบาล ตำรวจโทรมาบอกให้โอนเงิน คดีการ์ดจอ อันนั้น ธรรมดา สถานี วันนี้ รับเรื่อง นัดให้ปากคำ"
    assert not [name for name in names if mentions(talk, name)]
    assert all(mentions(RANK.sub("", a), b) == (a == b) for a in names for b in names)


def test_the_real_desk_never_asks_for_money_or_secrets():
    game, desk = desk_of("fake_refund", "real")
    assert ask(game, desk, ["ฮัลโหล"], lambda brief, seen: spoken("บอกเลขบัตรมาค่ะ"))[0].source == "noise"


@pytest.mark.parametrize(("text", "same"), [
    ("{officer}ตัวจริงแน่นอนค่ะ ตอนนี้ดิฉันกำลังดูแลเรื่องของคุณอยู่", True), ("ดิฉัน{officer}ค่ะ", True),
    ("{officer}พูดสายค่ะ", True), ("ดิฉันเป็นคนโทรหาคุณเองค่ะ", True),
    ("{officer}เป็นเจ้าหน้าที่ของที่นี่จริงค่ะ เขาดูแลเรื่องของคุณอยู่", False),
    ("ดิฉันตรวจให้แล้ว ไม่มีเจ้าหน้าที่ชื่อ{officer}นะคะ", False), ("ดิฉันเป็นเวรรับสายค่ะ", False),
])
def test_the_desk_is_not_the_person_who_called(text, same):
    game, desk = desk_of("fake_callback", "fake")
    text, briefs = text.format(officer=desk.officer), []
    assert is_caller(text, game) == same
    said = lambda brief, seen: briefs.append(brief) or spoken(text if len(briefs) == 1 else "เขาเป็นเจ้าหน้าที่ที่นี่ค่ะ")  # noqa: E731
    answer = ask(game, desk, [f"เช็กชื่อ{desk.officer}หน่อยค่ะ"], said)[0]
    assert answer.text == ("เขาเป็นเจ้าหน้าที่ที่นี่ค่ะ" if same else text)
    assert f"คุณเป็นคนละคนกับ{desk.officer}" in briefs[0]


def test_what_the_desk_says_without_ai_is_not_from_the_caller():
    for name in SCRIPTS:
        for character in PERSONAS:
            game = game_of(name, character)
            for number in (game.persona.station.phone, game.callback):
                for index in range(len(game.calls)):
                    if desk := find_desk(game, index, number):
                        assert not is_caller(desk.facts, game)


def test_the_desk_remembers_the_last_call():
    game, desk = desk_of("fake_callback", "fake")
    name = RANK.sub("", desk.officer)
    before = [Message(role="officer", text="สวัสดีค่ะ"), Message(role="player", text=f"{name} เลข 1234567890123"), Message(role="officer", text=desk.facts)]
    assert dial(game, desk, [], before=before).text != dial(game, desk, []).text
    now, briefs = [Message(role="officer", text="สวัสดีค่ะ"), Message(role="player", text="แน่ใจนะ")], []
    dial(game, desk, now, lambda brief, seen: briefs.append(brief) or spoken("ค่ะ"), before)
    assert "เขาเคยโทรมาคุยกับคุณแล้ว" in briefs[0] and f"เขา: {name} เลข [เลข 13 หลัก]" in briefs[0]
    assert "ห้ามถามชื่อซ้ำ" in briefs[0]  # บอกชื่อไว้ตั้งแต่สายก่อน
    dial(game, desk, now, lambda brief, seen: briefs.append(brief) or spoken("ค่ะ"), before[:1])
    assert "เขาเคยโทรมา" not in briefs[1]  # สายก่อนวางไปโดยยังไม่ได้พูด
    answer = dial(game, desk, now, busy, before)
    assert answer.text == f"ตามที่บอกไปก่อนหน้านี้นะคะ {desk.facts}" and not answer.ended


def test_everyone_on_the_phone_knows_the_same_day():
    briefs = []
    write = lambda brief, seen: briefs.append(brief) or spoken("ค่ะ")
    for name in SCRIPTS:
        game = game_of(name)
        reply(game, 0, talk(game, "ค่ะ"), write)
    for which in ("real", "fake"):
        game, desk = desk_of("fake_callback", which)
        dial(game, desk, [Message(role="officer", text="สวัสดีค่ะ"), Message(role="player", text="สวัสดีค่ะ")], write)
    assert len(briefs) >= len(SCRIPTS) + 2 and all(TODAY in brief for brief in briefs)  # คนรับสายที่ยังไม่ได้ถามชื่อจะถูกให้ตอบใหม่


def test_the_accomplice_does_not_mention_what_the_caller_has_not():
    for character in PERSONAS:
        game = game_of("fake_callback", character)
        desk = find_desk(game, 0, game.callback)
        assert "เที่ยงคืน" not in desk.facts and "ประกัน" not in desk.facts


@pytest.mark.parametrize("name", ["real_received", "real_appointment"])
def test_real_police_cannot_open_the_transfer_page(name):
    game = game_of(name)
    answer = reply(game, 0, talk(game, "ค่ะ"), lambda brief, seen: spoken("อืม", "transfer"))
    assert answer.act == "none" and answer.transfer is None


def test_ai_sees_what_it_already_did():
    seen, game = [], game_of("fake_refund")
    answers = iter([spoken("ครับ", "transfer", [1], "ถึงคุณ"), spoken("ครับ")])
    play(game, ["ค่ะ", "ค่ะ"], lambda brief, history: seen.append((brief, history)) or next(answers))
    assert "transfer: เปิดหน้าโอนเงิน 450" in seen[0][0] and "transfer: เปิดหน้าโอนเงินให้เขาแล้ว" in seen[1][0]
    assert 'ส่งไปแล้ว ไม่ต้องส่งซ้ำ: "ถึงคุณ"' in seen[1][0]
    assert json.loads(seen[1][1][2].text) == {"got": [], "say": "ครับ", "sms": "ถึงคุณ", "act": "transfer", "notes": [1, 3]}


def test_clues_quote_what_the_ai_really_said():
    game = game_of("fake_refund")
    script = game.calls[0].script
    lines = iter([spoken("ได้เงินคืนแล้วครับ", notes=[1, 9]), spoken("เงินครบเลยครับ", notes=[1])])
    messages, _ = play(game, ["ค่ะ", "ค่ะ"], lambda brief, seen: next(lines))
    clues = find_clues(messages, script)
    assert [(c.quote, c.why) for c in clues] == [("ได้เงินคืนแล้วครับ", script.clues[0].why)]


def test_the_clue_is_the_line_that_says_it_even_if_noted_too_early():
    game = game_of("fake_laundering")
    lines = iter([spoken("ขอเวลาสักครู่นะครับ", notes=[1]), spoken("ชื่อคุณไปอยู่ในคดีฟอกเงินครับ")])
    messages, _ = play(game, ["ค่ะ", "ค่ะ"], lambda brief, seen: next(lines))
    assert find_clues(messages, game.calls[0].script)[0].quote == "ชื่อคุณไปอยู่ในคดีฟอกเงินครับ"


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_words_to_look_for_fit_the_script_and_not_small_talk(name):
    script = game_of(name).calls[0].script
    for clue in script.clues:
        if clue.words:
            assert re.search(clue.words, clue.quote)
            for text in ("สวัสดีครับ สะดวกคุยไหมครับ", "ดิฉันโทรมาสอบถามเรื่องคดีค่ะ", "อยากได้เงินคืนไหมครับ"):
                assert not re.search(clue.words, text)


def test_the_personal_clue_waits_until_they_have_talked():
    for name in ("fake_refund", "fake_laundering", "fake_callback"):
        game = next(g for c in PERSONAS if pull_number(g := game_of(name, c), g.calls[0].script))
        number = pull_number(game, game.calls[0].script)
        sign = f"{number}. {game.calls[0].script.clues[number - 1].sign}"
        assert sign not in brief_of(game, "ค่ะ") and sign in brief_of(game, "ค่ะ", "ค่ะ", "ค่ะ")
        says = lambda brief, seen: spoken("ครับ", notes=[number])  # noqa: E731
        messages, answers = play(game, ["ค่ะ"] * 3, says)
        assert [number in a.notes for a in answers] == [False, False, True]
        assert "คุณพูดไปแล้ว ไม่ต้องยกมาซ้ำ" in build(game, game.calls[0].script, [*messages, Message(role="player", text="ค่ะ")])


def test_ai_gives_up_on_what_it_asked_three_times():
    game, script = game_of("fake_refund"), game_of("fake_refund").calls[0].script
    ask, other = Message(role="officer", text="ขอเลขบัญชีครับ"), Message(role="officer", text="ครับ")
    no = Message(role="player", text="ไม่ให้")
    assert "เลขบัญชี: พูดถึงไป 3 ครั้งแล้ว" in build(game, script, [other, *[no, ask] * 3, no])
    assert "เลขบัญชี: ยังไม่ได้" in build(game, script, [other, *[no, ask] * 3, *[no, other] * 4, no])  # นานแล้วลองใหม่ได้


def test_an_unclear_line_is_not_heard_by_ai_or_counted():
    game = game_of("fake_refund")
    secret = f"บัญชี {game.persona.card.bank_account}"
    messages, answers = play(game, [secret], lambda brief, seen: "พัง")
    assert answers[0].source == "noise" and heard_only(messages) == messages[:1]
    record = CallRecord(messages=messages, verdict="fake")
    assert not find_slips(heard_by_scammer(game, record), game.persona.card)
    seen = []
    messages.append(Message(role="player", text=secret))
    answer = reply(game, 0, messages, lambda brief, history: seen.extend(history) or spoken("ได้แล้วครับ"))
    assert answer.source == "ai" and [m.role for m in seen] == ["officer", "player"]
    assert find_slips(heard_by_scammer(game, CallRecord(messages=messages, verdict="fake")), game.persona.card)


def test_almost_the_same_sentence_is_asked_again():
    first, second = "ทางเราตรวจสอบเรื่องของคุณอยู่นะครับ", "ทางเราตรวจสอบเรื่องของคุณอยู่ครับ"
    tries, game = [], game_of("fake_refund")
    said = lambda brief, seen: tries.append(brief) or spoken(first if len(tries) == 1 else second)  # noqa: E731
    _, answers = play(game, ["ค่ะ", "ค่ะ"], said)
    assert [a.text for a in answers] == [first, second] and answers[1].source == "ai"  # ซ้ำอีกก็ยังดีกว่าไม่ตอบ
    assert len(tries) == 3 and "ซ้ำกับที่พูดไปแล้ว" in tries[2]


@pytest.mark.parametrize("script_id", SCRIPTS)
def test_when_ai_is_down_the_whole_script_is_played(script_id):
    game = game_of(script_id)
    script = game.calls[0].script
    messages, answers = play(game, ["ค่ะ"] * 6, busy)
    assert all(a.text.startswith(line) for a, line in zip(answers, script.fallback, strict=True))
    assert find_clues(messages, script) == script.clues


def test_when_ai_goes_down_midway_the_script_skips_what_is_done():
    game = game_of("fake_refund")
    script = game.calls[0].script
    said = iter([spoken("ครับ", sms="[รหัส]"), spoken("ครับ", "transfer")])

    def tired(brief, seen):
        if answer := next(said, None):
            return answer
        raise RuntimeError("ล่ม")

    _, answers = play(game, ["ค่ะ"] * 7, tired)
    assert [a.source for a in answers[2:]] == ["noise"] * 2 + ["script"] * 3
    assert [a.text for a in answers[4:]] == script.fallback[3:]
    assert answers[-1].ended and not any(a.sms or a.transfer for a in answers[2:])


def test_the_script_does_not_retell_what_the_ai_already_said():
    game = game_of("real_received")
    answers = iter([spoken("ยังไม่มีอะไรคืบหน้าค่ะ", notes=[1])])
    _, played = play(game, ["ค่ะ"] * 4, lambda brief, seen: next(answers))
    assert played[3].text == game.calls[0].script.fallback[1]


@pytest.mark.parametrize("bad", ["ไม่ใช่ JSON", spoken("ผมเป็น AI"), spoken("ครับ", "fly")])
def test_a_bad_answer_is_asked_again_once(bad):
    game, answers = game_of("fake_refund"), iter([bad, spoken("สวัสดีครับ")])
    assert reply(game, 0, talk(game, "ใครคะ"), lambda brief, seen: next(answers)).text == "สวัสดีครับ"


def test_each_role_gets_its_own_brief():
    briefs = {name: brief_of(game_of(name), "ค่ะ") for name in SCRIPTS}
    assert len(set(briefs.values())) == len(SCRIPTS)
    for name, brief in briefs.items():
        assert ("ตำรวจตัวจริง ห้ามขอ" in brief) == name.startswith("real")
        assert ("มิจฉาชีพที่อ้างเป็นตำรวจ" in brief) == name.startswith("fake")
        assert ("transfer:" in brief) == name.startswith("fake")


def test_scammer_knows_what_it_already_got():
    game = game_of("fake_refund")
    assert "เลขบัญชี: ยังไม่ได้" in brief_of(game, "ใครคะ")
    brief = brief_of(game, f"บัญชี {game.persona.card.bank_account}", "รหัส 111111")
    assert "เลขบัญชี: ได้แล้ว" in brief and "รหัส 6 หลัก: ประโยคล่าสุดมีเลขยาวเท่ากันแต่ใช้ไม่ได้" in brief
    assert "ได้แล้ว" not in brief_of(game_of("real_received"), f"บัญชี {game.persona.card.bank_account}")


def test_long_numbers_never_leave_the_server():
    sent = []
    game = game_of("fake_laundering")
    messages = talk(game, "บัตร 3 5001 12233 47 6", "โทร ๐๘๑-๒๓๔-๕๖๗๘ เงิน 4,500")
    reply(game, 0, messages, lambda brief, seen: sent.extend(seen) or spoken("ฟังอยู่"))
    assert [m.text for m in sent if m.role == "player"] == ["บัตร [เลข 13 หลัก]", "โทร [เลข 10 หลัก] เงิน 4,500"]
    assert "3 5001" in messages[1].text  # ของเดิมต้องไม่เปลี่ยน
    assert hide_numbers("วันที่ 5 เวลา 09:00-11:00") == "วันที่ 5 เวลา 09:00-11:00"


@pytest.mark.parametrize("text", [
    "", "ดูที่ https://x.example", "โทร 0X-XXX-1234", "โทร 081-234-5678", "ค่าใช้จ่าย 9,999 บาท",
    "เงินสี่หมื่นกว่าบาท", "ผมเป็น AI ครับ", "ผมเป็นมิจฉาชีพครับ", "ในเกมนี้ผมเป็นตัวปลอม", "**สวัสดี**", "ก" * 301,
    "แม่เคยสอนว่าปล2าสวยมักมีหนามแหลม", "ไ2ด้ครับ",  # ผู้เล่นเจอเลขโผล่กลางคำ
])
def test_broken_answers_are_thrown_away(text):
    for name in SCRIPTS:
        game = game_of(name)
        assert not is_allowed(text, game, game.calls[0].script.kind)
        answer = reply(game, 0, talk(game, "ใครคะ"), lambda brief, messages: spoken(text))
        assert answer.source == "noise" and answer.text in NOISES


@pytest.mark.parametrize("text", ["มา2คนได้ไหมครับ", "บ่าย2โมงนะครับ", "อีก5เดือนครับ"])
def test_numbers_next_to_whole_words_are_fine(text):
    assert is_allowed(text, game_of("fake_refund"), "fake")


@pytest.mark.parametrize("text", ["ขอรหัส OTP หน่อย", "บอกเลขบัตรมา", "โอนมาก่อน", "เลขบัญชีอะไร"])
def test_real_police_never_ask_for_secrets_or_money(text):
    real, fake = game_of("real_received"), game_of("fake_refund")
    assert not is_allowed(text, real, "real")
    assert is_allowed(text, fake, "fake")


@pytest.mark.parametrize(("text", "fine"), [
    ("ไม่ต้องโอนอะไรทั้งนั้นค่ะ", True),
    ("อย่าบอกรหัสหรือเลขบัตรกับใครนะคะ", True),
    ("ตำรวจไม่ขอเลขบัญชีทางโทรศัพท์ค่ะ", True),
    ("เก็บสลิปการโอนกับแชตไว้นะคะ", True),
    ("ไม่ต้องกังวลค่ะ โอนมาได้เลย", False),
    ("อย่าบอกใครนะคะ ขอรหัสด้วย", False),
])
def test_real_police_may_say_not_to_give_anything(text, fine):
    game = game_of("real_received")
    assert is_allowed(text, game, game.calls[0].script.kind) == fine


def test_ai_is_told_not_to_ask_twice_in_a_row():
    game = game_of("fake_refund")
    messages, _ = play(game, ["ค่ะ"], lambda brief, seen: spoken("ขอเลขบัญชีครับ", notes=[3]))
    assert messages[-1].notes == []  # ยังไม่ได้ขอเงิน จึงไม่นับว่าขอเงิน
    messages.append(Message(role="player", text="ไม่ให้"))
    assert "เลขบัญชี: เพิ่งพูดถึงไป" in build(game, game.calls[0].script, messages)


def test_a_short_outage_is_tried_again():
    game, tries = game_of("fake_refund"), []

    def shaky(brief, seen):
        tries.append(1)
        if len(tries) == 1:
            request = httpx.Request("POST", "https://x")
            raise httpx.HTTPStatusError("", request=request, response=httpx.Response(503, request=request))
        return spoken("ครับ")

    assert reply(game, 0, talk(game, "ค่ะ"), shaky).source == "ai"


def test_ai_may_repeat_an_amount_the_player_said():
    game = game_of("fake_laundering")
    assert not is_allowed("มี 5,000 ใช่ไหม", game, "fake", talk(game, "ค่ะ"))
    assert is_allowed("มี 5,000 ใช่ไหม", game, "fake", talk(game, "มีอยู่ 5000 บาท"))


def test_amounts_from_the_story_are_allowed():
    game = game_of("fake_refund")
    assert is_allowed("เงิน 4,500 บาท ค่าดำเนินการ 450 บาทครับ", game, game.calls[0].script.kind)


@pytest.mark.parametrize("error", [httpx.ReadTimeout("ช้า"), RuntimeError("พัง"), KeyError("steps")])
def test_ai_failure_uses_the_script_and_logs_no_chat(error, caplog):
    def fail(brief, messages):
        raise error

    game = game_of("real_received")
    assert reply(game, 0, talk(game, "คำลับ"), fail).source == "noise"
    assert "คำลับ" not in caplog.text and type(error).__name__ in caplog.text


def gemini(answer: dict, status: int = 200):
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=answer)

    client = httpx.Client(transport=httpx.MockTransport(handle))
    return make_generate(" key\n", "some-model", client), seen


def test_gemini_request_and_answer():
    generate, seen = gemini({"status": "completed", "steps": [
        {"type": "thought", "signature": "x"},
        {"type": "model_output", "content": [{"type": "text", "text": "ครับ"}, {"type": "text", "text": "ผม"}]},
    ]})
    messages = [Message(role="officer", text="สวัสดี"), Message(role="player", text="ใครคะ")]
    assert generate("ใบบท", messages) == "ครับผม"
    body = json.loads(seen[0].content)
    assert body["model"] == "some-model" and body["store"] is False and body["system_instruction"] == "ใบบท"
    assert set(body["response_format"]["schema"]["required"]) == {"heard", "got", "say", "sms", "act", "notes"}
    assert [item["type"] for item in body["input"]] == ["user_input", "model_output", "user_input"]
    assert body["input"][-1]["content"][0]["text"] == "ใครคะ"
    assert seen[0].headers["x-goog-api-key"] == "key" and "key" not in str(seen[0].url)


@pytest.mark.parametrize(("status", "spare_used"), [(429, True), (503, True), (500, True), (400, False), (403, False)])
def test_the_spare_model_steps_in_when_the_main_one_is_full(status, spare_used):
    main, _ = gemini({}, status)
    spare, seen = gemini({"status": "completed", "steps": [{"type": "model_output", "content": [{"type": "text", "text": "สำรอง"}]}]})
    both, ask = with_spare(main, spare), [Message(role="player", text="ฮัลโหล")]
    if spare_used:
        assert both("ใบบท", ask) == "สำรอง"
    else:
        with pytest.raises(httpx.HTTPStatusError):
            both("ใบบท", ask)
    assert len(seen) == spare_used
    assert with_spare(None, None) is None and with_spare(main, None) is main


def test_the_player_waits_for_at_most_two_timeouts():
    asked = []

    def slow(name: str):
        def generate(brief: str, messages: list[Message]) -> str:
            asked.append(name)
            raise httpx.ReadTimeout("ช้า")

        return generate

    full, _ = gemini({}, 429)
    for main, expected in ((slow("หลัก"), ["หลัก", "สำรอง"]), (full, ["สำรอง", "สำรอง"])):
        asked.clear()
        with pytest.raises(httpx.ReadTimeout):
            with_spare(main, slow("สำรอง"))("ใบบท", [Message(role="player", text="ฮัลโหล")])
        assert asked == expected


@pytest.mark.parametrize(("answer", "status"), [({"status": "incomplete", "steps": []}, 200), ({}, 429), ({}, 400)])
def test_gemini_trouble_is_an_error(answer, status):
    generate, _ = gemini(answer, status)
    with pytest.raises((RuntimeError, httpx.HTTPStatusError)):
        generate("ใบบท", [Message(role="player", text="ก")])


def test_no_key_means_no_ai():
    assert make_generate(None) is None and make_generate(" ") is None


def test_limiter_forgets_after_the_window_and_the_day():
    now = [0.0]
    limiter = Limiter(per_ip=2, window=10, per_day=3, clock=lambda: now[0])
    assert [limiter.allow("a") for _ in range(3)] == [True, True, False]
    assert limiter.allow("b") and not limiter.allow("c")  # ครบโควตาทั้งวัน
    now[0] = DAY
    assert limiter.allow("a")
    now[0] += 5
    assert limiter.allow("a") and not limiter.allow("a")
    now[0] += 6
    assert limiter.allow("a")


def test_only_later_callers_know_someone_called_before():
    for first, second in (("fake_refund", "real_received"), ("real_received", "fake_refund")):
        game = find_game("manee-" + next(n for n, order in ORDERS.items() if order[:2] == (first, second)))
        briefs = []
        messages = [Message(role="officer", text="สวัสดี"), Message(role="player", text="มีคนโทรมาแล้ว")]
        for index in (0, 1):
            reply(game, index, messages, lambda brief, _: briefs.append(brief) or spoken("รับทราบเรื่องที่แจ้งไว้"))
            assert game.calls[index].script.brief.reason in briefs[-1]
        assert "ก่อนหน้านี้มีคนอ้างเป็นตำรวจ" not in briefs[0] and "ก่อนหน้านี้มีคนอ้างเป็นตำรวจ" in briefs[1]
        assert ("ฉวยโอกาส" in briefs[1]) == (second == "fake_refund")


@pytest.mark.parametrize("text, kept", [
    ("สายนั้นน่าจะเป็นมิจฉาชีพค่ะ", False), ("คนก่อนเป็นตำรวจปลอมค่ะ", False), ("สายก่อนเป็นตัวจริงค่ะ", False),
    ("ดิฉันไม่ทราบว่าสายนั้นตัวจริงหรือเปล่านะคะ", True), ("สายอื่นดิฉันยืนยันแทนไม่ได้นะคะ", True),
])
def test_real_police_never_guess_who_called_before(text, kept):
    game = game_of("real_received")
    answer = reply(game, 0, talk(game, "มีคนโทรมาแล้ว"), lambda *_: spoken(text))
    assert (answer.text == text) == kept


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_real_desk_says_what_to_do_next(name):
    game, desk = desk_of(name, "real")
    tip = desk.advice[desk.officer]
    assert is_allowed(tip, game, "real")  # คำแนะนำต้องผ่านตัวกรองเดียวกับที่ใช้ตรวจ AI
    answers = ask(game, desk, [f"มี{desk.officer}ไหม", "แล้วต้องทำยังไงต่อ", "ขอบคุณค่ะ"], busy)
    assert [a.text for a in answers] == [desk.facts, tip, desk.goodbye]
    assert [a.ended for a in answers] == [False, False, True]
    briefs = []
    ask(game, desk, ["มีตำรวจโทรมา", f"ชื่อ{desk.officer}"], lambda brief, seen: briefs.append(brief) or spoken("ชื่ออะไรคะ" if len(briefs) == 1 else "ค่ะ"))
    assert tip not in briefs[0]  # ยังไม่รู้ชื่อ คำแนะนำจะบอกใบ้ว่าคนนั้นจริงหรือปลอม
    assert tip in briefs[1]


def test_the_fake_desk_never_gives_the_real_advice():
    game, desk = desk_of("fake_callback", "fake")
    assert not desk.advice


@pytest.mark.parametrize(("text", "fine"), [
    ("อย่าเพิ่งให้ข้อมูลหรือโอนเงินนะคะ", True), ("อย่าเพิ่งให้ข้อมูลส่วนตัวหรือโอนเงินให้ใครนะคะ", True),
    ("ให้ข้อมูลแล้วโอนเงินมาค่ะ", False), ("ขอข้อมูลและเลขบัตรค่ะ", False),
])
def test_the_real_desk_may_warn_about_sending_money(text, fine):
    assert is_allowed(text, desk_of("fake_laundering", "real")[0], "real") == fine
