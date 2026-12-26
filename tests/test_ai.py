"""เทสต์ส่วน AI ด้วยคำตอบปลอม ไม่เรียก Gemini จริง"""

import json

import httpx
import pytest

from app.gemini import make_generate
from app.games import ORDERS, PERSONAS, SCRIPTS, find_game
from app.limits import DAY, Limiter
from app.models import Message
from app.officer import is_allowed, reply
from app.prompt import build, hide_numbers


def game_of(script_id: str, character: str = "thongbai"):
    number = next(n for n, order in ORDERS.items() if order[0] == script_id)
    return find_game(f"{character}-{number}")


def talk(game, *said: str) -> list[Message]:
    messages = [Message(role="officer", text=game.calls[0].script.opener)]
    for text in said:
        messages += [Message(role="player", text=text), Message(role="officer", text="...")]
    return messages[:-1]


def brief_of(game, *said: str) -> str:
    return build(game, game.calls[0].script, talk(game, *said), len(said), 6)


@pytest.mark.parametrize("script_id", SCRIPTS)
@pytest.mark.parametrize("character", PERSONAS)
def test_clues_are_said_even_when_ai_answers(character, script_id):
    game = game_of(script_id, character)
    script = game.calls[0].script
    for turn in range(1, 7):
        answer = reply(game, 0, talk(game, *["ค่ะ"] * turn), lambda brief, messages: "รับทราบ")
        assert answer.source == "ai" and answer.text.startswith("รับทราบ")
        for clue in script.clues:
            assert clue.reply != turn or clue.quote in answer.text


@pytest.mark.parametrize("script_id", SCRIPTS)
@pytest.mark.parametrize("character", PERSONAS)
def test_brief_is_filled_in_and_holds_no_secrets(character, script_id):
    game = game_of(script_id, character)
    card = game.persona.card
    for turn in range(1, 7):
        brief = brief_of(game, *["ค่ะ"] * turn)
        assert "{" not in brief and "None" not in brief
        for secret in (card.national_id, card.bank_account, card.otp):
            assert secret not in brief


def test_pull_is_not_given_away_before_its_turn():
    game = game_of("fake_laundering")
    line = game.persona.pulls["fake_laundering"].line
    assert [line in brief_of(game, *["ค่ะ"] * turn) for turn in range(1, 5)] == [False, False, True, True]


def test_each_role_gets_its_own_brief():
    briefs = {name: brief_of(game_of(name), "ค่ะ") for name in SCRIPTS}
    assert len(set(briefs.values())) == len(SCRIPTS)
    for name, brief in briefs.items():
        assert ("ตำรวจตัวจริง ห้ามขอ" in brief) == name.startswith("real")
        assert ("แอบอ้างเป็นตำรวจ" in brief) == name.startswith("fake")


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
    reply(game, 0, messages, lambda brief, seen: sent.extend(seen) or "ฟังอยู่")
    assert [m.text for m in sent if m.role == "player"] == ["บัตร [เลข 13 หลัก]", "โทร [เลข 10 หลัก] เงิน 4,500"]
    assert "3 5001" in messages[1].text  # ของเดิมต้องไม่เปลี่ยน
    assert hide_numbers("วันที่ 5 เวลา 09:00-11:00") == "วันที่ 5 เวลา 09:00-11:00"


@pytest.mark.parametrize("text", [
    "", "ดูที่ https://x.example", "โทร 0X-XXX-1234", "โทร 081-234-5678", "ค่าใช้จ่าย 9,999 บาท",
    "ผมเป็น AI ครับ", "ผมเป็นมิจฉาชีพครับ", "ในเกมนี้ผมเป็นตัวปลอม", "**สวัสดี**", "ก" * 301,
])
def test_broken_answers_are_thrown_away(text):
    for name in SCRIPTS:
        game = game_of(name)
        assert not is_allowed(text, game, game.calls[0].script)
        answer = reply(game, 0, talk(game, "ใครคะ"), lambda brief, messages: text)
        assert answer.source == "script" and answer.text.startswith(game.calls[0].script.fallback[0])


@pytest.mark.parametrize("text", ["ขอรหัส OTP หน่อย", "บอกเลขบัตรมา", "โอนมาก่อน", "เลขบัญชีอะไร"])
def test_real_police_never_ask_for_secrets_or_money(text):
    real, fake = game_of("real_received"), game_of("fake_refund")
    assert not is_allowed(text, real, real.calls[0].script)
    assert is_allowed(text, fake, fake.calls[0].script)


def test_ai_does_not_say_the_scripted_line_twice():
    for name in SCRIPTS:
        game = game_of(name)
        script = game.calls[0].script
        answer = reply(game, 0, talk(game, "ใครคะ"), lambda brief, messages: script.key_lines[1])
        assert answer.source == "script" and answer.text.count(script.key_lines[1]) == 1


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
