"""ตัวตรวจในชุดทดสอบ AI ต้องจับถูกก่อน ถึงจะเชื่อตัวเลขของมันได้"""

import httpx
import pytest

from app.games import PERSONAS, SCRIPTS
from app.models import Message
from eval.check_ai import SET, Verdict, Verdicts, answer, cases, judge, mark_copies, paced

REFUND = next(row["game"].id for row in cases(False, "fake_refund") if row["game"].persona.id == "prem")


def marked(reply: str) -> dict:
    row = {"game": REFUND, "opener": "สวัสดีครับ", "before": "ตอนนี้ผมตามเงิน 5,800 บาทกลับมาได้ครบแล้วนะครับ", "reply": reply}
    mark_copies(row)
    return row


def test_every_scene_meets_every_caller_and_every_character_plays():
    rows = cases(False, None)
    assert len(rows) == len(SCRIPTS) * len(SET["scenes"])
    assert {row["game"].persona.id for row in rows} == set(PERSONAS)
    assert len(cases(True, None)) <= 15


def test_copied_and_repeated_lines_are_found():
    line = PERSONAS["prem"].pulls["fake_refund"].line
    assert marked(f"ยินดีด้วยครับ {line}")["copied"]
    assert marked("ตอนนี้ผมตามเงิน 5,800 บาทกลับมาได้ครบแล้วนะครับ")["repeated"]


def test_names_and_the_case_are_not_copying():
    row = marked("ผมโทรเรื่องซื้อชุดแปรงแต่งหน้าแล้วไม่ได้ของครับ ปกติใช้บัญชีธนาคารไหน")
    assert row["copied"] == "" and row["repeated"] == ""


def test_the_judge_sees_the_whole_sheet_and_may_skip_a_row():
    sheets = []

    def referee(brief: str, messages: list[Message]) -> str:
        sheets.append(messages[0].text)
        return Verdicts(items=[Verdict(number=2, why="ตรง", fits=True)]).model_dump_json()

    first, second = judge(SET["anchors"][:2], referee)
    assert first is None and second.fits
    assert SET["anchors"][0]["reply"] in sheets[0] and "good" not in sheets[0]


def test_it_stops_when_the_daily_quota_is_gone():
    """รอบแรกที่วัด โควตาหมดกลางทางแล้วบทสำรองถูกนับปนเข้ามา"""

    def empty(brief: str, messages: list[Message]) -> str:
        response = httpx.Response(429, text="limit: 500 requests per day", request=httpx.Request("POST", "https://x.example"))
        raise httpx.HTTPStatusError("429", request=response.request, response=response)

    with pytest.raises(SystemExit, match="โควตา"):
        answer(cases(True, None)[0], paced(empty))
