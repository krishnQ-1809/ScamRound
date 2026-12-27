"""สมุดจดของคนโทร AI จดเอง โค้ดยืนยันเฉพาะเลข"""

import pytest

from app.models import CallRecord, Idea, Message
from app.notebook import keep, pieces, usable
from app.officer import reply
from app.prompt import build, hide_numbers
from app.summary import build as summarize
from app.summary import find_slips, open_notebook
from tests.test_ai import game_of, play, spoken

GAME = game_of("fake_refund")
CARD = GAME.persona.card
FIRST, REST = CARD.bank_account[:6], CARD.bank_account[6:]


def gain(kind: str, detail: str = "จดไว้") -> dict:
    return {"kind": kind, "detail": detail}


def said(*texts: str, got: list[dict] = []) -> list[Message]:
    """ผู้เล่นพูดทีละข้อความ แล้วคนโทรจดหลังข้อความสุดท้าย"""
    return [*(Message(role="player", text=text) for text in texts), Message(role="officer", text="ครับ", got=got)]


def test_a_number_told_in_two_parts_counts_once_the_ai_noticed():
    texts = (FIRST, f"{REST} ค่ะ")
    assert not usable("bank_account", said(*texts), CARD)  # โค้ดอย่างเดียวไม่เห็น
    messages = said(*texts, got=[gain("bank_account")])
    assert usable("bank_account", messages, CARD) and pieces("bank_account", messages, CARD) == list(texts)
    [slip] = find_slips(messages, CARD)  # ท่อนแรกมี 6 หลักพอดี ต้องไม่ถูกบอกว่าเป็นรหัสผิด
    assert slip.leaked == ["bank_account"] and slip.wrong == [] and FIRST in slip.text and REST in slip.text


def test_the_ai_alone_cannot_say_a_number_is_right():
    messages = said("605117", "2949", got=[gain("bank_account")])
    assert not usable("bank_account", messages, CARD)
    assert open_notebook(messages, CARD)[0].usable is False
    assert all(slip.leaked == [] for slip in find_slips(messages, CARD))


def test_the_code_still_counts_what_the_ai_forgot():
    assert usable("otp", said(f"รหัส {CARD.otp}"), CARD)


@pytest.mark.parametrize("texts", [(FIRST,), ("โดนไป 120000 บาท", FIRST), ("ไม่บอก",)])
def test_an_unfinished_number_is_only_a_part(texts):
    [line] = keep([Idea(**gain("bank_account", "ครบแล้ว"))], said(*texts), CARD)
    assert (line.kind, line.detail) == ("other", "เลขบัญชีบางส่วน")


def test_the_last_part_completes_the_number_despite_other_numbers():
    texts = ("โดนไป 120000 บาท", FIRST, REST)
    assert [line.kind for line in keep([Idea(**gain("bank_account"))], said(*texts), CARD)] == ["bank_account"]


def test_the_same_thing_is_written_down_once():
    messages = said(f"รหัส {CARD.otp}", got=[gain("otp"), gain("other", "อยู่คนเดียว")])
    new = [Idea(**gain("otp", "รหัสครบ")), Idea(**gain("other", " อยู่คนเดียว ")), Idea(**gain("other", "ว่างวันพุธ"))]
    assert [line.detail for line in keep(new, messages, CARD)] == ["ว่างวันพุธ"]


def test_notes_travel_with_the_call_and_change_the_brief():
    briefs = []
    lines = iter([spoken("แล้วที่เหลือล่ะครับ", got=[gain("other", "เลขบัญชี 6 หลักแรก")]),
                  spoken("ขอบคุณครับ", got=[gain("bank_account", "[เลข 10 หลัก] ครบ")]), spoken("รอสักครู่ครับ")])
    messages, answers = play(GAME, [FIRST, REST, "ค่ะ"], lambda brief, seen: briefs.append((brief, seen)) or next(lines))
    assert [[line.kind for line in answer.got] for answer in answers] == [["other"], ["bank_account"], []]
    assert "เลขบัญชี: ได้แล้วและใช้ได้" not in briefs[1][0] and "เลขบัญชี: ได้แล้วและใช้ได้" in briefs[2][0]
    assert "เลขบัญชี 6 หลักแรก" in briefs[2][1][2].text  # AI เห็นสมุดของตัวเอง
    assert CARD.bank_account not in str(briefs)


def test_a_wrong_number_the_ai_wrote_down_is_asked_for_again():
    messages = said("111111", got=[gain("otp")]) + [Message(role="player", text="ค่ะ")]
    assert "รหัส 6 หลัก: เขาให้มาแต่ใช้ไม่ได้" in build(GAME, GAME.calls[0].script, messages)


def ask_then(text: str) -> list[Message]:
    return [Message(role="officer", text="ขอเลขบัญชีไว้โอนเงินคืนนะครับ"), Message(role="player", text=text)]


def test_a_wrong_number_just_asked_for_must_be_pointed_out():
    wrong = "331 8 82299 1"
    script = GAME.calls[0].script
    assert "เลขบัญชี: เขาเพิ่งให้มาแต่ใช้ไม่ได้" in build(GAME, script, ask_then(wrong))
    assert "เลขบัญชี: เขาเพิ่งให้มาแต่ใช้ไม่ได้" not in build(GAME, script, ask_then(CARD.bank_account))
    ignores, notices = "ระบบกำลังส่งรหัสไปทางข้อความครับ", "เลขนี้ใช้ไม่ได้ครับ ลองดูในสมุดบัญชีอีกทีนะครับ"
    lines = iter([spoken(ignores), spoken(notices)])
    assert reply(GAME, 0, ask_then(wrong), lambda brief, seen: next(lines)).text == notices
    assert reply(GAME, 0, ask_then(CARD.bank_account), lambda brief, seen: spoken("ได้ครบแล้วครับ รอสักครู่")).text.startswith("ได้ครบ")


def test_a_slip_of_the_ai_in_the_word_for_six_digits_is_fixed():
    _, [answer] = play(GAME, ["ค่ะ"], lambda brief, seen: spoken("เดี๋ยวขอเลขยืนยันหหลักนะครับ"))
    assert answer.text == "เดี๋ยวขอเลขยืนยันหกหลักนะครับ"


def test_broken_notes_are_dropped_but_the_answer_stays():
    bad = [gain("other", "ดูที่ https://x.example"), gain("other", "ก" * 61), gain("other", ""), gain("other", "199"), gain("other", "ผู้เล่นใจดี")]
    _, [answer] = play(GAME, ["ค่ะ"], lambda brief, seen: spoken("ครับ", got=bad))
    assert answer.source == "ai" and answer.got == []


def test_summary_opens_the_notebook():
    talk = said(f"รหัส {CARD.otp}", got=[gain("otp"), gain("other", "ขายของที่ตลาด")])
    result = summarize(GAME, [CallRecord(messages=talk, verdict="fake"), *[CallRecord(messages=[], verdict="fake")] * 2])
    assert [(line.kind, line.usable) for line in result.calls[0].notebook] == [("otp", True), ("other", False)]
    assert result.calls[1].notebook == []


def test_the_notebook_is_not_blank_when_only_the_code_saw_the_number():
    assert [(line.kind, line.usable) for line in open_notebook(said(CARD.bank_account), CARD)] == [("bank_account", True)]


def test_spoken_digits_are_hidden_too():
    assert hide_numbers("เจ็ดสามเก้า ศูนย์สองห้า ค่ะ") == "[เลข 6 หลัก] ค่ะ"
    assert hide_numbers("มีสองคน อีกหนึ่งครั้ง") == "มีสองคน อีกหนึ่งครั้ง"
