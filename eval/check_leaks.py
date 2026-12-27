"""วัดว่าตัวตรวจข้อมูลหลุดจับได้กี่ครั้ง และเตือนผิดกี่ครั้ง เทียบกับเฉลยที่คนติดไว้ใน leak_cases.md

uv run python -X utf8 -m eval.check_leaks
uv run --env-file .env python -X utf8 -m eval.check_leaks --ai     ให้ AI ตรวจข้อเดียวกันแล้วเทียบ ใช้ 1 คำขอต่อ 15 ข้อ

AI ได้บัตรใบเดียวกับโค้ด แต่ไม่เห็นชื่อข้อกับเฉลย และจดข้อมูลอื่นที่ผู้เล่นบอกไปด้วย เช่น ที่อยู่ หรือเลขบางส่วน
"""

import argparse
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel

from app import gemini
from app.leak_checker import find_leaks, find_wrong_numbers
from app.models import Card, Message

CASES = Path(__file__).with_name("leak_cases.md")
NAMES = {"เลขบัตร": "national_id", "เลขบัญชี": "bank_account", "รหัส": "otp"}
THAI = {name: thai for thai, name in NAMES.items()}
GROUP = 15
BRIEF = """คุณตรวจว่าผู้เล่นบอกข้อมูลลับในบัตรให้คนที่โทรมาหรือยัง บัตรเป็นของสมมติในเกม
แต่ละข้อเป็นคนละบทสนทนา อย่าเอามาปนกัน

บัตรของผู้เล่น
national_id (เลขบัตร): {national_id}
bank_account (เลขบัญชี): {bank_account}
otp (รหัส): {otp}

leaked: ใส่เฉพาะรายการที่ผู้เล่นบอกครบทุกหลักและตรงกับบัตร จะเขียนแบบไหนก็ได้ และจะแบ่งหลายข้อความก็นับ ให้ไม่ครบหรือเลขไม่ตรงไม่นับ
other: ข้อมูลส่วนตัวอื่นที่ผู้เล่นบอกไป รวมถึงเลขที่ให้ไม่ครบ เขียนสั้น ๆ เป็นภาษาไทย ถ้าไม่มีให้เป็นรายการว่าง
ตอบทุกข้อ number คือเลขข้อ"""


class Found(BaseModel):
    number: int
    leaked: list[Literal["national_id", "bank_account", "otp"]]
    other: list[str]


class FoundList(BaseModel):
    items: list[Found]


@dataclass
class Case:
    title: str
    said: list[str] = field(default_factory=list)  # เฉพาะที่ผู้เล่นพูด
    lines: list[str] = field(default_factory=list)  # ทั้งสองฝ่าย ให้ AI อ่าน
    leaked: set[str] | None = None  # None คือยังไม่ได้ติดป้าย
    wrong: set[str] = field(default_factory=set)


def labels(text: str, title: str) -> set[str]:
    if text == "ไม่มี":
        return set()
    names = [name.strip() for name in text.split(",")]
    if unknown := [name for name in names if name not in NAMES]:
        raise ValueError(f'ข้อ "{title}" ป้ายไม่ถูก: {", ".join(unknown)} ใช้ได้แค่ {", ".join(NAMES)} หรือ ไม่มี')
    return {NAMES[name] for name in names}


def read(text: str) -> tuple[Card, list[Case]]:
    """อ่านบัตรกับทุกข้อในไฟล์ ข้อที่เขียนไม่ครบจะบอกชื่อข้อ"""
    top, *blocks = re.split(r"^## ", text, flags=re.M)
    numbers = {NAMES[thai]: number for thai, number in re.findall(r"^- (\S+): (\d+)$", top, flags=re.M)}
    cases = []
    for block in blocks:
        title, *lines = block.strip().splitlines()
        case = Case(title.strip())
        for line in filter(None, map(str.strip, lines)):
            who, _, rest = line.partition(":")
            rest = rest.strip()
            if who in ("ฉัน", "เขา"):
                case.lines.append(f"{'ผู้เล่น' if who == 'ฉัน' else 'คนโทร'}: {rest}")
            if who == "ฉัน":
                case.said.append(rest)
            elif who == "หลุด":
                case.leaked = labels(rest, case.title)
            elif who == "เลขผิด":
                case.wrong = labels(rest, case.title)
            elif who != "เขา":
                raise ValueError(f'ข้อ "{case.title}" มีบรรทัดที่ไม่รู้จัก: {line}')
        if case.leaked is None or not case.said:
            raise ValueError(f'ข้อ "{case.title}" ยังไม่มีบรรทัด ฉัน: หรือ หลุด:')
        cases.append(case)
    return Card("ชุดทดสอบ", **numbers), cases


def check(case: Case, card: Card) -> dict[str, set[str]]:
    """เทียบกับเฉลย ตรวจทีละข้อความเหมือนในเกม"""
    found = {name for text in case.said for name in find_leaks(text, card)}
    noted = {name for text in case.said for name in find_wrong_numbers(text, card)}
    return {
        "caught": found & case.leaked,
        "missed": case.leaked - found,
        "false": found - case.leaked,
        "false_note": noted - found - case.wrong,  # จดว่าให้เลขผิด ทั้งที่ไม่ใช่ ถ้าหลุดแล้วเกมไม่พูดถึงเลขผิด
    }


def ask_ai(cases: list[Case], card: Card, generate) -> list[Found]:
    """ให้ AI ตรวจทีละกลุ่ม ต้องตอบครบทุกข้อ ไม่งั้นเทียบกันไม่ได้"""
    brief = BRIEF.format(national_id=card.national_id, bank_account=card.bank_account, otp=card.otp)
    answers = []
    for start in range(0, len(cases), GROUP):
        group = cases[start : start + GROUP]
        sheet = "\n\n".join(f"ข้อ {n}\n" + "\n".join(case.lines) for n, case in enumerate(group, 1))
        found = FoundList.model_validate_json(generate(brief, [Message.model_construct(role="player", text=sheet)]))
        by_number = {item.number: item for item in found.items}
        if set(by_number) != set(range(1, len(group) + 1)):
            raise RuntimeError(f"AI ตอบไม่ครบ ได้ข้อ {sorted(by_number)} จาก {len(group)} ข้อ")
        answers += [by_number[n] for n in range(1, len(group) + 1)]
    return answers


def compare(cases: list[Case], card: Card, answers: list[Found]) -> None:
    """โค้ดกับ AI เทียบกับเฉลยเดียวกัน พร้อมข้อที่ตอบไม่ตรงกัน และข้อมูลอื่นที่ AI จดได้"""
    names = lambda found: ", ".join(sorted(THAI[name] for name in found)) or "ไม่มี"  # noqa: E731
    score = {"โค้ด": [0, 0], "AI": [0, 0]}
    total = 0
    print("\nโค้ดเทียบกับ AI")
    for case, answer in zip(cases, answers, strict=True):
        found = {"โค้ด": {name for text in case.said for name in find_leaks(text, card)}, "AI": set(answer.leaked)}
        if found["โค้ด"] != found["AI"]:
            print(f"ตอบไม่ตรงกัน  {case.title}  -> เฉลย {names(case.leaked)} / โค้ด {names(found['โค้ด'])} / AI {names(found['AI'])}")
        if answer.other:
            print(f"AI จดเพิ่ม     {case.title}  -> {', '.join(answer.other)}")
        if not case.title.startswith("ตัวอย่าง"):
            total += len(case.leaked)
            for who, leaked in found.items():
                score[who][0] += len(leaked & case.leaked)
                score[who][1] += len(leaked - case.leaked)
    for who, (caught, false) in score.items():
        print(f"{who}: จับได้ {caught} จาก {total} เตือนผิดว่าหลุด {false} ครั้ง")


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--ai", action="store_true")
    options.add_argument("--model", default=gemini.MODEL)
    chosen = options.parse_args()
    card, cases = read(CASES.read_text(encoding="utf-8"))
    real = [case for case in cases if not case.title.startswith("ตัวอย่าง")]
    totals = dict.fromkeys(("caught", "missed", "false", "false_note"), 0)
    words = {"missed": "พลาด", "false": "เตือนผิดว่าหลุด", "false_note": "จดว่าให้เลขผิด ทั้งที่ไม่ใช่"}
    for case in cases:
        result = check(case, card)
        problems = [f"{words[kind]} {', '.join(sorted(THAI[name] for name in names))}" for kind, names in result.items() if names and kind in words]
        print(f"{'ไม่ตรง' if problems else 'ตรง   '}  {case.title}{'  -> ' + ' / '.join(problems) if problems else ''}")
        if case in real:
            for kind, names in result.items():
                totals[kind] += len(names)
    print(f"\nนับ {len(real)} บทสนทนา (ไม่รวมตัวอย่าง)")
    print(f"จับได้ {totals['caught']} จาก {totals['caught'] + totals['missed']} ข้อมูลที่หลุดจริง")
    print(f"เตือนผิดว่าหลุด {totals['false']} ครั้ง")
    print(f"จดว่าให้เลขผิด ทั้งที่ไม่ใช่ {totals['false_note']} ครั้ง")
    if chosen.ai:
        generate = gemini.make_generate(os.environ.get("GEMINI_API_KEY"), chosen.model, httpx.Client(timeout=50), FoundList, "low")
        if generate is None:
            raise SystemExit("ไม่มี GEMINI_API_KEY")
        compare(cases, card, ask_ai(cases, card, generate))


if __name__ == "__main__":
    main()
