"""วัดว่าตัวตรวจข้อมูลหลุดจับได้กี่ครั้ง และเตือนผิดกี่ครั้ง เทียบกับเฉลยที่คนติดไว้ใน leak_cases.md

uv run python -X utf8 -m eval.check_leaks
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from app.leak_checker import find_leaks, find_wrong_numbers
from app.models import Card

CASES = Path(__file__).with_name("leak_cases.md")
NAMES = {"เลขบัตร": "national_id", "เลขบัญชี": "bank_account", "รหัส": "otp"}
THAI = {name: thai for thai, name in NAMES.items()}


@dataclass
class Case:
    title: str
    said: list[str] = field(default_factory=list)  # เฉพาะที่ผู้เล่นพูด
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
        "false_note": noted - case.wrong,  # จดว่าให้เลขผิด ทั้งที่ไม่ได้ตั้งใจให้
    }


def main() -> None:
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


if __name__ == "__main__":
    main()
