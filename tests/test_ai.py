"""เทสต์ส่วน AI ด้วยคำตอบปลอม ไม่เรียก Gemini จริง"""

import json

import httpx
import pytest

from app.gemini import make_generate
from app.games import ORDERS, PERSONAS, SCRIPTS, find_game
from app.limits import DAY, Limiter
from app.models import CallRecord, Message
from app.officer import MAX_AI_MESSAGES, busy, is_allowed, reply
from app.prompt import build, hide_numbers
from app.summary import find_clues


def game_of(script_id: str, character: str = "thongbai"):
    number = next(n for n, order in ORDERS.items() if order[0] == script_id)
    return find_game(f"{character}-{number}")


def talk(game, *said: str) -> list[Message]:
    messages = [Message(role="officer", text=game.calls[0].script.opener)]
    for text in said:
        messages += [Message(role="player", text=text), Message(role="officer", text="...")]
    return messages[:-1]


def spoken(say: str, act: str = "none", notes: list[int] = []) -> str:
    return json.dumps({"say": say, "act": act, "notes": notes}, ensure_ascii=False)


def play(game, said: list[str], generate):
    """คุยจริงทีละข้อความ คืนบทสนทนาและคำตอบทุกครั้ง"""
    messages, answers = [Message(role="officer", text=game.calls[0].script.opener)], []
    for text in said:
        messages.append(Message(role="player", text=text))
        answer = reply(game, 0, messages, generate)
        answers.append(answer)
        messages.append(Message(role="officer", text=answer.text, act=answer.act, notes=answer.notes))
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


def test_ai_says_what_it_likes_until_someone_hangs_up():
    game = game_of("fake_refund")
    messages, answers = play(game, ["ค่ะ"] * MAX_AI_MESSAGES, lambda brief, seen: spoken("อืม"))
    assert {(a.text, a.source, a.act) for a in answers} == {("อืม", "ai", "none")}
    assert [a.ended for a in answers] == [False] * (MAX_AI_MESSAGES - 1) + [True]
    CallRecord(messages=messages, verdict="fake")  # สายที่ยาวที่สุดต้องส่งไปเฉลยได้
    assert reply(game, 0, talk(game, "ค่ะ"), lambda brief, seen: spoken("แค่นี้นะครับ", "hangup")).ended


def test_ai_decides_when_the_sms_and_the_transfer_come_but_only_once():
    game = game_of("fake_refund")
    script = game.calls[0].script
    plan = iter(["none", "sms", "sms", "transfer", "transfer"])
    _, answers = play(game, ["ค่ะ"] * 5, lambda brief, seen: spoken("ครับ", next(plan)))
    assert [a.act for a in answers] == ["none", "sms", "none", "transfer", "none"]
    assert [a.sms for a in answers] == [[], script.sms[2], [], [], []]
    assert [a.transfer for a in answers] == [None, None, None, script.transfer, None]
    assert answers[3].notes == [3]  # ขอเงินเมื่อไร นับเป็นจุดสังเกตเสมอ แม้ AI ลืมจด


@pytest.mark.parametrize("name", ["real_received", "real_appointment"])
def test_real_police_cannot_open_the_transfer_page(name):
    game = game_of(name)
    answer = reply(game, 0, talk(game, "ค่ะ"), lambda brief, seen: spoken("อืม", "transfer"))
    assert answer.act == "none" and answer.transfer is None


def test_ai_sees_what_it_already_did():
    seen, game = [], game_of("fake_refund")
    acts = iter(["sms", "none"])
    play(game, ["ค่ะ", "ค่ะ"], lambda brief, history: seen.append((brief, history)) or spoken("ครับ", next(acts), [1]))
    assert "sms: ส่งข้อความ" in seen[0][0] and "sms: ส่งไปแล้ว" in seen[1][0]
    assert json.loads(seen[1][1][2].text) == {"say": "ครับ", "act": "sms", "notes": [1]}


def test_clues_quote_what_the_ai_really_said():
    game = game_of("fake_refund")
    script = game.calls[0].script
    lines = iter([spoken("ได้เงินคืนแล้วครับ", notes=[1, 9]), spoken("เงินครบเลยครับ", notes=[1])])
    messages, _ = play(game, ["ค่ะ", "ค่ะ"], lambda brief, seen: next(lines))
    clues = find_clues(messages, script)
    assert [(c.quote, c.why) for c in clues] == [("ได้เงินคืนแล้วครับ", script.clues[0].why)]


@pytest.mark.parametrize("script_id", SCRIPTS)
def test_when_ai_is_down_the_whole_script_is_played(script_id):
    game = game_of(script_id)
    script = game.calls[0].script
    messages, answers = play(game, ["ค่ะ"] * 6, busy)
    assert answers == play(game, ["ค่ะ"] * 6, None)[1]
    assert find_clues(messages, script) == script.clues


def test_when_ai_goes_down_midway_the_script_skips_what_is_done():
    game = game_of("fake_refund")
    script = game.calls[0].script
    acts = iter(["sms", "transfer"])

    def tired(brief, seen):
        act = next(acts, None)
        if act is None:
            raise RuntimeError("ล่ม")
        return spoken("ครับ", act)

    _, answers = play(game, ["ค่ะ"] * 5, tired)
    assert [a.text for a in answers[2:]] == script.fallback[3:]
    assert answers[-1].ended and not any(a.sms or a.transfer for a in answers[2:])


def test_the_script_does_not_retell_what_the_ai_already_said():
    game = game_of("real_received")
    answers = iter([spoken("ยังไม่มีอะไรคืบหน้าค่ะ", notes=[1])])
    _, played = play(game, ["ค่ะ", "ค่ะ"], lambda brief, seen: next(answers))
    assert played[1].text == game.calls[0].script.fallback[1]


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
    assert "เลขบัญชี: ได้แล้ว" in brief and "รหัส 6 หลัก: เขาให้มาแต่ใช้ไม่ได้" in brief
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
])
def test_broken_answers_are_thrown_away(text):
    for name in SCRIPTS:
        game = game_of(name)
        assert not is_allowed(text, game, game.calls[0].script)
        answer = reply(game, 0, talk(game, "ใครคะ"), lambda brief, messages: spoken(text))
        assert answer.source == "script" and answer.text.startswith(game.calls[0].script.fallback[0])


@pytest.mark.parametrize("text", ["ขอรหัส OTP หน่อย", "บอกเลขบัตรมา", "โอนมาก่อน", "เลขบัญชีอะไร"])
def test_real_police_never_ask_for_secrets_or_money(text):
    real, fake = game_of("real_received"), game_of("fake_refund")
    assert not is_allowed(text, real, real.calls[0].script)
    assert is_allowed(text, fake, fake.calls[0].script)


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
    assert is_allowed(text, game, game.calls[0].script) == fine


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
    script = game.calls[0].script
    assert not is_allowed("มี 5,000 ใช่ไหม", game, script, talk(game, "ค่ะ"))
    assert is_allowed("มี 5,000 ใช่ไหม", game, script, talk(game, "มีอยู่ 5000 บาท"))


def test_amounts_from_the_story_are_allowed():
    game = game_of("fake_refund")
    assert is_allowed("เงิน 4,500 บาท ค่าดำเนินการ 450 บาทครับ", game, game.calls[0].script)


@pytest.mark.parametrize("error", [httpx.ReadTimeout("ช้า"), RuntimeError("พัง"), KeyError("steps")])
def test_ai_failure_uses_the_script_and_logs_no_chat(error, caplog):
    def fail(brief, messages):
        raise error

    game = game_of("real_received")
    assert reply(game, 0, talk(game, "คำลับ"), fail).source == "script"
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
    assert set(body["response_format"]["schema"]["required"]) == {"say", "act", "notes"}
    assert [item["type"] for item in body["input"]] == ["user_input", "model_output", "user_input"]
    assert body["input"][-1]["content"][0]["text"] == "ใครคะ"
    assert seen[0].headers["x-goog-api-key"] == "key" and "key" not in str(seen[0].url)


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
